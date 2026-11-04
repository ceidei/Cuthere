from __future__ import annotations

import json
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from podcast_pipeline.pipeline import run
from podcast_pipeline.transcript import TRANSCRIPT_MAPPING_VERSION, build_transcript
from test_podcast_pipeline import make_sources


def mapping_fixture(base: Path, *, mic_id: str = "mic-a", part_id: str = "a",
                    master_anchor: float = -5.25, source_anchor: float = 0.0,
                    rate: float = 1.0, segments: list[dict] | None = None) -> tuple[dict, dict, dict, Path]:
    transcript_path = base / f"{mic_id}-{part_id}-source.json"
    transcript_path.write_text(json.dumps({"segments": segments or []}, ensure_ascii=False), encoding="utf-8")
    config = {
        "_config_dir": str(base),
        "project": {"id": "p4-fixture", "fps": 25},
        "output": {"sequence_name": "P4_FIXTURE"},
        "mics": [{"id": mic_id, "role": "A", "speaker": "Mic A",
                  "parts": [{"id": part_id, "path": str(base / "dummy.wav"),
                             "master_start_seconds": 0.0}]}],
        "transcript": {"provider": "precomputed", "sources": [
            {"source_id": mic_id, "part_id": part_id, "transcript_path": str(transcript_path)}]},
    }
    inventory = {"sources": {
        "cam": {"kind": "camera", "parts": [{"part_id": "cam", "master_end_seconds": 180.0}]},
        mic_id: {"kind": "mic", "parts": [{
            "part_id": part_id, "audio_path": str(base / "dummy.wav"),
            "master_end_seconds": 180.0}]},
    }}
    sync = {"master_source_id": "cam", "sources": {mic_id: {"parts": [{
        "part_id": part_id, "master_anchor_seconds": master_anchor,
        "source_anchor_seconds": source_anchor, "rate": rate}]}}}
    return config, inventory, sync, transcript_path


class TranscriptClockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        (self.base / "dummy.wav").write_bytes(b"fixture")

    def test_negative_preroll_is_excluded_not_padded_to_005(self):
        segments = [{
            "start": -3.0, "end": -1.0, "text": "preroll phantom",
            "words": [{"word": "preroll", "start": -3.0, "end": -1.0, "probability": 0.9}],
        }]
        cfg, inv, sync, _ = mapping_fixture(self.base, segments=segments)
        result = build_transcript(cfg, inv, sync, self.base / "out")
        self.assertEqual(result["segments"], [])
        self.assertFalse(any(s["start"] == 0.0 and s["end"] == 0.05 for s in result["segments"]))

    def test_cross_boundary_keeps_only_real_intersection_and_maps_words(self):
        segments = [{
            "start": 4.12, "end": 7.12, "text": "crossing sentence",
            "words": [
                {"word": "before", "start": 4.12, "end": 5.0, "probability": 0.9},
                {"word": "cross", "start": 5.0, "end": 6.0, "probability": 0.8},
                {"word": "after", "start": 6.0, "end": 7.12, "probability": 0.7},
            ],
        }]
        cfg, inv, sync, _ = mapping_fixture(self.base, segments=segments)
        result = build_transcript(cfg, inv, sync, self.base / "out")
        self.assertEqual(len(result["segments"]), 1)
        seg = result["segments"][0]
        self.assertAlmostEqual(seg["start"], 0.0, places=3)
        self.assertAlmostEqual(seg["end"], 1.87, places=3)
        self.assertEqual(seg["source_start"], 4.12)
        self.assertEqual(seg["source_end"], 7.12)
        self.assertEqual(seg["original_text"], "crossing sentence")
        self.assertIn("boundary_start_clipped", seg["flags"])
        self.assertIn("word_boundary_clipped", seg["flags"])
        self.assertEqual([w["word"] for w in seg["words"]], ["cross", "after"])
        cross = seg["words"][0]
        self.assertEqual(cross["start"], 0.0)
        self.assertEqual(cross["end"], 0.75)
        self.assertEqual(cross["source_start"], 5.0)
        self.assertEqual(cross["source_end"], 6.0)
        self.assertEqual(cross["probability"], 0.8)
        self.assertNotIn(0.05, [seg["end"]])

    def test_upper_bound_and_normal_segment(self):
        segments = [
            {"start": 10.0, "end": 11.0, "text": "normal", "words": [
                {"word": "normal", "start": 10.0, "end": 11.0}]},
            {"start": 184.0, "end": 190.0, "text": "tail", "words": [
                {"word": "tail", "start": 184.0, "end": 190.0}]},
        ]
        cfg, inv, sync, _ = mapping_fixture(self.base, segments=segments)
        result = build_transcript(cfg, inv, sync, self.base / "out")
        by_text = {s["original_text"]: s for s in result["segments"]}
        self.assertEqual(by_text["normal"]["start"], 4.75)
        self.assertEqual(by_text["normal"]["end"], 5.75)
        self.assertNotIn("boundary_end_clipped", by_text["normal"]["flags"])
        tail = by_text["tail"]
        self.assertEqual(tail["start"], 178.75)
        self.assertEqual(tail["end"], 180.0)
        self.assertIn("boundary_end_clipped", tail["flags"])

    def test_nonfinite_zero_and_inverted_times_are_skipped(self):
        segments = [
            {"start": 20.0, "end": 20.0, "text": "zero"},
            {"start": 21.0, "end": 20.0, "text": "inverted"},
            {"start": float("nan"), "end": 22.0, "text": "nonfinite"},
            {"start": 30.0, "end": 31.0, "text": "valid", "words": [
                {"word": "ok", "start": 30.0, "end": 31.0}]},
        ]
        cfg, inv, sync, _ = mapping_fixture(self.base, segments=segments)
        result = build_transcript(cfg, inv, sync, self.base / "out")
        self.assertEqual([s["original_text"] for s in result["segments"]], ["valid"])
        self.assertTrue(any("empty/inverted" in w for w in result["warnings"]))
        self.assertTrue(any("non-finite" in w for w in result["warnings"]))

    def test_source_anchor_and_non_unit_rate_map_segments_and_words(self):
        segments = [{
            "start": 2.0, "end": 6.0, "text": "shifted",
            "words": [{"word": "shifted", "start": 2.0, "end": 3.0}],
        }]
        cfg, inv, sync, _ = mapping_fixture(
            self.base, mic_id="mic-b", part_id="b", master_anchor=10.0,
            source_anchor=2.0, rate=2.0, segments=segments)
        result = build_transcript(cfg, inv, sync, self.base / "out")
        seg = result["segments"][0]
        self.assertEqual(seg["start"], 10.0)
        self.assertEqual(seg["end"], 12.0)
        self.assertEqual(seg["words"][0]["start"], 10.0)
        self.assertEqual(seg["words"][0]["end"], 10.5)
        self.assertEqual(seg["words"][0]["source_start"], 2.0)
        self.assertEqual(seg["words"][0]["source_end"], 3.0)

    def test_confidence_original_text_and_correction_trace(self):
        segments = [{
            "start": 10.0, "end": 11.0, "text": "raw spoken",
            "avg_logprob": -2.0, "no_speech_prob": 0.9,
            "words": [{"word": "raw", "start": 10.0, "end": 11.0}],
        }]
        cfg, inv, sync, _ = mapping_fixture(self.base, segments=segments)
        first = build_transcript(cfg, inv, sync, self.base / "out")
        seg = first["segments"][0]
        self.assertIn("low_confidence", seg["flags"])
        self.assertEqual(seg["original_text"], "raw spoken")
        corrections = {seg["segment_id"]: {"text": "reviewed text", "speaker": "Host"}}
        (self.base / "out" / "corrections.json").write_text(
            json.dumps(corrections, ensure_ascii=False), encoding="utf-8")
        second = build_transcript(cfg, inv, sync, self.base / "out")
        corrected = second["segments"][0]
        self.assertEqual(corrected["text"], "reviewed text")
        self.assertEqual(corrected["original_text"], "raw spoken")
        self.assertTrue(corrected["correction_applied"])
        self.assertEqual(corrected["speaker"], "Host")

    def test_stage_result_carries_mapping_version_and_continuous_clock(self):
        cfg, inv, sync, _ = mapping_fixture(self.base, segments=[
            {"start": 10.0, "end": 11.0, "text": "one"}])
        result = build_transcript(cfg, inv, sync, self.base / "out")
        self.assertEqual(result["mapping_version"], TRANSCRIPT_MAPPING_VERSION)
        self.assertEqual(result["provenance"]["mapping_version"], TRANSCRIPT_MAPPING_VERSION)
        for seg in result["segments"]:
            self.assertLessEqual(seg["start"], seg["end"])
            for word in seg["words"]:
                self.assertGreaterEqual(word["start"], seg["start"])
                self.assertLessEqual(word["end"], seg["end"])


class TranscriptCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.cfg = make_sources(self.base)
        self.cfg_path = self.base / "project.json"
        self.cfg_path.write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")

    def test_legacy_mapped_transcript_is_not_reused_from_reuse_dir(self):
        run(self.cfg_path)
        legacy = self.base / "legacy"
        shutil.copytree(self.base / "output", legacy)
        legacy_transcript = legacy / "transcript.json"
        data = json.loads(legacy_transcript.read_text(encoding="utf-8"))
        data.pop("mapping_version", None)
        data.get("provenance", {}).pop("mapping_version", None)
        legacy_transcript.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        cfg = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        cfg["output"]["dir"] = "output-new"
        new_path = self.base / "project-new.json"
        new_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        result = run(new_path, reuse_from=legacy)
        self.assertEqual(result["stages"]["transcript"]["status"], "completed")
        rebuilt = json.loads((self.base / "output-new/transcript.json").read_text(encoding="utf-8"))
        self.assertEqual(rebuilt["mapping_version"], TRANSCRIPT_MAPPING_VERSION)

    def test_old_stage_cache_is_not_reused_after_mapping_version_change(self):
        run(self.cfg_path)
        path = self.base / "output/transcript.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.pop("mapping_version", None)
        data.get("provenance", {}).pop("mapping_version", None)
        # Simulate a legacy stage cache: prior transcript and downstream stage
        # digests predate the mapping version and the artifact is old content.
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        state_path = self.base / "output/state/pipeline-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        for stage in ("transcript", "edl", "review"):
            state["stages"][stage]["input_digest"] = "legacy-pre-mapping-version"
        state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

        result = run(self.cfg_path)
        self.assertEqual(result["stages"]["transcript"]["status"], "completed")
        # The transcript hash feeds the EDL/review digests; a rebuilt mapped
        # transcript must not leave stale downstream artifacts accepted.
        self.assertEqual(result["stages"]["edl"]["status"], "completed")
        self.assertEqual(result["stages"]["review"]["status"], "completed")
        rebuilt = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(rebuilt["mapping_version"], TRANSCRIPT_MAPPING_VERSION)


if __name__ == "__main__":
    unittest.main()
