import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from build import apply_live  # noqa: E402


class ApplyLiveTest(unittest.TestCase):
    def setUp(self):
        self.markets = [
            {"name": "코스피", "group": "index", "value": "5,000.00", "change": "+0.10%", "dir": "up"},
            {"name": "다우존스", "group": "index", "value": "50,000.00", "change": "+0.20%", "dir": "up"},
        ]

    def test_overlays_only_matching_rows(self):
        live = {"date": "2026-12-15", "time": "12:30",
                "rows": [{"name": "코스피", "value": "4,949.63", "change": "-3.54%", "dir": "down"}]}
        out, t = apply_live(self.markets, live)
        self.assertEqual(t, "12:30")
        self.assertEqual(out[0]["value"], "4,949.63")
        self.assertTrue(out[0]["live"])
        self.assertEqual(out[0]["live_time"], "12:30")
        self.assertEqual(out[1], self.markets[1])

    def test_no_live_returns_unchanged(self):
        out, t = apply_live(self.markets, None)
        self.assertEqual(out, self.markets)
        self.assertIsNone(t)

    def test_dash_rows_are_ignored(self):
        live = {"date": "2026-12-15", "time": "12:30",
                "rows": [{"name": "코스피", "value": "–"}]}
        out, t = apply_live(self.markets, live)
        self.assertIsNone(t)
        self.assertEqual(out, self.markets)


if __name__ == "__main__":
    unittest.main()
