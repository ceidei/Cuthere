"""Cut Here saved-note -> bounded explicit edit -> child podcast version.

Read-only note ingestion; no recorder is started. The actual note schema is the
existing Cut Here schema (note_id/revision_id/location.point or endpoints,
sequence ticks/frame rate, transcript revision). Operations are explicit and
idempotent; the frozen parent is never mutated.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from .config import ConfigError, load_config, output_dir
from .pipeline import run
from .state import atomic_json, sha256_file
from services.review_capture.timebase import TICKS_PER_SECOND




def _validated_replay(child: Path, receipt: dict[str, Any]) -> bool:
    if not child.is_dir():
        return False
    checks = []
    for key, filename in (("edl_sha256", "edl.json"), ("xml_sha256", "roughcut.xml"),
                          ("transcript_sha256", "transcript.json")):
        expected = receipt.get(key)
        path = child / filename
        if expected:
            checks.append(path.is_file() and sha256_file(path) == expected)
    return bool(checks) and all(checks)


def _hash_json(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def _ticks_seconds(anchor: dict[str, Any]) -> float | None:
    ticks = anchor.get("ticks")
    if ticks in (None, "", "undefined", "None"):
        return None
    # Premiere ticks are absolute 254016000000 ticks/second. The saved
    # `timebase` is ticks per frame at 25 fps and must not divide seconds.
    return float(ticks) / float(TICKS_PER_SECOND)




def load_target(config: dict[str, Any], required: bool = True) -> dict[str, Any] | None:
    path = output_dir(config) / "opinions-target.json"
    if not path.is_file():
        if required:
            raise ConfigError("opinion target is not registered for this candidate")
        return None
    target = json.loads(path.read_text(encoding="utf-8"))
    required_fields = ("project_id", "sequence_id", "fps", "candidate_edl_sha256", "mode")
    for field in required_fields:
        if not target.get(field):
            raise ConfigError(f"opinion target missing required field: {field}")
    if target["mode"] not in ("offline_fixture", "host_receipt"):
        raise ConfigError("opinion target mode must be explicit offline_fixture or host_receipt")
    if int(target["fps"]) != int(config["project"]["fps"]):
        raise ConfigError("opinion target fps does not match candidate")
    if target["candidate_edl_sha256"] != sha256_file(output_dir(config) / "edl.json"):
        raise ConfigError("opinion target is stale for the current candidate EDL")
    return target




def register_host_target(config: dict[str, Any], target_path: str | Path, *,
                         expected_project: str | Path, sequence_id: str,
                         bridge=None) -> dict[str, Any]:
    """Register a target only from an actual bridge project/sequence receipt."""
    from engine.premiere_bridge import PremiereBridgeClient
    client = bridge or PremiereBridgeClient()
    info = client.get_project_info()
    if not info.success:
        raise ConfigError(f"host receipt unavailable: {info.error}")
    data = info.data or {}
    if Path(str(data.get("path", ""))).resolve() != Path(expected_project).resolve():
        raise ConfigError("host receipt project does not match expected project")
    document_id = data.get("project_id") or data.get("document_id")
    if not document_id:
        raise ConfigError("bridge 1.1.0 receipt is missing project.documentID; upgrade the reviewed bridge")
    sequence = client.get_sequence()
    if not sequence.success:
        raise ConfigError(f"host sequence receipt unavailable: {sequence.error}")
    seq_data = sequence.data or {}
    if seq_data.get("sequence_id") != sequence_id:
        raise ConfigError("host receipt active sequence does not match requested sequence")
    fps = int(seq_data.get("frame_rate") or 0)
    if fps != int(config["project"]["fps"]):
        raise ConfigError(f"host sequence fps {fps} does not match candidate {config['project']['fps']}")
    if int(seq_data.get("total_clip_count") or 0) <= 0:
        raise ConfigError("host sequence is empty; bind a verified imported candidate first")
    expected_xml = output_dir(config) / "roughcut.xml"
    if not expected_xml.is_file():
        raise ConfigError("candidate XML is missing; build/verify the imported candidate before registering a target")
    from engine.premiere_roundtrip import snapshots, select
    expected = select(snapshots(expected_xml), str(config["output"].get("sequence_name") or config["project"]["sequence_name"]))
    # The real bridge's top-level `clips` is video-only. `tracks` is the
    # authoritative all-A/V representation, so normalize tracks and never use
    # the convenience video list for candidate binding.
    host_tracks = seq_data.get("tracks")
    if not isinstance(host_tracks, list) or not host_tracks:
        raise ConfigError("host sequence did not return tracks; cannot bind candidate content")
    host_clips = []
    for track in host_tracks:
        kind = str(track.get("kind") or "").lower()
        if kind not in {"video", "audio"}:
            raise ConfigError("host sequence track has no supported kind")
        for clip in track.get("clips") or []:
            item = dict(clip)
            item["_kind"] = kind
            item["_track_index"] = int(track.get("index") or 0)
            host_clips.append(item)
    host_clips.sort(key=lambda c: (c["_kind"], c["_track_index"], float(c.get("start") or 0), str(c.get("name") or "")))
    expected_clips = sorted([(track["kind"], int(track["index"]), clip)
                             for track in expected["tracks"] for clip in track["clips"]],
                            key=lambda item: (item[0], item[1], float(item[2][1]), str(item[2][0])))
    if len(host_clips) != len(expected_clips):
        raise ConfigError("host sequence clip count does not match the imported candidate")
    expected_tracks = {(str(t["kind"]).lower(), int(t["index"])): t for t in expected["tracks"]}
    for track in host_tracks:
        key = (str(track.get("kind") or "").lower(), int(track.get("index") or 0))
        expected_track = expected_tracks.get(key)
        if expected_track is None:
            raise ConfigError("host sequence track is not present in the imported candidate")
        if not isinstance(track.get("muted"), bool):
            raise ConfigError("host track is missing the required muted/enabled state")
        if track["muted"] != (str(expected_track.get("enabled", "TRUE")).upper() == "FALSE"):
            raise ConfigError("host track muted/enabled state differs from the imported candidate")
    for host, (kind, track_index, clip) in zip(host_clips, expected_clips):
        if host["_kind"] != str(kind).lower() or host["_track_index"] != track_index:
            raise ConfigError("host sequence track kind/index mapping does not match the imported candidate")
        if not isinstance(host.get("disabled"), bool):
            raise ConfigError("host clip is missing the required enabled/disabled state")
        if host["disabled"] != (str(clip[5]).upper() == "FALSE"):
            raise ConfigError("host clip enabled/disabled state differs from the imported candidate")
        if round(float(host.get("start") or 0) * 25) != int(clip[1]) or round(float(host.get("end") or 0) * 25) != int(clip[2]):
            raise ConfigError("host sequence clip bounds do not match the imported candidate")
        if round(float(host.get("in_point") or 0) * 25) != int(clip[3]) or round(float(host.get("out_point") or 0) * 25) != int(clip[4]):
            raise ConfigError("host sequence source in/out does not match the imported candidate")
        host_media = str(host.get("media_path") or "").replace("\\", "/").casefold()
        expected_media = str(clip[6] or "").replace("\\", "/").casefold()
        if host_media != expected_media:
            raise ConfigError("host sequence media identity does not match the imported candidate")
    receipt_project = str(Path(data["path"]).resolve())
    project_key = str(document_id)
    target = {
        "schema_version": "podcast-opinion-target/1.0",
        "project_id": project_key, "sequence_id": sequence_id,
        "fps": int(config["project"]["fps"]), "mode": "host_receipt",
        "host_receipt": {
            "project_path": receipt_project,
            "project_sha256": sha256_file(Path(receipt_project)),
            "project_name": data.get("name"),
            "sequence_id": seq_data.get("sequence_id"),
            "sequence_name": seq_data.get("sequence_name"),
            "frame_rate": seq_data.get("frame_rate"),
            "bridge_version": data.get("bridge_version"),
        },
    }
    register_target(config, _write_target_receipt(out_dir := output_dir(config), target, target_path))
    return target


def _write_target_receipt(out_dir: Path, target: dict, target_path: str | Path) -> Path:
    path = Path(target_path)
    path.write_text(json.dumps(target, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def register_target(config: dict[str, Any], target_path: str | Path) -> dict[str, Any]:
    target = json.loads(Path(target_path).read_text(encoding="utf-8-sig"))
    target.setdefault("schema_version", "podcast-opinion-target/1.0")
    target["candidate_edl_sha256"] = sha256_file(output_dir(config) / "edl.json")
    target["registered_at"] = target.get("registered_at") or __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc).isoformat()
    required_fields = ("project_id", "sequence_id", "fps", "candidate_edl_sha256", "mode")
    for field in required_fields:
        if not target.get(field):
            raise ConfigError(f"opinion target missing required field: {field}")
    if target["mode"] not in ("offline_fixture", "host_receipt"):
        raise ConfigError("opinion target mode must be explicit offline_fixture or host_receipt")
    out = output_dir(config)
    (out / "opinions-target.json").write_text(json.dumps(target, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
    return target


def ingest_note(note_path: str | Path, *, expected_project_id: str | None = None,
                expected_sequence_id: str | None = None, expected_fps: int | None = None) -> dict[str, Any]:
    path = Path(note_path).expanduser().resolve()
    if not path.is_file():
        raise ConfigError(f"note not found: {path}")
    note = json.loads(path.read_text(encoding="utf-8-sig"))
    note_id = note.get("note_id") or note.get("id")
    if not note_id:
        raise ConfigError("note has no note_id")
    project = note.get("project") or {}
    sequence = note.get("sequence") or {}
    if expected_project_id is not None and project.get("host_id") != expected_project_id:
        raise ConfigError("note belongs to a different project")
    if expected_sequence_id is not None and sequence.get("host_id") != expected_sequence_id:
        raise ConfigError("note belongs to a different sequence")
    fps = ((sequence.get("frame_rate") or {}).get("numerator")
           if sequence.get("frame_rate") else None)
    if expected_fps is not None and (not fps or int(fps) != int(expected_fps)):
        raise ConfigError("note frame rate does not match the candidate")
    location = note.get("location") or {}
    mode = note.get("mode")
    anchors: dict[str, float] = {}
    if mode == "point":
        seconds = _ticks_seconds(location.get("point") or {})
        if seconds is None:
            return {"note_id": note_id, "status": "needs_anchor", "note": note,
                    "note_path": str(path), "note_sha256": sha256_file(path)}
        anchors["point"] = seconds
    elif mode == "range":
        endpoints = location.get("endpoints") or {}
        for side in ("start", "end"):
            seconds = _ticks_seconds(endpoints.get(side) or {})
            if seconds is None:
                return {"note_id": note_id, "status": "needs_anchor", "note": note,
                        "note_path": str(path), "note_sha256": sha256_file(path)}
            anchors[side] = seconds
        if anchors["end"] <= anchors["start"]:
            return {"note_id": note_id, "status": "needs_anchor", "note": note,
                    "note_path": str(path), "note_sha256": sha256_file(path)}
    else:
        return {"note_id": note_id, "status": "needs_anchor", "note": note,
                "note_path": str(path), "note_sha256": sha256_file(path)}
    transcript = note.get("transcript") or {}
    corrected = str(transcript.get("edited_text") or "").strip()
    effective = corrected or str(transcript.get("text") or "").strip()
    quality = (transcript.get("quality") or {}).get("status")
    if not effective or (not corrected and quality in ("insufficient", "uncertain")):
        return {"note_id": note_id, "status": "needs_transcription", "note": note,
                "quality": transcript.get("quality"), "note_path": str(path),
                "note_sha256": sha256_file(path), "anchors": anchors}
    return {"schema_version": "podcast-opinion-note/1.0", "note_id": note_id,
            "revision_id": note.get("revision_id"), "mode": mode,
            "anchors": anchors, "transcript_text": effective,
            "transcript_text_source": "human_correction" if corrected else "asr",
            "original_asr_text": transcript.get("text"),
            "transcript_revision": transcript.get("revision"),
            "project": project, "sequence": sequence,
            "note_path": str(path), "note_sha256": sha256_file(path),
            "note": note, "status": "prepared"}


def _master_from_edited(edl: dict[str, Any], seconds: float) -> float | None:
    for interval in edl.get("timeline", []):
        start = float(interval.get("start", 0.0))
        end = float(interval.get("end", 0.0))
        if start <= seconds <= end:
            return float(interval.get("source_start", 0.0)) + (seconds - start)
    return None


def _segment_at(edl: dict[str, Any], seconds: float) -> dict[str, Any] | None:
    master = _master_from_edited(edl, seconds)
    if master is None:
        return None
    hits = [s for s in edl.get("segments", [])
            if s.get("selected", True) and float(s["start"]) <= master <= float(s["end"])]
    if not hits:
        return None
    return min(hits, key=lambda s: abs(float(s["start"]) - master))


def resolve_note(config: dict[str, Any], note: dict[str, Any],
                 instruction: str | None = None) -> dict[str, Any]:
    target = load_target(config, required=False)
    out = output_dir(config)
    edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
    if target and note.get("project", {}).get("host_id") != target["project_id"]:
        return {"status": "needs_rebind", "note_id": note.get("note_id"),
                "reason": "note project does not match the registered frozen candidate"}
    if target and note.get("sequence", {}).get("host_id") != target["sequence_id"]:
        return {"status": "needs_rebind", "note_id": note.get("note_id"),
                "reason": "note sequence does not match the registered frozen candidate"}
    if note.get("status") != "prepared":
        return {"status": note.get("status", "needs_anchor"), "note_id": note.get("note_id")}
    anchors = note["anchors"]
    if note["mode"] == "point":
        segment = _segment_at(edl, anchors["point"])
        if segment is None:
            return {"status": "needs_anchor", "note_id": note["note_id"],
                    "reason": "point is outside every retained utterance"}
        segments = [segment]
    else:
        segments = [s for s in edl.get("segments", [])
                    if s.get("selected", True)
                    and float(s["start"]) < anchors["end"] and float(s["end"]) > anchors["start"]]
        if not segments:
            return {"status": "needs_anchor", "note_id": note["note_id"],
                    "reason": "range contains no retained utterance"}
    text = str(instruction or note.get("transcript_text") or "").strip()
    if not text:
        return {"status": "needs_intent", "note_id": note["note_id"],
                "reason": "note has no instruction or transcript text"}
    normalized = text.lower()
    negated_delete = any(phrase in normalized for phrase in
                         ("不要删", "别删", "不删", "别删除", "不要删除",
                          "do not delete", "don't delete", "not delete", "no delete"))
    keep = any(word in normalized for word in ("保留", "keep", "留下", "留住", "恢复", "restore"))
    remove = any(word in normalized for word in ("删掉", "删除", "去掉", "delete", "remove"))
    if negated_delete:
        keep, remove = True, False
    if keep and remove and not negated_delete:
        return {"status": "needs_intent", "note_id": note["note_id"],
                "reason": f"conflicting keep/delete intent in: {text}"}
    if not keep and not remove:
        return {"status": "needs_intent", "note_id": note["note_id"],
                "reason": f"no bounded keep/delete intent in: {text}"}
    action = "restore" if ("恢复" in text or "restore" in normalized) else ("remove" if remove else "keep")
    operations = []
    if note["mode"] == "range" and action == "remove":
        master_start = _master_from_edited(edl, anchors["start"])
        master_end = _master_from_edited(edl, anchors["end"])
        if master_start is None or master_end is None or master_end <= master_start:
            return {"status": "needs_anchor", "note_id": note["note_id"],
                    "reason": "range does not map onto the edited timeline"}
        operations.append({
            "operation_id": f"op-{_hash_json([note['note_id'], note.get('revision_id'), 'range', master_start, master_end])[:16]}",
            "action": "remove_range",
            "segment_ids": [s["segment_id"] for s in segments],
            "source_range": [round(master_start, 6), round(master_end, 6)],
            "edited_range": [anchors["start"], anchors["end"]],
            "linked_av": True,
            "reason": f"note {note['note_id']}: {text}",
            "note_id": note["note_id"],
            "note_revision": note.get("revision_id"),
        })
    else:
        for segment in sorted(segments, key=lambda s: float(s["start"])):
            operations.append({
                "operation_id": f"op-{_hash_json([note['note_id'], note.get('revision_id'), segment['segment_id']])[:16]}",
                "action": action,
                "segment_id": segment["segment_id"],
                "source_range": [float(segment["start"]), float(segment["end"])],
                "edited_range": _edited_range(edl, segment),
                "linked_av": True,
                "reason": f"note {note['note_id']}: {text}",
                "note_id": note["note_id"],
                "note_revision": note.get("revision_id"),
            })
    return {"schema_version": "podcast-opinion-resolution/1.0", "status": "resolved",
            "note_id": note["note_id"], "note_revision": note.get("revision_id"),
            "instruction": text, "operations": operations,
            "note_sha256": note.get("note_sha256")}


def _edited_range(edl: dict[str, Any], segment: dict[str, Any]) -> list[float] | None:
    for interval in edl.get("timeline", []):
        if segment["segment_id"] in (interval.get("segment_ids") or []):
            return [round(float(interval["start"]) + float(segment["start"]) - float(interval["source_start"]), 3),
                    round(float(interval["start"]) + float(segment["end"]) - float(interval["source_start"]), 3)]
    return None


def dry_run(config: dict[str, Any], resolution: dict[str, Any]) -> dict[str, Any]:
    if resolution.get("status") != "resolved":
        return {"status": resolution.get("status", "needs_anchor"), "applied": False,
                "resolution": resolution}
    out = output_dir(config)
    target = load_target(config, required=False)
    edl_sha = sha256_file(out / "edl.json")
    target_sha = sha256_file(out / "opinions-target.json") if (out / "opinions-target.json").is_file() else None
    return {"schema_version": "podcast-opinion-dry-run/1.0",
            "target": target,
            "parent_bindings": {
                "target_sha256": target_sha,
                "project_id": config["project"]["id"],
                "sequence_name": config["project"].get("sequence_name"),
                "fps": config["project"]["fps"],
                "config_sha256": config.get("_config_sha256"),
                "edl_sha256": edl_sha,
                "transcript_sha256": sha256_file(out / "transcript.json"),
                "note_sha256": resolution.get("note_sha256"),
                "note_revision": resolution.get("note_revision"),
            },
            "status": "dry_run", "applied": False,
            "note_id": resolution["note_id"], "note_revision": resolution.get("note_revision"),
            "note_sha256": resolution.get("note_sha256"),
            "operations": resolution["operations"],
            "operation_count": len(resolution["operations"]),
            "rollback_parent": str(out),
            "parent_edl_sha256": edl_sha,
            "affected_segment_ids": [sid for op in resolution["operations"]
                                     for sid in (op.get("segment_ids") or [op.get("segment_id")])],
            "requires_explicit_apply": True}


def apply(config_path: str | Path, dry: dict[str, Any], *, child_dir: str | Path) -> dict[str, Any]:
    if dry.get("status") != "dry_run":
        raise ConfigError("apply requires a dry-run result")
    config = load_config(config_path)
    parent = output_dir(config)
    child = Path(child_dir).expanduser().resolve()
    expected = dry.get("parent_bindings") or {}
    if dry.get("parent_edl_sha256") != sha256_file(parent / "edl.json"):
        raise ConfigError("apply refuses stale parent: parent_edl_sha256")
    current = {
        "project_id": config["project"]["id"],
        "sequence_name": config["project"].get("sequence_name"),
        "fps": config["project"]["fps"],
        "config_sha256": config.get("_config_sha256"),
        "edl_sha256": sha256_file(parent / "edl.json"),
        "transcript_sha256": sha256_file(parent / "transcript.json"),
        "note_sha256": dry.get("note_sha256"),
        "note_revision": dry.get("note_revision"),
    }
    if (parent / "opinions-target.json").is_file():
        current["target_sha256"] = sha256_file(parent / "opinions-target.json")
    elif expected.get("target_sha256"):
        raise ConfigError("apply refuses missing target registration")
    for key, value in current.items():
        if value in (None, "", "0" * 64):
            raise ConfigError(f"apply refuses missing identity field: {key}")
        if expected.get(key) != value:
            raise ConfigError(f"apply refuses stale parent: {key}")
    receipt_path = child / "opinion-receipts.json"
    key = _hash_json([dry["note_id"], dry.get("note_revision"), dry["operations"]])
    if receipt_path.is_file():
        receipts = json.loads(receipt_path.read_text(encoding="utf-8"))
        for receipt in receipts.get("receipts", []):
            if receipt.get("key") == key:
                if not _validated_replay(child, receipt):
                    raise ConfigError("replay child artifacts are missing/corrupted; rebuild explicitly")
                return {"status": "already_applied", "receipt": receipt}
    if all(op.get("action") == "keep" for op in dry.get("operations", [])):
        if child.exists():
            existing_receipt = child / "opinion-receipts.json"
            if existing_receipt.is_file():
                prior = json.loads(existing_receipt.read_text(encoding="utf-8"))
                for item in prior.get("receipts", []):
                    if item.get("key") == key:
                        return {"status": "already_applied", "receipt": item}
            raise ConfigError(f"child version already exists: {child}")
        child.mkdir(parents=True)
        shutil.copy2(parent / "edl.json", child / "edl.json")
        receipt = {"schema_version": "podcast-opinion-receipt/1.0",
                   "status": "no_op", "changed": False, "parent": str(parent),
                   "child": str(child), "note_id": dry.get("note_id"),
                   "note_revision": dry.get("note_revision"), "key": key,
                   "edl_sha256": sha256_file(child / "edl.json"),
                   "operations": dry.get("operations"),
                   "reason": "keep-only operation; child references unchanged parent EDL"}
        (child / "opinion-receipts.json").write_text(
            json.dumps({"schema_version": "podcast-opinion-receipts/1.0", "receipts": [receipt]},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"status": "no_op", "changed": False, "parent": str(parent),
                "child": str(child), "receipt": receipt}
    if child.exists():
        raise ConfigError(f"child version already exists: {child}")
    child.mkdir(parents=True)
    if (parent / "corrections.json").is_file():
        shutil.copy2(parent / "corrections.json", child / "corrections.json")
    child_config = json.loads(Path(config_path).read_text(encoding="utf-8-sig"))
    parent_dir = Path(config_path).resolve().parent
    for group in ("cameras", "mics"):
        for item in child_config.get(group, []):
            if item.get("path"):
                item["path"] = str((parent_dir / item["path"]).resolve())
            for part in item.get("parts", []):
                if part.get("path"):
                    part["path"] = str((parent_dir / part["path"]).resolve())
    for item in child_config.get("transcript", {}).get("sources", []):
        if item.get("transcript_path"):
            item["transcript_path"] = str((parent_dir / item["transcript_path"]).resolve())
    child_config["output"] = {"dir": str(child), "sequence_name": child.name}
    child_config_path = child / "project.json"
    child_config_path.write_text(json.dumps(child_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    segments = {}
    parent_decisions = parent / "edl-decisions.json"
    if parent_decisions.is_file():
        segments.update(json.loads(parent_decisions.read_text(encoding="utf-8")).get("segments") or {})
    for op in dry["operations"]:
        provenance = {"note_id": dry["note_id"], "note_revision": dry.get("note_revision"),
                      "operation_id": op["operation_id"], "source": "cuthere-review-note"}
        if op.get("action") == "remove_range":
            for sid in op.get("segment_ids") or []:
                entry = {"action": "keep", "reason": op["reason"],
                         "explicit_edit": True, "edit_provenance": provenance,
                         "remove_range": op["source_range"]}
                segments[sid] = entry
        else:
            action = op.get("action")
            if action not in ("keep", "remove", "restore"):
                raise ConfigError(f"unsupported operation action: {action!r}")
            segments[op["segment_id"]] = {
                "action": action, "reason": op["reason"],
                "explicit_edit": True, "edit_provenance": provenance,
            }
    atomic_json(child / "edl-decisions.json", {"segments": segments,
                                               "bindings": None,
                                               "parent_edl_sha256": dry["parent_edl_sha256"]})
    # Remove copied state so the child is rebuilt from the frozen parent facts.
    shutil.rmtree(child / "state", ignore_errors=True)
    run(child_config_path, reuse_from=parent)
    from .verify import verify
    verified = verify(child_config_path)
    if verified.get("status") != "PASS":
        raise ConfigError(f"child verification failed: {verified.get('status')}")
    receipt = {"key": key, "note_id": dry["note_id"], "note_revision": dry.get("note_revision"),
               "operations": dry["operations"], "parent": str(parent), "child": str(child),
               "edl_sha256": sha256_file(child / "edl.json"),
               "xml_sha256": sha256_file(child / "roughcut.xml") if (child / "roughcut.xml").is_file() else None,
               "transcript_sha256": sha256_file(child / "transcript.json")}
    atomic_json(receipt_path, {"schema_version": "podcast-opinion-receipts/1.0", "receipts": [receipt]})
    return {"status": "applied", "receipt": receipt}




def batch_dry_run(config: dict[str, Any], dry_runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compose multiple notes in one frozen parent coordinate system."""
    if not dry_runs:
        raise ConfigError("empty opinion batch")
    first = dry_runs[0]
    parent = first.get("parent_bindings") or {}
    identity_keys = ("project_id", "sequence_name", "fps", "config_sha256",
                     "edl_sha256", "transcript_sha256", "target_sha256")
    parent_identity = {k: parent.get(k) for k in identity_keys}
    for item in dry_runs:
        if item.get("status") != "dry_run":
            raise ConfigError("batch item is not a dry-run")
        item_identity = {k: (item.get("parent_bindings") or {}).get(k) for k in identity_keys}
        if item_identity != parent_identity:
            raise ConfigError("batch notes do not share the same frozen parent")
    ranges: dict[str, list[list[float]]] = {}
    range_provenance: dict[str, list[str]] = {}
    operations = []
    per_segment: dict[str, list[dict[str, Any]]] = {}
    for item in dry_runs:
        for op in item.get("operations", []):
            operations.append({**op, "note_id": item.get("note_id"),
                               "note_revision": item.get("note_revision")})
            if op.get("action") == "remove_range":
                for sid in op.get("segment_ids") or []:
                    ranges.setdefault(sid, []).append(list(op["source_range"]))
                    range_provenance.setdefault(sid, []).append(item.get("note_id"))
                    per_segment.setdefault(sid, []).append({"action": "range", "note": item.get("note_id")})
            elif op.get("segment_id"):
                per_segment.setdefault(op["segment_id"], []).append(
                    {"action": op.get("action"), "note": item.get("note_id")})
    conflicts = []
    for sid, entries in per_segment.items():
        actions = {e["action"] for e in entries}
        if "keep" in actions and ("remove" in actions or "restore" in actions):
            conflicts.append({"segment_id": sid, "actions": sorted(actions),
                              "notes": [e["note"] for e in entries]})
    if conflicts:
        return {"status": "conflict", "reason": "keep and remove/restore on the same target",
                "conflicts": conflicts, "requires_explicit_resolution": True}
    return {"schema_version": "podcast-opinion-batch-dry-run/1.0",
            "status": "dry_run_batch", "parent_bindings": parent,
            "notes": [d.get("note_id") for d in dry_runs],
            "operations": operations, "range_groups": ranges,
            "range_provenance": range_provenance,
            "operation_count": len(operations), "requires_explicit_apply": True}


