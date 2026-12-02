#!/usr/bin/env python3
"""static/apple-touch-icon.png(180x180)을 표준 라이브러리만으로 그린다. 디자인을 바꿀 때만 다시 실행한다.
신문 아이콘: 어두운 바탕에 굵은 제호 줄 하나와 본문 줄 셋."""
import os
import struct
import zlib

S = 180
BG = (18, 18, 18)
FG = (255, 255, 255)
MUTED = (150, 160, 175)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "apple-touch-icon.png")

rects = [  # (x0, y0, x1, y1, color)
    (34, 40, 146, 44, FG),      # 위 가는 줄
    (34, 52, 146, 76, FG),      # 제호
    (34, 84, 146, 88, FG),      # 아래 가는 줄(이중선)
    (34, 104, 146, 112, MUTED),
    (34, 122, 146, 130, MUTED),
    (34, 140, 112, 148, MUTED),
]


def pixel(x, y):
    for x0, y0, x1, y1, c in rects:
        if x0 <= x < x1 and y0 <= y < y1:
            return c
    return BG


raw = b"".join(b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(S)) for y in range(S))


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", S, S, 8, 2, 0, 0, 0))
       + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
with open(OUT, "wb") as f:
    f.write(png)
print(OUT, len(png), "bytes")
