from __future__ import annotations

import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from podcast_pipeline.mic_mix import _gain_curve, render_stems
from podcast_pipeline.pipeline import run
from test_podcast_pipeline import make_sources

RATE = 16000
FPS = 25


def write_levels(path: Path, values: list[float]) -> None:
    samples = np.concatenate([np.full(RATE, value, dtype=np.float32) for value in values])
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(RATE)
        stream.writeframes((samples * 32767).astype("<i2").tobytes())


def mean_at(path: Path, seconds: float) -> float:
    with wave.open(str(path), "rb") as stream:
        rate = stream.getframerate()
        width = stream.getsampwidth()
        stream.setpos(int(seconds * rate))
        raw = stream.readframes(800)
    if width == 2:
        return float(np.mean(np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32767))
    raise AssertionError("expected 16-bit audit-compatible stem")


def interval(source_start: float, source_end: float, start_frame: int) -> dict:
    length = round((source_end - source_start) * FPS)
    return {"interval_id": str(start_frame), "source_start": source_start, "source_end": source_end,
            "source_start_frame": round(source_start * FPS), "source_end_frame": round(source_end * FPS),
            "start_frame": start_frame, "end_frame": start_frame + length,
            "start": start_frame / FPS, "end": (start_frame + length) / FPS}


def edl_for(intervals: list[dict]) -> dict:
    return {"duration_frames": intervals[-1]["end_frame"], "timeline": intervals,
            "source_map": {"mic-a": {"kind": "mic"}}}


def decisions(edl: dict) -> dict:
    return {"mics": {"mic-a": {"intervals": [
        {"start_frame": 0, "end_frame": edl["duration_frames"], "gain": 1.0}]}}}


class AudioSignalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def test_retained_ranges_map_to_edited_clock(self):
        raw = self.base / "raw.wav"
        write_levels(raw, [0.1, 0.4, 0.7])
        part = {"part_id": "a", "audio_path": str(raw), "master_anchor_seconds": 0,
                "source_anchor_seconds": 0, "master_start_seconds": 0,
                "master_end_seconds": 3, "duration_seconds": 3, "rate": 1}
        edl = edl_for([interval(0, 1, 0), interval(2, 3, 25)])
        stems = render_stems(edl, {"sources": {"mic-a": {"parts": [part]}}},
                             decisions(edl), self.base / "cut", FPS)
        self.assertAlmostEqual(mean_at(Path(stems["mic-a"]["path"]), 1.5), 0.7, delta=0.01)

    def test_source_anchor_is_honored(self):
        raw = self.base / "raw.wav"
        write_levels(raw, [0.1, 0.4, 0.7])
        part = {"part_id": "a", "audio_path": str(raw), "master_anchor_seconds": 0,
                "source_anchor_seconds": 1, "master_start_seconds": -1,
                "master_end_seconds": 2, "duration_seconds": 3, "rate": 1}
        edl = edl_for([interval(0, 1, 0)])
        stems = render_stems(edl, {"sources": {"mic-a": {"parts": [part]}}},
                             decisions(edl), self.base / "anchor", FPS)
        self.assertAlmostEqual(mean_at(Path(stems["mic-a"]["path"]), 0.5), 0.4, delta=0.01)

    def test_rollover_is_not_summed(self):
        raw1, raw2 = self.base / "r1.wav", self.base / "r2.wav"
        write_levels(raw1, [0.2, 0.2]); write_levels(raw2, [0.2, 0.2])
        base = {"part_id": "p", "audio_path": str(raw1), "master_anchor_seconds": 0,
                "source_anchor_seconds": 0, "master_start_seconds": 0,
                "master_end_seconds": 2, "duration_seconds": 2, "rate": 1}
        parts = [{**base, "part_id": "p1"},
                 {**base, "part_id": "p2", "audio_path": str(raw2),
                  "master_anchor_seconds": 1, "master_start_seconds": 1,
                  "master_end_seconds": 3}]
        edl = edl_for([interval(0, 3, 0)])
        stems = render_stems(edl, {"sources": {"mic-a": {"parts": parts}}},
                             decisions(edl), self.base / "roll", FPS)
        self.assertAlmostEqual(mean_at(Path(stems["mic-a"]["path"]), 1.5), 0.2, delta=0.01)

    def test_adjacent_same_gain_does_not_reset(self):
        curve = _gain_curve([{"start_frame": 0, "end_frame": 25, "gain": 1},
                             {"start_frame": 25, "end_frame": 50, "gain": 1}], 2 * RATE, FPS)
        self.assertLess(abs(float(curve[RATE]) - float(curve[RATE - 1])), 0.01)
        self.assertGreater(float(curve[-1]), 0.99)

    def test_pipeline_stem_is_48k24_and_xml_uses_it(self):
        cfg = make_sources(self.base)
        cfg["output"]["dir"] = "output-r2b"
        (self.base / "project-r2b.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        result = run(self.base / "project-r2b.json")
        self.assertEqual(result["status"], "completed")
        out = self.base / "output-r2b"
        stem = out / "mix" / "mic-a.wav"
        with wave.open(str(stem), "rb") as stream:
            self.assertEqual(stream.getframerate(), 48000)
            self.assertEqual(stream.getsampwidth(), 3)
        xml = (out / "roughcut.xml").read_text(encoding="utf-8")
        self.assertIn("mix\\mic-a.wav".replace("\\", "/"), xml.replace("\\", "/"))
        self.assertFalse(result["accepted"])


if __name__ == "__main__":
    unittest.main()
