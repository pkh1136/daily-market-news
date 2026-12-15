import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import fill_context as fc  # noqa: E402


class PickFresherTest(unittest.TestCase):
    D1, D2 = dt.date(2026, 12, 11), dt.date(2026, 12, 14)

    def test_naver_up_to_date_is_kept(self):
        naver = {self.D1: 1.0, self.D2: 2.0}
        yahoo = {self.D1: 1.0, self.D2: 2.0}
        s, src = fc.pick_fresher(naver, yahoo)
        self.assertIs(s, naver)
        self.assertEqual(src, "네이버")

    def test_stale_naver_falls_back_to_yahoo(self):
        naver = {self.D1: 1.0}
        yahoo = {self.D1: 1.0, self.D2: 2.0}
        s, src = fc.pick_fresher(naver, yahoo)
        self.assertIs(s, yahoo)
        self.assertEqual(src, "Yahoo")

    def test_no_fallback_uses_naver(self):
        naver = {self.D2: 2.0}
        s, src = fc.pick_fresher(naver, None)
        self.assertIs(s, naver)
        self.assertEqual(src, "네이버")

    def test_empty_naver_uses_yahoo(self):
        yahoo = {self.D2: 2.0}
        s, src = fc.pick_fresher({}, yahoo)
        self.assertIs(s, yahoo)
        self.assertEqual(src, "Yahoo")


if __name__ == "__main__":
    unittest.main()
