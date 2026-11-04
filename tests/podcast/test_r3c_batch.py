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
from podcast_pipeline.opinions import batch_dry_run, apply_batch, ingest_note, resolve_note, dry_run
from podcast_pipeline.pipeline import run
from services.review_capture.timebase import TICKS_PER_SECOND
from test_podcast_pipeline import make_sources


def note(path: Path, text: str, start: float, end: float, nid: str) -> None:
    a = lambda t: {"ticks": str(int(t * TICKS_PER_SECOND)), "timebase": "10160640000"}
    d = {"schema_version": "1.0", "note_id": nid, "revision_id": "1", "mode": "range",
         "project": {"host_id": "p"}, "sequence": {"host_id": "s", "frame_rate": {"numerator": 25, "denominator": 1}},
         "location": {"endpoints": {"start": a(start), "end": a(end)}},
         "transcript": {"state": "transcribed", "revision": 1, "text": text,
                        "segments": [{"start": start, "end": end, "text": text}]}}
    path.write_text(json.dumps(d), encoding="utf-8")


class BatchTests(unittest.TestCase):
    def test_two_disjoint_ranges_and_keep_same_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            config = base / "project.json"
            config.write_text(json.dumps(cfg), encoding="utf-8")
            run(config)
            cfg_obj = load_config(config)
            before = json.loads((base / "output/edl.json").read_text(encoding="utf-8"))["duration_frames"]
            runs = []
            for i, (text, s, e) in enumerate((("删掉", 0.2, 0.6), ("删掉", 1.2, 1.6), ("保留", 1.8, 1.9))):
                p = base / f"n{i}.json"
                note(p, text, s, e, f"n{i}")
                loaded = ingest_note(p)
                runs.append(dry_run(cfg_obj, resolve_note(cfg_obj, loaded)))
            batch = batch_dry_run(cfg_obj, runs)
            self.assertGreaterEqual(len(batch["range_groups"]), 1)
            result = apply_batch(config, batch, child_dir=base / "child")
            self.assertEqual(result["status"], "applied")
            after = json.loads((base / "child/edl.json").read_text(encoding="utf-8"))["duration_frames"]
            self.assertLess(after, before)
            replay = apply_batch(config, batch, child_dir=base / "child")
            self.assertEqual(replay["status"], "already_applied")


if __name__ == "__main__":
    unittest.main()
