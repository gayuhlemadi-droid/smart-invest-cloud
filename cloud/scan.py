"""Pemindaian harian SEMUA saham IDX, S&P 500, dan kripto di Binance (pasangan USDT) → mengabari yang menarik di luar pantauan.

Dijalankan cloud/run.py di VPS, dicicil ±25 detik per siklus supaya alert lain tidak terlambat dan Yahoo tidak kebanjiran
permintaan. Hasil satu pasar = satu pesan Telegram per hari bursa (maks. 5 saham).

Syarat "menarik" (semua dihitung dari candle harian yang sudah tutup):
  1. likuid: rata-rata nilai transaksi 20 hari ≥ Rp5 miliar (IDX) / US$20 juta (AS) / US$3 juta (kripto), dan selalu ada transaksi;
  2. tren naik: harga > SMA50 > SMA200 dan SMA50 menanjak;
  3. lebih kuat dari ≥70% saham likuid di pasarnya (kenaikan 3 bulan);
  4. pemicu: menembus tertinggi 6 bulan dalam 3 hari terakhir, ATAU volume ≥2× rata-rata saat naik dan harga ≤5% dari tertinggi 6 bulan;
  5. belum terlalu panas: kenaikan 5 hari dan jarak dari SMA50 dibatasi (menyaring saham gorengan).
Ambang ini aturan umum dan BELUM diuji balik; karena itu setiap saham yang dikabarkan dicek lagi setelah ±1 dan ±4 minggu
dan dibandingkan dengan indeksnya (rekam jejak ikut ditulis di pesan & dashboard).
"""
from __future__ import annotations

import json
import logging
import math
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("scan")
ROOT = Path(__file__).resolve().parent
CACHE = ROOT.parent / ".cache" / "scan.json"
WIB = timezone(timedelta(hours=7))
BUDGET, PAUSE = 25, 0.15           # detik kerja per siklus, jeda antar permintaan
SEND_FROM, SEND_TO = 6, 21         # pesan hanya dikirim pukul 06.00–21.59 WIB
MAX_PICK, REPEAT_DAYS = 5, 14      # saham yang sama tidak dikabarkan lagi dalam 14 hari
MK = {
    "idx": {"name": "Saham IDX", "index": "^JKSE", "iname": "IHSG", "suffix": ".JK", "ready": (17, 0), "lag": 0, "min_val": 5e9, "min_px": 60,
            "max5": 35, "max_ext": 45, "send": 18},
    "us": {"name": "Saham AS (S&P 500)", "index": "^GSPC", "iname": "S&P 500", "suffix": "", "ready": (5, 0), "lag": 1, "min_val": 2e7, "min_px": 3,
           "max5": 25, "max_ext": 35, "send": 7},
    # candle harian kripto tutup pukul 07.00 WIB (00.00 UTC), termasuk akhir pekan; 6 bulan = 182 hari, 3 bulan = 91 hari
    "crypto": {"name": "Kripto", "index": "BTCUSDT", "iname": "BTC", "suffix": "USDT", "ready": (7, 4), "lag": 1, "min_val": 3e6, "min_px": 0,
               "max5": 50, "max_ext": 60, "send": 7, "noun": "koin", "daily": True, "hw": 182, "rw": 91},
}
BN = "https://data-api.binance.vision/api/v3"
DETAIL = CACHE.parent / "scan_detail.json"   # analisa + candle untuk tiap saham/koin yang dikabarkan (dibuka saat diketuk)
DETAIL_TTL, DETAIL_BARS = 3 * 3600, 260


def target(m: str, now: datetime) -> date:
    """Hari bursa terakhir yang datanya sudah lengkap (IDX: setelah 17.00 WIB; AS: besok paginya setelah 05.00 WIB)."""
    cfg = MK[m]
    d = now.date() - timedelta(days=cfg["lag"])
    if (now.hour, now.minute) < cfg["ready"]:
        d -= timedelta(days=1)
    while d.weekday() >= 5 and not cfg.get("daily"):
        d -= timedelta(days=1)
    return d


def parse(raw: dict, upto: date) -> dict | None:
    res = ((raw or {}).get("chart") or {}).get("result")
    if not res:
        return None
    r = res[0]
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    off = int((r.get("meta") or {}).get("gmtoffset") or 0)
    days: dict[date, tuple] = {}
    for t, h, c, v in zip(r.get("timestamp") or [], q.get("high") or [], q.get("close") or [], q.get("volume") or []):
        if c is None or h is None or c <= 0:
            continue
        d = datetime.fromtimestamp(t + off, timezone.utc).date()
        if d <= upto:
            days[d] = (float(h), float(c), float(v or 0))
    if not days:
        return None
    ks = sorted(days)
    return {"d": ks, "h": [days[k][0] for k in ks], "c": [days[k][1] for k in ks], "v": [days[k][2] for k in ks]}


