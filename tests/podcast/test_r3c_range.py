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

from podcast_pipeline.config import load_config
from podcast_pipeline.opinions import ingest_note, resolve_note, dry_run, apply
from podcast_pipeline.pipeline import run
from services.review_capture.timebase import TICKS_PER_SECOND
from test_podcast_pipeline import make_sources


def note(path: Path, start_s: float, end_s: float) -> None:
    tb = TICKS_PER_SECOND
    value = {"schema_version": "1.0", "note_id": "range-note", "revision_id": "r1", "mode": "range",
             "location": {"endpoints": {"start": {"ticks": str(int(start_s * tb)), "timebase": "10160640000"},
                                        "end": {"ticks": str(int(end_s * tb)), "timebase": "10160640000"}}},
             "project": {"host_id": "p"}, "sequence": {"host_id": "s", "frame_rate": {"numerator": 25, "denominator": 1}},
             "transcript": {"state": "transcribed", "revision": 1, "text": "删掉这段",
                            "segments": [{"start": 0, "end": 3, "text": "删掉这段"}]}}
    path.write_text(json.dumps(value), encoding="utf-8")


class RangeDeleteTests(unittest.TestCase):
    def test_exact_one_second_range_inside_long_segment(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            config = base / "project.json"
            config.write_text(json.dumps(cfg), encoding="utf-8")
            run(config)
            baseline = json.loads((base / "output" / "edl.json").read_text(encoding="utf-8"))
            note_path = base / "range.json"
            note(note_path, 0.2, 1.2)
            loaded = ingest_note(note_path, expected_fps=25)
            resolution = resolve_note(load_config(config), loaded)
            self.assertEqual(resolution["status"], "resolved")
            self.assertEqual(resolution["operations"][0]["action"], "remove_range")
            dry = dry_run(load_config(config), resolution)
            child = base / "child"
            result = apply(config, dry, child_dir=child)
            self.assertEqual(result["status"], "applied")
            child_edl = json.loads((child / "edl.json").read_text(encoding="utf-8"))
            self.assertLess(child_edl["duration_frames"], baseline["duration_frames"])
            removed = baseline["duration_frames"] - child_edl["duration_frames"]
            self.assertGreaterEqual(removed, 10)
            self.assertLessEqual(removed, 26)


if __name__ == "__main__":
    unittest.main()
