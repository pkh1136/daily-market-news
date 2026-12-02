#!/usr/bin/env python3
"""빌드 결과(_site/)와 데이터(data/*.json)를 함께 검사한다. build.py 다음에 실행한다.

  python tools/validate.py            # 모든 호
  python tools/validate.py --latest 3 # 최근 3개 호만

error 가 하나라도 있으면 종료 코드 1 (GitHub Actions 는 배포하지 않는다). warning 은 출력만 한다.
검사 항목과 수준은 CHECKS 표에 있다(README 의 '자동 검증' 표와 같다).
"""
import argparse
import collections
import glob
import json
import os
import re
import sys
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from textutil import item_datetime, KST  # noqa: E402
import datetime as dt  # noqa: E402

SITE = os.path.join(ROOT, "_site")
DATA = os.path.join(ROOT, "data")
SOURCE_SHARE_LIMIT = 0.60
PUBLISH_HOUR = 7  # 호 날짜 07:00 KST 이후 시각의 기사는 '미래 기사'로 본다

# 코드: (수준, 설명)
CHECKS = {
    "COUNT_HEADER": ("error", "헤더 '기사 N건'과 실제 기사 수 불일치"),
    "COUNT_TOC": ("error", "목차 섹션별 건수 합·섹션별 건수와 실제 기사 수 불일치"),
    "SECTION_EMPTY": ("error", "기사가 없는 섹션, 또는 목차에 있는데 본문에 없는 섹션"),
    "REQUIRED": ("error", "필수 필드(제목·링크·매체·시각·분류) 누락"),
    "URL_SCHEME": ("error", "기사 링크가 http(s)가 아님"),
    "DUP_URL": ("error", "같은 호 안에서 같은 기사 URL 중복"),
    "MARKET_MATH": ("error", "시황표 산술 불일치(종가-등락=전일, 등락률 재계산 오차 0.01%p 초과)"),
    "IMG_ALT": ("error", "img 에 alt 속성 없음(장식용은 alt=\"\" 로 명시)"),
    "PREVNEXT": ("error", "이전/다음 호 링크 대상 파일 없음"),
    "HTTP_LINK": ("warning", "https 가 아닌 http 링크"),
    "DUP_TITLE": ("warning", "같은 호 안에서 같은 제목 중복"),
    "FUTURE_TIME": ("warning", "기사 시각이 발행 시각(호 날짜 07:00 KST)보다 뒤"),
    "TIME_FORMAT": ("warning", "기사 시각이 'MM/DD HH:MM' 형식이 아님"),
    "SOURCE_SHARE": ("warning", f"한 매체 비중이 {int(SOURCE_SHARE_LIMIT * 100)}% 초과"),
    "MARKET_MISSING": ("warning", "시황표 값이 비어 '–'로 표시됨, 또는 산술 검증에 필요한 등락 포인트 없음"),
}


class Report:
    def __init__(self):
        self.rows = []

    def add(self, code, where, msg):
        self.rows.append((CHECKS[code][0], code, where, msg))

    def errors(self):
        return [r for r in self.rows if r[0] == "error"]


def num(s):
    try:
        return float(str(s).replace(",", "").replace("%", "").replace("+", "").replace("bp", "").strip())
    except ValueError:
        return None


