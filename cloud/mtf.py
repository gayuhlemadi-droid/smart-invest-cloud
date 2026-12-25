"""Konfirmasi multi-timeframe untuk sinyal Futures: indikator di 15m, 1J, 4J, dan Daily (tidak lebih dari Daily).

Semua indikator hanya keterangan tambahan, tidak menahan sinyal. Yang dipakai menilai kekuatan pendukung (brk.strength) hanya yang konsisten membantu di uji historis (Agu 2024 – Nov 2026):
 a. tidak ada breakout garis miring 1 jam yang berlawanan dan masih hidup (≤ 60 candle);
 b. minimal 2 dari 4 momentum kecil searah: RSI 1J terhadap 50, DMI 1J (+DI/−DI), harga 15m terhadap EMA 50, OBV 15m terhadap EMA 20-nya.
Indikator 4J & Daily (EMA 13/21, Supertrend, MACD, RSI, DMI) berganti-ganti arah manfaatnya antar periode, jadi hanya keterangan.
Fungsi yang sama dipakai untuk uji historis dan di aplikasi. Semua candle yang dipakai SUDAH tutup.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import brk

TFS = ("15m", "1h", "4h", "1d")
SPAN, NEED = 60, 2


def _ema(x, n):
    return x.ewm(span=n, adjust=False).mean()


def _rma(x, n):
    return x.ewm(alpha=1 / n, adjust=False).mean()


def _supertrend(H, L, C, n=10, m=3.0) -> int:
    a = brk.atr(H, L, C, n)
    mid = (H + L) / 2
    up, dn, d = mid + m * a, mid - m * a, 1
    fu, fd = np.nan, np.nan
    for i in range(len(C)):
        if np.isnan(a[i]):
            continue
        pu, pd_ = fu, fd
        fu = up[i] if np.isnan(pu) or up[i] < pu or C[i - 1] > pu else pu
        fd = dn[i] if np.isnan(pd_) or dn[i] > pd_ or C[i - 1] < pd_ else pd_
        d = 1 if not np.isnan(pu) and C[i] > pu else -1 if not np.isnan(pd_) and C[i] < pd_ else d
    return d


def breakout(g, minlen=50) -> dict:
    """Umur (candle) breakout garis miring terbaru yang masih hidup per arah; None bila tidak ada."""
    n, out = len(g), {"LONG": None, "SHORT": None}
    if n < 120:
        return out
    for sg, nm in ((1, "LONG"), (-1, "SHORT")):
        H, L, C = (g[k].to_numpy(float) * sg for k in (("high", "low", "close") if sg > 0 else ("low", "high", "close")))
        A = brk.atr(H, L, C)
        B, _ = brk.lines(H, C, A, start=n - SPAN - 14, minlen=minlen)
        for br in reversed([b for b in brk.first_breaks(B) if b >= n - 1 - SPAN]):
            if brk.base_ok(C, L, A, br) < 5 and not (L[br + 1:] <= C[br] - brk.SLA * A[br]).any():
                out[nm] = int(n - 1 - br)
                break
    return out


def table(g, tf: str) -> dict | None:
    """Indikator satu timeframe. +1 = mendukung LONG, −1 = mendukung SHORT."""
    if g is None or len(g) < 60:
        return None
    h, l, c, v = (g[k].astype(float) for k in ("high", "low", "close", "volume"))
    s = lambda x: 1 if x > 0 else -1  # noqa: E731
    dc, a = c.diff(), brk.atr(h.to_numpy(), l.to_numpy(), c.to_numpy())[-1]
    up, dn = _rma(dc.clip(lower=0), 14).iloc[-1], _rma(-dc.clip(upper=0), 14).iloc[-1]
    rsi = 100.0 if dn == 0 else 100 - 100 / (1 + up / dn)
    um, dm = h.diff(), -l.diff()
    tr = _rma(pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1), 14)
    pdi, ndi = 100 * _rma(um.where((um > dm) & (um > 0), 0.0), 14) / tr, 100 * _rma(dm.where((dm > um) & (dm > 0), 0.0), 14) / tr
    adx = _rma(100 * (pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan), 14).iloc[-1]
    mc = _ema(c, 12) - _ema(c, 26)
    ob = (np.sign(dc.fillna(0)) * v).cumsum()
    return {"ema": s((_ema(c, 13) - _ema(c, 21)).iloc[-1]), "st": _supertrend(h.to_numpy(), l.to_numpy(), c.to_numpy()), "macd": s((mc - _ema(mc, 9)).iloc[-1]),
            "rsi": s(rsi - 50), "dmi": s((pdi - ndi).iloc[-1]), "e50": s((c - _ema(c, 50)).iloc[-1]), "obv": s((ob - _ema(ob, 20)).iloc[-1]),
            "rsi_v": round(float(rsi), 1), "adx": None if np.isnan(adx) else round(float(adx), 1), "ext": round(float((c.iloc[-1] - c.tail(20).mean()) / a), 2) if a > 0 else None,
            "bk": breakout(g, 30 if tf == "1d" else 50) if tf != "15m" else None}


def analyze(dfs: dict) -> dict:
    out = {}
    for tf in TFS:
        try:
            out[tf] = table(dfs.get(tf), tf)
        except Exception:  # noqa: BLE001 — satu timeframe gagal tidak boleh menghentikan yang lain
            out[tf] = None
    return out


VOTES = (("1h", "rsi", "RSI 1J"), ("1h", "dmi", "DMI 1J"), ("15m", "e50", "EMA 50 15m"), ("15m", "obv", "OBV 15m"))


def verdict(x: dict | None, side: str) -> dict | None:
    """pass=False → timeframe kecil belum mendukung (hanya keterangan)."""
    if not x or side not in ("LONG", "SHORT") or not x.get("1h"):
        return None
    sg, opp = (1, "SHORT") if side == "LONG" else (-1, "LONG")
    got = [(nm, x[tf][k] == sg) for tf, k, nm in VOTES if x.get(tf)]
    yes, need = sum(ok for _, ok in got), NEED if len(got) == 4 else max(1, (len(got) + 1) // 2)
    lawan = (x["1h"].get("bk") or {}).get(opp)
    det = ", ".join(f"{nm} {'✓' if ok else '✗'}" for nm, ok in got)
    if lawan is not None:
        t = f"Ada breakout 1 jam ke arah {opp} ({'baru saja' if lawan == 0 else f'{lawan} jam lalu'}) yang masih aktif, berlawanan dengan {side}. Momentum 15m–1J: {yes} dari {len(got)} searah."
    elif yes < need:
        t = f"Momentum 15m–1J belum mendukung {side}: baru {yes} dari {len(got)} searah, minimal {need} ({det})."
    else:
        t = f"Momentum 15m–1J mendukung {side}: {yes} dari {len(got)} searah ({det})."
    d = x.get("1d") or {}
    if d.get("ext") is not None and d["ext"] * sg >= 1:
        t += f" Catatan Daily: harga sudah {str(round(abs(d['ext']), 1)).replace('.', ',')}× ATR dari rata-rata 20 hari, rawan mengejar."
    return {"pass": lawan is None and yes >= need, "yes": yes, "of": len(got), "need": need, "opp1h": lawan, "text": t}
