from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from podcast_pipeline.pipeline import run
from podcast_pipeline.verify import verify
from podcast_pipeline.cuthere_notes import import_note
from podcast_pipeline.config import ConfigError, load_config


def write_wav(path: Path, samples: list[int], rate: int = 16000) -> None:
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(b"".join(int(max(-32768, min(32767, x))).to_bytes(2, "little", signed=True)
                                    for x in samples))


def make_sources(base: Path) -> dict:
    rate = 16000
    n = rate * 3
    # A deterministic, speech-like sequence of tones and gaps.
    import random
    rng = random.Random(42)
    master = []
    for i in range(n):
        t = i / rate
        value = 0.01 * math.sin(2 * math.pi * 90 * t)
        for start, length in ((0.2, 0.5), (0.8, 0.55), (1.6, 0.5)):
            if start <= t < start + length:
                edge = min(t - start, start + length - t)
                value += 0.22 * min(1.0, edge / 0.03) * rng.uniform(-1, 1)
        master.append(int(value * 32767))
    write_wav(base / "master.wav", master, rate)
    for name, delay, scale in (("mic-a.wav", int(0.25 * rate), 0.8),
                               ("mic-b.wav", int(0.40 * rate), 0.7)):
        delayed = [0] * delay + [int(x * scale) for x in master[:n - delay]]
        write_wav(base / name, delayed, rate)
    # A second overlapping talker on B around 1.4-2.0 s.
    with wave.open(str(base / "mic-b.wav"), "rb") as stream:
        raw = stream.readframes(stream.getnframes())
    import array
    samples = array.array("h")
    samples.frombytes(raw)
    for i in range(int(1.4 * rate), int(2.0 * rate)):
        samples[i] = max(-32768, min(32767, samples[i] + int(0.08 * 32767 * math.sin(2 * math.pi * 440 * i / rate))))
    write_wav(base / "mic-b.wav", list(samples), rate)
    video = base / "camera.mp4"
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x180:r=25",
        "-i", str(base / "master.wav"), "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(video)
    ], check=True, capture_output=True, text=True)
    transcript_a = {"segments": [
        {"start": 0.2, "end": 0.7, "text": "主持人：今天聊剪辑。", "avg_logprob": -0.2, "no_speech_prob": 0.05},
        {"start": 1.6, "end": 2.1, "text": "主持人：我们看这一段。", "avg_logprob": -0.2, "no_speech_prob": 0.05},
    ]}
    transcript_b = {"segments": [
        {"start": 0.8, "end": 1.35, "text": "嘉宾：我有一个问题？", "avg_logprob": -0.3, "no_speech_prob": 0.05},
        {"start": 1.5, "end": 2.1, "text": "嘉宾：嗯，这里可以再试。", "avg_logprob": -0.3, "no_speech_prob": 0.05},
    ]}
    (base / "ta.json").write_text(json.dumps(transcript_a, ensure_ascii=False), encoding="utf-8")
    (base / "tb.json").write_text(json.dumps(transcript_b, ensure_ascii=False), encoding="utf-8")
    config = {
        "schema_version": "podcast-project/1.0",
        "project": {"id": "fixture", "fps": 25, "sequence_name": "FIXTURE_ROUGH", "language": "zh"},
        "cameras": [{"id": "cam", "path": "camera.mp4"}],
        "mics": [{"id": "mic-a", "role": "A", "path": "mic-a.wav", "speaker": "Host"},
                 {"id": "mic-b", "role": "B", "path": "mic-b.wav", "speaker": "Guest"}],
        "transcript": {"provider": "precomputed", "sources": [
            {"source_id": "mic-a", "transcript_path": "ta.json"},
            {"source_id": "mic-b", "transcript_path": "tb.json"},
        ]},
        "review": {"agent": {"kind": "none"}, "max_delete_ratio": 0.35, "require_agent": False},
        "output": {"dir": "output", "sequence_name": "FIXTURE_ROUGH"},
    }
    (base / "project.json").write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    return config


class PodcastPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        make_sources(self.base)

    def test_end_to_end_fixture_and_cache(self):
        result = run(self.base / "project.json")
        self.assertEqual(result["status"], "completed")
        out = self.base / "output"
        edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
        sync = json.loads((out / "sync.json").read_text(encoding="utf-8"))
        self.assertGreater(len(edl["timeline"]), 0)
        self.assertLess(abs(sync["sources"]["mic-a"]["offset_seconds"] - 0.25), 0.12)
        self.assertLess(abs(sync["sources"]["mic-b"]["offset_seconds"] - 0.40), 0.30)
        self.assertTrue(any("overlap_possible" in s["flags"] for s in edl["segments"]))
        review = json.loads((out / "review.json").read_text(encoding="utf-8"))
        self.assertEqual(review["status"], "needs_agent")
        self.assertFalse(result["accepted"])
        self.assertEqual(result["acceptance_status"], "not_accepted_pending_semantic_review")
        root = ET.parse(out / "roughcut.xml").getroot()
        self.assertEqual(len(list(root.iter("sequence"))), 1)
        self.assertEqual(len(list(root.iter("clipitem"))), len(edl["timeline"]) * 3)
        second = run(self.base / "project.json")
        self.assertTrue(all(stage["status"] == "cached" for stage in second["stages"].values()))
        checks = verify(self.base / "project.json")
        self.assertEqual(checks["status"], "PASS")
        self.assertTrue(checks["sources_unchanged"])

    def test_changed_source_invalidates_cache_and_verify_detects_it(self):
        run(self.base / "project.json")
        original = (self.base / "mic-a.wav").read_bytes()
        (self.base / "mic-a.wav").write_bytes(original + b"\x00\x00")
        checks = verify(self.base / "project.json")
        self.assertEqual(checks["status"], "FAIL")
        self.assertFalse(checks["sources_unchanged"])
        result = run(self.base / "project.json")
        self.assertNotEqual(result["stages"]["inventory"]["status"], "cached")

    def test_camera_without_audio_is_explicitly_unsynced(self):
        silent = self.base / "silent.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x180:r=25",
            "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent)
        ], check=True, capture_output=True, text=True)
        cfg = json.loads((self.base / "project.json").read_text(encoding="utf-8"))
        cfg["cameras"][0]["path"] = "silent.mp4"
        cfg["output"]["dir"] = "output-silent"
        (self.base / "silent-project.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ConfigError):
            run(self.base / "silent-project.json")

    def test_cuthere_note_is_read_only_and_linked(self):
        note = {
            "note_id": "note-fixture",
            "audio": {"sha256": "0" * 64, "duration_seconds": 1.0},
            "transcript": {"text": "测试意见", "state": "transcribed"},
            "location": {"range_status": "locked"},
        }
        path = self.base / "note.json"
        path.write_text(json.dumps(note, ensure_ascii=False), encoding="utf-8")
        cfg = load_config(self.base / "project.json")
        ref = import_note(cfg, path)
        self.assertEqual(ref["note_id"], "note-fixture")
        self.assertTrue(ref["read_only"])
        self.assertEqual(path.read_text(encoding="utf-8"), json.dumps(note, ensure_ascii=False))

    def test_missing_source_and_wrong_fps_are_rejected(self):
        cfg = load_config(self.base / "project.json")
        cfg["project"]["fps"] = 24
        bad = self.base / "bad.json"
        bad.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ConfigError):
            load_config(bad)
        (self.base / "mic-a.wav").unlink()
        with self.assertRaises(ConfigError):
            run(self.base / "project.json")

    def test_decisions_can_keep_and_remove(self):
        out = self.base / "output"
        run(self.base / "project.json")
        edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
        first = edl["segments"][0]["segment_id"]
        (out / "edl-decisions.json").write_text(json.dumps(
            {"segments": {first: {"action": "remove", "reason": "fixture user"}}}), encoding="utf-8")
        run(self.base / "project.json")
        edl2 = json.loads((out / "edl.json").read_text(encoding="utf-8"))
        self.assertFalse(next(s for s in edl2["segments"] if s["segment_id"] == first)["selected"])

    def test_review_agent_is_really_invoked(self):
        cfg = json.loads((self.base / "project.json").read_text(encoding="utf-8"))
        agent = self.base / "agent.py"
        agent.write_text("import json,sys\np=json.load(sys.stdin)\nprint(json.dumps({'status':'reviewed','summary':'ok','findings':[]}))\n", encoding="utf-8")
        cfg["review"]["agent"] = {"kind": "command", "command": [sys.executable, str(agent)]}
        cfg["review"]["require_agent"] = True
        (self.base / "agent-project.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        result = run(self.base / "agent-project.json")
        review = json.loads((self.base / "output" / "review.json").read_text(encoding="utf-8"))
        self.assertEqual(review["semantic"]["status"], "reviewed")
        self.assertIn(result["review_status"], {"reviewed", "needs_review"})


if __name__ == "__main__":
    unittest.main()
