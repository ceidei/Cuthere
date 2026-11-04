from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from podcast_pipeline.config import ConfigError, load_config
from podcast_pipeline.edl import build_edl
from podcast_pipeline.pipeline import run
from podcast_pipeline.cuthere_notes import import_note
from podcast_pipeline.publish import publish
from podcast_pipeline.premiere_xml import build_xml
from podcast_pipeline.review import build_review, semantic_agent
from podcast_pipeline.verify import verify
from test_podcast_pipeline import make_sources


def config() -> dict:
    return {
        "project": {"id": "r1-fixture", "fps": 25},
        "output": {"sequence_name": "R1_FIXTURE"},
        "review": {"agent": {"kind": "none"}, "require_agent": False},
        "cameras": [{"id": "cam"}],
        "mics": [{"id": "mic-a", "role": "A"}, {"id": "mic-b", "role": "B"}],
    }


def transcript() -> dict:
    return {"segments": [
        {"segment_id": "a", "source_id": "mic-a", "start": 0.0, "end": 2.0,
         "text": "First speaker sentence.", "speaker": "A", "mic_role": "A",
         "flags": ["overlap_possible"]},
        {"segment_id": "b", "source_id": "mic-b", "start": 1.0, "end": 3.0,
         "text": "Second speaker response.", "speaker": "B", "mic_role": "B",
         "flags": ["overlap_possible"]},
    ]}


def inventory() -> dict:
    root = str(Path.cwd())
    return {"sources": {
        "cam": {"path": root + "/fixture-cam.mp4", "kind": "camera", "role": "camera",
                "duration_seconds": 10, "has_video": True, "has_audio": True,
                "audio": {"channels": 2}, "video": {"fps": 25, "width": 320, "height": 180}},
        "mic-a": {"path": root + "/fixture-a.wav", "kind": "mic", "role": "A",
                  "duration_seconds": 10, "has_video": False, "has_audio": True,
                  "audio": {"channels": 1}},
        "mic-b": {"path": root + "/fixture-b.wav", "kind": "mic", "role": "B",
                  "duration_seconds": 10, "has_video": False, "has_audio": True,
                  "audio": {"channels": 1}},
    }}


def sync() -> dict:
    return {"sources": {name: {"offset_seconds": 0.0}
                        for name in ("cam", "mic-a", "mic-b")}}


class R1TimelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)

    def test_overlap_union_is_three_seconds_not_replay(self):
        edl = build_edl(config(), transcript(), sync(), inventory(), self.out)
        self.assertAlmostEqual(edl["duration_seconds"], 3.0, places=6)
        self.assertEqual(len(edl["timeline"]), 1)
        interval = edl["timeline"][0]
        self.assertEqual(interval["source_start"], 0.0)
        self.assertEqual(interval["source_end"], 3.0)
        self.assertEqual(set(interval["segment_ids"]), {"a", "b"})
        self.assertTrue(interval["overlap"])
        self.assertEqual(interval["source_ids"], ["mic-a", "mic-b"])

    def test_removing_one_annotation_does_not_erase_the_other(self):
        decisions = self.out / "edl-decisions.json"
        decisions.write_text(json.dumps({"segments": {"b": {"action": "remove"}}}), encoding="utf-8")
        cfg = config()
        cfg["review"]["max_delete_ratio"] = 1.0
        edl = build_edl(cfg, transcript(), sync(), inventory(), self.out)
        self.assertAlmostEqual(edl["duration_seconds"], 2.0, places=6)
        self.assertEqual(edl["timeline"][0]["segment_ids"], ["a"])
        self.assertEqual(edl["segments"][0]["selected"], True)
        self.assertEqual(edl["segments"][1]["selected"], False)

    def test_fractional_and_non_aligned_offset_keep_span_equality(self):
        data = {"segments": [
            {"segment_id": "f1", "source_id": "mic-a", "start": 0.03, "end": 0.09,
             "text": "First statement.", "speaker": "A", "mic_role": "A", "flags": []},
            {"segment_id": "f2", "source_id": "mic-b", "start": 0.25, "end": 0.31,
             "text": "Second statement.", "speaker": "B", "mic_role": "B", "flags": []},
        ]}
        sync_data = sync()
        sync_data["sources"]["mic-a"]["offset_seconds"] = 0.013
        edl = build_edl(config(), data, sync_data, inventory(), self.out)
        self.assertEqual([i["duration_frames"] for i in edl["timeline"]], [3, 2])
        result = build_xml(config(), edl, inventory(), self.out)
        sequence = ET.parse(self.out / "roughcut.xml").getroot().find("sequence")
        clips = sequence.findall(".//clipitem")
        self.assertTrue(clips)
        for clip in clips:
            timeline = int(clip.findtext("end")) - int(clip.findtext("start"))
            source = int(clip.findtext("out")) - int(clip.findtext("in"))
            self.assertEqual(timeline, source)
            self.assertGreaterEqual(int(clip.findtext("in")), 0)
            self.assertLessEqual(int(clip.findtext("out")), int(clip.findtext("file/duration")))
        self.assertEqual(result["duration_frames"], edl["duration_frames"])

    def test_a_spill_annotation_does_not_create_a_second_timeline(self):
        data = transcript()
        data["segments"].append({"segment_id": "spill", "source_id": "mic-a",
                                 "start": 0.5, "end": 1.0, "text": "spill",
                                 "speaker": "A", "mic_role": "A", "flags": []})
        edl = build_edl(config(), data, sync(), inventory(), self.out)
        self.assertAlmostEqual(edl["duration_seconds"], 3.0, places=6)
        self.assertEqual(len(edl["timeline"]), 1)
        self.assertIn("spill", edl["timeline"][0]["segment_ids"])


