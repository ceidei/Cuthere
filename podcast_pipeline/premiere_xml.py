"""Generate one FCP XML sequence from the canonical podcast EDL coverage plan.

The EDL already contains the exact master-frame pieces and explicit gaps per
logical source. This module only emits those pieces; it never re-derives or
silently changes coverage.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .config import ConfigError
from .state import atomic_json, sha256_file


def _file(parent: ET.Element, *, file_id: str, path: Path, name: str,
          duration_frames: int, fps: int, has_video: bool, has_audio: bool,
          channels: int, width: int | None = None, height: int | None = None) -> None:
    file_el = ET.SubElement(parent, "file", id=file_id, dataSource=name)
    ET.SubElement(file_el, "name").text = name
    value = path.as_posix()
    if value.startswith("/"):
        pathurl = "file://localhost" + __import__("urllib.parse").parse.quote(value, safe="/")
    else:
        pathurl = "file://localhost/" + __import__("urllib.parse").parse.quote(value, safe="/")
    ET.SubElement(file_el, "pathurl").text = pathurl
    rate = ET.SubElement(file_el, "rate")
    ET.SubElement(rate, "timebase").text = str(fps)
    ET.SubElement(rate, "ntsc").text = "FALSE"
    ET.SubElement(file_el, "duration").text = str(max(1, duration_frames))
    media = ET.SubElement(file_el, "media")
    if has_video:
        video = ET.SubElement(media, "video")
        if width and height:
            sample = ET.SubElement(video, "samplecharacteristics")
            rate2 = ET.SubElement(sample, "rate")
            ET.SubElement(rate2, "timebase").text = str(fps)
            ET.SubElement(rate2, "ntsc").text = "FALSE"
            ET.SubElement(sample, "width").text = str(width)
            ET.SubElement(sample, "height").text = str(height)
            ET.SubElement(sample, "anamorphic").text = "FALSE"
            ET.SubElement(sample, "pixelaspectratio").text = "square"
            ET.SubElement(sample, "fielddominance").text = "none"
    if has_audio:
        audio = ET.SubElement(media, "audio")
        ET.SubElement(audio, "channelcount").text = str(max(1, int(channels or 1)))


def _clip(track: ET.Element, *, clip_id: str, name: str, path: Path, source_name: str,
          start: int, end: int, source_in: int, source_out: int,
          fps: int, source_duration: int, has_video: bool, has_audio: bool,
          channels: int, width: int | None, height: int | None) -> None:
    if end <= start:
        raise ConfigError(f"{clip_id}: empty timeline interval")
    if source_in < 0 or source_out > source_duration or source_out <= source_in:
        raise ConfigError(f"{clip_id}: source interval [{source_in}, {source_out}] outside [0, {source_duration}]")
    if end - start != source_out - source_in:
        raise ConfigError(f"{clip_id}: timeline span != source span")
    item = ET.SubElement(track, "clipitem", id=clip_id)
    ET.SubElement(item, "name").text = name
    ET.SubElement(item, "enabled").text = "TRUE"
    ET.SubElement(item, "duration").text = str(end - start)
    rate = ET.SubElement(item, "rate")
    ET.SubElement(rate, "timebase").text = str(fps)
    ET.SubElement(rate, "ntsc").text = "FALSE"
    ET.SubElement(item, "start").text = str(start)
    ET.SubElement(item, "end").text = str(end)
    ET.SubElement(item, "in").text = str(source_in)
    ET.SubElement(item, "out").text = str(source_out)
    _file(item, file_id=f"file-{clip_id}", path=path, name=source_name,
          duration_frames=source_duration, fps=fps, has_video=has_video,
          has_audio=has_audio, channels=channels, width=width, height=height)


def _part(inventory: dict[str, Any], part_id: str) -> dict[str, Any]:
    physical = inventory.get("physical_sources") or {}
    if part_id in physical:
        return physical[part_id]
    for source_key, source in inventory.get("sources", {}).items():
        if source_key == part_id:
            return {"part_id": part_id, "path": source.get("path"),
                    "duration_seconds": source.get("duration_seconds"),
                    "duration_frames": int(round(float(source.get("duration_seconds") or 0) * 25)),
                    "audio": source.get("audio"), "video": source.get("video"),
                    "has_audio": source.get("has_audio"), "has_video": source.get("has_video")}
        for part in source.get("parts") or []:
            if part.get("part_id") == part_id:
                return part
        if source.get("id") == part_id:
            return {"part_id": part_id, "path": source.get("path"),
                    "duration_seconds": source.get("duration_seconds"),
                    "duration_frames": int(round(float(source.get("duration_seconds") or 0) * 25)),
                    "audio": source.get("audio"), "video": source.get("video"),
                    "has_audio": source.get("has_audio"), "has_video": source.get("has_video")}
    raise KeyError(part_id)


def build_xml(config: dict[str, Any], edl: dict[str, Any], inventory_data: dict[str, Any],
              work_dir: Path, *, input_digest: str | None = None) -> dict[str, Any]:
    fps = int(config["project"]["fps"])
    if fps != 25:
        raise ConfigError("only 25 fps is supported")
    primary = config["cameras"][0]["id"]
    camera_meta = inventory_data["sources"][primary]
    root = ET.Element("xmeml", version="4")
    sequence = ET.SubElement(root, "sequence", id="sequence-podcast-1")
    ET.SubElement(sequence, "name").text = str(config["output"]["sequence_name"])
    duration_el = ET.SubElement(sequence, "duration")
    rate = ET.SubElement(sequence, "rate")
    ET.SubElement(rate, "timebase").text = str(fps)
    ET.SubElement(rate, "ntsc").text = "FALSE"
    timecode = ET.SubElement(sequence, "timecode")
    tc_rate = ET.SubElement(timecode, "rate")
    ET.SubElement(tc_rate, "timebase").text = str(fps)
    ET.SubElement(tc_rate, "ntsc").text = "FALSE"
    ET.SubElement(timecode, "frame").text = "0"
    ET.SubElement(timecode, "displayformat").text = "NDF"
    media = ET.SubElement(sequence, "media")
    video = ET.SubElement(media, "video")
    video_format = ET.SubElement(video, "format")
    sample = ET.SubElement(video_format, "samplecharacteristics")
    srate = ET.SubElement(sample, "rate")
    ET.SubElement(srate, "timebase").text = str(fps)
    ET.SubElement(srate, "ntsc").text = "FALSE"
    ET.SubElement(sample, "width").text = str((camera_meta.get("video") or {}).get("width") or 1920)
    ET.SubElement(sample, "height").text = str((camera_meta.get("video") or {}).get("height") or 1080)
    ET.SubElement(sample, "anamorphic").text = "FALSE"
    ET.SubElement(sample, "pixelaspectratio").text = "square"
    ET.SubElement(sample, "fielddominance").text = "none"
    video_track = ET.SubElement(video, "track")
    ET.SubElement(video_track, "enabled").text = "TRUE"
    audio = ET.SubElement(media, "audio")
    audio_tracks = []
    for mic in config["mics"]:
        track = ET.SubElement(audio, "track")
        ET.SubElement(track, "name").text = mic["id"]
        ET.SubElement(track, "enabled").text = "TRUE"
        audio_tracks.append(track)
    warnings: list[str] = []
    cuts: list[dict[str, Any]] = []
    for interval in edl["timeline"]:
        coverage = interval.get("coverage") or {}
        video_plan = coverage.get(primary) or {"pieces": [], "gaps": []}
        for piece_index, piece in enumerate(video_plan.get("pieces") or []):
            part = _part(inventory_data, piece["part_id"])
            _clip(video_track, clip_id=f"v-{interval['interval_id']}-{piece_index + 1}",
                  name=f"{primary} · {piece['part_id']}", path=Path(part["path"]),
                  source_name=piece["part_id"], start=piece["start_frame"], end=piece["end_frame"],
                  source_in=piece["source_in_frame"], source_out=piece["source_out_frame"],
                  fps=fps, source_duration=piece["source_duration_frames"],
                  has_video=True, has_audio=bool(part.get("has_audio")),
                  channels=int((part.get("audio") or {}).get("channels") or 1),
                  width=(part.get("video") or {}).get("width"),
                  height=(part.get("video") or {}).get("height"))
            cuts.append({"track": "video", "interval_id": interval["interval_id"], **piece})
        for gap in video_plan.get("gaps") or []:
            warnings.append(f"{interval['interval_id']}: explicit video gap "
                            f"[{gap['start_frame']},{gap['end_frame']}]")
        for mic_index, mic in enumerate(config["mics"]):
            source_id = mic["id"]
            plan = coverage.get(source_id) or {"pieces": [], "gaps": []}
            selected = source_id in (interval.get("source_ids") or [])
            if selected and not plan.get("pieces"):
                raise ConfigError(f"{interval['interval_id']}: retained speech for {source_id} has no coverage")
            for piece_index, piece in enumerate(plan.get("pieces") or []):
                part = _part(inventory_data, piece["part_id"])
                _clip(audio_tracks[mic_index], clip_id=f"a{mic_index + 1}-{interval['interval_id']}-{piece_index + 1}",
                      name=f"{source_id} · {piece['part_id']}", path=Path(part["path"]),
                      source_name=piece["part_id"], start=piece["start_frame"], end=piece["end_frame"],
                      source_in=piece["source_in_frame"], source_out=piece["source_out_frame"],
                      fps=fps, source_duration=piece["source_duration_frames"],
                      has_video=False, has_audio=True,
                      channels=int((part.get("audio") or {}).get("channels") or 1),
                      width=None, height=None)
                cuts.append({"track": source_id, "interval_id": interval["interval_id"], **piece})
            for gap in plan.get("gaps") or []:
                warnings.append(f"{interval['interval_id']}: explicit audio gap for {source_id} "
                                f"[{gap['start_frame']},{gap['end_frame']}]")
    duration_el.text = str(max(1, int(edl.get("duration_frames") or 0)))
    out = work_dir / "roughcut.xml"
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(out, encoding="utf-8", xml_declaration=True)
    result = {
        "schema_version": "podcast-xml/1.2",
        "path": str(out),
        "fps": fps,
        "duration_frames": int(edl.get("duration_frames") or 0),
        "camera": primary,
        "audio_tracks": [m["id"] for m in config["mics"]],
        "cuts": cuts,
        "warnings": warnings,
        "crossfade_strategy": "none",
        "xml_sha256": sha256_file(out),
        "edl_sha256": sha256_file(work_dir / "edl.json") if (work_dir / "edl.json").is_file() else None,
        "input_digest": input_digest,
        "warning": "XML import/readback is still required; XML alone is not Premiere acceptance.",
    }
    atomic_json(work_dir / "xml-build.json", result)
    return result
