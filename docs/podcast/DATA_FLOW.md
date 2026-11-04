# Data flow and privacy

```text
camera + microphone recordings
  -> hashes, media probe, waveform alignment
  -> timed local/precomputed dialogue + A/B evidence
  -> editable keep/remove plan + microphone stems
  -> agent text-draft review
  -> candidate XML
  -> new Premiere working sequence + readback
  -> recorded notes + corrected text
  -> child candidate + verified host revision or checkpoint restore
```

Original media, projects and recordings are retained. Generated analysis, transcripts, EDLs and cache files live under the configured output directory; review batches and host jobs retain their own hashes and receipts.

The built-in transcription path reads a local model and audio. An explicitly selected agent can send text to its configured provider. Local audio processing alone does not establish how an external agent handles the transcript. Cut Here does not select a provider or change a model automatically during a podcast run.

Source archives exclude user media, recordings, transcripts, models, credentials and job directories. Keep those outputs private when contributing code or reporting a bug.
