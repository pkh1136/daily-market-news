#!/usr/bin/env python3
"""데일리 마켓뉴스 정적 사이트 빌더 (파이썬 표준 라이브러리만 사용).

data/YYYY-MM-DD.json 을 모두 검사한 뒤 _site/ 를 처음부터 다시 만든다.
검사에 실패하면 파일명과 항목 id를 출력하고 종료 코드 1로 끝난다.
"""
import datetime as dt
import glob
import html
import json
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

from textutil import (country_of, normalize_title, item_datetime, KST, COUNTRY_NAMES,
                      extract_topics, is_translated, TOPIC_ALIAS)

COUNTRY_KO = {**COUNTRY_NAMES, "kr": "한국"}

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
TPL_DIR = os.path.join(ROOT, "templates")
STATIC_DIR = os.path.join(ROOT, "static")
OUT = os.path.join(ROOT, "_site")

# 카테고리: 이름 -> (CSS 클래스, 칩에 쓰는 영문 라벨). 순서는 의미 없음(화면 순서는 데이터 순서).
CATEGORIES = {
    "시장": ("market", "Markets"),
    "증권·금융": ("finance", "Securities · Finance"),
    "산업": ("industry", "Industry"),
    "기업·IB": ("corp", "Corporate · IB"),
    "우주항공": ("aero", "Aerospace"),
    "세계정치": ("politics", "World Politics"),
    "글로벌경제": ("global", "Global Economy"),
    "읽을거리": ("reads", "Reads"),
    "전망": ("outlook", "Outlook"),
}
# 섹션 앵커(ASCII). 예전 한글 앵커(#cat-시장)도 계속 동작하도록 섹션 안에 별칭 id 를 함께 둔다.
SLUGS = {"시장": "market", "증권·금융": "finance", "산업": "industry", "기업·IB": "corp-ib", "우주항공": "space",
         "세계정치": "world-politics", "글로벌경제": "global-economy", "읽을거리": "reads", "전망": "outlook"}
EDITIONS = {"A": "시황판", "B": "이슈판"}
WEEKDAYS = "월화수목금토일"
REQUIRED_TOP = ("date", "edition", "label", "title", "items")
REQUIRED_ITEM = ("id", "cat", "url", "title", "time", "src")
REQUIRED_MARKET = ("name", "value", "change", "dir")
EXT = 'target="_blank" rel="noopener noreferrer"'
FEED_LIMIT = 30


def _asset_version():
    """style.css·app.js 내용이 바뀌면 주소(?v=)도 바뀌어 브라우저 캐시를 피한다."""
    import hashlib
    h = hashlib.sha1()
    for name in ("style.css", "app.js"):
        p = os.path.join(STATIC_DIR, name)
        if os.path.exists(p):
            with open(p, "rb") as f:
                h.update(f.read())
    return h.hexdigest()[:10]


ASSET_VERSION = _asset_version()


# ---------------------------------------------------------------- helpers
def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def is_http(url):
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def render(tpl, ctx):
    """{{key}} 치환. 한 번에 치환하므로 넣은 값 안의 {{...}}는 다시 해석되지 않는다."""
    def sub(m):
        key = m.group(1)
        if key not in ctx:
            raise KeyError(f"템플릿 변수 없음: {key}")
        return str(ctx[key])
    return re.sub(r"\{\{(\w+)\}\}", sub, tpl)


def load_tpl(name):
    with open(os.path.join(TPL_DIR, name), encoding="utf-8") as f:
        return f.read()


def write(rel, text):
    path = os.path.join(OUT, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def json_ld(obj):
    # </script> 탈출 방지
    return json.dumps(obj, ensure_ascii=False, indent=1).replace("<", "\\u003c")


# ---------------------------------------------------------------- loading & validation
LIVE_PATH = os.path.join(ROOT, "live", "kr_live.json")  # 장중 워크플로가 만드는 임시 파일(커밋하지 않음)


def apply_live(markets, live):
    """live 의 행(코스피·코스닥)을 시황표에 덮어쓴다. 표시용 플래그 live/live_time 을 붙인다."""
    if not live or not live.get("rows"):
        return markets, None
    by = {r.get("name"): r for r in live["rows"] if r.get("value") not in (None, "", "–")}
    out, hit = [], False
    for m in markets:
        r = by.get(m.get("name"))
        if r:
            out.append({**r, "live": True, "live_time": live.get("time", "")})
            hit = True
        else:
            out.append(m)
    return out, (live.get("time", "") if hit else None)


def load_live(date_iso):
    try:
        with open(LIVE_PATH, encoding="utf-8") as fh:
            live = json.load(fh)
    except (OSError, ValueError):
        return None
    return live if live.get("date") == date_iso else None


class Issue:
    def __init__(self, data, fname):
        self.fname = fname
        self.date = dt.date.fromisoformat(data["date"])
        self.edition = data["edition"]
        self.label = data["label"]
        self.title = data["title"]
        self.theme = (data.get("theme") or "").strip() or self.title
        self.markets = data.get("markets") or []
        self.live_time = None
        live = load_live(data["date"])
        if live:
            self.markets, self.live_time = apply_live(self.markets, live)
        w = data.get("weather")
        ok = isinstance(w, dict) and all(isinstance(w.get(k), (int, float)) for k in ("tmin", "tmax"))
        self.weather = w if ok else None
        self.items = data["items"]
        for it in self.items:
            # 표시용 제목(정규화). 원문 제목은 it["title"] 에 그대로 둔다.
            it["_t"] = normalize_title(it["title"])
            it["_dt"] = item_datetime(it.get("time"), self.date)  # KST, 연도는 호 날짜로 추정
        # 카테고리별로 묶되 처음 등장한 순서를 지킨다.
        self.sections = []
        index = {}
        for it in self.items:
            if it["cat"] not in index:
                index[it["cat"]] = len(self.sections)
                self.sections.append((it["cat"], []))
            self.sections[index[it["cat"]]][1].append(it)

    @property
    def path(self):  # 사이트 루트 기준 경로
        return f"newsletters/{self.date:%Y}/{self.date:%m%d}.html"

    @property
    def md(self):
        return f"{self.date.month}/{self.date.day}"

    @property
    def date_ko(self):
        d = self.date
        return f"{d.year}년 {d.month}월 {d.day}일 ({WEEKDAYS[d.weekday()]})"

    @property
    def date_dot(self):
        d = self.date
        return f"{d:%Y.%m.%d} ({WEEKDAYS[d.weekday()]})"

    @property
    def cats(self):
        return [c for c, _ in self.sections]


def validate(data, fname, errors, warnings):
    def err(msg, item_id=None):
        where = f"{fname}" + (f" [id={item_id}]" if item_id is not None else "")
        errors.append(f"{where}: {msg}")

    if not isinstance(data, dict):
        err("최상위가 객체가 아님")
        return
    for k in REQUIRED_TOP:
        if k not in data or data[k] in (None, ""):
            err(f"필수 키 없음: {k}")
    if errors and any(e.startswith(fname) for e in errors):
        return

    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})\.json", fname)
    try:
        d = dt.date.fromisoformat(str(data["date"]))
    except ValueError:
        err(f"date 형식 오류: {data['date']!r} (YYYY-MM-DD)")
    else:
        if not m or m.group(1) != d.isoformat():
            err(f"파일명과 date가 다름: date={data['date']}")

    if data["edition"] not in EDITIONS:
        err(f"edition 값 오류: {data['edition']!r} (A 또는 B)")
    for k in ("label", "title", "theme"):
        if k in data and data[k] is not None and not isinstance(data[k], str):
            err(f"{k}는 문자열이어야 함")

    markets = data.get("markets")
    if markets is not None:
        if not isinstance(markets, list):
            err("markets는 배열이어야 함")
        else:
            for i, mk in enumerate(markets):
                if not isinstance(mk, dict):
                    err(f"markets[{i}]가 객체가 아님")
                    continue
                for k in REQUIRED_MARKET:
                    if not mk.get(k):
                        err(f"markets[{i}] 필수 키 없음: {k}")
                if mk.get("dir") and mk["dir"] not in ("up", "down", "flat"):
                    err(f"markets[{i}].dir 값 오류: {mk['dir']!r} (up/down/flat)")

    items = data["items"]
    if not isinstance(items, list) or not items:
        err("items는 비어 있지 않은 배열이어야 함")
        return
    seen = set()
    seen_cats = []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            err(f"items[{i}]가 객체가 아님")
            continue
        iid = it.get("id", f"#{i}")
        for k in REQUIRED_ITEM:
            if not isinstance(it.get(k), str) or not it.get(k).strip():
                err(f"필수 키 없음 또는 빈 값: {k}", iid)
        if it.get("id") in seen:
            err("id 중복", iid)
        seen.add(it.get("id"))
        if it.get("cat") and it["cat"] not in CATEGORIES:
            err(f"알 수 없는 cat: {it['cat']!r}", iid)
        if it.get("url") and not is_http(it["url"]):
            err(f"url이 http(s)가 아님: {it['url']!r}", iid)
        if it.get("img") not in (None, "") and not is_http(it["img"]):
            warnings.append(f"{fname} [id={iid}]: img가 http(s)가 아니어서 무시함")
            it["img"] = None
        cat = it.get("cat")
        if seen_cats and cat != seen_cats[-1] and cat in seen_cats:
            warnings.append(f"{fname} [id={iid}]: '{cat}' 항목이 연속 배치되지 않아 앞 섹션에 합침")
        if not seen_cats or seen_cats[-1] != cat:
            seen_cats.append(cat)


