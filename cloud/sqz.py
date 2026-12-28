"""Analisa tambahan Daily: garis miring, zona supply/demand, stochastic, dan potensi squeeze (dari contoh setup HYPE, 14 Des 2026).

Short squeeze = banyak posisi SHORT terjebak; saat resistance ditembus mereka terpaksa beli kembali sehingga harga melonjak. Long squeeze = kebalikannya.
Lima tanda per arah: teknikal (garis, stochastic, dasar) dan "bahan bakar" (funding, OI). HANYA keterangan: tidak mengubah tier, status, siap entry, atau alert.
Semua candle yang dipakai SUDAH tutup.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import brk

# Uji historis 38 koin, Mar 2024 – Nov 2026 (LONG dengan funding: s.d. Nov 2025) (candle Daily, target = SL = 1,5× ATR, maks. 10 hari): % kena target lebih dulu.
# SHORT (garis + stochastic) juga dicek di 139 koin lain: 61,8% (2024 60,0 · 2025 64,5 · 2026 59,3). 15m–4J tidak punya keunggulan (lihat docs/sqz.js).
RECORD = {"LONG": {"semua": 47.6, "TINGGI": 55.3}, "SHORT": {"semua": 52.4, "TINGGI": 61.2}}
NEAR, FRESH = 1.5, 10  # jarak ke garis (ATR harian) dan umur tembusan (hari)


def stoch(d, n=5, k=3, s=3):
    lo, hi = d["low"].rolling(n).min(), d["high"].rolling(n).max()
    K = (100 * (d["close"] - lo) / (hi - lo).replace(0, np.nan)).rolling(k).mean()
    return K, K.rolling(s).mean()


def zones(d, price: float) -> dict:
    """Zona supply (di atas harga) & demand (di bawah) terdekat: candle ujung sebelum gerakan ≥ 2 ATR dalam 5 candle, belum pernah ditutup tembus."""
    H, L, O, C = (d[k].to_numpy(float) for k in ("high", "low", "open", "close"))
    A, n, out = brk.atr(H, L, C), len(d), {"supply": [], "demand": []}
    for sg, nm in ((1, "supply"), (-1, "demand")):
        h, lo, c = (H, L, C) if sg > 0 else (-L, -H, -C)
        body = np.minimum(O, C) if sg > 0 else -np.maximum(O, C)
        for i in brk.pivots(h, 2):
            i = int(i)
            if i < 15 or i > n - 3 or np.isnan(A[i]):
                continue
            if h[i] - lo[i + 1:i + 6].min() < 2 * A[i] or (c[i + 1:] > h[i]).any():
                continue
            a, b = max(body[i], h[i] - 1.5 * A[i]), h[i]
            if b < price * sg:
                continue
            z = sorted((float(a * sg), float(b * sg)))
            out[nm].append({"lo": z[0], "hi": z[1], "days": n - 1 - i, "t0": int(d.index[i].timestamp())})
        out[nm].sort(key=lambda z: abs((z["lo"] if sg > 0 else z["hi"]) - price))
        keep = []
        for z in out[nm]:  # gabung yang bertumpuk
            if all(z["hi"] < q["lo"] or z["lo"] > q["hi"] for q in keep):
                keep.append(z)
        out[nm] = keep[:2]
    return out


def _line(d, sg, price):
    """Garis turun (sg=1) / naik (sg=−1) di Daily: masih menahan & dekat, atau baru ditembus."""
    H, L, C = (d[k].to_numpy(float) * sg for k in (("high", "low", "close") if sg > 0 else ("low", "high", "close")))
    A, n, p, ts = brk.atr(H, L, C), len(d), price * sg, d.index
    out, live = brk.lines(H, C, A, start=n - FRESH - 14)

    def pack(q, **kw):
        return {"t0": int(ts[q["a"]].timestamp()), "y0": float(sg * H[q["a"]]), "slope": float(sg * q["s"]), "touch": q["touch"], "days": int(n - q["a"]), **kw}
    new = [b for b in brk.first_breaks(out) if b >= n - FRESH]
    if new and C[-1] > H[out[new[-1]]["a"]] + out[new[-1]]["s"] * (n - 1 - out[new[-1]]["a"]):
        return pack(out[new[-1]], state="tembus", ago=int(n - 1 - new[-1]))
    best = None
    for q in live:
        now = H[q["a"]] + q["s"] * (n - q["a"])
        dist = (now - p) / A[-1]
        if -0.5 < dist <= 4 and (best is None or (q["touch"], -q["a"]) > (best[0]["touch"], -best[0]["a"])):
            best = (q, now, dist)
    return pack(best[0], state="tertahan", now=float(sg * best[1]), dist=round(float(best[2]), 2)) if best else None


def analyze(d1, price: float, chg24=None, funding=None, fund_hist=None, oi_c24=None) -> dict | None:
    if d1 is None or len(d1) < 60 or not price > 0:
        return None
    d = d1.tail(200)
    K, D = stoch(d)
    k3, d3 = K.tail(4).to_numpy(), D.tail(4).to_numpy()
    lo20, hi20 = float(d["low"].tail(20).min()), float(d["high"].tail(20).max())
    pos = (price - lo20) / (hi20 - lo20) if hi20 > lo20 else 0.5
    fh = [x for x in (fund_hist or []) if x is not None]
    fa = float(np.mean(fh)) if fh else funding
    out = {"k": round(float(K.iloc[-1]), 1), "d": round(float(D.iloc[-1]), 1), "fund": None if fa is None else round(fa, 4), "oi24": oi_c24, "zones": zones(d, price)}
    for sg, nm in ((1, "LONG"), (-1, "SHORT")):
        ln = _line(d, sg, price)
        x = (k3 - d3) * sg
        cross = bool(x[-1] > 0 and (x[:-1] <= 0).any() and (min(k3) <= 50 if sg > 0 else max(k3) >= 50))
        ext = d["low"].tail(20).to_numpy() if sg > 0 else -d["high"].tail(20).to_numpy()
        base = bool(int(np.argmin(ext)) <= 16 and (pos <= 0.5 if sg > 0 else pos >= 0.5))
        sig = {"garis": bool(ln and (ln["state"] == "tembus" or ln["dist"] <= NEAR)), "stoch": cross, "dasar": base,
               "funding": None if fa is None else bool(fa * sg < 0),
               "oi": None if oi_c24 is None or chg24 is None else bool(oi_c24 >= 2 and chg24 * sg <= 1)}
        tek, fuel = sum(bool(sig[q]) for q in ("garis", "stoch", "dasar")), sum(bool(sig[q]) for q in ("funding", "oi"))
        # aturan dari uji historis: LONG = teknikal ≥ 2 dari 3 + funding negatif; SHORT = garis + stochastic (funding tidak menambah). OI: keterangan saja
        hot = tek >= 2 and sig["funding"] if sg > 0 else sig["garis"] and sig["stoch"]
        lvl = "TINGGI" if hot else "SEDANG" if tek >= 2 else "RENDAH"
        out[nm] = {"level": lvl, "yes": tek + fuel, "of": sum(v is not None for v in sig.values()), "sig": sig, "line": ln}
    return out
