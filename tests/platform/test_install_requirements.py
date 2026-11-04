"""Regression for the shipped Windows package dependency entry.

The Windows ZIP intentionally excludes the macOS requirements profile. The old
requirements.txt used ``-r requirements-macos.txt ; sys_platform == "darwin"``;
pip does not support environment markers on ``-r`` lines, so a real pip on
Windows tried to open the absent file. These tests build actual Windows source
archives, extract them, and invoke the real pip CLI in parse/resolve-only mode.

The green half needs a Python environment with the 27 pinned Windows packages
already installed (the acceptance workspace's WorkBuddy venv is suitable). Set
``CUTHERE_PIP_TEST_PYTHON`` to that interpreter. The Windows CI workflow installs
``requirements-lock.txt`` and sets this variable to its test interpreter, so the
gate runs there instead of skipping. Without an explicit environment, the test
skips rather than pretending the isolated package is resolved.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT))

from scripts import build_release

PREFIX_REQUIREMENTS = (
    "-r requirements-lock.txt ; sys_platform == \"win32\"\n"
    "-r requirements-macos.txt ; sys_platform == \"darwin\"\n"
)


def _copy_windows_source(destination: Path) -> None:
    for relative in build_release.select_files("windows"):
        source = REPOSITORY_ROOT / relative
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _build_windows(root: Path, out: Path, requirements: str | None = None) -> Path:
    if requirements is not None:
        (root / "requirements.txt").write_text(requirements, encoding="utf-8")
    old_root, old_out = build_release.RELEASE_ROOT, build_release.OUTPUT_ROOT
    try:
        build_release.RELEASE_ROOT = root
        build_release.OUTPUT_ROOT = out
        summary = build_release.build("windows", out_dir=out)
    finally:
        build_release.RELEASE_ROOT, build_release.OUTPUT_ROOT = old_root, old_out
    return out / summary["package"]


def _extract(archive: Path, destination: Path) -> Path:
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(destination)
    return destination


def _pip_dry_run(python: str, requirements: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            python,
            "-X",
            "utf8",
            "-m",
            "pip",
            "--disable-pip-version-check",
            "install",
            "--dry-run",
            "--no-index",
            "--no-deps",
            "-r",
            str(requirements),
        ],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        cwd=str(requirements.parent),
    )


class WindowsRequirementsEntryTests(unittest.TestCase):
    def test_pre_fix_archive_fails_and_repaired_archive_uses_real_pip(self):
        python = os.environ.get("CUTHERE_PIP_TEST_PYTHON")
        if not python:
            self.skipTest("set CUTHERE_PIP_TEST_PYTHON to a Python env with the 27 pinned packages")

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            prefix_source = work / "prefix-source"
            prefix_source.mkdir()
            _copy_windows_source(prefix_source)
            prefix_zip = _build_windows(prefix_source, work / "prefix-out", PREFIX_REQUIREMENTS)
            prefix = _extract(prefix_zip, work / "prefix-extracted")

            repaired_zip = _build_windows(REPOSITORY_ROOT, work / "repaired-out")
            repaired = _extract(repaired_zip, work / "repaired-extracted")

            self.assertIn("requirements-macos.txt", prefix.joinpath("requirements.txt").read_text(encoding="utf-8"))
            self.assertFalse((prefix / "requirements-macos.txt").exists())
            self.assertIn("-r requirements-lock.txt", repaired.joinpath("requirements.txt").read_text(encoding="utf-8"))

            red = _pip_dry_run(python, prefix / "requirements.txt")
            self.assertNotEqual(red.returncode, 0, red.stdout + red.stderr)
            self.assertIn("requirements-macos.txt", red.stdout + red.stderr)

            green = _pip_dry_run(python, repaired / "requirements.txt")
            self.assertEqual(green.returncode, 0, green.stdout + green.stderr)
            self.assertNotIn("Could not open requirements file", green.stdout + green.stderr)

            # The Windows archive must not ship a macOS-only profile that the
            # Windows entry could accidentally include.
            with zipfile.ZipFile(repaired_zip) as zf:
                names = set(zf.namelist())
            self.assertNotIn("requirements-macos.txt", names)
            self.assertIn("requirements-lock.txt", names)


if __name__ == "__main__":
    unittest.main()
