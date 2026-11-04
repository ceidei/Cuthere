"""Word/segment transcript, A/B microphone evidence and user corrections.

This module never asks an online provider for audio. ``faster_whisper`` is used
only with a local model path from the project config; precomputed transcripts are
accepted for fixture/offline runs. Speaker evidence is evidence, not an
irreversible edit: overlapping microphones remain separate segments.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from .config import ConfigError, resolve_path
from .media import read_wav
from .sources import parts_for
from .state import atomic_json

WORD_RE = re.compile(r"[^\s]+")

# Bump whenever source->master transcript mapping semantics change. The
# pipeline includes this value in the transcript stage digest and rejects old
# reuse_from artefacts, so a cached mapped transcript cannot bypass this fix.
TRANSCRIPT_MAPPING_VERSION = "master-clock-v2"


def _sid(*parts: Any) -> str:
    return "seg-" + hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _precomputed(config: dict[str, Any], source_id: str, part_id: str | None = None) -> list[dict[str, Any]] | None:
    for item in config.get("transcript", {}).get("sources", []):
        if item.get("source_id") != source_id:
            continue
        if item.get("part_id") not in (None, part_id):
            continue
        path = resolve_path(config, item["transcript_path"])
        data = _load_json(path)
        if isinstance(data, dict):
            return list(data.get("segments") or [])
        if isinstance(data, list):
            return data
    return None

def _local_transcribe(config: dict[str, Any], audio_path: Path) -> list[dict[str, Any]]:
    try:
        from faster_whisper import WhisperModel
    except Exception as exc:
        raise ConfigError("faster_whisper is not installed; use precomputed transcripts or install requirements") from exc
    model_path = config["transcript"].get("model_path")
    if not model_path:
        raise ConfigError("transcript.model_path is required")
    model_path = str(Path(model_path).expanduser())
    if not Path(model_path).exists():
        raise ConfigError(f"local ASR model not found: {model_path}")
    model = WhisperModel(model_path, device="cpu", compute_type="int8", cpu_threads=2)
    segments, info = model.transcribe(
        str(audio_path),
        language=config["transcript"].get("language", config["project"].get("language", "zh")),
        initial_prompt=config["transcript"].get("initial_prompt"),
        beam_size=int(config["transcript"].get("beam_size", 5)),
        word_timestamps=True,
        vad_filter=bool(config["transcript"].get("vad_filter", False)),
        condition_on_previous_text=False,
    )
    result = []
    for segment in segments:
        words = []
        for word in (getattr(segment, "words", None) or []):
            words.append({"word": str(getattr(word, "word", "")),
                          "start": round(float(getattr(word, "start", 0.0)), 3),
                          "end": round(float(getattr(word, "end", 0.0)), 3),
                          "probability": round(float(getattr(word, "probability", 0.0)), 4)})
        result.append({"start": round(float(segment.start), 3),
                       "end": round(float(segment.end), 3),
                       "text": str(segment.text or "").strip(),
                       "words": words,
                       "avg_logprob": round(float(getattr(segment, "avg_logprob", 0.0)), 4),
                       "no_speech_prob": round(float(getattr(segment, "no_speech_prob", 0.0)), 4)})
    return result


def _rms_at(path: Path, start: float, end: float, rate: int = 16_000) -> float:
    import numpy as np
    samples, actual = read_wav(path)
    if actual != rate:
        # read_wav already extracts 16 kHz; this is defensive.
        pass
    a = max(0, int(start * rate)); b = min(len(samples), int(end * rate))
    if b <= a:
        return 0.0
    chunk = samples[a:b].astype(np.float64)
    return float((chunk * chunk).mean() ** 0.5)


def _master_coverage(inventory_data: dict[str, Any], sync_data: dict[str, Any]) -> tuple[float, float | None]:
    """Return the existing master timeline coverage.

    The canonical timeline starts at master 0. Its upper bound is the already
    computed master end of the sync reference/camera part; no new duration is
    invented here. If inventory has no usable master part, fall back to the
    largest existing part master end rather than extending the timeline.
    """
    sources = inventory_data.get("sources") or {}
    master_id = sync_data.get("master_source_id")
    candidates: list[dict[str, Any]] = []
    if master_id and isinstance(sources.get(master_id), dict):
        candidates.extend(sources[master_id].get("parts") or [])
    if not candidates:
        for source in sources.values():
            if isinstance(source, dict) and source.get("kind") == "camera":
                candidates.extend(source.get("parts") or [])
    if not candidates:
        for source in sources.values():
            if isinstance(source, dict):
                candidates.extend(source.get("parts") or [])
    starts = []
    ends = []
    for part in candidates:
        start_value = part.get("master_start_seconds")
        end_value = part.get("master_end_seconds")
        try:
            start = float(start_value) if start_value is not None else None
            end = float(end_value) if end_value is not None else None
        except (TypeError, ValueError):
            continue
        if start is not None and math.isfinite(start):
            starts.append(start)
        if end is not None and math.isfinite(end):
            ends.append(end)
    # The canonical timeline never starts before 0; a master part's existing
    # start can further restrict the covered range.
    lower = max(0.0, min(starts)) if starts else 0.0
    return lower, max(ends) if ends else None


def _map_words(words: list[dict[str, Any]] | None, *, master_anchor: float,
               source_anchor: float, rate: float, master_lo: float,
               master_hi: float | None) -> tuple[list[dict[str, Any]], bool, bool]:
    """Map word times to the same clipped master clock as the segment.

    ``start``/``end`` are the values the editing client consumes; the original
    source clock is retained as ``source_start``/``source_end`` for traceability.
    Words wholly outside the master range are dropped; crossing words are
    clipped at the boundary and marked. No word text is invented.
    """
    mapped: list[dict[str, Any]] = []
    any_clipped = False
    any_dropped = False
    for raw in words or []:
        if not isinstance(raw, dict):
            any_dropped = True
            continue
        try:
            word_start = float(raw.get("start"))
            word_end = float(raw.get("end", word_start))
        except (TypeError, ValueError):
            any_dropped = True
            continue
        if not math.isfinite(word_start) or not math.isfinite(word_end) or word_end <= word_start:
            any_dropped = True
            continue
        mapped_start = master_anchor + (word_start - source_anchor) / rate
        mapped_end = master_anchor + (word_end - source_anchor) / rate
        if mapped_end <= master_lo or (master_hi is not None and mapped_start >= master_hi):
            any_dropped = True
            continue
        clipped_start = max(master_lo, mapped_start)
        clipped_end = min(master_hi, mapped_end) if master_hi is not None else mapped_end
        if clipped_end <= clipped_start:
            any_dropped = True
            continue
        item = dict(raw)
        if clipped_start != mapped_start or clipped_end != mapped_end:
            any_clipped = True
        item["start"] = round(clipped_start, 3)
        item["end"] = round(clipped_end, 3)
        item["source_start"] = round(word_start, 3)
        item["source_end"] = round(word_end, 3)
        mapped.append(item)
    return mapped, any_clipped, any_dropped


def build_transcript(config: dict[str, Any], inventory_data: dict[str, Any],
                     sync_data: dict[str, Any], work_dir: Path) -> dict[str, Any]:
    corrections_path = work_dir / "corrections.json"
    corrections = _load_json(corrections_path) if corrections_path.is_file() else {}
    segments: list[dict[str, Any]] = []
    warnings: list[str] = []
    master_lo, master_hi = _master_coverage(inventory_data, sync_data)
    for mic in config["mics"]:
        source_id = mic["id"]
        source = inventory_data["sources"][source_id]
        sync_parts = {p["part_id"]: p for p in (sync_data["sources"][source_id].get("parts") or [])}
        for part in parts_for(config, mic):
            doc = next((p for p in source.get("parts", []) if p["part_id"] == part.part_id), None)
            if doc is None or not doc.get("audio_path"):
                raise ConfigError(f"{part.part_id}: no extracted audio for transcription")
            sync_part = sync_parts.get(part.part_id) or {}
            if sync_part.get("master_anchor_seconds") is None:
                raise ConfigError(f"{part.part_id}: unknown master anchor; cannot map transcript")
            try:
                master_anchor = float(sync_part["master_anchor_seconds"])
                source_anchor = float(sync_part.get("source_anchor_seconds") or 0.0)
                rate = float(sync_part.get("rate") or 1.0)
            except (TypeError, ValueError) as exc:
                raise ConfigError(f"{part.part_id}: invalid transcript time mapping") from exc
            if not all(math.isfinite(value) for value in (master_anchor, source_anchor, rate)) or rate <= 0:
                raise ConfigError(f"{part.part_id}: invalid transcript time mapping")
            raw = _precomputed(config, source_id, part.part_id)
            if raw is None:
                raw = _local_transcribe(config, Path(doc["audio_path"]))
            for index, segment in enumerate(raw):
                text = str(segment.get("text") or "").strip()
                try:
                    src_start = float(segment.get("start"))
                    src_end = float(segment.get("end", src_start))
                except (TypeError, ValueError):
                    warnings.append(f"{source_id}/{part.part_id}[{index}]: invalid transcript time skipped")
                    continue
                if not math.isfinite(src_start) or not math.isfinite(src_end):
                    warnings.append(f"{source_id}/{part.part_id}[{index}]: non-finite transcript time skipped")
                    continue
                if src_end <= src_start:
                    warnings.append(f"{source_id}/{part.part_id}[{index}]: empty/inverted transcript time skipped")
                    continue
                mapped_start = master_anchor + (src_start - source_anchor) / rate
                mapped_end = master_anchor + (src_end - source_anchor) / rate
                if not math.isfinite(mapped_start) or not math.isfinite(mapped_end):
                    warnings.append(f"{source_id}/{part.part_id}[{index}]: non-finite master time skipped")
                    continue
                if mapped_end <= master_lo or (master_hi is not None and mapped_start >= master_hi):
                    # Fully outside the existing master coverage; do not pad it
                    # into a fake short segment at t=0.
                    continue
                start = max(master_lo, mapped_start)
                end = min(master_hi, mapped_end) if master_hi is not None else mapped_end
                if end <= start:
                    continue
                flags: list[str] = []
                if mapped_start < master_lo:
                    flags.append("boundary_start_clipped")
                if master_hi is not None and mapped_end > master_hi:
                    flags.append("boundary_end_clipped")
                words, words_clipped, words_dropped = _map_words(
                    segment.get("words"), master_anchor=master_anchor,
                    source_anchor=source_anchor, rate=rate,
                    master_lo=master_lo, master_hi=master_hi)
                if words_clipped:
                    flags.append("word_boundary_clipped")
                if segment.get("words") and not words:
                    flags.append("words_outside_master")
                elif words_dropped:
                    flags.append("words_partially_outside_master")
                confidence_raw = segment.get("avg_logprob", 0.0)
                no_speech_raw = segment.get("no_speech_prob", 0.0)
                try:
                    confidence = float(confidence_raw)
                    no_speech = float(no_speech_raw)
                except (TypeError, ValueError):
                    confidence, no_speech = 0.0, 1.0
                if not math.isfinite(confidence):
                    confidence = 0.0
                if not math.isfinite(no_speech):
                    no_speech = 1.0
                if not text:
                    flags.append("empty_text")
                if confidence < -1.0 or no_speech > 0.8:
                    flags.append("low_confidence")
                segment_id = _sid(source_id, part.part_id, index, round(start, 3), text)
                correction = corrections.get(segment_id, {}) if isinstance(corrections, dict) else {}
                segments.append({
                    "segment_id": segment_id,
                    "source_id": source_id,
                    "part_id": part.part_id,
                    "mic_role": mic["role"],
                    "speaker": correction.get("speaker") or mic.get("speaker") or f"mic-{mic['role']}",
                    "start": round(start, 3),
                    "end": round(end, 3),
                    "source_start": round(src_start, 3),
                    "source_end": round(src_end, 3),
                    "text": correction.get("text", text),
                    "original_text": text,
                    "words": words,
                    "avg_logprob": round(confidence, 4),
                    "no_speech_prob": round(no_speech, 4),
                    "flags": flags,
                    "correction_applied": bool(correction),
                })
    for item in segments:
        for other in segments:
            if other["source_id"] == item["source_id"]:
                continue
            overlap = min(item["end"], other["end"]) - max(item["start"], other["start"])
            if overlap > 0.15:
                if "overlap_possible" not in item["flags"]:
                    item["flags"].append("overlap_possible")
                break
    segments.sort(key=lambda s: (s["start"], s["source_id"], s["part_id"], s["segment_id"]))
    precomputed = {}
    provenance_sources = []
    for item in config.get("transcript", {}).get("sources", []):
        path = resolve_path(config, item["transcript_path"])
        key = f"{item['source_id']}::{item.get('part_id') or ''}"
        precomputed[key] = (hashlib.file_digest(path.open("rb"), "sha256").hexdigest()
                            if path.is_file() else None)
        provenance_sources.append({"source_id": item["source_id"], "part_id": item.get("part_id")})
    corrections_sha = (hashlib.file_digest(corrections_path.open("rb"), "sha256").hexdigest()
                       if corrections_path.is_file() else None)
    result = {
        "schema_version": "podcast-transcript/1.3",
        "mapping_version": TRANSCRIPT_MAPPING_VERSION,
        "project_id": config["project"]["id"],
        "language": config["transcript"].get("language", config["project"].get("language", "zh")),
        "segments": segments,
        "warnings": warnings,
        "corrections_path": str(corrections_path) if corrections_path.is_file() else None,
        "provenance": {
            "mapping_version": TRANSCRIPT_MAPPING_VERSION,
            "precomputed": precomputed,
            "corrections_sha256": corrections_sha,
            "sources": provenance_sources,
            "provider": config.get("transcript", {}).get("provider"),
            "model_path": config.get("transcript", {}).get("model_path"),
        },
    }
    atomic_json(work_dir / "transcript.json", result)
    return result
