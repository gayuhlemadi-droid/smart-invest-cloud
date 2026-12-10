"""Membuat ikon aplikasi (PNG) untuk dashboard agar bisa dipasang di HP sebagai aplikasi (PWA).
Dipanggil workflow sebelum menerbitkan: python cloud/pwa.py out
Tanpa pustaka tambahan: PNG ditulis langsung dengan zlib."""
from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path


def png(w: int, h: int, px) -> bytes:
    raw = b"".join(b"\x00" + bytes(px[y * w * 3:(y + 1) * w * 3]) for y in range(h))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def icon(n: int) -> bytes:
    bg, grid = (7, 11, 16), (22, 33, 44)
    up, down, acc = (34, 197, 94), (240, 68, 68), (56, 189, 248)
    px = bytearray(bg * (n * n))

    def put(x, y, c):
        if 0 <= x < n and 0 <= y < n:
            i = (y * n + x) * 3
            px[i:i + 3] = bytes(c)

    def rect(x0, y0, x1, y1, c):
        for y in range(int(y0), int(y1)):
            for x in range(int(x0), int(x1)):
                put(x, y, c)

    s = n / 512
    for gy in (140, 240, 340, 440):  # garis bantu
        rect(48 * s, gy * s, 464 * s, gy * s + max(1, 3 * s), grid)
    # candle naik/turun (zona aman ikon maskable: tengah 80%)
    bars = [(96, 300, 380, 260, 400, up), (160, 270, 330, 240, 350, up), (224, 300, 350, 280, 370, down),
            (288, 200, 300, 170, 320, up), (352, 150, 230, 120, 250, up), (416, 110, 190, 90, 210, up)]
    for cx, top, bot, wt, wb, c in bars:
        rect((cx - 3) * s, wt * s, (cx + 3) * s, wb * s, c)
        rect((cx - 22) * s, top * s, (cx + 22) * s, bot * s, c)
    # garis tren (EMA) biru
    pts = [(80, 380), (160, 330), (224, 330), (288, 270), (352, 205), (432, 150)]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = int(max(abs(x1 - x0), abs(y1 - y0)) * s) + 1
        for k in range(steps + 1):
            x, y = x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps
            rect((x - 5) * s, (y - 5) * s, (x + 5) * s, (y + 5) * s, acc)
    return png(n, n, px)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
    out.mkdir(exist_ok=True)
    for n in (180, 192, 512):
        (out / f"icon-{n}.png").write_bytes(icon(n))
    print("ikon dibuat:", ", ".join(f"icon-{n}.png" for n in (180, 192, 512)))
