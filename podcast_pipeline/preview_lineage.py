"""Immutable review transfer and frozen-derived inventory composition.

The frozen pipeline keeps inventory.json physical-source-only and adds stem
parts in memory.  This module exposes the same composition for preview XML
without mutating the frozen candidate.
"""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

from .config import ConfigError, load_config
from .premiere_xml import build_xml
from .review import technical_checks
from .review_protocol import _bindings, _hash_json
from .state import atomic_json, sha256_file
from .verify import verify


def _normalized_config(config: dict[str, Any]) -> dict[str, Any]:
    value = copy.deepcopy(config)
    value.pop("output", None)
    value.pop("_config_path", None)
    value.pop("_config_dir", None)
    value.pop("_config_sha256", None)
    return value


def compose_derived_inventory(inventory: dict[str, Any], edl: dict[str, Any],
                              stems: dict[str, Any], fps: int) -> dict[str, Any]:
    """Add mix-* parts to an in-memory copy of physical inventory."""
    result = copy.deepcopy(inventory)
    for mic, stem in (stems or {}).items():
        path = Path(stem.get("path", ""))
        if not path.is_file():
            raise ConfigError(f"derived stem missing: {path}")
        if sha256_file(path) != stem.get("sha256"):
            raise ConfigError(f"derived stem hash changed: {mic}")
        part = {
            "part_id": f"mix-{mic}", "logical_id": mic, "kind": "mic",
            "path": str(path), "sha256": stem.get("sha256"),
            "duration_seconds": stem["duration_frames"] / fps,
            "duration_frames": stem["duration_frames"],
            "source_anchor_seconds": 0.0, "master_anchor_seconds": 0.0,
            "has_video": False, "has_audio": True,
            "audio": {"channels": 1, "sample_rate": int(stem.get("sample_rate", 48000)),
                      "pcm_bits": int(stem.get("pcm_bits", 24))},
            "video": {},
        }
        result.setdefault("physical_sources", {})[part["part_id"]] = part
    return result


def reviewed_transfer(frozen_dir: str | Path, review_gen_dir: str | Path,
                      out_dir: str | Path, *, sequence_name: str) -> dict[str, Any]:
    frozen = Path(frozen_dir).expanduser().resolve()
    generation = Path(review_gen_dir).expanduser().resolve()
    out = Path(out_dir).expanduser().resolve()
    if out.exists():
        raise ConfigError(f"preview output already exists: {out}")
    frozen_config = frozen.parent / "project.json"
    if not frozen_config.is_file():
        raise ConfigError("frozen project config is missing")
    frozen_cfg = load_config(frozen_config)
    gen_cfg = load_config(generation.parent / "project.json")
    if _normalized_config(frozen_cfg) != _normalized_config(gen_cfg):
        raise ConfigError("frozen and review-generation configs differ beyond output placement")
    review = json.loads((generation / "review.json").read_text(encoding="utf-8"))
    if review.get("bindings") != _bindings(gen_cfg, generation):
        raise ConfigError("review does not match its original generation")
    if review.get("status") not in ("needs_review", "reviewed"):
        raise ConfigError("review generation has no valid review status")
    edl = json.loads((frozen / "edl.json").read_text(encoding="utf-8"))
    transcript = json.loads((frozen / "transcript.json").read_text(encoding="utf-8"))
    core = {k: v for k, v in edl.items() if k != "mic_mix"}
    if _hash_json(core) != review["bindings"].get("edl_sha256"):
        raise ConfigError("frozen EDL does not match the reviewed content")
    if sha256_file(frozen / "transcript.json") != review["bindings"].get("transcript_sha256"):
        raise ConfigError("frozen transcript does not match the reviewed content")
    if frozen_cfg["project"]["id"] != review["bindings"].get("project_id"):
        raise ConfigError("frozen project does not match the reviewed project")
    if int(frozen_cfg["project"]["fps"]) != int(review["bindings"].get("fps")):
        raise ConfigError("frozen fps does not match the reviewed fps")
    technical = technical_checks(edl, transcript)
    blockers = [f for f in technical["findings"] if f.get("severity") == "blocker"]
    if blockers:
        raise ConfigError("frozen preview blocked: current technical review has a blocker: "
                          f"{blockers[0].get('id')} {blockers[0].get('problem')}")
    inventory = json.loads((frozen / "inventory.json").read_text(encoding="utf-8"))
    mix = json.loads((frozen / "mic-mix.json").read_text(encoding="utf-8"))
    fps = int(gen_cfg["project"]["fps"])
    derived = compose_derived_inventory(inventory, edl, mix.get("stems") or {}, fps)
    out.mkdir(parents=True)
    for name in ("edl.json", "transcript.json", "inventory.json", "sync.json", "mic-mix.json", "run.json"):
        source = frozen / name
        if source.is_file():
            shutil.copy2(source, out / name)
    new_cfg = copy.deepcopy(gen_cfg)
    new_cfg["output"] = {"dir": str(out), "sequence_name": sequence_name}
    source_base = (frozen.parent / "project.json").resolve().parent
    for group in ("cameras", "mics"):
        for item in new_cfg.get(group, []):
            if item.get("path") and not Path(item["path"]).is_absolute():
                item["path"] = str((source_base / item["path"]).resolve())
            for part in item.get("parts", []):
                if part.get("path") and not Path(part["path"]).is_absolute():
                    part["path"] = str((source_base / part["path"]).resolve())
    for item in new_cfg.get("transcript", {}).get("sources", []):
        if item.get("transcript_path") and not Path(item["transcript_path"]).is_absolute():
            item["transcript_path"] = str((source_base / item["transcript_path"]).resolve())
    config_path = out / "project.json"
    config_path.write_text(json.dumps(new_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    xml = build_xml(new_cfg, edl, derived, out, input_digest="frozen-preview")
    report = verify(config_path)
    if report.get("status") != "PASS":
        raise ConfigError(f"frozen preview verify failed: {report.get('status')}")
    transfer = {
        "schema_version": "podcast-review-transfer/1.0",
        "status": "verified",
        "allowed_differences": ["output.dir", "output.sequence_name"],
        "frozen": {"dir": str(frozen),
                   "edl_sha256": _hash_json(core),
                   "edl_file_sha256": sha256_file(frozen / "edl.json"),
                   "transcript_sha256": sha256_file(frozen / "transcript.json")},
        "review_generation": {"dir": str(generation),
                              "review_sha256": sha256_file(generation / "review.json"),
                              "bindings": review.get("bindings")},
        "preview": {"dir": str(out), "config": str(config_path),
                    "xml": xml["path"], "xml_sha256": xml["xml_sha256"],
                    "sequence_name": sequence_name, "frames": xml["duration_frames"]},
        "review_status": review.get("status"), "technical": technical,
        "accepted": False,
        "note": "Immutable transfer validates only output placement/name differences; original IDs untouched.",
    }
    atomic_json(out / "review-transfer.json", transfer)
    return transfer
