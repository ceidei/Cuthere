from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from podcast_pipeline.config import ConfigError, load_config
from podcast_pipeline.host_preview import live_preview
from podcast_pipeline.pipeline import run
from podcast_pipeline.review import build_review
from test_podcast_pipeline import make_sources


class FakeInfo:
    success = True
    error = None


class FakeBridge:
    def __init__(self, path: Path):
        self.path = path
        self.calls = 0

    def get_project_info(self):
        info = FakeInfo()
        info.data = {"path": str(self.path), "bridge_version": "1.1.0"}
        self.calls += 1
        return info


class LivePreviewNormalFlowTests(unittest.TestCase):
    def test_normal_build_review_reaches_transaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            cfg["review"] = {"agent": {"kind": "none"}, "require_agent": False}
            config = base / "project.json"
            config.write_text(json.dumps(cfg), encoding="utf-8")
            run(config)
            loaded = load_config(config)
            out = base / "output"
            edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
            transcript = json.loads((out / "transcript.json").read_text(encoding="utf-8"))
            review = build_review(loaded, edl, transcript, out)
            (out / "review.json").write_text(json.dumps(review), encoding="utf-8")
            expected = base / "source.prproj"
            expected.write_text("project", encoding="utf-8")
            bridge = FakeBridge(expected)
            with patch("podcast_pipeline.host_preview.PremiereRoundTrip.publish",
                       return_value={"status": "PREVIEWED"}) as publish:
                result = live_preview(config, expected_project=expected,
                                      working_project=base / "working.prproj",
                                      job=base / "job", bridge=bridge)
            self.assertEqual(result["status"], "PREVIEWED")
            self.assertEqual(bridge.calls, 1)
            publish.assert_called_once()

    def test_corrupt_verify_never_reaches_bridge(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            config = base / "project.json"
            config.write_text(json.dumps(cfg), encoding="utf-8")
            run(config)
            (base / "output" / "roughcut.xml").write_text("<broken>", encoding="utf-8")
            bridge = FakeBridge(base / "source.prproj")
            with patch("podcast_pipeline.host_preview.PremiereRoundTrip.publish") as publish:
                with self.assertRaises(ConfigError):
                    live_preview(config, expected_project=base / "source.prproj",
                                 working_project=base / "working.prproj",
                                 job=base / "job", bridge=bridge)
            self.assertEqual(bridge.calls, 0)
            publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
