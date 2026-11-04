# Agent compatibility

Chinese original: [../AGENT_COMPATIBILITY.md](../AGENT_COMPATIBILITY.md).

F8 capture and the note files do not depend on any particular model or agent. To work on the batch, an agent needs access to the same computer that runs Premiere, to the project folder, and the ability to execute local commands (`python`, and on Windows `powershell`). Visual judgement still depends on that agent's model and the media tools it has.

The recording shortcut itself is a per-user setting the agent can read and change through `cuthere shortcut show|set|reset`, which uses the same stored value as the panel and the recording helper.

| Entry point | Current status |
|---|---|
| Codex desktop app / CLI | Real acceptance on Windows: 1.0 completed a physical F8 recording → edit → host read-back on the local Codex desktop environment. See [RELEASE_STATUS.md](RELEASE_STATUS.md). |
| Cuthere panel/host on a real Mac | One Intel Mac (macOS 13.7.8, Premiere Pro 2024 24.3) completed physical-key capture, a working microphone recording, automated panel correction/save (an automated diagnostic, not a claim of a user's manual click), target binding, an explicit one-second edit, host read-back and rollback. This is historical alpha.8 evidence; alpha.9 has no new Mac hardware test. Apple silicon still has historical automated CI only, with no physical-hardware acceptance. |
| WorkBuddy (local) | WorkBuddy officially supports local scripts and skill import. For alpha.9, one real Windows 180-second, 25 fps, one-camera, independent A/B-microphone sample completed install checks, analysis, local ASR, three text-review chunks, a 5–6 second linked A/V range removal, Premiere readback and checkpoint rollback with `accepted:false`. This is a scripted sample, not a full episode, all hardware, WorkBuddy Mac or Mac acceptance; the existing installed panel was used and a clean public-panel installation was not retested. The bundled `.agents/skills/cuthere/` covers processing an existing note batch only, not whole-episode setup, initial check, rough cut, A/B routing or text-draft review. See the [WorkBuddy user guide](../WORKBUDDY.md). |
| Other local agents | Can follow the same CLI and file contract; verify each one individually. |
| Cloud-only sandbox | Cannot read the local CEP file bridge; a separate local executor would be required. This version provides no remote transfer. |

The real-Mac evidence is historical alpha.8, scoped in [RELEASE_STATUS.md](RELEASE_STATUS.md): recording/save, automated panel action, transcript accuracy, structural read-back and final listening are different results. Automated panel operation does not claim a user's manual click, and one Intel machine does not establish every Mac or every agent. alpha.9 adds no physical Mac acceptance. Historical Apple-silicon CI remains a historical automated record, not physical acceptance.

WorkBuddy can import the `.agents/skills/cuthere/` skill folder according to its own documentation; if the skill is copied elsewhere, first tell the agent where the tool and project folders are. The platform source ZIP is an installation package, not an uploadable skill package; do not describe the whole product as a WorkBuddy marketplace plugin. For a whole podcast episode, give WorkBuddy the [WorkBuddy user guide](../WORKBUDDY.md) and the Cuthere tool folder instead of claiming the bundled skill covers the full pipeline.

"Send this batch" only produces a file bundle; `handoff` only produces a handoff prompt. Neither starts an agent, opens a chat or sends a message. A WorkBuddy local-skill trial and a listing in a connector marketplace are different deliverables; this version does not claim to meet marketplace conditions.

WorkBuddy acceptance procedure: in an isolated 25 fps test project — prepare media and transcripts → initial check/rough cut → read text-review requests and write per-chunk responses → state an explicit short-deletion dry run → new candidate → publish through the bridge → read back → roll back, then verify one complex Chinese note. Record software/model versions and evidence. Only after that may the status change to verified.

## macOS notes

The current candidate's real-Mac evidence is a single Intel iMac running macOS 13.7.8 and Premiere Pro 2024 24.3: physical-key capture, a working microphone recording, panel correction/save, target binding, an explicit one-second edit, read-back and rollback. See [RELEASE_STATUS.md](RELEASE_STATUS.md). Apple silicon / macOS 14+ has historical automated CI coverage only and no physical microphone or Premiere acceptance; one Intel machine is not evidence for all hardware. The global shortcut backend needs the key-monitoring permission macOS asks for (Accessibility, and on some systems Input Monitoring) for the process that hosts it; without it the agent can still work from notes recorded with the panel's own buttons. Nothing in this repository can grant those permissions, and no test result implies that they were granted.

## Official references (WorkBuddy pages checked 2026-11-04)

- [Codex AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
- [WorkBuddy skills / upload a skill](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)
- [WorkBuddy permission modes](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Permission-Modes)
- [WorkBuddy create a task](https://www.codebuddy.cn/docs/workbuddy/Create-Task)