def apply_batch(config_path: str | Path, batch: dict[str, Any], *, child_dir: str | Path) -> dict[str, Any]:
    if batch.get("status") != "dry_run_batch":
        raise ConfigError("batch apply requires a batch dry-run")
    config = load_config(config_path)
    parent = output_dir(config)
    child = Path(child_dir).expanduser().resolve()
    expected = batch.get("parent_bindings") or {}
    current = {
        "project_id": config["project"]["id"],
        "sequence_name": config["project"].get("sequence_name"),
        "fps": config["project"]["fps"],
        "config_sha256": config.get("_config_sha256"),
        "edl_sha256": sha256_file(parent / "edl.json"),
        "transcript_sha256": sha256_file(parent / "transcript.json"),
    }
    if (parent / "opinions-target.json").is_file():
        current["target_sha256"] = sha256_file(parent / "opinions-target.json")
    elif expected.get("target_sha256"):
        raise ConfigError("batch apply refuses missing target registration")
    for key_name, value in current.items():
        if expected.get(key_name) != value:
            raise ConfigError(f"batch apply refuses stale parent: {key_name}")
    key = _hash_json([batch.get("notes"), batch.get("operations")])
    receipt_path = child / "opinion-receipts.json"
    if receipt_path.is_file():
        existing = json.loads(receipt_path.read_text(encoding="utf-8"))
        for receipt in existing.get("receipts", []):
            if receipt.get("batch_key") == key:
                if not _validated_replay(child, receipt):
                    raise ConfigError("replay child artifacts are missing/corrupted; rebuild explicitly")
                return {"status": "already_applied", "receipt": receipt}
    if not any(op.get("action") in ("remove", "remove_range", "restore") for op in batch.get("operations", [])):
        if child.exists():
            raise ConfigError(f"child version already exists: {child}")
        child.mkdir(parents=True)
        shutil.copy2(parent / "edl.json", child / "edl.json")
        receipt = {"batch_key": key, "status": "no_op", "notes": batch.get("notes"),
                   "parent": str(parent), "child": str(child),
                   "edl_sha256": sha256_file(child / "edl.json")}
        (child / "opinion-receipts.json").write_text(
            json.dumps({"schema_version": "podcast-opinion-receipts/1.0", "receipts": [receipt]},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"status": "no_op", "receipt": receipt}
    if child.exists():
        raise ConfigError(f"child version already exists: {child}")
    child.mkdir(parents=True)
    if (parent / "corrections.json").is_file():
        shutil.copy2(parent / "corrections.json", child / "corrections.json")
    child_config = json.loads(Path(config_path).read_text(encoding="utf-8-sig"))
    parent_dir = Path(config_path).resolve().parent
    for group in ("cameras", "mics"):
        for item in child_config.get(group, []):
            if item.get("path"):
                item["path"] = str((parent_dir / item["path"]).resolve())
            for part in item.get("parts", []):
                if part.get("path"):
                    part["path"] = str((parent_dir / part["path"]).resolve())
    for item in child_config.get("transcript", {}).get("sources", []):
        if item.get("transcript_path"):
            item["transcript_path"] = str((parent_dir / item["transcript_path"]).resolve())
    child_config["output"] = {"dir": str(child), "sequence_name": child.name}
    child_config_path = child / "project.json"
    child_config_path.write_text(json.dumps(child_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    parent_decisions = parent / "edl-decisions.json"
    decisions = {}
    if parent_decisions.is_file():
        decisions.update(json.loads(parent_decisions.read_text(encoding="utf-8")).get("segments") or {})
    for sid, ranges in (batch.get("range_groups") or {}).items():
        decisions[sid] = {"action": "keep", "reason": "batch exact range cut",
                          "explicit_edit": True, "remove_range": ranges,
                          "edit_provenance": {"source": "cuthere-review-note-batch",
                                              "notes": (batch.get("range_provenance") or {}).get(sid, [])}}
    for op in batch.get("operations", []):
        if op.get("action") in ("remove", "restore") and op.get("segment_id"):
            decisions[op["segment_id"]] = {"action": op["action"], "reason": op.get("reason", "batch"),
                                           "explicit_edit": True}
    atomic_json(child / "edl-decisions.json", {"segments": decisions, "bindings": None,
                                               "parent_edl_sha256": expected.get("edl_sha256")})
    shutil.rmtree(child / "state", ignore_errors=True)
    run(child_config_path, reuse_from=parent)
    from .verify import verify
    verified = verify(child_config_path)
    if verified.get("status") != "PASS":
        raise ConfigError(f"batch child verification failed: {verified.get('status')}")
    receipt = {"batch_key": key, "status": "applied", "notes": batch.get("notes"),
               "operations": batch.get("operations"), "parent": str(parent), "child": str(child),
               "edl_sha256": sha256_file(child / "edl.json"),
               "xml_sha256": sha256_file(child / "roughcut.xml")}
    (child / "opinion-receipts.json").write_text(
        json.dumps({"schema_version": "podcast-opinion-receipts/1.0", "receipts": [receipt]},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "applied", "receipt": receipt}


def rollback(child_dir: str | Path) -> dict[str, Any]:
    child = Path(child_dir).expanduser().resolve()
    receipts = json.loads((child / "opinion-receipts.json").read_text(encoding="utf-8"))
    receipt = receipts["receipts"][-1]
    return {"status": "rollback_parent_preserved", "parent": receipt["parent"],
            "child": receipt["child"], "restore": receipt["parent"]}