def parse_bn(raw: list, upto: date) -> dict | None:
    ks = [(datetime.fromtimestamp(k[0] / 1000, timezone.utc).date(), float(k[2]), float(k[4]), float(k[5])) for k in raw or []]
    ks = [k for k in ks if k[0] <= upto and k[2] > 0]
    return {"d": [k[0] for k in ks], "h": [k[1] for k in ks], "c": [k[2] for k in ks], "v": [k[3] for k in ks]} if ks else None


def crypto_names(get_json) -> list[list[str]]:
    """Semua koin spot USDT di Binance, tanpa stablecoin, emas, dan saham yang ditokenkan. Nama dari CoinGecko bila ada."""
    from moon import SKIP_WORDS, STABLE
    from sop import TRADFI
    info = get_json(f"{BN}/exchangeInfo", "Binance", params={"permissions": "SPOT"})
    syms = sorted({x["baseAsset"].upper() for x in info.get("symbols") or [] if x.get("quoteAsset") == "USDT" and x.get("status") == "TRADING"})
    nm: dict[str, str] = {}
    try:
        from app.data import coingecko
        for page in (1, 2):
            for c in coingecko.markets(250, page):
                nm.setdefault((c.get("symbol") or "").upper(), c.get("name") or "")
    except Exception:  # noqa: BLE001
        pass
    bad = (*SKIP_WORDS, "tokenized", "xstock", "ondo tokenized")
    return [[s, nm.get(s) or s] for s in syms if s not in STABLE and s not in TRADFI and not any(w in nm.get(s, "").lower() for w in bad)]


def feats(x: dict, hw: int = 126, rw: int = 63) -> dict | None:
    """Angka ringkas satu saham; None bila riwayatnya < 210 hari bursa."""
    c, h, v, n = x["c"], x["h"], x["v"], len(x["c"])
    if n < 210:
        return None
    avg = lambda a: sum(a) / len(a)  # noqa: E731
    s50, s50p, s200 = avg(c[-50:]), avg(c[-60:-10]), avg(c[-200:])
    hi = [max(h[i - hw:i]) for i in (n - 3, n - 2, n - 1)]     # tertinggi 6 bulan SEBELUM tiap hari uji
    brk = next((k for k in (0, 1, 2) if c[n - 1 - k] > hi[2 - k]), None)
    if brk is not None and c[-1] < hi[2 - brk]:                  # sudah jatuh lagi ke bawah level → bukan breakout
        brk = None
    v20 = avg(v[-21:-1])
    up = [max(c[i] - c[i - 1], 0) for i in range(n - 14, n)]
    dn = [max(c[i - 1] - c[i], 0) for i in range(n - 14, n)]
    return {"d": x["d"][-1].isoformat(), "p": c[-1], "c1": (c[-1] / c[-2] - 1) * 100, "c5": (c[-1] / c[-6] - 1) * 100,
            "c63": (c[-1] / c[-1 - rw] - 1) * 100, "s50": s50, "s200": s200, "up50": s50 > s50p, "hi": max(h[-1 - hw:-1]), "brk": brk,
            "vr": v[-1] / v20 if v20 else 0.0, "val": avg([a * b for a, b in zip(c[-20:], v[-20:])]), "zero": sum(1 for a in v[-20:] if a <= 0),
            "ext": (c[-1] / s50 - 1) * 100, "rsi": 100 * sum(up) / (sum(up) + sum(dn)) if sum(up) + sum(dn) else 50.0}


