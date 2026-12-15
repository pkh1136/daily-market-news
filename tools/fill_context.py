#!/usr/bin/env python3
"""각 호(data/YYYY-MM-DD.json)에 전 거래일 시황(markets)과 서울 날씨(weather)를 채운다.

  python tools/fill_context.py                       # 비어 있는 것만 (결과만 출력)
  python tools/fill_context.py --write               # data/*.json 에 기록
  python tools/fill_context.py --write --recent 7    # 최근 7개 호만 (빌드 때 사용)
  python tools/fill_context.py --write --force-markets 2026-12-02   # 그 날짜 markets 를 다시 계산
  python tools/fill_context.py --write --backfill    # 확장 지표(환율·금리 등)를 과거 호에도 채움 (승인 후에만)

시황
- 아침에 나오는 호이므로, 호 날짜보다 앞선 가장 최근 거래일의 종가를 쓴다.
- 출처는 기존 두 곳만 쓴다: 네이버 금융(국내 지수·원/달러·국고채·미 국채), Yahoo Finance 일별 시세(그 밖).
- 기본 지표 5종(CORE)은 모든 호에, 확장 지표(EXTENDED)는 EXTENDED_FROM 이후 호에만 채운다
  (과거 호 데이터는 --backfill 을 줄 때만 바꾼다).
- 값을 가져오지 못하면 행을 지우지 않고 값 "–" 로 남기고 경고를 출력한다.
- 행마다 close/prev(숫자)·delta·change·asof·hist(최근 20거래일 종가)를 기록해 tools/validate.py 가 산술을 검산한다.
날씨: Open-Meteo 일별 예보(서울 시청 좌표).
표준 라이브러리만 사용.
"""
import argparse
import datetime as dt
import glob
import json
import os
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Referer": "https://m.stock.naver.com/"}
SEOUL = (37.5665, 126.9780)
MAX_GAP_DAYS = 6       # 이보다 오래된 종가밖에 없으면 "–"
HIST_N = 20            # 스파크라인용 최근 종가 개수
EXTENDED_FROM = dt.date(2026, 12, 2)

# 이름, 그룹, 국가(국기), 단위, 출처, 코드, 대체(Yahoo), 소수 자릿수
#   단위: pt(지수) / krw(원) / usd($) / pct(금리 %, 변동은 bp)
CORE = [
    ("코스피", "index", "kr", "pt", "naver_index", "KOSPI", "^KS11", 2),
    ("코스닥", "index", "kr", "pt", "naver_index", "KOSDAQ", "^KQ11", 2),
    ("다우존스", "index", "us", "pt", "yahoo", "^DJI", None, 2),
    ("나스닥", "index", "us", "pt", "yahoo", "^IXIC", None, 2),
    ("S&P500", "index", "us", "pt", "yahoo", "^GSPC", None, 2),
]
EXTENDED = [
    ("필라델피아 반도체", "index", "us", "pt", "yahoo", "^SOX", None, 2),
    ("원/달러", "fxrate", "kr", "krw", "naver_fx", "FX_USDKRW", "KRW=X", 2),
    ("국고채 3년", "fxrate", "kr", "pct", "naver_bond", "KR3YT=RR", None, 3),
    ("국고채 10년", "fxrate", "kr", "pct", "naver_bond", "KR10YT=RR", None, 3),
    ("미 국채 10년", "fxrate", "us", "pct", "naver_bond", "US10YT=RR", "^TNX", 3),
    ("달러인덱스", "fxrate", "us", "pt", "yahoo", "DX-Y.NYB", None, 2),
    ("WTI", "cmdty", None, "usd", "yahoo", "CL=F", None, 2),
    ("금", "cmdty", None, "usd", "yahoo", "GC=F", None, 1),
    ("VIX", "cmdty", "us", "pt", "yahoo", "^VIX", None, 2),
    ("비트코인", "cmdty", None, "usd", "yahoo", "BTC-USD", None, 0),
]
SPECS = CORE + EXTENDED
CORE_NAMES = [s[0] for s in CORE]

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


