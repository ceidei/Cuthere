"""Deep local verification for a multi-part podcast rough cut.

Verifies the canonical EDL coverage plan, not merely emitted nodes: every
declared piece on every required track, exact frame/source mapping, physical
source hashes, real media bounds, channel metadata and explicit gaps.
"""
from __future__ import annotations

import json
import wave

import numpy as np
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .config import load_config, output_dir
from .sources import physical_paths
from .state import atomic_json, sha256_file


def _path_of(url: str) -> str:
    value = unquote(url or "").replace("\\", "/")
    stripped = False
    for prefix in ("file://localhost/", "file:///"):
        if value.startswith(prefix):
            value = value[len(prefix):]
            stripped = True
            break
    if value.startswith("file://"):
        # UNC: file://server/share -> //server/share
        value = "//" + value[len("file://"):]
    elif stripped and not value.startswith("/") and not __import__("re").match(r"^[A-Za-z]:/", value):
        # file:///Users/... lost the POSIX root when the prefix was stripped.
        value = "/" + value
    # Case-folding is only valid for Windows drive/UNC identities, never POSIX.
    if __import__("re").match(r"^[A-Za-z]:/", value) or value.startswith("//"):
        return value.casefold()
    return value


def _clip_values(clip: ET.Element) -> dict[str, Any]:
    file_el = clip.find("file")
    return {
        "id": clip.get("id") or "?",
        "start": int(clip.findtext("start", "-1")),
        "end": int(clip.findtext("end", "-1")),
        "in": int(clip.findtext("in", "-1")),
        "out": int(clip.findtext("out", "-1")),
        "duration": int(clip.findtext("duration", "-1")),
        "file_duration": int(file_el.findtext("duration", "-1")) if file_el is not None else -1,
        "path": _path_of(file_el.findtext("pathurl", "")) if file_el is not None else "",
        "channels": int(file_el.findtext("./media/audio/channelcount", "-1")) if file_el is not None else -1,
    }


def _read_wav_slice(path: Path, start_seconds: float, duration: float = 0.1) -> np.ndarray:
    with wave.open(str(path), "rb") as stream:
        rate = stream.getframerate()
        width = stream.getsampwidth()
        channels = stream.getnchannels()
        start = max(0, int(round(start_seconds * rate)))
        stream.setpos(min(start, stream.getnframes()))
        raw = stream.readframes(max(1, int(round(duration * rate))))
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
        raise ValueError(f"unsupported WAV width {width}")
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data


def _media_silence_checks(edl: dict[str, Any], inventory: dict[str, Any],
                          mix: dict[str, Any], fps: int) -> dict[str, Any]:
    """Fail when a known-nonzero retained source becomes a silent stem."""
    from .coverage import plan_interval
    segments = [s for s in edl.get("segments", []) if s.get("selected", True)]
    result = {"checked": 0, "legitimately_silent": 0, "failures": []}
    for mic, stem in (mix.get("stems") or {}).items():
        stem_path = Path(stem["path"])
        if not stem_path.is_file():
            continue
        source = inventory.get("sources", {}).get(mic)
        if not source:
            continue
        for interval in edl.get("timeline", []):
            own = [s for s in segments if s.get("source_id") == mic
                   and min(float(s["end"]), float(interval["source_end_frame"]) / fps)
                   - max(float(s["start"]), float(interval["source_start_frame"]) / fps) > 0.1]
            if not own:
                continue
            segment = own[0]
            seg_start = max(float(segment["start"]), float(interval["source_start_frame"]) / fps)
            seg_end = min(float(segment["end"]), float(interval["source_end_frame"]) / fps)
            if seg_end <= seg_start:
                continue
            original = edl.get("original_coverage", {}).get(str(interval["interval_id"]), {}).get(mic)
            if original and original.get("pieces"):
                pieces = original["pieces"]
            else:
                pieces = plan_interval(interval, {**source, "id": mic}, fps).get("pieces", [])
            piece = next((p for p in pieces
                          if p["start_frame"] <= interval["start_frame"] + (seg_start - float(interval["source_start_frame"]) / fps) * fps
                          < p["end_frame"]), None)
            if not piece:
                continue
            piece_master_start = float(interval["source_start_frame"]) / fps + (
                piece["start_frame"] - int(interval["start_frame"])) / fps
            source_time = piece["source_in_frame"] / fps + (seg_start - piece_master_start)
            part = next((p for p in inventory.get("physical_sources", {}).values()
                         if p.get("part_id") == piece.get("part_id")), None)
            if not part:
                part = next((p for p in source.get("parts", []) if p.get("part_id") == piece.get("part_id")), None)
            if not part or not part.get("path"):
                continue
            edited_start = float(interval["start_frame"]) / fps + (
                seg_start - float(interval["source_start_frame"]) / fps)
            try:
                original_audio = _read_wav_slice(Path(part["path"]), source_time, 0.1)
                stem_audio = _read_wav_slice(stem_path, edited_start, 0.1)
            except (wave.Error, OSError, ValueError):
                continue
            result["checked"] += 1
            original_rms = float(np.sqrt(np.mean(original_audio ** 2))) if len(original_audio) else 0.0
            stem_rms = float(np.sqrt(np.mean(stem_audio ** 2))) if len(stem_audio) else 0.0
            if original_rms <= 1e-4:
                result["legitimately_silent"] += 1
            elif stem_rms < 1e-5:
                result["failures"].append({
                    "mic": mic, "interval_id": interval.get("interval_id"),
                    "master_start": round(seg_start, 3), "edited_start": round(edited_start, 3),
                    "original_rms": round(original_rms, 6), "stem_rms": round(stem_rms, 6)})
    return result