def pick(m: str, rows: dict[str, dict], session: str) -> tuple[list[dict], int]:
    cfg = MK[m]
    liq = {s: f for s, f in rows.items() if f["d"] == session and f["val"] >= cfg["min_val"] and f["p"] >= cfg["min_px"] and f["zero"] == 0}
    order = sorted(liq, key=lambda s: liq[s]["c63"])
    out = []
    for i, s in enumerate(order):
        f, rs = liq[s], 100 * i / max(len(order) - 1, 1)
        near = f["p"] >= 0.95 * f["hi"]
        surge = f["vr"] >= 2 and f["c1"] > 0 and near
        if not (f["p"] > f["s50"] > f["s200"] and f["up50"] and rs >= 70 and (f["brk"] is not None or surge)):
            continue
        if f["c5"] > cfg["max5"] or f["ext"] > cfg["max_ext"]:
            continue
        score = 0.5 * rs + (25 if f["brk"] is not None else 0) + (25 * min(f["vr"], 3) / 3 if f["c1"] > 0 else 0)
        out.append({"s": s, "rs": round(rs), "score": round(score, 1), "surge": surge, **f})
    return sorted(out, key=lambda r: -r["score"]), len(liq)


def noun(m: str) -> str:
    return MK[m].get("noun", "saham")


def num(x: float, d: int = 1) -> str:
    return f"{x:,.{d}f}".replace(",", "§").replace(".", ",").replace("§", ".")


def sgn(x: float, d: int = 1) -> str:
    return ("+" if x >= 0 else "−") + num(abs(x), d) + "%"


def money(m: str, p: float) -> str:
    if m == "idx":
        return "Rp" + num(p, 0)
    d = 2 if p >= 1 else min(12, 3 - math.floor(math.log10(p))) if p > 0 else 2
    return "$" + num(p, d)


def reasons(m: str, r: dict) -> tuple[list[str], list[str]]:
    why, risk = [], []
    if r["brk"] is not None:
        why.append("menembus harga tertinggi 6 bulan" + ("" if r["brk"] == 0 else f" ({r['brk']} hari{'' if MK[m].get('daily') else ' bursa'} lalu)"))
    if r["vr"] >= 1.5 and r["c1"] > 0:
        why.append(f"volume {num(r['vr'])}× rata-rata")
    why.append(f"3 bulan {sgn(r['c63'], 0)}, lebih kuat dari {r['rs']}% {noun(m)} ramai lainnya")
    if r["vr"] >= 1.5 and r["c1"] < 0:
        risk.append(f"harga turun dengan volume {num(r['vr'])}× rata-rata")
    if r["rsi"] >= 75:
        risk.append(f"RSI {num(r['rsi'], 0)} (sudah panas, rawan koreksi)")
    if r["ext"] >= 20:
        risk.append(f"{num(r['ext'], 0)}% di atas rata-rata 50 hari")
    if r["c5"] >= 15:
        risk.append(f"sudah naik {num(r['c5'], 0)}% dalam 5 hari")
    if r["brk"] is not None and r["vr"] < 1:
        risk.append("volume breakout lemah")
    if r["val"] < 2 * MK[m]["min_val"]:
        risk.append("transaksi tidak terlalu ramai")
    return why, risk


def track(log_: list[dict], m: str) -> dict:
    """Rekam jejak: rata-rata hasil setelah ±1 & ±4 minggu dibanding indeks."""
    out = {}
    for k in ("w1", "w4"):
        a = [x[k] for x in log_ if x["m"] == m and x.get(k)]
        if a:
            out[k] = {"n": len(a), "avg": round(sum(v[0] for v in a) / len(a), 1), "idx": round(sum(v[1] for v in a) / len(a), 1),
                      "win": sum(1 for v in a if v[0] > v[1])}
    return out


def track_text(m: str, t: dict) -> str:
    if not t:
        return f"Rekam jejak: belum ada (mulai terlihat ±1 minggu setelah {noun(m)} pertama dikabarkan)."
    return "Rekam jejak: " + "; ".join(
        f"setelah {'1' if k == 'w1' else '4'} minggu rata-rata {sgn(v['avg'])} ({MK[m]['iname']} {sgn(v['idx'])}), {v['win']} dari {v['n']} mengalahkan indeks"
        for k, v in t.items()) + "."


def message(m: str, r: dict) -> str:
    d = date.fromisoformat(r["session"])
    head = f"🔎 {MK[m]['name']} menarik di luar pantauan · {d.day}/{d.month}/{d.year}\n"
    if r["picks"]:
        body = "\n\n".join(f"{i}. {p['s']}{' · ' + p['name'] if p['name'] != p['s'] else ''}\n{money(m, p['p'])} ({sgn(p['c1'])})\n✅ {'; '.join(p['why'])}"
                           + (f"\n⚠️ {'; '.join(p['risk'])}" if p["risk"] else "") for i, p in enumerate(r["picks"], 1))
    else:
        body = f"Tidak ada {noun(m)} baru yang memenuhi syarat hari ini."
    return (f"{head}\n{body}\n\nDipindai {num(r['scanned'], 0)} {noun(m)}, {num(r['liquid'], 0)} cukup ramai transaksinya.\n{track_text(m, r['track'])}\n"
            "Layak dilihat, bukan sinyal beli.")


