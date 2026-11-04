from __future__ import annotations

import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from podcast_pipeline.config import ConfigError
from podcast_pipeline.mic_mix import _native_rate, _read_native_slice, render_stems

FPS = 25
LEVELS = (0.10, 0.40, 0.70)


def write_extensible_wav(path: Path, rate: int) -> None:
    """Create real FFmpeg 24-bit PCM WAVE_FORMAT_EXTENSIBLE, not a fake header."""
    samples = np.concatenate([
        np.full(rate, level, dtype=np.float32) for level in LEVELS
    ])
    raw = path.with_suffix(".f32")
    raw.write_bytes(samples.astype("<f4").tobytes())
    import subprocess
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", str(raw),
        "-c:a", "pcm_s24le", str(path),
    ], check=True)
    raw.unlink()
    header = path.read_bytes()[:64]
    assert header[:4] == b"RIFF" and header[8:12] == b"WAVE", header[:12]
    assert int.from_bytes(header[20:22], "little") == 0xFFFE, header[20:22]
    assert int.from_bytes(header[22:24], "little") == 1
    assert int.from_bytes(header[24:28], "little") == rate
    assert int.from_bytes(header[34:36], "little") == 24


def part_for(path: Path) -> dict:
    return {
        "part_id": "a",
        "audio_path": str(path),
        "path": str(path),
        "master_anchor_seconds": 0.0,
        "source_anchor_seconds": 0.0,
        "master_start_seconds": 0.0,
        "master_end_seconds": 3.0,
        "duration_seconds": 3.0,
        "rate": 1.0,
    }


def interval_for() -> dict:
    return {
        "interval_id": "i",
        "source_start": 0.0,
        "source_end": 3.0,
        "source_start_frame": 0,
        "source_end_frame": 75,
        "start_frame": 0,
        "end_frame": 75,
        "start": 0.0,
        "end": 3.0,
    }


def decisions_for() -> dict:
    return {"mics": {"mic-a": {"intervals": [
        {"start_frame": 0, "end_frame": 75, "gain": 1.0}]}}}


def mean_seconds(path: Path, seconds: float, width: int) -> float:
    with wave.open(str(path), "rb") as stream:
        rate = stream.getframerate()
        stream.setpos(int(round(seconds * rate)))
        raw = stream.readframes(int(rate * 0.2))
    if width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v & 0x800000, v - 0x1000000, v)
        data = v.astype(np.float32) / 8388608.0
    else:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    return float(data.mean())


class ExtensibleWaveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def test_native_rate_and_sample_exact_slice_at_48k_and_44k1(self):
        for rate in (48000, 44100, 96000):
            with self.subTest(rate=rate):
                path = self.base / f"ext-{rate}.wav"
                write_extensible_wav(path, rate)
                self.assertEqual(_native_rate(path), rate)
                start = int(round(1.0 * rate))
                end = int(round(2.0 * rate))
                samples, returned_rate = _read_native_slice(path, start, end)
                self.assertEqual(returned_rate, rate)
                self.assertEqual(len(samples), end - start)
                self.assertAlmostEqual(float(samples.mean()), 0.40, delta=0.01)
                # Adjacent selected range must be the next level, not a
                # fixed-48k index into a 44.1/96k file.
                next_samples, _ = _read_native_slice(path, end, int(round(3.0 * rate)))
                self.assertAlmostEqual(float(next_samples.mean()), 0.70, delta=0.01)

    def test_render_stems_reads_extensible_native_audio_and_writes_48k24(self):
        for rate in (48000, 44100, 96000):
            with self.subTest(rate=rate):
                path = self.base / f"render-{rate}.wav"
                write_extensible_wav(path, rate)
                stems = render_stems(
                    {"duration_frames": 75, "timeline": [interval_for()],
                     "source_map": {"mic-a": {"kind": "mic"}}},
                    {"sources": {"mic-a": {"parts": [part_for(path)]}}},
                    decisions_for(), self.base / f"out-{rate}", FPS,
                    rate=48000, pcm_bits=24,
                )
                stem = Path(stems["mic-a"]["path"])
                with wave.open(str(stem), "rb") as stream:
                    self.assertEqual(stream.getframerate(), 48000)
                    self.assertEqual(stream.getsampwidth(), 3)
                    self.assertEqual(stream.getnchannels(), 1)
                    self.assertAlmostEqual(stream.getnframes() / 48000.0, 3.0, delta=1 / 48000.0)
                self.assertAlmostEqual(mean_seconds(stem, 0.5, 3), 0.10, delta=0.01)
                self.assertAlmostEqual(mean_seconds(stem, 1.5, 3), 0.40, delta=0.01)
                self.assertAlmostEqual(mean_seconds(stem, 2.5, 3), 0.70, delta=0.01)

    def test_classic_pcm_fast_path_still_works(self):
        path = self.base / "classic.wav"
        with wave.open(str(path), "wb") as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(16000)
            stream.writeframes(np.full(16000, 0.4, dtype=np.float32).astype("<i2").tobytes())
        self.assertEqual(_native_rate(path), 16000)
        samples, rate = _read_native_slice(path, 100, 200)
        self.assertEqual(rate, 16000)
        self.assertEqual(len(samples), 100)

    def test_malformed_extensible_is_actionable(self):
        path = self.base / "bad.wav"
        write_extensible_wav(path, 48000)
        data = bytearray(path.read_bytes())
        # Corrupt the PCM subformat GUID, which must not be silently decoded.
        data[20 + 24:20 + 40] = b"\x00" * 16
        path.write_bytes(bytes(data))
        with self.assertRaises(ConfigError):
            _native_rate(path)


if __name__ == "__main__":
    unittest.main()