class R1ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)
        self.edl = build_edl(config(), transcript(), sync(), inventory(), self.out)

    def test_failed_semantic_agent_is_not_reviewed(self):
        with patch("podcast_pipeline.review.semantic_agent", return_value={
                "status": "failed", "findings": [], "summary": "", "message": "boom"}):
            result = build_review(config(), self.edl, transcript(), self.out)
        self.assertEqual(result["status"], "semantic_failed")
        self.assertFalse(result["accepted"])

    def test_unknown_agent_status_is_not_reviewed(self):
        agent = self.out / "unknown.py"
        agent.write_text("import json,sys\nprint(json.dumps({'status':'looks_fine','findings':[]}))\n", encoding="utf-8")
        cfg = config()
        cfg["review"]["agent"] = {"kind": "command", "command": [sys.executable, str(agent)]}
        result = build_review(cfg, self.edl, transcript(), self.out)
        self.assertEqual(result["status"], "semantic_failed")
        self.assertFalse(result["accepted"])

    def test_malformed_agent_output_is_not_reviewed(self):
        agent = self.out / "bad.py"
        agent.write_text("print('not json')\n", encoding="utf-8")
        cfg = config()
        cfg["review"]["agent"] = {"kind": "command", "command": [sys.executable, str(agent)]}
        result = build_review(cfg, self.edl, transcript(), self.out)
        self.assertEqual(result["status"], "semantic_failed")
        self.assertFalse(result["accepted"])

    def test_timeout_is_not_reviewed(self):
        agent = self.out / "slow.py"
        agent.write_text("import time\ntime.sleep(2)\nprint('{}')\n", encoding="utf-8")
        cfg = config()
        cfg["review"]["agent"] = {"kind": "command", "command": [sys.executable, str(agent)],
                                  "timeout_seconds": 1.1}
        result = build_review(cfg, self.edl, transcript(), self.out)
        self.assertEqual(result["status"], "semantic_failed")
        self.assertFalse(result["accepted"])

    def test_technical_only_preview_is_honest_pending(self):
        cfg = config()
        cfg["review"]["technical_only_preview"] = True
        result = build_review(cfg, self.edl, transcript(), self.out)
        self.assertEqual(result["status"], "technical_only_preview")
        self.assertFalse(result["accepted"])

    def test_valid_agent_can_be_reviewed(self):
        agent = self.out / "good.py"
        agent.write_text("import json,sys\nprint(json.dumps({'status':'reviewed','findings':[],'summary':'ok'}))\n", encoding="utf-8")
        cfg = config()
        cfg["review"]["agent"] = {"kind": "command", "command": [sys.executable, str(agent)]}
        result = build_review(cfg, self.edl, transcript(), self.out)
        self.assertEqual(result["status"], "reviewed")
        self.assertTrue(result["accepted"])