def step(get_json, base: str, state: dict, watch: dict, now: datetime, send, names: dict | None = None, budget: float = BUDGET,
         details: bool = True, evaluate=None) -> dict:
    """Satu cicilan. state["scan"] (ikut state.enc) menyimpan hasil terakhir & catatan rekam jejak; harga mentah hanya di cache VPS."""
    st = state.setdefault("scan", {})
    st.setdefault("log", [])
    try:
        cache = json.loads(CACHE.read_text())
    except Exception:  # noqa: BLE001
        cache = {}
    info, t0 = {"events": []}, time.time()
    names = names or json.loads((ROOT / "stocks.json").read_text(encoding="utf-8"))

    def get(m: str, ysym: str, upto: date):
        if m == "crypto":
            return parse_bn(get_json(f"{BN}/klines", "Binance", params={"symbol": ysym, "interval": "1d", "limit": 260}), upto)
        return parse(get_json(f"{base}/{ysym}", "Yahoo", params={"interval": "1d", "range": "1y", "includePrePost": "false"}), upto)

    for m, cfg in MK.items():
        last = st.get(m) or {}
        tgt = target(m, now)
        if last.get("target") == tgt.isoformat():
            continue
        c = cache.get(m) or {}
        if c.get("target") != tgt.isoformat():
            c = {"target": tgt.isoformat(), "i": 0, "rows": {}, "fail": 0, "short": 0}
        if m == "crypto":
            try:
                c["names"] = names[m] = names.get(m) or c.get("names") or crypto_names(get_json)
            except Exception as e:  # noqa: BLE001
                info[m] = f"daftar koin gagal: {type(e).__name__}"
                continue
        syms = [x[0] for x in names[m]]
        row429 = 0
        while c["i"] < len(syms) and time.time() - t0 < budget and time.time() >= cache.get("pause", 0):
            s = syms[c["i"]]
            try:
                x = get(m, s + cfg["suffix"], tgt)
                f = feats(x, cfg.get("hw", 126), cfg.get("rw", 63)) if x else None
                if f:
                    c["rows"][s] = f
                else:
                    c["short"] += 1
                row429 = 0
            except Exception as e:  # noqa: BLE001
                if "429" in str(e) or "koneksi" in str(e):  # dibatasi / putus → ulangi saham ini nanti
                    row429 += 1
                    if row429 >= 3:
                        cache["pause"] = time.time() + 1800
                        log.warning("Yahoo membatasi permintaan; pemindaian jeda 30 menit")
                    time.sleep(2)
                    continue
                c["fail"] += 1  # tidak ada di Yahoo (delisting/suspensi)
            c["i"] += 1
            time.sleep(PAUSE)
        cache[m] = c
        info[m] = f"{c['i']}/{len(syms)}"
        if c["i"] < len(syms):
            break  # satu pasar dulu sampai selesai
        if not (SEND_FROM <= now.hour <= SEND_TO) or (now.date() == tgt + timedelta(days=cfg["lag"]) and now.hour < cfg["send"]):
            continue
        rows = c["rows"]
        if len(rows) + c["short"] < 0.5 * len(syms) or len(rows) < 20:
            info[m] += f" data kurang ({len(rows)})"
            st[m] = {**last, "target": tgt.isoformat(), "error": f"data hanya {len(rows)} dari {len(syms)} {noun(m)}"}
            continue
        session = Counter(f["d"] for f in rows.values()).most_common(1)[0][0]
        if session == last.get("session"):  # bursa libur → tidak ada data baru
            st[m] = {**last, "target": tgt.isoformat()}
            continue
        try:
            ix = get(m, cfg["index"], tgt)
            ixp = ix["c"][-1] if ix else None
        except Exception:  # noqa: BLE001
            ixp = None
        sd = date.fromisoformat(session)
        for x in st["log"]:  # lengkapi rekam jejak
            age = (sd - date.fromisoformat(x["d"])).days
            if x["m"] == m and ixp and x.get("ix") and x["s"] in rows:
                for k, a in (("w1", 7), ("w4", 28)):
                    if age >= a and not x.get(k):
                        x[k] = [round((rows[x["s"]]["p"] / x["p"] - 1) * 100, 2), round((ixp / x["ix"] - 1) * 100, 2)]
        cand, liquid = pick(m, rows, session)
        skip = set(watch.get(m, [])) | {x["s"] for x in st["log"] if x["m"] == m and (sd - date.fromisoformat(x["d"])).days < REPEAT_DAYS}
        nm = {x[0]: x for x in names[m]}
        picks = []
        for r in [r for r in cand if r["s"] not in skip][:MAX_PICK]:
            why, risk = reasons(m, r)
            picks.append({"s": r["s"], "name": nm[r["s"]][1], "p": r["p"], "c1": round(r["c1"], 2), "why": why, "risk": risk})
            st["log"].append({"m": m, "s": r["s"], "d": session, "p": r["p"], "ix": ixp})
        st["log"] = st["log"][-400:]
        st[m] = {"target": tgt.isoformat(), "session": session, "at": now.isoformat(timespec="minutes"), "scanned": len(rows), "liquid": liquid,
                 "picks": picks, "track": track(st["log"], m)}
        text = message(m, st[m])
        info["events"].append({"time": now.isoformat(timespec="minutes"), "kind": "scan", "message": text, "telegram": bool(send(text))})
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache))
    except Exception:  # noqa: BLE001
        pass
    if details:
        try:
            refresh_details(st, evaluate)
        except Exception as e:  # noqa: BLE001
            log.warning("detail pindaian: %s", type(e).__name__)
    return info


