# Podcast installation and command entry

The podcast pipeline is supplied in the **1.1.0-alpha.9 experimental** source packages for Windows and macOS. Download the platform ZIP from the [podcast preview](https://github.com/ceidei/cuthere/releases/tag/v1.1.0-alpha.9), then follow the installation instructions in the [Chinese homepage](../../README.md), [English homepage](../../README.en.md) or [macOS setup](../MACOS.md). Python 3.11, FFmpeg and ffprobe are needed. The installer creates an isolated Python environment; model weights are downloaded only when the corresponding download option is selected. The alpha.9 validation used an existing installed panel; a clean installation of the current public panel is not claimed.

## Use the installed interpreter

The examples in this guide use `python scripts/podcast_pipeline.py` as shorthand for the installed interpreter and podcast entry. A local agent should read the installation record instead of guessing an environment or installing dependencies into the system Python.

Windows PowerShell:

```powershell
$cutInstall = Get-Content -LiteralPath "$env:LOCALAPPDATA\AutoVideoEdit\PremiereReview\current_install.json" -Raw | ConvertFrom-Json
$cutPython = $cutInstall.python
$cutPodcast = Join-Path (Split-Path -Parent $cutInstall.cli) 'podcast_pipeline.py'
& $cutPython $cutPodcast --help
```

macOS:

```bash
cut_python=$(python3.11 -c 'import json,pathlib; r=json.loads((pathlib.Path.home()/"Library/Application Support/Cuthere/current_install.json").read_text()); print(r["python"])')
cut_podcast=$(python3.11 -c 'import json,pathlib; r=json.loads((pathlib.Path.home()/"Library/Application Support/Cuthere/current_install.json").read_text()); print(pathlib.Path(r["cli"]).with_name("podcast_pipeline.py"))')
"$cut_python" "$cut_podcast" --help
```

Use those same interpreter and entry paths for subsequent subcommands. The installed `cuthere`/`f8.ps1` review router is a separate entry for review, shortcut and bridge operations; it does not forward podcast subcommands.

Keep the Premiere panel open during host operations. Run the recording/connection check with a new test project before using a real episode. Installing an unsigned CEP panel enables the corresponding per-user development-extension setting; uninstall/restore instructions are in [troubleshooting](../en/TROUBLESHOOTING.md).
