"""Guarded live Premiere preview through the existing CEP bridge.

This module only wires the existing round-trip transaction. It is not executed by
P4 entry tests; the mock path stays explicitly mock.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from engine.premiere_bridge import PremiereBridgeClient
from engine.premiere_roundtrip import PremiereRoundTrip, digest_file
from .config import ConfigError, load_config, output_dir
from .review_protocol import _bindings, _hash_json
from .preview_lineage import _normalized_config, compose_derived_inventory
from .review import technical_checks
from .state import sha256_file
from .verify import verify




def validate_transfer(config: dict, out: Path, transfer: dict) -> dict:
    """Revalidate a transfer against current files before any host mutation."""
    if transfer.get("status") != "verified":
        raise ConfigError("live preview blocked: transfer is not verified")
    preview = transfer.get("preview") or {}
    if Path(preview.get("dir", "")).resolve() != out:
        raise ConfigError("live preview blocked: transfer preview directory mismatch")
    config_path = Path(config["_config_path"]).resolve()
    if Path(preview.get("config", "")).resolve() != config_path:
        raise ConfigError("live preview blocked: transfer config mismatch")
    frozen = Path((transfer.get("frozen") or {}).get("dir", ""))
    gen = Path((transfer.get("review_generation") or {}).get("dir", ""))
    if not (frozen / "edl.json").is_file() or not (frozen.parent / "project.json").is_file():
        raise ConfigError("live preview blocked: transfer frozen facts missing")
    frozen_cfg = __import__("podcast_pipeline.config", fromlist=["load_config"]).load_config(frozen.parent / "project.json")
    if _normalized_config(config) != _normalized_config(frozen_cfg):
        raise ConfigError("live preview blocked: transfer config differs beyond output placement")
    if out != Path(config["output"]["dir"]).resolve():
        raise ConfigError("live preview blocked: config output is not the transfer preview")
    edl = __import__("json").loads((frozen / "edl.json").read_text(encoding="utf-8"))
    core = {k: v for k, v in edl.items() if k != "mic_mix"}
    if _hash_json(core) != transfer["frozen"].get("edl_sha256") or sha256_file(frozen / "edl.json") != transfer["frozen"].get("edl_file_sha256"):
        raise ConfigError("live preview blocked: frozen EDL changed")
    if sha256_file(frozen / "transcript.json") != transfer["frozen"].get("transcript_sha256"):
        raise ConfigError("live preview blocked: frozen transcript changed")
    review_path = gen / "review.json"
    if not review_path.is_file() or sha256_file(review_path) != transfer["review_generation"].get("review_sha256"):
        raise ConfigError("live preview blocked: review generation changed")
    review = __import__("json").loads(review_path.read_text(encoding="utf-8"))
    if review.get("bindings") != transfer["review_generation"].get("bindings"):
        raise ConfigError("live preview blocked: review bindings changed")
    if _hash_json(core) != review["bindings"].get("edl_sha256"):
        raise ConfigError("live preview blocked: reviewed content does not match frozen EDL")
    if sha256_file(frozen / "transcript.json") != review["bindings"].get("transcript_sha256"):
        raise ConfigError("live preview blocked: reviewed transcript does not match frozen transcript")
    if review["bindings"].get("project_id") != frozen_cfg["project"]["id"]:
        raise ConfigError("live preview blocked: review belongs to another project")
    # Current preview artifacts must still be the transferred content, not a changed copy.
    current_edl = __import__("json").loads((out / "edl.json").read_text(encoding="utf-8"))
    current_core = {k: v for k, v in current_edl.items() if k != "mic_mix"}
    if _hash_json(current_core) != _hash_json(core):
        raise ConfigError("live preview blocked: current preview EDL differs from transfer")
    if sha256_file(out / "transcript.json") != sha256_file(frozen / "transcript.json"):
        raise ConfigError("live preview blocked: current preview transcript differs from transfer")
    mix = __import__("json").loads((out / "mic-mix.json").read_text(encoding="utf-8"))
    inventory = __import__("json").loads((out / "inventory.json").read_text(encoding="utf-8"))
    compose_derived_inventory(inventory, current_edl, mix.get("stems") or {}, int(frozen_cfg["project"]["fps"]))
    sidecar = __import__("json").loads((out / "xml-build.json").read_text(encoding="utf-8"))
    if sidecar.get("xml_sha256") != sha256_file(out / "roughcut.xml") or sidecar.get("edl_sha256") != sha256_file(out / "edl.json"):
        raise ConfigError("live preview blocked: current preview XML/sidecar differs from transfer")
    if _bindings(frozen_cfg, frozen) != review["bindings"]:
        raise ConfigError("live preview blocked: original review-generation bindings changed")
    report = __import__("podcast_pipeline.verify", fromlist=["verify"]).verify(config_path)
    if report.get("status") != "PASS":
        raise ConfigError("live preview blocked: current preview verify is not PASS")
    return transfer


def live_preview(config_path: str | Path, *, expected_project: str | Path,
                 working_project: str | Path, job: str | Path,
                 position_ticks: str = "0", bridge: PremiereBridgeClient | None = None) -> dict[str, Any]:
    config = load_config(config_path)
    out = output_dir(config)
    try:
        current = verify(config["_config_path"])
    except Exception as exc:
        raise ConfigError(f"live preview blocked: current technical verify failed: {exc}") from exc
    if current.get("status") != "PASS":
        raise ConfigError("live preview blocked: current technical verify is not PASS")
    current_edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
    current_transcript = json.loads((out / "transcript.json").read_text(encoding="utf-8"))
    technical = technical_checks(current_edl, current_transcript)
    blockers = [f for f in technical["findings"] if f.get("severity") == "blocker"]
    if blockers:
        raise ConfigError("live preview blocked: current technical review has a blocker: "
                          f"{blockers[0].get('id')} {blockers[0].get('problem')}")
    transfer_path = out / "review-transfer.json"
    transfer = json.loads(transfer_path.read_text(encoding="utf-8")) if transfer_path.is_file() else None
    if transfer:
        validate_transfer(config, out, transfer)
        generation = Path(transfer["review_generation"]["dir"])
        review_path = generation / "review.json"
    else:
        review_path = out / "review.json"
    review = json.loads(review_path.read_text(encoding="utf-8"))
    if not transfer and review.get("bindings") != _bindings(config, out):
        raise ConfigError("live preview blocked: review bindings do not match current candidate")
    if review.get("accepted") is True:
        # Preview does not require approval; accepted must never be fabricated.
        pass
    xml = out / "roughcut.xml"
    sequence = config["output"].get("sequence_name") or config["project"]["sequence_name"]
    client = bridge or PremiereBridgeClient()
    info = client.get_project_info()
    if not info.success:
        raise ConfigError(f"live preview blocked: bridge GET_PROJECT_INFO failed: {info.error}")
    host_path = str((info.data or {}).get("path", ""))
    if not host_path or Path(host_path).resolve() != Path(expected_project).resolve():
        raise ConfigError("live preview blocked: active Premiere project is not the expected source")
    if (info.data or {}).get("bridge_version") != "1.1.0":
        raise ConfigError("live preview blocked: bridge 1.1.0 is required")
    expected_path = Path(expected_project)
    if not expected_path.is_file():
        raise ConfigError("live preview blocked: expected source project is missing")
    state = PremiereRoundTrip(client).publish(
        xml, sequence, expected_path, Path(working_project), Path(job),
        position_ticks=position_ticks)
    return {"schema_version": "podcast-live-preview/1.0", "status": state.get("status"),
            "host": "premiere-cep", "bridge_version": "1.1.0",
            "expected_project": str(expected_path), "expected_project_sha256": digest_file(expected_path),
            "working_project": str(working_project), "job": str(job),
            "sequence_name": sequence, "position_ticks": position_ticks,
            "review_status": review.get("status"), "review_accepted": bool(review.get("accepted")),
            "technical": technical,
            "pending_findings": [f for f in review.get("findings", [])
                                 if f.get("severity") in ("blocker", "high", "medium")],
            "approved": False,
            "host_state": state,
            "note": "Live preview is technically guarded; editorial approval remains separate."}
