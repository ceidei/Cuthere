from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from podcast_pipeline.config import ConfigError, load_config
from podcast_pipeline.opinions import ingest_note, resolve_note, dry_run, apply, rollback
from podcast_pipeline.pipeline import run
from services.review_capture.timebase import TICKS_PER_SECOND
from test_podcast_pipeline import make_sources


def make_note(path: Path, ticks: int, *, mode: str = "point", end_ticks: int | str | None = None,
              text: str = "测试") -> None:
    anchor = {"ticks": str(ticks), "timebase": "10160640000", "frame_rate": {"numerator": 25, "denominator": 1}}
    if mode == "point":
        location = {"point": anchor}
    else:
        end = {"ticks": str(end_ticks), "timebase": "10160640000"} if end_ticks is not None else {}
        location = {"endpoints": {"start": anchor, "end": end}}
    note = {
        "schema_version": "1.0", "note_id": "synthetic-note-1", "revision_id": "rev-1",
        "mode": mode, "location": location,
        "project": {"host_id": "proj-1", "name": "test.prproj"},
        "sequence": {"host_id": "seq-1", "frame_rate": {"numerator": 25, "denominator": 1}},
        "transcript": {"state": "transcribed", "revision": 1, "text": text,
                       "segments": [{"start": 0.0, "end": 1.0, "text": text}]},
    }
    path.write_text(json.dumps(note, ensure_ascii=False), encoding="utf-8")


class OpinionFlowTests(unittest.TestCase):
    def test_actual_premiere_ticks_and_point_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            config = base / "project.json"
            config.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            run(config)
            note_path = base / "note.json"
            make_note(note_path, 1 * TICKS_PER_SECOND)
            loaded = ingest_note(note_path, expected_fps=25)
            self.assertEqual(loaded["status"], "prepared")
            self.assertAlmostEqual(loaded["anchors"]["point"], 1.0)
            self.assertAlmostEqual(5 * TICKS_PER_SECOND / TICKS_PER_SECOND, 5.0)
            cfg_obj = load_config(config)
            resolution = resolve_note(cfg_obj, loaded, "删掉")
            self.assertEqual(resolution["status"], "resolved")
            self.assertEqual(resolution["operations"][0]["action"], "remove")
            dry = dry_run(cfg_obj, resolution)
            self.assertEqual(dry["status"], "dry_run")
            child = base / "child"
            result = apply(config, dry, child_dir=child)
            self.assertEqual(result["status"], "applied")
            self.assertTrue((child / "mix" / "mic-a.wav").is_file())
            replay = apply(config, dry, child_dir=child)
            self.assertEqual(replay["status"], "already_applied")
            rolled = rollback(child)
            self.assertEqual(rolled["status"], "rollback_parent_preserved")

    def test_keep_intent_never_deletes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            config = base / "project.json"
            config.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            run(config)
            note_path = base / "note.json"
            make_note(note_path, 0, text="保留这句")
            note = ingest_note(note_path, expected_fps=25)
            resolution = resolve_note(load_config(config), note)
            self.assertEqual(resolution["status"], "resolved")
            self.assertTrue(all(op["action"] == "keep" for op in resolution["operations"]))

    def test_missing_anchor_and_bad_freshness(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            config = base / "project.json"
            config.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            run(config)
            bad = base / "bad.json"
            make_note(bad, 0)
            note = json.loads(bad.read_text(encoding="utf-8"))
            note["location"]["point"]["ticks"] = "undefined"
            bad.write_text(json.dumps(note), encoding="utf-8")
            self.assertEqual(ingest_note(bad)["status"], "needs_anchor")
            range_note = base / "range.json"
            make_note(range_note, 0, mode="range", end_ticks=None)
            self.assertEqual(ingest_note(range_note)["status"], "needs_anchor")
            good = base / "good.json"
            make_note(good, 0, text="删掉")
            cfg_obj = load_config(config)
            resolution = resolve_note(cfg_obj, ingest_note(good))
            dry = dry_run(cfg_obj, resolution)
            bad_dry = dict(dry)
            bad_dry["parent_edl_sha256"] = "0" * 64
            bad_dry["parent_bindings"] = dict(dry["parent_bindings"])
            bad_dry["parent_bindings"]["edl_sha256"] = "0" * 64
            with self.assertRaises(ConfigError):
                apply(config, bad_dry, child_dir=base / "bad-child")

    def test_preview_rejects_corrupt_current_xml(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            config = base / "project.json"
            config.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            run(config)
            from podcast_pipeline.verify import verify
            verify(config)
            from podcast_pipeline.preview import preview_import
            preview = preview_import(load_config(config), host="mock")
            self.assertTrue(preview["technical_verified"])
            xml = base / "output" / "roughcut.xml"
            xml.write_text("<xmeml>corrupted</xmeml>", encoding="utf-8")
            with self.assertRaises(ConfigError):
                preview_import(load_config(config), host="mock")


if __name__ == "__main__":
    unittest.main()
