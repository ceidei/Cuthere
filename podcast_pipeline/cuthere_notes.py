"""Read-only adapter from existing Cut Here notes into a podcast review run.

The recorder remains the single recording listener. This module only reads a
saved note (and its hashes), preserves the note ID and writes a podcast-side
reference; it never starts a recorder or edits the note.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import ConfigError, output_dir
from .state import atomic_json, sha256_file


def import_note(config: dict[str, Any], note_path: str | Path) -> dict[str, Any]:
    path = Path(note_path).expanduser().resolve()
    if not path.is_file():
        raise ConfigError(f"note not found: {path}")
    note = json.loads(path.read_text(encoding="utf-8-sig"))
    note_id = note.get("note_id") or note.get("id")
    if not note_id:
        raise ConfigError("note has no note_id")
    audio = note.get("audio") or {}
    transcript = note.get("transcript") or {}
    reference = {
        "schema_version": "podcast-cuthere-note/1.0",
        "note_id": str(note_id),
        "note_path": str(path),
        "note_sha256": sha256_file(path),
        "audio_sha256": audio.get("sha256"),
        "audio_duration_seconds": audio.get("duration_seconds"),
        "transcript_text": transcript.get("text"),
        "transcript_state": transcript.get("state"),
        "location": note.get("location"),
        "source": "cuthere-review-note",
        "read_only": True,
    }
    out = output_dir(config)
    out.mkdir(parents=True, exist_ok=True)
    atomic_json(out / "cuthere-notes.json", reference)
    return reference
