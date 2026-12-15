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


class KrCloseTest(unittest.TestCase):
    KST = fc.KST_TZ

    def test_cutoff_before_close_is_yesterday(self):
        now = dt.datetime(2026, 12, 15, 15, 0, tzinfo=self.KST)
        self.assertEqual(fc.kr_final_cutoff(now), dt.date(2026, 12, 14))

    def test_cutoff_after_close_is_today(self):
        now = dt.datetime(2026, 12, 15, 16, 10, tzinfo=self.KST)
        self.assertEqual(fc.kr_final_cutoff(now), dt.date(2026, 12, 15))

    def test_row_upto_includes_that_day(self):
        spec = ("코스피", "index", "kr", "pt", "naver_index", "KOSPI", "^KS11", 2)
        ser = {dt.date(2026, 12, 14): 100.0, dt.date(2026, 12, 15): 110.0}
        r = fc.row_for(dt.date(2026, 12, 16), spec, ser, "네이버", upto=dt.date(2026, 12, 15))
        self.assertEqual(r["asof"], "2026-12-15")
        self.assertEqual(r["value"], "110.00")
        self.assertEqual(r["change"], "+10.00%")

    def test_default_row_excludes_issue_day(self):
        spec = ("코스피", "index", "kr", "pt", "naver_index", "KOSPI", "^KS11", 2)
        ser = {dt.date(2026, 12, 11): 90.0, dt.date(2026, 12, 14): 100.0, dt.date(2026, 12, 15): 110.0}
        r = fc.row_for(dt.date(2026, 12, 15), spec, ser, "네이버")
        self.assertEqual(r["asof"], "2026-12-14")