def load_issues():
    errors, warnings, issues = [], [], []
    files = sorted(glob.glob(os.path.join(DATA_DIR, "*.json")))
    if not files:
        errors.append("data/: JSON 파일이 하나도 없음")
    for path in files:
        fname = os.path.basename(path)
        try:
            with open(path, encoding="utf-8-sig") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            errors.append(f"{fname}: JSON 읽기 실패: {e}")
            continue
        before = len(errors)
        validate(data, fname, errors, warnings)
        if len(errors) == before:
            issues.append(Issue(data, fname))
    for w in warnings:
        print("경고:", w, file=sys.stderr)
    if errors:
        print("빌드 실패: 데이터 검사 오류", file=sys.stderr)
        for e in errors:
            print("  -", e, file=sys.stderr)
        sys.exit(1)
    issues.sort(key=lambda x: x.date)
    return issues


# ---------------------------------------------------------------- page pieces
class Site:
    def __init__(self, cfg, issues):
        self.cfg = cfg
        self.name = cfg["name"]
        self.base = cfg["base_url"].rstrip("/")
        self.issues = issues
        self.latest = issues[-1]
        self.times = {}  # data 파일별 (발행, 업데이트) 시각 — main() 에서 git 기록으로 채운다
        self.base_tpl = load_tpl("base.html")

    def abs(self, rel):
        return f"{self.base}/{rel}" if rel else f"{self.base}/"

    def page(self, *, rel_path, root, title, description, content, tab,
             bar_date, bar_right="", weather=None, head_extra="", body_class="", bar_time=""):
        cfg = self.cfg
        if cfg.get("contact_url") and is_http(cfg["contact_url"]):
            contact = f'<a href="{esc(cfg["contact_url"])}" {EXT}>{esc(cfg.get("contact_label") or "연락하기")}</a>'
        else:
            contact = f'<span class="muted">{esc(cfg.get("contact_label") or "연락하기")} (준비 중)</span>'
        cur = {t: ' aria-current="page"' if t == tab else "" for t in ("today", "archive", "search")}
        canonical_rel = "" if rel_path == "index.html" else rel_path.removesuffix("index.html")
        return render(self.base_tpl, {
            "root": root,
            "v": ASSET_VERSION,
            "title": esc(title),
            "description": esc(description),
            "canonical": esc(self.abs(canonical_rel)),
            "head_extra": head_extra,
            "body_class": body_class,
            "site_name": esc(self.name),
            "latest_href": root + self.latest.path,
            "bar_date": esc(bar_date),
            "bar_time": bar_time,
            "bar_right": esc(bar_right),
            "weather": weather_html(weather if weather is not None else self.latest.weather),
            "tagline": esc(cfg.get("tagline", "")),
            "cur_today": cur["today"],
            "cur_archive": cur["archive"],
            "cur_search": cur["search"],
            "content": content,
            "footer_note": esc(cfg.get("footer_note", "")),
            "copyright": esc(cfg.get("copyright", "")),
            "contact": contact,
        })


# 국기 판정 규칙은 textutil.py (COUNTRY_RULES) 에 있고 tests/test_flags.py 로 검사한다.
FLAG_URL = "https://flagcdn.com/{code}.svg"


def thumb_html(it, cls, *, lazy=True, link=True):
    """썸네일: 기사 사진 → (실패 시) 국기 → (실패 시) 활자 타일 순서로 겹쳐 둔다."""
    kw = (it.get("kw") or "").strip()
    en = CATEGORIES[it["cat"]][1]
    big = kw or it["cat"]
    tile = (f'<span class="tile" aria-hidden="true"><span class="tile-cat">{esc(en)}</span>'
            f'<span class="tile-kw">{esc(big)}</span></span>')
    layers = ""
    ctry = country_of(it["title"])
    load = ' loading="lazy"' if lazy else ' fetchpriority="high"'
    if ctry:
        layers += (f'<span class="flag"><img src="{FLAG_URL.format(code=ctry[0])}" alt="{esc(ctry[1])} 국기" width="600" height="400"{load} decoding="async" '
                   f'onerror="this.parentNode.remove()"><span class="flag-name">{esc(kw or ctry[1])}</span></span>')
    if it.get("img"):
        # 장식용(의도적으로 alt=""): 바로 옆 제목 링크가 같은 기사를 가리키므로 화면 읽기에서 중복 낭독하지 않는다.
        layers += (f'<img class="photo" src="{esc(it["img"])}" alt="" data-decorative="true" width="600" height="400"'
                   f'{load} decoding="async" referrerpolicy="no-referrer" onerror="this.remove()">')
    inner = tile + layers
    if not link:
        return f'<span class="thumb cat-{cls}">{inner}</span>'
    return (f'<a class="thumb cat-{cls}" href="{esc(it["url"])}" {EXT} tabindex="-1" '
            f'aria-hidden="true">{inner}</a>')