def warn(msg):
    print("경고:", msg, file=sys.stderr)


def get_json(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)


def num(s):
    return float(str(s).replace(",", ""))


# ---------------------------------------------------------------- 시세: {date: close}  (등락은 연속 종가로 계산)
def series_naver_index(code):
    out = {}
    for page in (1, 2):
        for r in get_json(f"https://m.stock.naver.com/api/index/{code}/price?pageSize=60&page={page}"):
            out[dt.date.fromisoformat(r["localTradedAt"][:10])] = num(r["closePrice"])
    return out


def series_naver_market(category, code):
    out = {}
    for page in (1, 2, 3):
        q = urllib.parse.urlencode({"category": category, "reutersCode": code, "page": page})
        d = get_json(f"https://m.stock.naver.com/front-api/marketIndex/prices?{q}")
        rows = d.get("result") or []
        for r in rows:
            day = dt.date.fromisoformat(r["localTradedAt"][:10])
            out.setdefault(day, num(r["closePrice"]))
        if not rows:
            break
    return out


def series_yahoo(sym):
    q = urllib.parse.quote(sym, safe="")
    r = get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{q}?range=6mo&interval=1d")["chart"]["result"][0]
    off = r["meta"].get("gmtoffset", 0)
    out = {}
    for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]):
        if c is None:
            continue
        day = dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date()
        out.setdefault(day, float(c))  # 같은 날짜가 두 번이면 앞의 것(확정 일봉), 뒤는 진행 중인 봉
    return out


def pick_fresher(primary, fallback):
    """두 시세 중 가장 최근 종가일이 더 뒤인 쪽을 고른다. 같으면 primary(네이버)를 쓴다.
    네이버 지수 API가 늦게 갱신돼도 같은 지수의 Yahoo 시세가 더 최신이면 그쪽을 쓰도록 한다."""
    if not fallback:
        return primary, "네이버"
    if not primary:
        return fallback, "Yahoo"
    if max(fallback) > max(primary):
        return fallback, "Yahoo"
    return primary, "네이버"


def fetch(spec):
    name, _g, _cc, _u, src, code, alt, _nd = spec
    try:
        if src == "naver_index":
            s = series_naver_index(code)
            fb = None
            if alt:
                try:
                    fb = series_yahoo(alt)
                except Exception as e:  # noqa: BLE001
                    warn(f"  → {name}: Yahoo {alt} 확인 실패 ({type(e).__name__}), 네이버만 사용")
            chosen, srcname = pick_fresher(s, fb)
            if srcname == "Yahoo":
                warn(f"  → {name}: 네이버보다 최신인 Yahoo {alt} 종가를 사용")
            return chosen, srcname
        if src == "naver_fx":
            return series_naver_market("exchange", code), "네이버(하나은행 고시)"
        if src == "naver_bond":
            return series_naver_market("bond", code), "네이버"
        return series_yahoo(code), "Yahoo"
    except Exception as e:  # noqa: BLE001
        warn(f"{name} 가져오기 실패: {type(e).__name__} {e}")
        if alt:
            try:
                s = series_yahoo(alt)
                warn(f"  → {name}: Yahoo {alt}로 대체")
                return s, "Yahoo"
            except Exception as e2:  # noqa: BLE001
                warn(f"  → {name} 대체도 실패: {type(e2).__name__} {e2}")
        return {}, None


def fmt(x, nd):
    return f"{x:,.{nd}f}"


