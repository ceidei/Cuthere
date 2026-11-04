from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
UNICODE_TEXT = "主持人：café，naïve，继续 🎙️"

# The worker confines legacy defaults to a separate process. Replacing only
# subprocess's default codec reproduces English Windows on any test platform;
# Popen, pipes, and both the agent and its Python standard streams stay real.
LEGACY_PARENT = r'''
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, sys.argv[1])
from podcast_pipeline.review import build_review

base = Path(sys.argv[2])
subprocess._text_encoding = lambda: "cp1252"
probe = subprocess.run(
    [sys.executable, "-c",
     "import json,sys; print(json.dumps([sys.stdin.encoding,sys.stdout.encoding]))"],
    capture_output=True, text=True, check=True,
)
environment = dict(os.environ)
review = build_review(
    json.loads((base / "config.json").read_text(encoding="utf-8")),
    json.loads((base / "edl.json").read_text(encoding="utf-8")),
    json.loads((base / "transcript.json").read_text(encoding="utf-8")),
    base,
)
(base / "result.json").write_text(json.dumps({
    "parent_default": subprocess._text_encoding(),
    "child_defaults": json.loads(probe.stdout),
    "environment_unchanged": environment == dict(os.environ),
    "review": review,
}, ensure_ascii=False), encoding="utf-8")
'''

PYTHON_AGENT = '''import json
import sys
from pathlib import Path

request = sys.stdin.read()
payload = json.loads(request)
Path(sys.argv[1]).write_text(json.dumps({
    "request": request, "payload": payload,
    "stdin_encoding": sys.stdin.encoding, "stdout_encoding": sys.stdout.encoding,
}, ensure_ascii=False), encoding="utf-8")
'''


class ReviewAgentEncodingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.marker = self.base / "agent-invoked.json"
        self.worker = self.base / "legacy-parent.py"
        self.worker.write_text(LEGACY_PARENT, encoding="utf-8")
        segment = {
            "segment_id": "a", "source_id": "mic-a", "start": 0.0, "end": 1.0,
            "text": UNICODE_TEXT, "speaker": "Host", "mic_role": "A",
            "selected": True, "flags": [],
        }
        for name, data in (
            ("edl.json", {"segments": [segment], "duration_seconds": 1.0}),
            ("transcript.json", {"segments": [segment]}),
        ):
            (self.base / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def python_agent(self, body: str) -> list[str]:
        agent = self.base / "agent.py"
        agent.write_text(PYTHON_AGENT + body + "\n", encoding="utf-8")
        return [sys.executable, str(agent), str(self.marker)]

    def run_review(self, command: list[str], timeout: float = 5) -> dict:
        config = {
            "project": {"id": "encoding-fixture", "fps": 25},
            "review": {"require_agent": False, "agent": {
                "kind": "command", "command": command, "timeout_seconds": timeout,
            }},
        }
        (self.base / "config.json").write_text(json.dumps(config), encoding="utf-8")
        self.marker.unlink(missing_ok=True)
        # No parent/global locale or environment changes: only this worker and
        # its descendants inherit the cp1252 defaults.
        env = dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
        proc = subprocess.run(
            [sys.executable, str(self.worker), str(ROOT), str(self.base)],
            env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((self.base / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["parent_default"], "cp1252")
        self.assertEqual(result["child_defaults"], ["cp1252", "cp1252"])
        self.assertTrue(result["environment_unchanged"])
        self.assertTrue(self.marker.is_file(), "the real agent did not consume the request")
        return result["review"]

    def test_utf8_request_and_response_round_trip_with_legacy_defaults(self):
        command = self.python_agent(
            "print(json.dumps({'status': 'reviewed', 'findings': [], "
            "'summary': payload['edl']['segments'][0]['text'], "
            "'message': '已审阅 résumé ✅'}, ensure_ascii=False))"
        )
        review = self.run_review(command)
        observed = json.loads(self.marker.read_text(encoding="utf-8"))
        self.assertIn(UNICODE_TEXT, observed["request"])
        self.assertEqual(observed["payload"]["transcript"]["segments"][0]["text"], UNICODE_TEXT)
        self.assertEqual(observed["stdin_encoding"], "utf-8")
        self.assertEqual(observed["stdout_encoding"], "utf-8")
        self.assertEqual(review["status"], "reviewed")
        self.assertTrue(review["accepted"])
        self.assertEqual(review["semantic"]["summary"], UNICODE_TEXT)
        self.assertEqual(review["semantic"]["message"], "已审阅 résumé ✅")

    def test_invalid_utf8_json_is_malformed_and_never_accepted(self):
        command = self.python_agent(
            r'''sys.stdout.buffer.write(b'{"status":"reviewed","summary":"bad\xff","findings":[]}')'''
        )
        review = self.run_review(command)
        self.assertEqual(review["semantic"]["status"], "malformed")
        self.assertIn("UTF-8", review["semantic"]["message"])
        self.assertEqual(review["status"], "semantic_failed")
        self.assertFalse(review["accepted"])

    def test_nonzero_exit_keeps_utf8_or_invalid_stderr_as_failed_diagnostics(self):
        for raw, expected in (("失败 résumé 🎙️".encode("utf-8"), "失败 résumé 🎙️"),
                              (b"failed: \xff", "failed: \ufffd")):
            with self.subTest(stderr=raw):
                command = self.python_agent(f"sys.stderr.buffer.write({raw!r})\nsys.exit(7)")
                review = self.run_review(command)
                self.assertEqual(review["semantic"]["status"], "failed")
                self.assertEqual(review["semantic"]["message"], expected)
                self.assertEqual(review["status"], "semantic_failed")
                self.assertFalse(review["accepted"])

    @unittest.skipUnless(shutil.which("node"), "Node is needed for a non-Python command agent")
    def test_non_python_command_agent_keeps_utf8_protocol(self):
        agent = self.base / "agent.cjs"
        agent.write_text('''const fs = require("node:fs");
const request = fs.readFileSync(0, "utf8");
const payload = JSON.parse(request);
fs.writeFileSync(process.argv[2], JSON.stringify(payload), "utf8");
process.stdout.write(JSON.stringify({status: "reviewed", findings: [],
  summary: payload.edl.segments[0].text}));
''', encoding="utf-8")
        review = self.run_review([shutil.which("node"), str(agent), str(self.marker)])
        observed = json.loads(self.marker.read_text(encoding="utf-8"))
        self.assertEqual(observed["edl"]["segments"][0]["text"], UNICODE_TEXT)
        self.assertEqual(review["status"], "reviewed")
        self.assertTrue(review["accepted"])
        self.assertEqual(review["semantic"]["summary"], UNICODE_TEXT)


if __name__ == "__main__":
    unittest.main()
