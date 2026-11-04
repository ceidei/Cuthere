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
from podcast_pipeline.review_protocol import apply_decisions, import_review, prepare_review
from test_podcast_pipeline import make_sources


class ReviewProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.cfg = make_sources(self.base)
        self.cfg["output"]["dir"] = "output"
        self.config = self.base / "project.json"
        self.config.write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")
        run(self.config)
        self.out = self.base / "output"
        self.plan = prepare_review(self.config, max_segments=4, max_chars=2000)
        self.responses = self.base / "responses"
        self.responses.mkdir()
        for chunk in self.plan["chunks"]:
            payload = json.loads(Path(chunk["path"]).read_text(encoding="utf-8"))
            first = chunk["segment_ids"][0]
            response = {
                "schema_version": "podcast-review-response/2.0",
                "review_id": chunk["review_id"], "chunk_id": chunk["index"],
                "status": "reviewed",
                "findings": [{"id": f"f-{chunk['index']}", "severity": "low",
                              "problem": "check", "requiredFix": "confirm",
                              "segment_id": first}],
                "decisions": [{"segment_id": first, "action": "keep", "reason": "reviewed"}],
                "summary": "chunk reviewed",
            }
            (self.responses / f"response-{chunk['index']:03d}.json").write_text(
                json.dumps(response), encoding="utf-8")

    def test_complete_import_and_readable_decisions(self):
        result = import_review(self.config, self.responses)
        self.assertEqual(result["coverage"]["segments"], self.plan["segment_count"])
        self.assertTrue(result["coverage"]["complete"])
        self.assertFalse(result["accepted"])
        template = json.loads((self.out / "review-decisions-template.json").read_text(encoding="utf-8"))
        sid = next(iter(template["segments"]))
        template["segments"][sid]["action"] = "remove"
        template["segments"][sid]["reason"] = "test"
        path = self.base / "decisions.json"
        path.write_text(json.dumps(template), encoding="utf-8")
        applied = apply_decisions(self.config, path)
        self.assertEqual(applied["applied"], len(template["segments"]))
        self.assertTrue((self.out / "edl-decisions.json").is_file())
        run(self.config)
        edl = json.loads((self.out / "edl.json").read_text(encoding="utf-8"))
        self.assertTrue(any(not s.get("selected") for s in edl["segments"]))

    def test_stale_decisions_rejected(self):
        import_review(self.config, self.responses)
        template = json.loads((self.out / "review-decisions-template.json").read_text(encoding="utf-8"))
        template["bindings"]["edl_sha256"] = "0" * 64
        path = self.base / "stale.json"
        path.write_text(json.dumps(template), encoding="utf-8")
        with self.assertRaises(Exception):
            apply_decisions(self.config, path)

    def test_incomplete_chunks_rejected(self):
        files = sorted(self.responses.glob("response-*.json"))
        files[0].unlink()
        with self.assertRaises(Exception):
            import_review(self.config, self.responses)

    def test_finding_unknown_id_rejected(self):
        files = sorted(self.responses.glob("response-*.json"))
        data = json.loads(files[0].read_text(encoding="utf-8"))
        data["findings"][0]["segment_id"] = "seg-not-real"
        files[0].write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(Exception):
            import_review(self.config, self.responses)


if __name__ == "__main__":
    unittest.main()
