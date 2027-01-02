"""Kondisi berita & pasar untuk menentukan waktu masuk (dipanggil cloud/sop.py, tampil lewat docs/berita.js).

Tiga sumber yang saling melengkapi:
  1. Guncangan harga BTC: bergerak ≥ 2,5% dalam 1 jam atau ≥ 4% dalam 4 jam. Ini yang paling cepat — harga sering bergerak sebelum berita terbit.
  2. Judul berita dari Google News RSS (Indonesia + Inggris), dikelompokkan otomatis dari kata kunci → kemungkinan pemicu.
  3. Kalender ekonomi resmi (cloud/calendar.json): FOMC, inflasi & tenaga kerja AS, RDG Bank Indonesia.
Status per pasar: TAHAN (guncangan < 12 jam) · WASPADA · NORMAL. Keterangan untuk waktu masuk: tier/status sinyal tidak diubah.

Uji historis sinyal siap entry (Agu 2024 – Nov 2026, TP1 1:1): < 12 jam sesudah guncangan 37,7% (583) vs 46,6% di waktu lain (7.694).
Selisihnya belum pasti (sinyal menumpuk di hari yang sama). Sesudah guncangan turun (51 kejadian) BTC rata-rata masih turun 2,5% lagi
dalam 24 jam, tetapi arah akhirnya seimbang (53% naik). Menjelang FOMC tidak terbukti lebih buruk → hanya pengingat.
"""
from __future__ import annotations

import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

log = logging.getLogger("news")
WIB = ZoneInfo("Asia/Jakarta")
H1, H4, HOLD_H, WATCH_H = 2.5, 4.0, 12, 24

