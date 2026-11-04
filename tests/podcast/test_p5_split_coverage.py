from __future__ import annotations

import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from podcast_pipeline.config import ConfigError, load_config
from podcast_pipeline.edl import build_edl
from podcast_pipeline.host_preview import live_preview
from podcast_pipeline.opinions import apply, dry_run, ingest_note, resolve_note
from podcast_pipeline.pipeline import run
from podcast_pipeline.preview import preview_import
from podcast_pipeline.publish import publish
from podcast_pipeline.review import build_review, technical_checks
from podcast_pipeline.review_protocol import import_review, prepare_review
from services.review_capture.timebase import TICKS_PER_SECOND
from test_podcast_pipeline import make_sources


def config() -> dict:
    return {
        "project": {"id": "p5-fixture", "fps": 25},
        "output": {"sequence_name": "P5_FIXTURE"},
        "review": {"agent": {"kind": "none"}, "require_agent": False,
                   "max_delete_ratio": 1.0},
    }


def transcript() -> dict:
    return {"segments": [{
        "segment_id": "seg-origin",
        "source_id": "mic-a",
        "part_id": "mic-a",
        "mic_role": "A",
        "speaker": "A",
        "start": 3.51,
        "end": 5.51,
        "source_start": 4.0,
        "source_end": 6.0,
        "text": "parent sentence",
        "original_text": "parent sentence",
        "words": [{"word": "parent", "start": 4.0, "end": 5.0, "probability": 0.9},
                  {"word": "sentence", "start": 5.0, "end": 6.0, "probability": 0.8}],
        "flags": ["overlap_possible"],
    }]}


def decisions() -> dict:
    return {"segments": {"seg-origin": {
        "remove_range": [[5.0, 6.0]],
        "explicit_edit": True,
        "edit_provenance": {"note_id": "note-1", "operation_id": "op-1",
                            "source": "cuthere-review-note"},
    }}}


def make_range_note(path: Path, start: float, end: float) -> None:
    anchor = {"ticks": str(int(round(start * TICKS_PER_SECOND))),
              "timebase": "10160640000",
              "frame_rate": {"numerator": 25, "denominator": 1}}
    note = {
        "schema_version": "1.0", "note_id": "p5-note", "revision_id": "p5-rev",
        "mode": "range",
        "location": {"endpoints": {
            "start": anchor,
            "end": {"ticks": str(int(round(end * TICKS_PER_SECOND))),
                    "timebase": "10160640000"}}},
        "project": {"host_id": "p5-project", "name": "p5.prproj"},
        "sequence": {"host_id": "p5-seq", "frame_rate": {"numerator": 25, "denominator": 1}},
        "transcript": {"state": "transcribed", "revision": 1, "text": "删除这段",
                       "segments": [{"start": start, "end": end, "text": "删除这段"}]},
    }
    path.write_text(json.dumps(note, ensure_ascii=False), encoding="utf-8")


class SplitCoverageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.transcript = transcript()
        self.edl = self._build()

    def _build(self) -> dict:
        work = self.base / "work"
        work.mkdir(exist_ok=True)
        (work / "edl-decisions.json").write_text(json.dumps(decisions()), encoding="utf-8")
        return build_edl(config(), self.transcript, {"sources": {}}, {"sources": {}}, work)

    def _check(self) -> dict:
        return technical_checks(self.edl, self.transcript)

    def test_production_split_is_evidence_and_coverage_is_complete(self):
        pieces = [s for s in self.edl["segments"] if s["segment_id"].startswith("seg-origin-")]
        self.assertEqual(len(pieces), 2)
        self.assertTrue(all(isinstance(s.get("split_lineage"), dict) for s in pieces))
        for piece in pieces:
            lineage = piece["split_lineage"]
            self.assertEqual(lineage["origin_segment_id"], "seg-origin")
            self.assertEqual(lineage["text_scope"], "origin_full")
            self.assertEqual(lineage["words_scope"], "origin_full")
            self.assertEqual(lineage["origin_word_count"], 2)
            self.assertEqual(piece["text"], "parent sentence")
            self.assertEqual(piece["original_text"], "parent sentence")
            self.assertEqual([w["word"] for w in piece["words"]], ["parent", "sentence"])
        checks = self._check()
        self.assertEqual(checks["status"], "pass")
        self.assertEqual(checks["coverage"]["source_coverage"], "complete")
        self.assertEqual(checks["coverage"]["missing_from_edl"], [])
        self.assertEqual(checks["coverage"]["split_origins"], ["seg-origin"])
        self.assertEqual(checks["coverage"]["split_pieces"], 2)

    def test_review_keeps_overlap_risk_visible_and_is_not_accepted(self):
        work = self.base / "review"
        work.mkdir()
        (work / "edl.json").write_text(json.dumps(self.edl), encoding="utf-8")
        (work / "transcript.json").write_text(json.dumps(self.transcript), encoding="utf-8")
        review = build_review(config(), self.edl, self.transcript, work)
        self.assertEqual(review["technical"]["status"], "pass")
        self.assertIn("overlap-removed",
                      {f["id"] for f in review["technical"]["findings"]})
        self.assertFalse(review["accepted"])
        self.assertNotEqual(review["status"], "reviewed")

    def test_missing_piece_is_blocked(self):
        cut = next(s for s in self.edl["segments"] if s["segment_id"] == "seg-origin-cut1")
        self.edl["segments"].remove(cut)
        checks = self._check()
        self.assertEqual(checks["status"], "fail")
        self.assertEqual(checks["coverage"]["source_coverage"], "incomplete")
        self.assertIn("source-coverage-lineage",
                      {f["id"] for f in checks["findings"]})

    def test_old_suffix_without_lineage_is_blocked(self):
        for piece in self.edl["segments"]:
            piece.pop("split_lineage", None)
        checks = self._check()
        self.assertEqual(checks["status"], "fail")
        self.assertIn("source-coverage", {f["id"] for f in checks["findings"]})

    def test_forged_text_evidence_is_blocked(self):
        for key, value in (("origin_text_sha256", "0" * 64), ("origin_word_count", 999)):
            with self.subTest(key=key):
                edl = copy.deepcopy(self.edl)
                piece = next(s for s in edl["segments"] if "split_lineage" in s)
                piece["split_lineage"][key] = value
                checks = technical_checks(edl, self.transcript)
                self.assertIn("source-coverage-lineage",
                              {f["id"] for f in checks["findings"]})

    def test_forged_origin_is_blocked(self):
        piece = next(s for s in self.edl["segments"] if "split_lineage" in s)
        piece["split_lineage"]["origin_segment_id"] = "seg-does-not-exist"
        checks = self._check()
        self.assertEqual(checks["status"], "fail")
        self.assertIn("source-coverage-lineage",
                      {f["id"] for f in checks["findings"]})

    def test_out_of_bounds_and_nonfinite_piece_ranges_are_blocked(self):
        piece = next(s for s in self.edl["segments"] if s["segment_id"].endswith("keep0"))
        piece["start"] = 2.0
        piece["split_lineage"]["piece_start"] = 2.0
        piece["split_lineage"]["piece_end"] = 2.5
        checks = self._check()
        self.assertIn("source-coverage-lineage",
                      {f["id"] for f in checks["findings"]})
        piece = next(s for s in self.edl["segments"] if "split_lineage" in s)
        piece["start"] = float("nan")
        piece["split_lineage"]["piece_start"] = float("nan")
        checks = self._check()
        self.assertIn("source-coverage-lineage",
                      {f["id"] for f in checks["findings"]})

    def test_wrong_source_part_or_mic_is_blocked(self):
        for key, value in (("source_id", "mic-b"), ("part_id", "mic-b"), ("mic_role", "B")):
            with self.subTest(key=key):
                edl = copy.deepcopy(self.edl)
                piece = next(s for s in edl["segments"] if "split_lineage" in s)
                piece[key] = value
                checks = technical_checks(edl, self.transcript)
                self.assertIn("source-coverage-lineage",
                              {f["id"] for f in checks["findings"]})

    def test_overlapping_or_inverted_pieces_are_blocked(self):
        keep = next(s for s in self.edl["segments"] if s["segment_id"].endswith("keep0"))
        cut = next(s for s in self.edl["segments"] if s["segment_id"].endswith("cut1"))
        keep["end"] = 5.25
        keep["split_lineage"]["piece_end"] = 5.25
        cut["start"] = 5.0
        cut["split_lineage"]["piece_start"] = 5.0
        checks = self._check()
        self.assertIn("source-coverage-lineage",
                      {f["id"] for f in checks["findings"]})

    def test_opinion_apply_to_guarded_preview_uses_split_evidence(self):
        base = self.base / "flow"
        base.mkdir()
        cfg = make_sources(base)
        cfg["review"] = {"agent": {"kind": "none"}, "require_agent": False}
        config_path = base / "project.json"
        config_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        run(config_path)
        note_path = base / "range-note.json"
        make_range_note(note_path, 0.4, 0.8)
        note = ingest_note(note_path, expected_fps=25)
        resolution = resolve_note(load_config(config_path), note, "删掉")
        self.assertEqual(resolution["status"], "resolved")
        dry = dry_run(load_config(config_path), resolution)
        self.assertEqual(dry["status"], "dry_run")
        child = base / "child"
        applied = apply(config_path, dry, child_dir=child)
        self.assertEqual(applied["status"], "applied")
        child_cfg = load_config(child / "project.json")
        child_edl = json.loads((child / "edl.json").read_text(encoding="utf-8"))
        child_transcript = json.loads((child / "transcript.json").read_text(encoding="utf-8"))
        checks = technical_checks(child_edl, child_transcript)
        self.assertEqual(checks["status"], "pass")
        self.assertEqual(checks["coverage"]["source_coverage"], "complete")

        plan = prepare_review(child / "project.json", max_segments=4, max_chars=2000)
        responses = base / "responses"
        responses.mkdir()
        for chunk in plan["chunks"]:
            response = {
                "schema_version": "podcast-review-response/2.0",
                "review_id": chunk["review_id"], "chunk_id": chunk["index"],
                "status": "reviewed",
                "findings": [{"id": f"f-{chunk['index']}", "severity": "low",
                              "problem": "fixture review", "requiredFix": "confirm",
                              "segment_id": chunk["segment_ids"][0]}],
                "decisions": [{"segment_id": chunk["segment_ids"][0],
                               "action": "keep", "reason": "fixture"}],
                "summary": "fixture chunk reviewed",
            }
            (responses / f"response-{chunk['index']:03d}.json").write_text(
                json.dumps(response), encoding="utf-8")
        imported = import_review(child / "project.json", responses)
        self.assertTrue(imported["coverage"]["complete"])
        self.assertEqual(imported["technical"]["status"], "pass")
        self.assertNotEqual(imported["status"], "blocked")
        self.assertFalse(imported["accepted"])

        preview = preview_import(child_cfg, host="mock")
        self.assertTrue(preview["technical_verified"])
        self.assertFalse(preview["approved"])

    def test_prepare_review_carries_split_provenance_and_draft_context(self):
        base = self.base / "prepare"
        base.mkdir()
        cfg = make_sources(base)
        cfg["output"]["dir"] = "output-split"
        config_path = base / "project.json"
        config_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        out = base / "output-split"
        out.mkdir()
        (out / "edl.json").write_text(json.dumps(self.edl), encoding="utf-8")
        (out / "transcript.json").write_text(json.dumps(self.transcript), encoding="utf-8")
        plan = prepare_review(config_path, max_segments=10, max_chars=4000)
        request = json.loads(Path(plan["chunks"][0]["path"]).read_text(encoding="utf-8"))
        split_records = [s for s in request["segments"] if s.get("split_lineage")]
        self.assertEqual(len(split_records), 2)
        record = split_records[0]
        self.assertEqual(record["text_scope"], "origin_full")
        self.assertEqual(record["words_scope"], "origin_full")
        self.assertEqual(record["text_context_scope"], "origin_full_context_only")
        self.assertEqual(record["origin_range"], [3.51, 5.51])
        self.assertEqual(record["piece_kind"], "keep")
        self.assertEqual(record["source_id"], "mic-a")
        self.assertEqual(record["part_id"], "mic-a")
        self.assertEqual(record["edit_provenance"]["note_id"], "note-1")
        self.assertTrue(record["split_lineage"]["origin_segment_id"] == "seg-origin")
        self.assertIn("split_context", request["instructions"])
        self.assertIn("NOT an exact per-word slice", request["instructions"]["split_context"])
        draft = (out / "review-draft.md").read_text(encoding="utf-8")
        self.assertIn("Split provenance", draft)
        self.assertIn("context only", draft)
        self.assertIn("origin 3.51-5.51", draft)

    def test_prepare_review_unchanged_for_unsplit_production_output(self):
        base = self.base / "prepare-normal"
        base.mkdir()
        cfg = make_sources(base)
        cfg["review"] = {"agent": {"kind": "none"}, "require_agent": False}
        config_path = base / "project.json"
        config_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        run(config_path)
        plan = prepare_review(config_path, max_segments=500, max_chars=18000)
        request = json.loads(Path(plan["chunks"][0]["path"]).read_text(encoding="utf-8"))
        self.assertTrue(request["segments"])
        self.assertTrue(all("split_lineage" not in s for s in request["segments"]))
        self.assertTrue(all("text_scope" not in s for s in request["segments"]))
        draft = (base / "output/review-draft.md").read_text(encoding="utf-8")
        self.assertNotIn("Split provenance", draft)

    def test_missing_edl_stays_blocked_after_all_responses_and_preview_refuses(self):
        base = self.base / "missing"
        base.mkdir()
        cfg = make_sources(base)
        cfg["review"] = {"agent": {"kind": "none"}, "require_agent": False}
        config_path = base / "project.json"
        config_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        run(config_path)
        out = base / "output"
        edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
        self.assertGreater(len(edl["segments"]), 1)
        dropped = edl["segments"].pop(0)
        self.assertGreater(len(dropped["segment_id"]), 0)
        (out / "edl.json").write_text(json.dumps(edl), encoding="utf-8")

        plan = prepare_review(config_path, max_segments=4, max_chars=2000)
        responses = base / "responses"
        responses.mkdir()
        for chunk in plan["chunks"]:
            response = {
                "schema_version": "podcast-review-response/2.0",
                "review_id": chunk["review_id"], "chunk_id": chunk["index"],
                "status": "reviewed", "findings": [], "decisions": [],
                "summary": "all reviewed by fixture",
            }
            (responses / f"response-{chunk['index']:03d}.json").write_text(
                json.dumps(response), encoding="utf-8")
        imported = import_review(config_path, responses)
        self.assertEqual(imported["status"], "blocked")
        self.assertFalse(imported["accepted"])
        self.assertIn("source-coverage",
                      {f["id"] for f in imported["technical"]["findings"]})
        with self.assertRaises(ConfigError) as raised:
            preview_import(load_config(config_path), host="mock")
        self.assertIn("current technical review has a blocker", str(raised.exception))

    def test_host_and_final_publish_gates_refuse_before_bridge(self):
        base = self.base / "gates"
        base.mkdir()
        cfg = make_sources(base)
        cfg["review"] = {"agent": {"kind": "none"}, "require_agent": False}
        config_path = base / "project.json"
        config_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        run(config_path)
        out = base / "output"
        edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
        dropped = edl["segments"].pop(0)
        (out / "edl.json").write_text(json.dumps(edl), encoding="utf-8")
        self.assertGreater(len(dropped["segment_id"]), 0)

        with patch("podcast_pipeline.host_preview.verify", return_value={"status": "PASS"}):
            with self.assertRaises(ConfigError) as raised:
                live_preview(config_path, expected_project=base / "unused.prproj",
                             working_project=base / "unused-work.prproj",
                             job=base / "unused-job")
        self.assertIn("current technical review has a blocker", str(raised.exception))

        review_path = base / "accepted-review.json"
        review_path.write_text(json.dumps({
            "status": "reviewed", "accepted": True, "project_id": cfg["project"]["id"],
            "bindings": {},
        }), encoding="utf-8")
        with self.assertRaises(ConfigError) as raised:
            publish(out / "roughcut.xml", "P5_FIXTURE", base / "unused.prproj",
                    base / "unused-work.prproj", base / "unused-job", review_path)
        self.assertIn("current technical review has a blocker", str(raised.exception))

    def test_full_keep_and_full_remove_still_use_original_ids(self):
        data = transcript()
        data["segments"].append({
            "segment_id": "seg-full-remove", "source_id": "mic-a", "part_id": "mic-a",
            "mic_role": "A", "start": 10.0, "end": 11.0,
            "source_start": 10.0, "source_end": 11.0,
            "text": "remove whole", "original_text": "remove whole", "words": []})
        work = self.base / "full"
        work.mkdir()
        (work / "edl-decisions.json").write_text(json.dumps({"segments": {
            "seg-origin": {"remove_range": [[5.0, 6.0]], "explicit_edit": True},
            "seg-full-remove": {"action": "remove", "explicit_edit": True}}}), encoding="utf-8")
        edl = build_edl(config(), data, {"sources": {}}, {"sources": {}}, work)
        checks = technical_checks(edl, data)
        self.assertEqual(checks["coverage"]["source_coverage"], "complete")
        self.assertEqual(checks["coverage"]["missing_from_edl"], [])
        full = next(s for s in edl["segments"] if s["segment_id"] == "seg-full-remove")
        self.assertFalse(full["selected"])
        self.assertNotIn("split_lineage", full)


if __name__ == "__main__":
    unittest.main()
