"""The versioned, model-free Weave example. No local user data is exported."""
import csv
from threading import Lock
from statistics import fmean
from uuid import uuid4, uuid5, NAMESPACE_URL

import bot_dispatches
import features
import project_service as projects
import research_records
import workspace


ID = "proj_weaveshowcase"
VERSION = 1
NAME = "示范项目 · 需求预测"
DATA = (10, 12, 11, 13, 12, 14, 20, 21, 19, 22, 20, 21, 19)
LOCK = Lock()
ARTIFACT = "outputs/showcase-forecast.csv"
BOTS = {
    "overview": ("证据总览", "notes", "library", "集中查看同一研究问题的样例证据。"),
    "data": ("数据笔记", "notes", "library", "记录合成数据和评估切分。"),
    "method": ("方法笔记", "notes", "timeline", "记录预测方法和适用范围。"),
    "map": ("证据导图", "mindmap", "graph", "连接数据观察、推断和结果。"),
    "idea": ("预测假设", "ideas", "reasoning", "提出可证伪的假设并按结果修订。"),
    "goal": ("验证目标", "goals", "path", "保存对照的验收条件和复盘。"),
    "run": ("预测对照", "engineering", "sequence", "保存真实计算的配置、曲线和产物。"),
    "audit": ("一次性评估核对", "notes", "library", "仅核对评估窗口的样本数。"),
}
REQUESTS = [
    "用一组 13 天的合成需求数据演示科研闭环。先整理数据和基线，不要运行实验。",
    "把第 7 天的需求跃升、移动平均可能滞后和验证方式画在同一张证据导图里。",
    "把导图中的推断变成可证伪的假设，再写清本轮对照实验的验收标准。",
    "可以运行本地滚动对照。只使用合成数据，比较最近一天与 3 天移动平均，保存逐日误差。",
    "据实际结果复盘。更新原点子、目标与导图，说明是否支持原假设及下一步。",
    "把长期共同维护样例证据的两位笔记 Bot 聚到「证据总览」。再让独立临时 Bot 核对评估窗口，观察交付后归档。",
]


def _item():
    return next((item for item in workspace.snapshot().get("state", {}).get("projects", [])
                 if item["id"] == ID), None)


def _key(install, name):
    return uuid5(NAMESPACE_URL, f"weave:showcase:{install}:{name}").hex


def _measure():
    values = []
    for index in range(6, len(DATA)):
        baseline = DATA[index - 1]
        mean = fmean(DATA[index - 3:index])
        values.append((index + 1, DATA[index], baseline, mean, abs(DATA[index] - baseline), abs(DATA[index] - mean)))
    return values


def _session(item):
    install = item["showcase"]["install"]
    baseline, alternative = item["showcase"]["mae"]
    findings = [
        "「数据笔记」归档 13 天合成需求，第 1–6 天预热，第 7–13 天评估。「方法笔记」记录最近一天基线。数据并非真实观测。",
        "「证据导图」连起了需求跃升、可能的滞后以及对照验证。需求跃升来自样例，滞后目前只是推断。",
        "「预测假设」保存 3 天平均的 MAE 低于基线这一假设。「验证目标」明确了不看未来信息、按相同日期评估、交付曲线和可复查数据。",
        f"「预测对照」保存了 7 天滚动对照。最近一天 MAE = {baseline:.2f}，3 天平均 MAE = {alternative:.2f}。在工程台可切换逐日误差曲线，在项目工具可打开 CSV。",
        "这组样例不支持原假设。已标注待复验，并把证据回链到导图与目标。下一轮先分别评估平稳期和跃升期，再判断能否泛化。",
        "「证据总览」下保留「数据笔记」和「方法笔记」的原画布及来源。「一次性评估核对」完成 7 条评估记录的核对后归档，仍可从项目侧栏查看历史。",
    ]
    return {"id": "weave-showcase-" + install, "turns": [
        {"id": _key(install, f"message-{index}"), "prompt": request,
         "reply": ("这是随 Weave 发布的示范对话，使用合成数据，不是你的历史。\n\n" if index == 0 else "") + reply}
        for index, (request, reply) in enumerate(zip(REQUESTS, findings))
    ]}


def install():
    with LOCK:
        item = _item()
        if not item:
            item = projects.create_project(NAME, ID)
        if not item.get("showcase"):
            # Refuse to adopt an unrelated project occupying the reserved ID.
            if item["name"] != NAME or any(item["rails"].values()):
                raise workspace.WorkspaceError(409, "示范项目标识已被其他项目占用。")
            metadata = {"install": uuid4().hex, "version": 0}
            projects.mutate(ID, lambda state: state.update(showcase=metadata, topic="用合成数据练习完整科研闭环",
                description="Weave 内置示范。包含已整理的样例对话、五个范式、聚合、归档和可复算的滚动预测，不需要模型。"))
            item = _item()
        if item["showcase"]["version"] == 0:
            _seed(item)
        return _session(_item())


def session():
    item = _item()
    return _session(item) if item and item.get("showcase", {}).get("version", 0) > 0 else None


