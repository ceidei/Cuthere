from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "podcast"))

from test_podcast_pipeline import make_sources
from podcast_pipeline.pipeline import run
from podcast_pipeline.config import load_config, ConfigError
from podcast_pipeline.opinions import register_host_target
from engine.premiere_bridge import BridgeResponse
from engine.premiere_roundtrip import snapshots, select


class TargetRealShapeTests(unittest.TestCase):
    def test_video_only_top_level_list_is_not_used_for_all_av_tracks(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = make_sources(base)
            for group in ("cameras", "mics"):
                for item in cfg[group]:
                    item["path"] = str((base / item["path"]).resolve())
            for item in cfg["transcript"]["sources"]:
                item["transcript_path"] = str((base / item["transcript_path"]).resolve())
            config = base / "project.json"
            config.write_text(json.dumps(cfg), encoding="utf-8")
            run(config)
            config_obj = load_config(config)
            project = base / "fixture.prproj"
            project.write_text("synthetic marker", encoding="utf-8")
            expected = select(snapshots(base / "output" / "roughcut.xml"), cfg["output"]["sequence_name"])
            host_id = "d9999999-0000-4000-8000-000000000001"
            sequence_id = "d9999999-0000-4000-8000-000000000002"

            class Host:
                def get_project_info(self):
                    return BridgeResponse("fake", True, {
                        "path": str(project), "name": project.name,
                        "project_id": host_id, "document_id": host_id,
                        "bridge_version": "1.1.0",
                    })

                def get_sequence(self):
                    tracks = []
                    for track in expected["tracks"]:
                        clips = [{"name": c[0], "start": c[1] / 25, "end": c[2] / 25,
                                  "in_point": c[3] / 25, "out_point": c[4] / 25,
                                  "media_path": c[6], "disabled": c[5] == "FALSE"}
                                 for c in track["clips"]]
                        tracks.append({"kind": track["kind"], "index": track["index"],
                                       "muted": track["enabled"] == "FALSE", "clips": clips})
                    # Real bridge shape: top-level clips is video-only.
                    video_only = [c for t in tracks if t["kind"] == "video" for c in t["clips"]]
                    return BridgeResponse("fake", True, {
                        "sequence_id": sequence_id, "sequence_name": cfg["output"]["sequence_name"],
                        "frame_rate": 25, "clips": video_only, "tracks": tracks,
                        "total_clip_count": sum(len(t["clips"]) for t in tracks),
                    })

            target = register_host_target(config_obj, base / "target.json",
                                          expected_project=project, sequence_id=sequence_id,
                                          bridge=Host())
            self.assertEqual(target["project_id"], host_id)
            self.assertEqual(target["mode"], "host_receipt")

            class WrongKind(Host):
                def get_sequence(self):
                    value = super().get_sequence().data
                    value["tracks"][0]["kind"] = "audio"
                    return BridgeResponse("fake", True, value)

            with self.assertRaises(ConfigError):
                register_host_target(config_obj, base / "wrong.json",
                                     expected_project=project, sequence_id=sequence_id,
                                     bridge=WrongKind())

            class Muted(Host):
                def get_sequence(self):
                    value = super().get_sequence().data
                    value["tracks"][0]["muted"] = not value["tracks"][0]["muted"]
                    return BridgeResponse("fake", True, value)

            with self.assertRaises(ConfigError):
                register_host_target(config_obj, base / "muted.json",
                                     expected_project=project, sequence_id=sequence_id,
                                     bridge=Muted())

            class DisabledClip(Host):
                def get_sequence(self):
                    value = super().get_sequence().data
                    value["tracks"][0]["clips"][0]["disabled"] = not value["tracks"][0]["clips"][0]["disabled"]
                    return BridgeResponse("fake", True, value)

            with self.assertRaises(ConfigError):
                register_host_target(config_obj, base / "disabled.json",
                                     expected_project=project, sequence_id=sequence_id,
                                     bridge=DisabledClip())

            class MissingState(Host):
                def get_sequence(self):
                    value = super().get_sequence().data
                    del value["tracks"][0]["muted"]
                    return BridgeResponse("fake", True, value)

            with self.assertRaises(ConfigError):
                register_host_target(config_obj, base / "missing.json",
                                     expected_project=project, sequence_id=sequence_id,
                                     bridge=MissingState())


if __name__ == "__main__":
    unittest.main()
