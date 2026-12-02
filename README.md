# 데일리 마켓뉴스

날짜별 JSON 한 파일로 쌓이는 뉴스 제목 모음을 정적 뉴스레터 사이트로 만들어 GitHub Pages에 배포합니다.

- 호마다 독립 페이지: `newsletters/YYYY/MMDD.html`
- 지난 호 목록: `newsletters/` · 제목 검색: `search/` · Atom 피드: `feed.xml`
- 기사 본문·요약·인용은 넣지 않습니다. 제목·썸네일·원문 링크만 보여 줍니다.

## 매일 하는 일

**`data/YYYY-MM-DD.json` 파일 하나만 추가(또는 같은 날짜 파일을 덮어쓰기)하고 `main`에 push하면 됩니다.**
일일 작업이 같은 형식의 파일을 매일 추가하거나 덮어씁니다. push하면 GitHub Actions(`.github/workflows/pages.yml`)가
`python3 build.py`로 전체 사이트를 다시 만들고 Pages에 배포합니다. 데이터 검사에 실패하면 빌드가 종료 코드 1로 끝나고
배포하지 않습니다(이전 배포가 그대로 남습니다). 실패 원인은 Actions 로그에 파일명과 항목 id로 나옵니다.

```powershell
git add data/2026-12-03.json
git commit -m "2026-12-03 호"
git push
```

## 자동 검증 (`tools/validate.py`)

GitHub Actions는 `python3 -m unittest discover -s tests` → `build.py` → `tools/validate.py` 순서로 실행하고, error가 하나라도 있으면 배포하지 않습니다. 로컬에서도 `python build.py; python tools/validate.py`로 같은 검사를 할 수 있습니다.

| 코드 | 수준 | 검사 |
|---|---|---|
| COUNT_HEADER | error | 헤더 "기사 N건" = 본문 기사 수 = 데이터 기사 수 |
| COUNT_TOC | error | 목차 섹션별 건수(합계 포함) = 섹션별 실제 기사 수 |
| SECTION_EMPTY | error | 빈 섹션, 목차와 본문 섹션 불일치 |
| REQUIRED | error | 제목·링크·매체·시각·분류 누락 |
| URL_SCHEME | error | 기사 링크가 http(s)가 아님 |
| DUP_URL | error | 같은 호 안 기사 URL 중복 |
| MARKET_MATH | error | 종가−등락=전일 종가, 등락률 재계산 오차 0.01%p 이내, ▲▼ 방향 |
| IMG_ALT | error | img에 alt 속성 없음(장식용은 `alt=""`로 명시) |
| PREVNEXT | error | 이전/다음 호 링크(`rel=prev/next` 포함) 대상 파일 없음 |
| HTTP_LINK | warning | https가 아닌 http 링크 |
| DUP_TITLE | warning | 같은 호 안 제목 중복 |
| FUTURE_TIME | warning | 기사 시각이 발행 시각(호 날짜 07:00 KST)보다 뒤 |
| TIME_FORMAT | warning | 기사 시각이 `MM/DD HH:MM` 형식이 아님 |
| SOURCE_SHARE | warning | 한 매체 비중 60% 초과 |
| MARKET_MISSING | warning | 시황표 값 수집 실패("–" 표시), 산술 검증용 등락 포인트 없음 |

## 데이터 스키마 (`data/YYYY-MM-DD.json`)

```json
{
  "date": "2026-12-02",
  "edition": "A",
  "label": "DAILY MARKET NEWS",
  "title": "12월 2일 수요일, 좋은 아침입니다",
  "theme": "엔비디아에 쏠린 월가, 코스피는 4거래일 연속 반등",
  "markets": [
    {"name": "KOSPI", "value": "5,221.17", "change": "+6.21%", "dir": "up"}
  ],
  "items": [
    {"id": "a01", "cat": "시장", "url": "https://www.hankyung.com/article/202612023070i",
     "title": "트럼프 행정부, 엔비디아도 품나....산타랠리 외치는 월가",
     "time": "12/02 00:28", "src": "한국경제", "kw": "산타랠리", "img": "https://..."}
  ]
}
```

| 키 | 필수 | 설명 |
|---|---|---|
| `date` | ✔ | `YYYY-MM-DD`. 파일명과 같아야 합니다. |
| `edition` | ✔ | `"A"` 평일 시황판, `"B"` 주말 이슈판(이때 `label`은 `"WEEKEND ISSUE BRIEF"`). |
| `label` | ✔ | 인사 박스 위 작은 라벨. |
| `title` | ✔ | 인사말. `theme`이 없으면 이 값이 그날의 제목이 됩니다. |
| `theme` | | 그날의 한 줄 제목. |
| `markets` | | 시장 지표 표. 없거나 빈 배열이면 표 전체를 숨깁니다. 각 항목: `name`, `value`, `change`, `dir`(`up`/`down`/`flat`). |
| `items` | ✔ | 기사 목록(비어 있으면 안 됨). |

`items` 항목:

