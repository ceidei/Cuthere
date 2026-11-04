"""Technically guarded Premiere preview import (mock host for P4)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import ConfigError, output_dir
from .review import technical_checks
from .state import sha256_file
from .verify import verify


def preview_import(config: dict[str, Any], *, host: str = "mock") -> dict[str, Any]:
    out = output_dir(config)
    xml = out / "roughcut.xml"
    edl = out / "edl.json"
    if not xml.is_file() or not edl.is_file():
        raise ConfigError("preview requires built XML and EDL")
    transcript = out / "transcript.json"
    if not transcript.is_file():
        raise ConfigError("preview requires transcript.json")
    technical = technical_checks(json.loads(edl.read_text(encoding="utf-8")),
                                 json.loads(transcript.read_text(encoding="utf-8")))
    blockers = [f for f in technical["findings"] if f.get("severity") == "blocker"]
    if blockers:
        raise ConfigError("preview blocked: current technical review has a blocker: "
                          f"{blockers[0].get('id')} {blockers[0].get('problem')}")
    # Re-run current structural/media checks; a stale verify.json PASS is not proof.
    current = verify(config["_config_path"])
    if current.get("status") != "PASS":
        raise ConfigError("preview blocked: current technical verify is not PASS")
    verify_path = out / "verify.json"
    stored = json.loads(verify_path.read_text(encoding="utf-8")) if verify_path.is_file() else {}
    if stored.get("status") != "PASS":
        raise ConfigError("preview blocked: stored verify is not PASS")
    review = json.loads((out / "review.json").read_text(encoding="utf-8")) if (out / "review.json").is_file() else {}
    pending = [f for f in (list(review.get("findings", [])) + technical["findings"])
               if f.get("severity") in ("blocker", "high", "medium")]
    return {
        "schema_version": "podcast-preview-import/1.0",
        "host": host,
        "technical_verified": True,
        "technical": technical,
        "verify_status": "PASS",
        "verify_sha256": sha256_file(verify_path) if verify_path.is_file() else None,
        "xml_sha256": sha256_file(xml),
        "edl_sha256": sha256_file(edl),
        "sequence_name": config["output"].get("sequence_name") or config["project"]["sequence_name"],
        "pending_findings": pending,
        "pending_count": len(pending),
        "approved": False,
        "final_export_gate": "separate_explicit_approval",
        "host_receipt": {"status": "mock_imported" if host == "mock" else "not_attempted",
                         "message": "Mock host only; actual Premiere import waits for P4."},
        "note": "Preview is technically guarded but not an editorial approval.",
    }
