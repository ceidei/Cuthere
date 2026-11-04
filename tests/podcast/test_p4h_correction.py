from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from services.review_transcription import correct_transcript
from podcast_pipeline.opinions import ingest_note


class CorrectionApiTests(unittest.TestCase):
    def test_human_correction_becomes_effective_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "note.json"
            path.write_text(json.dumps({
                "schema_version": "1.0", "session_id": "00000000-0000-4000-8000-000000000001",
                "audio": {"path": "a.wav", "sha256": "0" * 64},
                "note_id": "generic-correction", "revision_id": "00000000-0000-4000-8000-000000000002", "mode": "point",
                "project": {"host_id": "p"}, "sequence": {"host_id": "s", "frame_rate": {"numerator": 25, "denominator": 1}},
                "location": {"point": {"ticks": "0", "timebase": "10160640000"}},
                "transcript": {"state": "transcribed", "revision": 1, "text": "删掉这句",
                               "edited_text": None, "quality": {"status": "insufficient"},
                               "segments": [{"start": 0, "end": 0.3, "text": "删掉这句"}], "revisions": []},
                "status": {"recording": "saved", "editing": "transcribed"}, "events": []}), encoding="utf-8")
            correct_transcript(path, "保留这句", expected_transcript_revision=1, editor="test")
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["transcript"]["edited_text"], "保留这句")
            self.assertEqual(saved["transcript"]["text"], "删掉这句")
            loaded = ingest_note(path)
            self.assertEqual(loaded["transcript_text"], "保留这句")
            self.assertEqual(loaded["transcript_text_source"], "human_correction")


if __name__ == "__main__":
    unittest.main()
