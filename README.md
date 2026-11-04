# Cuthere · 剪这儿

**Rough-cut a podcast, review the editing draft, then say what to change in Premiere.**

Hold the recording shortcut while you watch the cut and speak. Cuthere keeps the recording, the transcript and the exact timeline position together, then hands the batch to a local coding agent that plans the change, builds a new sequence and reads the result back from Premiere.

Current version: **1.1.0-alpha.9 (experimental)**. Windows **1.0.1** remains the stable release. The alpha.9 validation is a real-media 180-second Windows sample at 25 fps with one camera and independent A/B microphones; it used the existing installed panel, while clean command-line installation is recorded separately. A physical Mac workflow has been exercised on real Mac hardware in the historical alpha.8 record; alpha.9 adds no new Mac test. Recognition errors and editorial choices still require human review. See the [test record](docs/en/RELEASE_STATUS.md) for exact scopes.
[Windows stable](https://github.com/ceidei/cuthere/releases/latest) · [Podcast preview · Windows / macOS](https://github.com/ceidei/cuthere/releases/tag/v1.1.0-alpha.9) · [Tests and compatibility](docs/en/RELEASE_STATUS.md) · [中文说明](README.zh-CN.md)

## Features

- **Podcast rough cut**: align one camera and one or two microphones, retain A/B speech evidence, and build an editable keep/remove plan.
- **Automatic text-draft review**: give a local agent timed utterances and editing context, validate its responses, and retain unresolved findings.

- **Comment while watching**: hold-to-record, release to save; a note is tied to the playhead, the selected clips or an in/out range.
- **Your own recording key**: **F8** on Windows and **Right Option** on macOS by default, or any supported function key, letter, digit or modifier combination. Change it in the panel or from a local agent (`cuthere shortcut set ...`); both use one saved setting.
- **Transcribe locally**: speech becomes text on your own machine, with playback and manual corrections.
- **Hand a batch to an agent**: every note keeps its audio, text and position so they can be processed together.
- **Edit per note**: the agent combines the project, the relevant media and the context to plan changes and calls editing tools to produce a new version.
- **Keep the original cut**: work happens in a new working project and sequence, with read-back checks and rollback.

Notes can concern sound, picture or the relationship between them. What can actually be finished depends on the agent, the media it can read and the editing actions available; see the [agent workflow](docs/en/AGENT_WORKFLOW.md).

## What changed in 1.1.0-alpha.9

- **Smoother Windows setup and native media:** the Windows package uses its pinned dependency profile, and 24-bit extensible WAV recordings read correctly without conversion.
- **More reliable timing and range edits:** negative pre-roll and segment boundaries stay on the real master clock, and split deletion ranges keep explicit source coverage instead of losing identity.
- **Safer review handoff:** a model's review cannot erase a current technical blocker; previews and final publish re-check current evidence, and split text is clearly marked as whole-origin context rather than a re-aligned slice.

## Install

### Requirements

| Component | Requirement |
|---|---|
| Operating system | Windows 10/11 |
| Editing software | Adobe Premiere Pro with CEP support; tested with 25.6.4 |
| Python | 3.11 with the `py` launcher |
| Media processing | FFmpeg on `PATH`, used by the agent to inspect and process media |
| Agent | Codex or another local agent that can access files and run commands |

### Install with an agent

For podcast rough cuts and text-draft review, download the platform source ZIP from the [1.1.0-alpha.9 experimental release](https://github.com/ceidei/cuthere/releases/tag/v1.1.0-alpha.9). Unzip it, give the folder to a local agent and send:

> Read README.md, install Cuthere for me, prepare the transcription model, and check recording, transcription and the Premiere connection. Use a separate test project and keep backups of the existing project and extensions.

Save your work, restart Premiere when asked, choose a microphone and record one test note with the default shortcut (F8 on Windows). The first installation needs a network connection for dependencies and the transcription model.

### Manual install

The commands below run from the unzipped package folder. On Windows with Premiere Pro 2024, add `-CepVersion 11`; the default targets CEP 12. When upgrading, preserve your chosen model with `-Model` / `--model`.

In the unzipped folder, run PowerShell:

```powershell
# Show the installation plan
.\install.ps1
# Install and download the default transcription model
.\install.ps1 -Apply -DownloadModel
```

An existing model cache makes `-DownloadModel` optional. After installing, restart Premiere and open **Window → Extensions → Cuthere · 剪这儿**; older builds list it under *Extensions (Legacy)*. Wait until the recording helper and the edit connection are ready.

The installer uses a per-user Python environment and backs up any previous installation. This version is an unsigned CEP extension, so installation enables the matching development-extension setting for the current user. See [uninstall and restore](docs/en/TROUBLESHOOTING.md#uninstall-and-restore-the-previous-panel).

### macOS (experimental)

The candidate source package unpacks to a folder containing `install.sh`:

```bash
unzip cuthere-1.1.0-alpha.9-macos-source.zip -d cuthere-1.1.0-alpha.9-macos-source
cd cuthere-1.1.0-alpha.9-macos-source

./install.sh --check-only   # Python 3.11, FFmpeg, CEP folder, disk, host scope
./install.sh                # DEFAULT: prints the plan, writes nothing
./install.sh --apply        # install for the current user
```

This candidate supports **Apple silicon (arm64) Macs on macOS 14 or later**, plus a **conditional Intel (x86_64) profile on macOS 13.0 or later** with its own pinned dependency file. The installer selects the profile from the CPU and refuses an unsupported CPU or OS version before changing anything. See [docs/MACOS.md](docs/MACOS.md) for permissions, Function-key conflicts and troubleshooting.

The installer in this source tree enables the development-extension flag for **CEP 11 (Premiere Pro 2024)** and **CEP 12 (Premiere Pro 2025)** by default, covering the loading settings both releases need; other causes of a missing panel are still possible. `./install.sh --apply --cep-version 11` (or `12`) restricts the change to one version.

The older **1.1.0-alpha.6** package only sets CEP 12 by default. If you are using that package with Premiere Pro 2024, run its installer with `./install.sh --apply --cep-version 11`, or add the missing key with `defaults write com.adobe.CSXS.11 PlayerDebugMode -string 1`. The current installer sets both. Then fully quit Premiere (⌘Q) and reopen it.

Recording needs macOS **Microphone** permission whichever way a take is started: the recording shortcut or the panel's own Start/Stop buttons. Hold-to-talk also needs the key-monitoring permission macOS asks for — **Accessibility**, and on some systems **Input Monitoring**. Without key monitoring the panel buttons still record; without microphone permission nothing records. Cuthere cannot grant these permissions; grant the ones the system prompt or the panel's Connection diagnostics asks for.

The macOS default is **Right Option** (shown as 右 Option); F8/F9 remain available and an old saved F9 is carried over once. The macOS key listener only *observes* keys, so a key Premiere or macOS already uses still performs its own action — pick one that is free. [docs/MACOS.md](docs/MACOS.md) explains the supported values, the left/right Option difference and the one limitation of a modifier-only key.

## Use

1. Open a saved Premiere project and the Cuthere panel.
2. Play or park the playhead where something needs changing, hold the recording shortcut (F8 on Windows, Right Option on macOS by default), say the note, release.
3. Listen back and proof-read the text, then record more notes.
4. Press **Send this batch** to write the handoff files, then run:

   ```powershell
   .\f8.ps1 handoff --project-root 'D:\Projects\Example'
   ```

5. Give the printed `AGENT_HANDOFF.md` path to a local agent and say: **"The notes are done. Apply this batch, produce a new version and verify the result."**

To change the key yourself or ask an agent to do it:

```powershell
cuthere shortcut show                  # effective binding, source and diagnostics
cuthere shortcut set "Ctrl+Shift+K"    # shared with the open panel
cuthere shortcut reset                 # back to F8 / Right Option
```

A physical press and a microphone capture are still a user hardware test; a successful command only proves the setting was saved and read back.

`--project-root` is the folder that contains the `.prproj` you were reviewing. The agent lists its plan first and then processes the notes. Keep the Cuthere panel open while it works.

Sending a batch writes local files; it does not start an agent by itself. Recording and transcription run on this machine by default. Once a batch is handed to an agent, how its data is processed depends on the agent, model and tools you chose.

## Supported scope

- **Tested workflow**: Windows 11, Premiere Pro 25.6.4, Python 3.11 and the Codex desktop app; recording, automatic transcription, note handoff, edit write-back, read-back and rollback.
- **WorkBuddy sample scope**: a real-media 180-second, 25 fps, one-camera, independent A/B-microphone Windows sample completed setup, analysis, local ASR, text review, an A/V range removal, Premiere import/readback and checkpoint rollback. It used the existing installed panel; clean command-line installation is recorded separately. See the test record for the complete scope.
- **Built-in fixed command**: one explicit range of at most 10 seconds on a 25 fps ordinary sequence. The 5–6 second point in the sample is a mechanism test, not an editorial recommendation.
- **Complex notes**: the agent inspects the relevant picture and sound, writes a plan and calls tools; the result still needs editorial review.
- **Other agents**: a documented file and CLI contract exists; products such as WorkBuddy have one recorded Windows sample path, not universal end-to-end acceptance. See [compatibility](docs/en/AGENT_COMPATIBILITY.md).

Transcription can make mistakes, so proof-read the text first. Other frame rates, complex effects, nested sequences, multicam and speed-changed projects need separate verification. The full test scope is in [the test record](docs/en/RELEASE_STATUS.md). Planned work for 2.0 covers reusable shot analysis, material retrieval and better cross-shot planning and verification. See [the changelog](CHANGELOG.md).

## Help and contributing

- [Installation and runtime troubleshooting](docs/en/TROUBLESHOOTING.md)
- [Agent workflow](docs/en/AGENT_WORKFLOW.md)
- [Development and tests](docs/en/DEVELOPMENT.md)
- [Report an issue](https://github.com/ceidei/cuthere/issues)

Include the software versions, reproduction steps and expected versus actual results. Remove personal paths, client information and keys before sharing logs.

## Licence

[MIT](LICENSE). Premiere, agent products and third-party dependencies keep their own terms. This is an independent third-party extension. See [licensing and privacy](docs/en/LICENSING_AND_PRIVACY.md) and [third-party notices](THIRD_PARTY_NOTICES.md).

## Edit a podcast

Start with the [podcast quick start](docs/podcast/QUICKSTART.md). It covers source configuration, local or precomputed transcription, waveform synchronization, A/B microphone routing, rough-cut decisions, agent review, a new Premiere preview, voice revisions and rollback.

Working with **WorkBuddy**? Read the Chinese [WorkBuddy guide](docs/WORKBUDDY.md) for the role split, installation, review workflow, A/B limits and Premiere handoff. WorkBuddy compatibility does not mean WorkBuddy has completed the same end-to-end acceptance as Cuthere itself.

The podcast workflow currently supports **25 fps**, one logical camera angle with optional split files, and one or two microphones. Rendered audio stems use 48 kHz, 24-bit PCM. The legacy fixed-command review executor's **10 seconds** range limit remains separate from the podcast pipeline.

Codex is not required: the file and CLI protocol can be used by another local agent, including WorkBuddy or Hermes. Individual product integrations have separate test coverage. Full-library visual understanding and retrieval are outside this release and remain separate 2.0 work.

Local transcription does not upload audio. When an agent reviews text or plans edits, its configured provider determines how that text is processed. Proof-read uncertain recognition before using it as an editing instruction.
