"""Microphone decisions and edited-clock delivery stems.

Canonical model:
- decisions are made in master time from retained transcript/activity;
- each EDL retained interval maps to its physical source sample range;
- stems are assembled on the edited clock, once per destination sample;
- source_anchor, master_anchor, part boundaries and canonical rollover choice
  are honored;
- native source audio is used for delivery (48 kHz, 24-bit by default); 16 kHz
  inventory audio remains analysis-only. Classic PCM uses wave's fast path;
  valid WAVE_FORMAT_EXTENSIBLE PCM (common for FFmpeg 24-bit output) is read
  through a small RIFF header parser because Python 3.11's wave module rejects
  that container.

The legacy default (16-bit) exists only for the unchanged synthetic audit
compatibility path; the pipeline explicitly requests 48 kHz/24-bit.
"""
from __future__ import annotations

import json
import re
import struct
from difflib import SequenceMatcher
import math
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .config import ConfigError
from .coverage import plan_interval
from .state import atomic_json, sha256_file

DEFAULT_DELIVERY_RATE = 48_000
ATTACK_SECONDS = 0.12
RELEASE_SECONDS = 0.20
SPILL_GAIN = 0.08
AMBIENT_GAIN = 0.15

# Python 3.11's wave module rejects WAVE_FORMAT_EXTENSIBLE (0xFFFE), although
# FFmpeg emits it for ordinary 24-bit PCM WAVs. Read the small RIFF header
# ourselves for that valid PCM container; classic PCM stays on wave's fast path.
_WAVE_FORMAT_EXTENSIBLE = 0xFFFE
_PCM_SUBFORMAT_GUID = bytes.fromhex("0100000000001000800000aa00389b71")


def _decode_wav_bytes(raw: bytes, width: int, channels: int) -> np.ndarray:
    if width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v & 0x800000, v - 0x1000000, v)
        data = v.astype(np.float32) / 8388608.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ConfigError(f"unsupported WAV sample width {width}")
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data