def story_html(it, kind, *, lazy=True):
    """kind: lead(1면 머리기사) / feature(섹션 대표) / card(나머지)."""
    cls, en = CATEGORIES[it["cat"]]
    tag = "h2" if kind == "lead" else "h3"
    tkeys = " ".join(k for k, _l, _n in it.get("_topics", []))
    orig = (it.get("title_orig") or "").strip()
    badge = ""
    if is_translated(it):
        tip = f' title="원문: {esc(orig)}" data-original-title="{esc(orig)}"' if orig else ""
        badge = f'<span class="tr-badge"{tip}>번역 제목</span>'
    summary = (it.get("summary") or "").strip()
    rel = ""
    if it.get("_topics"):
        k, label, n = it["_topics"][0]
        rel = (f' · <a class="rel-link" href="#topics" data-topic="{esc(k)}">'
               f'{esc(label)} 관련 기사 {n}건</a>')
    return (
        f'<article class="st st-{kind} cat-{cls}" id="art-{esc(it["id"])}" data-cat="{esc(it["cat"])}" '
        f'data-id="{esc(it["id"])}" data-topics="{esc(tkeys)}">'
        + thumb_html(it, cls, lazy=lazy)
        + '<div class="st-body">'
        + (f'<p class="kicker">{esc(it["cat"])}</p>' if kind in ("lead", "front") else "")
        + f'<{tag} class="st-h"><a href="{esc(it["url"])}" {EXT}>{esc(it["_t"])}</a></{tag}>'
        + (f'<p class="st-sum">{esc(summary)}</p>' if summary else "")
        + f'<p class="st-meta"><span class="src">{esc(it["src"])}</span>{badge} · '
        + (f'<time datetime="{it["_dt"].isoformat()}">{esc(it["time"])}</time>' if it.get("_dt")
           else f'<span>{esc(it["time"])}</span>')
        + rel
        + f' · <button type="button" class="copy-link" data-href="#art-{esc(it["id"])}">링크 복사</button>'
        + '</p>'
        + "</div></article>"
    )


def assign_topics(iss):
    """토픽 칩용: [(key, 표시이름, [ids])] 를 만들고 기사마다 속한 토픽을 기록한다."""
    topics = []
    for n, (w, ids) in enumerate(extract_topics(iss.items)):
        topics.append((f"t{n}", TOPIC_ALIAS.get(w, w), ids))
    by_id = {it["id"]: it for it in iss.items}
    for key, label, ids in topics:
        for i in ids:
            by_id[i].setdefault("_topics", []).append((key, label, len(ids)))
    return topics


def topics_html(topics, iss):
    if not topics:
        return ""
    chips = "".join(
        f'<a class="topic" href="#art-{esc(ids[0])}" data-topic="{esc(k)}">{esc(label)}<span class="topic-n">{len(ids)}</span></a>'
        for k, label, ids in topics
    )
    return (f'<nav class="topics" id="topics" aria-label="이번 호 토픽"><span class="topics-h">토픽</span>{chips}'
            f'<button type="button" class="topic-clear" hidden>전체 기사 보기</button></nav>')


def brief_html(iss, topics):
    """오늘의 핵심 3줄: 1줄 지수(수치는 데이터에서 직접) + 2줄 이슈(토픽 묶음). 문장은 템플릿."""
    lines = []
    mk = {m.get("name"): m for m in iss.markets if m.get("value") not in (None, "", "–")}
    arrow = {"up": "▲", "down": "▼", "flat": "–"}

    def piece(name, label=None):
        m = mk.get(name)
        if not m:
            return None
        s = streak(m.get("hist"))
        tail = f", {abs(s)}거래일 연속 {'상승' if s > 0 else '하락'}" if abs(s) >= 2 else ""
        return (f'{esc(label or name)} {esc(m["value"])}'
                f'<span class="chg {esc(m.get("dir", "flat"))}">({arrow.get(m.get("dir"), "")}{esc(m["change"].lstrip("+-"))}{tail})</span>')

    kr = [p for p in (piece("코스피"), piece("코스닥")) if p]
    us = [p for p in (piece("S&P500"), piece("나스닥")) if p]
    if kr or us:
        txt = []
        if kr:
            txt.append(" · ".join(kr))
        if us:
            txt.append("뉴욕 " + " · ".join(us))
        lines.append(f'<li><span class="brief-k">지수</span><span class="brief-v">{" / ".join(txt)}</span></li>')
    by_id = {it["id"]: it for it in iss.items}
    for key, label, ids in topics[:2]:
        first = by_id[ids[0]]
        head = esc(first.get("summary") or first["_t"])
        more = f" 외 {len(ids) - 1}건" if len(ids) > 1 else ""
        lines.append(f'<li><span class="brief-k">{esc(label)}</span><span class="brief-v">'
                     f'<a href="#art-{esc(ids[0])}">{head}</a><span class="muted">{more}</span></span></li>')
    if not lines:
        return ""
    return ('<section class="brief" aria-labelledby="brief-h"><h2 class="rail-h" id="brief-h">오늘의 핵심</h2>'
            f'<ol class="brief-list">{"".join(lines)}</ol></section>')


CAL_KINDS = {"지표": "Data", "실적": "Earnings", "IPO": "IPO", "배당락": "Ex-div", "휴장": "Holiday"}


