"""Project-local history for one-time assignments sent to native Bot workers."""
from contextlib import closing
from datetime import datetime, timezone
import json
import re
from uuid import NAMESPACE_URL, uuid4, uuid5

import bot_activity
import experiment_acceptance
import features
import project_flow
import project_service
import workspace


TERMINAL = frozenset({"completed", "blocked", "needs_follow_up", "incomplete",
                      "failed", "cancelled", "interrupted"})
IDENTITY = re.compile(r"weave-bot-run-[0-9a-f]{32}")
CARD_LINK_FIELDS = ("parentId", "dependsOn", "relatedIds")
DETAIL_COLUMNS = """id, feature, bot_name, parent_session, task, status, title, answer,
                    record_id, detail, created_at, updated_at"""
PREVIEW_COLUMNS = """id, feature, bot_name, parent_session, substr(task,1,180), status, title, '',
                     record_id, '', created_at, updated_at"""


def _time():
    return datetime.now(timezone.utc).isoformat()


def _ensure(db):
    project_flow.ensure(db)
    db.execute("""CREATE TABLE IF NOT EXISTS labweave_bot_dispatches(
        project TEXT NOT NULL, id TEXT NOT NULL, feature TEXT NOT NULL, bot_name TEXT NOT NULL,
        parent_session TEXT NOT NULL, task TEXT NOT NULL, status TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '', answer TEXT NOT NULL DEFAULT '',
        record_id TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        PRIMARY KEY(project,id))""")
    db.execute("""CREATE INDEX IF NOT EXISTS labweave_bot_dispatch_project_time
        ON labweave_bot_dispatches(project, updated_at DESC)""")
    db.execute("""CREATE TABLE IF NOT EXISTS labweave_bot_canvas_drafts(
        project TEXT NOT NULL, dispatch TEXT NOT NULL, card TEXT NOT NULL,
        title TEXT NOT NULL, body TEXT NOT NULL, category TEXT NOT NULL, updated_at TEXT NOT NULL,
        PRIMARY KEY(project,dispatch,card))""")
    db.execute("""CREATE TABLE IF NOT EXISTS labweave_bot_dispatch_links(
        project TEXT NOT NULL, dispatch TEXT NOT NULL, request_id TEXT NOT NULL,
        dependencies TEXT NOT NULL, policy_version INTEGER, PRIMARY KEY(project,dispatch))""")
    db.execute("""CREATE TABLE IF NOT EXISTS labweave_bot_draft_media(
        project TEXT NOT NULL, dispatch TEXT NOT NULL, card TEXT NOT NULL,
        media TEXT NOT NULL, PRIMARY KEY(project,dispatch,card))""")


def start(project, parent, jobs):
    if not isinstance(parent, str) or not parent or len(parent) > 160 or not isinstance(jobs, list) or not 1 <= len(jobs) <= 3:
        raise workspace.WorkspaceError(400, "需要发起对话和一至三项 Bot 任务。")
    bots = {item["id"]: item for item in features.list_features(project, project)
            if item.get("paradigm") and not item.get("archived")}
    now = _time()
    pending = []
    for job in jobs:
        if not isinstance(job, dict):
            raise workspace.WorkspaceError(400, "无效的分派任务。")
        identity, fid, task = job.get("id"), job.get("featureId"), workspace.text(job.get("task"), 8000)
        if not isinstance(identity, str) or not IDENTITY.fullmatch(identity) or not isinstance(fid, str) or fid not in bots or not task:
            raise workspace.WorkspaceError(400, "请提供本项目已有 Bot 和具体任务。")
        request = workspace.text(job.get("requestId"), 200)
        dependencies = job.get("dependsOn", [])
        if not isinstance(dependencies, list) or len(dependencies) > 12 or any(
                not isinstance(dep, str) or not IDENTITY.fullmatch(dep) for dep in dependencies):
            raise workspace.WorkspaceError(400, "无效的前置任务。")
        version = job.get("policyVersion")
        if version is not None and (type(version) is not int or version < 0):
            raise workspace.WorkspaceError(400, "无效的项目规则版本。")
        acceptance = workspace.text(job.get("acceptance"), 1600)
        public_task = workspace.text(job.get("publicTask"), 1000)
        retry = job.get("retryOf")
        if retry is not None and (not isinstance(retry, str) or not IDENTITY.fullmatch(retry)):
            raise workspace.WorkspaceError(400, "无效的原任务引用。")
        pending.append((identity, fid, task, request, dependencies, version, acceptance, public_task,
                        retry, job.get("requiresExecution") is True, workspace.text(job.get("workKey"), 100),
                        job.get("expectedOutputs"), job.get("metricChecks"), job.get("evaluation")))
    with closing(workspace.database()) as db, db:
        _ensure(db)
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM projects WHERE id=?", (project,)).fetchone() is None:
            raise workspace.WorkspaceError(404, "项目不存在。")
        current_version = project_flow.current_version(db, project)
        for (identity, fid, task, request, dependencies, version, acceptance, public_task,
             retry, requires_execution, work_key, expected_outputs, metric_checks, evaluation) in pending:
            if retry and not db.execute("""SELECT 1 FROM labweave_bot_dispatches
                    WHERE project=? AND id=? AND parent_session=? AND feature=?
                      AND status NOT IN ('queued','running','completed')""", (project, retry, parent, fid)).fetchone():
                raise workspace.WorkspaceError(409, "原任务不属于本对话的同一 Bot，或尚不具备重试条件。")
            prior = _queued(db, project, retry) if retry else {}
            protocol = prior.get("evaluationProtocol")
            if protocol and evaluation is not None:
                original = {key: protocol[key] for key in ("reference", "predictions", "minAccuracy")}
                if original != evaluation:
                    raise workspace.WorkspaceError(409, "续做沿用原验收协议。变更协议请创建新任务。")
            if evaluation is not None and not protocol:
                protocol = experiment_acceptance.freeze(project, evaluation)
            if protocol:
                if not requires_execution:
                    raise workspace.WorkspaceError(400, "独立验收需要工程运行。")
                files = expected_outputs if expected_outputs is not None else []
                if (not isinstance(files, list) or any(not isinstance(path, str) or not path.startswith("outputs/")
                        or len(path) > 400 for path in files)):
                    raise workspace.WorkspaceError(400, "必需文件必须使用 outputs 下的路径。")
                expected_outputs = list(dict.fromkeys([*prior.get("expectedOutputs", []), *files]))
                if len(expected_outputs) > 12:
                    raise workspace.WorkspaceError(400, "每项任务最多要求 12 个文件。")
            if request and work_key and db.execute("""SELECT 1 FROM labweave_project_flow
                WHERE project=? AND kind='task' AND event_key LIKE '%:queued'
                  AND json_extract(payload,'$.sessionId')=? AND json_extract(payload,'$.requestId')=?
                  AND json_extract(payload,'$.workKey')=?
                  AND json_extract(payload,'$.taskId') NOT IN (?,?)
                  AND NOT EXISTS (SELECT 1 FROM labweave_project_flow newer
                    WHERE newer.project=labweave_project_flow.project AND newer.kind='task'
                      AND json_extract(newer.payload,'$.retryOf')=json_extract(labweave_project_flow.payload,'$.taskId'))
                LIMIT 1""", (project, parent, request, work_key, identity, retry or "")).fetchone():
                raise workspace.WorkspaceError(409, "这项交付已分派，请复用原任务。")
            if version is not None and version != current_version:
                raise workspace.WorkspaceError(409, "项目规则有更新，请同步后重新分派。")
            if request and db.execute("""SELECT 1 FROM labweave_project_flow
                    WHERE project=? AND event_key=? AND kind='withdrawn'""",
                                      (project, f"input:{parent}:{request}")).fetchone():
                raise workspace.WorkspaceError(409, "发起消息已撤回，请用更新后的要求重新分派。")
            for dep in dependencies:
                valid = db.execute("""SELECT 1 FROM labweave_bot_dispatches AS task
                    JOIN labweave_bot_dispatch_links AS link ON task.project=link.project AND task.id=link.dispatch
                    WHERE task.project=? AND task.id=? AND task.parent_session=?
                    AND task.status='completed' AND EXISTS (SELECT 1 FROM entities e
                        WHERE e.project=task.project AND e.kind=task.feature AND e.id=task.record_id)
                      AND link.request_id=? AND link.policy_version=?""",
                    (project, dep, parent, request, current_version)).fetchone()
                if not request or not valid:
                    raise workspace.WorkspaceError(409, "前置任务尚未在本次请求中完成。")
            if project_flow.changed_prerequisites(db, project, dependencies):
                raise workspace.WorkspaceError(409, "前置成果已更新或撤回，请先重新核对。")
            db.execute("""INSERT INTO labweave_bot_dispatches
                (project,id,feature,bot_name,parent_session,task,created_at,updated_at,status)
                VALUES(?,?,?,?,?,?,?,?,'queued') ON CONFLICT(project,id) DO NOTHING""",
                       (project, identity, fid, bots[fid]["label"], parent, task, now, now))
            if request:
                db.execute("""INSERT INTO labweave_bot_dispatch_links VALUES(?,?,?,?,?)
                    ON CONFLICT(project,dispatch) DO NOTHING""",
                           (project, identity, request, json.dumps(dependencies), version))
            project_flow.append(db, project, identity + ":queued", "task",
                                {"taskId": identity, "requestId": request, "sessionId": parent,
                                 "botId": fid, "status": "queued", "text": public_task or task[:1000],
                                 **({"publicTask": public_task} if public_task else {}),
                                 **({"acceptance": acceptance} if acceptance else {}),
                                 **({"expectedOutputs": expected_outputs} if expected_outputs else {}),
                                 **({"metricChecks": metric_checks} if metric_checks else {}),
                                 **({"evaluationProtocol": protocol, "evaluationPolicyVersion": current_version} if protocol else {}),
                                 **({"workKey": work_key} if work_key else {}),
                                 **({"retryOf": retry} if retry else {}),
                                 **({"requiresExecution": True} if requires_execution else {})})
    return {"accepted": True}


