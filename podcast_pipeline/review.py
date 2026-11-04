"""Technical and semantic review for a podcast edit draft.

Only an explicit, valid ``reviewed`` response from a configured local command
agent can produce an accepted review. Failed, timed-out, malformed or unknown
agent responses never become a pass, regardless of ``require_agent``.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import subprocess
from pathlib import Path
from typing import Any

from .config import ConfigError
from .state import atomic_json, sha256_file

SEMANTIC_OK = "reviewed"
SEMANTIC_NEEDS_REVIEW = "needs_review"
SEMANTIC_FAILURE = {"failed", "timeout", "malformed"}
FINDING_SEVERITIES = {"low", "medium", "high", "blocker"}


def _finding(fid: str, severity: str, problem: str, required_fix: str,
             segment_id: str | None = None) -> dict[str, Any]:
    return {"id": fid, "severity": severity, "problem": problem,
            "required_fix": required_fix, "segment_id": segment_id}


def _finite_seconds(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _same_seconds(left: float, right: float) -> bool:
    return abs(left - right) <= 1e-6


def _split_coverage_errors(edl: dict[str, Any], transcript: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    """Prove that every transcript segment is accounted for, including splits.

    A split is accepted only through explicit lineage whose origin range,
    source/part/mic identity, inherited text/words scope and contiguous piece
    ranges all validate. A suffix in the segment id is never evidence.
    """
    errors: list[dict[str, Any]] = []
    originals: dict[str, dict[str, Any]] = {}
    for item in transcript.get("segments", []):
        sid = item.get("segment_id")
        if not isinstance(sid, str) or not sid:
            errors.append({"segment_id": str(sid), "problem": "transcript segment_id is missing"})
            continue
        if sid in originals:
            errors.append({"segment_id": sid, "problem": "duplicate transcript segment_id"})
            continue
        start = _finite_seconds(item.get("start"))
        end = _finite_seconds(item.get("end"))
        if start is None or end is None or end <= start:
            errors.append({"segment_id": sid, "problem": "invalid transcript segment range"})
            continue
        originals[sid] = item

    edl_segments = edl.get("segments") or []
    seen_ids: set[str] = set()
    unsplit_ids: set[str] = set()
    split_by_origin: dict[str, list[dict[str, Any]]] = {}
    for piece in edl_segments:
        sid = piece.get("segment_id")
        if not isinstance(sid, str) or not sid:
            errors.append({"segment_id": str(sid), "problem": "EDL segment_id is missing"})
            continue
        if sid in seen_ids:
            errors.append({"segment_id": sid, "problem": "duplicate EDL segment_id"})
            continue
        seen_ids.add(sid)
        lineage = piece.get("split_lineage")
        if lineage is None:
            unsplit_ids.add(sid)
            if sid not in originals:
                errors.append({"segment_id": sid, "problem": "EDL segment has no matching transcript source"})
                continue
            origin = originals[sid]
            start = _finite_seconds(piece.get("start"))
            end = _finite_seconds(piece.get("end"))
            if start is None or end is None or not _same_seconds(start, float(origin["start"])) \
                    or not _same_seconds(end, float(origin["end"])):
                errors.append({"segment_id": sid, "problem": "unsplit EDL segment range no longer matches its transcript source"})
            continue
        if not isinstance(lineage, dict):
            errors.append({"segment_id": sid, "problem": "split_lineage must be an object"})
            continue
        origin_id = lineage.get("origin_segment_id")
        if not isinstance(origin_id, str) or origin_id not in originals:
            errors.append({"segment_id": sid, "problem": "split origin does not exist in transcript"})
            continue
        split_by_origin.setdefault(origin_id, []).append(piece)

    for origin_id in sorted(set(unsplit_ids) & set(split_by_origin)):
        errors.append({"segment_id": origin_id,
                       "problem": "origin is present both as a whole segment and as split pieces"})

    for origin_id, pieces in split_by_origin.items():
        origin = originals.get(origin_id)
        if origin is None:
            continue
        origin_start = float(origin["start"])
        origin_end = float(origin["end"])
        origin_text = str(origin.get("original_text") or origin.get("text") or "")
        origin_words = origin.get("words") or []
        valid_ranges: list[tuple[float, float]] = []
        for piece in pieces:
            sid = str(piece.get("segment_id"))
            lineage = piece.get("split_lineage")
            assert isinstance(lineage, dict)
            if lineage.get("schema_version") != "podcast-split-lineage/1.0":
                errors.append({"segment_id": sid, "problem": "unsupported split lineage schema"})
                continue
            if lineage.get("origin_segment_id") != origin_id:
                errors.append({"segment_id": sid, "problem": "split lineage origin mismatch"})
                continue
            origin_start_claim = _finite_seconds(lineage.get("origin_start"))
            origin_end_claim = _finite_seconds(lineage.get("origin_end"))
            if origin_start_claim is None or origin_end_claim is None \
                    or not _same_seconds(origin_start_claim, origin_start) \
                    or not _same_seconds(origin_end_claim, origin_end):
                errors.append({"segment_id": sid, "problem": "split lineage origin range does not match transcript"})
                continue
            piece_start = _finite_seconds(lineage.get("piece_start"))
            piece_end = _finite_seconds(lineage.get("piece_end"))
            actual_start = _finite_seconds(piece.get("start"))
            actual_end = _finite_seconds(piece.get("end"))
            if None in (piece_start, piece_end, actual_start, actual_end) \
                    or piece_end <= piece_start or actual_end <= actual_start \
                    or not _same_seconds(piece_start, actual_start) or not _same_seconds(piece_end, actual_end) \
                    or piece_start < origin_start - 1e-6 or piece_end > origin_end + 1e-6:
                errors.append({"segment_id": sid, "problem": "split piece range is invalid or outside its origin"})
                continue
            for key in ("source_id", "part_id", "mic_role"):
                expected = origin.get(key)
                if expected is not None and piece.get(key) != expected:
                    errors.append({"segment_id": sid, "problem": f"split piece {key} differs from its origin"})
                    break
            else:
                expected_source_start = _finite_seconds(origin.get("source_start"))
                expected_source_end = _finite_seconds(origin.get("source_end"))
                claim_source_start = _finite_seconds(lineage.get("origin_source_start"))
                claim_source_end = _finite_seconds(lineage.get("origin_source_end"))
                if (expected_source_start is None) != (claim_source_start is None) \
                        or (expected_source_start is not None and not _same_seconds(expected_source_start, claim_source_start)):
                    errors.append({"segment_id": sid, "problem": "split lineage source-range start is forged or missing"})
                    continue
                if (expected_source_end is None) != (claim_source_end is None) \
                        or (expected_source_end is not None and not _same_seconds(expected_source_end, claim_source_end)):
                    errors.append({"segment_id": sid, "problem": "split lineage source-range end is forged or missing"})
                    continue
                if lineage.get("origin_text_sha256") != hashlib.sha256(origin_text.encode("utf-8")).hexdigest():
                    errors.append({"segment_id": sid, "problem": "split lineage original text is forged or missing"})
                    continue
                if lineage.get("origin_word_count") != len(origin_words):
                    errors.append({"segment_id": sid, "problem": "split lineage original word count is forged or missing"})
                    continue
                if lineage.get("text_scope") != "origin_full":
                    errors.append({"segment_id": sid, "problem": "split text scope must be origin_full"})
                    continue
                expected_words_scope = "origin_full" if origin_words else "none"
                if lineage.get("words_scope") != expected_words_scope:
                    errors.append({"segment_id": sid, "problem": "split words scope does not match origin"})
                    continue
                if piece.get("cut_ranges"):
                    errors.append({"segment_id": sid, "problem": "split piece still carries cut_ranges"})
                    continue
                kind = lineage.get("piece_kind")
                if kind == "cut":
                    if piece.get("selected") or not piece.get("explicit_edit"):
                        errors.append({"segment_id": sid, "problem": "cut piece must be explicitly removed"})
                        continue
                elif kind == "keep":
                    if not piece.get("selected"):
                        errors.append({"segment_id": sid, "problem": "keep piece must be selected"})
                        continue
                else:
                    errors.append({"segment_id": sid, "problem": "split piece kind is invalid"})
                    continue
                valid_ranges.append((piece_start, piece_end))
        if len(valid_ranges) != len(pieces):
            continue
        valid_ranges.sort()
        expected = origin_start
        for start, end in valid_ranges:
            if not _same_seconds(start, expected):
                errors.append({"segment_id": origin_id,
                               "problem": "split pieces leave a gap or overlap in the origin range"})
                break
            expected = end
        else:
            if not _same_seconds(expected, origin_end):
                errors.append({"segment_id": origin_id,
                               "problem": "split pieces do not cover the full origin range"})

    missing = sorted(origin_id for origin_id in originals
                     if origin_id not in unsplit_ids and origin_id not in split_by_origin)
    return missing, errors


def technical_checks(edl: dict[str, Any], transcript: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    segments = edl["segments"]
    selected = [s for s in segments if s.get("selected")]
    removed = [s for s in segments if not s.get("selected")]
    if not selected:
        findings.append(_finding("all-removed", "blocker", "候选稿删除了全部内容",
                                 "至少保留一个可审段落"))
    if removed and selected:
        first = min(segments, key=lambda s: s["start"])
        last = max(segments, key=lambda s: s["end"])
        if not first.get("selected"):
            findings.append(_finding("first-removed", "high", "首个段落被删",
                                     "确认是否缺少开场语境", first["segment_id"]))
        if not last.get("selected"):
            findings.append(_finding("last-removed", "high", "末段被删",
                                     "确认是否缺少收束语境", last["segment_id"]))
    questions = [s for s in segments if "?" in (s.get("text") or "") or "？" in (s.get("text") or "")]
    for question in questions:
        if not question.get("selected"):
            findings.append(_finding("question-removed", "high",
                                     f"问句被删：{question['text'][:40]}",
                                     "恢复问句或确认回答不再依赖它", question["segment_id"]))
    for item in segments:
        if "overlap_possible" in (item.get("flags") or []) and not item.get("selected"):
            findings.append(_finding("overlap-removed", "high",
                                     "检测到重叠发言的段落被删",
                                     "恢复重叠段落并人工确认", item["segment_id"]))
    low = [s for s in segments if "low_confidence" in (s.get("flags") or [])]
    for item in low:
        findings.append(_finding("low-confidence", "medium",
                                 "转写置信度低，不能把文本当已证实",
                                 "回听原音频或修正文本", item["segment_id"]))
    missing, split_errors = _split_coverage_errors(edl, transcript)
    if missing:
        findings.append(_finding("source-coverage", "blocker",
                                 f"有 {len(missing)} 个转写段落没有进入 EDL",
                                 "补齐 EDL 或明确标记未采用", missing[0]))
    if split_errors:
        first = split_errors[0]
        findings.append(_finding("source-coverage-lineage", "blocker",
                                 f"有 {len(split_errors)} 个拆段来源/范围证据无效",
                                 "修复拆段 lineage、范围或恢复原段；不能靠 id 后缀或任意字段冒充覆盖",
                                 str(first.get("segment_id"))))
    # If an answer survives but its immediately preceding question was removed,
    # the answer loses its context even though the text itself is intact.
    ordered = sorted(segments, key=lambda s: (s["start"], s["source_id"]))
    for index, item in enumerate(ordered):
        if index == 0 or not item.get("selected"):
            continue
        previous = ordered[index - 1]
        if (not previous.get("selected") and previous.get("source_id") == item.get("source_id")
                and previous.get("end", 0) >= item.get("start", 0) - 0.3
                and any(mark in (previous.get("text") or "") for mark in ("?", "？"))):
            findings.append(_finding("answer-context", "high",
                                     "回答保留但紧邻问句被删",
                                     "恢复问句或人工确认上下文", item["segment_id"]))
    split_pieces = [s for s in segments if isinstance(s.get("split_lineage"), dict)]
    coverage = {
        "segments": len(segments), "selected": len(selected), "removed": len(removed),
        "speakers": sorted({s.get("speaker") for s in selected}),
        "mic_roles": sorted({s.get("mic_role") for s in selected}),
        "duration_seconds": edl.get("duration_seconds"),
        "missing_from_edl": missing,
        "split_origins": sorted({str(s["split_lineage"].get("origin_segment_id"))
                                 for s in split_pieces
                                 if s["split_lineage"].get("origin_segment_id")}),
        "split_pieces": len(split_pieces),
        "source_coverage": "complete" if not missing and not split_errors else "incomplete",
    }
    if split_errors:
        coverage["split_lineage_errors"] = split_errors
    if len({s.get("mic_role") for s in selected}) > 1:
        coverage["multi_mic_selected"] = True
    return {"status": "pass" if not any(f["severity"] == "blocker" for f in findings) else "fail",
            "findings": findings, "coverage": coverage,
            "deleted": [{"segment_id": s["segment_id"], "source_id": s.get("source_id"),
                         "start": s["start"], "end": s["end"],
                         "source_start": s.get("source_start"),
                         "source_end": s.get("source_end"),
                         "text": s["text"], "original_text": s.get("original_text"),
                         "words": s.get("words") or [],
                         "reason": s.get("reason"), "risk": s.get("risk"),
                         "edit_provenance": s.get("edit_provenance"),
                         "split_lineage": s.get("split_lineage")}
                        for s in removed]}


def _validate_findings(raw: Any) -> list[dict[str, Any]] | None:
    if not isinstance(raw, list):
        return None
    result = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        fid = item.get("id")
        severity = item.get("severity")
        problem = item.get("problem")
        required = item.get("requiredFix", item.get("required_fix"))
        if not isinstance(fid, str) or not fid:
            return None
        if severity not in FINDING_SEVERITIES:
            return None
        if not isinstance(problem, str) or not problem:
            return None
        if not isinstance(required, str) or not required:
            return None
        result.append({"id": fid, "severity": severity, "problem": problem,
                       "requiredFix": required,
                       "segment_id": item.get("segment_id")})
    return result


def semantic_agent(config: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    agent = (config.get("review") or {}).get("agent") or {"kind": "none"}
    if agent.get("kind") == "none":
        return {"status": "needs_agent",
                "message": "未配置本地审阅智能体；技术检查不是叙事审阅通过。",
                "findings": [], "summary": ""}
    command = agent.get("command")
    if not command:
        raise ConfigError("review.agent.command is empty")
    timeout = float(agent.get("timeout_seconds", 120))
    if not 1 <= timeout <= 600:
        raise ConfigError("review.agent.timeout_seconds must be between 1 and 600")
    # Command agents exchange UTF-8 JSON on stdin/stdout, independent of locale.
    # Binary pipes keep decoding under our control; this child-only setting also
    # gives Python agents UTF-8 standard streams without changing other commands.
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    try:
        proc = subprocess.run(command, input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                              capture_output=True, check=False, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "message": f"agent exceeded {timeout:g}s",
                "findings": [], "summary": ""}
    except OSError as exc:
        return {"status": "failed", "message": str(exc), "findings": [], "summary": ""}
    if proc.returncode != 0:
        return {"status": "failed", "message": proc.stderr.decode("utf-8", errors="replace").strip()[:500],
                "findings": [], "summary": ""}
    try:
        output = proc.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return {"status": "malformed", "message": "agent output is not valid UTF-8",
                "findings": [], "summary": ""}
    try:
        result = json.loads(output)
    except json.JSONDecodeError:
        return {"status": "malformed", "message": "agent output is not JSON",
                "findings": [], "summary": ""}
    if not isinstance(result, dict):
        return {"status": "malformed", "message": "agent output must be a JSON object",
                "findings": [], "summary": ""}
    status = result.get("status")
    if status not in {SEMANTIC_OK, SEMANTIC_NEEDS_REVIEW}:
        return {"status": "failed", "message": f"unknown agent status: {status!r}",
                "findings": [], "summary": ""}
    findings = _validate_findings(result.get("findings", []))
    if findings is None:
        return {"status": "malformed", "message": "agent findings have invalid fields",
                "findings": [], "summary": ""}
    summary = result.get("summary", "")
    message = result.get("message", "")
    if not isinstance(summary, str) or not isinstance(message, str):
        return {"status": "malformed", "message": "agent summary/message must be strings",
                "findings": [], "summary": ""}
    return {"status": status, "message": message, "summary": summary,
            "findings": findings}


def build_review(config: dict[str, Any], edl: dict[str, Any], transcript: dict[str, Any],
                 work_dir: Path) -> dict[str, Any]:
    technical = technical_checks(edl, transcript)
    edl_path = work_dir / "edl.json"
    transcript_path = work_dir / "transcript.json"
    from .review_protocol import _bindings
    bindings = _bindings(config, work_dir)
    notes_path = work_dir / "cuthere-notes.json"
    cuthere_note = json.loads(notes_path.read_text(encoding="utf-8")) if notes_path.is_file() else None
    semantic = semantic_agent(config, {
        "schema_version": "podcast-review-request/1.1",
        "project_id": config["project"]["id"],
        "fps": config["project"]["fps"],
        "edl": edl,
        "transcript": transcript,
        "cuthere_note": cuthere_note,
        "question": "审阅这份播客粗剪候选：检查问答关系、关键观点、重叠发言、首尾语境、重复/口头语和删除风险。",
    })
    technical_blockers = [f for f in technical["findings"] if f.get("severity") == "blocker"]
    all_findings = technical["findings"] + (semantic.get("findings") or [])
    semantic_status = semantic.get("status")
    technical_only = bool((config.get("review") or {}).get("technical_only_preview", False))
    if technical_blockers:
        status = "blocked"
    elif semantic_status in SEMANTIC_FAILURE:
        status = "semantic_failed"
    elif semantic_status == SEMANTIC_NEEDS_REVIEW:
        status = "needs_review"
    elif semantic_status == SEMANTIC_OK:
        status = "needs_review" if all_findings else "reviewed"
    elif semantic_status == "needs_agent":
        status = "technical_only_preview" if technical_only else "needs_agent"
    else:
        status = "semantic_failed"
    accepted = status == "reviewed"
    result = {
        "schema_version": "podcast-review/1.2",
        "project_id": config["project"]["id"],
        "status": status,
        "accepted": accepted,
        "artifact_status": "generated",
        "bindings": bindings,
        "technical": technical,
        "semantic": semantic,
        "findings": all_findings,
        "unresolved": [f for f in all_findings if f.get("severity") in {"high", "blocker"}],
        "cuthere_note": cuthere_note,
        "note": "技术检查通过不等于叙事审阅通过；失败/超时/畸形/未知的智能体结果永远不聚合为 reviewed。",
    }
    atomic_json(work_dir / "review.json", result)
    md = ["# 播客粗剪候选审阅", "",
          f"- 状态：**{status}**",
          f"- 工程：`{config['project']['id']}`",
          f"- 候选时长：{edl.get('duration_seconds')} 秒",
          f"- 技术检查：{technical['status']}",
          f"- 语义审阅：{semantic_status}",
          f"- 已验收：{'是' if accepted else '否'}", "", "## 删除候选", ""]
    if technical["deleted"]:
        for item in technical["deleted"]:
            md.append(f"- `{item['start']:.2f}–{item['end']:.2f}` {item['text']}  "
                      f"（理由：{item['reason']}；风险：{item['risk']}）")
    else:
        md.append("- 没有自动删除候选；仍需人工确认全文取舍。")
    md += ["", "## 发现", ""]
    if all_findings:
        for finding in all_findings:
            md.append(f"- **{finding.get('severity')}** {finding.get('problem')} "
                      f"→ {finding.get('requiredFix', finding.get('required_fix'))}")
    else:
        md.append("- 无技术阻断项；语义审阅仍需按上方的状态处理。")
    md += ["", "## 原文与候选", ""]
    for segment in edl["segments"]:
        mark = "保留" if segment.get("selected") else "候选删除"
        md.append(f"- [{mark}] `{segment['start']:.2f}–{segment['end']:.2f}` "
                  f"{segment.get('speaker')}: {segment.get('text')}")
    (work_dir / "review.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    rows = "\n".join(
        f"<tr><td>{'保留' if s.get('selected') else '候选删除'}</td>"
        f"<td>{s['start']:.2f}–{s['end']:.2f}</td>"
        f"<td>{html.escape(str(s.get('speaker')))}</td>"
        f"<td>{html.escape(str(s.get('text')))}</td>"
        f"<td>{html.escape(str(s.get('reason') or ''))}</td></tr>"
        for s in edl["segments"])
    (work_dir / "review.html").write_text(
        "<!doctype html><meta charset='utf-8'><title>Podcast review</title>"
        "<style>body{font-family:system-ui;max-width:1100px;margin:2rem auto}"
        "td,th{border:1px solid #bbb;padding:.35rem;vertical-align:top}</style>"
        f"<h1>Podcast rough-cut review</h1><p>Status: <b>{html.escape(status)}</b></p>"
        "<table><tr><th>decision</th><th>time</th><th>speaker</th><th>text</th><th>reason</th></tr>"
        f"{rows}</table>", encoding="utf-8")
    return result
