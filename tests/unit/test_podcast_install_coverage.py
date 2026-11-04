from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class PodcastInstallCoverageTests(unittest.TestCase):
    def test_installers_copy_podcast_pipeline(self):
        windows = (ROOT / "install.ps1").read_text(encoding="utf-8")
        macos = (ROOT / "scripts/install_macos.py").read_text(encoding="utf-8")
        self.assertIn("podcast_pipeline", windows)
        self.assertIn('"podcast_pipeline"', macos)

    def test_installed_cli_imports_without_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            installed = Path(tmp) / "code"
            installed.mkdir()
            for name in ("podcast_pipeline", "engine", "services", "scripts"):
                shutil.copytree(ROOT / name, installed / name,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            env = dict(os.environ)
            env.pop("PYTHONPATH", None)
            proc = subprocess.run([sys.executable, str(installed / "scripts" / "podcast_pipeline.py"), "--help"],
                                  cwd=installed, env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            self.assertIn("opinion", proc.stdout)
            modules = subprocess.run([
                sys.executable, "-c",
                "import sys; sys.path.insert(0, sys.argv[1]);"
                "from scripts.transcribe_review_batch import find_cached_model;"
                "from services.review_capture.audio_quality import evaluate;"
                "from podcast_pipeline.preview_lineage import reviewed_transfer;"
                "print('imports-ok')", str(installed)],
                cwd=installed, env=env, capture_output=True, text=True)
            self.assertEqual(modules.returncode, 0, modules.stderr[-2000:])
            self.assertIn("imports-ok", modules.stdout)


if __name__ == "__main__":
    unittest.main()