def _seed(item):
    token = item["showcase"]["install"]
    bots = {key: features.create_feature(ID, label, hint, request_id=_key(token, key),
        paradigm=paradigm, layout=layout, temporary=key == "audit")["feature"]["id"]
        for key, (label, paradigm, layout, hint) in BOTS.items()}
    values = _measure()
    base, ma = (round(fmean(row[i] for row in values), 2) for i in (4, 5))
    outputs = projects.folder(ID) / "outputs"
    outputs.mkdir(exist_ok=True)
    if outputs.is_symlink() or outputs.is_junction():
        raise workspace.WorkspaceError(409, "示范项目的输出目录不可用。")
    artifact = outputs / "showcase-forecast.csv"
    try:
        with artifact.open("x", newline="", encoding="utf-8") as stream:
            csv_out = csv.writer(stream)
            csv_out.writerow(["day", "observed", "last_day", "average_3", "last_day_error", "average_3_error"])
            csv_out.writerows(tuple(round(x, 4) for x in row) for row in values)
    except FileExistsError:
        pass

    def card(bot, key, title, text, refs=(), **extra):
        rail = bots[bot]
        marker = f"showcase-{key}"
        previous = next((row for row in _item()["rails"].get(rail, []) if row.get("kind") == marker), None)
        if previous:
            return previous
        return projects.create_entry(ID, rail, {"title": title, "text": text, "kind": marker,
            "source": "Weave 内置示范", "category": "滚动预测",
            "sources": [{"recordId": ref["id"]} for ref in refs], **extra})

    data = card("data", "data", "13 天合成需求", "第 1–6 天预热，第 7–13 天评估。\n\n"
                + "、".join(map(str, DATA)) + "。仅使用预测日前已知数据。")
    method = card("method", "method", "基线与对照方法", "基线用最近一天，备选用前三天的平均值。两者以相同日期的 MAE 比较。", [data])
    overview = card("overview", "overview", "证据索引", "统一查看数据与方法，原始笔记仍由各来源 Bot 保留。", [data, method])
    question = card("map", "question", "移动平均会提升预测吗？", "待检验问题。", [data, method])
    shift = card("map", "shift", "第 7 天的需求跃升", "第 6 天为 14，第 7 天为 20。平滑可能反应较慢，属于待检验推断。",
                 [data], parentId=question["id"])
    idea = card("idea", "idea", "三日平均的假设与修订",
                f"原假设：3 天平均的 MAE 低于基线。实测 {ma:.2f} 对 {base:.2f}，本组样例不支持。下一轮区分平稳期与跃升期。", [shift])
    goal = card("goal", "goal", "同日对照的验收目标", "第 7–13 天滚动评估，提交两种 MAE 和逐日曲线，不使用未来值。", [idea, data])
    if not goal.get("done"):
        projects.update_entry(ID, bots["goal"], {"id": goal["id"], "done": True})
    charts = [{"type": "line", "title": title, "xLabel": "评估日", "yLabel": "绝对误差",
               "points": [{"x": row[0], "y": round(row[i], 4)} for row in values]}
              for title, i in [("最近一天基线", 4), ("三日移动平均", 5)]]
    run = next((run for run in research_records.records(ID, "experiment") if run["parameters"].get("showcase") == VERSION), None)
    if not run:
        run = research_records.save(ID, "experiment", {"name": "滚动预测对照", "featureId": bots["run"], "status": "completed",
            "metrics": {"最近一天 MAE": base, "三日平均 MAE": ma}, "visualizations": charts,
            "parameters": {"showcase": VERSION, "evaluation": "第 7–13 天", "window": 3, "artifacts": [ARTIFACT]},
            "logs": "内置示范运行｜仅用公开的合成序列逐日计算。比较窗口不含预测日。共 7 条误差配对。"})
    evidence = card("run", "run", "实验结果与 CSV", f"最近一天基线 MAE {base:.2f}，三日平均 MAE {ma:.2f}。",
                    [goal, data], parentId=run["id"], outputPaths=[ARTIFACT])
    card("map", "feedback", "实验结果限制了原假设", "对照结果表明，不能把移动平均的平滑效果当成精度改善。",
         [evidence], parentId=shift["id"])
    review = card("goal", "review", "复盘与下一轮", "本组结果不支持假设。建议先增加样本并按稳定期和跃升期分别评估。",
                  [idea, evidence], dependsOn=[goal["id"]])
    audit = card("audit", "audit", "一次性核对：7 个评估日", "第 7、8、9、10、11、12、13 天，共 7 条。交付后归档。",
                 [data, goal])

    authored = [("data", 0, data), ("method", 0, method), ("map", 1, shift), ("idea", 2, idea), ("goal", 2, goal),
                ("run", 3, evidence), ("goal", 4, review), ("overview", 5, overview), ("audit", 5, audit)]
    for key, turn, record in authored:
        identity = "weave-bot-run-" + _key(token, f"task-{key}-{turn}")
        # Resuming an interrupted install must not queue a completed example again.
        try:
            existing = bot_dispatches.view(ID, identity=identity)
        except workspace.WorkspaceError as exc:
            if exc.status != 404:
                raise
            existing = None
        if not existing:
            bot_dispatches.start(ID, "weave-showcase-" + token, [{"id": identity, "featureId": bots[key],
                "task": REQUESTS[turn], "publicTask": REQUESTS[turn],
                "requestId": _key(token, f"message-{turn}"), "acceptance": "可打开并回查本轮示范成果。"}])
        bot_dispatches.update(ID, identity, "completed", {"title": record["title"], "answer": record["text"], "recordId": record["id"]})
    features.cluster_bots(ID, bots["overview"], [bots["data"], bots["method"]])
    features.set_bot_archived(ID, bots["audit"], archived=True)
    projects.mutate(ID, lambda state: state["showcase"].update(version=VERSION, mae=[base, ma]))
