import datetime as dt
import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from build import pub_line, greeting_html  # noqa: E402
from textutil import KST  # noqa: E402


def kst(day, h, m):
    return dt.datetime(2026, 12, day, h, m, tzinfo=KST)


ISS = SimpleNamespace(date=dt.date(2026, 12, 3), title="12월 3일 목요일, 좋은 아침입니다", theme="테마")


class PubLineTest(unittest.TestCase):
    def test_published_and_updated(self):
        s = pub_line(ISS, {"2026-12-03.json": (kst(3, 6, 21), kst(3, 17, 16))})
        self.assertIn(">06:21</time> 발행", s)
        self.assertIn(">17:16</time> 업데이트", s)

    def test_small_gap_is_not_an_update(self):
        s = pub_line(ISS, {"2026-12-03.json": (kst(3, 6, 21), kst(3, 6, 25))})
        self.assertIn("발행", s)
        self.assertNotIn("업데이트", s)

    def test_backfilled_issue_has_no_time(self):
        # 지난 호를 나중에 한꺼번에 올린 경우(첫 커밋 날짜 ≠ 호 날짜)는 시각을 넣지 않는다
        self.assertEqual(pub_line(ISS, {"2026-12-03.json": (kst(5, 9, 0), kst(5, 9, 0))}), "")
        self.assertEqual(pub_line(ISS, {}), "")

    def test_next_day_update_shows_date(self):
        s = pub_line(ISS, {"2026-12-03.json": (kst(3, 6, 21), kst(4, 8, 5))})
        self.assertIn(">12/4 08:05</time> 업데이트", s)


class GreetingTest(unittest.TestCase):
    def test_wraps_morning_greeting(self):
        s = greeting_html(ISS)
        self.assertIn('data-greet="2026-12-03"', s)
        self.assertIn('<span class="greet-w">, 좋은 아침입니다</span>', s)
        self.assertTrue(s.startswith('<span data-greet="2026-12-03">12월 3일 목요일<'))

    def test_other_titles_unchanged(self):
        weekend = SimpleNamespace(date=ISS.date, title="12월 6일 토요일, 주말에 읽어볼 만한 이슈", theme="x")
        self.assertEqual(greeting_html(weekend), "12월 6일 토요일, 주말에 읽어볼 만한 이슈")
        self.assertEqual(greeting_html(SimpleNamespace(date=ISS.date, title="같음", theme="같음")), "")


if __name__ == "__main__":
    unittest.main()
