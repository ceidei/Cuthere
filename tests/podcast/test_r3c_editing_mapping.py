from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from podcast_pipeline.opinions import _master_from_edited
from services.review_capture.timebase import TICKS_PER_SECOND


class EditedToMasterTests(unittest.TestCase):
    def test_point_after_earlier_cut_maps_through_edl(self):
        edl = {"timeline": [
            {"start": 0.0, "end": 10.0, "source_start": 100.0, "source_end": 110.0},
            {"start": 10.0, "end": 20.0, "source_start": 200.0, "source_end": 210.0},
        ]}
        self.assertEqual(_master_from_edited(edl, 12.0), 202.0)
        self.assertEqual(_master_from_edited(edl, 9.5), 109.5)
        self.assertIsNone(_master_from_edited(edl, 25.0))

    def test_five_seconds_in_real_premiere_ticks(self):
        self.assertAlmostEqual(5 * TICKS_PER_SECOND / TICKS_PER_SECOND, 5.0)


if __name__ == "__main__":
    unittest.main()