def load_calendar(day):
    """data/calendar/YYYY-MM-DD.json (수동 입력). 없거나 비면 None → 블록 전체를 숨긴다."""
    p = os.path.join(DATA_DIR, "calendar", f"{day.isoformat()}.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"경고: {p} 읽기 실패: {e}", file=sys.stderr)
        return None
    ev = [e for e in (d.get("events") or []) if isinstance(e, dict) and e.get("title")]
    return ev or None


def calendar_html(events):
    if not events:
        return ""
    rows = []
    for e in events:
        cc = e.get("country")
        flag = (f'<img class="mk-flag" src="https://flagcdn.com/w40/{esc(cc)}.png" alt="{esc(COUNTRY_KO.get(cc, cc))}" '
                f'width="18" height="13" loading="lazy" decoding="async">' if cc else "")
        link = esc(e["title"])
        if e.get("url") and is_http(e["url"]):
            link = f'<a href="{esc(e["url"])}" {EXT}>{link}</a>'
        rows.append(f'<li><span class="cal-time">{esc(e.get("time") or "종일")}</span>'
                    f'<span class="cal-kind">{esc(e.get("kind") or "")}</span>{flag}<span class="cal-t">{link}</span></li>')
    return ('<section class="cal" aria-labelledby="cal-h"><h2 class="rail-h" id="cal-h">Today\'s Calendar</h2>'
            f'<ul class="cal-list">{"".join(rows)}</ul></section>')


def weather_html(w):
    """제호 날짜 아래 한 줄: ☁️ 서울 흐림 · 2° / 10° · 강수 41%"""
    if not w:
        return ""
    pop = w.get("pop")
    parts = [f'{esc(w.get("city") or "서울")} {esc(w.get("desc") or "")}'.strip(),
             f'{round(w["tmin"])}° / {round(w["tmax"])}°']
    if isinstance(pop, (int, float)):
        parts.append(f"강수 {round(pop)}%")
    return (f'<span class="mh-wx"><span class="wx-icon" aria-hidden="true">{esc(w.get("icon") or "")}</span>'
            f'{" · ".join(parts)}</span>')


MARKET_CC = {"코스피": "kr", "KOSPI": "kr", "코스닥": "kr", "KOSDAQ": "kr",
             "다우존스": "us", "나스닥": "us", "S&P500": "us", "S&P 500": "us"}
MARKET_GROUPS = [("index", "주가지수"), ("fxrate", "환율·금리"), ("cmdty", "원자재·위험지표")]
DIR_WORD = {"up": "상승", "down": "하락", "flat": "보합"}


def asof_date(m, issue_date):
    """asof: 'YYYY-MM-DD' 또는 예전 형식 'MM/DD'."""
    a = str(m.get("asof") or "")
    try:
        return dt.date.fromisoformat(a)
    except ValueError:
        pass
    mm = re.fullmatch(r"(\d{1,2})/(\d{1,2})", a)
    if not mm:
        return None
    y = issue_date.year - (1 if int(mm.group(1)) > issue_date.month else 0)
    try:
        return dt.date(y, int(mm.group(1)), int(mm.group(2)))
    except ValueError:
        return None


def ko_day(d, weekday=True):
    return f"{d.month}월 {d.day}일" + (f"({WEEKDAYS[d.weekday()]})" if weekday else "")


def us_dst(d):
    """미국 서머타임: 3월 둘째 일요일 ~ 11월 첫째 일요일."""
    def nth_sunday(month, n):
        first = dt.date(d.year, month, 1)
        return first + dt.timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))
    return nth_sunday(3, 2) <= d < nth_sunday(11, 1)


def us_close_kst(d):
    """미국 장 마감(16:00 ET)을 한국시간으로: 다음 날 06:00(서머타임이면 05:00)."""
    return d + dt.timedelta(days=1), (5 if us_dst(d) else 6)


def streak(hist):
    """연속 상승/하락 거래일 수: (+n | -n | 0)."""
    if not hist or len(hist) < 2:
        return 0
    diffs = [b - a for a, b in zip(hist, hist[1:])]
    sign = 1 if diffs[-1] > 0 else -1 if diffs[-1] < 0 else 0
    if sign == 0:
        return 0
    n = 0
    for x in reversed(diffs):
        if (x > 0 and sign > 0) or (x < 0 and sign < 0):
            n += 1
        else:
            break
    return n * sign


def sparkline(hist, dir_, w=64, h=16):
    """외부 라이브러리 없이 인라인 SVG. 최근 20거래일, 마지막 5거래일 구간은 진하게."""
    pts = [float(x) for x in (hist or []) if isinstance(x, (int, float))]
    if len(pts) < 3:
        return ""
    lo, hi = min(pts), max(pts)
    span = (hi - lo) or 1
    step = w / (len(pts) - 1)
    xy = [(round(i * step, 1), round(h - 1 - (p - lo) / span * (h - 2), 1)) for i, p in enumerate(pts)]
    poly = " ".join(f"{x},{y}" for x, y in xy)
    last5 = " ".join(f"{x},{y}" for x, y in xy[-5:])
    lx, ly = xy[-1]
    return (f'<svg class="spark {esc(dir_)}" viewBox="0 0 {w} {h}" width="{w}" height="{h}" aria-hidden="true" focusable="false">'
            f'<polyline class="sp-all" points="{poly}"/><polyline class="sp-5" points="{last5}"/>'
            f'<circle cx="{lx}" cy="{ly}" r="1.8"/></svg>')


# 국가가 없는 자산의 아이콘(국기 자리). 외부 이미지 호스트에 기대지 않도록 인라인 SVG로 둔다.
BTC_ICON = ('<svg class="mk-icon" viewBox="0 0 32 32" width="18" height="18" role="img" aria-label="비트코인" '
            'focusable="false"><circle cx="16" cy="16" r="16" fill="#F7931A"/>'
            '<path fill="#fff" d="M13 8h2.2v2.6h2.1V8H19v2.6c2.3.4 3.8 1.6 3.6 3.9-.1 1.4-.9 2.3-1.9 2.8 1.5.5 2.3 1.6 2.1 3.2-.3 2.4-2 3.5-4.4 3.7V24h-2.1v-2.7h-2.1V24H13v-2.7h-3v-2.2h1.6c.7 0 1-.3 1-1V13.8c0-.7-.3-1-1-1H10v-2.2h3V8zm-.3 5.2v3.9h2.9c1.4 0 2.2-.6 2.2-1.9s-.8-2-2.2-2h-2.9zm0 6.1v4.1h3.3c1.5 0 2.4-.6 2.4-2.1s-.9-2-2.4-2h-3.3z"/></svg>')
OIL_ICON = ('<svg class="mk-icon" viewBox="0 0 32 32" width="18" height="18" role="img" aria-label="원유 드럼통" '
            'focusable="false"><ellipse cx="16" cy="7" rx="9" ry="3" fill="#5B6573"/>'
            '<rect x="7" y="7" width="18" height="19" fill="#3E4A59"/>'
            '<ellipse cx="16" cy="26" rx="9" ry="3" fill="#2C3541"/>'
            '<rect x="7" y="11" width="18" height="2.4" fill="#9AA5B5"/>'
            '<rect x="7" y="20" width="18" height="2.4" fill="#9AA5B5"/>'
            '<rect x="12" y="14" width="8" height="5" rx="1" fill="#E8542E"/></svg>')
