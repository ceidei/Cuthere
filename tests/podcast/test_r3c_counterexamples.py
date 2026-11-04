from __future__ import annotations

import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from podcast_pipeline.mic_mix import _audio_evidence, _EVIDENCE_CACHE, build_decisions

RATE = 16000


def write_wav(path: Path, data: np.ndarray) -> None:
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(RATE)
        stream.writeframes((np.clip(data, -1, 1) * 32767).astype("<i2").tobytes())


def part(path: Path, part_id: str) -> dict:
    return {"part_id": part_id, "path": str(path), "audio_path": str(path),
            "master_anchor_seconds": 0, "source_anchor_seconds": 0,
            "master_start_seconds": 0, "master_end_seconds": 4,
            "duration_seconds": 4, "rate": 1}


class R3CCounterexampleTests(unittest.TestCase):
    def setUp(self):
        _EVIDENCE_CACHE.clear()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.rng = np.random.default_rng(11)
        self.a = self.rng.normal(0, 0.12, RATE * 4).astype(np.float32)
        write_wav(self.base / "a1.wav", self.a)
        write_wav(self.base / "a2.wav", self.rng.normal(0, 0.12, RATE * 4).astype(np.float32))
        self.inv1 = {"sources": {"mic-a": {"parts": [part(self.base / "a1.wav", "a1")]},
                                  "mic-b": {"parts": []}}}
        self.inv2 = {"sources": {"mic-a": {"parts": [part(self.base / "a2.wav", "a2")]},
                                  "mic-b": {"parts": []}}}

    def _set_b(self, inv: dict, data: np.ndarray, name: str) -> None:
        write_wav(self.base / name, data)
        inv["sources"]["mic-b"]["parts"] = [part(self.base / name, name)]

    def test_cache_is_bound_to_physical_source_not_mic_id(self):
        self._set_b(self.inv1, np.roll(self.a, 128) * 0.3, "b1.wav")
        first = _audio_evidence(self.inv1, "mic-a", "mic-b", 1.0)
        self.assertEqual(first["state"], "same_voice_spill")
        # Different project files under the same logical mic IDs/times.
        other = self.rng.normal(0, 0.12, RATE * 4).astype(np.float32)
        self._set_b(self.inv2, other, "b2.wav")
        second = _audio_evidence(self.inv2, "mic-a", "mic-b", 1.0)
        # The second call must not reuse the first project's cached evidence.
        self.assertGreaterEqual(len(_EVIDENCE_CACHE), 2)
        self.assertNotEqual(first.get("peak_correlation"), second.get("peak_correlation"))

    def test_identical_text_does_not_override_measured_secondary_voice(self):
        rng = np.random.default_rng(12)
        second = rng.normal(0, 0.04, RATE * 4).astype(np.float32)
        self._set_b(self.inv1, (np.roll(self.a, 128) * 0.4 + second).astype(np.float32), "bq.wav")
        evidence = _audio_evidence(self.inv1, "mic-a", "mic-b", 1.0)
        self.assertEqual(evidence["state"], "possible_overlap_secondary_voice")
        edl = {
            "timeline": [{"start": 0, "end": 3, "source_start": 0, "source_end": 3,
                          "source_start_frame": 0, "source_end_frame": 75,
                          "start_frame": 0, "end_frame": 75}],
            "source_map": {"mic-a": {"kind": "mic"}, "mic-b": {"kind": "mic"}},
            "segments": [
                {"segment_id": "a", "source_id": "mic-a", "start": 0, "end": 2,
                 "selected": True, "text": "对"},
                {"segment_id": "b", "source_id": "mic-b", "start": 0, "end": 2,
                 "selected": True, "text": "对"}],
        }
        decisions = build_decisions(edl, {"segments": []}, 25, self.inv1)
        gains = [i["gain"] for mic in ("mic-a", "mic-b")
                 for i in decisions["mics"][mic]["intervals"]
                 if i["master_start"] < 1.0 < i["master_end"]]
        self.assertIn(1.0, gains)
        self.assertNotIn(0.08, gains)


if __name__ == "__main__":
    unittest.main()