class R1XmlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)
        self.edl = build_edl(config(), transcript(), sync(), inventory(), self.out)

    def test_one_duration_and_channel_metadata(self):
        build_xml(config(), self.edl, inventory(), self.out)
        sequence = ET.parse(self.out / "roughcut.xml").getroot().find("sequence")
        self.assertEqual(len(sequence.findall("duration")), 1)
        self.assertEqual(sequence.findtext("./media/audio/track[1]/clipitem/file/media/audio/channelcount"), "1")
        self.assertEqual(sequence.findtext("./media/video/track/clipitem/file/media/audio/channelcount"), "2")

    def test_out_of_bounds_source_blocks_with_actionable_error(self):
        piece = self.edl["timeline"][0]["coverage"]["mic-a"]["pieces"][0]
        piece["source_in_frame"] = 225
        piece["source_out_frame"] = 275
        with self.assertRaises(ConfigError):
            build_xml(config(), self.edl, inventory(), self.out)

    def test_negative_source_blocks_instead_of_silent_clamp(self):
        piece = self.edl["timeline"][0]["coverage"]["mic-a"]["pieces"][0]
        piece["source_in_frame"] = -25
        with self.assertRaises(ConfigError):
            build_xml(config(), self.edl, inventory(), self.out)


class R1VerifyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        make_sources(self.base)
        run(self.base / "project.json")
        self.out = self.base / "output"

    def _mutate(self, fn):
        path = self.out / "roughcut.xml"
        root = ET.parse(path).getroot()
        fn(root)
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
        sidecar_path = self.out / "xml-build.json"
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
        sidecar["xml_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")

    def test_duplicate_duration_is_caught(self):
        self._mutate(lambda root: ET.SubElement(root.find("sequence"), "duration").__setattr__("text", "1"))
        self.assertEqual(verify(self.base / "project.json")["status"], "FAIL")

    def test_out_of_bounds_clip_is_caught(self):
        self._mutate(lambda root: root.find(".//clipitem/out").__setattr__("text", "9999"))
        self.assertEqual(verify(self.base / "project.json")["status"], "FAIL")

    def test_wrong_track_source_is_caught(self):
        def change(root):
            clip = root.find(".//audio/track/clipitem")
            clip.find("file/pathurl").text = (self.base / "mic-b.wav").as_uri()
        self._mutate(change)
        self.assertEqual(verify(self.base / "project.json")["status"], "FAIL")

    def test_frame_duration_mismatch_is_caught(self):
        self._mutate(lambda root: root.find("sequence/duration").__setattr__("text", "9999"))
        self.assertEqual(verify(self.base / "project.json")["status"], "FAIL")

    def test_empty_microphone_track_fails_with_matching_sidecar(self):
        def drop_audio(root):
            track = root.find("sequence/media/audio/track")
            for clip in list(track.findall("clipitem")):
                track.remove(clip)
        self._mutate(drop_audio)
        report = verify(self.base / "project.json")
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["required_clip_coverage"])

    def test_missing_source_hash_fails_even_with_current_sidecar(self):
        run_path = self.out / "run.json"
        doc = json.loads(run_path.read_text(encoding="utf-8"))
        doc["source_hashes"] = {}
        run_path.write_text(json.dumps(doc), encoding="utf-8")
        report = verify(self.base / "project.json")
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["sources_unchanged"])

    def test_foreign_review_is_rejected_before_host(self):
        run(self.base / "project.json")
        review = json.loads((self.out / "review.json").read_text(encoding="utf-8"))
        review["project_id"] = "different-project"
        review["status"] = "reviewed"
        review["accepted"] = True
        foreign = self.base / "foreign-review.json"
        foreign.write_text(json.dumps(review), encoding="utf-8")
        source = self.base / "source.prproj"
        source.write_bytes(b"fixture")
        with patch("engine.premiere_roundtrip.PremiereRoundTrip") as host:
            with self.assertRaises(ConfigError):
                publish(self.out / "roughcut.xml", "FIXTURE_ROUGH", source,
                        self.base / "working.prproj", self.base / "job", foreign)
            self.assertFalse(host.return_value.publish.called)

    def test_valid_bound_review_reaches_mocked_host(self):
        run(self.base / "project.json")
        review = json.loads((self.out / "review.json").read_text(encoding="utf-8"))
        review["status"] = "reviewed"
        review["accepted"] = True
        accepted = self.base / "accepted-review.json"
        accepted.write_text(json.dumps(review), encoding="utf-8")
        source = self.base / "source.prproj"
        source.write_bytes(b"fixture")
        with patch("engine.premiere_roundtrip.PremiereRoundTrip") as host:
            host.return_value.publish.return_value = {"status": "mocked"}
            publish(self.out / "roughcut.xml", "FIXTURE_ROUGH", source,
                    self.base / "working.prproj", self.base / "job", accepted)
            self.assertTrue(host.return_value.publish.called)

    def test_stale_review_is_rejected_before_host(self):
        run(self.base / "project.json")
        review = json.loads((self.out / "review.json").read_text(encoding="utf-8"))
        review["status"] = "reviewed"
        review["accepted"] = True
        stale = self.base / "stale-review.json"
        stale.write_text(json.dumps(review), encoding="utf-8")
        edl_path = self.out / "edl.json"
        edl = json.loads(edl_path.read_text(encoding="utf-8"))
        edl["stale_marker"] = True
        edl_path.write_text(json.dumps(edl), encoding="utf-8")
        source = self.base / "source.prproj"
        source.write_bytes(b"fixture")
        with patch("engine.premiere_roundtrip.PremiereRoundTrip") as host:
            with self.assertRaises(ConfigError):
                publish(self.out / "roughcut.xml", "FIXTURE_ROUGH", source,
                        self.base / "working.prproj", self.base / "job", stale)
            self.assertFalse(host.return_value.publish.called)

    def test_truncated_clip_fails_with_current_sidecar(self):
        def truncate(root):
            clip = root.find(".//video/track/clipitem")
            clip.find("out").text = str(int(clip.findtext("in")) + 1)
        self._mutate(truncate)
        self.assertEqual(verify(self.base / "project.json")["status"], "FAIL")

    def test_dropped_video_clip_fails_with_current_sidecar(self):
        def drop(root):
            track = root.find("sequence/media/video/track")
            clip = track.find("clipitem")
            track.remove(clip)
        self._mutate(drop)
        self.assertEqual(verify(self.base / "project.json")["status"], "FAIL")

    def test_shifted_audio_clip_fails_with_current_sidecar(self):
        def shift(root):
            clip = root.find("sequence/media/audio/track/clipitem")
            clip.find("start").text = str(int(clip.findtext("start")) + 1)
            clip.find("end").text = str(int(clip.findtext("end")) + 1)
        self._mutate(shift)
        self.assertEqual(verify(self.base / "project.json")["status"], "FAIL")

    def test_wrong_source_hash_fails(self):
        run_path = self.out / "run.json"
        doc = json.loads(run_path.read_text(encoding="utf-8"))
        doc["source_hashes"]["mic-a"] = "0" * 64
        run_path.write_text(json.dumps(doc), encoding="utf-8")
        report = verify(self.base / "project.json")
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["sources_unchanged"])

    def test_source_disappearance_fails(self):
        source = self.base / "mic-a.wav"
        moved = self.base / "mic-a.wav.hidden"
        source.rename(moved)
        try:
            report = verify(self.base / "project.json")
            self.assertEqual(report["status"], "FAIL")
            self.assertFalse(report["sources_unchanged"])
        finally:
            moved.rename(source)

    def test_publish_requires_accepted_review(self):
        with self.assertRaises(ConfigError):
            publish(self.out / "roughcut.xml", "R1_FIXTURE", self.base / "source.prproj",
                    self.base / "working.prproj", self.base / "job", None)


