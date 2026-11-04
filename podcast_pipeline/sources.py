"""Logical podcast sources and their physical parts.

A logical camera/microphone stream may be split into physical files. Each part
has an explicit transform:

    source_time = source_anchor_seconds + rate * (master_time - master_anchor_seconds)

or the shorthand ``master_start_seconds`` meaning source_anchor=0,
master_anchor=master_start, rate=1. Filename order is never treated as an anchor.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .config import ConfigError, resolve_path


@dataclass(frozen=True)
class Part:
    logical_id: str
    part_id: str
    path: Path
    role: str | None
    source_anchor_seconds: float
    master_anchor_seconds: float
    rate: float
    explicit_anchor: bool

    def source_to_master(self, source_time: float) -> float:
        return self.master_anchor_seconds + (source_time - self.source_anchor_seconds) / self.rate

    def master_to_source(self, master_time: float) -> float:
        return self.source_anchor_seconds + self.rate * (master_time - self.master_anchor_seconds)


def _part_values(config: dict[str, Any], item: dict[str, Any], index: int,
                 has_explicit_parts: bool) -> Part:
    logical_id = item["id"]
    if has_explicit_parts:
        part_id = str(item.get("id", "") or f"{logical_id}-part-{index + 1}")
        path_value = item.get("path")
        if not path_value:
            raise ConfigError(f"{logical_id} part {part_id} has no path")
    else:
        part_id = logical_id
        path_value = item.get("path")
    source_anchor = float(item.get("source_anchor_seconds", 0.0))
    if "master_start_seconds" in item:
        master_anchor = float(item["master_start_seconds"])
    elif "master_anchor_seconds" in item:
        master_anchor = float(item["master_anchor_seconds"])
    elif "offset_seconds" in item:
        # Existing shorthand: master = source - offset, so source 0 is at
        # master -offset.
        master_anchor = -float(item["offset_seconds"])
    else:
        if has_explicit_parts:
            raise ConfigError(
                f"{logical_id} part {part_id} has no master anchor; provide "
                "master_start_seconds or master_anchor_seconds (do not infer from filename)")
        master_anchor = 0.0
    rate = float(item.get("rate", 1.0))
    if rate <= 0:
        raise ConfigError(f"{logical_id} part {part_id} rate must be positive")
    explicit = any(name in item for name in
                   ("master_start_seconds", "master_anchor_seconds", "offset_seconds"))
    return Part(logical_id=logical_id, part_id=part_id,
                path=resolve_path(config, str(path_value)),
                role=item.get("role"), source_anchor_seconds=source_anchor,
                master_anchor_seconds=master_anchor, rate=rate,
                explicit_anchor=explicit)


def iter_logical_sources(config: dict[str, Any]) -> Iterable[dict[str, Any]]:
    for item in config.get("cameras", []):
        yield {**item, "kind": "camera"}
    for item in config.get("mics", []):
        yield {**item, "kind": "mic"}


def parts_for(config: dict[str, Any], item: dict[str, Any]) -> list[Part]:
    explicit = item.get("parts")
    if explicit:
        if not isinstance(explicit, list):
            raise ConfigError(f"{item['id']} parts must be a list")
        return [_part_values(config, part, index, True) for index, part in enumerate(explicit)]
    if not item.get("path"):
        raise ConfigError(f"{item['id']} has neither path nor parts")
    return [_part_values(config, item, 0, False)]


def all_parts(config: dict[str, Any]) -> dict[str, Part]:
    result: dict[str, Part] = {}
    for item in iter_logical_sources(config):
        for part in parts_for(config, item):
            if part.part_id in result:
                raise ConfigError(f"duplicate physical part id: {part.part_id}")
            result[part.part_id] = part
    return result


def physical_paths(config: dict[str, Any]) -> dict[str, Path]:
    return {part_id: part.path for part_id, part in all_parts(config).items()}


def logical_part_ids(config: dict[str, Any], logical_id: str) -> list[str]:
    for item in iter_logical_sources(config):
        if item["id"] == logical_id:
            return [part.part_id for part in parts_for(config, item)]
    raise ConfigError(f"unknown logical source: {logical_id}")