# (kunci, bahasa, pasar, kueri, jeda ambil detik)
FEEDS = (
    ("k_en", "en", ("crypto",), "(bitcoin OR crypto) when:12h", 200),
    ("g_en", "en", ("crypto", "us", "gold", "idx"), "(war OR strikes OR missile OR tariffs) (markets OR oil OR bitcoin OR stocks) when:12h", 200),
    ("k_id", "id", ("crypto",), "(bitcoin OR kripto) when:1d", 600),
    ("g_id", "id", ("crypto", "us", "gold", "idx"), "(perang OR serangan OR rudal OR tarif) (pasar OR minyak OR saham OR bitcoin) when:1d", 600),
    ("f_id", "id", ("crypto", "us", "gold", "idx"), '("The Fed" OR "suku bunga" OR "inflasi AS") when:1d', 900),
    ("i_id", "id", ("idx",), "(IHSG OR rupiah) when:1d", 900),
    ("u_en", "en", ("us", "gold"), '("Wall Street" OR "S&P 500" OR "Federal Reserve") when:1d', 900),
)
# Cadangan langsung dari media, tanpa Google News (bila salah satu mati, yang lain tetap jalan): (kunci, media, bahasa, pasar, url)
LANGSUNG = (
    ("d_cd", "CoinDesk", "en", ("crypto",), "https://feeds.feedburner.com/CoinDesk"),
    ("d_ct", "Cointelegraph", "en", ("crypto",), "https://cointelegraph.com/rss"),
    ("d_cn", "CNBC", "en", ("us", "gold", "idx"), "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
    ("d_ci", "CNBC Indonesia", "id", ("idx", "gold"), "https://www.cnbcindonesia.com/market/rss"),
    ("d_an", "ANTARA", "id", ("idx",), "https://www.antaranews.com/rss/ekonomi.xml"),
)
KATEGORI = (  # urutan = prioritas
    ("perang", "Perang / geopolitik", r"\b(war|wars|air ?strikes?|missiles?|invasion|invades?|bomb(s|ed|ing)?|retaliat\w*|military|perang(?! (harga|dagang|tarif|diskon))|rudal|invasi|militer|serangan (udara|as|israel|iran|rusia)|((us|israel|iran|russia|trump)\b|u\.s\.).{0,40}\b(strikes?(?! (a )?(deal|agreement|record))|attacks?)|(as|israel|iran|rusia|amerika|trump)\b.{0,40}\b(serang|menyerang|gempur|bombardir))\b"),
    ("hack", "Peretasan / kebangkrutan", r"\b(hack(s|ed|ers?|ing)?|exploit(s|ed)?|breach|stolen|drained|bankrupt\w*|insolven\w*|diretas|peretas\w*|dibobol|bangkrut|pailit)\b"),
    ("fed", "The Fed / suku bunga", r"\b(fed|fomc|federal reserve|rate (hikes?|cuts?)|interest rates?|suku bunga|bi[- ]rate|bank indonesia|hawkish|dovish)\b"),
    ("inflasi", "Inflasi / data ekonomi", r"\b(inflation|cpi|pce|payrolls?|jobs report|inflasi|data tenaga kerja|resesi|recession)\b"),
    ("tarif", "Tarif / perang dagang", r"\b(tariffs?|trade war|tarif (trump|as|impor)|perang dagang|sanctions?|sanksi)\b"),
    ("regulasi", "Regulasi / hukum", r"\b(sec|cftc|regulat\w+|lawsuit|sues?|ban(s|ned)?|regulasi|ojk|bappebti|gugat\w*|larang\w*)\b"),
    ("etf", "Arus dana ETF / likuidasi", r"\b(etfs?|outflows?|inflows?|liquidat\w+|likuidasi)\b"),
)
RX = [(k, n, re.compile(r, re.I)) for k, n, r in KATEGORI]
NAMA = {k: n for k, n, _ in KATEGORI} | {"pasar": "Pasar"}
PASAR = re.compile(r"\b(bitcoin|btc|ether(eum)?|crypto\w*|kripto|oil|minyak|stocks?|saham|ihsg|wall street|gold|emas|rupiah|markets?|pasar|bursa)\b", re.I)


def kategori(title: str) -> str:
    return next((k for k, _, r in RX if r.search(title)), "pasar")


def parse(xml: bytes, lang: str, mk, media: str = "") -> list[dict]:
    out = []
    for it in ET.fromstring(xml).iter("item"):
        title, src = (it.findtext("title") or "").strip(), (it.findtext("source") or media).strip()
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        try:
            ts = int(parsedate_to_datetime(it.findtext("pubDate") or "").timestamp())
        except Exception:  # noqa: BLE001
            continue
        url = (it.findtext("link") or "")[:500]
        k, p = kategori(title), bool(PASAR.search(title))
        if title and url.startswith("https://") and (not media or p or k != "pasar"):
            out.append({"title": title[:180], "src": src[:40], "t": ts, "url": url, "lang": lang, "m": list(mk), "k": k, "p": p})
    return out


def ambil(state: dict, now: float, get=None) -> list[str]:
    """Ambil feed yang sudah waktunya; hasil ringkas disimpan di state agar tetap ada bila Google News sedang menolak."""
    if get is None:
        import httpx
        get = lambda u: httpx.get(u, timeout=12, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (SmartInvest RSS)"})  # noqa: E731
    st = state.setdefault("berita", {})
    last, items, errs = st.setdefault("last", {}), {i["url"]: i for i in st.get("items") or []}, []
    loc = {"id": "hl=id&gl=ID&ceid=ID:id", "en": "hl=en-US&gl=US&ceid=US:en"}
    semua = [(k, "", lg, mk, f"https://news.google.com/rss/search?q={quote_plus(q)}&{loc[lg]}", ev) for k, lg, mk, q, ev in FEEDS]
    semua += [(k, md, lg, mk, u, 600) for k, md, lg, mk, u in LANGSUNG]
    for key, media, lang, mk, url, every in semua:
        if now - last.get(key, 0) < every:
            continue
        try:
            r = get(url)
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            for i in parse(r.content, lang, mk, media):
                old = items.get(i["url"])
                if old:
                    i["m"] = sorted(set(old["m"]) | set(i["m"]))
                items[i["url"]] = i
            last[key], st["ok"] = now, now
        except Exception as e:  # noqa: BLE001
            errs.append(f"{key}: {type(e).__name__} {str(e)[:40]}")
            last[key] = now - every + 120  # coba lagi 2 menit kemudian
        time.sleep(0.4)
    fresh, seen = [], set()
    for i in sorted(items.values(), key=lambda x: -x["t"]):
        k = re.sub(r"\W+", "", i["title"].lower())[:70]
        if now - i["t"] <= 30 * 3600 and i["t"] <= now + 600 and k not in seen:
            seen.add(k)
            fresh.append(i)
    st["items"] = fresh[:260]
    return errs


def guncangan(df15, now: float) -> dict | None:
    """Guncangan BTC terakhir dalam 24 jam dari candle 15 menit (termasuk candle berjalan)."""
    if df15 is None or len(df15) < 40:
        return None
    c, h, lo = (df15[k].to_numpy(float) for k in ("close", "high", "low"))
    t = [x.timestamp() + 900 for x in df15.index]
    n, ev = len(c), []
    for i in range(16, n):
        te = min(t[i], now)
        if now - te > WATCH_H * 3600:
            continue
        r1, r4 = (c[i] / c[i - 4] - 1) * 100, (c[i] / c[i - 16] - 1) * 100
        if abs(r1) >= H1 or abs(r4) >= H4:
            a = (r1, 1) if abs(r1) / H1 >= abs(r4) / H4 else (r4, 4)
            ev.append((i, te, *a))
    if not ev:
        return None
    i, te, _, _ = ev[-1]
    s = 1 if ev[-1][2] > 0 else -1
    grp = [e for e in ev if e[2] * s > 0]
    first = grp[-1]
    for e in reversed(grp):  # satu kejadian = pemicu yang berjarak ≤ 4 jam
        if first[1] - e[1] > 4 * 3600:
            break
        first = e
    top = max((e for e in grp if e[1] >= first[1]), key=lambda e: abs(e[2]))
    j = max(0, first[0] - 16)
    ext = lo[j:].min() if s < 0 else h[j:].max()
    return {"arah": "turun" if s < 0 else "naik", "t0": int(first[1]), "t": int(te), "pct": round(float(top[2]), 1), "jam": top[3],
            "ekstrem": float(f"{ext:.6g}"), "harga": float(f"{c[-1]:.6g}"), "umur": round((now - te) / 3600, 1)}


def agenda(now: float, hari: int = 35, path: Path | None = None) -> list[dict]:
    cal = json.loads((path or Path(__file__).with_name("calendar.json")).read_text(encoding="utf-8"))
    out = []
    for k, e in cal.items():
        if k.startswith("_"):
            continue
        for d in e["tanggal"]:
            ts = datetime.fromisoformat(f"{d}T{e['jam']}").replace(tzinfo=ZoneInfo(e["zona"])).timestamp()
            if now - 3 * 3600 <= ts <= now + hari * 86400:
                out.append({"k": k, "nama": e["nama"], "t": int(ts), "m": e["pasar"]})
    return sorted(out, key=lambda x: x["t"])


def topik(items: list[dict], m: str, now: float, jam: float = 24, t0: float | None = None) -> dict | None:
    """Kelompok berita yang paling banyak diberitakan media berbeda (judul yang menyebut pasar diutamakan)."""
    g: dict[str, list] = {}
    for i in items:
        if m in i["m"] and i["k"] != "pasar" and i["p"] and now - i["t"] <= jam * 3600 and (t0 is None or i["t"] >= t0 - 3 * 3600):
            g.setdefault(i["k"], []).append(i)
    if not g:
        return None
    k, v = max(g.items(), key=lambda kv: len({x["src"] for x in kv[1]}))
    return {"k": k, "nama": NAMA[k], "media": len({x["src"] for x in v}), "contoh": v[0]["title"], "url": v[0]["url"], "src": v[0]["src"]}


def melonjak(items: list[dict], m: str, now: float) -> dict | None:
    """Berita perang / peretasan yang mendadak ramai: ≥ 6 media dalam 6 jam dan ≥ 2× laju 18 jam sebelumnya."""
    for k in ("perang", "hack"):
        v = [i for i in items if i["k"] == k and i["p"] and m in i["m"]]
        a = {i["src"] for i in v if now - i["t"] <= 6 * 3600}
        b = {i["src"] for i in v if 6 * 3600 < now - i["t"] <= 24 * 3600}
        if len(a) >= 6 and len(a) >= 2 * len(b) / 3:
            return {"k": k, "nama": NAMA[k], "media": len(a)}
    return None


def pengingat(now: float) -> str | None:
    """Hal yang harus dijaga agar data & berita terus berjalan (ditampilkan di ringkasan pagi/sore)."""
    d = datetime.fromtimestamp(now, WIB)
    if (d.year, d.month) == (2027, 3) and d.day <= 15 and d.day in (1, 5, 8, 11, 13, 14, 15):
        return "Token GitHub di VPS habis 15 Maret. Buat ulang tokennya agar dashboard tetap diperbarui."
    if d.day in (10, 12, 13, 14):
        return "Sewa VPS habis sekitar tanggal 15. Perpanjang di DomaiNesia agar alert tetap dalam hitungan detik; tanpa VPS, GitHub memperbarui data dan berita ±1 jam sekali (abaikan bila sudah)."
    if (d.year, d.month) == (2027, 12) and d.day in (1, 15, 28):
        return "Kalender ekonomi di aplikasi baru sampai akhir 2027; jadwal 2028 perlu diisi."
    return None


def jam_wib(ts: float) -> str:
    return datetime.fromtimestamp(ts, WIB).strftime("%d/%m %H.%M WIB")


def harian(charts: dict | None, key: str, now: float):
    c = ((charts or {}).get(key) or {}).get("1d") or {}
    if len(c.get("c") or []) < 2 or now - c["t"][-1] > 5 * 86400 or not c["c"][-2]:
        return None
    return (c["c"][-1] / c["c"][-2] - 1) * 100


def nilai(items, sh, ag, charts, now) -> dict:
    """Status per pasar: crypto, us, idx, gold."""
    R = {}
    wk = datetime.fromtimestamp(now, WIB).weekday() >= 5
    for m, key, batas in (("crypto", None, 0), ("us", "us:SPX", 2.0), ("idx", "idx:IHSG", 2.0), ("gold", "gold:XAU", 2.0)):
        lv, why = "NORMAL", []
        if m == "crypto" and sh:
            tp = topik(items, m, now, 24, sh["t0"])
            lv = "TAHAN" if sh["umur"] < HOLD_H else "WASPADA"
            why.append(f"BTC {sh['arah']} {abs(sh['pct']):.1f}%".replace(".", ",") + f" dalam {sh['jam']} jam (mulai {jam_wib(sh['t0'])})"
                       + (f", kemungkinan terkait {tp['nama']}" if tp and tp["media"] >= 3 else "") + ".")
        d = harian(charts, key, now) if key else None
        if d is not None and abs(d) >= batas:
            lv = "WASPADA"
            why.append(f"{ {'us': 'S&P 500', 'idx': 'IHSG', 'gold': 'Emas'}[m] } bergerak {d:+.1f}% pada candle harian terakhir.".replace(".", ",", 1))
        if m in ("us", "idx") and sh and wk:
            lv = "WASPADA"
            why.append("Kripto baru terguncang saat bursa saham tutup: harga saham bisa melompat (gap) saat bursa buka.")
        e = next((x for x in ag if m in x["m"] and -2 * 3600 <= x["t"] - now <= 24 * 3600), None)
        if e:
            lv = "WASPADA" if lv == "NORMAL" else lv
            why.append(f"{e['nama']}: {jam_wib(e['t'])}.")
        r = melonjak(items, m, now)
        if r and not (m == "crypto" and sh):
            lv = "WASPADA" if lv == "NORMAL" else lv
            why.append(f"Berita {r['nama']} mendadak ramai ({r['media']} media dalam 6 jam).")
        R[m] = {"level": lv, "why": why}
    return R


def pilih(items, now, n=40) -> list[dict]:
    """Berita untuk ditampilkan: yang menyebut pasar & punya topik penting lebih dulu; bahasa Indonesia sedikit diutamakan."""
    bobot = {"perang": 3, "hack": 3, "fed": 2.5, "inflasi": 2, "tarif": 2, "regulasi": 1.5, "etf": 1.5, "pasar": 0}
    sk = lambda i: bobot[i["k"]] + (1.5 if i["p"] else 0) + (1 if i["lang"] == "id" else 0) - (now - i["t"]) / 3600 / 6  # noqa: E731
    out, src = [], {}
    for i in sorted(items, key=sk, reverse=True):
        if src.get(i["src"], 0) < 3:
            src[i["src"]] = src.get(i["src"], 0) + 1
            out.append({k: i[k] for k in ("title", "src", "t", "url", "k", "m", "lang")})
    keep = {id(x): x for m in ("crypto", "us", "idx", "gold") for x in [y for y in out if m in y["m"]][:14]}
    return list(keep.values())[:n]


def run(state: dict, now_dt, btc15, charts=None, kirim=None, get=None) -> dict:
    now = now_dt.timestamp()
    errs = ambil(state, now, get)
    st = state["berita"]
    items, ag, sh = st["items"], agenda(now), guncangan(btc15, now)
    R = nilai(items, sh, ag, charts, now)
    # Telegram: hanya guncangan baru (satu pesan per kejadian, jeda ≥ 12 jam untuk arah yang sama)
    if sh and sh["umur"] < 2 and kirim:
        p = st.get("sent") or {}
        if p.get("arah") != sh["arah"] or now - p.get("t", 0) > 12 * 3600:
            tp = topik(items, "crypto", now, 24, sh["t0"])
            txt = f"🚨 PASAR TERGUNCANG\n{R['crypto']['why'][0]}"
            if tp:
                txt += f"\n\n📰 {tp['contoh']} ({tp['src']})\n{tp['url']}"
            txt += "\n\nTahan entry baru ±12 jam dan cek SL posisi yang masih terbuka. Bukan perintah transaksi."
            if kirim(txt):
                st["sent"] = {"arah": sh["arah"], "t": now}
    return {"t": int(now), "ok": int(st.get("ok") or 0), "status": R, "shock": sh, "agenda": ag[:8], "items": pilih(items, now), "err": errs[:4],
            "topik": {m: topik(items, m, now) for m in ("crypto", "us", "idx", "gold")}}


def ringkas(nw: dict | None, m: str = "crypto") -> str | None:
    """Satu baris untuk pesan siap entry: None bila kondisi normal."""
    s = ((nw or {}).get("status") or {}).get(m) or {}
    if s.get("level") not in ("TAHAN", "WASPADA"):
        return None
    return ("⛔ BERITA: TAHAN DULU — " if s["level"] == "TAHAN" else "⚠️ BERITA: WASPADA — ") + " ".join(s["why"])
