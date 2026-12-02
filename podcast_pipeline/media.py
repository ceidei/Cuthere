"""Source inventory, local audio extraction, waveform sync and drift evidence.

The sync contract is explicit: ``offset_seconds`` is the amount subtracted from a
source timestamp to put it on the master camera timeline. Positive means the
source starts later than the master reference. All sync is measured, never
inferred from filenames.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .config import ConfigError, resolve_path, source_paths
from .state import atomic_json, sha256_file

SYNC_RATE = 16_000
ENVELOPE_HOP = 160  # 10 ms at 16 kHz


def _run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", check=False)


def ffprobe(path: Path) -> dict[str, Any]:
    if shutil.which("ffprobe") is None:
        raise ConfigError("ffprobe is required for media inventory")
    proc = _run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                 "-of", "json", str(path)])
    if proc.returncode != 0:
        raise ConfigError(f"ffprobe failed for {path}: {proc.stderr.strip()[:400]}")
    return json.loads(proc.stdout)


def media_metadata(path: Path) -> dict[str, Any]:
    info = ffprobe(path)
    streams = info.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    result = {
        "path": str(path),
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
        "duration_seconds": float(info.get("format", {}).get("duration") or 0.0),
        "has_video": video is not None,
        "has_audio": audio is not None,
        "video": None,
        "audio": None,
    }
    if video:
        rate = video.get("avg_frame_rate") or "0/1"
        try:
            num, den = rate.split("/")
            fps = float(num) / float(den) if float(den) else 0.0
        except (ValueError, ZeroDivisionError):
            fps = 0.0
        result["video"] = {
            "width": video.get("width"), "height": video.get("height"),
            "fps": round(fps, 6), "codec": video.get("codec_name"),
            "frames": video.get("nb_frames"),
        }
    if audio:
        result["audio"] = {
            "sample_rate": int(audio.get("sample_rate") or 0),
            "channels": int(audio.get("channels") or 0),
            "codec": audio.get("codec_name"),
        }
    return result


def extract_audio(source: Path, cache: Path) -> Path:
    """Extract a deterministic 16 kHz mono WAV without touching the source."""
    cache.parent.mkdir(parents=True, exist_ok=True)
    if cache.is_file():
        return cache
    if shutil.which("ffmpeg") is None:
        raise ConfigError("ffmpeg is required to extract podcast audio")
    proc = _run(["ffmpeg", "-v", "error", "-y", "-i", str(source),
                 "-vn", "-ac", "1", "-ar", str(SYNC_RATE), "-c:a", "pcm_s16le", str(cache)])
    if proc.returncode != 0 or not cache.is_file():
        raise ConfigError(f"audio extraction failed for {source}: {proc.stderr.strip()[:400]}")
    return cache


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as stream:
        if stream.getsampwidth() != 2:
            raise ConfigError("sync WAV must be 16-bit PCM")
        rate = stream.getframerate()
        channels = stream.getnchannels()
        raw = stream.readframes(stream.getnframes())
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:  # defensive; extraction already made mono
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, rate


def envelope(samples: np.ndarray, hop: int = ENVELOPE_HOP) -> np.ndarray:
    count = len(samples) // hop
    if count == 0:
        return np.zeros(0, dtype=np.float64)
    frames = samples[: count * hop].astype(np.float64).reshape(count, hop)
    return np.sqrt(np.mean(frames * frames, axis=1))


def _corr_at(a: np.ndarray, b: np.ndarray, lag: int, minimum: int = 20) -> float:
    if lag >= 0:
        aa, bb = a[lag:], b[: len(a) - lag]
    else:
        aa, bb = a[: len(b) + lag], b[-lag:]
    n = min(len(aa), len(bb))
    if n < minimum:
        return -2.0
    aa = aa[:n] - aa[:n].mean()
    bb = bb[:n] - bb[:n].mean()
    denom = float(np.sqrt(np.dot(aa, aa) * np.dot(bb, bb))) + 1e-12
    return float(np.dot(aa, bb) / denom)


def best_lag(a: np.ndarray, b: np.ndarray, max_lag: int) -> dict[str, Any]:
    """Find lag L with a[L:] ~ b[:] using FFT candidate peaks + Pearson."""
    if len(a) < 30 or len(b) < 30:
        return {"lag": 0, "confidence": 0.0, "second_confidence": 0.0,
                "ambiguous": True, "samples": 0}
    max_lag = int(min(max_lag, len(a) - 20, len(b) - 20))
    nfft = 1
    while nfft < len(a) + len(b):
        nfft *= 2
    corr = np.fft.irfft(np.fft.rfft(a, nfft) * np.conj(np.fft.rfft(b, nfft)), nfft)
    lags = np.arange(-max_lag, max_lag + 1)
    values = corr[lags % nfft]
    order = np.argsort(values)[::-1]
    candidates: list[int] = []
    used = np.zeros(len(lags), dtype=bool)
    for index in order:
        if used[index]:
            continue
        candidates.append(int(lags[index]))
        used[max(0, index - 3): index + 4] = True
        if len(candidates) >= 40:
            break
    scored = [( _corr_at(a, b, lag), lag) for lag in candidates]
    scored = [item for item in scored if item[0] > -1.5]
    if not scored:
        return {"lag": 0, "confidence": 0.0, "second_confidence": 0.0,
                "ambiguous": True, "samples": 0}
    scored.sort(reverse=True)
    best_conf, best = scored[0]
    for lag in range(best - 3, best + 4):
        if -max_lag <= lag <= max_lag:
            conf = _corr_at(a, b, lag)
            if conf > best_conf:
                best_conf, best = conf, lag
    second = 0.0
    for conf, lag in scored[1:]:
        if abs(lag - best) > 20:
            second = conf
            break
    return {"lag": best, "confidence": max(0.0, min(1.0, best_conf)),
            "second_confidence": max(0.0, second),
            "ambiguous": best_conf < 0.35 or (best_conf - second) < 0.05,
            "samples": int(min(len(a), len(b)))}


def measure_sync(a: np.ndarray, b: np.ndarray, *, rate: int = SYNC_RATE,
                 max_offset_seconds: float = 180.0,
                 drift_window_seconds: float = 60.0) -> dict[str, Any]:
    hop_seconds = ENVELOPE_HOP / rate
    ea, eb = envelope(a), envelope(b)
    max_lag = int(max_offset_seconds / hop_seconds)
    peak = best_lag(ea, eb, max_lag)
    lag_seconds = peak["lag"] * hop_seconds
    windows = []
    window = max(10, int(drift_window_seconds / hop_seconds))
    global_lag = int(peak["lag"])
    pad = max(5, int(5 / hop_seconds))
    for start in range(0, max(0, len(ea) - window + 1), window):
        b_center = start - global_lag
        b_start = max(0, b_center - pad)
        b_win = eb[b_start:b_start + window + 2 * pad]
        local = best_lag(ea[start:start + window], b_win, pad)
        if local["confidence"] >= 0.25:
            absolute_lag = global_lag + pad + int(local["lag"])
            windows.append({"start_seconds": round(start * hop_seconds, 3),
                            "lag_seconds": round(absolute_lag * hop_seconds, 3),
                            "confidence": round(local["confidence"], 4)})
    drift_ppm = None
    if len(windows) >= 2:
        xs = np.array([w["start_seconds"] for w in windows], dtype=float)
        ys = np.array([w["lag_seconds"] for w in windows], dtype=float)
        slope = float(np.polyfit(xs, ys, 1)[0]) if np.ptp(xs) > 0 else 0.0
        drift_ppm = round(slope * 1_000_000, 2)
    return {"offset_seconds": round(lag_seconds, 4),
            "confidence": round(peak["confidence"], 4),
            "ambiguous": bool(peak["ambiguous"]),
            "drift_ppm": drift_ppm,
            "windows": windows,
            "method": "waveform_envelope_xcorr",
            "rate": rate,
            "max_offset_seconds": max_offset_seconds}


def inventory(config: dict[str, Any], work_dir: Path) -> dict[str, Any]:
    """Hash/probe every physical part and write inventory.json."""
    from .sources import iter_logical_sources, parts_for
    cache_dir = work_dir / "cache" / "audio"
    cache_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "schema_version": "podcast-inventory/1.1",
        "project_id": config["project"]["id"],
        "fps": config["project"]["fps"],
        "sources": {},
        "physical_sources": {},
        "warnings": [],
    }
    for item in iter_logical_sources(config):
        source_id = item["id"]
        kind = item["kind"]
        parts = []
        for part in parts_for(config, item):
            path = part.path
            if not path.is_file():
                raise ConfigError(f"source missing: {path}")
            meta = media_metadata(path)
            if kind == "camera" and not meta["has_video"]:
                raise ConfigError(f"camera part has no video: {path}")
            if kind == "mic" and not meta["has_audio"]:
                raise ConfigError(f"microphone part has no audio: {path}")
            if meta["has_audio"]:
                audio_path = extract_audio(path, cache_dir / f"{part.part_id}.wav")
            else:
                audio_path = None
                result["warnings"].append(f"{part.part_id}: camera part has no audio")
            duration = float(meta.get("duration_seconds") or 0.0)
            master_end = part.master_anchor_seconds + (duration - part.source_anchor_seconds) / part.rate
            part_doc = {
                "part_id": part.part_id,
                "logical_id": source_id,
                "kind": kind,
                "role": item.get("role") or ("camera" if kind == "camera" else None),
                "path": str(path),
                "sha256": meta["sha256"],
                "size_bytes": meta["size_bytes"],
                "duration_seconds": duration,
                "has_video": meta["has_video"],
                "has_audio": meta["has_audio"],
                "audio_path": str(audio_path) if audio_path else None,
                "video": meta.get("video"),
                "audio": meta.get("audio"),
                "source_anchor_seconds": part.source_anchor_seconds,
                "master_anchor_seconds": part.master_anchor_seconds,
                "rate": part.rate,
                "master_start_seconds": part.master_anchor_seconds,
                "master_end_seconds": round(master_end, 6),
                "anchor_explicit": part.explicit_anchor,
            }
            parts.append(part_doc)
            result["physical_sources"][part.part_id] = part_doc
        if not parts:
            raise ConfigError(f"{source_id} has no physical parts")
        first = parts[0]
        source = {
            "id": source_id,
            "kind": kind,
            "role": item.get("role") or first.get("role"),
            "path": first["path"],
            "sha256": first["sha256"],
            "size_bytes": first["size_bytes"],
            "duration_seconds": max(p["master_end_seconds"] for p in parts),
            "has_video": any(p["has_video"] for p in parts),
            "has_audio": any(p["has_audio"] for p in parts),
            "audio_path": first["audio_path"],
            "video": first.get("video"),
            "audio": first.get("audio"),
            "parts": parts,
            "master_start_seconds": min(p["master_start_seconds"] for p in parts),
            "master_end_seconds": max(p["master_end_seconds"] for p in parts),
        }
        result["sources"][source_id] = source
    atomic_json(work_dir / "inventory.json", result)
    return result


def sync(config: dict[str, Any], inventory_data: dict[str, Any], work_dir: Path) -> dict[str, Any]:
    """Resolve each physical part's master clock; no filename/zero guessing."""
    from .sources import iter_logical_sources, parts_for
    logical = list(iter_logical_sources(config))
    reference = None
    for item in logical:
        if item["kind"] != "camera":
            continue
        for part in parts_for(config, item):
            doc = inventory_data["physical_sources"].get(part.part_id)
            if doc and doc.get("audio_path"):
                reference = doc
                break
        if reference:
            break
    ref_samples = None
    if reference:
        ref_samples, _ = read_wav(Path(reference["audio_path"]))
    max_offset = float(config["sync"]["max_offset_seconds"])
    window = float(config["sync"]["drift_window_seconds"])
    result = {
        "schema_version": "podcast-sync/1.1",
        "master_source_id": reference["logical_id"] if reference else None,
        "sources": {},
        "warnings": [],
    }
    for item in logical:
        source_id = item["id"]
        part_entries = []
        for part in parts_for(config, item):
            doc = inventory_data["physical_sources"][part.part_id]
            if part.rate != 1.0:
                raise ConfigError(f"{part.part_id}: rate {part.rate} requires a derived audio/time mapping; "
                                  "ordinary XML speed cannot represent it")
            if part.explicit_anchor:
                offset = part.source_anchor_seconds - part.master_anchor_seconds
                entry = {"part_id": part.part_id, "offset_seconds": round(offset, 6),
                         "master_anchor_seconds": part.master_anchor_seconds,
                         "source_anchor_seconds": part.source_anchor_seconds,
                         "rate": part.rate, "confidence": 1.0, "ambiguous": False,
                         "drift_ppm": 0.0, "method": "configured_anchor"}
            elif reference is not None and doc.get("audio_path") and part.part_id == reference["part_id"]:
                entry = {"part_id": part.part_id, "offset_seconds": 0.0,
                         "master_anchor_seconds": 0.0, "source_anchor_seconds": 0.0,
                         "rate": 1.0, "confidence": 1.0, "ambiguous": False,
                         "drift_ppm": 0.0, "method": "reference"}
            elif reference is not None and ref_samples is not None and doc.get("audio_path"):
                samples, rate = read_wav(Path(doc["audio_path"]))
                measured = measure_sync(samples, ref_samples, rate=rate,
                                        max_offset_seconds=max_offset,
                                        drift_window_seconds=window)
                offset = float(measured["offset_seconds"])
                entry = {"part_id": part.part_id, "offset_seconds": offset,
                         "master_anchor_seconds": -offset, "source_anchor_seconds": 0.0,
                         "rate": 1.0, "confidence": measured["confidence"],
                         "ambiguous": measured["ambiguous"],
                         "drift_ppm": measured.get("drift_ppm"),
                         "windows": measured.get("windows", []),
                         "method": "waveform_envelope_xcorr"}
                if measured["ambiguous"] or measured["confidence"] < float(config["sync"]["min_confidence"]):
                    result["warnings"].append(
                        f"{part.part_id}: sync confidence {measured['confidence']:.3f} is below threshold")
            else:
                entry = {"part_id": part.part_id, "offset_seconds": None,
                         "master_anchor_seconds": None, "source_anchor_seconds": None,
                         "rate": 1.0, "confidence": 0.0, "ambiguous": True,
                         "drift_ppm": None, "method": "unknown_alignment"}
                result["warnings"].append(f"{part.part_id}: unknown alignment; provide a manual anchor")
            part_entries.append(entry)
        first = part_entries[0] if part_entries else {}
        result["sources"][source_id] = {
            "offset_seconds": first.get("offset_seconds"),
            "confidence": first.get("confidence", 0.0),
            "ambiguous": first.get("ambiguous", True),
            "drift_ppm": first.get("drift_ppm"),
            "method": first.get("method", "unknown"),
            "parts": part_entries,
        }
    atomic_json(work_dir / "sync.json", result)
    return result
