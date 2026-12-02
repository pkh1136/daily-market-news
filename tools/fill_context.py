#!/usr/bin/env python3
"""각 호(data/YYYY-MM-DD.json)에 전 거래일 지수 종가(markets)와 서울 날씨(weather)를 채운다.

  python tools/fill_context.py                     # 모든 호, 비어 있는 것만 (결과만 출력)
  python tools/fill_context.py --write             # data/*.json 에 기록
  python tools/fill_context.py --write --recent 7  # 최근 7개 호만 (빌드 때 사용)
  python tools/fill_context.py --write --force-markets 2026-12-02   # 그 날짜의 markets 를 다시 계산

- 지수: 아침에 나오는 호이므로, 호 날짜보다 앞선 가장 최근 거래일의 종가를 쓴다.
  코스피·코스닥은 네이버 금융, 다우존스·나스닥·S&P500은 Yahoo Finance 일별 시세.
- 날씨: Open-Meteo 일별 예보(서울 시청 좌표)에서 호 날짜의 날씨·최저/최고기온·강수확률.
표준 라이브러리만 사용. 가져오지 못한 값은 비워 둔다(빌드는 막지 않는다).
"""
import argparse
import datetime as dt
import glob
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
SEOUL = (37.5665, 126.9780)
MAX_GAP_DAYS = 6  # 이보다 오래된 종가밖에 없으면 비워 둔다

# (표시 이름, 출처, 코드, 실패 시 Yahoo 대체 코드)
INDICES = [
    ("코스피", "naver", "KOSPI", "^KS11"),
    ("코스닥", "naver", "KOSDAQ", "^KQ11"),
    ("다우존스", "yahoo", "^DJI", None),
    ("나스닥", "yahoo", "^IXIC", None),
    ("S&P500", "yahoo", "^GSPC", None),
]
NAMES = [n for n, *_ in INDICES]


def src_of(name):
    return next(s for n, s, *_ in INDICES if n == name)

WMO = {
    0: ("☀️", "맑음"), 1: ("🌤️", "대체로 맑음"), 2: ("⛅", "구름 조금"), 3: ("☁️", "흐림"),
    45: ("🌫️", "안개"), 48: ("🌫️", "안개"),
    51: ("🌦️", "이슬비"), 53: ("🌦️", "이슬비"), 55: ("🌦️", "이슬비"),
    56: ("🌧️", "어는 비"), 57: ("🌧️", "어는 비"),
    61: ("🌧️", "비"), 63: ("🌧️", "비"), 65: ("🌧️", "강한 비"),
    66: ("🌧️", "어는 비"), 67: ("🌧️", "어는 비"),
    71: ("🌨️", "눈"), 73: ("🌨️", "눈"), 75: ("❄️", "많은 눈"), 77: ("🌨️", "싸락눈"),
    80: ("🌦️", "소나기"), 81: ("🌦️", "소나기"), 82: ("⛈️", "강한 소나기"),
    85: ("🌨️", "소낙눈"), 86: ("🌨️", "소낙눈"),
    95: ("⛈️", "뇌우"), 96: ("⛈️", "뇌우·우박"), 99: ("⛈️", "뇌우·우박"),
}


def get_json(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)


def num(s):
    return float(str(s).replace(",", ""))


def series_naver(code, pages=2):
    """{date: (close, pct, point_change)}"""
    out = {}
    for page in range(1, pages + 1):
        rows = get_json(f"https://m.stock.naver.com/api/index/{code}/price?pageSize=60&page={page}")
        for r in rows:
            close, pct = num(r["closePrice"]), num(r["fluctuationsRatio"])
            pt = abs(num(r["compareToPreviousClosePrice"])) * (1 if pct >= 0 else -1)
            out[dt.date.fromisoformat(r["localTradedAt"])] = (close, pct, pt)
    return out


def series_yahoo(sym):
    q = urllib.request.quote(sym, safe="")
    d = get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{q}?range=6mo&interval=1d")
    r = d["chart"]["result"][0]
    off = r["meta"].get("gmtoffset", 0)
    closes = r["indicators"]["quote"][0]["close"]
    pts = []
    for t, c in zip(r["timestamp"], closes):
        if c is None:
            continue
        day = (dt.datetime.fromtimestamp(t + off, dt.timezone.utc)).date()
        pts.append((day, float(c)))
    out = {}
    for (d0, c0), (d1, c1) in zip(pts, pts[1:]):
        out[d1] = (c1, (c1 / c0 - 1) * 100, c1 - c0)
    return out


def markets_for(day, series):
    rows = []
    for name, _, code, _alt in INDICES:
        s = series.get(code) or {}
        prior = [d for d in s if d < day]
        if not prior:
            continue
        d = max(prior)
        if (day - d).days > MAX_GAP_DAYS:
            continue
        close, pct, pt = s[d]
        pct = round(pct, 2)
        rows.append({
            "name": name,
            "value": f"{close:,.2f}",
            "change": f"{pct:+.2f}%",
            "delta": f"{pt:+,.2f}",
            "dir": "up" if pct > 0 else "down" if pct < 0 else "flat",
            "asof": d.isoformat(),
            "cc": "kr" if src_of(name) == "naver" else "us",
        })
    return rows