def check_data(d, fname, rep):
    date = dt.date.fromisoformat(d["date"])
    items = d.get("items") or []
    urls = collections.Counter()
    titles = collections.Counter()
    for it in items:
        where = f"{fname} [{it.get('id')}]"
        for k in ("title", "url", "src", "time", "cat"):
            if not isinstance(it.get(k), str) or not it[k].strip():
                rep.add("REQUIRED", where, f"{k} 없음")
        u = it.get("url") or ""
        p = urlsplit(u)
        if p.scheme not in ("http", "https") or not p.netloc:
            rep.add("URL_SCHEME", where, u)
        elif p.scheme == "http":
            rep.add("HTTP_LINK", where, u)
        urls[u] += 1
        titles[(it.get("title") or "").strip()] += 1
        t = item_datetime(it.get("time"), date)
        if t is None:
            rep.add("TIME_FORMAT", where, repr(it.get("time")))
        elif t > dt.datetime(date.year, date.month, date.day, PUBLISH_HOUR, 0, tzinfo=KST):
            rep.add("FUTURE_TIME", where, f"{t:%Y-%m-%d %H:%M} > {date} {PUBLISH_HOUR:02d}:00")
    for u, n in urls.items():
        if u and n > 1:
            rep.add("DUP_URL", fname, f"{n}번: {u}")
    for t, n in titles.items():
        if t and n > 1:
            rep.add("DUP_TITLE", fname, f"{n}번: {t}")
    if items:
        src = collections.Counter(it.get("src") for it in items)
        top, n = src.most_common(1)[0]
        if n / len(items) > SOURCE_SHARE_LIMIT:
            rep.add("SOURCE_SHARE", fname, f"{top} {n}/{len(items)} ({n / len(items):.0%})")

    for m in d.get("markets") or []:
        where = f"{fname} markets[{m.get('name')}]"
        val = num(m.get("value"))
        if val is None:
            rep.add("MARKET_MISSING", where, "값 없음")
            continue
        if not m.get("delta"):
            rep.add("MARKET_MISSING", where, "등락 포인트(delta) 없어 산술 검증 생략")
            continue
        delta = num(m["delta"])
        # 표시 자릿수만큼의 반올림 오차는 허용한다(예: 비트코인은 정수 표시)
        dec = len(str(m["value"]).replace("%", "").split(".")[1]) if "." in str(m["value"]) else 0
        tol = 1.01 * 10 ** -dec
        if m.get("unit") == "pct":  # 금리: 값(%)과 변동(bp)
            prev = val - delta / 100
            if m.get("prev") is not None and abs(prev - float(m["prev"])) > tol + 0.0005:
                rep.add("MARKET_MATH", where, f"값-변동={prev:.3f} ≠ 전일 {m['prev']}")
            want = {"up": delta > 0, "down": delta < 0, "flat": delta == 0}.get(m.get("dir"))
            if want is False:
                rep.add("MARKET_MATH", where, f"dir={m.get('dir')} 인데 변동 {delta:+}bp")
            continue
        prev = val - delta
        if prev <= 0:
            rep.add("MARKET_MATH", where, f"전일 종가 계산값 {prev}")
            continue
        pct = num(m.get("change"))
        if pct is None:
            rep.add("MARKET_MISSING", where, "등락률 없음")
            continue
        calc = delta / prev * 100
        if abs(calc - pct) > 0.01 + 1e-9:
            rep.add("MARKET_MATH", where, f"표기 {pct:+.2f}% vs 재계산 {calc:+.4f}% (전일 {prev:,.2f})")
        if m.get("prev") is not None and abs(prev - float(m["prev"])) > 2 * tol:
            rep.add("MARKET_MATH", where, f"종가-등락={prev:,.2f} ≠ 기록된 전일 {float(m['prev']):,.2f}")
        want = {"up": delta > 0, "down": delta < 0, "flat": delta == 0}.get(m.get("dir"))
        if want is False:
            rep.add("MARKET_MATH", where, f"dir={m.get('dir')} 인데 등락 {delta:+}")


def check_html(d, fname, rep):
    date = dt.date.fromisoformat(d["date"])
    rel = f"newsletters/{date:%Y}/{date:%m%d}.html"
    path = os.path.join(SITE, *rel.split("/"))
    if not os.path.exists(path):
        rep.add("PREVNEXT", fname, f"{rel} 가 생성되지 않음")
        return
    h = open(path, encoding="utf-8").read()
    where = rel
    n_items = len(d.get("items") or [])
    m = re.search(r'class="front-n" data-count="(\d+)"', h)
    articles = re.findall(r'<article class="st [^"]*"[^>]*?\sdata-cat="([^"]*)"', h)
    if not m or int(m.group(1)) != n_items or len(articles) != n_items:
        rep.add("COUNT_HEADER", where, f"헤더 {m.group(1) if m else '?'} / 본문 기사 {len(articles)} / 데이터 {n_items}")
    toc = {c: int(n) for c, n in re.findall(r'<li class="[^"]*"[^>]*?\sdata-cat="([^"]*)"[^>]*?\sdata-n="(\d+)"', h)}
    per = collections.Counter(articles)
    if sum(toc.values()) != len(articles):
        rep.add("COUNT_TOC", where, f"목차 합 {sum(toc.values())} ≠ 기사 {len(articles)}")
    for c, n in toc.items():
        if per.get(c, 0) != n:
            rep.add("COUNT_TOC", where, f"'{c}' 목차 {n} ≠ 본문 {per.get(c, 0)}")
        if per.get(c, 0) == 0 or f'data-cat="{c}">' not in h.replace("&amp;", "&"):
            rep.add("SECTION_EMPTY", where, f"'{c}' 섹션 없음/비어 있음")
    for c in per:
        if c not in toc:
            rep.add("SECTION_EMPTY", where, f"'{c}' 기사가 있는데 목차에 없음")
    for tag in re.findall(r"<img\b[^>]*>", h):
        if not re.search(r'\salt="', tag):
            rep.add("IMG_ALT", where, tag[:90])
    for href in re.findall(r'<a class="pn [^"]*" href="([^"]+)"', h) + re.findall(r'<link rel="(?:prev|next)" href="([^"]+)"', h):
        target = os.path.normpath(os.path.join(os.path.dirname(path), href.split("#")[0]))
        if not os.path.exists(target):
            rep.add("PREVNEXT", where, f"{href} 없음")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--latest", type=int, default=0)
    ap.add_argument("--quiet-warnings", action="store_true")
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(DATA, "*.json")))
    if a.latest:
        files = files[-a.latest:]
    rep = Report()
    for f in files:
        fname = os.path.basename(f)
        with open(f, encoding="utf-8-sig") as fh:
            d = json.load(fh)
        check_data(d, fname, rep)
        check_html(d, fname, rep)
    errs = rep.errors()
    warns = [r for r in rep.rows if r[0] == "warning"]
    for lvl, code, where, msg in errs + ([] if a.quiet_warnings else warns):
        tag = "ERROR" if lvl == "error" else "경고 "
        print(f"{tag} {code:14} {where}: {msg}")
    print(f"검증: {len(files)}개 호, error {len(errs)}건, warning {len(warns)}건")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
