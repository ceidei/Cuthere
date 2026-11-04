from __future__ import annotations

import json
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
from podcast_pipeline.pipeline import run
from podcast_pipeline.review_protocol import import_review, prepare_review
from test_podcast_pipeline import make_sources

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
            "master_start_seconds": 0, "master_end_seconds": 3,
            "duration_seconds": 3, "rate": 1}


class LagEvidenceTests(unittest.TestCase):
    def setUp(self):
        _EVIDENCE_CACHE.clear()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        rng = np.random.default_rng(3)
        self.signal = rng.normal(0, 0.12, RATE * 3).astype(np.float32)
        write_wav(self.base / "a.wav", self.signal)
        self.inventory = {"sources": {"mic-a": {"parts": [part(self.base / "a.wav", "a")]},
                                      "mic-b": {"parts": []}}}

    def _b(self, data: np.ndarray) -> None:
        write_wav(self.base / "b.wav", data)
        self.inventory["sources"]["mic-b"]["parts"] = [part(self.base / "b.wav", "b")]

    def test_positive_and_negative_lag_same_voice(self):
        for delay in (128, -128):
            shifted = np.roll(self.signal, delay) * 0.3
            self._b(shifted)
            evidence = _audio_evidence(self.inventory, "mic-a", "mic-b", 1.0)
            self.assertEqual(evidence["state"], "same_voice_spill", evidence)
            self.assertGreater(abs(evidence["peak_correlation"]), 0.9)
            self.assertLess(abs(evidence["zero_lag_correlation"]), 0.5)

    def test_quiet_second_voice_is_not_called_same_voice(self):
        rng = np.random.default_rng(9)
        second = rng.normal(0, 0.02, RATE * 3).astype(np.float32)
        self._b((np.roll(self.signal, 96) * 0.4 + second).astype(np.float32))
        evidence = _audio_evidence(self.inventory, "mic-a", "mic-b", 1.0)
        self.assertEqual(evidence["state"], "possible_overlap_secondary_voice", evidence)

    def test_activity_uses_current_edl_decisions(self):
        edl = {"timeline": [{"start": 0, "end": 2, "source_start": 0, "source_end": 2,
                             "source_start_frame": 0, "source_end_frame": 50,
                             "start_frame": 0, "end_frame": 50}],
               "source_map": {"mic-a": {"kind": "mic"}, "mic-b": {"kind": "mic"}},
               "segments": [
                   {"segment_id": "a1", "source_id": "mic-a", "start": 0, "end": 1, "selected": True},
                   {"segment_id": "b1", "source_id": "mic-b", "start": 1, "end": 2, "selected": True}]}
        decisions = build_decisions(edl, {"segments": []}, 25)
        for mic in ("mic-a", "mic-b"):
            self.assertTrue(decisions["mics"][mic]["intervals"])


class StaleReviewImportTests(unittest.TestCase):
    def test_import_rejects_changed_edl(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            cfg["output"]["dir"] = "output"
            config = base / "project.json"
            config.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            run(config)
            out = base / "output"
            prepare_review(config, max_segments=20, max_chars=4000)
            responses = base / "responses"
            responses.mkdir()
            plan = json.loads((out / "review-plan.json").read_text(encoding="utf-8"))
            for chunk in plan["chunks"]:
                (responses / f"response-{chunk['index']:03d}.json").write_text(json.dumps({
                    "schema_version": "podcast-review-response/2.0",
                    "review_id": chunk["review_id"], "chunk_id": chunk["index"],
                    "status": "reviewed", "findings": [], "decisions": [], "summary": "x"}), encoding="utf-8")
            edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
            edl["duration_frames"] += 1
            (out / "edl.json").write_text(json.dumps(edl), encoding="utf-8")
            with self.assertRaises(Exception):
                import_review(config, responses)


if __name__ == "__main__":
    unittest.main()
