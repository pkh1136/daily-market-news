import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from textutil import country_of, countries_in  # noqa: E402


class FlagTest(unittest.TestCase):
    def test_us_wallstreet(self):
        self.assertEqual(country_of("월가, 사이버먼데이에 반도체주 쇼핑…엔비디아만 빼고"), ("us", "미국"))

    def test_us_hanja(self):
        self.assertEqual(country_of("美 신규 관세 우려에 선물 하락"), ("us", "미국"))

    def test_company_alone_is_not_a_country(self):
        # 엔비디아는 기업명이라 국기를 붙이지 않는다
        self.assertIsNone(country_of("엔비디아 어닝서프라이즈에도 여전히 불안한 시장"))

    def test_china_hanja(self):
        self.assertEqual(country_of('中 "국가안보 보호"…휴머노이드 수출 통제'), ("cn", "중국"))

    def test_russia_false_positive_dollar(self):
        # 제14호 a11: '5000억달러 반등' 의 '러' 를 러시아로 잘못 판정하던 사례
        t = "엔비디아·브로드컴 주도 5000억달러 반등…반도체, 30년 만에 최고의 12월 출발"
        self.assertEqual(countries_in(t), [])
        self.assertIsNone(country_of(t))

    def test_russia_real(self):
        self.assertEqual(country_of("푸틴, 북극 항로 띄우며 투자 호소…통할까"), ("ru", "러시아"))

    def test_no_flag(self):
        self.assertIsNone(country_of("자사주 소각 많이 한 상장사 주주도 배당소득 분리과세 받는다"))

    def test_jung_in_progress_is_not_china(self):
        self.assertIsNone(country_of("협상 진행 중 결렬 위기"))

    def test_multiple_countries_no_flag(self):
        self.assertEqual(countries_in("미·중·러 정상회담에 오른 한반도 문제"), ["us", "cn", "ru"])
        self.assertIsNone(country_of("미·중·러 정상회담에 오른 한반도 문제"))

    def test_india_delivery_contract(self):
        # 'WTI 1월 인도분' 의 인도(인도분)는 나라가 아니다
        self.assertIsNone(country_of("WTI 1월 인도분 소폭 상승"))

    def test_iran_particle_word(self):
        self.assertIsNone(country_of("핵심이란 무엇인가"))
        self.assertEqual(country_of("이란 \"7개 조건 충족 전엔 협상 없다\""), ("ir", "이란"))


if __name__ == "__main__":
    unittest.main()
