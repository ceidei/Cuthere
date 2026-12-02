---
name: cuthere-podcast
description: "Run a complete 25 fps podcast rough-cut workflow with Cuthere: align one logical camera and up to three independent microphones, repair a confirmed microphone turn, produce a timed review draft and rough cut, and create and read back a new Premiere working version."
---

# Cuthere Podcast

Use this skill for a whole podcast episode handled with Cuthere. It is instruction-only and uses the Cuthere source/installed tools. When the user requests setup, reuse working installations and use Cuthere installers for missing components, preserving microphone, shortcut and model settings.

## 1. Locate the real tools

- If this skill stays in the Cuthere repository, the repository root is three levels above this skill folder.
- If it was copied elsewhere, ask the user for the actual Cuthere source/installed directory (or `CUTHERE_HOME`) and verify that directory contains `scripts/podcast_pipeline.py` and `docs/podcast/INSTALL.md`. Locate any install record in its documented per-user location.
- Never guess a global `cuthere` command or use an arbitrary system Python. Read `current_install.json` from the documented per-user location, or follow [INSTALL.md](../../../docs/podcast/INSTALL.md) to discover the installed interpreter and podcast entry.
- For a fresh installation or missing dependencies, follow [WORKBUDDY_REFERENCE.md, installation section](../../../docs/WORKBUDDY_REFERENCE.md#3-安装) and the platform installer plan. Reuse the verified interpreter or establish an isolated runtime through the installer; pass the existing model choice explicitly and match the actual Premiere CEP version. If an authorized source download has already supplied the verified directory, use it without asking the user to repeat the path.

## 2. Read only what the task needs

Start with [QUICKSTART.md](../../../docs/podcast/QUICKSTART.md), then [CONFIG.md](../../../docs/podcast/CONFIG.md) and [AGENT_CONFIG.md](../../../docs/podcast/AGENT_CONFIG.md). Use [LIMITS.md](../../../docs/podcast/LIMITS.md) and [RELEASE_STATUS.md](../../../docs/RELEASE_STATUS.md) for current scope. The WorkBuddy platform page is optional; do not assume its host-specific behavior for another agent.

## 3. Confirm inputs before building

Required: one 25 fps logical camera and one to three microphone recordings. For three independent sources assign A, B and C to verified files and speakers. Use waveform sync and independently verified source/master anchors across recording stops.

The workflow requires video. If the user has a different frame rate, multiple camera angles, or more than three mics, explain the supported input before proceeding and account for every source.

An optional script is a separate input. A `script_path` field alone is not consumed; if script comparison matters, read the script explicitly and label that evidence separately from the transcript.

## 4. Build the first cut

Create a new project config in the user's output area and preserve the source files and existing project. Run validate and run, then inspect sync confidence, coverage for every microphone, transcript uncertainty, and the rough-cut decisions. Keep the source microphone tracks separate.

When the user reports a wrong microphone, locate the whole utterance in the original recordings. Save its confirmed primary microphone and master-time range in [`mic_turns`](../../../docs/podcast/CONFIG.md). Include a confirmed secondary microphone for a real interjection. Preserve the cut at a separate output path, rebuild using the real pipeline, and inspect the rendered stems at the first and last voiced samples. If the cut is missing part of the utterance, restore the original interval before mixing. Listen to the actual result before claiming the repair passed.

Produce a conservative rough cut and the timed review draft (`review-draft.md`, `review-plan.json`, and request files). **Before presenting the draft, actually review it**: prepare every chunk, review each against dialogue/question-answer continuity, repetitions, laughter/overlap, ASR errors and lost context, write one valid response per request, and import the responses through the real protocol. Do not stop after generating review requests, and never mark editorial acceptance yourself. Leave uncertain cuts, overlap, repeats, and low-confidence passages visible. The candidate XML is not a Premiere import; do not describe it as host acceptance.

### Check source clocks, microphone changes and missing dialogue

Use the [podcast audio preflight](../../../docs/podcast/PREFLIGHT.md) before presenting a new candidate or revised rough cut. Obtain microphone anchors independently for each camera part, especially on either side of a recording gap. Read back the actual source ranges. Protect a confirmed speaker's whole utterance through its last word using the applied gain or routing. Check raw microphone audio across each skipped interval. Record spoken material missing from the merged transcript in the review draft, and keep unapproved cuts visible as unresolved. Run the preflight with this evidence and review the actual exports around failures and user-reported seams.

## 5. Turn the user's draft edits into checked decisions

The user may annotate the readable draft beside paragraph IDs/timecodes or save an annotated copy. Preserve every supplied ID and timecode; never renumber or invent IDs. Supported human edits are **keep/remove/restore original segments and correction of transcription text**. Do not claim edit types that the installed runtime does not support.

Map each requested keep/remove/restore or transcript correction to an explicit checked decision, run the review apply/rebuild path on a new output version, and re-verify the rebuilt candidate. Do not merely rewrite the draft text.

Reject or repair missing segments, stale bindings, out-of-range ranges, source mismatches, and overlapping or incomplete split coverage. Preserve technical findings through review import; a model's reviewed status must not clear a current technical blocker. Keep `accepted: false` unless the user makes the editorial acceptance decision.

Keep the dialogue transcript and the note/review transcript distinct: the timed episode transcript is editing evidence; a recorded note's transcript is the user's instruction and may need correction before use.

## 6. Premiere previews, notes, and child revisions

For live preview, note ingestion and rollback commands, read the relevant sections of [WORKBUDDY_REFERENCE.md](../../../docs/WORKBUDDY_REFERENCE.md) and [AGENT_WORKFLOW.md](../../../docs/AGENT_WORKFLOW.md).

Create a new working Premiere project/sequence; never overwrite the parent. Use the guarded live preview path and require actual host readback for the imported sequence and media. `preview mock`, a candidate XML, or a command exit code is not live host verification.

For a precise voice note, confirm the active project/sequence identity and range, then build a child candidate in a new directory. Apply notes together for one parent; never stack separately positioned old-coordinate candidates. After a real import, read back the child, compare media/duration, and keep the actual child checkpoint for rollback. Explain that a parent checkpoint rollback is not a child edit unless the live host actually restored that state.

## 7. Preserve user authority

Continue under the user's existing authorization for this project. Do not add blanket permission pauses, background automation, extra scheduled tasks, or silent uploads. Ask only for genuinely missing inputs or subjective editorial choices. Keep source media, original projects, and original audio read-only; report every result with its uncertainty and receipt path.

## Quick checklist

- Inputs: one 25 fps logical camera, video files, independent microphones with verified A/B/C roles when three are present.
- Config: new output area, original project untouched, model/transcript location explicit.
- Draft: timed, segment IDs intact, uncertainty visible, candidate XML not called a host import.
- Audio preflight: per-part source ranges, whole protected utterances and independently checked omissions.
- Revision: decisions checked, coverage complete, no stale hashes, technical findings retained.
- Premiere: new sequence, actual readback, media comparison, child checkpoint retained.
- Handoff: result, uncertainty and receipt path for every note; no silent deletion.

## Stop conditions

Stop and report instead of guessing when the tool directory, installed interpreter, input media, camera/mic role, project identity, or current candidate binding cannot be verified. Do not install dependencies into a system Python or use a mock preview as evidence.
