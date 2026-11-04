# Tests and compatibility

Current candidate: **1.1.0-alpha.9 (experimental)**. Stable release: **1.0.1 (Windows)**. Record reviewed: **2026-11-05**.

## Current evidence (alpha.9)

| Area | Verified scope | Remaining scope |
|---|---|---|
| Windows / WorkBuddy sample | Windows 11, Premiere Pro 25.6.4, Python 3.11, WorkBuddy 5.9.3 / GLM-5.3-Flash; a real-media 180-second, 25 fps, one-logical-camera, independent A/B-microphone sample; a new isolated Python 3.11 environment with 27 pinned dependencies; automatic alignment, rough cut, local ASR and three text-review chunks; a real F8-driven 5–6 second linked A/V range removal; final child 4199 frames (parent 4224), 1V2A/24 clips; 191 records and 18 findings (14 model + 4 technical), `accepted:false` | Editorial listening/content judgment remains with the user |
| Windows Premiere | Actual import/readback checked every frame, both actual 24-bit PCM streams compared with the retained parent, and an actual checkpoint rollback reached `ROLLED_BACK_VERIFIED`; technical findings survived the review import | A clean installation of the current public panel, a clean-install full GUI flow, and ASR accuracy are not validated |
| Existing panel | An existing panel installation exercised the physical key, recording, automatic save, positioning and note handoff | Independent clean-install validation of the public panel |
| Clean isolated install | Command-line dependencies installed into a new isolated Python 3.11 environment; all 27 pinned dependencies resolved | Not equivalent to a clean panel/CEP/recording-device/permission installation |
| Local automation | Pre-release full local regression: 459 Python tests, 67 subtests, 31 Node tests and the bridge contract passed; source-manifest and Windows actual pip entry checks passed | Source regression/install-entry only; not a device or host acceptance |
| Intel Mac | Historical **alpha.8** record only: macOS 13.7.8, Premiere Pro 2024 24.3; physical key, nonzero microphone capture, automated actual-CEP correction/save, one-second edit, readback and rollback | alpha.9 has no new Intel Mac hardware retest; one historical machine does not establish all Macs |
| Apple silicon | Automated CI results are linked from [GitHub Actions](https://github.com/ceidei/cuthere/actions) and each release record; alpha.9 has no new physical test | Physical microphone/key/Premiere acceptance: not performed |

A saved recording, a correct transcript, a structural readback and editorial approval are distinct results. This sample is not a full episode and does not cover all hardware or Macs; alpha.9 has no new physical Mac test, and the Mac records below are historical alpha.8 evidence. The sample's ASR contains homophone errors; original speech is retained, and accurate transcription or user manual correction is not claimed. The 5–6 second cut is a mechanism test, not editing advice.

The automated results for each release commit are available in [GitHub Actions](https://github.com/ceidei/cuthere/actions). Automated panel interaction is distinct from a user click and does not establish transcription accuracy. The structured record is [VALIDATION.json](../../VALIDATION.json).

## Compatibility

- Podcast pipeline: 25 fps, one logical camera angle with optional parts, one or two microphones.
- macOS profiles: Apple silicon on macOS 14+, or conditional Intel on macOS 13+; one tested Intel machine does not establish all hardware compatibility. alpha.9 has no new physical Mac test.
- macOS key monitoring observes keys; another app can also respond. Fn/Globe and Escape cannot be bound. Windows has additional key restrictions.
- Other frame rates, multicam, nested sequences, retiming and complex effects require separate verification.
- The alpha.9 WorkBuddy record is in the table above; see this page and [GitHub Actions](https://github.com/ceidei/cuthere/actions) for the full scope and history.
- WorkBuddy/Hermes and other local agents can use the interface; each product's tested scope is recorded separately.

See [Mac setup](../MACOS.md), [podcast limits](../podcast/LIMITS.md), and [development tests](DEVELOPMENT.md).

## Historical Windows acceptance

The full 1.0.0 recording/edit test used a real F8 note on Windows and a 25 fps fixture. Deleting 5–6 seconds changed a 12-second/300-frame sequence to 11 seconds/275 frames. New-project import/readback, exported picture/audio checks and checkpoint restore passed. 1.0.1 verified interface, installation and connection; it did not repeat that entire recording/edit run.

## Historical alpha.8 evidence

The alpha.8 records are kept as history and do not establish a new alpha.9 Mac or full-episode acceptance:

- Intel Mac: macOS 13.7.8, Premiere Pro 2024 24.3; physical key, microphone capture, save and positioning; a copied take exercised actual-CEP automated correction/save, target binding, a one-second edit, readback and rollback.
- Windows Premiere: Premiere Pro 25.6.4; new working-sequence import/readback, synthetic bounded edits, 48 kHz/24-bit media and rendered tail checks.
- Local automation: the then-recorded 430 Python tests, 56 subtests, 31 Node tests and lifecycle contract; Windows isolated install/restore transactions.
- Apple silicon: historical arm64 CI; no physical microphone/key/Premiere acceptance.

## Historical alpha.6 CI

Commit [03dd0ded](https://github.com/ceidei/cuthere/commit/03dd0dedb8e4b6acb26f406063efb84b3e2adf4c) has [Windows](https://github.com/ceidei/cuthere/actions/runs/39560295016) and [macOS arm64](https://github.com/ceidei/cuthere/actions/runs/39560295086) runs: 299 Python tests, 54 subtests and 25 Node tests; the Mac run also covered native imports and 48 sandboxed installer checks. These are earlier-release results, not CI results for the current candidate or physical Mac acceptance.