| 키 | 필수 | 설명 |
|---|---|---|
| `id` | ✔ | 파일 안에서 겹치지 않는 값. |
| `cat` | ✔ | `시장`, `증권·금융`, `산업`, `기업·IB`, `우주항공`, `세계정치`, `글로벌경제`, `읽을거리`, `전망` 중 하나. |
| `url` | ✔ | 원문 링크. `http://` 또는 `https://`만 허용. |
| `title` | ✔ | 기사 제목(해외 기사는 한국어로 옮긴 제목). |
| `time` | ✔ | `MM/DD HH:MM` 표시용 문자열. |
| `src` | ✔ | 출처(언론사). |
| `kw` | | 썸네일 대체 타일에 크게 쓰는 키워드. |
| `img` | | 썸네일 이미지 URL(http/https). 없으면 빌드 때 기사 원문의 대표 이미지(og:image) 주소를 찾아 씁니다. `""`는 "대표 이미지 없음"으로 표시된 값입니다. 이미지 파일은 저장소에 넣지 않습니다. |

### 지수 종가와 날씨 (자동)

`tools/fill_context.py`가 비어 있는 호에 다음을 채웁니다.

- `markets`: 호 날짜 직전 거래일 종가. 코스피·코스닥은 네이버 금융, 다우존스·나스닥·S&P500은 Yahoo Finance에서 가져옵니다. 항목마다 `asof`(종가 날짜, `MM/DD`)가 붙습니다.
- `weather`: Open-Meteo 일별 예보로 만든 그날 서울 날씨. 형식은 `{"city","code","icon","desc","tmin","tmax","pop"}`이고, 제호 날짜 아래에 표시됩니다.

GitHub Actions는 빌드 전에 최근 7개 호에 사진 주소·지수·날씨를 채우고, 바뀐 `data/*.json`을 `github-actions[bot]` 이름으로 main에 다시 커밋합니다. 그래서 로컬에서 push하기 전에는 `git pull`을 먼저 하세요.

### 선택 필드 (기사)

| 키 | 설명 |
|---|---|
| `summary` | 60~120자 자체 문장 요약. 있으면 제목 아래에 표시하고 "오늘의 핵심"에도 씁니다. 원문 문장을 옮기지 않고, 수치·고유명사는 원문에 있는 것만 씁니다. 없어도 레이아웃은 그대로입니다. |
| `title_orig` | 해외 기사의 원문 제목. 출처에 라틴 문자가 있는 기사에는 "번역 제목" 배지가 붙고, 이 값은 배지의 툴팁(`title`, `data-original-title`)에 들어갑니다. |

표시용 제목은 빌드 때 정규화합니다(마침표 3개 이상 → `…`, 연속 공백 정리). 데이터의 `title`은 원문 그대로 둡니다.

### 오늘의 일정 (`data/calendar/YYYY-MM-DD.json`, 수동 입력)

자동 수집 소스가 없어 수동 입력용입니다. 파일이 없거나 `events`가 비어 있으면 "Today's Calendar" 블록 전체를 숨깁니다.

```json
{
  "date": "2026-12-03",
  "events": [
    {"time": "08:00", "kind": "지표", "country": "kr", "title": "11월 소비자물가", "url": "https://..."},
    {"time": "22:15", "kind": "지표", "country": "us", "title": "ADP 고용"},
    {"kind": "IPO", "title": "OO 공모주 청약 마감"},
    {"kind": "휴장", "country": "jp", "title": "일본 증시 휴장"}
  ]
}
```

`kind`는 지표·실적·IPO·배당락·휴장 등 자유 문자열이고, `time`이 없으면 "종일"로 표시합니다.

### 썸네일 순서

1. 기사 사진(`img`, 또는 빌드 때 찾은 og:image)
2. 사진이 없거나 로드에 실패하면, 제목에 나라 이름(미국·중국·이란·우크라이나 등)이 있으면 그 나라 국기(flagcdn.com)
3. 그것도 없으면 카테고리 색과 `kw`(없으면 카테고리명)를 얹은 활자 타일

`tools/fill_images.py`가 og:image 주소를 찾습니다. GitHub Actions는 빌드 전에 최근 3개 호에서 `img`가 없는 기사만 조회하고, 그 결과는 커밋하지 않습니다. 지난 호까지 저장소에 기록하려면 로컬에서 `python tools/fill_images.py --write`를 실행한 뒤 커밋하세요.

- `items`는 카테고리별로 연속 배치하고, 그 순서가 화면 순서입니다. 카테고리 안에서는 최신순으로 둡니다.
- 모든 텍스트는 HTML 이스케이프되어 들어갑니다. 외부 링크는 새 창(`noopener noreferrer`)으로 열립니다.

## 로컬 빌드

파이썬 3.9 이상, 표준 라이브러리만 씁니다.

```powershell
python build.py
python -m http.server 8000 -d _site
```

`http://localhost:8000/`을 열면 최신 호로 이동합니다. 링크는 모두 상대 경로라 `/daily-market-news/` 같은 하위 경로에서도 그대로 동작합니다.

## 구성

```
data/YYYY-MM-DD.json   하루치 데이터 (매일 추가)
site.json              사이트 이름, base_url, 푸터 문구, 연락 링크(contact_url)
build.py               데이터 검사 + _site/ 생성
tools/fill_images.py   기사 대표 이미지(og:image) 주소 채우기
tools/fill_context.py  전 거래일 지수 종가·서울 날씨 채우기
templates/             base.html, issue.html, archive.html, search.html ({{변수}} 치환)
static/                style.css, app.js, favicon.svg
.github/workflows/pages.yml
```

`site.json`의 `base_url`은 canonical, og:url, sitemap, feed에만 쓰입니다. 연락 링크를 달려면 `contact_url`에 주소를 넣으세요.
