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

from podcast_pipeline.config import ConfigError, load_config
from podcast_pipeline.opinions import apply, dry_run, ingest_note, resolve_note
from podcast_pipeline.pipeline import run
from test_podcast_pipeline import make_sources


class NoOpReplayTests(unittest.TestCase):
    def test_keep_replay_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            config = base / "project.json"
            config.write_text(json.dumps(cfg), encoding="utf-8")
            run(config)
            loaded = load_config(config)
            note = base / "keep.json"
            note.write_text(json.dumps({
                "note_id": "keep-1", "revision_id": "1", "mode": "point",
                "project": {"host_id": "p"},
                "sequence": {"host_id": "s", "frame_rate": {"numerator": 25, "denominator": 1}},
                "location": {"point": {"ticks": "254016000000", "timebase": "10160640000"}},
                "transcript": {"state": "transcribed", "revision": 1, "text": "keep this sentence",
                               "segments": [{"start": 0, "end": 1, "text": "keep this sentence"}]}}),
                encoding="utf-8")
            dry = dry_run(loaded, resolve_note(loaded, ingest_note(note)))
            child = base / "child"
            self.assertEqual(apply(config, dry, child_dir=child)["status"], "no_op")
            self.assertEqual(apply(config, dry, child_dir=child)["status"], "already_applied")
            (child / "edl.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(ConfigError):
                apply(config, dry, child_dir=child)


if __name__ == "__main__":
    unittest.main()
