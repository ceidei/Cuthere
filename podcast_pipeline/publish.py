"""Optional Premiere publish/readback path for a generated podcast XML.

This is the only operation that mutates a Premiere project. It requires the
existing CEP bridge and a new working-project path; it never overwrites the
source project. Structural verification alone is not called host acceptance.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import ConfigError
from .review import technical_checks
from .state import sha256_file


def publish(xml: str | Path, sequence_name: str, expected_project: str | Path,
            working_project: str | Path, job_dir: str | Path,
            review_json: str | Path | None = None) -> dict[str, Any]:
    if review_json is None:
        raise ConfigError("publish requires the review.json artifact; "
                          "missing semantic review cannot be treated as acceptance")
    review_path = Path(review_json).expanduser().resolve()
    if not review_path.is_file():
        raise ConfigError(f"review artifact not found: {review_path}")
    review = json.loads(review_path.read_text(encoding="utf-8"))
    if not (review.get("status") == "reviewed" and review.get("accepted") is True):
        raise ConfigError(f"review is not accepted: status={review.get('status')!r}; "
                          "publish is blocked until semantic review is valid")
    xml = Path(xml).expanduser().resolve()
    edl_path = xml.parent / "edl.json"
    transcript_path = xml.parent / "transcript.json"
    sidecar_path = xml.parent / "xml-build.json"
    if not edl_path.is_file() or not transcript_path.is_file() or not sidecar_path.is_file():
        raise ConfigError("publish requires edl.json, transcript.json and xml-build.json next to the XML")
    edl = json.loads(edl_path.read_text(encoding="utf-8"))
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    technical = technical_checks(edl, transcript)
    blockers = [f for f in technical["findings"] if f.get("severity") == "blocker"]
    if blockers:
        raise ConfigError("publish blocked: current technical review has a blocker: "
                          f"{blockers[0].get('id')} {blockers[0].get('problem')}")
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    bindings = review.get("bindings")
    if not isinstance(bindings, dict):
        raise ConfigError("review has no EDL/transcript/config bindings; a detached review cannot authorize publish")
    if review.get("project_id") != edl.get("project_id") or bindings.get("project_id") != edl.get("project_id"):
        raise ConfigError("review belongs to a different project")
    core = {k: v for k, v in edl.items() if k != "mic_mix"}
    core_sha = __import__("hashlib").sha256(
        json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if bindings.get("edl_sha256") != core_sha:
        raise ConfigError("review is stale: reviewed EDL core does not match the current EDL core")
    if bindings.get("transcript_sha256") != (sha256_file(transcript_path) if transcript_path.is_file() else None):
        raise ConfigError("review is stale: reviewed transcript does not match the current transcript")
    if bindings.get("config_digest") != edl.get("config_digest"):
        raise ConfigError("review is stale: reviewed config does not match the current EDL config")
    if sidecar.get("edl_sha256") != sha256_file(edl_path):
        raise ConfigError("XML sidecar is not bound to the current EDL")
    if sidecar.get("xml_sha256") != sha256_file(xml):
        raise ConfigError("XML sidecar is not bound to the current XML")
    expected = Path(expected_project).expanduser().resolve()
    working = Path(working_project).expanduser().resolve()
    job = Path(job_dir).expanduser().resolve()
    if not xml.is_file():
        raise ConfigError(f"XML not found: {xml}")
    if not expected.is_file():
        raise ConfigError(f"expected Premiere project not found: {expected}")
    try:
        from engine.premiere_roundtrip import PremiereRoundTrip
    except Exception as exc:
        raise ConfigError("Premiere round-trip modules are unavailable") from exc
    result = PremiereRoundTrip().publish(xml, sequence_name, expected, working, job)
    return result
