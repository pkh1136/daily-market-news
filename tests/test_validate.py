import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import validate  # noqa: E402


def issue(items=None, markets=None):
    return {"date": "2026-12-02", "items": items or [
        {"id": "a01", "cat": "시장", "url": "https://example.com/1", "title": "가상 제목 하나", "time": "12/01 17:52", "src": "매체A"},
        {"id": "a02", "cat": "시장", "url": "https://example.com/2", "title": "가상 제목 둘", "time": "12/01 18:00", "src": "매체B"},
    ], "markets": markets or []}


def codes(d):
    rep = validate.Report()
    validate.check_data(d, "t.json", rep)
    return [c for _, c, _, _ in rep.rows]


class ValidateTest(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(codes(issue()), [])

    def test_market_math_ok(self):
        m = [{"name": "코스피", "value": "5,284.58", "change": "+1.21%", "delta": "+63.41", "dir": "up"}]
        self.assertEqual(codes(issue(markets=m)), [])

    def test_market_math_wrong_pct(self):
        m = [{"name": "코스피", "value": "5,284.58", "change": "+1.31%", "delta": "+63.41", "dir": "up"}]
        self.assertIn("MARKET_MATH", codes(issue(markets=m)))

    def test_market_wrong_direction(self):
        m = [{"name": "코스닥", "value": "731.72", "change": "-0.66%", "delta": "-4.83", "dir": "up"}]
        self.assertIn("MARKET_MATH", codes(issue(markets=m)))

    def test_yield_bp(self):
        ok = [{"name": "국고채 3년", "value": "3.687%", "change": "+1.5bp", "delta": "+1.5", "dir": "up",
               "unit": "pct", "prev": 3.672}]
        self.assertEqual(codes(issue(markets=ok)), [])
        bad = [dict(ok[0], prev=3.60)]
        self.assertIn("MARKET_MATH", codes(issue(markets=bad)))

    def test_integer_display_rounding(self):
        m = [{"name": "비트코인", "value": "59,536", "change": "-0.71%", "delta": "-424", "dir": "down",
              "prev": 59959.48}]
        self.assertEqual(codes(issue(markets=m)), [])

    def test_market_missing_value(self):
        m = [{"name": "국고채 3년", "value": "–", "change": "–", "dir": "flat"}]
        self.assertEqual(codes(issue(markets=m)), ["MARKET_MISSING"])

    def test_dup_url_and_http_and_future(self):
        items = [
            {"id": "a01", "cat": "시장", "url": "http://example.com/1", "title": "가", "time": "12/02 09:00", "src": "A"},
            {"id": "a02", "cat": "시장", "url": "http://example.com/1", "title": "나", "time": "12/01 10:00", "src": "B"},
        ]
        c = codes(issue(items=items))
        self.assertIn("DUP_URL", c)
        self.assertIn("HTTP_LINK", c)
        self.assertIn("FUTURE_TIME", c)

    def test_source_share(self):
        items = [{"id": f"a{i}", "cat": "시장", "url": f"https://e.com/{i}", "title": f"t{i}", "time": "12/01 10:00",
                  "src": "같은매체" if i < 4 else "다른매체"} for i in range(5)]
        self.assertIn("SOURCE_SHARE", codes(issue(items=items)))

    def test_required(self):
        items = [{"id": "a01", "cat": "시장", "url": "https://e.com/1", "title": "", "time": "12/01 10:00", "src": "A"}]
        self.assertIn("REQUIRED", codes(issue(items=items)))


if __name__ == "__main__":
    unittest.main()