def _extensible_wav_info(path: Path) -> dict[str, int]:
    """Validate and read the native format of a PCM WAVE_FORMAT_EXTENSIBLE file.

    Python 3.11's wave module rejects format tag 0xFFFE. FFmpeg commonly writes
    that valid tag for 24-bit PCM, so parse the RIFF chunks without loading the
    audio payload. Only PCM subformat is accepted here; other extensible
    subformats remain unsupported rather than being silently mis-decoded.
    """
    with path.open("rb") as stream:
        header = stream.read(12)
        if len(header) != 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
            raise ConfigError(f"not a RIFF/WAVE file: {path}")
        fmt: bytes | None = None
        data_offset: int | None = None
        data_size: int | None = None
        while True:
            chunk = stream.read(8)
            if len(chunk) < 8:
                break
            chunk_id = chunk[:4]
            size = struct.unpack("<I", chunk[4:])[0]
            if chunk_id == b"fmt ":
                fmt = stream.read(size)
                if len(fmt) != size:
                    raise ConfigError(f"truncated WAV fmt chunk: {path}")
                if size % 2:
                    stream.seek(1, 1)
            elif chunk_id == b"data":
                data_offset = stream.tell()
                data_size = size
                break
            else:
                stream.seek(size + (size % 2), 1)
    if fmt is None or data_offset is None or data_size is None:
        raise ConfigError(f"WAV has no fmt/data chunk: {path}")
    if len(fmt) < 40 or struct.unpack_from("<H", fmt, 0)[0] != _WAVE_FORMAT_EXTENSIBLE:
        raise ConfigError(f"not an extensible PCM WAV: {path}")
    channels, rate, _byte_rate, block_align, bits = struct.unpack_from("<HIIHH", fmt, 2)
    if len(fmt) < 40 or struct.unpack_from("<H", fmt, 16)[0] < 22:
        raise ConfigError(f"invalid WAV extensible fmt size: {path}")
    subformat = fmt[24:40]
    if subformat != _PCM_SUBFORMAT_GUID:
        raise ConfigError(f"unsupported WAV extensible subformat: {path}")
    width = bits // 8
    if channels < 1 or rate <= 0 or width not in (2, 3, 4):
        raise ConfigError(f"unsupported WAV PCM format in {path}")
    if block_align != channels * width:
        raise ConfigError(f"WAV block alignment does not match channels/width: {path}")
    actual_size = path.stat().st_size
    if data_offset + data_size > actual_size:
        raise ConfigError(f"truncated WAV data chunk: {path}")
    return {"channels": int(channels), "rate": int(rate), "width": width,
            "block_align": int(block_align), "data_offset": int(data_offset),
            "data_size": int(data_size), "frames": int(data_size // block_align)}


def _read_native_slice(path: Path, start_sample: int, end_sample: int | None) -> tuple[np.ndarray, int]:
    """Decode only the requested native sample range (no full-file reads)."""
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as stream:
                rate = stream.getframerate()
                channels = stream.getnchannels()
                width = stream.getsampwidth()
                total = stream.getnframes()
                start = max(0, min(int(start_sample), total))
                end = total if end_sample is None else max(start, min(int(end_sample), total))
                stream.setpos(start)
                raw = stream.readframes(end - start)
            return _decode_wav_bytes(raw, width, channels), rate
        except wave.Error:
            info = _extensible_wav_info(path)
            start = max(0, min(int(start_sample), info["frames"]))
            end = info["frames"] if end_sample is None else max(start, min(int(end_sample), info["frames"]))
            with path.open("rb") as stream:
                stream.seek(info["data_offset"] + start * info["block_align"])
                raw = stream.read((end - start) * info["block_align"])
            if len(raw) != (end - start) * info["block_align"]:
                raise ConfigError(f"truncated WAV sample range: {path}")
            return _decode_wav_bytes(raw, info["width"], info["channels"]), info["rate"]
    # Non-WAV delivery sources are decoded to 48 kHz float through ffmpeg.
    start_seconds = max(0.0, start_sample / DEFAULT_DELIVERY_RATE)
    duration = None if end_sample is None else max(0.0, (end_sample - start_sample) / DEFAULT_DELIVERY_RATE)
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start_seconds:.9f}", "-i", str(path)]
    if duration is not None:
        cmd += ["-t", f"{duration:.9f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(DEFAULT_DELIVERY_RATE), "-f", "f32le", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        raise ConfigError(f"cannot decode native audio {path}: {proc.stderr.decode()[:300]}")
    return np.frombuffer(proc.stdout, dtype="<f4").copy(), DEFAULT_DELIVERY_RATE

def _write_wav(path: Path, data: np.ndarray, rate: int, bits: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(data, -1.0, 1.0)
    if bits == 16:
        raw = (clipped * 32767).astype("<i2").tobytes()
    elif bits == 24:
        v = np.ascontiguousarray((clipped * 8388607).astype("<i4"))
        raw = v.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    else:
        raise ConfigError("pcm bits must be 16 or 24")
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(bits // 8)
        stream.setframerate(rate)
        stream.writeframes(raw)


def _overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return min(a_end, b_end) - max(a_start, b_start)


def _part_at(inventory: dict[str, Any], mic: str, master: float) -> tuple[dict[str, Any], float] | None:
    for part in inventory.get("sources", {}).get(mic, {}).get("parts", []):
        start = max(0.0, float(part.get("master_start_seconds", 0.0)))
        end = float(part.get("master_end_seconds", 0.0))
        if start <= master < end:
            source = float(part.get("source_anchor_seconds", 0.0)) + (
                master - float(part.get("master_anchor_seconds", 0.0)))
            return part, source
    return None


_EVIDENCE_CACHE: dict[tuple[str, str, int], dict[str, Any]] = {}


def _lagged_peak(xa: np.ndarray, xb: np.ndarray, max_lag: int) -> tuple[float, int, float]:
    """Return (peak normalized correlation, lag samples, zero-lag correlation)."""
    n = min(len(xa), len(xb))
    xa = xa[:n].astype(np.float64)
    xb = xb[:n].astype(np.float64)
    xa -= xa.mean(); xb -= xb.mean()
    denom = np.sqrt(np.sum(xa * xa) * np.sum(xb * xb))
    if denom <= 1e-12:
        return 0.0, 0, 0.0
    zero = float(np.dot(xa, xb) / denom)
    nfft = 1 << int(np.ceil(np.log2(2 * n)))
    corr = np.fft.irfft(np.fft.rfft(xa, nfft) * np.conj(np.fft.rfft(xb, nfft)), nfft)
    max_lag = min(max_lag, n - 1)
    positive = corr[:max_lag + 1]
    negative = corr[-max_lag:] if max_lag else np.zeros(0)
    window = np.concatenate([negative, positive]) / denom
    lags = np.arange(-max_lag, max_lag + 1)
    idx = int(np.argmax(np.abs(window)))
    return float(window[idx]), int(lags[idx]), zero


def _audio_evidence(inventory: dict[str, Any], a: str, b: str, master: float) -> dict[str, Any]:
    """Bounded lag-aligned evidence with level, residual and explicit uncertainty.

    Same physical signal delayed 3-28 ms is not a second voice. Peak correlation
    is evidence, not proof; a residual secondary voice keeps both channels and
    is labelled uncertain rather than distinct_voices.
    """
    pa = _part_at(inventory, a, master)
    pb = _part_at(inventory, b, master)
    if not pa or not pb:
        return {"state": "unknown", "correlation": None, "reason": "no part coverage"}
    key = (str(pa[0].get("audio_path")), str(pb[0].get("audio_path")),
           str(pa[0].get("part_id")), str(pb[0].get("part_id")),
           round(float(pa[1]), 6), round(float(pb[1]), 6), 0.6, "lag-v2")
    if key in _EVIDENCE_CACHE:
        return dict(_EVIDENCE_CACHE[key])
    sa, sb = pa[0].get("audio_path"), pb[0].get("audio_path")
    if not sa or not sb:
        return {"state": "unknown", "correlation": None, "reason": "no analysis audio"}
    xa, ra = _read_native_slice(Path(sa), int(pa[1] * 16000), int((pa[1] + 0.6) * 16000))
    xb, rb = _read_native_slice(Path(sb), int(pb[1] * 16000), int((pb[1] + 0.6) * 16000))
    n = min(len(xa), len(xb), 7200)
    if n < 400:
        return {"state": "unknown", "correlation": None, "reason": "too little audio"}
    xa, xb = xa[:n], xb[:n]
    rms_a = float(np.sqrt(np.mean(xa ** 2)))
    rms_b = float(np.sqrt(np.mean(xb ** 2)))
    if np.std(xa) < 1e-6 or np.std(xb) < 1e-6:
        result = {"state": "unknown", "correlation": 0.0, "rms_a": rms_a, "rms_b": rms_b,
                  "reason": "silent analysis window"}
        _EVIDENCE_CACHE[key] = result
        return dict(result)
    peak, lag, zero = _lagged_peak(xa, xb, int(0.15 * 16000))
    level_db = 20 * np.log10(max(rms_a, 1e-9) / max(rms_b, 1e-9))
    # Residual after aligning/scaling the louder channel against the quieter one.
    if lag >= 0:
        ref = xa[lag:lag + max(0, n - lag)]
        other = xb[:len(ref)]
    else:
        other = xb[-lag:-lag + max(0, n + lag)]
        ref = xa[:len(other)]
    if len(ref) < 200:
        residual_ratio = 1.0
    else:
        scale = float(np.dot(ref, other) / max(1e-12, np.dot(other, other)))
        residual = ref - scale * other
        residual_ratio = float(np.sqrt(np.mean(residual ** 2)) / max(1e-9, np.sqrt(np.mean(ref ** 2))))
    if max(rms_a, rms_b) < 0.002:
        state = "unknown"
    elif abs(peak) >= 0.55:
        if residual_ratio > 0.10:
            state = "possible_overlap_secondary_voice"
        elif abs(level_db) >= 2.0:
            state = "same_voice_spill"
        else:
            state = "same_voice_spill"
    elif abs(peak) <= 0.35:
        state = "possible_distinct_low_correlation"
    else:
        state = "uncertain"
    result = {"state": state,
              "zero_lag_correlation": round(zero, 4),
              "peak_correlation": round(peak, 4),
              "lag_ms": round(lag / 16000 * 1000, 2),
              "level_db": round(level_db, 2),
              "residual_ratio": round(residual_ratio, 3),
              "rms_a": round(rms_a, 6), "rms_b": round(rms_b, 6),
              "reason": "bounded +/-150 ms lag-aligned analysis-cache correlation"}
    if len(_EVIDENCE_CACHE) > 5000:
        _EVIDENCE_CACHE.clear()
    _EVIDENCE_CACHE[key] = result
    return dict(result)


def _three_mic_overlap(inventory, mic, competitors, time):
    pairs = {peer: _audio_evidence(inventory, mic, peer, time) for peer in competitors} if inventory else {}
    suppressed = any(
        sample.get("state") == "same_voice_spill"
        and (float(sample.get("rms_b") or 0), peer) > (float(sample.get("rms_a") or 0), mic)
        for peer, sample in pairs.items()
    )
    if suppressed:
        return SPILL_GAIN, "same-voice spill: another active microphone has direct pickup", "same_voice_spill", pairs
    # Retain plausible interjections while preventing three full-gain copies of the room.
    return 1.0 / np.sqrt(len(competitors) + 1), "three-mic overlap or uncertain identity kept audible", "three_mic_overlap", pairs


def build_decisions(edl: dict[str, Any], transcript: dict[str, Any], fps: int,
                    inventory: dict[str, Any] | None = None, *,
                    confirmed_turns: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Master-time activity decisions split at turn boundaries."""
    mics = [m for m in edl.get("source_map", {}) if edl["source_map"][m].get("kind") == "mic"]
    source_segments = edl.get("segments") or transcript.get("segments", [])
    segments = [s for s in source_segments if s.get("selected", True)]
    turns = confirmed_turns or []
    retained = [
        (float(interval.get("source_start", interval.get("start", 0.0))),
         float(interval.get("source_end", interval.get("end", 0.0))))
        for interval in edl.get("timeline", [])
    ]
    for turn in turns:
        covered = sum(max(0.0, _overlap(turn["start"], turn["end"], start, end)) for start, end in retained)
        label = f"confirmed turn {turn['mic']} {turn['start']:g}–{turn['end']:g}"
        if covered + 1e-6 < turn["end"] - turn["start"]:
            raise ConfigError(f"{label} contains unretained audio; restore the source speech or revise its turn")
        for interval, (start, end) in zip(edl.get("timeline", []), retained):
            if _overlap(turn["start"], turn["end"], start, end) <= 0:
                continue
            for gap in interval.get("coverage", {}).get(turn["mic"], {}).get("gaps", []):
                offset = start - interval["start_frame"] / fps
                a = offset + gap["start_frame"] / fps
                b = offset + gap["end_frame"] / fps
                if _overlap(turn["start"], turn["end"], a, b) > 1e-6:
                    raise ConfigError(f"{label} crosses a gap in the original microphone recording")
    result = {"schema_version": "podcast-mic-mix/1.1", "fps": fps, "mics": {}}
    for mic in mics:
        intervals = []
        for interval in edl.get("timeline", []):
            master_start = float(interval.get("source_start", interval.get("start", 0.0)))
            master_end = float(interval.get("source_end", interval.get("end", 0.0)))
            # Split at every retained turn boundary in this union interval.
            boundaries = {master_start, master_end}
            protected = [turn for turn in turns
                         if _overlap(master_start, master_end, turn["start"], turn["end"]) > 0]
            for turn in protected:
                boundaries.add(max(master_start, turn["start"]))
                boundaries.add(min(master_end, turn["end"]))
            for segment in segments:
                if segment.get("source_id") in (mic, *[m for m in mics if m != mic]):
                    if _overlap(master_start, master_end, float(segment["start"]), float(segment["end"])) > 0:
                        boundaries.add(max(master_start, float(segment["start"])))
                        boundaries.add(min(master_end, float(segment["end"])))
            points = sorted(boundaries)
            for left, right in zip(points, points[1:]):
                if right <= left:
                    continue
                verified = next((turn for turn in protected
                                 if turn["start"] <= left and right <= turn["end"]), None)
                if verified:
                    secondary = mic in verified.get("overlap_mics", [])
                    gain = 1.0 if mic == verified["mic"] else 0.35 if secondary else SPILL_GAIN
                    intervals.append({"master_start": round(left, 6), "master_end": round(right, 6),
                                      "start_frame": int(round(left * fps)), "end_frame": int(round(right * fps)),
                                      "gain": gain, "reason": f"confirmed primary microphone: {verified['mic']}",
                                      "confidence": 1.0, "overlap": bool(verified.get("overlap_mics")),
                                      "evidence": "confirmed_turn", "audio_evidence": None})
                    continue
                boundary_tolerance = 1.0 / fps
                own = [s for s in segments if s.get("source_id") == mic
                       and _overlap(left, right, float(s["start"]), float(s["end"])) > -boundary_tolerance]
                other = [s for s in segments if s.get("source_id") != mic
                         and _overlap(left, right, float(s["start"]), float(s["end"])) > -boundary_tolerance]
                simultaneous = any(
                    _overlap(float(a["start"]), float(a["end"]), float(b["start"]), float(b["end"])) > 1.0 / fps
                    for a in own for b in other)
                if len(mics) == 3 and own and other and simultaneous:
                    peers = sorted({s["source_id"] for s in other if s.get("source_id") in mics
                                    and any(_overlap(float(a["start"]), float(a["end"]),
                                                     float(s["start"]), float(s["end"])) > 1.0 / fps for a in own)})
                    gain, reason, evidence, evidence_audio = _three_mic_overlap(inventory, mic, peers, (left + right) / 2)
                    simultaneous = evidence != "same_voice_spill"
                elif own and other and simultaneous:
                    evidence_audio = _audio_evidence(inventory, mic, next(m for m in mics if m != mic),
                                                     (left + right) / 2) if inventory else {"state": "transcript_only"}
                    state = evidence_audio.get("state")
                    own_texts = [re.sub(r"\s+", "", str(s.get("text") or "")) for s in own]
                    other_texts = [re.sub(r"\s+", "", str(s.get("text") or "")) for s in other]
                    own_texts = [x for x in own_texts if x]
                    other_texts = [x for x in other_texts if x]
                    text_ratio = 0.0
                    for a_text in own_texts:
                        for b_text in other_texts:
                            text_ratio = max(text_ratio, SequenceMatcher(None, a_text, b_text).ratio())
                    # Text may disambiguate only an uncertain window. It must not
                    # erase measured secondary activity: same words can be a real
                    # two-person backchannel/laughter.
                    if state == "uncertain" and text_ratio >= 0.75:
                        state = "same_voice_spill"
                    elif state == "uncertain" and text_ratio < 0.45:
                        state = "possible_overlap_secondary_voice"
                    if state == "same_voice_spill":
                        own_rms = float(evidence_audio.get("rms_a") or 0.0)
                        other_rms = float(evidence_audio.get("rms_b") or 0.0)
                        if own_rms >= other_rms:
                            gain, reason, evidence = 1.0, "same-voice spill: this mic is direct", "same_voice_spill"
                        else:
                            gain, reason, evidence = SPILL_GAIN, "same-voice spill: other mic is direct", "same_voice_spill"
                        simultaneous = False
                    elif state == "possible_distinct_low_correlation":
                        gain, reason, evidence = 1.0, "low aligned correlation is not proof of two voices; kept audible", "possible_distinct_low_correlation"
                    elif state == "possible_overlap_secondary_voice":
                        gain, reason, evidence = 1.0, "residual secondary activity: possible true overlap kept audible", "possible_overlap_secondary_voice"
                    elif state == "uncertain":
                        gain, reason, evidence = 1.0, "overlap identity uncertain: kept audible", "uncertain_audio"
                    else:
                        gain, reason, evidence = 1.0, "simultaneous transcript turns: both audible", "transcript_overlap"
                elif own:
                    gain, reason, evidence = 1.0, "direct speech on this microphone", "own_activity"
                elif other:
                    gain, reason, evidence = SPILL_GAIN, "spill only; other microphone is direct", "other_activity"
                else:
                    gain, reason, evidence = AMBIENT_GAIN, "no retained speech; conservative floor", "no_activity"
                intervals.append({"master_start": round(left, 6), "master_end": round(right, 6),
                                  "start_frame": int(round(left * fps)),
                                  "end_frame": int(round(right * fps)),
                                  "gain": gain, "reason": reason, "confidence": 0.8 if evidence == "transcript_overlap" else 0.7,
                                  "overlap": bool(own and other and simultaneous), "evidence": evidence,
                                  "audio_evidence": evidence_audio if own and other and simultaneous else None})
        result["mics"][mic] = {"intervals": intervals,
                               "policy": "confirmed primary turns take precedence over inferred activity"}
    return result


def _gain_curve(intervals: list[dict[str, Any]], samples: int, fps: int) -> np.ndarray:
    """Compatibility wrapper over the same production envelope implementation."""
    times = np.arange(samples, dtype=np.float64) / 48000.0
    return _gain_vector(times, times * fps, intervals, 48000, fps)



def _normalize_piece(piece: dict[str, Any], fps: int) -> dict[str, Any]:
    """Normalize one coverage piece with integer frames as authority.

    Missing required source fields are an actionable failure, never a silent 0.
    """
    result = dict(piece)
    for key in ("part_id", "start_frame", "end_frame"):
        if key not in result:
            raise ConfigError(f"coverage piece missing {key}: {piece!r}")
    if "source_in_frame" not in result or "source_out_frame" not in result:
        # Legacy fixtures may only carry float seconds; accept those explicitly.
        if "source_in" in result and "source_out" in result:
            result["source_in_frame"] = int(round(float(result["source_in"]) * fps))
            result["source_out_frame"] = int(round(float(result["source_out"]) * fps))
        else:
            raise ConfigError(f"coverage piece has no source range: {piece!r}")
    source_in = int(result["source_in_frame"])
    source_out = int(result["source_out_frame"])
    if source_out <= source_in:
        raise ConfigError(f"coverage piece has empty source range: {piece!r}")
    result["source_in_frame"] = source_in
    result["source_out_frame"] = source_out
    # Frames are authoritative; expose float seconds consistently for all callers.
    result["source_in"] = source_in / fps
    result["source_out"] = source_out / fps
    return result


def _source_pieces(edl: dict[str, Any], mic: str, interval: dict[str, Any],
                   parts: list[dict[str, Any]], fps: int) -> list[dict[str, Any]]:
    """Canonical physical pieces for one mic/EDL interval.

    Prefer the EDL coverage plan. For legacy/audit fixtures without a plan,
    derive the same canonical first-part coverage, de-duplicating rollover.
    """
    plan = (interval.get("coverage") or {}).get(mic)
    known = {p["part_id"] for p in parts}
    if plan and plan.get("pieces") and all(p.get("part_id") in known for p in plan["pieces"]):
        interval_source_start = float(interval.get("source_start_frame", round(float(interval.get("source_start", interval.get("start", 0.0))) * fps))) / fps
        interval_start_frame = int(interval.get("start_frame", round(float(interval.get("start", 0.0)) * fps)))
        result = []
        for raw in plan["pieces"]:
            piece = _normalize_piece(raw, fps)
            piece["master_start"] = interval_source_start + (piece["start_frame"] - interval_start_frame) / fps
            piece["master_end"] = interval_source_start + (piece["end_frame"] - interval_start_frame) / fps
            result.append(piece)
        return result
    # A cached EDL may already be bound to previous derived stems. When the
    # source set changed and those stems are gone, rebuild the canonical
    # frame-quantized coverage from the original parts rather than reading stale
    # stem IDs. This is the same plan that produced the video mapping.
    plan = plan_interval(interval, {"id": mic, "parts": [
        {**part, "path": part.get("path") or part.get("audio_path")} for part in parts]}, fps)
    pieces = []
    interval_source_start = float(interval.get("source_start_frame", round(float(interval.get("source_start", interval.get("start", 0.0))) * fps))) / fps
    interval_start_frame = int(interval.get("start_frame", round(float(interval.get("start", 0.0)) * fps)))
    for piece in plan.get("pieces") or []:
        pieces.append({"part_id": piece["part_id"],
                       "start_frame": piece["start_frame"],
                       "end_frame": piece["end_frame"],
                       "source_in_frame": piece["source_in_frame"],
                       "source_out_frame": piece["source_out_frame"],
                       "source_in": piece["source_in_frame"] / fps,
                       "source_out": piece["source_out_frame"] / fps,
                       "path": piece["path"],
                       "master_start": interval_source_start + (piece["start_frame"] - interval_start_frame) / fps,
                       "master_end": interval_source_start + (piece["end_frame"] - interval_start_frame) / fps})
    return [_normalize_piece(piece, fps) for piece in pieces]


def _resample(samples: np.ndarray, target: int) -> np.ndarray:
    if target <= 0:
        return np.zeros(0, dtype=np.float32)
    if len(samples) == target:
        return samples.astype(np.float32, copy=False)
    if len(samples) == 0:
        return np.zeros(target, dtype=np.float32)
    x = np.linspace(0.0, 1.0, len(samples), endpoint=False)
    y = np.linspace(0.0, 1.0, target, endpoint=False)
    return np.interp(y, x, samples).astype(np.float32)


def _native_rate(path: Path) -> int:
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as stream:
                return stream.getframerate()
        except wave.Error:
            return _extensible_wav_info(path)["rate"]
    return DEFAULT_DELIVERY_RATE


def _gain_vector(master_times: np.ndarray, dest_frames: np.ndarray,
                 intervals: list[dict[str, Any]], rate: int, fps: int) -> np.ndarray:
    """Continuous gain envelope shared by production rendering and compatibility.

    At an adjacent boundary the old gain is held at the boundary sample and the
    inferred attack begins after it. A confirmed turn reaches its gain at the
    annotated onset and holds that gain through the annotated end. If room is
    available outside a confirmed turn, ramp into it over at most 12 ms.
    """
    if not intervals:
        return np.full(len(master_times), AMBIENT_GAIN, dtype=np.float32)
    master_mode = any("master_start" in item for item in intervals)
    attack = ATTACK_SECONDS
    release = RELEASE_SECONDS
    keys: list[tuple[float, float]] = []
    previous_start: float | None = None
    previous_end: float | None = None
    previous_gain: float | None = None
    previous_confirmed = False
    for item in sorted(intervals, key=lambda i: float(i.get("master_start", i["start_frame"] / fps))):
        if master_mode:
            start = float(item.get("master_start", item["start_frame"] / fps))
            end = float(item.get("master_end", item["end_frame"] / fps))
        else:
            start = float(item["start_frame"]) / fps
            end = float(item["end_frame"]) / fps
        gain = float(item["gain"])
        confirmed = item.get("evidence") == "confirmed_turn"
        if previous_end is None:
            keys.append((start, gain))
        elif confirmed and start <= previous_end:
            if gain != previous_gain and not previous_confirmed and start == previous_end:
                keys.pop()
                keys.append((max(previous_start, start - 0.012), previous_gain))
            keys.append((start, gain))
        elif start > previous_end:
            rel_end = min(start, previous_end + release)
            keys.append((previous_end, previous_gain))
            if confirmed:
                keys.append((min(rel_end, max(previous_end, start - 0.012)), 0.0))
                keys.append((start, gain))
            else:
                keys.append((rel_end, 0.0))
                if rel_end < start:
                    keys.append((start, 0.0))
                keys.append((start, 0.0))
                keys.append((min(end, start + attack), gain))
        else:
            keys.append((start, previous_gain))
            if gain != previous_gain:
                keys.append((min(end, start + attack), gain))
        keys.append((end, gain))
        previous_start = start
        previous_end = end
        previous_gain = gain
        previous_confirmed = confirmed
    keys.sort(key=lambda pair: pair[0])
    xs = np.array([k[0] for k in keys], dtype=np.float64)
    ys = np.array([k[1] for k in keys], dtype=np.float32)
    times = master_times if master_mode else dest_frames / fps
    # Exact edit-frame starts can be one ULP below their annotated value.
    return np.interp(times + 1e-10, xs, ys, left=AMBIENT_GAIN, right=AMBIENT_GAIN).astype(np.float32)



def render_stems(edl: dict[str, Any], inventory: dict[str, Any], decisions: dict[str, Any],
                 out_dir: Path, fps: int, *, rate: int = DEFAULT_DELIVERY_RATE,
                 pcm_bits: int = 16) -> dict[str, Any]:
    """Assemble exact retained source ranges into edited-clock stems.

    The legacy default is 16-bit for unchanged synthetic audit compatibility;
    the pipeline passes rate=48000, pcm_bits=24 explicitly.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    duration_frames = int(edl.get("duration_frames") or 0)
    samples = max(1, int(round(duration_frames / fps * rate)))
    stems: dict[str, Any] = {}
    for mic, decision in decisions["mics"].items():
        source = inventory["sources"][mic]
        parts = source.get("parts") or []
        stem = np.zeros(samples, dtype=np.float32)
        # Gain decisions are master-time; map each destination sample to master.
        decision_intervals = decision.get("intervals", [])
        for interval in edl.get("timeline", []):
            master_start = float(interval.get("source_start_frame", round(float(interval.get("source_start", interval.get("start", 0.0))) * fps))) / fps
            dest_start_sec = float(interval.get("start_frame", round(float(interval.get("start", 0.0)) * fps))) / fps
            pieces = _source_pieces(edl, mic, interval, parts, fps)
            for raw_piece in pieces:
                piece = _normalize_piece(raw_piece, fps)
                piece_master_start = float(piece.get("master_start", master_start + (piece["start_frame"] / fps - dest_start_sec)))
                dest_start = int(round(float(piece["start_frame"]) / fps * rate))
                dest_end = int(round(float(piece["end_frame"]) / fps * rate))
                if dest_end <= dest_start:
                    continue
                part = next((p for p in parts if p["part_id"] == piece["part_id"]), None)
                if part is None:
                    raise ConfigError(f"{mic}: coverage part {piece['part_id']} missing")
                path = Path(part.get("path") or part.get("audio_path"))
                native_rate = _native_rate(path)
                source_in = int(round(float(piece.get("source_in", 0.0)) * native_rate))
                source_out = int(round(float(piece.get("source_out", 0.0)) * native_rate))
                if source_out <= source_in:
                    continue
                native, native_rate = _read_native_slice(path, source_in, source_out)
                if len(native) == 0:
                    continue
                segment = _resample(native, dest_end - dest_start)
                master_at_dest = float(piece.get("master_start", master_start)) + np.arange(dest_end - dest_start) / rate
                dest_frames = float(piece["start_frame"]) + np.arange(dest_end - dest_start) / rate * fps
                gain_curve = _gain_vector(master_at_dest, dest_frames, decision_intervals, rate, fps)
                stem[dest_start:dest_end] = segment * gain_curve
        peak = float(np.max(np.abs(stem))) if len(stem) else 0.0
        scale = 1.0
        if peak > 0.98:
            scale = 0.98 / peak
            stem *= scale
        path = out_dir / f"{mic}.wav"
        _write_wav(path, stem, rate, pcm_bits)
        stems[mic] = {"path": str(path), "sha256": sha256_file(path),
                      "samples": samples, "duration_frames": duration_frames,
                      "rate": rate, "pcm_bits": pcm_bits,
                      "channels": 1, "peak_linear": peak, "normalization_scale": scale}
    return stems


def bind_edl(edl: dict[str, Any], stems: dict[str, Any], fps: int) -> dict[str, Any]:
    """Bind derived stems into EDL audio coverage; originals stay in inventory."""
    if "original_source_map" not in edl:
        import copy
        edl["original_source_map"] = copy.deepcopy(edl.get("source_map", {}))
        edl["original_coverage"] = {
            str(interval.get("interval_id")): copy.deepcopy(interval.get("coverage", {}))
            for interval in edl.get("timeline", [])}
    for mic, stem in stems.items():
        part_id = f"mix-{mic}"
        part = {"part_id": part_id, "logical_id": mic, "kind": "mic",
                "path": stem["path"], "sha256": stem["sha256"],
                "duration_seconds": stem["duration_frames"] / fps,
                "duration_frames": stem["duration_frames"],
                "source_anchor_seconds": 0.0, "master_anchor_seconds": 0.0,
                "rate": 1.0, "master_start_seconds": 0.0,
                "master_end_seconds": stem["duration_frames"] / fps,
                "has_audio": True, "has_video": False,
                "audio": {"channels": stem.get("channels", 1), "sample_rate": stem["rate"],
                          "pcm_bits": stem.get("pcm_bits", 24)}}
        edl["source_map"][mic]["parts"] = [part]
        for interval in edl["timeline"]:
            plan = (interval.get("coverage") or {}).get(mic) or {"pieces": [], "gaps": []}
            pieces = []
            for piece in plan.get("pieces") or []:
                pieces.append({"part_id": part_id,
                               "start_frame": piece["start_frame"],
                               "end_frame": piece["end_frame"],
                               "source_in_frame": piece["start_frame"],
                               "source_out_frame": piece["end_frame"],
                               "source_duration_frames": stem["duration_frames"],
                               "path": stem["path"]})
            interval.setdefault("coverage", {})[mic] = {
                "pieces": pieces, "gaps": plan.get("gaps", []),
                "covered_frames": sum(p["end_frame"] - p["start_frame"] for p in pieces),
                "required_frames": interval["end_frame"] - interval["start_frame"]}
    edl["mic_mix"] = {"schema_version": "podcast-mic-mix/1.1", "stems": stems}
    return edl
