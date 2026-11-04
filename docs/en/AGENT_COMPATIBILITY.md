# Agent compatibility

Cuthere's podcast media, timecodes and file/CLI protocol do not depend on one model. An agent needs access to the same computer that runs Premiere, plus local file and command access; a cloud-only sandbox cannot complete a live host readback itself.

| Entry point | Short guide | Current scope |
|---|---|---|
| WorkBuddy | [docs/WORKBUDDY.md](../WORKBUDDY.md) | One real-media 180-second Windows sample is recorded for alpha.9; full-episode acceptance is still incomplete. See [tests and compatibility](RELEASE_STATUS.md). |
| Hermes | [docs/HERMES.md](../HERMES.md) | Works through the local file/command contract; a slash command exists only after an actual skill install. Without installation, read the repository skill file directly. |
| Codex | [docs/CODEX.md](../CODEX.md) | Codex discovers `.agents/skills/cuthere-podcast/` from the repository; local file and host-readback records exist. |
| Other local agents | Same CLI/file contract | Verify each product separately; do not reuse another product's unverified conclusion. |
| Cloud-only sandbox | — | Cannot read the local CEP bridge directly; this version provides no remote executor. |

Mac evidence and latest untested scope: one Intel Mac (macOS 13.7.8, Premiere Pro 2024 24.3) completed physical-key capture, microphone recording, automated panel correction/save, target binding, a one-second edit, readback and rollback in the **alpha.8 historical record**. alpha.9 has no new physical Mac test, and the historical machine does not establish all Macs. Automated Apple-silicon CI results are available from [GitHub Actions](https://github.com/ceidei/cuthere/actions) and each release record; they are not physical acceptance.

## Reading the skill

- Complete podcast skill: [`.agents/skills/cuthere-podcast/SKILL.md`](../../.agents/skills/cuthere-podcast/SKILL.md). It is instruction-only, reuses the actual Cuthere tools, and bundles no Premiere/runtime/model.
- The existing [`.agents/skills/cuthere/`](../../.agents/skills/cuthere/SKILL.md) handles only an already-recorded review-note batch, not whole-episode setup, initial check, rough cut, A/B routing or text-draft review. Do not conflate them.
- **Codex** scans `.agents/skills` from the repository root; use `/skills` or `$cuthere-podcast` explicitly. **Hermes** needs an actual installed skill before its slash command exists. **WorkBuddy** can read the file directly; an upload must use a real skill package, never the whole source ZIP. No third-party marketplace listing is claimed.

## What is not automatic

"Send this batch" only writes a local file bundle, and `handoff` only writes a handoff prompt; neither starts an agent, opens a chat or sends a message. A review-note batch, a dialogue transcript and a whole podcast episode are different inputs. A command exit code or an open panel does not establish host acceptance, transcription accuracy or editorial approval. Official host links and platform differences are in the per-agent guides.
