"""Futures metode ke-3: Breakout & Retest (4 jam).

Pola: garis miring turun (descending resistance) yang menahan harga berminggu-minggu ditembus ke atas dari dasar → LONG; kebalikannya
(ascending support ditembus ke bawah dari puncak) → SHORT. Rencana ditulis seperti setup mentor: area yang harus bertahan, target bertahap,
invalidation, risiko 1%.

Syarat (dipilih dari data 2024–2025 pada 38 koin, lalu dicek pada 2026 dan pada 139 koin lain yang tidak dipakai saat menyusun — lihat RECORD):
 1. garis: ≥ 2 puncak, umur ≥ 50 candle 4 jam (±8 hari), turun ≥ 2,5 ATR, tidak pernah ditembus sebelumnya;
 2. candle 4 jam TUTUP di luar garis ≥ 0,15 ATR;
 3. masih dekat dasar: jarak ke titik terendah 10 hari < 5 ATR;
 4. koin & BTC belum lari: koin < +2% di atas EMA 20 harian, BTC 7 hari < +3% (searah posisi);
 5. khusus LONG: BTC harian di atas EMA 50.
Entry = harga tutup breakout (± 0,5 ATR, maks. 3 candle), SL = 2,5 ATR. Fungsi yang sama dipakai untuk uji historis dan di aplikasi.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

K, W = 4, 300
BUF, TOL, MINLEN, MINDROP, SLA, FRESH, NEAR = 0.15, 0.35, 50, 2.5, 2.5, 3, 0.5


def atr(H, L, C, n=14):
    pc = np.r_[C[0], C[:-1]]
    return pd.Series(np.maximum(H - L, np.maximum(abs(H - pc), abs(L - pc)))).rolling(n).mean().to_numpy()


def pivots(X, k=K):
    """Indeks puncak (untuk lembah kirim −X). Puncak baru sah setelah k candle berikutnya tutup."""
    return np.where(X == pd.Series(X).rolling(2 * k + 1, center=True).max().to_numpy())[0]


def lines(H, C, A, start=0, minlen=18):
    """Semua garis turun dari pasangan puncak. Kembalikan (tembus, utuh): tembus = {candle: garis terbaik}, utuh = garis yang masih menahan harga."""
    P, n, out, live = pivots(H), len(C), {}, []
    for ai, a in enumerate(P):
        for b in P[ai + 1:]:
            if b - a > W:
                break
            if b - a < 18 or H[b] >= H[a] or min(n, b + 121) <= start:
                continue
            s, end = (H[b] - H[a]) / (b - a), min(n, b + 121)
            ln = H[a] + s * np.arange(end - a)
            over = C[a:end] > ln + BUF * A[a:end]
            over[0] = False
            j = int(np.argmax(over)) if over.any() else -1
            br = int(a) + j if j > 0 else n
            if (j > 0 and br <= b + K) or br - a < minlen or (j < 0 and end < n):
                continue
            at = A[min(br, n - 1)]
            seg = P[(P >= a) & (P <= br - K - 1)]
            d = (ln[seg - a] - H[seg]) / A[seg]
            drop = -(s * (br - a)) / at
            if (d < -0.6).any() or not drop >= MINDROP:
                continue
            q = {"a": int(a), "b": int(b), "s": float(s), "br": int(br), "touch": int((abs(d) <= TOL).sum()), "drop": float(drop)}
            if j < 0:
                live.append(q)
            elif br not in out or (q["touch"], br - a) > (out[br]["touch"], br - out[br]["a"]):
                out[br] = q
    return out, live


def first_breaks(out):
    """Hanya tembusan pertama: tidak ada garis lain yang tembus dalam 12 candle sebelumnya."""
    k = sorted(out)
    return [b for i, b in enumerate(k) if i == 0 or b - k[i - 1] >= 12]


def base_ok(C, L, A, br):
    """Jarak harga tutup breakout ke titik terendah 60 candle terakhir (dalam ATR)."""
    return float((C[br] - L[max(0, br - 60):br + 1].min()) / A[br])


# ---------------------------------------------------------------- analisa untuk aplikasi
# Hasil uji historis (candle 1 jam, SL dicek lebih dulu, biaya 0,14%, maks. 20 hari). wr1/wr2/wr3 = % sinyal yang mencapai 1R/2R/3R sebelum SL.
RECORD = {
    "major": {"label": "38 koin besar, Jan 2024 – Nov 2026", "n": 1598, "wr1": 59.7, "wr2": 42.9, "wr3": 30.4, "ev2": 0.28,
              "LONG": {"n": 471, "wr1": 63.9, "wr2": 46.9, "wr3": 32.6}, "SHORT": {"n": 1127, "wr1": 57.9, "wr2": 41.1, "wr3": 29.4},
              "years": [["2024", 560, 62.1], ["2025", 559, 61.8], ["2026", 479, 54.4]]},
    "check": {"label": "139 koin lain (lebih kecil)", "n": 4393, "wr1": 53.8, "wr2": 36.5, "wr3": 24.9, "years": [["2026", 1213, 47.6]]},
    "nofilter": 51.6, "breakeven": 51.4, "ci": [52, 67],
    # Sinyal SIAP ENTRY: tanpa penyaring / breakout H4 saja / H4 + 15m–1J (cloud/mtf.py). Batas 10 hari, % dari sinyal yang selesai (TP1 1:1 atau SL). None = tidak diuji.
    "filter": {"heads": ["Tanpa penyaring", "Breakout H4", "+ indikator 15m–1J"], "cols": ["Mar 2025 – Nov 2026", "Khusus 2026", "Agu 2024 – Feb 2025", "90 koin lain (lebih kecil)"],
               "rows": [["① Screening SOP", [50.2, 53.0, 50.1, 49.5], [56.9, 59.7, 48.6, 54.4], [61.3, 63.6, 49.4, 54.3]],
                        ["② Technical Research", [48.2, 49.4, None, None], [53.7, 55.2, None, None], [63.5, 64.8, None, None]]],
               "note": "Uji historis 38 koin besar. Aturan 15m–1J disusun dari 38 koin itu juga, dan di 90 koin lain tidak menambah akurasi, jadi angka kolom terakhir bisa terlalu bagus. Kedua penyaring terutama menahan LONG dan tidak membantu saat pasar naik."},
}
HOLDW, SHOWW = 18, 30  # breakout searah dihitung "mendukung" ≤ 18 candle (3 hari); setup yang syaratnya kurang ditampilkan ≤ 30 candle
SPAN = 60  # breakout berlawanan yang masih hidup menahan sinyal ≤ 60 candle (10 hari)


def _asof(d1, t=None):
    """Harga tutup harian sampai hari yang sudah tutup sebelum waktu t (detik)."""
    c = d1["close"].astype(float)
    return c if t is None else c[c.index <= pd.Timestamp(t - 86400, unit="s", tz="UTC")]


def regime(btc1d, t=None) -> dict | None:
    c = _asof(btc1d, t)
    return None if len(c) < 60 else {"d50": float(c.iloc[-1] / c.ewm(span=50).mean().iloc[-1] - 1), "r7": float(c.iloc[-1] / c.iloc[-8] - 1)}


def _c20(d1, t=None) -> float | None:
    c = _asof(d1, t)
    return None if len(c) < 20 else float(c.iloc[-1] / c.ewm(span=20).mean().iloc[-1] - 1)


def _checks(sg, ln, low, c20, reg):
    up = sg > 0
    b7, b50 = reg["r7"] * sg * 100, reg["d50"] * 100
    x = [("umur", ln >= MINLEN, f"Garis menahan harga ≥ {MINLEN // 6} hari", f"umur garis {ln / 6:.0f} hari"),
         ("dasar", low < 5, f"Breakout masih dekat {'dasar' if up else 'puncak'}", f"jarak ke titik {'terendah' if up else 'tertinggi'} 10 hari " + f"{low:.1f}".replace(".", ",") + "× ATR (maks. 5)"),
         ("koin", c20 * sg < 0.02, f"Koin belum {'naik' if up else 'turun'} terlalu jauh", f"posisi terhadap EMA 20 harian {c20 * 100:+.1f}%".replace(".", ",")),
         ("btc7", b7 < 3, f"BTC belum {'naik' if up else 'turun'} terlalu jauh", f"BTC 7 hari {reg['r7'] * 100:+.1f}%".replace(".", ","))]
    if up:
        x.append(("btc50", b50 > 0, "BTC di atas EMA 50 harian", f"BTC {b50:+.1f}% dari EMA 50 harian".replace(".", ",")))
    return [{"key": k, "ok": bool(ok), "title": t, "detail": d} for k, ok, t, d in x]


def _side(sym, sg, d4, price, d1, btc1d):
    n = len(d4)
    ts = np.array([int(x.timestamp()) for x in d4.index])
    H, L, C = ((d4[x].to_numpy(float) * sg) for x in (("high", "low", "close") if sg > 0 else ("low", "high", "close")))
    A, p = atr(H, L, C), price * sg
    out, live = lines(H, C, A, start=n - SPAN - 14, minlen=18)
    P, V = pivots(H), pivots(-L)

    def pack(q, end):
        a, b = q["a"], q["b"]
        return {"t0": int(ts[a]), "y0": sg * H[a], "t1": int(ts[b]), "y1": sg * H[b], "slope": sg * q["s"], "touch": q["touch"], "days": round((end - a) / 6, 1)}

    other = None
    for br in reversed([b for b in first_breaks(out) if b >= n - 1 - SPAN]):
        q, w = out[br], n - 1 - br
        e, R = C[br], SLA * A[br]
        if not 0.006 < R / abs(e) < 0.25:
            continue
        after = slice(br + 1, n)
        lo_after, hi_after = (min(L[after].min(), p), max(H[after].max(), p)) if w else (p, p)
        if lo_after <= e - R:
            continue  # sudah kena SL → bukan setup lagi
        c20, reg = _c20(d1, int(ts[br]) + 14400), regime(btc1d, int(ts[br]) + 14400)  # keadaan saat breakout, bukan sekarang
        if c20 is None or reg is None:
            continue
        chk = _checks(sg, br - q["a"], base_ok(C, L, A, br), c20, reg)
        ok = all(c["ok"] for c in chk)
        if not ok and (other or w > SHOWW):
            continue
        pv = np.r_[H[P[(P <= br - K) & (P >= br - W)]], L[V[(V <= br - K) & (V >= br - W)]]]
        near = pv[(pv >= e - 1.6 * A[br]) & (pv <= e + 0.3 * A[br])]
        area = None
        if len(near):
            y = max(near, key=lambda v: (abs(pv - v) <= 0.4 * A[br]).sum())
            g = pv[abs(pv - y) <= 0.4 * A[br]]
            if len(g) >= 2:
                area = {"lo": min(sg * g.min(), sg * g.max()), "hi": max(sg * g.min(), sg * g.max()), "n": int(len(g))}
        zlo, zhi = e - NEAR * A[br], e + NEAR * A[br]
        res = np.sort(H[P[(P < br - K) & (P >= br - W)]])
        tps = [{"n": f"TP{k}", "v": sg * (e + k * R), "rr": float(k), "fib": "1:1" if k == 1 else f"{k}R"} for k in (1, 2, 3)]
        org = H[q["a"]]
        if org > e + 3.4 * R:
            tps.append({"n": "TP4", "v": sg * org, "rr": round((org - e) / R, 2), "fib": "awal garis"})
        for t in tps[:3]:
            m = res[abs(res - sg * t["v"]) <= 0.35 * R]
            t["star"] = bool(len(m))
        hit = sum(1 for t in tps if hi_after >= sg * t["v"])
        inz = zlo <= p <= zhi
        if not ok:
            st = "SYARAT KURANG"
        elif hit:
            st = "SUDAH JALAN"
        elif inz and w <= HOLDW:
            st = "SIAP ENTRY"
        elif p > zhi or (p < zlo and w <= HOLDW):
            st = "TUNGGU RETEST"
        else:
            st = "SUDAH JALAN"
        got = {"symbol": sym, "side": "LONG" if sg > 0 else "SHORT", "status": st, "price": price, "bars": w, "retest": w > FRESH, "t_break": int(ts[br]) + 14400,
                "line": pack(q, br), "area": area, "checks": chk, "ok": ok, "hit": hit, "atr_pct": round(100 * A[br] / abs(e), 2),
                "plan": {"entry": sg * e, "zone_lo": min(sg * zlo, sg * zhi), "zone_hi": max(sg * zlo, sg * zhi), "sl": sg * (e - R), "sl_pct": round(100 * R / abs(e), 2),
                         "tps": tps, "tp1": tps[0]["v"], "tp2": tps[1]["v"], "rr": 2.0}}
        if ok:
            return got
        other = got
    best = None
    for q in live:  # garis yang masih utuh dan harga sudah dekat
        now = H[q["a"]] + q["s"] * (n - q["a"])
        dist = (now - p) / A[-1]
        if n - q["a"] >= MINLEN and -0.6 < dist <= 2.0 and (best is None or (q["touch"], -q["a"]) > (best[0]["touch"], -best[0]["a"])):
            best = (q, now, dist)
    c20, reg = _c20(d1), regime(btc1d)
    if not best or c20 is None or reg is None:
        return other
    q, now, dist = best
    chk = _checks(sg, n - q["a"], float((max(p, now) - min(L[-60:].min(), p)) / A[-1]), c20, reg)
    return {"symbol": sym, "side": "LONG" if sg > 0 else "SHORT", "status": "TUNGGU BREAKOUT", "price": price, "line": pack(q, n), "checks": chk, "ok": all(c["ok"] for c in chk),
            "trigger": sg * (now + BUF * A[-1]), "dist_pct": round(100 * (now - p) / abs(p), 2), "atr_pct": round(100 * A[-1] / abs(p), 2), "plan": None, "area": None, "hit": 0}


def _n(v: float) -> str:
    a = abs(v)
    d = 1 if a >= 10000 else 2 if a >= 1 else min(12, max(4, 3 - int(np.floor(np.log10(a))))) if a > 0 else 0
    return f"{v:,.{d}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def sides(sym: str, price: float, d4, d1, btc1d) -> dict | None:
    """Keadaan breakout H4 untuk kedua arah: {"LONG": setup|None, "SHORT": setup|None}. Semua candle yang dipakai SUDAH tutup."""
    if d4 is None or d1 is None or btc1d is None or len(d4) < 120 or len(d1) < 25 or len(btc1d) < 60 or not price > 0:
        return None
    return {"LONG": _side(sym, 1, d4, float(price), d1, btc1d), "SHORT": _side(sym, -1, d4, float(price), d1, btc1d)}


def _ago(b: dict) -> str:
    h = b["bars"] * 4
    return "baru saja" if h < 4 else f"{h} jam lalu" if h < 48 else f"{h / 24:.0f} hari lalu"


def verdict(x: dict | None, side: str) -> dict | None:
    """Pendapat breakout H4 atas sinyal `side`. pass=False → sinyal ditahan. Aturan & angkanya: lihat RECORD."""
    if not x or side not in ("LONG", "SHORT"):
        return None
    opp = "SHORT" if side == "LONG" else "LONG"
    me, ot = x.get(side), x.get(opp)
    live = lambda b, n: bool(b and b["ok"] and b.get("plan") and b["bars"] <= n)  # noqa: E731
    line = lambda b: f"garis {'turun' if b['side'] == 'LONG' else 'naik'} berumur {b['line']['days']:.0f} hari"  # noqa: E731
    if live(ot, SPAN):
        return {"v": "LAWAN", "pass": False, "use": opp, "text": f"Breakout H4 ke arah {opp} masih aktif: {line(ot)} ditembus {_ago(ot)}. Setup {side} ditahan sampai breakout itu batal "
                f"(harga {'di atas' if opp == 'SHORT' else 'di bawah'} {_n(ot['plan']['sl'])}) atau lewat 10 hari."}
    if live(me, HOLDW):
        a = me.get("area") or {"lo": me["plan"]["zone_lo"], "hi": me["plan"]["zone_hi"]}
        return {"v": "DUKUNG", "pass": True, "use": side, "text": f"Breakout H4 searah: {line(me)} ditembus {_ago(me)}. Area {_n(a['lo'])}–{_n(a['hi'])} harus bertahan sebagai "
                f"{'support' if side == 'LONG' else 'resistance'}."}
    wait = me if me and me["status"] == "TUNGGU BREAKOUT" else None
    if side == "LONG":
        return {"v": "NETRAL", "pass": False, "use": "LONG" if me else None, "text": "Belum ada breakout H4 ke atas yang sah dalam 3 hari terakhir, jadi LONG ditahan dulu."
                + (f" Titik tembus terdekat: candle 4 jam tutup di atas {_n(wait['trigger'])}." if wait else "")}
    return {"v": "NETRAL", "pass": True, "use": "SHORT" if me else None, "text": "Tidak ada breakout H4 yang melawan."
            + (f" SHORT makin kuat bila candle 4 jam tutup di bawah {_n(wait['trigger'])}." if wait else "")}


def _side_of(r: dict) -> str:
    return {"bullish": "LONG", "bearish": "SHORT"}.get(r.get("side"), "")


def apply(r: dict, x: dict | None, mt: dict | None = None):
    """Tempelkan penyaring ke hasil ① Screening SOP (r) dan ② Technical Research (r["tr5"]): breakout H4 (verdict) + konfirmasi 15m–1J (cloud/mtf.py).
    Bila salah satu tidak lolos, sinyal SIAP ENTRY ditahan (r["held"]) dan tetap dicatat sebagai pembanding."""
    import mtf
    r["brk"], r["mtf"] = x, mt
    side = _side_of(r)
    v, m = verdict(x, side), mtf.verdict(mt, side)
    if v or m:
        r["bk"], r["mt"] = v, m
        i = next((k for k, q in enumerate(r["checks"]) if q["key"] == "lokasi"), len(r["checks"]))
        if m:
            r["checks"].insert(i, {"key": "mtf", "ok": m["pass"], "title": "Konfirmasi 15m–1J (RSI, DMI, EMA 50, OBV, breakout 1J)", "detail": m["text"], "core": True})
        if v:
            r["checks"].insert(i, {"key": "breakout", "ok": {"DUKUNG": True, "LAWAN": False}.get(v["v"], None if v["pass"] else False), "title": "Breakout & retest H4 mendukung", "detail": v["text"], "core": True})
        bad = [(n, q["text"]) for n, q in (("breakout H4", v), ("konfirmasi 15m–1J", m)) if q and not q["pass"]]
        if r["tier"] == 1 and bad:
            r["held"] = (1 if v and not v["pass"] else 2) if r["ready"] else 0  # 1 = ditahan breakout H4, 2 = hanya oleh 15m–1J
            r.update(tier=2, ready=False, tier_why=f"Kriteria SOP lolos, tetapi ditahan oleh {' dan '.join(n for n, _ in bad)}.", action=bad[0][1])
        elif r["tier"] == 2 and bad:
            r["action"] = r["action"].rstrip(".") + ", " + ", ".join(n for n, _ in bad) + "."
    t = r.get("tr5")
    if not t:
        return
    v, m = verdict(x, t["bias"]), mtf.verdict(mt, t["bias"])
    t["bk"], t["mt"] = v, m
    bad = [q["text"] for q in (v, m) if q and not q["pass"]]
    t["held"] = (1 if v and not v["pass"] else 2) if t["status"] == "SIAP ENTRY" and bad else 0
    if v and v["v"] == "LAWAN" and t["status"] != "HINDARI":
        t["status"], t["why"] = "HINDARI", v["text"]
    elif bad and t["status"] == "SIAP ENTRY":
        t["status"], t["why"] = "TUNGGU TRIGGER", "Trend, area, dan trigger sudah sejalan, tetapi ditahan dulu. " + bad[0]


# ---------------------------------------------------------------- rekam jejak nyata sinyal SIAP ENTRY (RULE = versi aturan penyaring; ganti angka bila aturannya berubah)
MAXLOG, MAXDAYS, RULE = 600, 10, 4


def _log_add(state, m, s, side, price, sl, now_ts, held=0):
    log = state.setdefault("fut_log", [])
    sg = 1 if side == "LONG" else -1
    if not price or sl is None or (price - sl) * sg <= 0 or not 0.002 < abs(price - sl) / price < 0.35:
        return
    if any(x["m"] == m and x["s"] == s and x["d"] == side and x["h"] == int(held) and (not x.get("z") or now_ts - x["t"] < 48 * 3600) for x in log):
        return
    log.append({"v": RULE, "m": m, "s": s, "d": side, "t": int(now_ts), "h": int(held), "e": price, "sl": sl, "r": [None, None, None]})
    del log[:-MAXLOG]


def _log_check(state, s, h1, now_ts):
    """Cek sinyal yang masih terbuka dengan candle 1 jam yang sudah tutup (SL dicek lebih dulu)."""
    for x in state.get("fut_log") or []:
        if x["s"] != s or x.get("z"):
            continue
        sg, R = (1 if x["d"] == "LONG" else -1), abs(x["e"] - x["sl"])
        c = h1[h1.index >= pd.Timestamp(x.get("u", x["t"]), unit="s", tz="UTC")] if h1 is not None else ()
        for t, hi, lo in zip(c.index, c["high"], c["low"]) if len(c) else ():
            best, worst = (hi, lo) if sg > 0 else (lo, hi)
            if (worst - x["sl"]) * sg <= 0:
                x["r"], x["z"] = [0 if v is None else v for v in x["r"]], int(t.timestamp())
                break
            x["r"] = [1 if (best - x["e"]) * sg >= (k + 1) * R else v for k, v in enumerate(x["r"])]
            x["u"] = int(t.timestamp()) + 3600
            if x["r"][2] == 1:
                x["z"] = int(t.timestamp())
                break
        if not x.get("z") and now_ts - x["t"] > MAXDAYS * 86400:
            x["z"] = int(now_ts)


def log_row(state: dict, r: dict, h1, now_ts: float):
    """Dipanggil tiap siklus untuk tiap koin: perbarui hasil sinyal lama, catat sinyal SIAP ENTRY yang baru (termasuk yang ditahan breakout, sebagai pembanding)."""
    if any(x.get("v") != RULE for x in state.get("fut_log") or []):
        state["fut_log"] = [x for x in state["fut_log"] if x.get("v") == RULE]
    s, p = r["symbol"], r["price"]
    _log_check(state, s, h1, now_ts)
    if (r.get("ready") or r.get("held")) and r.get("plan"):
        _log_add(state, 1, s, "SHORT" if r["side"] == "bearish" else "LONG", p, r["plan"].get("sl"), now_ts, r.get("held") or 0)
    t = r.get("tr5") or {}
    if (t.get("status") == "SIAP ENTRY" or t.get("held")) and t.get("plan"):
        _log_add(state, 2, s, t["bias"], p, t["plan"].get("sl"), now_ts, t.get("held") or 0)


def public(state: dict, btc1d) -> dict:
    log, st = state.get("fut_log") or [], {}
    for m in (1, 2):
        for h, k in ((0, ""), (1, "h"), (2, "m")):  # lolos, ditahan breakout H4, ditahan 15m–1J
            q = [x for x in log if x["m"] == m and x["h"] == h]
            done = [x for x in q if x["r"][0] is not None]
            st[f"{m}{k}"] = {"n": len(done), "w1": sum(x["r"][0] for x in done), "open": sum(1 for x in q if not x.get("z"))}
    return {"record": RECORD, "btc": regime(btc1d) if btc1d is not None and len(btc1d) >= 60 else None, "log": log[-60:][::-1], "stats": st, "since": state.setdefault("fut_since", int(pd.Timestamp.now(tz="UTC").timestamp()))}