GOLD_ICON = ('<svg class="mk-icon" viewBox="0 0 32 32" width="18" height="18" role="img" aria-label="금괴" '
             'focusable="false"><polygon points="3,24 7,15 25,15 29,24" fill="#B8860B"/>'
             '<polygon points="7,15 10,9 22,9 25,15" fill="#F5D061"/>'
             '<polygon points="3,24 29,24 29,27 3,27" fill="#8A6508"/>'
             '<line x1="12" y1="11" x2="20" y2="11" stroke="#FFF6CC" stroke-width="1.5"/></svg>')
DOLLAR_ICON = ('<svg class="mk-icon" viewBox="0 0 32 32" width="18" height="18" role="img" aria-label="달러" '
               'focusable="false"><circle cx="16" cy="16" r="16" fill="#2E7D32"/>'
               '<text x="16" y="22.5" text-anchor="middle" font-family="Arial, sans-serif" font-size="22" '
               'font-weight="700" fill="#fff">$</text></svg>')
ICON_BY_NAME = {"비트코인": BTC_ICON, "WTI": OIL_ICON, "금": GOLD_ICON, "달러인덱스": DOLLAR_ICON}
NO_FLAG = {"WTI", "금", "달러인덱스"}   # 국기를 달지 않는 지표(아이콘만 표시)


def market_row(m, d, common):
    arrow = {"up": "▲", "down": "▼", "flat": "–"}
    dir_ = m.get("dir") if m.get("dir") in arrow else "flat"
    missing = m.get("value") in (None, "", "–")
    cc = None if m["name"] in NO_FLAG else (m.get("cc") or MARKET_CC.get(m["name"]))
    icon = ICON_BY_NAME.get(m["name"], "")
    if cc:
        flag = (f'<img class="mk-flag" src="https://flagcdn.com/w40/{esc(cc)}.png" alt="{esc(COUNTRY_KO.get(cc, cc))}" '
                f'width="18" height="13" loading="lazy" decoding="async">') + icon
    elif icon:
        flag = icon
    else:
        flag = '<span class="mk-flag mk-flag-none" aria-hidden="true"></span>'
    sub = []
    if m.get("live"):
        sub.append(f'장중 {esc(m.get("live_time", ""))}')
    elif d and common and d != common:
        sub.append(f'{esc(ko_day(d, False))} 종가')
    if m.get("group", "index") == "index" and not missing:
        s = streak(m.get("hist"))
        sl = sparkline(m.get("hist"), dir_)
        if sl:
            sub.append(sl)
        if abs(s) >= 2:
            sub.append(f'<span class="mk-streak {"up" if s > 0 else "down"}">{abs(s)}일 연속 {"상승" if s > 0 else "하락"}</span>')
    note = f'<span class="mk-note">{" ".join(sub)}</span>' if sub else ""
    if missing:
        val = '<td class="num mk-val mk-missing">–</td>'
        chg = '<td class="num chg flat"><span class="mk-pct">–</span><span class="sr-only">값 없음</span></td>'
    else:
        delta = m.get("delta")
        unit_suffix = "bp" if m.get("unit") == "pct" else ""
        pt = (f'<span class="mk-pt">{esc(delta)}{unit_suffix}</span>' if delta and m.get("unit") != "pct" else "")
        val = f'<td class="num mk-val">{esc(m["value"])}</td>'
        chg = (f'<td class="num chg {esc(dir_)}"><span class="mk-pct"><span aria-hidden="true">{arrow[dir_]}</span>'
               f'<span class="sr-only">{DIR_WORD[dir_]}</span> {esc(m["change"])}</span>{pt}</td>')
    return (f'<tr class="{"is-missing" if missing else ""}"><th scope="row"><span class="mk-name">{flag}{esc(m["name"])}</span>{note}</th>'
            f'{val}{chg}</tr>')


def markets_html(markets, issue_date):
    """시황표. 가장 최근 종가일은 머리에 한 번, 그보다 이른 날의 종가(휴장 등)만 그 줄에 따로 표시.
    한국·미국 장 마감 기준 시각과 색 범례를 표 아래에 둔다."""
    if not markets:
        return ""
    dates = [asof_date(m, issue_date) for m in markets]
    # 머리 날짜는 주가지수 기준(비트코인처럼 주말에도 거래되는 지표가 머리 날짜를 바꾸지 않게)
    idx_known = [d for m, d in zip(markets, dates) if d and m.get("group", "index") == "index"]
    known = idx_known or [d for d in dates if d]
    common = max(known) if known else None
    groups = {}
    for m, d in zip(markets, dates):
        groups.setdefault(m.get("group", "index"), []).append((m, d))
    bodies = []
    multi = len(groups) > 1
    for key, label in MARKET_GROUPS:
        rows = groups.get(key)
        if not rows:
            continue
        head = (f'<tr class="mk-group"><th scope="rowgroup" colspan="3">{esc(label)}</th></tr>' if multi else "")
        bodies.append(f'<tbody>{head}{"".join(market_row(m, d, common) for m, d in rows)}</tbody>')
    live_t = next((m.get("live_time") for m in markets if m.get("live")), None)
    # 기준 시각
    kr_d = max((d for m, d in zip(markets, dates) if d and (m.get("cc") or MARKET_CC.get(m["name"])) == "kr"
                and m.get("group", "index") == "index"), default=None)
    us_d = max((d for m, d in zip(markets, dates) if d and (m.get("cc") or MARKET_CC.get(m["name"])) == "us"
                and m.get("group", "index") == "index"), default=None)
    basis = []
    if live_t:
        basis.append(f'한국 장중 {esc(live_t)} 기준 · 약 30분마다 갱신')
    elif kr_d:
        basis.append(f'한국 {esc(ko_day(kr_d))} 15:30 KST 장 마감')
    if us_d:
        kd, kh = us_close_kst(us_d)
        basis.append(f'미국 {esc(ko_day(us_d))} 16:00 ET 마감(한국시간 {esc(ko_day(kd, False))} {kh:02d}:00)')
    extra = ""
    if multi:
        extra = ('<p class="mk-foot">환율은 하나은행 고시, 금리는 장 마감 수익률(변동 bp=0.01%p), '
                 '원자재·달러인덱스는 뉴욕 선물·지수 종가, 비트코인은 UTC 일봉 종가.</p>')
    if live_t:
        stamp = f'<span class="mk-asof">장중 {esc(live_t)} 기준</span>'
    else:
        stamp = f'<span class="mk-asof">{esc(ko_day(common))} 종가</span>' if common else ""
    cap = (f'장중 {live_t} 기준 시황' if live_t else f'{ko_day(common)} 종가 기준 시황') if common else "시황"
    return (
        '<section class="markets" aria-labelledby="markets-h">'
        f'<div class="mk-head"><h2 class="rail-h" id="markets-h">Markets</h2>{stamp}</div>'
        f'<table><caption class="sr-only">{esc(cap)}</caption>'
        '<thead class="sr-only"><tr><th scope="col">지표</th><th scope="col">종가</th>'
        f'<th scope="col">등락</th></tr></thead>{"".join(bodies)}</table>'
        f'<p class="mk-basis">{" · ".join(basis)}</p>'
        '<p class="mk-legend"><span class="up">▲ 상승</span> <span class="down">▼ 하락</span> '
        '<span class="muted">· 한국식 색 표기(상승 빨강, 하락 파랑)</span></p>'
        f'{extra}</section>'
    )


