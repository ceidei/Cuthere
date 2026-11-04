"""Bounded helper-side shortcut learning.

The CEP webview cannot reliably receive keyboard events on every macOS host.
This module consumes normalized key edges from the existing Quartz backend (no
second keyboard hook) and produces a minimal shortcut candidate. It never
records text, runs only while explicitly started, and expires/clears itself.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from . import shortcut

FLAG_MASKS = {"Control": 0x00040000, "Alt": 0x00080000,
              "Shift": 0x00020000, "Meta": 0x00100000}
ORDER = {"Control": 0, "Alt": 1, "Shift": 2, "Meta": 3}
SYMBOLS = {"Control": "⌃", "Alt": "⌥", "Shift": "⇧", "Meta": "⌘"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _base(name: str) -> str:
    if name.startswith("Left"):
        return name[4:]
    if name.startswith("Right"):
        return name[5:]
    return name


class ShortcutLearning:
    """One bounded, session-scoped candidate collector."""

    def __init__(self, capture_id: str, *, platform: str = "darwin",
                 timeout: float = 30.0, now: float | None = None):
        self.capture_id = capture_id
        self.platform = shortcut.normalize_platform(platform)
        self.timeout = max(5.0, min(float(timeout), 120.0))
        self.started_monotonic = time.monotonic() if now is None else float(now)
        self.pressed: set[str] = set()
        self.solo_modifier: str | None = None
        self.multiple = False
        self.main_key: str | None = None
        self.partial = ""
        self.candidate: dict[str, Any] | None = None
        self.error = ""
        self.state = "capturing"
        self.updated_at = _now_iso()

    def _expired(self, now: float) -> bool:
        return now - self.started_monotonic > self.timeout

    def _partial_display(self) -> str:
        if not self.pressed:
            return ""
        bases = []
        for name in self.pressed:
            base = _base(name)
            if base not in bases:
                bases.append(base)
        bases.sort(key=lambda item: ORDER.get(item, 99))
        if self.platform == "darwin":
            return "".join(SYMBOLS.get(item, "") for item in bases) + " + …"
        return "+".join({"Control": "Ctrl", "Alt": "Alt", "Shift": "Shift", "Meta": "Win"}.get(item, item)
                        for item in bases) + "+…"

    def _set_partial(self) -> None:
        self.partial = "" if self.main_key else self._partial_display()

    def _build(self, key: str) -> bool:
        bases = []
        for name in self.pressed:
            base = _base(name)
            if base not in bases:
                bases.append(base)
        bases.sort(key=lambda item: ORDER.get(item, 99))
        text = "+".join(bases + [key])
        try:
            parsed = shortcut.parse(text, platform=self.platform)
        except shortcut.ShortcutError as exc:
            self.error = str(exc)
            self.partial = ""
            return False
        self.candidate = {"binding": parsed.canonical, "display": parsed.display(self.platform),
                          "complete": True}
        self.main_key = key
        self.partial = ""
        self.error = ""
        self.state = "complete"
        self.updated_at = _now_iso()
        return True

    def feed(self, event: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
        now = time.monotonic() if now is None else float(now)
        if self.state not in {"capturing"}:
            return self.snapshot(now=now)
        if self._expired(now):
            self.state = "expired"
            self.partial = ""
            self.updated_at = _now_iso()
            return self.snapshot(now=now)
        kind = event.get("kind")
        if kind == "flags":
            name = event.get("name")
            if not name or name not in {"LeftControl", "RightControl", "LeftAlt", "RightAlt",
                                        "LeftShift", "RightShift", "LeftMeta", "RightMeta"}:
                return self.snapshot(now=now)
            base = _base(name)
            down = bool(int(event.get("flags") or 0) & FLAG_MASKS.get(base, 0))
            if down:
                if self.pressed:
                    self.multiple = True
                self.pressed.add(name)
                self.solo_modifier = None
            else:
                if len(self.pressed) == 1 and name in self.pressed and not self.multiple:
                    self.solo_modifier = name
                self.pressed.discard(name)
                if (not self.pressed and not self.main_key and self.solo_modifier
                        and not self.multiple):
                    try:
                        parsed = shortcut.parse(self.solo_modifier, platform=self.platform)
                    except shortcut.ShortcutError as exc:
                        self.error = str(exc)
                    else:
                        self.candidate = {"binding": parsed.canonical,
                                          "display": parsed.display(self.platform), "complete": True}
                        self.main_key = parsed.canonical
                        self.state = "complete"
                        self.error = ""
            self._set_partial()
            self.updated_at = _now_iso()
            return self.snapshot(now=now)
        if kind == "key":
            name = event.get("name")
            down = bool(event.get("down"))
            if name == "Escape" and down:
                self.state = "cancelled"
                self.partial = ""
                self.updated_at = _now_iso()
                return self.snapshot(now=now)
            if down and name and self.main_key is None:
                if self._build(str(name)):
                    return self.snapshot(now=now)
            return self.snapshot(now=now)
        return self.snapshot(now=now)

    def cancel(self) -> dict[str, Any]:
        self.state = "cancelled"
        self.partial = ""
        self.updated_at = _now_iso()
        return self.snapshot()

    def expire(self) -> dict[str, Any]:
        self.state = "expired"
        self.partial = ""
        self.updated_at = _now_iso()
        return self.snapshot()

    def snapshot(self, *, now: float | None = None) -> dict[str, Any]:
        now = time.monotonic() if now is None else float(now)
        if self.state == "capturing" and self._expired(now):
            self.state = "expired"
            self.partial = ""
            self.updated_at = _now_iso()
        return {
            "schema_version": "1.0",
            "capture_id": self.capture_id,
            "state": self.state,
            "candidate": dict(self.candidate) if self.candidate else None,
            "partial": self.partial,
            "modifiers": sorted(self.pressed),
            "error": self.error,
            "started_at": self.started_monotonic,
            "expires_at": self.started_monotonic + self.timeout,
            "updated_at": self.updated_at,
        }
