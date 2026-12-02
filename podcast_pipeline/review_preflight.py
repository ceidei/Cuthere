"""Check source and dialogue evidence supplied for a podcast candidate."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


EPSILON = 1e-6


def _number(value: Any, name: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _span(row: dict[str, Any]) -> tuple[float, float]:
    start, end = _number(row["start"], "start"), _number(row["end"], "end")
    if not 0 <= start < end:
        raise ValueError(f"invalid interval {start:g}–{end:g}")
    return start, end


def _gaps(start: float, end: float, coverage: list[tuple[float, float]]):
    """Yield the uncovered subranges after scanning possibly overlapping coverage."""
    cursor = start
    for a, b in coverage:
        if a >= end:
            break
        if b <= cursor:
            continue
        if a > cursor:
            yield cursor, a
        cursor = max(cursor, b)
    if cursor < end:
        yield cursor, end


def _check(data: dict[str, Any]) -> list[dict[str, str]]:
    if _number(data["fps"], "fps") != 25:
        raise ValueError("podcast review preflight requires 25 fps")
    frame = 1 / 25
    pieces, reads, routes = data["pieces"], data["reads"], data["routes"]
    turns, speech = data["protected_turns"], data["source_speech"]
    if any(not isinstance(group, list) or not group for group in (pieces, reads, routes, turns)):
        raise ValueError("pieces, reads, routes and protected_turns must be non-empty lists")
    if not isinstance(speech, list):
        raise ValueError("source_speech must be a list")
    by_id = {piece["id"]: piece for piece in pieces}
    if len(by_id) != len(pieces):
        raise ValueError("piece IDs must be unique")
    issues = []
    kept = []
    by_mic = {}
    for read in reads:
        start, end = _span(read)
        piece = by_id[read["piece"]]
        first, last = _span(piece)
        mic = piece["mics"][read["mic"]]
        origin = _number(mic["source_start"], "mic source_start")
        rate = _number(mic.get("rate", 1), "mic rate")
        if origin < 0 or rate <= 0:
            raise ValueError("the microphone anchor must be non-negative and its rate positive")
        if start < first - EPSILON or end > last + EPSILON:
            issues.append({"code": "crosses_piece", "message": (
                f"{read['mic']} read {start:.3f}–{end:.3f} crosses piece {piece['id']}")})
        for time, key in ((start, "source_start"), (end, "source_end")):
            expected = origin + (time - first) * rate
            error = _number(read[key], key) - expected
            if abs(error) > frame + EPSILON:
                issues.append({"code": "source_clock", "message": (
                    f"{piece['id']} {read['mic']} at {time:.3f}s maps to the wrong source by {error:+.3f}s")})
        kept.append((start, end))
        by_mic.setdefault(read["mic"], []).append((start, end))

    primary = sorted((*_span(row), row["mic"]) for row in routes)
    for turn in turns:
        start, end = _span(turn)
        mic = turn["mic"]
        coverage = [(a, b) for a, b, owner in primary if owner == mic]
        competing = any(owner != mic and min(b, end) - max(a, start) > .005 for a, b, owner in primary)
        read_coverage = sorted(by_mic.get(mic, []))
        missing = any(b - a > .005 for ranges in (coverage, read_coverage) for a, b in _gaps(start, end, ranges))
        if competing or missing:
            issues.append({"code": "primary_mic", "message": (
                f"{turn['id']} must stay on {mic} through {start:.3f}–{end:.3f}s")})

    kept.sort()
    for utterance in speech:
        start, end = _span(utterance)
        decision = utterance.get("decision")
        if (utterance.get("disposition") in {"approved_delete", "approved_no_picture"}
                and isinstance(decision, str) and decision.strip()):
            continue
        for a, b in _gaps(start, end, kept):
            if b - a > frame + EPSILON:
                issues.append({"code": "missing_speech", "message": (
                    f"{utterance['id']} is missing from the cut at {a:.3f}–{b:.3f}s")})
    return issues


def preflight(evidence_path: Path) -> dict[str, Any]:
    try:
        evidence = json.loads(evidence_path.read_text(encoding="utf-8-sig"))
        issues = _check(evidence)
    except (KeyError, TypeError, ValueError) as exc:
        issues = [{"code": "invalid_evidence", "message": str(exc)}]
    return {"status": "FAIL" if issues else "PASS", "issues": issues}