def issue_description(iss):
    """meta description: 한 줄 제목 + 대표 지수(데이터에서 직접) + 분류별 기사 수. 기사 문장은 쓰지 않는다."""
    parts = [iss.theme.rstrip(". ") + "."]
    mk = {m.get("name"): m for m in iss.markets if m.get("value") not in (None, "", "–")}
    idx = [f'{n} {mk[n]["value"]}({mk[n]["change"]})' for n in ("코스피", "S&P500") if n in mk]
    if idx:
        parts.append(", ".join(idx) + ".")
    parts.append(" · ".join(f"{c} {len(items)}" for c, items in iss.sections) + f" 등 기사 {len(iss.items)}건.")
    return " ".join(parts)


def pick_lead(iss):
    for it in iss.items:
        if it.get("img"):
            return it
    return iss.items[0]


def build_issue(site, idx):
    iss = site.issues[idx]
    root = "../../"
    prev_i = site.issues[idx - 1] if idx > 0 else None
    next_i = site.issues[idx + 1] if idx + 1 < len(site.issues) else None
    here = f"{iss.date:%m%d}.html"
    lead = pick_lead(iss)
    topics = assign_topics(iss)

    toc = "".join(
        f'<li class="cat-{CATEGORIES[c][0]}" data-cat="{esc(c)}" data-n="{len(items)}"><a href="#{SLUGS[c]}">'
        f'<span class="toc-name">{esc(c)}</span><span class="toc-n">{len(items)}</span></a></li>'
        for c, items in iss.sections
    )
    # 1면 주요 기사: 머리기사 아래 빈 곳을 채운다. 섹션마다 대표 기사(사진 우선) 하나씩,
    # 섹션에 기사가 1건 이상 남을 때만 가져온다. 시황표가 길면(행 9개 이상) 4건, 짧으면 2건.
    limit = 4 if len(iss.markets) > 8 else 2
    front = []
    for c, items in iss.sections:
        rest = [it for it in items if it is not lead]
        if len(rest) < 2 or len(front) >= limit:
            continue
        front.append(next((it for it in rest if it.get("img")), rest[0]))
    if len(front) % 2:  # 두 칸 격자를 채우도록 짝수로
        front = front[:-1]
    taken = {id(lead)} | {id(it) for it in front}

    sections = []
    for c, items in iss.sections:
        cls, en = CATEGORIES[c]
        rest = [it for it in items if id(it) not in taken] or items
        feat = next((it for it in rest if it.get("img")), rest[0])
        others = [it for it in rest if it is not feat]
        sections.append(
            f'<section class="sec cat-{cls}" id="{SLUGS[c]}" aria-labelledby="h-{SLUGS[c]}" data-cat="{esc(c)}">'
            f'<span class="anchor-alias" id="cat-{esc(c)}" aria-hidden="true"></span>'
            f'<header class="sec-head"><span class="chip" aria-hidden="true">{esc(en)}</span>'
            f'<h2 class="sec-h" id="h-{SLUGS[c]}">{esc(c)}</h2>'
            f'<a class="permalink" href="#{SLUGS[c]}">🔗 이 섹션 링크</a></header>'
            f'<div class="sec-body">{story_html(feat, "feature")}'
            + (f'<div class="sec-list">{"".join(story_html(it, "card") for it in others)}</div>' if others else "")
            + "</div></section>"
        )

    def rel_href(other):
        return f"../{other.date:%Y}/{other.date:%m%d}.html"

    def nav_link(other, cls, label, none_label):
        if not other:
            return (f'<span class="pn {cls} disabled" aria-disabled="true">'
                    f'<span class="pn-l">{none_label}</span></span>')
        return (f'<a class="pn {cls}" href="{rel_href(other)}" rel="{cls}" data-key="{cls}">'
                f'<span class="pn-l">{label} · {esc(other.md)}</span>'
                f'<span class="pn-t">{esc(other.theme)}</span></a>')

    content = render(load_tpl("issue.html"), {
        "here": here,
        "archive_href": "../index.html",
        "label": esc(iss.label),
        "edition": esc(EDITIONS[iss.edition]),
        "edition_code": esc(iss.edition),
        "count": len(iss.items),
        "theme": esc(iss.theme),
        "greeting": greeting_html(iss),
        "lead": story_html(lead, "lead", lazy=False),
        "front": (f'<div class="front-more"><h2 class="rail-h">주요 기사</h2><div class="front-more-grid">'
                  f'{"".join(story_html(it, "front") for it in front)}</div></div>' if front else ""),
        "markets": markets_html(iss.markets, iss.date),
        "calendar": calendar_html(load_calendar(iss.date)),
        "brief": brief_html(iss, topics),
        "topics": topics_html(topics, iss),
        "toc": toc,
        "sections": "".join(sections),
        "prev": nav_link(prev_i, "prev", "← 이전 호", "이전 호 없음"),
        "next": nav_link(next_i, "next", "다음 호 →", "다음 호 없음"),
    })

    url = site.abs(iss.path)
    title = f"{site.name} · {iss.md} · {iss.theme}"
    desc = issue_description(iss)
    image = lead.get("img") or ""
    published = f"{iss.date.isoformat()}T07:00:00+09:00"
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": desc,
        "url": url,
        "datePublished": published,
        "inLanguage": "ko",
        **({"image": image} if image else {}),
        "isPartOf": {"@type": "WebSite", "name": site.name, "url": site.abs("")},
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": len(iss.items),
            "itemListElement": [
                {"@type": "ListItem", "position": n, "name": it["_t"], "url": it["url"]}
                for n, it in enumerate(iss.items, 1)
            ],
        },
    }
    head = "\n".join([
        f'<meta property="og:site_name" content="{esc(site.name)}">',
        f'<meta property="og:type" content="article">',
        f'<meta property="og:title" content="{esc(title)}">',
        f'<meta property="og:description" content="{esc(desc)}">',
        f'<meta property="og:url" content="{esc(url)}">',
        f'<meta property="og:locale" content="ko_KR">',
        f'<meta property="article:published_time" content="{published}">',
        *([f'<meta property="og:image" content="{esc(image)}">'] if image else []),
        f'<meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">',
        f'<meta name="twitter:title" content="{esc(title)}">',
        f'<meta name="twitter:description" content="{esc(desc)}">',
        *([f'<meta name="twitter:image" content="{esc(image)}">'] if image else []),
        *([f'<link rel="prev" href="{rel_href(prev_i)}">'] if prev_i else []),
        *([f'<link rel="next" href="{rel_href(next_i)}">'] if next_i else []),
        f'<script type="application/ld+json">{json_ld(ld)}</script>',
    ])
    write(iss.path, site.page(
        rel_path=iss.path, root=root, title=title, description=desc, content=content,
        tab="today" if iss is site.latest else "", bar_date=iss.date_ko, weather=iss.weather or {},
        bar_right=f"제{iss.no}호 · {EDITIONS[iss.edition]}", head_extra=head,
        body_class="page-issue", bar_time=pub_line(iss, site.times),
    ))


