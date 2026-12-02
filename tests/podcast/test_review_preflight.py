import json

import pytest

from scripts.podcast_pipeline import main


@pytest.fixture
def evidence():
    return {
        "fps": 25,
        "pieces": [
            {"id": "first", "start": 0, "end": 80, "mics": {"A": {"source_start": 18}, "B": {"source_start": 9}}},
            {"id": "second", "start": 80, "end": 160, "mics": {"A": {"source_start": 489}}},
        ],
        "reads": [
            {"piece": "first", "mic": "A", "start": 10, "end": 11, "source_start": 28, "source_end": 29},
            {"piece": "first", "mic": "B", "start": 11, "end": 15, "source_start": 20, "source_end": 24},
            {"piece": "second", "mic": "A", "start": 85, "end": 92, "source_start": 494, "source_end": 501},
        ],
        "routes": [{"mic": "A", "start": 10, "end": 11}, {"mic": "B", "start": 11, "end": 15}],
        "protected_turns": [
            {"id": "host", "mic": "A", "start": 10.1, "end": 10.9},
            {"id": "guest", "mic": "B", "start": 11.1, "end": 14.9},
        ],
        "source_speech": [{"id": "bridge", "start": 89.0, "end": 91.0}],
    }


def cli(evidence, tmp_path, capsys):
    path = tmp_path / "audio-evidence.json"
    path.write_text(json.dumps(evidence), encoding="utf-8")
    exit_code = main(["review", "preflight", "--evidence", str(path)])
    return exit_code, json.loads(capsys.readouterr().out)


def test_consistent_evidence_passes(evidence, tmp_path, capsys):
    assert cli(evidence, tmp_path, capsys) == (0, {"status": "PASS", "issues": []})


def test_no_speech_in_skipped_intervals_is_valid(evidence, tmp_path, capsys):
    evidence["source_speech"] = []
    assert cli(evidence, tmp_path, capsys) == (0, {"status": "PASS", "issues": []})


def test_reused_opening_offset_fails_after_recording_gap(evidence, tmp_path, capsys):
    evidence["reads"][-1].update(source_start=103, source_end=110)
    code, report = cli(evidence, tmp_path, capsys)
    assert code == 1
    assert [issue["code"] for issue in report["issues"]] == ["source_clock", "source_clock"]


def test_wrong_mic_at_last_word_fails_even_if_midpoint_is_correct(evidence, tmp_path, capsys):
    evidence["routes"][-1]["end"] = 14.8
    evidence["routes"].append({"mic": "A", "start": 14.8, "end": 15})
    code, report = cli(evidence, tmp_path, capsys)
    assert code == 1
    assert [issue["code"] for issue in report["issues"]] == ["primary_mic"]


def test_primary_route_cannot_substitute_for_a_missing_audio_read(evidence, tmp_path, capsys):
    evidence["reads"][1].update(end=14.5, source_end=23.5)
    code, report = cli(evidence, tmp_path, capsys)
    assert code == 1
    assert [issue["code"] for issue in report["issues"]] == ["primary_mic"]


def test_speech_missing_from_the_edit_requires_an_explicit_decision(evidence, tmp_path, capsys):
    evidence["reads"][-1].update(end=88, source_end=497)
    evidence["source_speech"][0].update(disposition="approved_delete", decision=None)
    code, report = cli(evidence, tmp_path, capsys)
    assert code == 1
    assert [issue["code"] for issue in report["issues"]] == ["missing_speech"]
    evidence["source_speech"][0]["decision"] = "approved-edit-1"
    assert cli(evidence, tmp_path, capsys) == (0, {"status": "PASS", "issues": []})


def test_invalid_timing_cannot_pass(evidence, tmp_path, capsys):
    evidence["reads"][-1]["source_end"] = float("nan")
    code, report = cli(evidence, tmp_path, capsys)
    assert code == 1
    assert [issue["code"] for issue in report["issues"]] == ["invalid_evidence"]
