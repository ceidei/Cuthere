"""Evidence-based quality gate for saved-note ASR results.

Short/no-speech clips must not become confident captions merely because a model
returned text.  Raw hypotheses and revisions are retained.
"""
from __future__ import annotations

import wave
from pathlib import Path
from typing import Any


def evaluate(audio_path: Path, result: dict[str, Any]) -> dict[str, Any]:
    with wave.open(str(audio_path), "rb") as stream:
        frames = stream.getnframes()
        rate = stream.getframerate() or 1
        width = stream.getsampwidth()
        channels = stream.getnchannels()
        duration = frames / rate
        raw = stream.readframes(frames)
    peak = 0
    rms = 0.0
    if raw and width == 2:
        import array
        samples = array.array("h")
        samples.frombytes(raw[: len(raw) // 2 * 2])
        peak = max((abs(v) for v in samples), default=0)
        rms = (sum(v * v for v in samples) / max(1, len(samples))) ** 0.5 / 32768.0
    segments = result.get("segments") or []
    speech = [s for s in segments if (s.get("text") or "").strip()]
    no_speech = [float(s.get("no_speech_prob") or 0) for s in segments]
    avg_logprob = [float(s.get("avg_logprob") or 0) for s in segments]
    word_probabilities = [float(w.get("probability") or 0)
                          for s in segments for w in (s.get("words") or [])]
    low_words = [p for p in word_probabilities if p < 0.35]
    if duration < 0.35 or not speech or peak == 0 or rms < 1e-4:
        status = "insufficient"
        reason = "clip is too short, silent, or contains no evidenced speech"
    elif ((no_speech and min(no_speech) > 0.60) or (avg_logprob and max(avg_logprob) < -0.60)
          or len(low_words) >= max(1, len(word_probabilities) // 4)):
        status = "uncertain"
        reason = "low speech/word confidence; human review required"
    else:
        status = "sufficient"
        reason = "duration, waveform energy and speech evidence present"
    return {"status": status, "reason": reason, "duration_seconds": round(duration, 3),
            "sample_rate": int(rate), "channels": channels, "pcm_bits": width * 8,
            "peak": peak, "rms": round(rms, 6), "segment_count": len(segments),
            "low_word_probabilities": len(low_words)}
