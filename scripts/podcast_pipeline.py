#!/usr/bin/env python3
"""Executable entry for the Cut Here podcast rough-cut pipeline."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from podcast_pipeline.config import ConfigError, load_config
from podcast_pipeline.pipeline import run, status
from podcast_pipeline.cuthere_notes import import_note
from podcast_pipeline.verify import verify
from podcast_pipeline.publish import publish
from podcast_pipeline.preview import preview_import
from podcast_pipeline.host_preview import live_preview
from podcast_pipeline.preview_lineage import reviewed_transfer
from podcast_pipeline.review_preflight import preflight
from podcast_pipeline.review_protocol import apply_decisions, import_review, prepare_review
from podcast_pipeline.opinions import (apply as apply_opinion, apply_batch as apply_opinion_batch,
                                       batch_dry_run, dry_run as opinion_dry_run,
                                       ingest_note, register_target, load_target,
                                       resolve_note, rollback as opinion_rollback)


def template() -> dict:
    return {
        "schema_version": "podcast-project/1.0",
        "project": {"id": "episode-001", "fps": 25, "sequence_name": "EP001_ROUGH",
                    "language": "zh", "script_path": ""},
        "cameras": [{"id": "cam-a", "path": "media/camera-a.mp4"}],
        "mics": [{"id": "mic-a", "role": "A", "path": "media/mic-a.wav", "speaker": "Speaker A"},
                 {"id": "mic-b", "role": "B", "path": "media/mic-b.wav", "speaker": "Speaker B"}],
        "sync": {"max_offset_seconds": 180, "drift_window_seconds": 60, "min_confidence": 0.35},
        "transcript": {"provider": "faster_whisper", "model_path": "/path/to/local/faster-whisper-small",
                       "language": "zh", "beam_size": 5, "allow_download": False},
        "review": {"agent": {"kind": "none"}, "max_delete_ratio": 0.35, "require_agent": False},
        "output": {"dir": "output", "sequence_name": "EP001_ROUGH", "keep_source_files": True},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cut Here podcast pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="write a project template")
    init.add_argument("path", nargs="?", type=Path)
    init.add_argument("--output", dest="output", type=Path)
    init.add_argument("--force", action="store_true")
    run_p = sub.add_parser("run", help="run or resume the pipeline")
    run_p.add_argument("--config", type=Path, required=True)
    run_p.add_argument("--force", action="store_true")
    run_p.add_argument("--reuse-from", type=Path,
                       help="reuse immutable inventory/sync/transcript artifacts from a prior output")
    status_p = sub.add_parser("status", help="show cached stage status")
    status_p.add_argument("--config", type=Path, required=True)
    validate_p = sub.add_parser("validate", help="validate a project config")
    validate_p.add_argument("--config", type=Path, required=True)
    note_p = sub.add_parser("import-note", help="attach an existing Cut Here note read-only")
    note_p.add_argument("--config", type=Path, required=True)
    note_p.add_argument("--note", type=Path, required=True)
    verify_p = sub.add_parser("verify", help="structural verify the generated XML")
    verify_p.add_argument("--config", type=Path, required=True)
    review_p = sub.add_parser("review", help="prepare/import/apply automatic edit review")
    review_sub = review_p.add_subparsers(dest="review_command", required=True)
    rpf = review_sub.add_parser("preflight", help="check source clocks, protected turns and omitted speech")
    rpf.add_argument("--evidence", type=Path, required=True)
    rp = review_sub.add_parser("prepare", help="write chunk requests and readable draft")
    rp.add_argument("--config", type=Path, required=True)
    rp.add_argument("--max-segments", type=int, default=500)
    rp.add_argument("--max-chars", type=int, default=18000)
    ri = review_sub.add_parser("import", help="validate agent response JSON files")
    ri.add_argument("--config", type=Path, required=True)
    ri.add_argument("--responses", type=Path, required=True)
    ra = review_sub.add_parser("apply", help="apply readable decisions to a new candidate")
    ra.add_argument("--config", type=Path, required=True)
    ra.add_argument("--decisions", type=Path, required=True)
    opinion_p = sub.add_parser("opinion", help="Cut Here saved note -> explicit child edit")
    opinion_sub = opinion_p.add_subparsers(dest="opinion_command", required=True)
    ot = opinion_sub.add_parser("register-target", help="register frozen candidate target identity")
    ot.add_argument("--config", type=Path, required=True)
    ot.add_argument("--target", type=Path, required=True)
    oth = opinion_sub.add_parser("target-from-receipt", help="register a target from a live Premiere receipt")
    oth.add_argument("--config", type=Path, required=True)
    oth.add_argument("--project", type=Path, required=True)
    oth.add_argument("--sequence-id", required=True)
    oth.add_argument("--target", type=Path, required=True)
    oi = opinion_sub.add_parser("ingest", help="read and validate a saved note")
    oi.add_argument("--note", type=Path, required=True)
    oi.add_argument("--project-id")
    oi.add_argument("--sequence-id")
    oi.add_argument("--fps", type=int)
    orr = opinion_sub.add_parser("resolve", help="map a note to bounded explicit operations")
    orr.add_argument("--config", type=Path, required=True)
    orr.add_argument("--note", type=Path, required=True)
    orr.add_argument("--instruction")
    od = opinion_sub.add_parser("dry-run", help="show normalized operations without changing files")
    od.add_argument("--config", type=Path, required=True)
    od.add_argument("--note", type=Path, required=True)
    od.add_argument("--instruction")
    oa = opinion_sub.add_parser("apply", help="apply a dry-run to a new child version")
    oa.add_argument("--config", type=Path, required=True)
    oa.add_argument("--dry-run", type=Path, required=True)
    oa.add_argument("--child", type=Path, required=True)
    ob = opinion_sub.add_parser("batch", help="compose multiple notes on one frozen parent")
    ob.add_argument("--config", type=Path, required=True)
    ob.add_argument("--notes", type=Path, required=True, help="JSON list of note paths")
    ob.add_argument("--instruction")
    oba = opinion_sub.add_parser("batch-apply", help="apply a batch dry-run to one child")
    oba.add_argument("--config", type=Path, required=True)
    oba.add_argument("--batch", type=Path, required=True)
    oba.add_argument("--child", type=Path, required=True)
    orb = opinion_sub.add_parser("rollback", help="return the preserved parent for a child")
    orb.add_argument("--child", type=Path, required=True)
    preview_p = sub.add_parser("preview", help="technically guarded Premiere preview import (mock host)")
    preview_sub = preview_p.add_subparsers(dest="preview_command", required=True)
    pm = preview_sub.add_parser("mock", help="validate and return a mock host receipt")
    pm.add_argument("--config", type=Path, required=True)
    pf = preview_sub.add_parser("frozen", help="create a new preview from frozen facts and an immutable review")
    pf.add_argument("--frozen", type=Path, required=True)
    pf.add_argument("--review-generation", type=Path, required=True)
    pf.add_argument("--output", type=Path, required=True)
    pf.add_argument("--sequence-name", required=True)
    pl = preview_sub.add_parser("live", help="guarded live Premiere preview through CEP")
    pl.add_argument("--config", type=Path, required=True)
    pl.add_argument("--expected-project", type=Path, required=True)
    pl.add_argument("--working-project", type=Path, required=True)
    pl.add_argument("--job", type=Path, required=True)
    pl.add_argument("--position-ticks", default="0")
    pub = sub.add_parser("publish", help="import/save/read back through the CEP bridge")
    pub.add_argument("--xml", type=Path, required=True)
    pub.add_argument("--sequence", required=True)
    pub.add_argument("--expected-project", type=Path, required=True)
    pub.add_argument("--working-project", type=Path, required=True)
    pub.add_argument("--job", type=Path, required=True)
    pub.add_argument("--review", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            path = args.path or args.output
            if path is None:
                raise ConfigError("init requires PATH or --output")
            if path.exists() and not args.force:
                raise ConfigError(f"refusing to overwrite {path}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(template(), ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
            print(path)
            return 0
        if args.command == "validate":
            cfg = load_config(args.config)
            print(json.dumps({"ok": True, "config": cfg["_config_path"]}, ensure_ascii=False, indent=2))
            return 0
        if args.command == "status":
            print(json.dumps(status(args.config), ensure_ascii=False, indent=2))
            return 0
        if args.command == "import-note":
            cfg = load_config(args.config)
            print(json.dumps(import_note(cfg, args.note), ensure_ascii=False, indent=2))
            return 0
        if args.command == "verify":
            print(json.dumps(verify(args.config), ensure_ascii=False, indent=2))
            return 0
        if args.command == "review":
            if args.review_command == "preflight":
                report = preflight(args.evidence)
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return 1 if report["issues"] else 0
            if args.review_command == "prepare":
                print(json.dumps(prepare_review(args.config, max_segments=args.max_segments,
                                                max_chars=args.max_chars),
                                 ensure_ascii=False, indent=2))
                return 0
            if args.review_command == "import":
                print(json.dumps(import_review(args.config, args.responses),
                                 ensure_ascii=False, indent=2))
                return 0
            if args.review_command == "apply":
                print(json.dumps(apply_decisions(args.config, args.decisions),
                                 ensure_ascii=False, indent=2))
                return 0
        if args.command == "opinion":
            if args.opinion_command == "ingest":
                print(json.dumps(ingest_note(args.note, expected_project_id=args.project_id,
                                             expected_sequence_id=args.sequence_id,
                                             expected_fps=args.fps),
                                 ensure_ascii=False, indent=2))
                return 0
            if args.opinion_command == "target-from-receipt":
                cfg = load_config(args.config)
                from podcast_pipeline.opinions import register_host_target
                result = register_host_target(cfg, args.target, expected_project=args.project,
                                              sequence_id=args.sequence_id)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0
            if args.opinion_command == "register-target":
                cfg = load_config(args.config)
                print(json.dumps(register_target(cfg, args.target), ensure_ascii=False, indent=2))
                return 0
            if args.opinion_command == "resolve":
                cfg = load_config(args.config)
                target = load_target(cfg)
                note = ingest_note(args.note, expected_project_id=target["project_id"],
                                   expected_sequence_id=target["sequence_id"],
                                   expected_fps=target["fps"])
                print(json.dumps(resolve_note(cfg, note, args.instruction),
                                 ensure_ascii=False, indent=2))
                return 0
            if args.opinion_command == "dry-run":
                cfg = load_config(args.config)
                target = load_target(cfg)
                note = ingest_note(args.note, expected_project_id=target["project_id"],
                                   expected_sequence_id=target["sequence_id"],
                                   expected_fps=target["fps"])
                resolution = resolve_note(cfg, note, args.instruction)
                print(json.dumps(opinion_dry_run(cfg, resolution), ensure_ascii=False, indent=2))
                return 0
            if args.opinion_command == "apply":
                dry = json.loads(args.dry_run.read_text(encoding="utf-8-sig"))
                print(json.dumps(apply_opinion(args.config, dry, child_dir=args.child),
                                 ensure_ascii=False, indent=2))
                return 0
            if args.opinion_command == "batch":
                cfg = load_config(args.config)
                target = load_target(cfg)
                notes = json.loads(args.notes.read_text(encoding="utf-8-sig"))
                runs = []
                for note_path in notes:
                    note = ingest_note(note_path, expected_project_id=target["project_id"],
                                       expected_sequence_id=target["sequence_id"],
                                       expected_fps=target["fps"])
                    resolution = resolve_note(cfg, note, args.instruction)
                    runs.append(opinion_dry_run(cfg, resolution))
                print(json.dumps(batch_dry_run(cfg, runs), ensure_ascii=False, indent=2))
                return 0
            if args.opinion_command == "batch-apply":
                batch = json.loads(args.batch.read_text(encoding="utf-8-sig"))
                print(json.dumps(apply_opinion_batch(args.config, batch, child_dir=args.child),
                                 ensure_ascii=False, indent=2))
                return 0
            if args.opinion_command == "rollback":
                print(json.dumps(opinion_rollback(args.child), ensure_ascii=False, indent=2))
                return 0
        if args.command == "preview":
            if args.preview_command == "mock":
                cfg = load_config(args.config)
                print(json.dumps(preview_import(cfg, host="mock"), ensure_ascii=False, indent=2))
                return 0
            if args.preview_command == "frozen":
                result = reviewed_transfer(args.frozen, args.review_generation,
                                           args.output, sequence_name=args.sequence_name)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0
            if args.preview_command == "live":
                print(json.dumps(live_preview(args.config,
                                              expected_project=args.expected_project,
                                              working_project=args.working_project,
                                              job=args.job,
                                              position_ticks=args.position_ticks),
                                 ensure_ascii=False, indent=2))
                return 0
        if args.command == "publish":
            print(json.dumps(publish(args.xml, args.sequence, args.expected_project,
                                     args.working_project, args.job, args.review),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "run":
            result = run(args.config, force=args.force, reuse_from=args.reuse_from)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
    except (ConfigError, FileNotFoundError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
