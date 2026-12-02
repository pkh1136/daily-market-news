import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from textutil import extract_topics, is_translated  # noqa: E402


def items(*titles):
    return [{"id": f"a{i:02d}", "title": t} for i, t in enumerate(titles, 1)]


class TopicTest(unittest.TestCase):
    def test_particles_and_count(self):
        t = extract_topics(items("엔비디아도 품나", "엔비디아·브로드컴 주도", "루비오 \"엔비디아, 협조\"", "코스피 반등"))
        self.assertEqual(t[0], ("엔비디아", ["a01", "a02", "a03"]))

    def test_min_count(self):
        self.assertEqual(extract_topics(items("가나다라 하나", "마바사아 둘")), [])

    def test_stopwords_and_numbers(self):
        t = dict(extract_topics(items("[단독] 5000억달러 급등 반도체", "[단독] 5000억달러 급등 반도체 기업")))
        self.assertIn("반도체", t)
        for w in ("단독", "급등", "5000억달러"):
            self.assertNotIn(w, t)

    def test_issue_1202_has_nvidia_cluster_of_4(self):
        path = os.path.join(ROOT, "data", "2026-12-02.json")
        if not os.path.exists(path):
            self.skipTest("data 없음")
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        top = dict(extract_topics(d["items"]))
        self.assertEqual(len(top.get("엔비디아", [])), 4)

    def test_translated(self):
        self.assertTrue(is_translated({"src": "Reuters·AOL", "title": "엔비디아 반등"}))
        self.assertFalse(is_translated({"src": "한국경제", "title": "엔비디아 반등"}))
        self.assertFalse(is_translated({"src": "Reuters", "title": "Nvidia rallies"}))


if __name__ == "__main__":
    unittest.main()
