"""Resumable podcast pipeline orchestration: inventory -> sync -> transcript -> EDL -> review -> XML."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from .config import ConfigError, load_config, output_dir, resolve_path, source_paths
from .sources import all_parts, iter_logical_sources, physical_paths, parts_for
from .edl import build_edl
from .media import inventory, sync
from .premiere_xml import build_xml
from .review import build_review
from .state import PIPELINE_VERSION, PipelineState, atomic_json, digest_json, sha256_file
from .transcript import TRANSCRIPT_MAPPING_VERSION, build_transcript
from .mic_mix import bind_edl, build_decisions, render_stems


_SOURCE_HASH_CACHE: dict[tuple[str, int, int], str] = {}


def _source_digests(config: dict[str, Any]) -> dict[str, str]:
    result = {}
    for source_id, path in physical_paths(config).items():
        if not path.is_file():
            raise ConfigError(f"source missing: {path}")
        stat = path.stat()
        key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns)
        digest = _SOURCE_HASH_CACHE.get(key)
        if digest is None:
            digest = sha256_file(path)
            _SOURCE_HASH_CACHE[key] = digest
        result[source_id] = digest
    return result


def _load_mix_artifact(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    for mic, stem in (data.get("stems") or {}).items():
        stem_path = Path(stem.get("path", ""))
        if not stem_path.is_file():
            raise ValueError(f"derived stem missing: {mic}")
        if sha256_file(stem_path) != stem.get("sha256"):
            raise ValueError(f"derived stem hash mismatch: {mic}")
    return data


def _inventory_matches(config: dict[str, Any], inv: dict[str, Any],
                       source_hashes: dict[str, str]) -> bool:
    """Validate immutable inventory facts against current config and files."""
    if inv.get("project_id") != config["project"]["id"]:
        return False
    if int(inv.get("fps") or 0) != int(config["project"]["fps"]):
        return False
    physical = inv.get("physical_sources") or {}
    for item in iter_logical_sources(config):
        for part in parts_for(config, item):
            doc = physical.get(part.part_id)
            if not doc:
                return False
            if Path(doc.get("path", "")).resolve() != part.path.resolve():
                return False
            if doc.get("sha256") != source_hashes.get(part.part_id):
                return False
            if doc.get("kind") != item["kind"]:
                return False
            if abs(float(doc.get("master_anchor_seconds", 0.0)) - part.master_anchor_seconds) > 1e-6:
                return False
            if abs(float(doc.get("source_anchor_seconds", 0.0)) - part.source_anchor_seconds) > 1e-6:
                return False
            if abs(float(doc.get("rate", 1.0)) - part.rate) > 1e-9:
                return False
    return True


def _sync_matches(config: dict[str, Any], inv: dict[str, Any], synced: dict[str, Any]) -> bool:
    """Validate sync facts against the current config/inventory clocks."""
    sources = synced.get("sources") or {}
    for item in iter_logical_sources(config):
        entry = sources.get(item["id"])
        if not entry:
            return False
        expected = [p.part_id for p in parts_for(config, item)]
        actual = [p.get("part_id") for p in (entry.get("parts") or [])]
        if expected != actual:
            return False
        for part_entry in entry.get("parts") or []:
            if part_entry.get("master_anchor_seconds") is None:
                return False
            if part_entry.get("method") in (None, "unknown_alignment"):
                return False
    return True


def _transcript_matches(config: dict[str, Any], transcript: dict[str, Any],
                        precomputed_hashes: dict[str, Any],
                        corrections_sha: str | None) -> bool:
    if transcript.get("mapping_version") != TRANSCRIPT_MAPPING_VERSION:
        return False
    provenance = transcript.get("provenance") or {}
    if not provenance:
        return False
    if provenance.get("mapping_version") not in (None, TRANSCRIPT_MAPPING_VERSION):
        return False
    if provenance.get("precomputed") != precomputed_hashes:
        return False
    if provenance.get("corrections_sha256") != corrections_sha:
        return False
    expected = {(item["source_id"], item.get("part_id")) for item in config.get("transcript", {}).get("sources", [])}
    actual = {(item.get("source_id"), item.get("part_id")) for item in provenance.get("sources", [])}
    return expected == actual


def run(config_path: str | Path, *, force: bool = False,
        reuse_from: str | Path | None = None) -> dict[str, Any]:
    config = load_config(config_path)
    out_dir = output_dir(config)
    out_dir.mkdir(parents=True, exist_ok=True)
    state = PipelineState(out_dir / "state")
    reuse_dir = Path(reuse_from) if reuse_from else None
    source_hashes: dict[str, str] | None = None
    if reuse_dir and not force:
        old_inv_path = reuse_dir / "inventory.json"
        if old_inv_path.is_file():
            old_inv = json.loads(old_inv_path.read_text(encoding="utf-8"))
            physical = old_inv.get("physical_sources") or {}
            if len(physical) == len(physical_paths(config)):
                candidate = {}
                for part_id, entry in physical.items():
                    path = Path(entry.get("path", ""))
                    if not path.is_file() or path.stat().st_size != entry.get("size_bytes"):
                        candidate = {}
                        break
                    candidate[part_id] = entry["sha256"]
                if candidate:
                    source_hashes = candidate
    if source_hashes is None:
        source_hashes = _source_digests(config)
    reused_inventory = False
    reused_sync = False
    if reuse_dir and not force:
        old_inv_path = reuse_dir / "inventory.json"
        old_sync_path = reuse_dir / "sync.json"
        old_inv = json.loads(old_inv_path.read_text(encoding="utf-8")) if old_inv_path.is_file() else None
        if old_inv is not None and _inventory_matches(config, old_inv, source_hashes):
            shutil.copy2(old_inv_path, out_dir / "inventory.json")
            reused_inventory = True
        old_sync = json.loads(old_sync_path.read_text(encoding="utf-8")) if old_sync_path.is_file() else None
        if reused_inventory and old_sync is not None and _sync_matches(config, old_inv, old_sync):
            shutil.copy2(old_sync_path, out_dir / "sync.json")
            reused_sync = True
        # Transcript is reused only when its own provenance matches current ASR,
        # corrections and source/part identity; never by copying blindly.
        old_transcript_path = reuse_dir / "transcript.json"
        if old_transcript_path.is_file():
            old_transcript = json.loads(old_transcript_path.read_text(encoding="utf-8"))
            precomputed_now = {}
            for item in config.get("transcript", {}).get("sources", []):
                source_path = resolve_path(config, item["transcript_path"])
                key = f"{item['source_id']}::{item.get('part_id') or ''}"
                precomputed_now[key] = sha256_file(source_path) if source_path.is_file() else None
            corrections_now = sha256_file(out_dir / "corrections.json") if (out_dir / "corrections.json").is_file() else None
            if _transcript_matches(config, old_transcript, precomputed_now, corrections_now):
                shutil.copy2(old_transcript_path, out_dir / "transcript.json")
    config_digest = config["_config_sha256"]
    base = {"pipeline_version": PIPELINE_VERSION, "config_digest": config_digest,
            "source_hashes": source_hashes}
    run_info: dict[str, Any] = {"schema_version": "podcast-run/1.0",
                                "project_id": config["project"]["id"],
                                "config_path": config["_config_path"],
                                "config_digest": config_digest,
                                "source_hashes": source_hashes,
                                "stages": {}}

    def cached(name: str, artifact: Path, digest: str, loader):
        if not force and state.reusable(name, digest, artifact):
            try:
                value = loader(artifact)
            except (OSError, ValueError, json.JSONDecodeError):
                # A missing/corrupted sidecar is not a cache hit; recompute.
                state.invalidate_downstream([name])
                value = None
            if value is not None:
                run_info["stages"][name] = {"status": "cached", "artifact": str(artifact)}
                return value
        state.begin(name, digest)
        return None

    inv_path = out_dir / "inventory.json"
    inv_digest = digest_json(base)
    if reused_inventory and inv_path.is_file():
        state.stage("inventory").update({"input_digest": inv_digest, "status": "completed"})
        state.complete("inventory", inv_path)
    inv = cached("inventory", inv_path, inv_digest, lambda p: json.loads(p.read_text(encoding="utf-8")))
    if inv is None:
        try:
            inv = inventory(config, out_dir)
            state.complete("inventory", inv_path)
            run_info["stages"]["inventory"] = {"status": "completed", "artifact": str(inv_path)}
        except Exception as exc:
            state.fail("inventory", str(exc))
            raise
    sync_path = out_dir / "sync.json"
    sync_digest = digest_json({"config": config_digest, "inventory": sha256_file(inv_path)})
    if reused_sync and sync_path.is_file():
        state.stage("sync").update({"input_digest": sync_digest, "status": "completed"})
        state.complete("sync", sync_path)
    synced = cached("sync", sync_path, sync_digest, lambda p: json.loads(p.read_text(encoding="utf-8")))
    if synced is None:
        try:
            synced = sync(config, inv, out_dir)
            state.complete("sync", sync_path)
            run_info["stages"]["sync"] = {"status": "completed", "artifact": str(sync_path)}
        except Exception as exc:
            state.fail("sync", str(exc))
            raise
    transcript_path = out_dir / "transcript.json"
    precomputed_hashes = {}
    for item in config.get("transcript", {}).get("sources", []):
        source_path = resolve_path(config, item["transcript_path"])
        key = f"{item['source_id']}::{item.get('part_id') or ''}"
        precomputed_hashes[key] = sha256_file(source_path) if source_path.is_file() else None
    transcript_digest = digest_json({"pipeline_version": PIPELINE_VERSION,
                                     "transcript_mapping_version": TRANSCRIPT_MAPPING_VERSION,
                                     "config": config_digest,
                                     "sync": sha256_file(sync_path),
                                     "precomputed": precomputed_hashes,
                                     "corrections": sha256_file(out_dir / "corrections.json")
                                     if (out_dir / "corrections.json").is_file() else None})
    if reuse_dir and not force and transcript_path.is_file():
        old_transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
        corrections_now = sha256_file(out_dir / "corrections.json") if (out_dir / "corrections.json").is_file() else None
        if _transcript_matches(config, old_transcript, precomputed_hashes, corrections_now):
            state.stage("transcript").update({"input_digest": transcript_digest, "status": "completed"})
            state.complete("transcript", transcript_path)
    transcript = cached("transcript", transcript_path, transcript_digest,
                        lambda p: json.loads(p.read_text(encoding="utf-8")))
    if transcript is None:
        try:
            transcript = build_transcript(config, inv, synced, out_dir)
            state.complete("transcript", transcript_path)
            run_info["stages"]["transcript"] = {"status": "completed", "artifact": str(transcript_path)}
        except Exception as exc:
            state.fail("transcript", str(exc))
            raise
    edl_path = out_dir / "edl.json"
    edl_digest = digest_json({"pipeline_version": PIPELINE_VERSION,
                              "config": config_digest,
                              "transcript": sha256_file(transcript_path),
                              "decisions": sha256_file(out_dir / "edl-decisions.json")
                              if (out_dir / "edl-decisions.json").is_file() else None})
    edl = cached("edl", edl_path, edl_digest, lambda p: json.loads(p.read_text(encoding="utf-8")))
    if edl is None:
        try:
            edl = build_edl(config, transcript, synced, inv, out_dir)
            state.complete("edl", edl_path)
            run_info["stages"]["edl"] = {"status": "completed", "artifact": str(edl_path)}
        except Exception as exc:
            state.fail("edl", str(exc))
            raise
    mix_path = out_dir / "mic-mix.json"
    mix_digest = digest_json({"pipeline_version": PIPELINE_VERSION,
                              "config": config_digest,
                              "edl": sha256_file(edl_path),
                              "transcript": sha256_file(transcript_path),
                              "inventory": sha256_file(inv_path)})
    mix = cached("mic_mix", mix_path, mix_digest, _load_mix_artifact)
    if mix is None:
        try:
            state.begin("mic_mix", mix_digest)
            decisions = build_decisions(edl, transcript, int(config["project"]["fps"]), inv,
                                        confirmed_turns=config.get("mic_turns", []))
            stems = render_stems(edl, inv, decisions, out_dir / "mix", int(config["project"]["fps"]),
                                 rate=48000, pcm_bits=24)
            bind_edl(edl, stems, int(config["project"]["fps"]))
            atomic_json(edl_path, edl)
            for mic, stem in stems.items():
                part = {"part_id": f"mix-{mic}", "logical_id": mic, "kind": "mic",
                        "path": stem["path"], "sha256": stem["sha256"],
                        "duration_seconds": stem["duration_frames"] / int(config["project"]["fps"]),
                        "duration_frames": stem["duration_frames"],
                        "source_anchor_seconds": 0.0, "master_anchor_seconds": 0.0,
                        "rate": 1.0, "master_start_seconds": 0.0,
                        "master_end_seconds": stem["duration_frames"] / int(config["project"]["fps"]),
                        "has_audio": True, "has_video": False,
                        "audio": {"channels": stem.get("channels", 1),
                                  "sample_rate": stem.get("rate", 48000),
                                  "pcm_bits": stem.get("pcm_bits", 24)}}
                inv.setdefault("physical_sources", {})[part["part_id"]] = part
                source_hashes[part["part_id"]] = stem["sha256"]
            mix = {"schema_version": "podcast-mic-mix/1.1", "decisions": decisions, "stems": stems}
            atomic_json(mix_path, mix)
            state.complete("edl", edl_path)
            # The EDL changed when stems were bound; record the post-bind digest
            # so the next unchanged run is a true cache hit.
            final_digest = digest_json({"pipeline_version": PIPELINE_VERSION,
                                        "config": config_digest,
                                        "edl": sha256_file(edl_path),
                                        "transcript": sha256_file(transcript_path),
                                        "inventory": sha256_file(inv_path)})
            state.stage("mic_mix")["input_digest"] = final_digest
            state.complete("mic_mix", mix_path)
            run_info["stages"]["mic_mix"] = {"status": "completed", "artifact": str(mix_path)}
        except Exception as exc:
            state.fail("mic_mix", str(exc))
            raise
    else:
        # A cached mix still needs its stems bound to the current EDL, but do
        # not rewrite an already-bound artifact (that would invalidate its hash).
        if not edl.get("mic_mix"):
            bind_edl(edl, mix.get("stems", {}), int(config["project"]["fps"]))
            atomic_json(edl_path, edl)
            state.complete("edl", edl_path)
        for mic, stem in (mix.get("stems") or {}).items():
            part = {"part_id": f"mix-{mic}", "logical_id": mic, "kind": "mic",
                    "path": stem["path"], "sha256": stem["sha256"],
                    "duration_seconds": stem["duration_frames"] / int(config["project"]["fps"]),
                    "duration_frames": stem["duration_frames"],
                    "source_anchor_seconds": 0.0, "master_anchor_seconds": 0.0,
                    "rate": 1.0, "master_start_seconds": 0.0,
                    "master_end_seconds": stem["duration_frames"] / int(config["project"]["fps"]),
                    "has_audio": True, "has_video": False,
                    "audio": {"channels": stem.get("channels", 1),
                              "sample_rate": stem.get("rate", 48000),
                              "pcm_bits": stem.get("pcm_bits", 24)}}
            inv.setdefault("physical_sources", {})[part["part_id"]] = part
            source_hashes[part["part_id"]] = stem["sha256"]
        # Derived stems are in memory for XML only; inventory.json remains the
        # physical-source evidence so the sync cache stays valid.

    review_path = out_dir / "review.json"
    notes_ref_path = out_dir / "cuthere-notes.json"
    notes_hashes = None
    if notes_ref_path.is_file():
        notes_ref = json.loads(notes_ref_path.read_text(encoding="utf-8"))
        source_note = Path(notes_ref.get("note_path", ""))
        notes_hashes = {
            "reference": sha256_file(notes_ref_path),
            "source_note": sha256_file(source_note) if source_note.is_file() else None,
        }
    review_digest = digest_json({"pipeline_version": PIPELINE_VERSION,
                                 "config": config_digest,
                                 "edl": sha256_file(edl_path),
                                 "transcript": sha256_file(transcript_path),
                                 "notes": notes_hashes,
                                 "agent": (config.get("review") or {}).get("agent")})
    review = cached("review", review_path, review_digest,
                    lambda p: json.loads(p.read_text(encoding="utf-8")))
    if review is None:
        try:
            review = build_review(config, edl, transcript, out_dir)
            state.complete("review", review_path)
            run_info["stages"]["review"] = {"status": "completed", "artifact": str(review_path)}
        except Exception as exc:
            state.fail("review", str(exc))
            raise
    xml_path = out_dir / "roughcut.xml"
    xml_digest = digest_json({"pipeline_version": PIPELINE_VERSION,
                              "config": config_digest,
                              "edl": sha256_file(edl_path),
                              "inventory": sha256_file(inv_path)})
    xml = None
    if not force and state.reusable("xml", xml_digest, xml_path):
        try:
            sidecar = json.loads((out_dir / "xml-build.json").read_text(encoding="utf-8"))
            if (sidecar.get("input_digest") == xml_digest
                    and sidecar.get("xml_sha256") == sha256_file(xml_path)):
                xml = sidecar
                run_info["stages"]["xml"] = {"status": "cached", "artifact": str(xml_path)}
        except (OSError, ValueError, json.JSONDecodeError):
            xml = None
    if xml is None:
        try:
            state.begin("xml", xml_digest)
            xml = build_xml(config, edl, inv, out_dir, input_digest=xml_digest)
            state.complete("xml", xml_path, detail={"duration_frames": xml["duration_frames"]})
            run_info["stages"]["xml"] = {"status": "completed", "artifact": str(xml_path)}
        except Exception as exc:
            state.fail("xml", str(exc))
            raise
    review_status = review.get("status")
    accepted = bool(review.get("accepted")) and review_status == "reviewed"
    if accepted:
        acceptance_status = "accepted"
    elif review_status == "blocked":
        acceptance_status = "blocked"
    elif review_status == "technical_only_preview":
        acceptance_status = "technical_only_preview_pending_semantic_review"
    else:
        acceptance_status = "not_accepted_pending_semantic_review"
    run_info.update({"status": "completed", "accepted": accepted,
                     "acceptance_status": acceptance_status,
                     "output_dir": str(out_dir),
                     "edl": str(edl_path), "transcript": str(transcript_path),
                     "review": str(review_path), "xml": str(xml_path),
                     "review_status": review_status,
                     "warnings": list(inv.get("warnings", [])) + list(synced.get("warnings", []))})
    atomic_json(out_dir / "run.json", run_info)
    return run_info


def status(config_path: str | Path) -> dict[str, Any]:
    config = load_config(config_path)
    out = output_dir(config)
    state_path = out / "state" / "pipeline-state.json"
    run_path = out / "run.json"
    return {"config": str(config["_config_path"]), "output_dir": str(out),
            "state": json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else None,
            "run": json.loads(run_path.read_text(encoding="utf-8")) if run_path.is_file() else None}