def row_for(day, spec, series, srcname, upto=None):
    """day 호의 행. upto 를 주면 그 날짜(포함)까지의 종가를 쓴다(장 마감 후 갱신용). 없으면 day 이전 거래일."""
    name, group, cc, unit, *_rest, nd = spec
    base = {"name": name, "group": group, "unit": unit}
    if cc:
        base["cc"] = cc
    cut = upto if upto is not None else day - dt.timedelta(days=1)
    days = sorted(d for d in series if d <= cut)
    if len(days) < 2 or (day - days[-1]).days > MAX_GAP_DAYS:
        warn(f"{day} {name}: 종가 없음 → '–'")
        return {**base, "value": "–", "change": "–", "dir": "flat"}
    d1, d0 = days[-1], days[-2]
    c1, c0 = series[d1], series[d0]
    delta = c1 - c0
    if unit == "pct":   # 금리: 변동을 bp 로
        bp = round(delta * 100, 1)
        change = f"{bp:+.1f}bp"
        delta_s = f"{bp:+.1f}"
        dir_ = "up" if bp > 0 else "down" if bp < 0 else "flat"
        value = f"{c1:.{nd}f}%"
    else:
        pct = round(delta / c0 * 100, 2)
        dl = round(delta, nd)
        change = f"{pct:+.2f}%"
        delta_s = f"{dl:+,.{nd}f}"
        dir_ = "up" if dl > 0 else "down" if dl < 0 else "flat"
        value = fmt(c1, nd)
    hist = [round(series[d], 4) for d in days[-HIST_N:]]
    return {**base, "value": value, "change": change, "delta": delta_s, "dir": dir_,
            "close": round(c1, 4), "prev": round(c0, 4), "asof": d1.isoformat(),
            "hist": hist, "src": srcname}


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


def wanted_specs(day, backfill):
    return SPECS if (backfill or day >= EXTENDED_FROM) else CORE


def needs_markets(d, backfill):
    """비었거나, 자동으로 채운 표인데 원하는 지표가 빠졌거나, 검산용 필드가 없거나, '–' 행이 있으면 다시 채운다."""
    m = d.get("markets") or []
    if not m:
        return True
    auto = all(isinstance(x, dict) and x.get("asof") for x in m if x.get("value") != "–")
    if not auto:
        return False  # 사람이 직접 넣은 표는 건드리지 않는다
    day = dt.date.fromisoformat(d["date"])
    names = {x.get("name") for x in m}
    want = {s[0] for s in wanted_specs(day, backfill)}
    if not want <= names:
        return True
    if any(x.get("value") == "–" for x in m):
        return True
    return day >= EXTENDED_FROM and any("prev" not in x or "hist" not in x for x in m)


KST_TZ = dt.timezone(dt.timedelta(hours=9))
KR_CLOSE_READY = dt.time(15, 40)   # 장 마감(15:30) 후 값이 확정되는 시각(여유 10분)


def kr_final_cutoff(now_kst):
    """지금 확정된 종가 중 가장 늦은 날짜. 장 마감 전에는 어제까지만 확정으로 본다."""
    today = now_kst.date()
    return today if now_kst.time() >= KR_CLOSE_READY else today - dt.timedelta(days=1)


KR_NAMES = {"코스피", "코스닥"}


def refresh_kr_close(docs, recent_files, now_kst):
    """장 마감 후 실행: 최근 호의 코스피·코스닥 행을 확정된 종가로 다시 쓴다.
    호 날짜 D 의 행 = min(D, 확정 기준일) 까지 가장 최근 종가. 다른 지표는 건드리지 않는다.
    반환: 바뀐 파일 집합."""
    cutoff = kr_final_cutoff(now_kst)
    specs = [s for s in SPECS if s[0] in KR_NAMES]
    series = {s[0]: fetch(s) for s in specs}
    changed = set()
    for f in recent_files:
        d = docs[f]
        day = dt.date.fromisoformat(d["date"])
        upto = min(day, cutoff)
        mk = d.get("markets") or []
        for spec in specs:
            ser, srcname = series[spec[0]]
            new = row_for(day, spec, ser, srcname, upto=upto)
            if new["value"] == "–":
                continue
            for i, old in enumerate(mk):
                if old.get("name") == spec[0] and old.get("asof") != new.get("asof"):
                    mk[i] = new
                    changed.add(f)
                    print(d["date"], spec[0], old.get("value"), old.get("asof"), "->", new["value"], new["asof"], file=sys.stderr)
    return changed


LIVE_PATH = os.path.join(ROOT, "live", "kr_live.json")   # 장중 값: 커밋하지 않는 임시 파일(빌드 때만 씀)
LIVE_START, LIVE_END = dt.time(9, 0), dt.time(15, 30)


