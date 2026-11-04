import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.review_capture.shortcut_learning import ShortcutLearning


class ShortcutLearningTests(unittest.TestCase):
    def test_single_f8_key(self):
        learner = ShortcutLearning("cap", timeout=30, now=0)
        result = learner.feed({"kind": "key", "name": "F8", "down": True}, now=1)
        self.assertEqual(result["state"], "complete")
        self.assertEqual(result["candidate"]["binding"], "F8")
        self.assertEqual(result["candidate"]["display"], "F8")

    def test_modifier_only_right_control(self):
        learner = ShortcutLearning("cap", timeout=30, now=0)
        learner.feed({"kind": "flags", "code": 62, "name": "RightControl", "flags": 270592}, now=1)
        result = learner.feed({"kind": "flags", "code": 62, "name": "RightControl", "flags": 256}, now=2)
        self.assertEqual(result["state"], "complete")
        self.assertEqual(result["candidate"]["binding"], "RightControl")

    def test_chord_uses_modifier_and_main_key(self):
        learner = ShortcutLearning("cap", timeout=30, now=0)
        learner.feed({"kind": "flags", "code": 59, "name": "LeftControl", "flags": 262144}, now=1)
        learner.feed({"kind": "flags", "code": 56, "name": "LeftShift", "flags": 262144 | 131072}, now=2)
        result = learner.feed({"kind": "key", "name": "K", "down": True}, now=3)
        self.assertEqual(result["state"], "complete")
        self.assertEqual(result["candidate"]["binding"], "Control+Shift+K")

    def test_two_modifiers_alone_do_not_become_a_solo_shortcut(self):
        learner = ShortcutLearning("cap", timeout=30, now=0)
        learner.feed({"kind": "flags", "code": 59, "name": "LeftControl", "flags": 262144}, now=1)
        learner.feed({"kind": "flags", "code": 56, "name": "LeftShift", "flags": 262144 | 131072}, now=2)
        learner.feed({"kind": "flags", "code": 56, "name": "LeftShift", "flags": 262144}, now=3)
        result = learner.feed({"kind": "flags", "code": 59, "name": "LeftControl", "flags": 0}, now=4)
        self.assertEqual(result["state"], "capturing")
        self.assertIsNone(result["candidate"])

    def test_escape_cancels_and_timeout_expires(self):
        learner = ShortcutLearning("cap", timeout=10, now=0)
        learner.feed({"kind": "key", "name": "Escape", "down": True}, now=1)
        self.assertEqual(learner.snapshot(now=2)["state"], "cancelled")
        other = ShortcutLearning("cap2", timeout=10, now=0)
        self.assertEqual(other.snapshot(now=11)["state"], "expired")
        other.feed({"kind": "key", "name": "F8", "down": True}, now=12)
        self.assertIsNone(other.snapshot(now=12)["candidate"])

    def test_unsupported_key_is_reported_not_applied(self):
        learner = ShortcutLearning("cap", timeout=30, now=0)
        result = learner.feed({"kind": "key", "name": "EscapeX", "down": True}, now=1)
        self.assertEqual(result["state"], "capturing")
        self.assertTrue(result["error"] or result["candidate"] is None)


if __name__ == "__main__":
    unittest.main()
