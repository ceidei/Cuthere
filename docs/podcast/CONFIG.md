# Podcast project configuration

Create a fresh template with `podcast_pipeline.py init PATH` (or `init --output PATH`). Fill in real local paths before running. Paths in the configuration are resolved relative to that configuration file.

| Field | Meaning |
|---|---|
| `project.id` | Stable local project identifier |
| `project.fps` | Currently `25` |
| `project.sequence_name` | Default new-sequence name |
| `cameras[]` | Exactly one logical camera; a path or multiple `parts[]` |
| `mics[]` | One to three sources with distinct IDs. Use `A`, `B` and `C` for three independent microphone recordings. |
| `mic_turns[]` | Confirmed source/master ranges for a primary microphone, with optional quieter overlap microphones |
| `transcript.provider` | `faster_whisper` or `precomputed` |
| `transcript.model_path` | Existing local model directory for faster-whisper |
| `transcript.sources[]` | Precomputed JSON mapped by `source_id`, optional `part_id`, and `transcript_path` |
| `review.agent` | An explicitly configured command, or `kind: none` for file-based agent review |
| `output.dir` | Generated analysis, EDL, stems and XML directory |
| `output.sequence_name` | Name used for this candidate's imported sequence |

For a confirmed microphone repair, add sorted, non-overlapping `mic_turns` to the project configuration and run a new output version. Use the microphone source ID, and source/master time in seconds from the start of the spoken turn to its final sound. An optional `overlap_mics` list keeps confirmed interjections audible at a lower gain. For example:

    "mic_turns": [
      {"mic": "mic-c", "start": 41.24, "end": 43.12, "overlap_mics": ["mic-a"]}
    ]

The confirmed main microphone takes precedence over the inferred transcript activity. Check the rendered stems at the turn boundaries. If the turn contains audio that the cut skipped, first restore its source range through the transcript and review workflow. The mix stage reports unretained audio instead of rendering a partial confirmed turn.

When revising an existing cut, keep a separate copy of its approved edit decisions in the new output directory and verify the resulting source ranges against the prior cut. Use `run --reuse-from OLD_OUTPUT` to reuse compatible sync and transcript evidence.

For precomputed transcripts, each JSON contains a `segments` list with source-relative `start`, `end` and `text`; word timing and recognition confidence can also be retained. Match source/part IDs to the configured microphone recording. Note-capture transcripts describe editing instructions; they are not the episode's dialogue transcript.

For local recognition, select a complete cached faster-whisper model directory. The podcast run does not download or switch models. The installation model and episode model are separate settings; an agent can resolve an existing cache and explicitly reuse it.

See the [starter example](../../examples/podcast/project.example.json), [review-agent interface](AGENT_CONFIG.md) and [limits](LIMITS.md). Keep private paths, transcripts, keys and model weights out of public contributions.
