from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from podcast_pipeline.pipeline import run
from test_podcast_pipeline import make_sources


class ReuseContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.cfg = make_sources(self.base)
        self.cfg_path = self.base / "project.json"
        self.cfg_path.write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")

    def _next(self, name: str, **changes) -> Path:
        cfg = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        cfg["output"]["dir"] = name
        for key, value in changes.items():
            cfg[key] = value
        path = self.base / f"{name}.json"
        path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        return path

    def test_changed_precomputed_transcript_is_used(self):
        run(self.cfg_path)
        ta = self.base / "ta.json"
        data = json.loads(ta.read_text(encoding="utf-8"))
        marker = "UPDATED_FACT_MUST_WIN"
        data["segments"][0]["text"] = marker
        ta.write_text(json.dumps(data), encoding="utf-8")
        result = run(self._next("output-new"), reuse_from=self.base / "output")
        transcript = json.loads((self.base / "output-new/transcript.json").read_text(encoding="utf-8"))
        self.assertTrue(any(s["text"] == marker for s in transcript["segments"]))
        self.assertEqual(result["stages"]["transcript"]["status"], "completed")

    def test_anchor_change_invalidates_inventory_and_sync(self):
        run(self.cfg_path)
        cfg = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        cfg["mics"][0]["offset_seconds"] = 0.75
        cfg["output"]["dir"] = "output-anchor"
        path = self.base / "anchor.json"
        path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        result = run(path, reuse_from=self.base / "output")
        sync = json.loads((self.base / "output-anchor/sync.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(sync["sources"]["mic-a"]["offset_seconds"], 0.75, places=3)
        self.assertEqual(result["stages"]["inventory"]["status"], "completed")
        self.assertEqual(result["stages"]["sync"]["status"], "completed")

    def test_output_only_change_reuses_inventory(self):
        run(self.cfg_path)
        result = run(self._next("output-only"), reuse_from=self.base / "output")
        self.assertEqual(result["stages"]["inventory"]["status"], "cached")
        self.assertEqual(result["stages"]["sync"]["status"], "cached")

    def test_different_media_is_not_imported(self):
        run(self.cfg_path)
        (self.base / "mic-a.wav").write_bytes((self.base / "mic-a.wav").read_bytes() + b"\x00\x00")
        result = run(self._next("output-media"), reuse_from=self.base / "output")
        self.assertEqual(result["stages"]["inventory"]["status"], "completed")


if __name__ == "__main__":
    unittest.main()
