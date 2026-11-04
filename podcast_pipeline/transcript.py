"""Word/segment transcript, A/B microphone evidence and user corrections.

This module never asks an online provider for audio. ``faster_whisper`` is used
only with a local model path from the project config; precomputed transcripts are
accepted for fixture/offline runs. Speaker evidence is evidence, not an
irreversible edit: overlapping microphones remain separate segments.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .config import ConfigError, resolve_path
from .media import read_wav
from .sources import parts_for
from .state import atomic_json

WORD_RE = re.compile(r"[^\s]+")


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


def build_transcript(config: dict[str, Any], inventory_data: dict[str, Any],
                     sync_data: dict[str, Any], work_dir: Path) -> dict[str, Any]:
    corrections_path = work_dir / "corrections.json"
    corrections = _load_json(corrections_path) if corrections_path.is_file() else {}
    segments: list[dict[str, Any]] = []
    warnings: list[str] = []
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
            master_anchor = float(sync_part["master_anchor_seconds"])
            source_anchor = float(sync_part.get("source_anchor_seconds") or 0.0)
            rate = float(sync_part.get("rate") or 1.0)
            raw = _precomputed(config, source_id, part.part_id)
            if raw is None:
                raw = _local_transcribe(config, Path(doc["audio_path"]))
            for index, segment in enumerate(raw):
                text = str(segment.get("text") or "").strip()
                src_start = float(segment.get("start", 0.0))
                src_end = float(segment.get("end", src_start))
                start = master_anchor + (src_start - source_anchor) / rate
                end = master_anchor + (src_end - source_anchor) / rate
                start = max(0.0, start)
                end = max(start + 0.05, end)
                if end <= start:
                    continue
                confidence = float(segment.get("avg_logprob", 0.0))
                no_speech = float(segment.get("no_speech_prob", 0.0))
                flags: list[str] = []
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
                    "text": correction.get("text", text),
                    "original_text": text,
                    "words": segment.get("words") or [],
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
        "schema_version": "podcast-transcript/1.2",
        "project_id": config["project"]["id"],
        "language": config["transcript"].get("language", config["project"].get("language", "zh")),
        "segments": segments,
        "warnings": warnings,
        "corrections_path": str(corrections_path) if corrections_path.is_file() else None,
        "provenance": {
            "precomputed": precomputed,
            "corrections_sha256": corrections_sha,
            "sources": provenance_sources,
            "provider": config.get("transcript", {}).get("provider"),
            "model_path": config.get("transcript", {}).get("model_path"),
        },
    }
    atomic_json(work_dir / "transcript.json", result)
    return result
