import json
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from podcast_pipeline.config import ConfigError, load_config
from podcast_pipeline.media import ffprobe
from podcast_pipeline.mic_mix import SPILL_GAIN, _read_native_slice, build_decisions
from podcast_pipeline.pipeline import run
from podcast_pipeline.verify import verify
from test_podcast_pipeline import make_sources, write_wav


def test_three_actual_stems_protect_the_confirmed_voice_through_the_last_word(tmp_path):
    cfg = make_sources(tmp_path)
    for mic in cfg["mics"]:
        mic["offset_seconds"] = 0
    write_wav(tmp_path / "mic-c.wav", [8000] * (3 * 16000))
    cfg["mics"].append({"id": "mic-c", "role": "C", "path": "mic-c.wav", "offset_seconds": 0,
                        "speaker": "Second guest"})
    cfg["transcript"]["sources"].append({"source_id": "mic-c", "transcript_path": "tc.json"})
    (tmp_path / "tc.json").write_text(json.dumps({"segments": [
        {"start": 1.45, "end": 2.16, "text": "Second guest finishes both words.",
         "avg_logprob": -.15, "no_speech_prob": .01}]}), encoding="utf-8")
    cfg["mic_turns"] = [{"start": 1.6, "end": 2.16, "mic": "mic-c", "overlap_mics": ["mic-b"]}]
    path = tmp_path / "project.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    result = run(path)
    assert result["status"] == "completed"
    out = tmp_path / "output"
    mix = json.loads((out / "mic-mix.json").read_text(encoding="utf-8"))
    assert set(mix["stems"]) == {"mic-a", "mic-b", "mic-c"}
    doc = ET.parse(out / "roughcut.xml")
    assert len(doc.findall(".//sequence/media/audio/track")) == 3
    assert verify(path)["status"] == "PASS"
    edl = json.loads((out / "edl.json").read_text(encoding="utf-8"))
    clip = next(i for i in edl["timeline"] if i["source_start"] <= 1.6 < i["source_end"])
    first_voice_sample = round((clip["start"] + 1.6 - clip["source_start"]) * 48000)
    first, _ = _read_native_slice(out / "mix/mic-c.wav", first_voice_sample, first_voice_sample+480)
    last, _ = _read_native_slice(out / "mix/mic-c.wav", first_voice_sample+26000, first_voice_sample+26500)
    assert np.min(first) > .24
    assert np.min(last) > .24
    b = mix["decisions"]["mics"]["mic-b"]["intervals"]
    assert all(item["gain"] == .35 for item in b if item["evidence"] == "confirmed_turn")
    assert run(path)["stages"]["mic_mix"]["status"] == "cached"


def test_confirmation_cannot_hide_a_real_gap_in_the_cut():
    edl = {"source_map": {mic: {"kind": "mic"} for mic in ["a", "b", "c"]},
           "timeline": [{"source_start": 0, "source_end": 1.5}, {"source_start": 2, "source_end": 3}]}
    with pytest.raises(ConfigError, match="contains unretained audio"):
        build_decisions(edl, {"segments": []}, 25, confirmed_turns=[{"mic": "c", "start": 1, "end": 2.2}])


def test_confirmed_primary_cannot_point_to_a_missing_source_part():
    edl = {"source_map": {mic: {"kind": "mic"} for mic in "abc"}, "timeline": [
        {"source_start": 100, "source_end": 103, "start_frame": 25,
         "coverage": {"c": {"gaps": [{"start_frame": 50, "end_frame": 55}]}}}]}
    with pytest.raises(ConfigError, match="gap in the original microphone recording"):
        build_decisions(edl, {"segments": []}, 25, confirmed_turns=[{"mic": "c", "start": 100.9, "end": 101.3}])


def test_uncertain_three_way_overlap_keeps_all_mics_below_full_gain():
    edl = {"source_map": {mic: {"kind": "mic"} for mic in ["a", "b", "c"]},
           "timeline": [{"source_start": 0, "source_end": 2}]}
    segments = [{"source_id": mic, "start": .2, "end": 1.8, "text": mic} for mic in "abc"]
    mix = build_decisions(edl, {"segments": segments}, 25)
    middle = [next(i for i in entry["intervals"] if i["master_start"] <= 1 < i["master_end"])
              for entry in mix["mics"].values()]
    assert all(SPILL_GAIN < i["gain"] < 1 for i in middle)


def test_conflicting_confirmations_fail_config_validation(tmp_path):
    cfg = make_sources(tmp_path)
    cfg["mic_turns"] = [
        {"mic": "mic-a", "start": 1, "end": 2},
        {"mic": "mic-b", "start": 1.9, "end": 2.2},
    ]
    path = tmp_path / "project.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(ConfigError, match="non-overlapping"):
        load_config(path)


def test_three_mic_comparison_includes_the_third_active_source(monkeypatch):
    tested = set()
    def evidence(_inventory, mic, peer, _time):
        tested.add((mic, peer))
        return {"state": "uncertain"}
    monkeypatch.setattr("podcast_pipeline.mic_mix._audio_evidence", evidence)
    edl = {"source_map": {mic: {"kind": "mic"} for mic in "abc"},
           "timeline": [{"source_start": 0, "source_end": 1}]}
    segments = [{"source_id": mic, "start": 0, "end": 1, "text": mic} for mic in "abc"]
    build_decisions(edl, {"segments": segments}, 25, {"sources": {}})
    assert tested == {(a, b) for a in "abc" for b in "abc" if a != b}


def test_ffprobe_keeps_the_utf8_filename_on_windows(tmp_path):
    path = tmp_path / "嘉宾的领夹麦.wav"
    write_wav(path, [100] * 1600)
    assert ffprobe(path)["format"]["filename"].endswith(path.name)