def verify(config_path: str | Path) -> dict[str, Any]:
    config = load_config(config_path)
    out = output_dir(config)
    required = {"run": out / "run.json", "xml": out / "roughcut.xml",
                "edl": out / "edl.json", "inventory": out / "inventory.json",
                "sync": out / "sync.json", "sidecar": out / "xml-build.json"}
    missing_files = [str(path) for path in required.values() if not path.is_file()]
    if missing_files:
        raise ValueError("run the pipeline before verification; missing " + ", ".join(missing_files))
    run = json.loads(required["run"].read_text(encoding="utf-8"))
    edl = json.loads(required["edl"].read_text(encoding="utf-8"))
    inventory = json.loads(required["inventory"].read_text(encoding="utf-8"))
    sync = json.loads(required["sync"].read_text(encoding="utf-8"))
    sidecar = json.loads(required["sidecar"].read_text(encoding="utf-8"))
    fps = int(config["project"]["fps"])
    errors: list[str] = []
    checks: dict[str, Any] = {
        "xml_sha256": sha256_file(required["xml"]),
        "edl_sha256": sha256_file(required["edl"]),
        "sidecar_xml_sha256": sidecar.get("xml_sha256"),
        "sources_unchanged": True,
        "missing_sources": [],
        "errors": errors,
    }
    root = ET.parse(required["xml"]).getroot()
    sequences = list(root.iter("sequence"))
    checks["single_sequence"] = len(sequences) == 1
    if len(sequences) != 1:
        errors.append(f"expected one sequence, found {len(sequences)}")
        checks["status"] = "FAIL"
        atomic_json(out / "verify.json", checks)
        return checks
    sequence = sequences[0]
    durations = sequence.findall("duration")
    checks["one_duration"] = len(durations) == 1
    if len(durations) != 1:
        errors.append(f"expected one sequence duration, found {len(durations)}")
    checks["fps_25"] = sequence.findtext("./rate/timebase") == "25"
    if not checks["fps_25"]:
        errors.append("sequence is not 25 fps")
    sequence_duration = int(durations[0].text or 0) if durations else 0

    physical_parts = {part_id: part for part_id, part in (inventory.get("physical_sources") or {}).items()}
    mix_path = out / "mic-mix.json"
    if mix_path.is_file():
        mix = json.loads(mix_path.read_text(encoding="utf-8"))
        for mic, stem in (mix.get("stems") or {}).items():
            physical_parts[f"mix-{mic}"] = {
                "part_id": f"mix-{mic}", "path": stem["path"],
                "duration_frames": stem["duration_frames"],
                "audio": {"channels": 1, "sample_rate": stem.get("rate", 16000)},
                "has_audio": True, "has_video": False,
            }
    physical = {part_id: path for part_id, path in physical_paths(config).items()}
    for part_id, part in physical_parts.items():
        physical[part_id] = Path(part["path"])
    for part_id, path in physical.items():
        if not path.is_file():
            checks["sources_unchanged"] = False
            checks["missing_sources"].append(str(path))
            errors.append(f"source file missing: {part_id}")
            continue
        recorded = (run.get("source_hashes") or {}).get(part_id)
        if not recorded:
            checks["sources_unchanged"] = False
            errors.append(f"source hash missing from run: {part_id}")
        elif recorded != sha256_file(path):
            checks["sources_unchanged"] = False
            errors.append(f"source hash changed: {part_id}")
    stem_checks = {}
    if mix_path.is_file():
        mix = json.loads(mix_path.read_text(encoding="utf-8"))
        for mic, stem in (mix.get("stems") or {}).items():
            path = Path(stem["path"])
            item = {"path": str(path), "exists": path.is_file()}
            if not path.is_file():
                errors.append(f"derived stem missing: {path}")
            else:
                item["sha256_matches"] = sha256_file(path) == stem.get("sha256")
                if not item["sha256_matches"]:
                    errors.append(f"derived stem hash mismatch: {path}")
                with wave.open(str(path), "rb") as stream:
                    item.update({"rate": stream.getframerate(), "pcm_bits": stream.getsampwidth() * 8,
                                 "channels": stream.getnchannels(), "frames": stream.getnframes()})
                expected_frames = int(round(int(edl.get("duration_frames") or 0) / fps * stem.get("rate", 0)))
                item["duration_matches"] = item["frames"] == expected_frames
                item["format_matches"] = (item["rate"] == stem.get("rate")
                                          and item["pcm_bits"] == stem.get("pcm_bits")
                                          and item["channels"] == stem.get("channels", 1))
                if not item["duration_matches"]:
                    errors.append(f"derived stem duration mismatch: {path}")
                if not item["format_matches"]:
                    errors.append(f"derived stem format mismatch: {path}")
            stem_checks[mic] = item
    checks["derived_stems"] = stem_checks
    checks["source_hash_count"] = len(run.get("source_hashes") or {})
    checks["expected_source_count"] = len(physical)
    checks["sidecar_matches_xml"] = sidecar.get("xml_sha256") == checks["xml_sha256"]
    if not checks["sidecar_matches_xml"]:
        errors.append("xml-build.json sidecar does not match the XML")
    checks["sidecar_edl_matches"] = sidecar.get("edl_sha256") == checks["edl_sha256"]
    if not checks["sidecar_edl_matches"]:
        errors.append("xml-build.json sidecar is not bound to the current EDL")

    timeline = edl.get("timeline") or []
    checks["timeline_intervals"] = len(timeline)
    if not timeline:
        errors.append("EDL timeline is empty")
    expected_end = int(timeline[-1].get("end_frame", 0)) if timeline else 0
    checks["sequence_duration"] = sequence_duration
    checks["duration_matches_timeline"] = sequence_duration == expected_end
    if not checks["duration_matches_timeline"]:
        errors.append(f"sequence duration {sequence_duration} != last EDL interval end {expected_end}")
    checks["edl_duration_frames"] = int(edl.get("duration_frames") or 0)
    checks["edl_duration_matches"] = checks["edl_duration_frames"] == sequence_duration
    if not checks["edl_duration_matches"]:
        errors.append("EDL duration_frames does not match sequence duration")

    video_tracks = list(sequence.findall("./media/video/track"))
    audio_tracks = list(sequence.findall("./media/audio/track"))
    checks["one_video_track"] = len(video_tracks) == 1
    checks["audio_track_count"] = len(audio_tracks)
    checks["expected_audio_tracks"] = len(config["mics"])
    checks["audio_tracks_match"] = len(audio_tracks) == len(config["mics"])
    if not checks["one_video_track"]:
        errors.append(f"expected one video track, found {len(video_tracks)}")
    if not checks["audio_tracks_match"]:
        errors.append(f"expected {len(config['mics'])} audio tracks, found {len(audio_tracks)}")

    track_specs: list[tuple[ET.Element, str, bool]] = []
    if video_tracks:
        track_specs.append((video_tracks[0], config["cameras"][0]["id"], False))
    for index, mic in enumerate(config["mics"]):
        if index < len(audio_tracks):
            track_specs.append((audio_tracks[index], mic["id"], True))

    mapping_errors: list[str] = []
    for track, source_id, is_audio in track_specs:
        clips = track.findall("clipitem")
        expected_pieces: list[dict[str, Any]] = []
        for interval in timeline:
            plan = (interval.get("coverage") or {}).get(source_id) or {"pieces": [], "gaps": []}
            expected_pieces.extend(plan.get("pieces") or [])
            if is_audio and source_id in (interval.get("source_ids") or []) and not plan.get("pieces"):
                message = f"track {source_id}: retained speech in {interval.get('interval_id')} has no coverage"
                mapping_errors.append(message); errors.append(message)
        if len(clips) != len(expected_pieces):
            message = f"track {source_id}: expected {len(expected_pieces)} clips, found {len(clips)}"
            mapping_errors.append(message); errors.append(message)
        for index, expected in enumerate(expected_pieces):
            if index >= len(clips):
                message = f"track {source_id}: missing clip for {expected['part_id']}"
                mapping_errors.append(message); errors.append(message)
                continue
            clip = _clip_values(clips[index])
            part = physical_parts[expected["part_id"]]
            expected_path = str(Path(part["path"]).resolve()).replace("\\", "/")
            if __import__("re").match(r"^[A-Za-z]:/", expected_path) or expected_path.startswith("//"):
                expected_path = expected_path.casefold()
            if clip["path"] != expected_path:
                message = f"{clip['id']}: wrong source/track mapping ({clip['path']!r} vs {expected['part_id']!r})"
                mapping_errors.append(message); errors.append(message)
            if (clip["start"], clip["end"]) != (expected["start_frame"], expected["end_frame"]):
                message = f"{clip['id']}: timeline bounds != EDL coverage plan"
                mapping_errors.append(message); errors.append(message)
            if (clip["in"], clip["out"]) != (expected["source_in_frame"], expected["source_out_frame"]):
                message = f"{clip['id']}: source bounds != EDL coverage plan"
                mapping_errors.append(message); errors.append(message)
            if clip["duration"] != expected["end_frame"] - expected["start_frame"]:
                message = f"{clip['id']}: clip duration != EDL span"
                mapping_errors.append(message); errors.append(message)
            if clip["end"] - clip["start"] != clip["out"] - clip["in"]:
                message = f"{clip['id']}: timeline span != source span (retiming)"
                mapping_errors.append(message); errors.append(message)
            if clip["in"] < 0 or clip["out"] > clip["file_duration"]:
                message = f"{clip['id']}: source bounds outside media duration {clip['file_duration']}"
                mapping_errors.append(message); errors.append(message)
            if is_audio:
                expected_channels = int((part.get("audio") or {}).get("channels") or 1)
                if clip["channels"] != expected_channels:
                    message = f"{clip['id']}: channel metadata {clip['channels']} != {expected_channels}"
                    mapping_errors.append(message); errors.append(message)
    checks["required_clip_coverage"] = not mapping_errors

    sync_sources = sync.get("sources") or {}
    for mic in config["mics"]:
        for entry in (sync_sources.get(mic["id"]) or {}).get("parts", []):
            if entry.get("master_anchor_seconds") is None:
                errors.append(f"{mic['id']}/{entry.get('part_id')}: unknown alignment")
    checks["sync_mapping_explicit"] = not any("unknown alignment" in e for e in errors)

    mix_for_media = json.loads(mix_path.read_text(encoding="utf-8")) if mix_path.is_file() else {"stems": {}}
    media = _media_silence_checks(edl, inventory, mix_for_media, fps)
    checks["media_silence"] = media
    if media["failures"]:
        for failure in media["failures"]:
            errors.append(f"silent stem for nonzero retained source: {failure}")

    checks["status"] = "PASS" if not errors else "FAIL"
    checks["note"] = "Deep local XML verification only; Premiere import/readback is not implied."
    atomic_json(out / "verify.json", checks)
    return checks
