"""Versioned, independently computed evaluation for classification artifacts."""
import csv
from hashlib import sha256
import io
from pathlib import PurePosixPath

import project_service
import visualizations
import workspace


MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 100_000


class EvidenceError(ValueError):
    pass


def _path(project, relative, *, output):
    if not isinstance(relative, str) or not relative or len(relative) > 400:
        raise EvidenceError("文件路径无效。")
    parts = relative.split("/")
    if (any(part in ("", ".", "..") for part in parts) or "\\" in relative or ":" in relative
            or (parts[0] == "outputs") != output):
        raise EvidenceError("请使用项目内的相对路径，预测结果须放在 outputs，参考标签须在 outputs 之外。")
    root = project_service.folder(project)
    current = root
    for part in PurePosixPath(relative).parts:
        current = current / part
        if current.is_symlink() or current.is_junction():
            raise EvidenceError("验收文件路径不可经过链接目录。")
    if not current.resolve().is_relative_to(root) or not current.is_file():
        raise EvidenceError(f"找不到验收文件：{relative}")
    return current


def _read(project, relative, *, output):
    with _path(project, relative, output=output).open("rb") as file:
        data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise EvidenceError(f"验收文件超过 8 MiB：{relative}")
    return data


def _rows(data, value_column):
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if not rows.fieldnames or len(set(rows.fieldnames)) != len(rows.fieldnames) or not {"id", value_column}.issubset(rows.fieldnames):
        raise EvidenceError(f"CSV 必须包含唯一的 id 和 {value_column} 列。")
    values = {}
    for row in rows:
        uid, value = row.get("id"), row.get(value_column)
        if None in row or not uid or not uid.strip() or not value or not value.strip() or uid in values:
            raise EvidenceError("CSV 含有空值、重复样本编号或多余字段。")
        values[uid] = value
        if len(values) > MAX_ROWS:
            raise EvidenceError("CSV 样本数超过 100000。")
    if not values:
        raise EvidenceError("CSV 没有样本。")
    return values


def freeze(project, spec):
    if (not isinstance(spec, dict) or set(spec) != {"reference", "predictions", "minAccuracy"}
            or not visualizations.numeric(spec["minAccuracy"]) or not 0 <= spec["minAccuracy"] <= 1):
        raise workspace.WorkspaceError(400, "准确率验收需要参考标签、预测 CSV 和 0 到 1 的最低准确率。")
    try:
        output = spec["predictions"]
        if (not isinstance(output, str) or not output.startswith("outputs/") or not output.endswith(".csv")
                or len(output) > 400 or "\\" in output or ":" in output
                or any(part in ("", ".", "..") for part in output.split("/"))):
            raise EvidenceError("预测文件必须是 outputs 下的 CSV。")
        reference = _read(project, spec["reference"], output=False)
        _rows(reference, "label")
    except (EvidenceError, OSError, UnicodeError, csv.Error, ValueError) as error:
        raise workspace.WorkspaceError(400, f"无法冻结参考标签：{error}") from error
    return {"version": 1, **spec, "referenceSha256": sha256(reference).hexdigest()}


def evaluate(project, protocol, paths, required, receipt):
    checks, hashes = [], {}
    registered = {file["path"] for file in (receipt or {}).get("files", [])}
    for relative in dict.fromkeys([*required, protocol["predictions"]]):
        try:
            if relative not in paths or relative not in registered:
                raise EvidenceError(f"本次运行未生成并登记：{relative}")
            hashes[relative] = sha256(_read(project, relative, output=True)).hexdigest()
            checks.append({"name": relative, "status": "passed", "detail": "已核对本次运行文件。"})
        except (EvidenceError, OSError, ValueError) as error:
            checks.append({"name": relative, "status": "unverified", "detail": str(error)})
    accuracy = {"name": "accuracy", "min": protocol["minAccuracy"]}
    try:
        reference = _read(project, protocol["reference"], output=False)
        if sha256(reference).hexdigest() != protocol["referenceSha256"]:
            raise EvidenceError("参考标签已变化，需确认新版协议后重新分派。")
        truth = _rows(reference, "label")
        path = protocol["predictions"]
        if path not in hashes:
            raise EvidenceError("预测文件缺少本次运行证据。")
        data = _read(project, path, output=True)
        if sha256(data).hexdigest() != hashes[path]:
            raise EvidenceError("验收期间预测文件发生变化，请重新核对。")
        predicted = _rows(data, "prediction")
        if truth.keys() != predicted.keys():
            raise EvidenceError(f"样本编号不一致，缺少 {len(truth.keys() - predicted.keys())} 条，多出 {len(predicted.keys() - truth.keys())} 条。")
        correct = sum(truth[uid] == predicted[uid] for uid in truth)
        observed = correct / len(truth)
        passed = observed >= protocol["minAccuracy"]
        accuracy.update(status="passed" if passed else "failed", observed=observed, correct=correct, count=len(truth),
                        detail=f"按样本重新计算：{correct}/{len(truth)}，要求 ≥ {protocol['minAccuracy']:g}。")
    except (EvidenceError, OSError, UnicodeError, csv.Error, ValueError) as error:
        accuracy.update(status="unverified", detail=str(error))
    checks.append(accuracy)
    status = "unverified" if any(x["status"] == "unverified" for x in checks) else accuracy["status"]
    return {"version": 1, "status": status, "checks": checks, "sha256": hashes}


def still_valid(project, protocol, verdict):
    if verdict["status"] != "passed":
        return False
    try:
        return (sha256(_read(project, protocol["reference"], output=False)).hexdigest() == protocol["referenceSha256"]
                and all(sha256(_read(project, name, output=True)).hexdigest() == digest
                        for name, digest in verdict["sha256"].items()))
    except (EvidenceError, OSError, ValueError):
        return False
