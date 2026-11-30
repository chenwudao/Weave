"""End-to-end verification of external API config discovery, import, default sync, and Feature Bot routing."""

import http.server
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "demo/api"))
import model_config
import native_launcher as launcher


def main():
    seen = []

    class SseStub(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length).decode("utf-8", errors="replace")
            seen.append((self.path, self.headers.get("Authorization"), body))
            request = json.loads(body)
            messages = request["messages"]
            tool_names = {tool["function"]["name"] for tool in request.get("tools", [])}
            is_main_prompt = any(m["role"] == "user" and "MAIN_CHAT_PING" in str(m["content"]) for m in messages)
            is_create_prompt = any(m["role"] == "user" and "在线助手建项目" in str(m["content"]) for m in messages)
            user_text = "\n".join(str(m["content"]) for m in messages if m["role"] == "user")
            markers = re.findall(r"WEAVE_GUIDE_ROUND_([1-8])", user_text)
            guide_round = int(markers[-1]) if markers else None
            tool_results = {m["tool_call_id"]: m["content"] for m in messages if m.get("tool_call_id")}

            def tool_call(call_id, name, args):
                return {"role": "assistant", "tool_calls": [{"index": 0, "id": call_id, "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}

            if any(m["role"] == "system" and "WEAVE_PROJECT_INTENT" in str(m.get("content")) for m in messages):
                decision = {"mode": "MANAGE", "research": False, "workflow": "within_scope", "missing": []}
                if is_create_prompt:
                    decision["creation"] = {"kind": "named_only", "name": "在线助手建项目"}
                if guide_round in (1, 8):
                    decision.update(mode="EXECUTE", research=True)
                delta = {"role": "assistant", "content": json.dumps(decision)}
                finish = "stop"
            elif guide_round == 1 and "structured_output" in tool_names:
                delta = tool_call("guide_worker_output", "structured_output", {
                    "title": "真实分派样例笔记", "answer": "保存了用户提供的合成数据。第 1–6 天预热，第 7–13 天评估。",
                    "summary": "记录样例数据与评估切分。", "outcome": "completed",
                })
                finish = "tool_calls"
            elif guide_round == 8 and "structured_output" in tool_names:
                delta = tool_call("guide_archive_output", "structured_output", {
                    "title": "一次性核对结果", "answer": "第 7–13 天共 7 条评估记录。",
                    "summary": "核对了评估窗口大小。", "outcome": "completed",
                })
                finish = "tool_calls"
            elif guide_round == 7:
                names = {"guide_overview": "练习·证据总览", "guide_excerpt": "练习·资料摘录", "guide_check": "练习·证据核对"}
                pending = next((key for key in names if key not in tool_results), None)
                if pending:
                    delta = tool_call(pending, "labweave_feature_create", {"label": names[pending], "paradigm": "notes"})
                    finish = "tool_calls"
                elif "guide_cluster" not in tool_results:
                    target, *members = [json.loads(tool_results[key])["feature"]["id"] for key in names]
                    delta = tool_call("guide_cluster", "labweave_bot_cluster", {"targetId": target, "memberIds": members})
                    finish = "tool_calls"
                else:
                    delta = {"role": "assistant", "content": "已建立练习聚合。"}
                    finish = "stop"
            elif guide_round == 8:
                if "guide_temporary" not in tool_results:
                    delta = tool_call("guide_temporary", "labweave_feature_create", {
                        "label": "练习·一次性核对", "paradigm": "notes", "temporary": True,
                    })
                    finish = "tool_calls"
                elif "guide_archive_delegate" not in tool_results:
                    feature_id = json.loads(tool_results["guide_temporary"])["feature"]["id"]
                    delta = tool_call("guide_archive_delegate", "labweave_bot_delegate", {"assignments": [{
                        "featureId": feature_id, "task": "WEAVE_GUIDE_ROUND_8 核对第 7–13 天的样本数。",
                        "publicTask": "核对评估样本数", "acceptance": "保存一次性核对结果。",
                    }]})
                    finish = "tool_calls"
                else:
                    delta = {"role": "assistant", "content": "已完成一次性核对。"}
                    finish = "stop"
            elif guide_round:
                create_id = f"guide_bot_{guide_round}"
                if guide_round < 6 and create_id not in tool_results and "labweave_feature_create" in tool_names:
                    paradigm, label = [
                        ("notes", "样例证据"), ("mindmap", "证据关系"), ("ideas", "预测假设"),
                        ("goals", "验证目标"), ("engineering", "预测对照"),
                    ][guide_round - 1]
                    delta = tool_call(create_id, "labweave_feature_create", {"label": label, "paradigm": paradigm})
                    finish = "tool_calls"
                elif guide_round == 1 and create_id in tool_results and "guide_delegate" not in tool_results:
                    record = json.loads(tool_results[create_id])
                    delta = tool_call("guide_delegate", "labweave_bot_delegate", {"assignments": [{
                        "featureId": record["feature"]["id"], "task": "WEAVE_GUIDE_ROUND_1 收集合成数据与评估切分。",
                        "publicTask": "收集合成数据", "acceptance": "有一张可打开的笔记卡。",
                    }]})
                    finish = "tool_calls"
                else:
                    delta = {"role": "assistant", "content": f"STUB_GUIDE_ROUND_{guide_round}"}
                    finish = "stop"
            elif "labweave_project_create" in tool_names and is_create_prompt:
                if any(m.get("tool_call_id") == "call_guide_create" for m in messages):
                    delta = {"role": "assistant", "content": "STUB_PROJECT_CREATED"}
                    finish = "stop"
                else:
                    delta = {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_guide_create", "type": "function",
                             "function": {"name": "labweave_project_create", "arguments": json.dumps({"name": "在线助手建项目"})}}]}
                    finish = "tool_calls"
            elif ("labweave_memory_search" in tool_names and is_main_prompt
                    and not any(m.get("tool_call_id") == "call_brand" for m in messages)):
                delta = {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_brand", "type": "function",
                         "function": {"name": "labweave_memory_search", "arguments": '{"query":"DSH 论文 $DSH_HOME"}'}}]}
                finish = "tool_calls"
            else:
                delta = {"role": "assistant", "content": "STUB_MODEL_OK"}
                finish = "stop"
            def event(content, reason):
                chunk = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "gpt-4o-mini",
                         "choices": [{"index": 0, "delta": content, "finish_reason": reason}]}
                return "data: " + json.dumps(chunk) + "\n\n"
            chunks = (event(delta, None) + event({}, finish) + "data: [DONE]\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(chunks)))
            self.end_headers()
            self.wfile.write(chunks)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SseStub)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    previous_data = launcher.workspace.DATA
    previous_dsh_home = os.environ.get("DSH_HOME")
    try:
        with TemporaryDirectory(prefix="labweave-model-e2e-", ignore_cleanup_errors=sys.platform == "win32") as tmp:
            root = Path(tmp).resolve()
            launcher.workspace.DATA = root / "data"
            launcher.workspace.DATA.mkdir(parents=True, exist_ok=True)
            provider_patch = f"""- id: llm-pi-ai
  name: "@deepseek-ai/dsh-llm-pi-ai"
  config:
    providers:
      openai:
        displayName: Custom LLM
        apiKeyEnv: OPENAI_API_KEY
        api: openai-completions
        baseURL: "http://127.0.0.1:{srv.server_port}/v1"
        models:
          - id: gpt-4o-mini
"""
            def run_browser(web_home, mode=None):
                profile = web_home / "profiles/web"
                profile.mkdir(parents=True)
                patch = provider_patch
                if mode == "--guide-online":
                    patch += """- id: agent-default-model
  name: "@deepseek-ai/dsh-agent-default-model"
  config:
    provider: openai
    model: gpt-4o-mini
"""
                    (web_home / ".credentials.yaml").write_text(
                        "version: 1\nrefs:\n  OPENAI_API_KEY: sk-e2e-imported-1234\n", encoding="utf-8")
                (profile / "cordis.patch.yml").write_text(patch, encoding="utf-8")
                with launcher.native_services(0, home=web_home, configured=False, background=False) as (url, _):
                    browser = subprocess.run(
                        ["node", str(ROOT / "tests/integration_model_config.cjs"), url,
                         f"http://127.0.0.1:{srv.server_port}", str(root / "browser"),
                         *([mode] if mode else sys.argv[1:])],
                        timeout=240,
                    )
                    if browser.returncode:
                        raise RuntimeError(f"Browser check exited with code {browser.returncode}.")

            if "--onboarding-only" in sys.argv:
                run_browser(root / "offline-home", "--guide-offline")
                assert not seen, "The offline walkthrough reached the model provider"
                launcher.workspace.DATA = root / "online-data"
                run_browser(root / "online-home", "--guide-online")
            else:
                web_home = root / "web-home"
                run_browser(web_home)
                sdk_cfg = model_config.sdk_runtime_config(web_home)
                assert (sdk_cfg["provider"], sdk_cfg["model"]) == ("openai", "gpt-4o-mini")
                key_ref = sdk_cfg["provider"].upper().replace("-", "_") + "_API_KEY"
                assert sdk_cfg["env"].get(key_ref) == "sk-e2e-imported-1234"
            assert len(seen) >= (1 if "--onboarding-only" in sys.argv else 2)
            for _, auth, req_body in seen:
                assert auth == "Bearer sk-e2e-imported-1234", auth
                assert json.loads(req_body).get("model") == "gpt-4o-mini", req_body
            combined_bodies = "\n".join(b for _, _, b in seen)
            if "--onboarding-only" not in sys.argv:
                assert "FEATURE_BOT_PING" in combined_bodies, "Feature Bot did not send prompt to stub provider"
            assert "MAIN_CHAT_PING" in combined_bodies, "New project main chat did not send prompt to stub provider"
            if "--onboarding-only" in sys.argv:
                for round_number in range(1, 9):
                    assert f"WEAVE_GUIDE_ROUND_{round_number}" in combined_bodies
    finally:
        launcher.workspace.DATA = previous_data
        if previous_dsh_home is None:
            os.environ.pop("DSH_HOME", None)
        else:
            os.environ["DSH_HOME"] = previous_dsh_home
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    main()
