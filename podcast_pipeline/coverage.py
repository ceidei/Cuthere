"""Canonical master-frame coverage plan for logical sources split into parts.

The EDL stores this plan once. XML and verification consume the same plan, so a
source part boundary cannot silently change timeline/source span or hide a gap.
"""
from __future__ import annotations

import math
from typing import Any

from .config import ConfigError


def _frame_ceil(seconds: float, fps: int) -> int:
    return int(math.ceil(seconds * fps - 1e-9))


def _frame_floor(seconds: float, fps: int) -> int:
    return int(math.floor(seconds * fps + 1e-9))


def plan_interval(interval: dict[str, Any], source: dict[str, Any], fps: int) -> dict[str, Any]:
    """Return exact pieces and explicit gaps for one EDL interval/source."""
    source_start = int(interval["source_start_frame"])
    source_end = int(interval["source_end_frame"])
    timeline_start = int(interval["start_frame"])
    pieces: list[dict[str, Any]] = []
    gaps: list[dict[str, int]] = []
    covered_until = source_start
    parts = source.get("parts")
    if not parts:
        # Backward-compatible single-part inventory (old fixtures/artifacts).
        parts = [{"part_id": source.get("id", "source"), "path": source.get("path"),
                  "duration_seconds": float(source.get("duration_seconds") or 0.0),
                  "master_start_seconds": 0.0,
                  "master_end_seconds": float(source.get("duration_seconds") or 0.0),
                  "master_anchor_seconds": 0.0, "source_anchor_seconds": 0.0,
                  "rate": 1.0, "audio": source.get("audio"), "video": source.get("video"),
                  "has_audio": source.get("has_audio"), "has_video": source.get("has_video")}]
    parts = sorted(parts, key=lambda p: float(p.get("master_start_seconds", 0.0)))
    for part in parts:
        if float(part.get("rate", 1.0)) != 1.0:
            raise ConfigError(f"{part['part_id']}: rate != 1 requires a derived time mapping; "
                              "ordinary XML speed cannot represent it")
        part_start = max(0.0, float(part["master_start_seconds"]))
        part_end = float(part["master_end_seconds"])
        p_start = _frame_ceil(part_start, fps)
        p_end = _frame_floor(part_end, fps)
        # Split logical streams may overlap at rollover boundaries. Keep the
        # first (earlier) part for a frame so shared time is never duplicated.
        a = max(source_start, p_start, covered_until)
        b = min(source_end, p_end)
        if b <= a:
            continue
        master_anchor_frame = int(round(float(part.get("master_anchor_seconds", 0.0)) * fps))
        source_anchor_frame = int(round(float(part.get("source_anchor_seconds", 0.0)) * fps))
        source_in = source_anchor_frame + (a - master_anchor_frame)
        duration_frames = _frame_floor(float(part.get("duration_seconds") or 0.0), fps)
        if source_in < 0:
            raise ConfigError(
                f"{part['part_id']}: source in {source_in} is negative; explicit coverage is required")
        if source_in >= duration_frames:
            continue
        # Keep source_out inside real media; a one-frame boundary trim is an
        # explicit gap, never a silently unequal source/timeline span.
        b = min(b, a + (duration_frames - source_in))
        if b <= a:
            continue
        source_out = source_in + (b - a)
        covered_until = max(covered_until, b)
        pieces.append({
            "part_id": part["part_id"],
            "start_frame": timeline_start + (a - source_start),
            "end_frame": timeline_start + (b - source_start),
            "source_in_frame": source_in,
            "source_out_frame": source_out,
            "source_duration_frames": duration_frames,
            "path": part["path"],
        })
    pieces.sort(key=lambda p: p["start_frame"])
    # Gaps are explicit, not invented clips.
    cursor = source_start
    for piece in pieces:
        piece_start_source = source_start + (piece["start_frame"] - timeline_start)
        if piece_start_source > cursor:
            gaps.append({"start_frame": timeline_start + (cursor - source_start),
                         "end_frame": piece["start_frame"]})
        cursor = max(cursor, source_start + (piece["end_frame"] - timeline_start))
    if cursor < source_end:
        gaps.append({"start_frame": timeline_start + (cursor - source_start),
                     "end_frame": timeline_start + (source_end - source_start)})
    # Validate no accidental overlap.
    for left, right in zip(pieces, pieces[1:]):
        if right["start_frame"] < left["end_frame"]:
            raise ConfigError(f"{source.get('id')}: overlapping coverage pieces")
    return {"pieces": pieces, "gaps": gaps,
            "covered_frames": sum(p["end_frame"] - p["start_frame"] for p in pieces),
            "required_frames": source_end - source_start}