UPDATE_MIN_GAP = dt.timedelta(minutes=10)  # 발행 직후 보강·재업로드는 '업데이트'로 치지 않는다


def data_times():
    """git 기록에서 data 파일별 (첫 커밋 시각, 마지막 '사람' 커밋 시각)을 KST로 돌려준다.
    github-actions[bot] 의 보강 커밋(사진·지수·날씨)은 업데이트로 치지 않는다.
    git이 없거나 얕은 복제(기록이 잘린 상태)면 빈 dict — 화면에 시각을 넣지 않는다."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8", timeout=60)
    try:
        if git("rev-parse", "--is-shallow-repository").stdout.strip() != "false":
            return {}
        r = git("log", "--format=@%aI\t%an", "--name-only", "--", "data")
    except (OSError, subprocess.SubprocessError):
        return {}
    if r.returncode:
        return {}
    times, cur, bot = {}, None, False
    for line in r.stdout.splitlines():  # 최신 커밋부터 나온다
        if line.startswith("@"):
            ts, _, name = line[1:].partition("\t")
            cur, bot = dt.datetime.fromisoformat(ts).astimezone(KST), "[bot]" in name
        elif line.strip() and cur:
            name = os.path.basename(line.strip())
            first, last = times.get(name, (None, None))
            times[name] = (cur, last if last or bot else cur)
    return times


def pub_line(iss, times):
    """마스트헤드 날짜 아래 '06:12 발행 · 17:16 업데이트'. 그날 처음 올라온 호에만 붙인다
    (지난 호를 나중에 한꺼번에 올린 경우 발행 시각이 실제와 달라서 생략)."""
    first, last = times.get(f"{iss.date.isoformat()}.json", (None, None))
    if not first or first.date() != iss.date:
        return ""
    def t(d, word):
        label = d.strftime("%H:%M") if d.date() == iss.date else f"{d.month}/{d.day} {d.strftime('%H:%M')}"
        return f'<time datetime="{d.isoformat(timespec="minutes")}">{label}</time> {word}'
    parts = [t(first, "발행")]
    if last and last - first >= UPDATE_MIN_GAP:
        parts.append(t(last, "업데이트"))
    return f'<span class="mh-time">{" · ".join(parts)}</span>'


GREET_RE = re.compile(r"^(?P<d>.+?),\s*좋은 아침입니다\s*$")


def greeting_html(iss):
    """'M월 D일 X요일, 좋은 아침입니다' 의 인사말 부분만 따로 감싼다.
    app.js 가 그날 호를 그날 볼 때 시간대(아침·오후·저녁)에 맞춰 바꾸고, 지난 호에서는 날짜만 남긴다.
    스크립트가 없으면 원래 문구가 그대로 보인다."""
    if iss.title == iss.theme:
        return ""
    m = GREET_RE.match(iss.title)
    if not m:
        return esc(iss.title)
    return (f'<span data-greet="{iss.date.isoformat()}">{esc(m["d"])}'
            f'<span class="greet-w">, 좋은 아침입니다</span></span>')


def build_archive(site):
    root = "../"
    years = {}
    for iss in reversed(site.issues):
        years.setdefault(iss.date.year, []).append(iss)
    blocks = []
    for year, lst in years.items():
        rows = []
        for iss in lst:
            d = iss.date
            cats = " · ".join(esc(c) for c in iss.cats)
            heads = "".join(f"<li>{esc(it['_t'])}</li>" for it in iss.items[:3])
            lead = pick_lead(iss)
            rows.append(
                f'<li class="arow"><a href="{d:%Y}/{d:%m%d}.html">'
                f'<div class="adate"><time datetime="{d.isoformat()}"><span class="ad-d">{d.day}</span>'
                f'<span class="ad-m">{d.month}월 · {WEEKDAYS[d.weekday()]}</span></time>'
                f'<span class="ad-no">제{iss.no}호</span></div>'
                f'<div class="abody"><p class="a-ed"><span class="ed ed-{esc(iss.edition)}">{esc(EDITIONS[iss.edition])}</span>'
                f'<span class="a-n">기사 {len(iss.items)}건</span></p>'
                f'<h3 class="a-theme">{esc(iss.theme)}</h3>'
                f'<p class="a-cats">{cats}</p>'
                f'<ul class="a-heads" aria-label="대표 제목">{heads}</ul></div>'
                f'{thumb_html(lead, CATEGORIES[lead["cat"]][0], link=False)}'
                "</a></li>"
            )
        blocks.append(f'<section class="year"><h2 class="year-h"><span>{year}</span></h2>'
                      f'<ol class="arows">{"".join(rows)}</ol></section>')
    content = render(load_tpl("archive.html"), {
        "count": len(site.issues),
        "years": "".join(blocks),
    })
    rel = "newsletters/index.html"
    head = (f'<meta property="og:type" content="website">\n'
            f'<meta property="og:title" content="{esc(site.name)} · 지난 호">\n'
            f'<meta property="og:url" content="{esc(site.abs("newsletters/"))}">')
    write(rel, site.page(rel_path=rel, root=root, title=f"{site.name} · 지난 호",
                         description=f"{site.name} 지난 호 {len(site.issues)}개", content=content,
                         tab="archive", bar_date=site.latest.date_ko,
                         bar_right=f"지금까지 {len(site.issues)}개 호", head_extra=head,
                         body_class="page-archive"))


def build_search(site):
    entries = []
    for iss in reversed(site.issues):
        for it in iss.items:
            entries.append({"d": iss.date.isoformat(), "c": it["cat"], "t": it["_t"],
                            "s": it["src"], "u": it["url"], "p": iss.path, "i": it["id"], "tm": it["time"]})
    with open(os.path.join(OUT, "search.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(entries, f, ensure_ascii=False, separators=(",", ":"))
    rel = "search/index.html"
    write(rel, site.page(rel_path=rel, root="../", title=f"{site.name} · 검색",
                         description=f"{site.name} 기사 제목 검색", content=load_tpl("search.html"),
                         tab="search", bar_date=site.latest.date_ko, body_class="page-search"))


def build_root_files(site):
    latest = site.latest.path
    write("index.html", f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(site.name)}</title>
<meta http-equiv="refresh" content="0; url={latest}">
<link rel="canonical" href="{esc(site.abs(latest))}">
<link rel="icon" href="static/favicon.svg" type="image/svg+xml">
<meta name="robots" content="noindex">
<style>body{{font-family:"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",system-ui,sans-serif;padding:2rem;background:#f5f5f0;color:#1d2330}}a{{color:#2f5fb0}}@media(prefers-color-scheme:dark){{body{{background:#0f1520;color:#e8edf6}}a{{color:#8db4f0}}}}</style>
</head>
<body>
<p>최신 호로 이동합니다… <a href="{latest}">{esc(site.latest.date_ko)} 호 열기</a></p>
</body>
</html>
""")
    write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {site.abs('sitemap.xml')}\n")

    urls = [(site.abs("newsletters/"), site.latest.date),
            (site.abs("search/"), site.latest.date)]
    urls += [(site.abs(i.path), i.date) for i in reversed(site.issues)]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sm += [f"  <url><loc>{esc(u)}</loc><lastmod>{d.isoformat()}</lastmod></url>" for u, d in urls]
    sm.append("</urlset>")
    write("sitemap.xml", "\n".join(sm) + "\n")

    def ts(d):
        return f"{d.isoformat()}T07:00:00+09:00"
    feed = ['<?xml version="1.0" encoding="utf-8"?>',
            '<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="ko">',
            f"  <title>{esc(site.name)}</title>",
            f'  <link rel="alternate" href="{esc(site.abs("newsletters/"))}"/>',
            f'  <link rel="self" href="{esc(site.abs("feed.xml"))}"/>',
            f"  <id>{esc(site.abs(''))}</id>",
            f"  <updated>{ts(site.latest.date)}</updated>",
            f"  <author><name>{esc(site.name)}</name></author>"]
    for iss in list(reversed(site.issues))[:FEED_LIMIT]:
        u = site.abs(iss.path)
        feed += ["  <entry>",
                 f"    <title>{esc(iss.md)} · {esc(iss.theme)}</title>",
                 f'    <link rel="alternate" href="{esc(u)}"/>',
                 f"    <id>{esc(u)}</id>",
                 f"    <updated>{ts(iss.date)}</updated>",
                 "  </entry>"]
    feed.append("</feed>")
    write("feed.xml", "\n".join(feed) + "\n")

    # RSS 2.0 (제목·링크·요약 description 만)
    import email.utils
    def rfc822(d):
        return email.utils.format_datetime(dt.datetime(d.year, d.month, d.day, 7, 0, tzinfo=KST))
    rss = ['<?xml version="1.0" encoding="utf-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
           "<channel>",
           f"  <title>{esc(site.name)}</title>",
           f"  <link>{esc(site.abs('newsletters/'))}</link>",
           f"  <description>{esc(site.cfg.get('description', site.name))}</description>",
           "  <language>ko</language>",
           f'  <atom:link href="{esc(site.abs("rss.xml"))}" rel="self" type="application/rss+xml"/>',
           f"  <lastBuildDate>{rfc822(site.latest.date)}</lastBuildDate>"]
    for iss in list(reversed(site.issues))[:FEED_LIMIT]:
        u = site.abs(iss.path)
        rss += ["  <item>",
                f"    <title>{esc(iss.md)} · {esc(iss.theme)}</title>",
                f"    <link>{esc(u)}</link>",
                f'    <guid isPermaLink="true">{esc(u)}</guid>',
                f"    <description>{esc(issue_description(iss))}</description>",
                f"    <pubDate>{rfc822(iss.date)}</pubDate>",
                "  </item>"]
    rss += ["</channel>", "</rss>"]
    write("rss.xml", "\n".join(rss) + "\n")

    # /latest/ : 항상 최신 호로 가는 고정 주소
    write("latest/index.html", f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(site.name)} · 최신 호</title>