def write_live_kr(now_kst):
    """장중(평일 09:00~15:30 KST)에 오늘자 코스피·코스닥 최신값을 live/kr_live.json 으로 남긴다.
    data/ 는 건드리지 않는다. 장중이 아니거나 오늘 값이 없으면 파일을 지운다."""
    today = now_kst.date()
    in_session = today.weekday() < 5 and LIVE_START <= now_kst.time() <= LIVE_END
    rows = []
    if in_session:
        for spec in SPECS:
            if spec[0] not in KR_NAMES:
                continue
            ser, srcname = fetch(spec)
            if today not in ser:
                continue  # 오늘 값이 아직 없으면(휴장·지연) 이 지표는 건너뜀
            r = row_for(today, spec, ser, srcname, upto=today)
            if r["value"] != "–":
                rows.append(r)
    if rows:
        os.makedirs(os.path.dirname(LIVE_PATH), exist_ok=True)
        with open(LIVE_PATH, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"date": today.isoformat(), "time": now_kst.strftime("%H:%M"), "rows": rows},
                      fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(f"장중 갱신: {today} {now_kst:%H:%M} " + " | ".join(f'{r["name"]} {r["value"]} {r["change"]}' for r in rows),
              file=sys.stderr)
    elif os.path.exists(LIVE_PATH):
        os.remove(LIVE_PATH)
        print("장중 아님/값 없음: live/kr_live.json 삭제", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--recent", type=int, default=0)
    ap.add_argument("--backfill", action="store_true", help="확장 지표를 과거 호에도 채움(승인 후에만)")
    ap.add_argument("--force-markets", nargs="*", default=[], metavar="YYYY-MM-DD")
    ap.add_argument("--force-weather", nargs="*", default=[], metavar="YYYY-MM-DD")
    ap.add_argument("--kr-close", action="store_true",
                    help="장 마감 후 실행: 최근 호의 코스피·코스닥을 확정된 종가로 갱신(다른 지표는 그대로)")
    ap.add_argument("--live", action="store_true",
                    help="장중 코스피·코스닥을 live/kr_live.json 에 쓴다(data/ 는 건드리지 않음)")
    a = ap.parse_args()
    if a.live:
        write_live_kr(dt.datetime.now(KST_TZ))
        return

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
    if a.kr_close:
        now = dt.datetime.now(KST_TZ)
        print(f"장 마감 후 갱신: 확정 기준일 {kr_final_cutoff(now).isoformat()}", file=sys.stderr)
        changed = refresh_kr_close(docs, sorted(docs), now)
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
        return
    need_m = [f for f, d in docs.items() if needs_markets(d, a.backfill) or d["date"] in a.force_markets]
    need_w = [f for f, d in docs.items() if not d.get("weather") or d["date"] in a.force_weather]
    print(f"{len(docs)}개 호, 시황 필요 {len(need_m)}, 날씨 필요 {len(need_w)}", file=sys.stderr)

    series = {}
    if need_m:
        specs = {s for f in need_m for s in wanted_specs(dt.date.fromisoformat(docs[f]["date"]), a.backfill)}
        for spec in SPECS:
            if spec in specs:
                series[spec[0]] = fetch(spec)
    wx = {}
    if need_w:
        days = [dt.date.fromisoformat(docs[f]["date"]) for f in need_w]
        try:
            wx = weather_series(min(days), max(days))
        except Exception as e:  # noqa: BLE001
            warn(f"날씨 가져오기 실패: {type(e).__name__} {e}")

    changed = set()
    for f in need_m:
        d = docs[f]
        day = dt.date.fromisoformat(d["date"])
        rows = [row_for(day, s, *series.get(s[0], ({}, None))) for s in wanted_specs(day, a.backfill)]
        if any(r["value"] != "–" for r in rows):
            d["markets"] = rows
            changed.add(f)
        print(d["date"], "markets", " | ".join(f'{r["name"]} {r["value"]} {r["change"]}' for r in rows))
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
