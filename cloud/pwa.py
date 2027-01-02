"""Membuat ikon aplikasi (PNG) untuk dashboard agar bisa dipasang di HP sebagai aplikasi (PWA).
Dipanggil workflow sebelum menerbitkan: python cloud/pwa.py out
Tanpa pustaka tambahan: PNG ditulis langsung dengan zlib."""
from __future__ import annotations

import hashlib
import struct
import subprocess
import sys
import urllib.request
import zlib
from pathlib import Path

# Pustaka grafik interaktif TradingView Lightweight Charts™ (Apache-2.0), versi dikunci + dicek hash.
LW_VER = "5.4.0"
LW_SHA256 = "c46c8cf0ece6dbb2c827220ac3c4f530b839766b3f87ec604c6e4a4587f48cbd"
LW_URLS = [f"https://cdn.jsdelivr.net/npm/lightweight-charts@{LW_VER}/dist/lightweight-charts.standalone.production.js",
           f"https://unpkg.com/lightweight-charts@{LW_VER}/dist/lightweight-charts.standalone.production.js"]


def lw_lib(out: Path) -> str:
    """Tulis out/lw.js. Urutan: CDN (hash harus cocok) → salinan dari branch site sebelumnya. Gagal = dashboard pakai grafik sederhana."""
    for url in LW_URLS:
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                b = r.read()
            if hashlib.sha256(b).hexdigest() == LW_SHA256:
                (out / "lw.js").write_bytes(b)
                return url
        except Exception:  # noqa: BLE001
            pass
    try:
        b = subprocess.run(["git", "show", "FETCH_HEAD:lw.js"], capture_output=True, check=True, timeout=30).stdout
        if hashlib.sha256(b).hexdigest() == LW_SHA256:
            (out / "lw.js").write_bytes(b)
            return "branch site"
    except Exception:  # noqa: BLE001
        pass
    return "gagal"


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


EXTRA_JS = ("sync.js", "moon.js", "pa.js", "live.js", "scan.js", "brk.js", "sqz.js", "berita.js")  # dimuat setelah skrip utama index.html


# keterangan TP di index.html yang ikut berubah sejak TP2 = 1:2 (cloud/fib.py)
TEKS = (("Lalu target Fibonacci: extension 1,272, 1,618, 2,0 (ujung impuls dipakai bila level di atasnya kurang).", "<b>TP2 = 1:2</b>. TP3–TP4 = dua target berikutnya di antara swing high/low, extension 1,272, 1,618, dan 2,0 yang jaraknya cukup."),
        ("<b>5. Filter</b>: R:R ke TP2 minimal 1:2", "<b>5. Filter</b>: target Fibonacci/swing pertama minimal 1:2"),
        ("Syarat R:R ke TP2 ≥ 1:2.", "Syarat setup: target Fibonacci/swing pertama ≥ 1:2."))


def inject_sync(out: Path) -> str:
    """Sisipkan skrip tambahan (sync.js: sinkron antar perangkat, moon.js: tab Potensi 2×) ke out/index.html: tag script,
    izin ntfy.sh di CSP, dan versi (VER) ikut berubah bila skrip berubah agar dashboard yang terbuka memuat ulang otomatis."""
    import re
    idx = out / "index.html"
    js = [n for n in EXTRA_JS if (out / n).exists()]
    if not (idx.exists() and js):
        return "lewati"
    h = idx.read_text(encoding="utf-8")
    tag = hashlib.sha256(b"".join((out / n).read_bytes() for n in js)).hexdigest()[:8]
    tags = "".join(f'<script src="{n}?v={hashlib.sha256((out / n).read_bytes()).hexdigest()[:8]}"></script>\n' for n in js if f'src="{n}' not in h)
    if tags:
        for a, b in TEKS:
            h = h.replace(a, b)
        h = h.replace("</body>", tags + "</body>", 1)
        h = re.sub(r"(connect-src [^;]*)", lambda m: m.group(1) + "".join(" " + x for x in ("https://ntfy.sh", "wss://fstream.binance.com", "wss://ws.okx.com:8443", "https://www.okx.com", "wss://stream.bybit.com", "https://www.antaranews.com", "https://rss.nytimes.com", "https://cryptopotato.com") if x not in m.group(1)), h, 1)
        h = re.sub(r'const VER = "([^"+]+)";', lambda m: f'const VER = "{m.group(1)}+{tag}";', h, 1)
        idx.write_text(h, encoding="utf-8")
    return "ok: " + ", ".join(js)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
    out.mkdir(exist_ok=True)
    for n in (180, 192, 512):
        (out / f"icon-{n}.png").write_bytes(icon(n))
    print("ikon dibuat:", ", ".join(f"icon-{n}.png" for n in (180, 192, 512)))
    print("lw.js:", lw_lib(out))
    print("sync.js:", inject_sync(out))
    try:
        import sync
        print("sync.enc:", sync.archive(out))
    except Exception as e:  # noqa: BLE001
        print("sync.enc gagal:", type(e).__name__)
    try:
        import moon
        print("moon.enc:", moon.archive(out))
    except Exception as e:  # noqa: BLE001
        print("moon.enc gagal:", type(e).__name__)
