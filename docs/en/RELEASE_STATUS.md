# Tests and compatibility

Current candidate: **1.1.0-alpha.7 (experimental)**. Stable release: **1.0.1 (Windows)**. Record reviewed: **2026-11-04**.

## Current evidence

| Area | Verified scope | Remaining scope |
|---|---|---|
| Intel Mac | macOS 13.7.8, Premiere Pro 2024 24.3; physical recording key, nonzero microphone capture, save and positioning; a copied take exercised actual-CEP automated correction/save, target binding, one-second edit, readback and rollback | Physical capture and automated panel actions are separate scopes; transcription accuracy and all Mac hardware are not guaranteed |
| Windows Premiere | Premiere Pro 25.6.4; new working sequence import/readback and synthetic bounded edits; 48 kHz/24-bit media and rendered tail checks | Fresh physical capture with every change of the current candidate is not claimed |
| Local automated checks | Recorded source regression: 426 Python tests, 54 subtests, 31 Node tests and lifecycle contract; Windows isolated install/restore transactions | Platform archives have file manifests and SHA-256; isolated installation checks do not establish microphone acceptance on every machine |
| Apple silicon | Historical arm64 CI on an earlier release tree | Physical microphone/key/Premiere acceptance is not performed; automated results are attached to each release commit |

A saved recording, a correct transcript, a structural readback and editorial approval are distinct results. The real Mac take contained recognition errors and is not evidence of accurate transcription. Uncertain drafts need review/correction.

The automated results for each release commit are available in [GitHub Actions](https://github.com/ceidei/cuthere/actions). Automated panel interaction is distinct from a user click and does not establish transcription accuracy. The structured record is [VALIDATION.json](../../VALIDATION.json).

## Compatibility

- Podcast pipeline: 25 fps, one logical camera angle with optional parts, one or two microphones.
- macOS profiles: Apple silicon on macOS 14+, or conditional Intel on macOS 13+; one tested Intel machine does not establish all hardware compatibility.
- macOS key monitoring observes keys; another app can also respond. Fn/Globe and Escape cannot be bound. Windows has additional key restrictions.
- Other frame rates, multicam, nested sequences, retiming and complex effects require separate verification.
- WorkBuddy/Hermes and other local agents can use the interface; full end-to-end acceptance for every agent product is not claimed.

See [Mac setup](../MACOS.md), [podcast limits](../podcast/LIMITS.md), and [development tests](DEVELOPMENT.md).

## Historical Windows acceptance

The full 1.0.0 recording/edit test used a real F8 note on Windows and a 25 fps fixture. Deleting 5–6 seconds changed a 12-second/300-frame sequence to 11 seconds/275 frames. New-project import/readback, exported picture/audio checks and checkpoint restore passed. 1.0.1 verified interface, installation and connection; it did not repeat that entire recording/edit run.

## Historical alpha.6 CI

Commit [03dd0ded](https://github.com/ceidei/cuthere/commit/03dd0dedb8e4b6acb26f406063efb84b3e2adf4c) has [Windows](https://github.com/ceidei/cuthere/actions/runs/39560295016) and [macOS arm64](https://github.com/ceidei/cuthere/actions/runs/39560295086) runs: 299 Python tests, 54 subtests and 25 Node tests; the Mac run also covered native imports and 48 sandboxed installer checks. These are earlier-release results, not CI results for the current candidate or physical Mac acceptance.
