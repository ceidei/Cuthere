from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "premiere_cep/review_capture_panel/js/review_panel.js"


class PanelCorrectionCopyTests(unittest.TestCase):
    def test_uncertain_warning_is_plain_chinese_and_distinguishes_draft(self):
        source = PANEL.read_text(encoding="utf-8")
        self.assertIn("自动转写可能有误", source)
        self.assertIn("录音转写草稿（可编辑）", source)
        self.assertIn("按你的原意修改并保存", source)
        self.assertIn("无法可靠识别", source)
        self.assertNotIn("不是你的意见", source)
        self.assertNotIn("low speech/word confidence; human review required", source)
        self.assertIn("transcriptQuality === \"insufficient\"", source)
        self.assertIn("保存文字修订", source)


if __name__ == "__main__":
    unittest.main()
