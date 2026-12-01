#!/usr/bin/env python3
"""기사 원문 페이지의 대표 이미지(og:image / twitter:image) 주소를 data/*.json 의 img 에 채운다.

이미지 파일은 저장하지 않고 주소만 기록한다. 표준 라이브러리만 사용.

  python tools/fill_images.py              # 모든 호, img 가 없는 기사만 조회 (결과만 출력)
  python tools/fill_images.py --write      # 조회 결과를 data/*.json 에 기록
  python tools/fill_images.py --write --recent 3   # 최근 3개 호만 (빌드 때 사용)

조회에 실패한 기사는 --write 시 "img": "" 로 표시해 다음에 다시 조회하지 않는다
(--retry 를 주면 빈 값도 다시 조회).
"""
import argparse
import concurrent.futures as cf
import glob
import html
import json
import os
import re
import sys
import urllib.request
from urllib.parse import urljoin, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
META_RE = re.compile(r"<meta\b[^>]*>", re.I)
ATTR_RE = re.compile(r'([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')
WANT = ("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src")
BAD = re.compile(r"(logo|favicon|default[_-]?(img|image|thumb)|no[_-]?image|placeholder|blank)\b", re.I)


def is_http(u):
    p = urlsplit(u or "")
    return p.scheme in ("http", "https") and bool(p.netloc)


def fetch(url, timeout=12, limit=800_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.8",
                                               "Accept-Language": "ko,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(limit)
        charset = r.headers.get_content_charset() or "utf-8"
        final = r.geturl()
    return raw.decode(charset, "ignore"), final


def og_image(url):
    try:
        text, final = fetch(url)
    except Exception as e:  # noqa: BLE001
        return None, f"fetch: {type(e).__name__}"
    found = {}
    for tag in META_RE.findall(text):
        attrs = {m.group(1).lower(): (m.group(3) if m.group(3) is not None else m.group(4))
                 for m in ATTR_RE.finditer(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if key in WANT and attrs.get("content") and key not in found:
            found[key] = attrs["content"]
    for key in WANT:
        u = found.get(key)
        if not u:
            continue
        u = html.unescape(u.strip())
        if u.startswith("//"):
            u = "https:" + u
        u = urljoin(final, u)
        if not is_http(u):
            continue
        if BAD.search(u.rsplit("/", 1)[-1]) or "/logo" in u.lower():
            return None, "logo"
        return u, "ok"
    return None, "no og:image"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--recent", type=int, default=0, help="최근 N개 호만")
    ap.add_argument("--retry", action="store_true", help='"img": "" 로 표시된 것도 다시 조회')
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()

    files = sorted(glob.glob(os.path.join(DATA, "*.json")))
    if a.recent:
        files = files[-a.recent:]
    docs = {}
    jobs = []
    for f in files:
        try:
            with open(f, encoding="utf-8-sig") as fh:
                d = json.load(fh)
        except Exception as e:  # noqa: BLE001  (검사는 build.py 가 한다)
            print(f"건너뜀 {os.path.basename(f)}: {e}", file=sys.stderr)
            continue
        docs[f] = d
        for it in d.get("items") or []:
            if not isinstance(it, dict) or not is_http(it.get("url")):
                continue
            img = it.get("img")
            if img is None or (img == "" and a.retry):
                jobs.append((f, it))
    print(f"{len(files)}개 호, 조회할 기사 {len(jobs)}건", file=sys.stderr)

    stats = {}
    changed = set()
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(og_image, it["url"]): (f, it) for f, it in jobs}
        for fut in cf.as_completed(futs):
            f, it = futs[fut]
            u, why = fut.result()
            stats[why] = stats.get(why, 0) + 1
            it["img"] = u or ""
            changed.add(f)
            print(f"{os.path.basename(f)} {it.get('id')}: {why} {u or ''}")
    print("결과:", json.dumps(stats, ensure_ascii=False), file=sys.stderr)

    if a.write:
        for f in changed:
            with open(f, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(docs[f], fh, ensure_ascii=False, indent=1)
                fh.write("\n")
        print(f"{len(changed)}개 파일 갱신", file=sys.stderr)


if __name__ == "__main__":
    main()
