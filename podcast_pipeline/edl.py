"""One editable podcast EDL for rough cut, review and source-to-new mapping.

Transcript turns are annotations on a shared master clock. Retained master ranges
are quantized to integer frames exactly once; the timeline is the union of those
quantized ranges, so a clip's timeline span and source span are the same frame
count. Subframe input expands to one frame and is documented, never silently
dropped or retimed.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from .state import atomic_json
from .coverage import plan_interval

FILLERS = {"嗯", "啊", "呃", "额", "那个", "然后", "就是", "这个"}
QUESTION_RE = re.compile(r"[?？]|吗|呢|是不是|为什么|怎么|什么|哪")
EPSILON = 1e-9


def _op_id(*parts: Any) -> str:
    return "op-" + hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def _filler_only(text: str) -> bool:
    tokens = [t for t in re.split(r"[\s,，。.!！?？、;；:：]+", text) if t]
    return bool(tokens) and all(t in FILLERS for t in tokens)


def _question(text: str) -> bool:
    return bool(QUESTION_RE.search(text or ""))


def _quantize_range(start: float, end: float, fps: int) -> tuple[int, int]:
    """Canonical master range -> integer frames, once.

    Floor the start and ceil the end so speech is not lost at a boundary. A
    subframe range becomes one frame; a zero-length range is invalid and skipped
    by the caller.
    """
    qstart = max(0, int(math.floor(start * fps + EPSILON)))
    qend = int(math.ceil(end * fps - EPSILON))
    if qend <= qstart:
        qend = qstart + 1
    return qstart, qend


def _apply_decisions(segments: list[dict[str, Any]], decisions: dict[str, Any]) -> list[dict[str, Any]]:
    by_id = decisions.get("segments", {}) if isinstance(decisions, dict) else {}
    result = []
    for segment in segments:
        item = dict(segment)
        decision = by_id.get(segment["segment_id"], {}) if isinstance(by_id, dict) else {}
        if isinstance(decision, dict):
            if decision.get("duplicate_copy"):
                item["duplicate_copy"] = True
            if decision.get("explicit_edit"):
                item["explicit_edit"] = True
                item["edit_provenance"] = decision.get("edit_provenance")
            if decision.get("remove_range"):
                item["cut_ranges"] = decision["remove_range"]
            if decision.get("action") == "remove":
                item["selected"] = False
                item["decision_reason"] = decision.get("reason", "user")
            elif decision.get("action") in ("keep", "restore"):
                item["selected"] = True
                item["decision_reason"] = decision.get("reason", "user")
            if decision.get("text") is not None:
                item["text"] = str(decision["text"])
                item["correction_applied"] = True
            if decision.get("speaker") is not None:
                item["speaker"] = str(decision["speaker"])
        result.append(item)
    return result


def _merge_selected(segments: list[dict[str, Any]], fps: int) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for segment in sorted((s for s in segments if s.get("selected")),
                          key=lambda s: (int(s.get("start_frame", 0)), int(s.get("end_frame", 0)))):
        if "start_frame" in segment and "end_frame" in segment:
            qstart, qend = int(segment["start_frame"]), int(segment["end_frame"])
        else:
            qstart, qend = _quantize_range(float(segment["start"]), float(segment["end"]), fps)
        if qend <= qstart:
            continue
        if ranges and qstart <= ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], qend))
        else:
            ranges.append((qstart, qend))
    return ranges


def _split_lineage(segment: dict[str, Any], kind: str, piece_start: float,
                   piece_end: float) -> dict[str, Any]:
    """Evidence carried by every piece of an explicit source-range split.

    The lineage records the original segment/range and declares that the copied
    text and words still describe the whole origin. Callers must not treat a
    partial piece's inherited text as a newly aligned spoken slice.
    """
    text = str(segment.get("original_text") or segment.get("text") or "")
    words = segment.get("words") or []
    return {
        "schema_version": "podcast-split-lineage/1.0",
        "origin_segment_id": str(segment["segment_id"]),
        "origin_start": round(float(segment["start"]), 6),
        "origin_end": round(float(segment["end"]), 6),
        "origin_source_start": segment.get("source_start"),
        "origin_source_end": segment.get("source_end"),
        "piece_kind": kind,
        "piece_start": round(piece_start, 6),
        "piece_end": round(piece_end, 6),
        "text_scope": "origin_full",
        "words_scope": "origin_full" if words else "none",
        "origin_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "origin_word_count": len(words),
    }


def _split_cut_ranges(segments: list[dict[str, Any]], fps: int) -> list[dict[str, Any]]:
    """Split an explicit exact source-range cut inside a retained segment."""
    result = []
    for segment in segments:
        ranges = segment.get("cut_ranges") or []
        if ranges and not isinstance(ranges[0], (list, tuple)):
            ranges = [ranges]
        if not ranges or not segment.get("selected", True):
            result.append(segment)
            continue
        start, end = float(segment["start"]), float(segment["end"])
        cuts = sorted((max(start, float(a)), min(end, float(b))) for a, b in ranges
                      if min(end, float(b)) > max(start, float(a)))
        if not cuts:
            result.append(segment)
            continue
        cursor = start
        piece_index = 0
        for cut_start, cut_end in cuts:
            if cut_start > cursor:
                piece = dict(segment)
                piece["start"], piece["end"] = cursor, cut_start
                piece["start_frame"] = int(round(cursor * fps))
                piece["end_frame"] = int(round(cut_start * fps))
                piece["segment_id"] = f"{segment['segment_id']}-keep{piece_index}"
                piece["cut_ranges"] = []
                piece["split_lineage"] = _split_lineage(segment, "keep", cursor, cut_start)
                result.append(piece)
                piece_index += 1
            removed = dict(segment)
            removed["start"], removed["end"] = cut_start, cut_end
            removed["start_frame"] = int(round(cut_start * fps))
            removed["end_frame"] = int(round(cut_end * fps))
            removed["segment_id"] = f"{segment['segment_id']}-cut{piece_index}"
            removed["selected"] = False
            removed["cut_ranges"] = []
            removed["decision_reason"] = "explicit exact source-range cut"
            removed["explicit_edit"] = True
            removed["edit_provenance"] = segment.get("edit_provenance")
            removed["split_lineage"] = _split_lineage(segment, "cut", cut_start, cut_end)
            result.append(removed)
            cursor = cut_end
        if cursor < end:
            piece = dict(segment)
            piece["start"], piece["end"] = cursor, end
            piece["start_frame"] = int(round(cursor * fps))
            piece["end_frame"] = int(round(end * fps))
            piece["segment_id"] = f"{segment['segment_id']}-keep{piece_index}"
            piece["cut_ranges"] = []
            piece["split_lineage"] = _split_lineage(segment, "keep", cursor, end)
            result.append(piece)
    return result


def build_edl(config: dict[str, Any], transcript: dict[str, Any], sync_data: dict[str, Any],
              inventory_data: dict[str, Any], work_dir: Path) -> dict[str, Any]:
    """Create a conservative candidate EDL on one canonical frame clock."""
    fps = int(config["project"]["fps"])
    decisions_path = work_dir / "edl-decisions.json"
    decisions = json.loads(decisions_path.read_text(encoding="utf-8-sig")) if decisions_path.is_file() else {}
    segments: list[dict[str, Any]] = []
    previous_text = ""
    for segment in transcript["segments"]:
        item = dict(segment)
        qstart, qend = _quantize_range(float(item["start"]), float(item["end"]), fps)
        item["start_frame"] = qstart
        item["end_frame"] = qend
        text = str(item.get("text") or "")
        flags = list(item.get("flags") or [])
        candidate_remove = False
        reason = ""
        risk = ""
        if _filler_only(text):
            candidate_remove = True
            reason = "口头语/停顿候选"
            risk = "若承担情绪或节奏，保留"
        elif previous_text and text and text == previous_text:
            candidate_remove = True
            reason = "相邻重复候选"
            risk = "可能是强调或问答复述"
        if "overlap_possible" in flags:
            candidate_remove = False
            reason = "检测到重叠发言，保留双方"
            risk = "需要人工确认是否保留反应"
        if _question(text):
            candidate_remove = False
            reason = "问句/问答关系，保留"
            risk = "删除会破坏回答上下文"
        item.update({"selected": not candidate_remove,
                     "candidate_remove": candidate_remove,
                     "reason": reason,
                     "risk": risk})
        segments.append(item)
        previous_text = text
    segments = _apply_decisions(segments, decisions)
    segments = _split_cut_ranges(segments, fps)

    max_ratio = float(config.get("review", {}).get("max_delete_ratio", 0.35))
    total = sum(max(0.0, s["end"] - s["start"]) for s in segments)
    removed = sum(max(0.0, s["end"] - s["start"]) for s in segments
                  if not s["selected"] and not s.get("duplicate_copy")
                  and not s.get("explicit_edit"))
    if total > 0 and removed / total > max_ratio:
        for item in segments:
            if not item["selected"] and not item.get("duplicate_copy") and not item.get("explicit_edit"):
                item["selected"] = True
                item["reason"] = "删除比例超过安全阈值，保留"
                item["risk"] = "需人工复核删除候选"

    intervals = _merge_selected(segments, fps)
    timeline: list[dict[str, Any]] = []
    new_start_frame = 0
    for index, (qstart, qend) in enumerate(intervals):
        duration_frames = qend - qstart
        end_frame = new_start_frame + duration_frames
        annotations = [
            s for s in segments
            if s.get("selected")
            and int(s.get("start_frame", 0)) < qend
            and int(s.get("end_frame", 0)) > qstart
        ]
        interval = {
            "interval_id": f"interval-{index + 1}",
            "start_frame": new_start_frame,
            "end_frame": end_frame,
            "start": round(new_start_frame / fps, 6),
            "end": round(end_frame / fps, 6),
            "source_start_frame": qstart,
            "source_end_frame": qend,
            "source_start": round(qstart / fps, 6),
            "source_end": round(qend / fps, 6),
            "duration_frames": duration_frames,
            "duration": round(duration_frames / fps, 6),
            "segment_ids": [s["segment_id"] for s in annotations],
            "source_ids": sorted({s["source_id"] for s in annotations}),
            "speakers": sorted({s.get("speaker") for s in annotations}),
            "mic_roles": sorted({s.get("mic_role") for s in annotations}),
            "texts": [s.get("text") for s in annotations],
            "overlap": len({s["source_id"] for s in annotations}) > 1,
            "quantized": True,
            "annotations": [
                {"segment_id": s["segment_id"], "source_id": s["source_id"],
                 "speaker": s.get("speaker"), "mic_role": s.get("mic_role"),
                 "start": s["start"], "end": s["end"], "text": s.get("text")}
                for s in annotations
            ],
        }
        coverage = {}
        for source_id, source in inventory_data.get("sources", {}).items():
            plan = plan_interval(interval, {**source, "id": source_id}, fps)
            coverage[source_id] = plan
            if plan["gaps"]:
                edl_warning = (f"{interval['interval_id']} {source_id}: "
                               f"{len(plan['gaps'])} explicit coverage gap(s)")
                # warnings are attached after the EDL skeleton exists below
                interval.setdefault("coverage_warnings", []).append(edl_warning)
        interval["coverage"] = coverage
        timeline.append(interval)
        new_start_frame = end_frame

    operations = []
    for item in segments:
        operations.append({
            "operation_id": _op_id(item["segment_id"], item["selected"], item["text"]),
            "segment_id": item["segment_id"], "kind": "keep" if item["selected"] else "remove",
            "source_id": item["source_id"], "start": item["start"], "end": item["end"],
            "start_frame": item["start_frame"], "end_frame": item["end_frame"],
            "reason": item["reason"], "risk": item["risk"],
            "confidence": "candidate" if item["candidate_remove"] else "protected",
            "text": item["text"],
        })

    deleted_ranges = [
        {"segment_id": s["segment_id"], "source_id": s["source_id"],
         "start": s["start"], "end": s["end"],
         "source_start": s.get("source_start"), "source_end": s.get("source_end"),
         "start_frame": s["start_frame"], "end_frame": s["end_frame"],
         "reason": s.get("reason"), "risk": s.get("risk"), "text": s.get("text"),
         "original_text": s.get("original_text"),
         "edit_provenance": s.get("edit_provenance"),
         "split_lineage": s.get("split_lineage")}
        for s in segments if not s.get("selected")
    ]
    for left, right in zip(intervals, intervals[1:]):
        if right[0] > left[1]:
            deleted_ranges.append({"segment_id": None, "source_id": None,
                                   "start": round(left[1] / fps, 6),
                                   "end": round(right[0] / fps, 6),
                                   "start_frame": left[1], "end_frame": right[0],
                                   "reason": "保留区间之间的源空洞",
                                   "risk": "不是删除，是源时间缺口", "text": None})

    edl = {
        "schema_version": "podcast-edl/1.1",
        "project_id": config["project"]["id"],
        "config_digest": config.get("_config_sha256"),
        "fps": fps,
        "sequence_name": config["output"]["sequence_name"],
        "master_time_semantics": "source seconds on the shared camera/master clock; retained ranges are quantized to integer frames once; timeline frames are the concatenation of those quantized lengths",
        "quantization": {
            "policy": "floor start, ceil end, minimum one frame",
            "subframe": "a range shorter than one frame expands to one frame; zero-length input is skipped",
            "coverage": "uncovered source frames are not silently trimmed; XML generation must block or use an explicit gap",
        },
        "source_map": {source_id: {"path": source["path"], "kind": source["kind"],
                                   "role": source.get("role"),
                                   "offset_seconds": float(sync_data["sources"][source_id].get("offset_seconds") or 0.0),
                                   "parts": source.get("parts", [])}
                       for source_id, source in inventory_data["sources"].items()},
        "segments": segments,
        "timeline": timeline,
        "timeline_map": [{"interval_id": t["interval_id"],
                          "new_start_frame": t["start_frame"], "new_end_frame": t["end_frame"],
                          "source_start_frame": t["source_start_frame"],
                          "source_end_frame": t["source_end_frame"]} for t in timeline],
        "operations": operations,
        "deleted_ranges": deleted_ranges,
        "duration_seconds": round(timeline[-1]["end"], 6) if timeline else 0.0,
        "duration_frames": timeline[-1]["end_frame"] if timeline else 0,
        "decisions_path": str(decisions_path) if decisions_path.is_file() else None,
        "warnings": list(transcript.get("warnings") or []) + [
            warning for item in timeline for warning in item.get("coverage_warnings", [])],
    }
    atomic_json(work_dir / "edl.json", edl)
    return edl