def weather_series(first, last):
    today = dt.date.today()
    past = max(0, min(92, (today - first).days + 1))
    fut = max(1, min(16, (last - today).days + 2))
    d = get_json("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
                 "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
                 "&timezone=Asia%%2FSeoul&past_days=%d&forecast_days=%d" % (SEOUL[0], SEOUL[1], past, fut))
    dd = d["daily"]
    out = {}
    for i, day in enumerate(dd["time"]):
        code = dd["weather_code"][i]
        if code is None or dd["temperature_2m_max"][i] is None:
            continue
        icon, desc = WMO.get(int(code), ("🌡️", "날씨"))
        pop = dd["precipitation_probability_max"][i]
        out[dt.date.fromisoformat(day)] = {
            "city": "서울", "code": int(code), "icon": icon, "desc": desc,
            "tmin": round(dd["temperature_2m_min"][i]), "tmax": round(dd["temperature_2m_max"][i]),
            "pop": None if pop is None else int(pop),
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--recent", type=int, default=0)
    ap.add_argument("--force-markets", nargs="*", default=[], metavar="YYYY-MM-DD")
    ap.add_argument("--force-weather", nargs="*", default=[], metavar="YYYY-MM-DD")
    a = ap.parse_args()

    files = sorted(glob.glob(os.path.join(DATA, "*.json")))
    if a.recent:
        files = files[-a.recent:]
    docs = {}
    for f in files:
        try:
            with open(f, encoding="utf-8-sig") as fh:
                docs[f] = json.load(fh)
            dt.date.fromisoformat(docs[f]["date"])
        except Exception as e:  # noqa: BLE001  (검사는 build.py 가 한다)
            print(f"건너뜀 {os.path.basename(f)}: {e}", file=sys.stderr)
            docs.pop(f, None)
    if not docs:
        return
    def incomplete(d):  # 비었거나, 자동으로 채운 지수 중 빠진 것이 있으면 다시 채운다
        m = d.get("markets") or []
        auto = m and all(isinstance(x, dict) and x.get("asof") for x in m)
        return not m or (auto and ({x.get("name") for x in m} != set(NAMES)
                                   or any("delta" not in x for x in m)))
    need_m = [f for f, d in docs.items() if incomplete(d) or d["date"] in a.force_markets]
    need_w = [f for f, d in docs.items() if not d.get("weather") or d["date"] in a.force_weather]
    print(f"{len(docs)}개 호, 지수 필요 {len(need_m)}, 날씨 필요 {len(need_w)}", file=sys.stderr)

    series = {}
    if need_m:
        for name, src, code, alt in INDICES:
            try:
                series[code] = series_naver(code) if src == "naver" else series_yahoo(code)
            except Exception as e:  # noqa: BLE001
                print(f"지수 {name} 가져오기 실패: {type(e).__name__} {e}", file=sys.stderr)
                if alt:
                    try:
                        series[code] = series_yahoo(alt)
                        print(f"  → {name}: Yahoo {alt}로 대체", file=sys.stderr)
                    except Exception as e2:  # noqa: BLE001
                        print(f"  → {name} 대체도 실패: {type(e2).__name__} {e2}", file=sys.stderr)
    wx = {}
    if need_w:
        days = [dt.date.fromisoformat(docs[f]["date"]) for f in need_w]
        try:
            wx = weather_series(min(days), max(days))
        except Exception as e:  # noqa: BLE001
            print(f"날씨 가져오기 실패: {type(e).__name__} {e}", file=sys.stderr)

    changed = set()
    for f in need_m:
        d = docs[f]
        rows = markets_for(dt.date.fromisoformat(d["date"]), series)
        if rows:
            d["markets"] = rows
            changed.add(f)
        print(d["date"], "markets", " | ".join(f'{r["name"]} {r["value"]} {r["change"]} ({r["asof"]})' for r in rows) or "없음")
    for f in need_w:
        d = docs[f]
        w = wx.get(dt.date.fromisoformat(d["date"]))
        if w:
            d["weather"] = w
            changed.add(f)
        print(d["date"], "weather", f'{w["icon"]} {w["desc"]} {w["tmin"]}°/{w["tmax"]}° {w["pop"]}%' if w else "없음")

    if a.write:
        for f in changed:
            d = docs[f]
            order = ["date", "edition", "label", "title", "theme", "weather", "markets", "items"]
            out = {k: d[k] for k in order if k in d}
            out.update({k: v for k, v in d.items() if k not in out})
            with open(f, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(out, fh, ensure_ascii=False, indent=1)
                fh.write("\n")
        print(f"{len(changed)}개 파일 갱신", file=sys.stderr)


if __name__ == "__main__":
    main()
