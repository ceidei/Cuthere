"""Validated podcast project configuration and stable paths.

No provider credentials are accepted here. A model path must point to a local
model; a missing model is a clear error unless the caller explicitly enables
download elsewhere.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "podcast-project/1.0"


class ConfigError(ValueError):
    pass


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _required(obj: dict[str, Any], name: str, kind: type, where: str) -> Any:
    if name not in obj:
        raise ConfigError(f"{where}.{name} is required")
    value = obj[name]
    if not isinstance(value, kind) or (kind is str and not value.strip()):
        raise ConfigError(f"{where}.{name} has the wrong type")
    return value


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{where} must be a number")
    return float(value)


def _validate_mic_turns(raw: dict[str, Any], mics: list[dict[str, Any]]) -> None:
    turns = raw.get("mic_turns", [])
    if not isinstance(turns, list):
        raise ConfigError("mic_turns must be a list")
    known = {mic["id"] for mic in mics}
    previous_end = 0.0
    for index, turn in enumerate(turns):
        where = f"mic_turns[{index}]"
        if not isinstance(turn, dict):
            raise ConfigError(f"{where} must be an object")
        mic = _required(turn, "mic", str, where)
        start = _number(turn.get("start"), f"{where}.start")
        end = _number(turn.get("end"), f"{where}.end")
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= previous_end <= start < end):
            raise ConfigError(f"{where} needs finite, sorted, non-overlapping source/master times")
        peers = turn.get("overlap_mics", [])
        if (mic not in known or not isinstance(peers, list)
                or any(not isinstance(peer, str) or peer not in known or peer == mic for peer in peers)
                or len(set(peers)) != len(peers)):
            raise ConfigError(f"{where} must use known microphones and distinct overlap_mics")
        previous_end = end


def load_config(path: str | Path) -> dict[str, Any]:
    """Load and validate a project config. Paths stay relative to the config."""
    config_path = Path(path).expanduser().resolve()
    if not config_path.is_file():
        raise ConfigError(f"config not found: {config_path}")
    raw = json.loads(config_path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ConfigError("config root must be an object")
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise ConfigError(f"schema_version must be {SCHEMA_VERSION}")
    project = _required(raw, "project", dict, "config")
    _required(project, "id", str, "project")
    if project.get("fps") != 25:
        raise ConfigError("only 25 fps is supported in this release")
    _required(project, "sequence_name", str, "project")
    cameras = _required(raw, "cameras", list, "config")
    if not cameras:
        raise ConfigError("at least one camera is required")
    if len(cameras) > 1:
        raise ConfigError("only one logical camera angle is supported in this release; "
                          "use parts for a split recording, and do not silently ignore extra angles")
    mics = _required(raw, "mics", list, "config")
    if not 1 <= len(mics) <= 3:
        raise ConfigError("one to three microphones are supported")
    seen: set[str] = set()
    for index, item in enumerate(cameras):
        if not isinstance(item, dict):
            raise ConfigError(f"cameras[{index}] must be an object")
        _required(item, "id", str, f"cameras[{index}]")
        if "path" not in item and not item.get("parts"):
            raise ConfigError(f"cameras[{index}] requires path or parts")
        if item["id"] in seen:
            raise ConfigError(f"duplicate source id: {item['id']}")
        seen.add(item["id"])
    for index, item in enumerate(mics):
        if not isinstance(item, dict):
            raise ConfigError(f"mics[{index}] must be an object")
        _required(item, "id", str, f"mics[{index}]")
        if "path" not in item and not item.get("parts"):
            raise ConfigError(f"mics[{index}] requires path or parts")
        role = _required(item, "role", str, f"mics[{index}]")
        if role not in {"A", "B", "C", "mixed"}:
            raise ConfigError(f"mics[{index}].role must be A, B, C or mixed")
        if item["id"] in seen:
            raise ConfigError(f"duplicate source id: {item['id']}")
        seen.add(item["id"])
    if len(mics) == 3 and {item["role"] for item in mics} != {"A", "B", "C"}:
        raise ConfigError("three independent microphones must use roles A, B and C")
    _validate_mic_turns(raw, mics)
    output = _required(raw, "output", dict, "config")
    _required(output, "dir", str, "output")
    transcript = raw.get("transcript", {})
    if not isinstance(transcript, dict):
        raise ConfigError("transcript must be an object")
    provider = transcript.get("provider", "faster_whisper")
    if provider not in {"faster_whisper", "precomputed"}:
        raise ConfigError("unsupported transcript provider")
    if provider == "faster_whisper" and not transcript.get("model_path"):
        raise ConfigError("transcript.model_path is required for local faster_whisper")
    review = raw.get("review", {})
    if not isinstance(review, dict):
        raise ConfigError("review must be an object")
    agent = review.get("agent", {"kind": "none"})
    if not isinstance(agent, dict) or agent.get("kind") not in {"command", "none"}:
        raise ConfigError("review.agent.kind must be command or none")
    if agent.get("kind") == "command" and not agent.get("command"):
        raise ConfigError("review.agent.command is required for command agents")
    # Keep the raw shape stable, but normalize defaults.
    raw.setdefault("sync", {})
    raw.setdefault("transcript", {})
    raw.setdefault("review", {})
    raw.setdefault("output", {})
    raw["sync"].setdefault("max_offset_seconds", 180.0)
    raw["sync"].setdefault("drift_window_seconds", 60.0)
    raw["sync"].setdefault("min_confidence", 0.35)
    raw["output"].setdefault("sequence_name", project["sequence_name"])
    raw["output"].setdefault("keep_source_files", True)
    raw["_config_path"] = str(config_path)
    raw["_config_dir"] = str(config_path.parent)
    raw["_config_sha256"] = _sha256(config_path)
    return raw


def resolve_path(config: dict[str, Any], value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(config["_config_dir"]) / path
    return path.resolve()


def source_paths(config: dict[str, Any]) -> dict[str, Path]:
    result: dict[str, Path] = {}
    for camera in config["cameras"]:
        result[camera["id"]] = resolve_path(config, camera["path"])
    for mic in config["mics"]:
        result[mic["id"]] = resolve_path(config, mic["path"])
    return result


def output_dir(config: dict[str, Any]) -> Path:
    return resolve_path(config, config["output"]["dir"])


def config_digest(config: dict[str, Any]) -> str:
    return str(config["_config_sha256"])
