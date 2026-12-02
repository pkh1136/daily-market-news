"""제목 처리 규칙: 국기 판정, 표시용 정규화. build.py·tools/validate.py·tests 가 함께 쓴다 (표준 라이브러리만)."""
import datetime as dt
import re

KST = dt.timezone(dt.timedelta(hours=9), "KST")

# ---------------------------------------------------------------- 국기 판정
# 원칙
#  1. 나라 이름·수도·국가원수·국가기관 등 그 나라만 가리키는 말만 쓴다. 기업명(엔비디아 등)은 쓰지 않는다.
#  2. 모든 패턴 앞에 한글이 붙어 있으면 안 된다(?<![가-힣]). '달러'의 '러', '세월가'의 '월가' 같은 오탐을 막는다.
#  3. 한자 약칭(美·中·日·北·英)은 앞뒤가 한글·한자가 아닐 때만, 한글 한 글자 약칭(미·중·러)은
#     '미·중·러'처럼 가운뎃점에 붙어 있을 때만 인정한다('진행 중'의 '중', '달러'의 '러' 같은 오탐 방지).
#  4. 제목에 서로 다른 나라가 둘 이상 나오면 어느 나라 기사인지 확신할 수 없으므로 국기를 붙이지 않는다.
#  아래 목록 순서는 판정 우선순위가 아니라 읽기 쉬운 순서다(규칙 4 때문에 우선순위가 필요 없다).
_B = r"(?=[\s,·…'\"‘’“”()\[\]/:;!?.]|$)"   # 약칭 뒤 경계
_NOT_AFTER_HANGUL = r"(?<![가-힣])"
COUNTRY_RULES = [
    # 코드, 국가명, [패턴...]
    ("us", "미국", [r"미국", r"美", r"미(?=·)", r"(?<=·)미" + _B, r"트럼프", r"워싱턴", r"백악관", r"월가", r"뉴욕증시", r"나스닥",
                    r"다우(?:존스|지수)", r"S&P", r"연준", r"\bFed\b", r"루비오", r"파월", r"국무부", r"재무부"]),
    ("cn", "중국", [r"중국", r"中", r"중(?=·)", r"(?<=·)중" + _B, r"시진핑", r"베이징", r"화웨이", r"딥시크"]),
    ("jp", "일본", [r"일본", r"日", r"도쿄", r"엔화", r"닛케이", r"일본은행"]),
    ("ru", "러시아", [r"러시아", r"러(?=·)", r"(?<=·)러" + _B, r"푸틴", r"크렘린", r"모스크바"]),
    ("ua", "우크라이나", [r"우크라이나", r"우크라" + _B, r"젤렌스키", r"키이우"]),
    ("ir", "이란", [r"이란(?!다)", r"하메네이", r"테헤란", r"호르무즈"]),
    ("il", "이스라엘", [r"이스라엘", r"네타냐후", r"가자지구"]),
    ("sa", "사우디아라비아", [r"사우디", r"리야드"]),
    ("ye", "예멘", [r"후티", r"예멘"]),
    ("kp", "북한", [r"북한", r"北", r"김정은", r"평양"]),
    ("tw", "대만", [r"대만", r"타이완", r"TSMC"]),
    ("gb", "영국", [r"영국", r"英", r"런던"]),
    ("de", "독일", [r"독일", r"베를린"]),
    ("fr", "프랑스", [r"프랑스", r"마크롱"]),
    ("id", "인도네시아", [r"인도네시아"]),
    ("in", "인도", [r"인도(?!네시아|분|받|하|했|된|되|돼|한)", r"모디"]),
    ("eu", "유럽연합", [r"유럽", r"\bEU\b", r"\bECB\b", r"유로존", r"브뤼셀"]),
    ("vn", "베트남", [r"베트남"]),
    ("tr", "튀르키예", [r"튀르키예", r"터키"]),
    ("pk", "파키스탄", [r"파키스탄"]),
    ("iq", "이라크", [r"이라크"]),
    ("br", "브라질", [r"브라질"]),
    ("mx", "멕시코", [r"멕시코"]),
    ("ca", "캐나다", [r"캐나다"]),
    ("au", "호주", [r"호주(?!머니)"]),
    ("hk", "홍콩", [r"홍콩"]),
    ("sg", "싱가포르", [r"싱가포르"]),
]
# 한자 약칭은 앞뒤가 한자·한글이 아닐 때만(中企 의 中, 訪美 같은 합성어 제외)
_HANJA_SOLO = {"美", "中", "日", "北", "英"}
COUNTRY_RE = []
for _code, _name, _pats in COUNTRY_RULES:
    parts = []
    for p in _pats:
        if p in _HANJA_SOLO:
            parts.append(r"(?<![가-힣一-鿿])" + p + r"(?![一-鿿])")
        else:
            parts.append(_NOT_AFTER_HANGUL + p)
    COUNTRY_RE.append((_code, _name, re.compile("|".join(parts))))
COUNTRY_NAMES = {c: n for c, n, _ in COUNTRY_RULES}


def countries_in(title):
    """제목에 나오는 나라 코드 목록(처음 나오는 순서)."""
    found = []
    for code, _name, rx in COUNTRY_RE:
        m = rx.search(title or "")
        if m:
            found.append((m.start(), code))
    return [c for _, c in sorted(found)]


def country_of(title):
    """국기를 붙일 나라 하나 (code, 이름). 없거나 둘 이상이면 None."""
    found = countries_in(title)
    if len(found) != 1:
        return None
    return found[0], COUNTRY_NAMES[found[0]]


# ---------------------------------------------------------------- 표시용 제목 정규화
def normalize_title(t):
    """표시용 정규화: 마침표 3개 이상·말줄임표 연속은 '…' 하나로, 연속 공백은 한 칸으로.
    따옴표·괄호·기타 기호는 건드리지 않는다. 원문 제목은 data 의 title 에 그대로 남는다."""
    if not isinstance(t, str):
        return t
    s = re.sub(r"(?:\.{3,}|…)(?:\s*(?:\.{2,}|…))*", "…", t)
    s = re.sub(r"[ \t 　]{2,}", " ", s)
    return s.strip()


# ---------------------------------------------------------------- 기사 시각
def item_datetime(time_str, issue_date):
    """'MM/DD HH:MM' (KST) → datetime(+09:00). 연도는 호 날짜 기준으로 추정한다:
    기사 월이 호 월보다 크면(예: 1월 호의 12/31 기사) 전년도."""
    m = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{2})\s*", time_str or "")
    if not m:
        return None
    mo, d, hh, mm = (int(x) for x in m.groups())
    y = issue_date.year - (1 if mo > issue_date.month else 0)
    try:
        return dt.datetime(y, mo, d, hh, mm, tzinfo=KST)
    except ValueError:
        return None
