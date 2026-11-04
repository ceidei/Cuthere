# Podcast project configuration

Create a fresh template with `podcast_pipeline.py init PATH` (or `init --output PATH`). Fill in real local paths before running. Paths in the configuration are resolved relative to that configuration file.

| Field | Meaning |
|---|---|
| `project.id` | Stable local project identifier |
| `project.fps` | Currently `25` |
| `project.sequence_name` | Default new-sequence name |
| `cameras[]` | Exactly one logical camera; a path or multiple `parts[]` |
| `mics[]` | One or two sources with distinct IDs and roles `A`, `B` or `mixed` |
| `transcript.provider` | `faster_whisper` or `precomputed` |
| `transcript.model_path` | Existing local model directory for faster-whisper |
| `transcript.sources[]` | Precomputed JSON mapped by `source_id`, optional `part_id`, and `transcript_path` |
| `review.agent` | An explicitly configured command, or `kind: none` for file-based agent review |
| `output.dir` | Generated analysis, EDL, stems and XML directory |
| `output.sequence_name` | Name used for this candidate's imported sequence |

For precomputed transcripts, each JSON contains a `segments` list with source-relative `start`, `end` and `text`; word timing and recognition confidence can also be retained. Match source/part IDs to the configured microphone recording. Note-capture transcripts describe editing instructions; they are not the episode's dialogue transcript.

For local recognition, select a complete cached faster-whisper model directory. The podcast run does not download or switch models. The installation model and episode model are separate settings; an agent can resolve an existing cache and explicitly reuse it.

See the [starter example](../../examples/podcast/project.example.json), [review-agent interface](AGENT_CONFIG.md) and [limits](LIMITS.md). Keep private paths, transcripts, keys and model weights out of public contributions.