class R1CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        make_sources(self.base)

    def test_edited_review_is_not_reused_as_cache(self):
        run(self.base / "project.json")
        review_path = self.base / "output" / "review.json"
        review = json.loads(review_path.read_text(encoding="utf-8"))
        review["status"] = "reviewed"
        review["accepted"] = True
        review_path.write_text(json.dumps(review), encoding="utf-8")
        result = run(self.base / "project.json")
        self.assertNotEqual(result["stages"]["review"]["status"], "cached")
        fresh = json.loads(review_path.read_text(encoding="utf-8"))
        self.assertEqual(fresh["status"], "needs_agent")
        self.assertFalse(fresh["accepted"])

    def test_notes_invalidate_review_but_not_edl(self):
        run(self.base / "project.json")
        cfg = load_config(self.base / "project.json")
        note = {"note_id": "n1", "audio": {"sha256": "0" * 64},
                "transcript": {"text": "note", "state": "transcribed"}}
        note_path = self.base / "note.json"
        note_path.write_text(json.dumps(note), encoding="utf-8")
        import_note(cfg, note_path)
        result = run(self.base / "project.json")
        self.assertEqual(result["stages"]["edl"]["status"], "cached")
        self.assertNotEqual(result["stages"]["review"]["status"], "cached")
        note["transcript"]["text"] = "note changed"
        note_path.write_text(json.dumps(note), encoding="utf-8")
        result = run(self.base / "project.json")
        self.assertNotEqual(result["stages"]["review"]["status"], "cached")

    def test_corrections_invalidate_transcript_downstream(self):
        run(self.base / "project.json")
        out = self.base / "output"
        edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
        sid = edl["segments"][0]["segment_id"]
        (out / "corrections.json").write_text(json.dumps(
            {"segments": {sid: {"text": "corrected", "speaker": "Host"}}}), encoding="utf-8")
        result = run(self.base / "project.json")
        self.assertEqual(result["stages"]["sync"]["status"], "cached")
        self.assertNotEqual(result["stages"]["transcript"]["status"], "cached")
        self.assertNotEqual(result["stages"]["edl"]["status"], "cached")

    def test_precomputed_transcript_content_invalidates_only_transcript_downstream(self):
        run(self.base / "project.json")
        cfg = json.loads((self.base / "project.json").read_text(encoding="utf-8"))
        source = cfg["transcript"]["sources"][0]["transcript_path"]
        path = self.base / source
        data = json.loads(path.read_text(encoding="utf-8"))
        data["segments"][0]["text"] = data["segments"][0]["text"] + " changed"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        result = run(self.base / "project.json")
        self.assertEqual(result["stages"]["inventory"]["status"], "cached")
        self.assertEqual(result["stages"]["sync"]["status"], "cached")
        self.assertNotEqual(result["stages"]["transcript"]["status"], "cached")
        self.assertNotEqual(result["stages"]["edl"]["status"], "cached")

    def test_decisions_invalidate_edl_but_not_transcript(self):
        run(self.base / "project.json")
        out = self.base / "output"
        edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
        first = edl["segments"][0]["segment_id"]
        (out / "edl-decisions.json").write_text(json.dumps(
            {"segments": {first: {"action": "remove"}}}), encoding="utf-8")
        result = run(self.base / "project.json")
        self.assertEqual(result["stages"]["transcript"]["status"], "cached")
        self.assertNotEqual(result["stages"]["edl"]["status"], "cached")
        self.assertNotEqual(result["stages"]["review"]["status"], "cached")

    def test_corrupt_xml_sidecar_recomputes(self):
        run(self.base / "project.json")
        (self.base / "output" / "xml-build.json").write_text("{not json", encoding="utf-8")
        result = run(self.base / "project.json")
        self.assertNotEqual(result["stages"]["xml"]["status"], "cached")
        self.assertTrue((self.base / "output" / "roughcut.xml").is_file())


if __name__ == "__main__":
    unittest.main()
