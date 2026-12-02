# Cut Here

**Edit the rough cut with text; edit the timeline with voice.**

Give the independent microphone recordings and one episode video to a local agent. It aligns the microphones, makes a conservative rough cut, produces a timed review draft and reviews that draft first. You mark delete/keep/restore or correct transcription text, then record precise notes in Premiere; the agent builds a new working version.

[中文主页](README.md) · [GitHub source](https://github.com/ceidei/Cuthere) · [Downloads/releases](https://github.com/ceidei/Cuthere/releases) · [Tests and compatibility](docs/en/RELEASE_STATUS.md)

Current version **1.1.0-alpha.9 (experimental)**; Windows stable **1.0.1**.

## Four steps for one episode

1. **Provide the inputs and start**: give the video, A mic, B mic and editing request. The agent fetches current main from GitHub, reuses a working install where possible, and installs missing dependencies and the Cuthere panel with a separate Python environment; you do not need to prepare a source directory.
2. **Get the first rough cut and draft**: the agent aligns the microphones, preserves separate tracks and makes conservative decisions. It produces the timed draft and reviews it for question/answer continuity, repeats, laughter/overlap and transcription errors before handing you the rough cut, draft and uncertain passages.
3. **Edit the rough cut with text**: add "delete/keep/restore" notes beside paragraphs, or correct transcription text; keep the paragraph IDs and timecodes. The agent turns the notes into checked changes and rebuilds the cut.
4. **Edit the timeline with voice**: first confirm the revised preview was actually imported into Premiere, then record notes against exact ranges. The agent reads the batch, builds a new version and keeps a recoverable copy of the previous one.

## Choose your agent

| Agent | Start here |
|---|---|
| WorkBuddy | [WorkBuddy quick start](docs/WORKBUDDY.md) |
| Hermes | [Hermes quick start](docs/HERMES.md) |
| Codex | [Codex quick start](docs/CODEX.md) |

## Send this to your agent

```text
Fetch the current main source from https://github.com/ceidei/Cuthere, then read README.en.md
and the guide for the agent you are using (docs/WORKBUDDY.md, docs/HERMES.md or docs/CODEX.md).
Reuse a working installation. Install missing dependencies and the Cuthere panel following the
setup guide, using a separate Python environment. Preserve microphone, shortcut and model settings;
back up the existing installation and keep original media and projects intact.
Then use the material below to take me to a first rough cut and draft. Ask only for missing
paths or computer permissions.

Video path:
A microphone path:
B microphone path:
Editing request:
Output directory (optional; choose a new working directory if empty):
```

The [current source](https://github.com/ceidei/Cuthere) includes the complete guides and podcast skill.

## What you get

- A **new working project/sequence**; source media and the original project stay untouched.
- A timed draft with paragraph IDs, plus the uncertain passages the agent found first.
- A revised rough cut and a checked record of the changes.
- A preview actually imported into Premiere, and a recoverable copy of the previous version.

## Install and scope

On Windows, unpack the source package and run `.\install.ps1`; on macOS run `./install.sh`. A folder produced by `unzip` can be handed to the agent directly; a `.\f8.ps1` handoff remains available for review-note batches. Reuse an existing install where possible. See the [podcast install entry](docs/podcast/INSTALL.md) and [macOS notes](docs/MACOS.md).

**Local requirements**: 25 fps, one logical camera, one to three independent microphone recordings and the episode video. A/B/C files for three microphones are chosen by the user, not separated or identified by AI. Transcription needs proof-reading. A physical Mac workflow has been exercised on real Mac hardware in the historical alpha.8 record; alpha.9 adds no new physical Mac test. Automated Apple silicon / macOS 14 CI results are linked from [Actions](https://github.com/ceidei/Cuthere/actions), not physical acceptance. The full scope is in [tests and compatibility](docs/en/RELEASE_STATUS.md).

## More

- [Podcast quick start](docs/podcast/QUICKSTART.md) · [configuration](docs/podcast/CONFIG.md) · [limits](docs/podcast/LIMITS.md)
- [WorkBuddy reference](docs/WORKBUDDY_REFERENCE.md): commands, parameters, outputs and troubleshooting
- [Development and tests](docs/en/DEVELOPMENT.md) · [troubleshooting](docs/en/TROUBLESHOOTING.md)
- The legacy fixed-command review executor limits a 25 fps ordinary sequence to 10 seconds; the podcast pipeline is separate. Planned 2.0 work is in the [changelog](CHANGELOG.md).
- Complete podcast skill: [`.agents/skills/cuthere-podcast/SKILL.md`](.agents/skills/cuthere-podcast/SKILL.md). Codex discovers it; Hermes uses it after install; WorkBuddy can read it directly, and any upload uses a real skill package.

## Licence

[MIT](LICENSE).
