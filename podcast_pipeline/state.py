"""Small, crash-safe stage state and cache for the podcast pipeline.

The state file is a convenience index, never the source of truth for media.
Every stage writes its own JSON artifact and records its input digest; changing
an input hash invalidates only that stage and its downstream stages.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any


PIPELINE_VERSION = "podcast-r2-20261101"


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def digest_json(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8-sig"))


class PipelineState:
    def __init__(self, work_dir: Path):
        self.work_dir = work_dir.resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.work_dir / "pipeline-state.json"
        self.state = read_json(self.path, None) or {
            "schema_version": "podcast-state/1.0",
            "job_id": uuid.uuid4().hex,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "stages": {},
        }
        self._save()

    def _save(self) -> None:
        self.state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        atomic_json(self.path, self.state)

    def stage(self, name: str) -> dict[str, Any]:
        return self.state.setdefault("stages", {}).setdefault(name, {})

    def reusable(self, name: str, input_digest: str, artifact: Path) -> bool:
        item = self.stage(name)
        if item.get("input_digest") != input_digest or item.get("status") != "completed" or not artifact.is_file():
            return False
        recorded = item.get("artifact_sha256")
        return bool(recorded) and sha256_file(artifact) == recorded

    def begin(self, name: str, input_digest: str) -> str:
        operation_id = uuid.uuid4().hex
        item = self.stage(name)
        item.update({"status": "running", "input_digest": input_digest,
                     "operation_id": operation_id, "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
        item.pop("error", None)
        self._save()
        return operation_id

    def complete(self, name: str, artifact: Path, *, detail: dict[str, Any] | None = None) -> None:
        item = self.stage(name)
        item.update({"status": "completed", "artifact": str(artifact),
                     "artifact_sha256": sha256_file(artifact) if artifact.is_file() else None,
                     "completed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
        if detail:
            item["detail"] = detail
        self._save()

    def fail(self, name: str, error: str) -> None:
        item = self.stage(name)
        item.update({"status": "failed", "error": error,
                     "failed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
        self._save()

    def invalidate_downstream(self, names: list[str]) -> None:
        for name in names:
            item = self.stage(name)
            if item:
                item["status"] = "stale"
        self._save()
