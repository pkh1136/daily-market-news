import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from textutil import normalize_title, item_datetime  # noqa: E402


class NormalizeTitleTest(unittest.TestCase):
    def test_four_dots(self):
        self.assertEqual(normalize_title("트럼프 행정부, 엔비디아도 품나....산타랠리 외치는 월가"),
                         "트럼프 행정부, 엔비디아도 품나…산타랠리 외치는 월가")

    def test_three_dots_and_mixed(self):
        self.assertEqual(normalize_title("상장 첫날 180억 몰렸다...美 대표지수"), "상장 첫날 180억 몰렸다…美 대표지수")
        self.assertEqual(normalize_title("반등…...기대"), "반등…기대")
        self.assertEqual(normalize_title("반등……기대"), "반등…기대")

    def test_two_dots_untouched(self):
        self.assertEqual(normalize_title("월가, AI 우려 재확산..\"달라진게 없다\""), "월가, AI 우려 재확산..\"달라진게 없다\"")

    def test_spaces(self):
        self.assertEqual(normalize_title("  코스피   4거래일  연속 반등 "), "코스피 4거래일 연속 반등")

    def test_quotes_brackets_kept(self):
        t = "\"외국인 들어오는데 왜 이래\"…코스피 '불변의 공식' 깨졌다 [분석+]"
        self.assertEqual(normalize_title(t), t)

    def test_decimal_number_kept(self):
        self.assertEqual(normalize_title("금리 3.25%로 인상"), "금리 3.25%로 인상")


class ItemDatetimeTest(unittest.TestCase):
    def test_same_year(self):
        self.assertEqual(item_datetime("12/01 17:52", dt.date(2026, 12, 2)).isoformat(), "2026-12-01T17:52:00+09:00")

    def test_year_rollover(self):
        # 1월 1일 호에 실린 12월 31일 기사는 전년도
        self.assertEqual(item_datetime("12/31 22:10", dt.date(2027, 1, 1)).isoformat(), "2026-12-31T22:10:00+09:00")
        self.assertEqual(item_datetime("01/01 00:05", dt.date(2027, 1, 1)).isoformat(), "2027-01-01T00:05:00+09:00")

    def test_bad(self):
        self.assertIsNone(item_datetime("어제", dt.date(2026, 12, 2)))
        self.assertIsNone(item_datetime("02/30 10:00", dt.date(2026, 3, 2)))


if __name__ == "__main__":
    unittest.main()