<meta http-equiv="refresh" content="0; url=../{latest}">
<link rel="canonical" href="{esc(site.abs(latest))}">
<meta name="robots" content="noindex">
<script>location.replace("../{latest}" + location.hash);</script>
</head>
<body><p><a href="../{latest}">최신 호({esc(site.latest.date_ko)}) 열기</a></p></body>
</html>
""")
    write(".nojekyll", "")
    build_404(site)


def build_404(site):
    """GitHub Pages가 없는 주소에 보여 주는 404.html.
    메일 버튼이 그날 호(newsletters/YYYY/MMDD.html)를 가리키므로, 업로드·배포 전에 열었거나
    업로드가 실패한 날에도 빈 오류 화면 대신 안내와 최신 호 링크를 보여 준다.
    404 페이지는 어느 깊이의 주소에서나 쓰이므로 링크는 사이트 절대 경로로 만든다."""
    from urllib.parse import urlsplit
    root = urlsplit(site.base).path.rstrip("/") + "/"
    latest = esc(root + site.latest.path)
    content = f"""<section class="notfound" style="max-width:40rem;margin:3rem auto;padding:0 1rem">
<h1 id="nf-title" style="font-size:1.6rem;margin:0 0 .75rem">페이지를 찾을 수 없습니다</h1>
<p id="nf-desc">주소가 바뀌었거나 없는 페이지입니다.</p>
<p style="margin-top:1.5rem"><a href="{latest}">최신 호({esc(site.latest.date_ko)}) 보기</a>
 · <a href="{esc(root)}newsletters/">지난 호 목록</a></p>
</section>
<script>
(function () {{
  var m = location.pathname.match(/newsletters\\/(\\d{{4}})\\/(\\d{{2}})(\\d{{2}})\\.html$/);
  if (!m) return;
  var mo = +m[2], d = +m[3];
  document.getElementById("nf-title").textContent = mo + "월 " + d + "일 호는 아직 올라오지 않았습니다";
  document.getElementById("nf-desc").textContent =
    "그날 호는 아침 메일 발송 뒤 몇 분 안에 사이트에 올라옵니다. 잠시 뒤 새로고침해 보세요. 계속 보이지 않으면 그날 사이트 반영이 실패한 것입니다.";
}})();
</script>"""
    write("404.html", site.page(rel_path="404.html", root=root, title=f"{site.name} · 페이지 없음",
                                description=f"{site.name} 페이지 없음", content=content, tab="",
                                bar_date=site.latest.date_ko, head_extra='<meta name="robots" content="noindex">'))


def main():
    with open(os.path.join(ROOT, "site.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    issues = load_issues()
    for n, iss in enumerate(issues, 1):
        iss.no = n  # 제N호
    site = Site(cfg, issues)
    site.times = data_times()

    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    shutil.copytree(STATIC_DIR, os.path.join(OUT, "static"))

    for i in range(len(issues)):
        build_issue(site, i)
    build_archive(site)
    build_search(site)
    build_root_files(site)
    print(f"빌드 완료: {len(issues)}개 호, 최신 {site.latest.date.isoformat()} → {OUT}")


if __name__ == "__main__":
    main()
