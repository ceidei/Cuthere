# Podcast audio preflight

Use this check before handing over a rough cut or a revised preview. It checks recorded evidence for three failures: a stale source offset when recording resumes, a main microphone change inside a confirmed utterance, and speech omitted from the transcript-driven edit. It is part of the Cut Here podcast skill for any supported local assistant.

1. **Check the source clock.** Match each camera part to the microphone recordings using the audio waveform. Probe on either side of each pause or restart. Record the microphone's original source time at the start of each part. Verify the audio actually read by the candidate and split any source read at its part boundary. If the camera has stopped while the microphone is still running, retain the original microphone time for that material and review its disposition separately.
2. **Protect complete utterances.** Start with one confirmed voice sample for each used microphone and the turns the user flagged. Use the actual primary-microphone intervals after transitions. Check from the first sound through the end of the last word. An ASR block can include a reply from another person or split one utterance across blocks. Place a microphone change at a confirmed speaker change. Leave uncertainty and genuine overlaps available for listening.
3. **Inspect the skipped audio.** Sweep the skipped source intervals using each raw microphone and an independent transcript or voice activity detector. Listen around the cuts and include all credible speech in those intervals, even if the merged transcript omitted it. Record any explicit decision to delete it. If coverage is uncertain, keep the original range for the next candidate or list it as a blocker.

Save the evidence separately from the source project. All `start` and `end` fields use the same candidate's source/master clock in seconds. All `source_start` and `source_end` fields use the microphone file clock in seconds. Resolve edited timeline times back to source/master time before writing them.

| JSON field | Contents |
| --- | --- |
| `fps` | `25` |
| `pieces` | Part objects with `id`, `start`, `end` and `mics`. The `mics` object is keyed by microphone ID. Each entry has `source_start` at the part start and an optional `rate` (default 1). |
| `reads` | Actual read intervals with `piece`, `mic`, `start`, `end`, `source_start` and `source_end`. Take these from the candidate's render or readback, independently of the expected anchors. |
| `routes` | Applied primary microphone intervals with `mic`, `start` and `end`. Lower-gain room and overlap pickup is separate from the primary microphone. |
| `protected_turns` | Confirmed utterances with `id`, `mic`, `start` and `end`. Include the last voiced word in the interval. Use confirmed turns without a competing primary speaker. |
| `source_speech` | Independently checked utterances with `id`, `start` and `end`. Use an empty list if the source review found no speech in any skipped interval. For an approved omission, set `disposition` to `approved_delete` or `approved_no_picture` and include the approval reference in `decision`. |

Run with the project's installed interpreter:

    python scripts/podcast_pipeline.py review preflight --evidence ./work/audio-evidence.json

The command returns `PASS` with exit 0 or `FAIL` with exit 1 for inconsistent evidence. An unreadable input is a CLI error. The agent collects timing, routing and speech evidence from real audio and reads back the actual export. Keep the evidence, findings and candidate version together. Listening review and Premiere host acceptance remain separate checks.

The workflow supports one logical 25 fps camera and up to three independent microphones. Use [confirmed turns](CONFIG.md) to apply repairs and recheck the actual stems.
