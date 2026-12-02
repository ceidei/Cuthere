# Edit a podcast with Cut Here

The workflow is analysis → rough-cut draft → agent review → new Premiere preview → recorded notes → revised child version. A local agent can run the commands and keep the parameters, hashes and receipts together.

## 1. Configure a new project

Use the [installed interpreter and entry](INSTALL.md). In examples below, `python scripts/podcast_pipeline.py` stands for those two paths.

```text
python scripts/podcast_pipeline.py init ./podcast/project.json
```

Before running, fill in the camera/microphone paths, output directory, and an existing local model directory or precomputed transcripts. Use one logical camera angle, optionally split across files, and one to three microphones. The project must be 25 fps. For a microphone repair, enter the confirmed spans under `mic_turns` and use a new output directory. See [configuration](CONFIG.md) and the [example file](../../examples/podcast/project.example.json).

```text
python scripts/podcast_pipeline.py validate --config ./podcast/project.json
python scripts/podcast_pipeline.py run --config ./podcast/project.json
python scripts/podcast_pipeline.py verify --config ./podcast/project.json
```

Inspect sync confidence, audio coverage, transcript uncertainties and `edl.json` before using the candidate. Generated files live under the configured `output.dir`. Unchanged analysis can be cached and reused.

Before presenting a rough cut, run the [audio preflight](PREFLIGHT.md) against its actual source ranges, protected utterances and skipped intervals. Repeat it for the rebuilt version when the edit changes.

## 2. Review the text editing draft

```text
python scripts/podcast_pipeline.py review prepare --config ./podcast/project.json
```

Give the generated `review-plan.json`, `review-draft.md` and `review-requests/request-*.json` to your agent. Ask it to check question/answer continuity, meaning lost by deletion, overlap, repeated material and unclear transcription, with evidence tied to the supplied segment IDs. The agent writes one `response-*.json` per request into a response folder. See the [review protocol](AGENT_CONFIG.md).

```text
python scripts/podcast_pipeline.py review import --config ./podcast/project.json --responses ./responses
```

Read the imported findings. If changing the edit, use the generated `review-decisions-template.json` to write explicit decisions with the original bindings and segment IDs. Save it as a separate file, then apply and rebuild:

```text
python scripts/podcast_pipeline.py review apply --config ./podcast/project.json --decisions ./podcast/decisions.json
python scripts/podcast_pipeline.py run --config ./podcast/project.json
python scripts/podcast_pipeline.py verify --config ./podcast/project.json
```

A rebuilt candidate needs review tied to its current content. Keep the prior candidate in a separate output/version directory when comparing revisions. A technical `PASS` is not a semantic or listening approval; unresolved findings remain visible.

## 3. Create a Premiere preview

Save the intended source project and open the Cut Here panel. Replace the example paths with the actual saved project, new work-copy path and unused job directory:

```text
python scripts/podcast_pipeline.py preview live --config ./podcast/project.json --expected-project ./source.prproj --working-project ./work/preview.prproj --job ./work/preview-job
```

The current candidate must have matching technical/review bindings. The command saves a new working copy, imports and activates a sequence, and reads it back. `needs_review` can remain on a preview; this is not final editorial approval. `preview mock` is a fixture path and never establishes a real Premiere result.

For an immutable previously reviewed candidate, `preview frozen --frozen DIR --review-generation DIR --output NEW_DIR --sequence-name NAME` creates a separately placed preview without re-running analysis. The two inputs must retain the matching original review bindings.

## 4. Record notes and create a child revision

Register the actual imported target using its saved project path and live sequence ID:

```text
python scripts/podcast_pipeline.py opinion target-from-receipt --config ./podcast/project.json --project ./work/preview.prproj --sequence-id ACTUAL_SEQUENCE_ID --target ./podcast/target.json
```

Keep the panel open. Record with F8 on Windows, Right Option on Mac, your custom key, or the panel button. Listen back and save any text correction. Send the batch and use its verified note paths. The target and notes must share the actual Premiere document/sequence identity and the current candidate content.

```text
python scripts/podcast_pipeline.py opinion ingest --note ./note.json
python scripts/podcast_pipeline.py opinion dry-run --config ./podcast/project.json --note ./note.json
```

Save and inspect the dry-run JSON. Then pass that file to the child command using a new directory:

```text
python scripts/podcast_pipeline.py opinion apply --config ./podcast/project.json --dry-run ./opinion-plan.json --child ./work/revision-01
```

This builds a child candidate; it is not yet a Premiere edit. Review and import the child's current artifacts through the guarded preview/roundtrip workflow. For several notes on one parent, use `opinion batch` and `batch-apply` so their positions are composed together. Do not apply separate old-coordinate candidates on top of one another.

## 5. Verify and restore

Inspect the new sequence and affected media, along with the readback receipt. To restore a host checkpoint, use the review router's `roundtrip rollback --job JOB`, or `python scripts/premiere_roundtrip.py rollback --job JOB`. `opinion rollback --child DIR` returns a preserved parent reference; it does not by itself restore Premiere.

`PUBLISHED_PENDING_MEDIA_PROOF` means the structural content matched but a duration/metadata difference still needs media inspection. It is not a complete verification result. Do not overwrite originals or interpret a candidate XML, mock response or successful process exit as a host acceptance.
