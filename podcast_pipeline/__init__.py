"""Cut Here podcast rough-cut and review pipeline.

Public, provider-neutral modules for:
- source inventory and waveform sync;
- word/segment transcript and A/B microphone evidence;
- one EDL for keep/remove decisions and source-to-new time mapping;
- a real configured review agent or an explicit waiting state;
- FCP XML generation for a new Premiere sequence.
"""
from .config import ConfigError, config_digest, load_config, output_dir, resolve_path, source_paths

__all__ = ["ConfigError", "config_digest", "load_config", "output_dir", "resolve_path", "source_paths"]
