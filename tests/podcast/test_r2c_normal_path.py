from __future__ import annotations

import json
import shutil
import subprocess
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

from podcast_pipeline.mic_mix import _gain_vector, render_stems
from podcast_pipeline.verify import verify
from test_podcast_pipeline import make_sources

RATE = 48000


def write_24(path: Path, data: np.ndarray) -> None:
    v = np.ascontiguousarray((np.clip(data, -1, 1) * 8388607).astype("<i4"))
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(3)
        stream.setframerate(RATE)
        stream.writeframes(v.view(np.uint8).reshape(-1, 4)[:, :3].tobytes())


def read_24(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as stream:
        raw = stream.readframes(stream.getnframes())
    b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
    v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
    v = np.where(v & 0x800000, v - 0x1000000, v)
    return v.astype(np.float64) / 8388608


class FreshCLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        cfg = make_sources(self.base)
        cfg["mics"] = [cfg["mics"][0]]
        cfg["mics"][0]["offset_seconds"] = 0
        cfg["transcript"]["sources"] = [cfg["transcript"]["sources"][0]]
        time = np.arange(RATE) / RATE
        self.source = np.concatenate([0.12 * np.sin(2 * np.pi * hz * time) for hz in (220, 440, 880)])
        write_24(self.base / "mic-a.wav", self.source)
        (self.base / "ta.json").write_text(json.dumps({"segments": [
            {"start": 0.0, "end": 1.0, "text": "First statement.", "avg_logprob": -0.1},
            {"start": 2.0, "end": 3.0, "text": "Last statement.", "avg_logprob": -0.1}]}), encoding="utf-8")
        self.config = self.base / "project.json"
        self.config.write_text(json.dumps(cfg), encoding="utf-8")

    def _run_cli(self) -> dict:
        command = [sys.executable, str(ROOT / "scripts/podcast_pipeline.py"), "run", "--config", str(self.config)]
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        return json.loads(proc.stdout)

    def test_fresh_cli_retained_tones_are_not_silent(self):
        self._run_cli()
        out = self.base / "output"
        rendered = read_24(out / "mix" / "mic-a.wav")
        self.assertGreater(int(np.count_nonzero(rendered)), 1000)
        for edited, source in ((0.4, 0.4), (1.4, 2.4)):
            a = rendered[round(edited * RATE):round((edited + 0.1) * RATE)]
            b = self.source[round(source * RATE):round((source + 0.1) * RATE)]
            self.assertGreater(float(np.corrcoef(a, b)[0, 1]), 0.95)
        self.assertEqual(verify(self.config)["status"], "PASS")

    def test_media_check_fails_if_rendered_stem_is_silenced(self):
        self._run_cli()
        out = self.base / "output"
        stem = out / "mix" / "mic-a.wav"
        write_24(stem, np.zeros(RATE * 3, dtype=np.float64))
        mix_path = out / "mic-mix.json"
        mix = json.loads(mix_path.read_text(encoding="utf-8"))
        import hashlib
        digest = hashlib.sha256(stem.read_bytes()).hexdigest()
        mix["stems"]["mic-a"]["sha256"] = digest
        mix_path.write_text(json.dumps(mix, ensure_ascii=False), encoding="utf-8")
        run_path = out / "run.json"
        run = json.loads(run_path.read_text(encoding="utf-8"))
        run["source_hashes"]["mix-mic-a"] = digest
        run_path.write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
        checks = verify(self.config)
        self.assertEqual(checks["status"], "FAIL")
        self.assertTrue(checks["media_silence"]["failures"])

    def test_deleted_stem_is_recomputed(self):
        self._run_cli()
        stem = self.base / "output" / "mix" / "mic-a.wav"
        stem.unlink()
        result = self._run_cli()
        self.assertTrue(stem.is_file())
        self.assertEqual(result["stages"]["mic_mix"]["status"], "completed")

    def test_rendered_stem_transitions_have_no_one_sample_jump(self):
        raw = self.base / "constant.wav"
        write_24(raw, np.full(RATE * 2, 0.5, dtype=np.float64))
        part = {"part_id": "p", "path": str(raw), "audio_path": str(raw),
                "master_anchor_seconds": 0, "source_anchor_seconds": 0,
                "master_start_seconds": 0, "master_end_seconds": 2,
                "duration_seconds": 2, "rate": 1}
        edl = {"duration_frames": 50, "source_map": {"mic-a": {"kind": "mic"}},
               "timeline": [{"interval_id": "i", "source_start": 0, "source_end": 2,
                             "source_start_frame": 0, "source_end_frame": 50,
                             "start_frame": 0, "end_frame": 50, "start": 0, "end": 2}]}
        for gains in ((1.0, 0.08), (0.08, 1.0), (1.0, 1.0)):
            decisions = {"mics": {"mic-a": {"intervals": [
                {"start_frame": 0, "end_frame": 25, "gain": gains[0]},
                {"start_frame": 25, "end_frame": 50, "gain": gains[1]}]}}}
            stems = render_stems(edl, {"sources": {"mic-a": {"parts": [part]}}},
                                 decisions, self.base / f"e-{gains[0]}-{gains[1]}", 25,
                                 pcm_bits=24)
            data = read_24(Path(stems["mic-a"]["path"]))
            around = data[round(0.95 * RATE):round(1.05 * RATE)]
            self.assertLess(float(np.max(np.abs(np.diff(around)))), 0.01)
            self.assertGreater(float(np.max(np.abs(around))), 0.01)

    def test_envelope_transitions_are_continuous(self):
        frames = np.arange(0, RATE * 2) / RATE * 25
        times = frames / 25
        for sequence in (
            [{"master_start": 0, "master_end": 1, "start_frame": 0, "end_frame": 25, "gain": 1.0},
             {"master_start": 1, "master_end": 2, "start_frame": 25, "end_frame": 50, "gain": 0.08}],
            [{"master_start": 0, "master_end": 1, "start_frame": 0, "end_frame": 25, "gain": 0.08},
             {"master_start": 1, "master_end": 2, "start_frame": 25, "end_frame": 50, "gain": 1.0}],
            [{"master_start": 0, "master_end": 1, "start_frame": 0, "end_frame": 25, "gain": 1.0},
             {"master_start": 1, "master_end": 2, "start_frame": 25, "end_frame": 50, "gain": 1.0}],
        ):
            gains = _gain_vector(times, frames, sequence, RATE, 25)
            self.assertLess(float(np.max(np.abs(np.diff(gains)))), 0.01)


if __name__ == "__main__":
    unittest.main()
