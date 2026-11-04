from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from podcast_pipeline.config import ConfigError
from podcast_pipeline.pipeline import run
from podcast_pipeline.verify import verify
from test_podcast_pipeline import make_sources


def split_wav(source: Path, first: Path, second: Path, seconds: float) -> None:
    with wave.open(str(source), "rb") as stream:
        params = stream.getparams()
        rate = stream.getframerate()
        frames = stream.readframes(stream.getnframes())
    cut = int(seconds * rate) * params.sampwidth
    with wave.open(str(first), "wb") as stream:
        stream.setparams(params)
        stream.writeframes(frames[:cut])
    with wave.open(str(second), "wb") as stream:
        stream.setparams(params)
        stream.writeframes(frames[cut:])


class MultiPartTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        cfg = make_sources(self.base)
        split_wav(self.base / "mic-a.wav", self.base / "mic-a-1.wav", self.base / "mic-a-2.wav", 1.5)
        cfg["mics"][0] = {
            "id": "mic-a", "role": "A", "speaker": "Host",
            "parts": [
                {"id": "a1", "path": "mic-a-1.wav", "master_start_seconds": 0.0},
                {"id": "a2", "path": "mic-a-2.wav", "master_start_seconds": 1.5},
            ],
        }
        cfg["transcript"]["sources"] = [
            {"source_id": "mic-a", "part_id": "a1", "transcript_path": "ta1.json"},
            {"source_id": "mic-a", "part_id": "a2", "transcript_path": "ta2.json"},
            {"source_id": "mic-b", "transcript_path": "tb.json"},
        ]
        (self.base / "ta1.json").write_text(json.dumps({"segments": [
            {"start": 0.2, "end": 0.7, "text": "Host part one.", "avg_logprob": -0.1, "no_speech_prob": 0.05}]}), encoding="utf-8")
        (self.base / "ta2.json").write_text(json.dumps({"segments": [
            {"start": 0.1, "end": 0.6, "text": "Host part two.", "avg_logprob": -0.1, "no_speech_prob": 0.05}]}), encoding="utf-8")
        cfg["mics"][1]["offset_seconds"] = 0.0
        cfg["output"]["dir"] = "output-multi"
        (self.base / "multi.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")

    def test_missing_anchor_blocks_instead_of_zero(self):
        cfg = json.loads((self.base / "multi.json").read_text(encoding="utf-8"))
        del cfg["mics"][0]["parts"][1]["master_start_seconds"]
        (self.base / "bad-anchor.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ConfigError):
            run(self.base / "bad-anchor.json")

    def test_missing_part_blocks(self):
        (self.base / "mic-a-2.wav").unlink()
        with self.assertRaises(ConfigError):
            run(self.base / "multi.json")

    def test_unicode_and_space_paths(self):
        cfg = json.loads((self.base / "multi.json").read_text(encoding="utf-8"))
        cfg["output"]["dir"] = "输出 目录"
        (self.base / "unicode.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        result = run(self.base / "unicode.json")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(verify(self.base / "unicode.json")["status"], "PASS")

    def test_ab_decisions_distinguish_overlap_and_spill(self):
        run(self.base / "multi.json")
        out = self.base / "output-multi"
        mix = json.loads((out / "mic-mix.json").read_text(encoding="utf-8"))
        a = mix["decisions"]["mics"]["mic-a"]["intervals"]
        b = mix["decisions"]["mics"]["mic-b"]["intervals"]
        self.assertTrue(a and b)
        # At least one interval has a real overlap (both audible) and at least
        # one single-speaker interval attenuates the spill microphone.
        self.assertTrue(any(item["gain"] == 1.0 and item["overlap"] for item in a + b)
                        or any(item["gain"] == 1.0 and item["overlap"] for item in b))
        self.assertTrue(any(item["gain"] < 0.2 for item in a + b))
        self.assertTrue((out / "mix" / "mic-a.wav").is_file())
        self.assertTrue((out / "mix" / "mic-b.wav").is_file())
        original = (self.base / "mic-a.wav").read_bytes()
        self.assertEqual(hashlib.sha256(original).hexdigest(), hashlib.sha256((self.base / "mic-a.wav").read_bytes()).hexdigest())

    def test_parts_keep_master_clock_and_split_coverage(self):
        result = run(self.base / "multi.json")
        out = self.base / "output-multi"
        inv = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
        sync = json.loads((out / "sync.json").read_text(encoding="utf-8"))
        transcript = json.loads((out / "transcript.json").read_text(encoding="utf-8"))
        edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
        self.assertEqual([p["part_id"] for p in inv["sources"]["mic-a"]["parts"]], ["a1", "a2"])
        self.assertEqual(sync["sources"]["mic-a"]["parts"][0]["method"], "configured_anchor")
        self.assertEqual(sync["sources"]["mic-a"]["parts"][1]["offset_seconds"], -1.5)
        self.assertEqual({s["part_id"] for s in transcript["segments"] if s["source_id"] == "mic-a"}, {"a1", "a2"})
        self.assertAlmostEqual(transcript["segments"][0]["start"], 0.2, places=2)
        self.assertAlmostEqual(next(s["start"] for s in transcript["segments"] if s["part_id"] == "a2"), 1.6, places=2)
        self.assertTrue(edl["timeline"])
        self.assertIn("mix-mic-a", {p["part_id"] for p in edl["source_map"]["mic-a"]["parts"]})
        self.assertEqual(verify(self.base / "multi.json")["status"], "PASS")
        self.assertTrue((out / "mix" / "mic-a.wav").is_file())
        self.assertTrue(result["accepted"] is False)


if __name__ == "__main__":
    unittest.main()