def _queued(db, project, identity):
    row = db.execute("SELECT payload FROM labweave_project_flow WHERE project=? AND event_key=?",
                     (project, identity + ":queued")).fetchone()
    return json.loads(row[0]) if row else {}


def _evaluation(db, project, identity):
    row = db.execute("""SELECT payload FROM labweave_project_flow WHERE project=? AND event_key LIKE ?
        ORDER BY seq DESC LIMIT 1""", (project, identity + ":evaluation:%")).fetchone()
    return json.loads(row[0]) if row else None


def verify_execution(project, identity, paths=None, *, reuse=False):
    if not isinstance(identity, str) or not IDENTITY.fullmatch(identity):
        raise workspace.WorkspaceError(400, "无效的工程任务。")
    if not reuse and (not isinstance(paths, list) or len(paths) > 1024 or any(not isinstance(path, str) for path in paths)):
        raise workspace.WorkspaceError(400, "缺少本次工程运行的文件证据。")
    with closing(workspace.database()) as db, db:
        _ensure(db)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT status,feature,parent_session FROM labweave_bot_dispatches
                            WHERE project=? AND id=?""", (project, identity)).fetchone()
        job = _queued(db, project, identity)
        protocol = job.get("evaluationProtocol")
        if not row or row[0] not in ("queued", "running") or not protocol:
            return None
        feature, session = row[1:]
        current = project_flow.current_version(db, project)
        if current != job["evaluationPolicyVersion"]:
            raise workspace.WorkspaceError(409, "项目规则已变化，请重新分派后再验收。")
        if reuse:
            previous = job.get("retryOf")
            if not previous:
                return None
            prior_status = db.execute("""SELECT status FROM labweave_bot_dispatches
                WHERE project=? AND id=? AND feature=? AND parent_session=?""",
                                      (project, previous, feature, session)).fetchone()
            prior = _queued(db, project, previous)
            evidence = _evaluation(db, project, previous)
            links = db.execute("""SELECT dependencies FROM labweave_bot_dispatch_links
                WHERE project=? AND dispatch IN (?,?)""", (project, identity, previous)).fetchall()
            if (not prior_status or prior_status[0] != "interrupted" or not evidence
                    or prior.get("evaluationPolicyVersion") != current or prior.get("evaluationProtocol") != protocol
                    or any(json.loads(link[0]) for link in links) or not evidence.get("receipt")
                    or not experiment_acceptance.still_valid(project, protocol, evidence["evaluation"])
                    or not set(job.get("expectedOutputs", [])).issubset(evidence["evaluation"]["sha256"])):
                return None
            result = {"receipt": evidence["receipt"], "evaluation": evidence["evaluation"], "reusedFrom": previous}
        else:
            receipt = bot_activity.execution_receipt(project, {"featureId": feature, "taskId": identity, "paths": paths})
            verdict = experiment_acceptance.evaluate(project, protocol, paths, job.get("expectedOutputs", []), receipt)
            result = {"receipt": receipt, "evaluation": verdict}
        project_flow.append(db, project, identity + ":evaluation:" + uuid4().hex, "evaluation",
                            {"taskId": identity, "sessionId": session, "botId": feature, **result})
        return result


def update(project, identity, status, result):
    if (not isinstance(identity, str) or not IDENTITY.fullmatch(identity) or not isinstance(status, str)
            or (status != "running" and status not in TERMINAL) or not isinstance(result, dict)):
        raise workspace.WorkspaceError(400, "无效的 Bot 任务状态。")
    detail = next((text for key in ("archiveError", "retirementError", "detail", "reason")
                   if (text := workspace.text(result.get(key), 1600))), "")
    with closing(workspace.database()) as db, db:
        _ensure(db)
        db.execute("BEGIN IMMEDIATE")
        version = result.get("policyVersion")
        link = db.execute("SELECT dependencies FROM labweave_bot_dispatch_links WHERE project=? AND dispatch=?",
                          (project, identity)).fetchone()
        if status == "completed" and link and project_flow.changed_prerequisites(db, project, json.loads(link[0])):
            status = "needs_follow_up"
            detail = "前置成果已变化，请重新核对。"
            result = {**result, "recordId": ""}
        if status == "completed" and version is not None and version != project_flow.current_version(db, project):
            status = "needs_follow_up"
            detail = "项目规则已更新，请核对阶段成果并重新分派。"
            result = {**result, "recordId": ""}
        queued = _queued(db, project, identity) if status == "completed" else {}
        protocol = queued.get("evaluationProtocol")
        if status == "completed" and protocol:
            evidence = _evaluation(db, project, identity)
            if (not evidence or not evidence["receipt"]
                    or queued["evaluationPolicyVersion"] != project_flow.current_version(db, project)
                    or not experiment_acceptance.still_valid(project, protocol, evidence["evaluation"])):
                status, detail = "needs_follow_up", "独立验收未通过，或验收后产物有变化。"
                result = {**result, "recordId": ""}
            else:
                result = {**result, "execution": evidence["receipt"]}
        if status == "completed" and not result.get("execution") and db.execute("""SELECT 1 FROM labweave_project_flow
                WHERE project=? AND event_key=? AND json_extract(payload,'$.requiresExecution')=1""",
                (project, identity + ":queued")).fetchone():
            status, detail = "needs_follow_up", "缺少本次运行的可核验交付。"
            result = {**result, "recordId": ""}
        if status == "running":
            changed = db.execute("""UPDATE labweave_bot_dispatches SET status=?,updated_at=?
                WHERE project=? AND id=? AND status='queued'""", (status, _time(), project, identity))
        else:
            changed = db.execute("""UPDATE labweave_bot_dispatches
                SET status=?,title=?,answer=?,record_id=?,detail=?,updated_at=?
                WHERE project=? AND id=? AND status IN ('queued','running')""",
                       (status, workspace.text(result.get("title"), 200), workspace.text(result.get("answer"), 16000),
                        workspace.text(result.get("recordId"), 160), detail, _time(), project, identity))
        if changed.rowcount:
            if status == "completed" and version is not None:
                db.execute("""UPDATE labweave_bot_dispatch_links SET policy_version=?
                    WHERE project=? AND dispatch=?""", (version, project, identity))
            fid, parent = db.execute("""SELECT feature,parent_session FROM labweave_bot_dispatches
                WHERE project=? AND id=?""", (project, identity)).fetchone()
            project_flow.append(db, project, identity + ":" + status, "task",
                                {"taskId": identity, "sessionId": parent, "botId": fid, "status": status,
                                 "text": workspace.text(result.get("answer"), 1400) or detail,
                                 "recordId": workspace.text(result.get("recordId"), 160),
                                 **({"execution": result["execution"]} if result.get("execution") else {})})
        else:
            existing = db.execute("""SELECT status,detail FROM labweave_bot_dispatches
                WHERE project=? AND id=?""", (project, identity)).fetchone()
            if not existing:
                raise workspace.WorkspaceError(404, "未找到本项目的 Bot 任务。")
            status, detail = existing
    return {"ok": True, "status": status, **({"detail": detail} if detail else {})}


def _present(row, bots):
    identity, fid, original, parent, task, status, title, answer, record, detail, created, updated = row
    bot = bots.get(fid)
    cluster = bots.get(bot.get("clusterParent")) if bot else None
    return {"id": identity, "featureId": fid, "botLabel": bot["label"] if bot else original,
            "clusterId": cluster["id"] if cluster else None, "clusterLabel": cluster["label"] if cluster else None,
            "parentSessionId": parent, "status": status, "task": task, "title": title, "answer": answer,
            "recordId": record, "detail": detail, "createdAt": created, "updatedAt": updated,
            "botState": "removed" if bot is None else "archived" if bot.get("archived") else "active"}


def _draft_links(project, feature, identity, card, entries, args):
    prefix = f"draft:{identity}:"
    siblings = [{"id": prefix + key, **json.loads(row[3] or "{}")} for key, row in entries.items()
                if key != card]
    existing = json.loads(entries[card][3] or "{}") if card in entries else {}
    edited = set(args).intersection(CARD_LINK_FIELDS)
    links = {field: args.get(field, existing.get(field)) for field in CARD_LINK_FIELDS
             if field in edited or field in existing}
    if not edited:
        return links

    if links.get("parentId") is None:
        links.pop("parentId", None)
    state = project_service.project(workspace.snapshot(), project)
    rails = project_service._canvas_link_rails(project, feature)
    candidates = [*siblings, *project_service._canvas_link_records(state, rails)]
    project_service._check_canvas_direction(
        {"id": prefix + card, **links}, state, feature, candidates, False, edited=edited,
    )
    available = {entry["id"] for entry in candidates}
    for field in ("dependsOn", "relatedIds"):
        if field in edited:
            ids = links[field]
            if not isinstance(ids, list) or len(ids) > 12 or any(
                    not isinstance(target, str) or target not in available for target in ids):
                raise workspace.WorkspaceError(400, "草稿连线只能指向本次任务的草稿，或当前 Bot 和同一聚类中已保存的卡片。")
            links[field] = list(dict.fromkeys(ids))
    return links


def _canvas_records(db, project, rails):
    slots = ",".join("?" for _ in rails)
    return [json.loads(body) for body, in db.execute(
        f"SELECT body FROM entities WHERE project=? AND kind IN ({slots}) ORDER BY kind,position",
        (project, *rails),
    )]


def publish_draft(project, identity, args):
    if not isinstance(identity, str) or not IDENTITY.fullmatch(identity) or not isinstance(args, dict):
        raise workspace.WorkspaceError(400, "无效的 Bot 分派草稿。")
    card = args.get("key")
    title = workspace.text(args.get("title"), 200)
    body = workspace.text(args.get("text"), 8000)
    category = workspace.text(args.get("category"), 80)
    if not isinstance(card, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", card) or not title or not body:
        raise workspace.WorkspaceError(400, "请填写草稿的标识、标题和内容。")
    media = {
        "summary": "",
        "visualizations": [],
        "outputFiles": project_service.output_references(project, args["files"]) if "files" in args else [],
    }
    project_service._bot_record_fields(args, media)
    if "sources" in args:
        media["sources"] = project_service.record_sources(project, args["sources"])
    stamp = _time()
    with closing(workspace.database()) as db, db:
        _ensure(db)
        db.execute("BEGIN IMMEDIATE")
        job = db.execute("SELECT status,feature,parent_session FROM labweave_bot_dispatches WHERE project=? AND id=?",
                         (project, identity)).fetchone()
        if not job or job[0] not in ("queued", "running"):
            raise workspace.WorkspaceError(409, "只有工作中的 Bot 可以更新这项草稿。")
        entries = {key: (heading, text, group, stored_media) for key, heading, text, group, stored_media in db.execute(
            """SELECT d.card,d.title,d.body,d.category,m.media FROM labweave_bot_canvas_drafts d
                LEFT JOIN labweave_bot_draft_media m ON d.project=m.project AND d.dispatch=m.dispatch AND d.card=m.card
                WHERE d.project=? AND d.dispatch=?""", (project, identity))}
        if len(entries) >= 12 and card not in entries and card != "worker-result":
            raise workspace.WorkspaceError(400, "请更新本次任务已有的草稿。")
        if card != "worker-result":
            rails = project_service._canvas_link_rails(project, job[1])
            project_service.check_canvas_card_duplicate(
                {"title": title, "text": body}, _canvas_records(db, project, rails),
            )
        media.update(_draft_links(project, job[1], identity, card, entries, args))
        encoded = json.dumps(media, ensure_ascii=False)
        result = {"id": f"draft:{identity}:{card}", "files": media["outputFiles"]}
        if entries.get(card) == (title, body, category, encoded):
            return result
        db.execute("""INSERT INTO labweave_bot_canvas_drafts VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(project,dispatch,card) DO UPDATE SET title=excluded.title,body=excluded.body,
            category=excluded.category,updated_at=excluded.updated_at""",
                   (project, identity, card, title, body, category, stamp))
        db.execute("""INSERT INTO labweave_bot_draft_media VALUES(?,?,?,?)
            ON CONFLICT(project,dispatch,card) DO UPDATE SET media=excluded.media""",
                   (project, identity, card, encoded))
        project_flow.append(db, project, identity + ":" + card + ":" + stamp, "progress",
                            {"taskId": identity, "sessionId": job[2], "botId": job[1], "draftId": card,
                             "title": title, "text": body[:1400], "files": media["outputFiles"],
                             "charts": [{key: chart[key] for key in ("title", "xLabel", "yLabel", "type")}
                                        for chart in media["visualizations"]]})
    return result


def _publication_input(db, project, identity, parent):
    job = db.execute("""SELECT feature,bot_name,status,record_id,title,answer,updated_at
        FROM labweave_bot_dispatches WHERE project=? AND id=? AND parent_session=?""",
                     (project, identity, parent)).fetchone()
    if not job:
        raise workspace.WorkspaceError(404, "未找到由此项目对话发起的 Bot 任务。")
    rows = db.execute("""SELECT d.card,d.title,d.body,d.category,d.updated_at,m.media
        FROM labweave_bot_canvas_drafts d LEFT JOIN labweave_bot_draft_media m
        ON d.project=m.project AND d.dispatch=m.dispatch AND d.card=m.card
        WHERE d.project=? AND d.dispatch=? ORDER BY d.card""", (project, identity)).fetchall()
    link = db.execute("""SELECT request_id,policy_version FROM labweave_bot_dispatch_links
        WHERE project=? AND dispatch=?""", (project, identity)).fetchone()
    return job, rows, link


def _published_result(project, identity, feature, record):
    if not record:
        return None
    with closing(workspace.database()) as db:
        refs = db.execute("""SELECT id,json_extract(body,'$.publishedDraftId') FROM entities
            WHERE project=? AND kind=? AND json_extract(body,'$.dispatchId')=?""",
                          (project, feature, identity)).fetchall()
    if any(identity == record for identity, _ in refs):
        return {"recordId": record,
                "cardIds": {draft: identity for identity, draft in refs if draft and identity != record}}
    return None


def promote_drafts(project, identity, parent, selection=None, *, final=None):
    if not isinstance(identity, str) or not IDENTITY.fullmatch(identity) or not isinstance(parent, str) or not parent:
        raise workspace.WorkspaceError(400, "需要原分派和发起对话。")
    if selection is not None and (not isinstance(selection, list) or len(selection) > 12 or
                                  any(not isinstance(target, str) for target in selection)):
        raise workspace.WorkspaceError(400, "请提供本次任务返回的草稿引用。")
    with closing(workspace.database()) as db:
        _ensure(db)
        original = _publication_input(db, project, identity, parent)
        requires_execution = db.execute("""SELECT 1 FROM labweave_project_flow
            WHERE project=? AND event_key=? AND json_extract(payload,'$.requiresExecution')=1""",
                                         (project, identity + ":queued")).fetchone()
    job, rows, link = original
    feature, bot, status, previous_record, title, answer, _ = job
    if status == "completed":
        published = _published_result(project, identity, feature, previous_record)
        if published:
            return published
    if requires_execution and not (final or {}).get("execution"):
        raise workspace.WorkspaceError(409, "工程任务须通过实际运行验收后才能发布正式交付。")
    permitted = {"queued", "running"} if final is not None else {"needs_follow_up"}
    if status not in permitted or previous_record:
        raise workspace.WorkspaceError(409, "当前任务状态无法发布草稿。")
    bot_config = next((item for item in features.list_features(project, project)
                       if item["id"] == feature and item.get("paradigm") and not item.get("archived")), None)
    if not bot_config:
        raise workspace.WorkspaceError(404, "找不到接收正式卡片的活动 Bot。")
    prefix = f"draft:{identity}:"
    summary_id = prefix + "worker-result"
    drafts = {prefix + key: {
        "title": label, "text": text, "ts": stamp, **({"category": category} if category else {}),
        **json.loads(media or "{}"),
    } for key, label, text, category, stamp, media in rows}
    if summary_id not in drafts:
        raise workspace.WorkspaceError(409, "这次分派没有可发布的交付汇总。")
    summary = drafts[summary_id]
    execution = (final or {}).get("execution")
    if execution:
        files = {item["path"]: item for item in [*summary.get("outputFiles", []), *execution["files"]]}
        summary["outputFiles"] = list(files.values())
    summary["text"] = workspace.text((final or {}).get("answer"), 16000) or answer or summary["text"]
    summary["title"] = workspace.text((final or {}).get("title"), 200) or title or summary["title"]
    # Accept a card key or the full ID returned by the draft tool, scoped to this dispatch.
    pending = [summary_id, *(prefix + key if prefix + key in drafts else key for key in (selection or ()))]
    chosen = {}
    while pending:
        target = pending.pop()
        if target in chosen:
            continue
        if target not in drafts:
            raise workspace.WorkspaceError(400, "正式发布只能转换同次分派中已保存的草稿。")
        draft = drafts[target]
        chosen[target] = draft
        related = [draft.get("parentId"), *draft.get("dependsOn", []), *draft.get("relatedIds", [])]
        pending.extend(ref for ref in related if isinstance(ref, str) and ref.startswith("draft:"))
    if len(chosen) < 2:
        raise workspace.WorkspaceError(409, "找不到要转为正式记录的明细草稿。")

    mapping = {key: "n_" + uuid5(NAMESPACE_URL, f"weave:{project}:{key}").hex for key in chosen}
    link_rails = project_service._canvas_link_rails(project, feature)
    ordered = sorted(chosen, key=lambda key: (key == summary_id, chosen[key]["ts"], key))

    def operation(state):
        records = state["rails"].setdefault(feature, [])
        if any(entry["id"] in mapping.values() for entry in records):
            raise workspace.WorkspaceError(409, "这次分派已发布过正式卡片。")
        existing = project_service._canvas_link_records(state, link_rails)
        new_entries = []
        for key in ordered:
            entry = {**chosen[key], "id": mapping[key], "source": bot,
                     "dispatchId": identity, "publishedDraftId": key}
            if "parentId" in entry:
                entry["parentId"] = mapping.get(entry["parentId"], entry["parentId"])
            for field in ("dependsOn", "relatedIds"):
                if field in entry:
                    entry[field] = [mapping.get(value, value) for value in entry[field]]
            if "sources" in entry:
                entry["sources"] = project_service.record_sources(project, entry["sources"], state)
            if key == summary_id and (final or {}).get("elements"):
                project_service._entry_elements({"elements": final["elements"]}, entry, bot_config.get("extension"), records)
            project_service.check_canvas_card_duplicate(entry, existing)
            project_service.check_canvas_card_duplicate(entry, new_entries, same_task=True)
            new_entries.append(entry)
        candidates = [*existing, *new_entries]
        for entry in new_entries:
            fields = set(entry).intersection(CARD_LINK_FIELDS)
            project_service._check_canvas_direction(entry, state, feature, candidates, False, edited=fields)
        # Apply symmetric associations using the full proposed graph so a later
        # card's update cannot erase backlinks from an earlier one.
        pairs = {entry["id"]: set(entry.get("relatedIds", [])) for entry in new_entries}
        for source, targets in list(pairs.items()):
            for target in targets:
                if target in pairs:
                    pairs[target] = pairs[target] | {source}
        for entry in new_entries:
            targets = pairs[entry["id"]]
            if targets:
                project_service._entry_relations({"relatedIds": sorted(targets)}, entry, candidates)
        records.extend(new_entries)
        return {"recordId": mapping[summary_id],
                "cardIds": {key: mapping[key] for key in ordered if key != summary_id}}

    def commit(db):
        if _publication_input(db, project, identity, parent) != original:
            raise workspace.WorkspaceError(409, "任务或草稿已有更新，请重新读取后发布。")
        if project_service._canvas_link_rails(project, feature) != link_rails:
            raise workspace.WorkspaceError(409, "Bot 聚类已变化，请重新核对连线。")
        if link:
            request_id, version = link
            dependencies = db.execute("SELECT dependencies FROM labweave_bot_dispatch_links WHERE project=? AND dispatch=?",
                                      (project, identity)).fetchone()
            if dependencies and project_flow.changed_prerequisites(db, project, json.loads(dependencies[0])):
                raise workspace.WorkspaceError(409, "前置成果已变化，请核对后再发布。")
            if version is not None and project_flow.current_version(db, project) != version:
                raise workspace.WorkspaceError(409, "项目规则已更新，请核对阶段成果后继续。")
            if db.execute("""SELECT 1 FROM labweave_project_flow WHERE project=? AND event_key=? AND kind='withdrawn'""",
                          (project, f"input:{parent}:{request_id}")).fetchone():
                raise workspace.WorkspaceError(409, "发起消息已撤回，不能发布这次交付。")
        db.execute("""UPDATE labweave_bot_dispatches SET status='completed',record_id=?,title=?,answer=?,detail='',updated_at=?
            WHERE project=? AND id=?""",
                   (mapping[summary_id], summary["title"], summary["text"], _time(), project, identity))
        project_flow.append(db, project, identity + ":completed", "task",
                            {"taskId": identity, "sessionId": parent, "botId": feature, "status": "completed",
                             "recordId": mapping[summary_id], "text": summary["text"][:1400],
                             **({"execution": final["execution"]} if final and final.get("execution") else {})})
        project_flow.record_change(db, project, feature, {**summary, "id": mapping[summary_id],
                                   "taskId": identity, "status": "completed"}, "saved")

    try:
        return project_service.mutate(project, operation, before_commit=commit)
    except workspace.WorkspaceError as error:
        if error.status == 409:
            published = _published_result(project, identity, feature, mapping[summary_id])
            if published:
                return published
        raise


def _paper_card(activity, bot, status, names):
    phase = {"running": "进行中", "completed": "已完成", "failed": "失败", "cancelled": "已停止"}[activity["status"]]
    count = activity.get("count")
    summary = f"{phase}，返回 {count} 条候选" if count is not None else phase
    return {"id": f"paper-activity:{activity['id']}", "title": activity.get("label", "搜索论文") + " · " + activity["query"],
            "text": "\n".join([summary, *(f"- {title}" for title in activity["titles"])]),
            "summary": summary, "category": "论文检索", "ts": activity["ts"], "paperActivity": activity,
            "canvasDraft": True, "dispatchStatus": status, "canvasRail": bot,
            **({"canvasGroup": names[bot]} if len(names) > 1 else {})}


def canvas(project, feature):
    project_bots = features.list_features(project, project)
    bot_sessions = {bot["botSessionId"]: bot["label"] for bot in project_bots if bot.get("botSessionId")}
    members = [bot for bot in project_bots
               if bot["id"] == feature or bot.get("clusterParent") == feature]
    if not members or not any(bot["id"] == feature and bot.get("paradigm") for bot in members):
        raise workspace.WorkspaceError(404, "未找到这个 Bot。")
    names = {bot["id"]: bot["label"] for bot in members}
    slots = ",".join("?" for _ in names)
    with closing(workspace.database()) as db:
        _ensure(db)
        db.execute("BEGIN")
        columns = "id,feature,status,task,title,answer,updated_at,record_id,detail,created_at,parent_session"
        canvas_jobs = db.execute(f"""SELECT {columns}
            FROM labweave_bot_dispatches WHERE project=? AND feature IN ({slots}) AND record_id=''
            ORDER BY (status IN ('queued','running')) DESC,updated_at DESC LIMIT 30""",
                                 (project, *names)).fetchall()
        delivered_jobs = db.execute(f"""SELECT {columns} FROM labweave_bot_dispatches AS job
            WHERE project=? AND feature IN ({slots}) AND record_id<>'' AND EXISTS (
                SELECT 1 FROM labweave_bot_canvas_drafts AS draft
                WHERE draft.project=job.project AND draft.dispatch=job.id AND draft.card<>'worker-result'
                UNION ALL SELECT 1 FROM labweave_project_flow activity
                    WHERE activity.project=job.project AND activity.kind='paper-activity'
                      AND json_extract(activity.payload,'$.taskId')=job.id)
            ORDER BY updated_at DESC""", (project, *names)).fetchall()
        canvas_jobs += delivered_jobs
        own_jobs = db.execute(f"""SELECT {columns} FROM labweave_bot_dispatches
            WHERE project=? AND feature=?
            ORDER BY (status IN ('queued','running')) DESC,updated_at DESC LIMIT 30""",
                              (project, feature)).fetchall()
        saved = _canvas_records(db, project, names)
        published = {entry["publishedDraftId"]: entry["id"] for entry in saved if entry.get("publishedDraftId")}
        saved_content = {entry["id"]: project_service.canvas_card_content(entry) for entry in saved}
        matching = {content: entry_id for entry_id, content in saved_content.items() if content[1]}
        canvas_ids = {job[0] for job in canvas_jobs}
        own_ids = {job[0] for job in own_jobs}
        jobs = {job[0]: job for job in [*canvas_jobs, *own_jobs]}
        followups = {}
        if own_ids:
            select_ids = ",".join("?" for _ in own_ids)
            rows = db.execute(f"""SELECT payload FROM labweave_project_flow
                WHERE project=? AND kind='input'
                AND json_extract(payload,'$.followUpOf') IN ({select_ids})
                ORDER BY seq DESC LIMIT 90""", (project, *own_ids))
            for payload, in rows:
                item = json.loads(payload)
                followups.setdefault(item["followUpOf"], []).append(item)
        items = []
        messages = []
        for identity, bot, status, task, title, answer, stamp, record, detail, created, parent in jobs.values():
            drafts = db.execute("""SELECT d.card,d.title,d.body,d.category,d.updated_at,m.media
                FROM labweave_bot_canvas_drafts d LEFT JOIN labweave_bot_draft_media m
                ON d.project=m.project AND d.dispatch=m.dispatch AND d.card=m.card
                WHERE d.project=? AND d.dispatch=? ORDER BY d.updated_at DESC,d.card""",
                                (project, identity)).fetchall()
            queued = db.execute("SELECT payload FROM labweave_project_flow WHERE project=? AND event_key=?",
                                (project, identity + ":queued")).fetchone()
            queued_payload = json.loads(queued[0]) if queued else {}
            public_task = queued_payload.get("publicTask") or task
            heading = title or public_task.splitlines()[0][:120]
            final = {"id": f"draft:{identity}:final:result", "title": heading, "text": answer or detail,
                     "ts": stamp, "canvasDraft": True, "dispatchStatus": status, "canvasRail": bot,
                     "recordId": record}
            cards = [{"id": f"draft:{identity}:{card}", "title": label, "text": body,
                      "category": category, "ts": updated, "canvasDraft": True, "dispatchStatus": status,
                      **json.loads(media or "{}"), "canvasRail": bot,
                      **({"canvasGroup": names[bot]} if len(names) > 1 else {})}
                     for card, label, body, category, updated, media in drafts]
            cards.extend(_paper_card(activity, bot, status, names)
                         for activity in project_flow.paper_activities(db, project, task=identity))
            origin = db.execute("""SELECT link.request_id,flow.kind,flow.payload,link.dependencies,previous.record_id
                FROM labweave_bot_dispatch_links AS link
                LEFT JOIN labweave_project_flow AS flow ON flow.project=link.project
                AND flow.event_key='input:'||?||':'||link.request_id
                LEFT JOIN labweave_bot_dispatches AS previous ON previous.project=link.project AND flow.kind='input'
                AND previous.id=json_extract(flow.payload,'$.followUpOf') AND previous.feature=?
                AND previous.parent_session=?
                WHERE link.project=? AND link.dispatch=?""", (parent, bot, parent, project, identity)).fetchone()
            if identity in own_ids:
                source = json.loads(origin[2]) if origin and origin[1] == "input" else {}
                acceptance = queued_payload.get("acceptance", "")
                dependency_titles = []
                for dependency in json.loads(origin[3]) if origin else []:
                    previous = db.execute("SELECT title,task FROM labweave_bot_dispatches WHERE project=? AND id=?",
                                          (project, dependency)).fetchone()
                    if previous:
                        dependency_titles.append(previous[0] or previous[1].splitlines()[0][:120])
                messages.append({**final, "id": f"draft:{identity}:overview", "title": "收到项目分派",
                                 "text": public_task, "ts": created, "recordId": "", "taskOverview": True,
                                 "dispatchId": identity, "taskTitle": title, "parentSessionId": parent,
                                 "originBotLabel": bot_sessions.get(parent, ""),
                                 "sourceMessageId": origin[0] if origin and origin[1] != "withdrawn" else "",
                                 "sourceWithdrawn": bool(origin and origin[1] == "withdrawn"),
                                 "acceptance": acceptance, "dependencyTitles": dependency_titles,
                                 "sourceText": source.get("text", ""), "followUpOf": source.get("followUpOf", "")})
                messages.extend({"id": item["messageId"], "text": item["text"], "ts": item["createdAt"],
                                 "dispatchId": identity, "taskFollowUp": True,
                                 "parentSessionId": parent, "sourceMessageId": item["messageId"]}
                                for item in reversed(followups.get(identity, [])) if item.get("createdAt"))
                final_card = next((card for card in cards if card["id"] == f"draft:{identity}:worker-result"), {})
                messages.extend({**card, "dispatchId": identity, "recordId": published.get(card["id"], "")} for card in cards
                                if status not in TERMINAL or card is not final_card)
                if status in TERMINAL:
                    messages.append({**final_card, **final, "taskResult": True, "dispatchId": identity})
            if identity not in canvas_ids:
                continue
            if record:
                cards = [card for card in cards if card["id"] != f"draft:{identity}:worker-result"]
            elif not cards:
                cards.append({**final, "id": f"draft:{identity}:overview", "text": answer or public_task})
            elif answer and status in ("needs_follow_up", "completed") and all(card["text"] != answer for card in cards):
                cards.insert(0, final)
            for card in cards:
                if len(names) > 1:
                    card["canvasGroup"] = names[bot]
                card["recordId"] = published.get(card["id"], "")
                if not card["recordId"]:
                    content = project_service.canvas_card_content(card)
                    if content[1] and content[1] == saved_content.get(record, ("", ""))[1]:
                        card["duplicateOf"] = record
                    elif content in matching:
                        card["duplicateOf"] = matching[content]
                card["taskRecordId"] = record
                card["previousTaskRecordId"] = (origin[4] or "") if origin else ""
            items.extend(cards)
        for bot in names:
            items.extend(_paper_card(activity, bot, activity["status"], names)
                         for activity in project_flow.paper_activities(db, project, bot=bot))
    return {"active": sum(job[2] in ("queued", "running") for job in canvas_jobs), "drafts": items, "messages": messages}


def conversation_activity(projects):
    """Return only the current activity and newest reportable outcome of each Bot."""
    if not projects:
        return []
    placeholders = ",".join("?" for _ in projects)
    with closing(workspace.database()) as db:
        rows = db.execute(f"""WITH ranked AS (
            SELECT project, feature, id, status, updated_at,
                   status IN ('queued','running') AS active,
                   ROW_NUMBER() OVER (
                       PARTITION BY project, feature, status IN ('queued','running')
                       ORDER BY updated_at DESC, rowid DESC
                   ) AS position
            FROM labweave_bot_dispatches
            WHERE project IN ({placeholders})
              AND status IN ('queued','running','completed','failed','blocked','incomplete','interrupted')
        )
        SELECT project, feature, id, status, updated_at FROM ranked WHERE position=1""", projects)
        return [{"project": project, "feature": feature, "id": identity, "status": status,
                 "time": int(datetime.fromisoformat(updated).timestamp() * 1000)}
                for project, feature, identity, status, updated in rows]


def conversation_finding(project, session):
    with closing(workspace.database()) as db:
        _ensure(db)
        row = db.execute("""SELECT j.bot_name,d.title,d.body,m.media
            FROM labweave_bot_dispatches j JOIN labweave_bot_canvas_drafts d
              ON d.project=j.project AND d.dispatch=j.id
            JOIN labweave_bot_draft_media m ON m.project=d.project AND m.dispatch=d.dispatch AND m.card=d.card
            WHERE j.project=? AND j.parent_session=? AND j.status='running'
              AND d.card<>'worker-result'
            ORDER BY d.updated_at DESC,d.rowid DESC LIMIT 1""", (project, session)).fetchone()
        if not row:
            planned = db.execute("""SELECT d.bot_name,json_extract(f.payload,'$.publicTask'),
                                                  json_extract(f.payload,'$.acceptance')
                FROM labweave_bot_dispatches d JOIN labweave_project_flow f
                  ON f.project=d.project AND f.event_key=d.id || ':queued'
                WHERE d.project=? AND d.parent_session=? AND d.status IN ('queued','running')
                  AND json_extract(f.payload,'$.publicTask') IS NOT NULL
                ORDER BY d.rowid DESC LIMIT 1""", (project, session)).fetchone()
            if planned:
                return {"bot": planned[0], "title": planned[1], "summary": planned[2] or "",
                        "sources": [], "planned": True}
    if row:
        media = json.loads(row[3])
        return {"bot": row[0], "title": row[1], "summary": media.get("summary") or row[2][:240],
                "text": row[2], "sources": media.get("sources", [])}


def reference_candidates(project, query, feature=None, *, limit=12):
    with closing(workspace.database()) as db:
        _ensure(db)
        rows = db.execute("""SELECT id,feature,bot_name,COALESCE(NULLIF(title,''),task)
            FROM labweave_bot_dispatches WHERE project=? AND (? IS NULL OR feature=?)
            AND instr(lower(title || ' ' || task || ' ' || bot_name),?) > 0
            ORDER BY updated_at DESC,rowid DESC LIMIT ?""",
                          (project, feature, feature, query.lower(), limit))
        return [{"id": identity, "featureId": feature_id, "botName": name, "title": title}
                for identity, feature_id, name, title in rows]


def saved_review(project, session):
    """Read the latest dispatch group belonging to the initiating conversation."""
    with closing(workspace.database()) as db:
        _ensure(db)
        db.execute("BEGIN")
        group = db.execute("""SELECT l.request_id FROM labweave_bot_dispatches d
            LEFT JOIN labweave_bot_dispatch_links l ON l.project=d.project AND l.dispatch=d.id
            WHERE d.project=? AND d.parent_session=? ORDER BY d.rowid DESC LIMIT 1""",
            (project, session)).fetchone()
        if not group or not group[0]:
            return []
        if db.execute("SELECT 1 FROM labweave_project_flow WHERE project=? AND event_key=? AND kind='withdrawn'",
                      (project, f"input:{session}:{group[0]}")).fetchone():
            return []
        rows = db.execute("""SELECT d.id,d.bot_name,d.status,d.record_id,l.dependencies,e.body
            FROM labweave_bot_dispatches d JOIN labweave_bot_dispatch_links l
              ON l.project=d.project AND l.dispatch=d.id
            LEFT JOIN entities e ON e.project=d.project AND e.kind=d.feature AND e.id=d.record_id
            WHERE d.project=? AND d.parent_session=? AND l.request_id=? ORDER BY d.rowid""",
            (project, session, group[0])).fetchall()
        result = []
        for task, bot, status, record, dependencies, body in rows:
            entry = json.loads(body) if body else {}
            refs = []
            missing = False
            verified = set()
            deps = json.loads(dependencies)
            cards = [entry]
            if deps and body:
                cards.extend(json.loads(row[0]) for row in db.execute("""SELECT body FROM entities
                    WHERE project=? AND id<>? AND json_extract(body,'$.dispatchId')=?""", (project, record, task)))
            sources = {source["recordId"]: source for card in cards for source in card.get("sources", [])
                       if source.get("recordId")}
            for ref, source in sources.items():
                target = ref and db.execute("SELECT body FROM entities WHERE project=? AND id=?", (project, ref)).fetchone()
                if ref and not target:
                    missing = True
                if target:
                    refs.append({"id": ref, "title": source.get("title") or "来源记录"})
                    origin = json.loads(target[0]).get("dispatchId")
                    verified.update(d[0] for d in rows if d[3] == ref or d[0] == origin)
            stale = bool(deps and project_flow.changed_prerequisites(db, project, deps))
            if deps:
                watched = [record, *(card.get("id") for card in cards), *sources]
                stale = stale or db.execute("""SELECT 1 FROM labweave_project_flow
                    WHERE project=? AND kind='artifact' AND seq>(SELECT seq FROM labweave_project_flow
                        WHERE project=? AND event_key=?)
                    AND json_extract(payload,'$.action') IN ('updated','removed')
                    AND json_extract(payload,'$.recordId') IN (SELECT value FROM json_each(?)) LIMIT 1""",
                    (project, project, task + ":completed", json.dumps(watched))).fetchone()
            result.append({"bot": bot, "status": status, "id": record if body else None,
                           "title": entry.get("title"), "summary": entry.get("summary") or entry.get("text", "")[:600],
                           "sources": refs, "verified": bool(deps and set(deps) <= verified and not stale and not missing)})
        return result


def view(project, *, summary=False, identity=None):
    link = None
    with closing(workspace.database()) as db:
        _ensure(db)
        if identity is None:
            active = db.execute("""SELECT COUNT(*) FROM labweave_bot_dispatches
                WHERE project=? AND status IN ('queued','running')""", (project,)).fetchone()[0]
            if summary:
                return {"activeCount": active}
            rows = db.execute(
                f"""SELECT {PREVIEW_COLUMNS} FROM labweave_bot_dispatches WHERE project=?
                    ORDER BY (status IN ('queued','running')) DESC, updated_at DESC, rowid DESC LIMIT ?""",
                (project, active + 60),
            ).fetchall()
        else:
            row = db.execute(
                f"SELECT {DETAIL_COLUMNS} FROM labweave_bot_dispatches WHERE project=? AND id=?", (project, identity)
            ).fetchone()
            if row is None:
                raise workspace.WorkspaceError(404, "没有找到该项目的 Bot 任务。")
            link = db.execute("""SELECT request_id,dependencies FROM labweave_bot_dispatch_links
                WHERE project=? AND dispatch=?""", (project, identity)).fetchone()
            details = {}
            evaluation = _evaluation(db, project, identity)
            if evaluation:
                details["evaluation"] = evaluation["evaluation"]
                if evaluation.get("reusedFrom"):
                    details["reusedFrom"] = evaluation["reusedFrom"]
            for key, payload in db.execute("""SELECT event_key,payload FROM labweave_project_flow
                    WHERE project=? AND event_key IN (?,?)""",
                                           (project, identity + ":queued", identity + ":" + row[5])):
                fields = ("retryOf", "requiresExecution", "workKey", "expectedOutputs", "metricChecks", "evaluationProtocol") if key.endswith(":queued") else ("execution",)
                event = json.loads(payload)
                details.update({field: event[field] for field in fields if field in event})
        ids = [row[0]] if identity is not None else [task[0] for task in rows]
        summaries = {}
        if ids:
            params = ",".join("?" for _ in ids)
            summaries = {key.removesuffix(":queued"): text for key, text in db.execute(f"""
                SELECT event_key, json_extract(payload, '$.publicTask') FROM labweave_project_flow
                WHERE project=? AND event_key IN ({params}) AND json_type(payload, '$.publicTask')='text'""",
                (project, *(task + ":queued" for task in ids)))}
    if identity is None and not rows:
        return {"activeCount": active, "tasks": []}
    bots = {bot["id"]: bot for bot in features.list_features(project, project)}
    if identity is not None:
        return _present(row, bots) | {"publicTask": summaries.get(identity, "")} | details | (
            {"requestId": link[0], "dependsOn": json.loads(link[1])} if link else {})
    return {"activeCount": active, "tasks": [_present(row, bots) | {"publicTask": summaries.get(row[0], "")}
                                             for row in rows]}


def recover():
    with closing(workspace.database()) as db, db:
        _ensure(db)
        db.execute("""UPDATE labweave_bot_dispatches SET status='interrupted',updated_at=?,detail=?
            WHERE status IN ('queued','running')""",
                   (_time(), "服务重启时此任务尚未结束。可以查看已有草稿和文件，然后从该任务继续。"))


def clear_project(project):
    with closing(workspace.database()) as db, db:
        _ensure(db)
        db.execute("DELETE FROM labweave_bot_canvas_drafts WHERE project=?", (project,))
        db.execute("DELETE FROM labweave_bot_dispatches WHERE project=?", (project,))
        db.execute("DELETE FROM labweave_bot_dispatch_links WHERE project=?", (project,))
        db.execute("DELETE FROM labweave_bot_draft_media WHERE project=?", (project,))
        db.execute("DELETE FROM labweave_project_flow WHERE project=?", (project,))