# ---------------------------------------------------------------- analisa lengkap untuk saham/koin yang dikabarkan
def app_evaluate(m: str, s: str) -> tuple[dict, dict]:
    """Analisa & candle memakai mesin yang sama dengan aset pantauan (screener harian)."""
    from app.analysis import screener
    from app.data import router
    r = screener._evaluate(m, s)
    if not r or r.get("error"):
        raise ValueError((r or {}).get("error") or "kosong")
    row = {k: r.get(k) for k in ("symbol", "sector", "price", "price_time", "currency", "score", "category", "trend", "recommendation",
                                 "technical_score", "confidence", "levels", "source")}
    row["flags"] = [f for f, v in (r.get("flags") or {}).items() if v is True]
    row["reasons"], row["risks"] = (r.get("reasons") or [])[:5], (r.get("risks") or [])[:4]
    df = router.get_ohlcv(m, s, "1d").df.tail(DETAIL_BARS)
    f6 = lambda col: [float(f"{v:.6g}") if v == v else 0.0 for v in df[col]]  # noqa: E731
    return row, {"t": [int(x.timestamp()) for x in df.index], "o": f6("open"), "h": f6("high"), "l": f6("low"), "c": f6("close"), "v": f6("volume")}


def load_details() -> dict:
    try:
        return json.loads(DETAIL.read_text())
    except Exception:  # noqa: BLE001
        return {}


def refresh_details(st: dict, evaluate=None, budget: float = 15) -> None:
    old, t0 = load_details(), time.time()
    want = [(m, p["s"]) for m in MK for p in (st.get(m) or {}).get("picks") or []]
    new = {f"{m}:{s}": old[f"{m}:{s}"] for m, s in want if f"{m}:{s}" in old}
    for m, s in want:
        k = f"{m}:{s}"
        if time.time() - new.get(k, {}).get("t", 0) < DETAIL_TTL or time.time() - t0 > budget:
            continue
        try:
            a, bars = (evaluate or app_evaluate)(m, s)
            new[k] = {"t": time.time(), "a": a, "spark": bars["c"][-60:], "bars": None if m == "crypto" else bars}  # grafik kripto langsung dari Binance di browser
        except Exception as e:  # noqa: BLE001
            log.warning("detail %s: %s", k, type(e).__name__)
            new[k] = {**new.get(k, {}), "t": time.time() - DETAIL_TTL + 1800}  # coba lagi 30 menit lagi
    if new != old:
        DETAIL.write_text(json.dumps(new))


def public(state: dict) -> dict:
    """Untuk dashboard: hasil terakhir + analisa & candle tiap saham/koin yang dikabarkan (dari cache VPS)."""
    st, det, out = state.get("scan") or {}, load_details(), {}
    for m in MK:
        r = st.get(m) or {}
        if r.get("session"):
            out[m] = {**r, "picks": [{**p, **{k: v for k, v in det.get(f"{m}:{p['s']}", {}).items() if k in ("a", "bars", "spark") and v}} for p in r.get("picks") or []]}
    return out
