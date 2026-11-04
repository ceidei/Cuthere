from __future__ import annotations

import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from services.review_capture.audio_quality import evaluate
from scripts.transcribe_review_batch import append_transcription
from scripts.read_review_batch import sha256_file


def wav(path: Path, seconds: float, silent: bool = False) -> None:
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(48000)
        sample = b"\x00\x00" if silent else b"\x10\x00"
        stream.writeframes(sample * int(48000 * seconds))


class AsrQualityGateTests(unittest.TestCase):
    def test_short_clip_does_not_accept_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            audio = base / "short.wav"; wav(audio, 0.1)
            result = {"text": "Thanks for watching!", "segments": [{"start": 0, "end": 0.1, "text": "Thanks for watching!", "avg_logprob": -0.1, "no_speech_prob": 0.1}], "language": "en", "language_probability": 0.9, "duration_seconds": 0.1}
            note = base / "note.json"
            note.write_text(json.dumps({"note_id": "n", "status": {"recording": "saved", "editing": "transcribed"}, "transcript": {"state": "not_started", "text": None, "edited_text": None, "revisions": []}, "events": []}), encoding="utf-8")
            outcome = append_transcription(note, audio, result, "small", Path("model"), sha256_file(note))
            self.assertEqual(outcome["status"], "TRANSCRIBED_NEEDS_REVIEW")
            saved = json.loads(note.read_text(encoding="utf-8"))
            self.assertEqual(saved["transcript"]["text"], "")
            self.assertEqual(saved["transcript"]["raw_text"], "Thanks for watching!")
            self.assertEqual(saved["transcript"]["quality"]["status"], "insufficient")

    def test_normal_clip_is_sufficient(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "ok.wav"; wav(audio, 2.0)
            result = {"text": "保留这一段", "segments": [{"start": 0, "end": 2.0, "text": "保留这一段", "avg_logprob": -0.2, "no_speech_prob": 0.05}], "language": "zh", "language_probability": 0.9, "duration_seconds": 2.0}
            quality = evaluate(audio, result)
            self.assertEqual(quality["status"], "sufficient")


if __name__ == "__main__":
    unittest.main()
