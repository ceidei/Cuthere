# Agent review interface

Cut Here supplies timed dialogue, candidate edit decisions and a file/CLI protocol. The user chooses the agent and model. Codex, WorkBuddy, Hermes and other local agents can implement that protocol; it does not require one specific provider.

## Request/response files

Run `review prepare --config PATH`. It creates `review-plan.json`, a readable draft, a decisions template and `review-requests/request-*.json` under the configured output directory. Give all requests to the agent. Each response must use `podcast-review-response/2.0`, the exact request `review_id`, the integer `chunk_id`, status `reviewed` or `needs_review`, a findings list, and any explicit decisions.

Findings use `id`, `severity`, `problem`, `requiredFix` and an optional valid `segment_id`. Decisions use a primary `segment_id`, action `keep`, `remove` or `restore`, and a reason. Retain supplied IDs and bindings; context-only utterances cannot receive a decision in another chunk. Write one `response-*.json` for every request, then call `review import --config PATH --responses DIR`.

Missing chunks, stale IDs and invalid actions are rejected. Imported model review retains `accepted: false`; listening/editorial approval is separate. To change the candidate, fill the current decisions template and pass it to `review apply`, then rebuild and review the new content.

## Configured command

The pipeline also supports `review.agent.kind: command` with an explicit argument list. That program reads UTF-8 review JSON from stdin and writes UTF-8 JSON on stdout. The pipeline uses explicit UTF-8 byte transport; Python child agents receive UTF-8 standard streams without changing the system locale. Invalid UTF-8 output is reported as malformed. Its contract is defined by `podcast_pipeline/review.py`; this is a different envelope from the chunked response protocol above. A failed, malformed or absent agent is reported, rather than counted as a semantic pass.

Audio transcription is local. An agent command may use a remote model for text if the user has configured it; its data handling follows that provider. Keep credentials in the agent's own configuration, outside the podcast project and release files.
