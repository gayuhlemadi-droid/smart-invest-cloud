"""Rencana entry / stop loss / take profit berbasis Fibonacci (dipakai Futures: Screening SOP & Technical Research).

Aturan (penerapan baku yang umum dipakai trader; ambang bisa disesuaikan):
  * Impuls = swing low → swing high tertinggi sesudahnya (LONG) atau swing high → swing low (SHORT) di grafik 4 jam,
    minimal 3,5× ATR dan 3 candle, belum ditembus titik awalnya, dalam ±150 candle terakhir.
  * Entry   : retracement 0,618–0,705 ("golden pocket"/OTE). 0,5 = agresif, 0,786 = batas akhir.
  * Batal   : harga menembus 0,786 (close 4 jam).
  * Stop    : di balik titik awal impuls (level 1,0) − 0,2× ATR.
  * Target  : TP1 = swing high/low impuls (0), TP2 = extension 1,272, TP3 = 1,618, TP4 = 2,0.
              Bila ada resistance/support/likuiditas ≤ 0,5× ATR sebelum target, target digeser ke depannya (⭐ confluence).
  * Filter  : R:R ke TP2 minimal rr_min (default 1:2). TP1 = ambil sebagian lalu SL ke titik masuk (break-even).
"""
from __future__ import annotations

import numpy as np

from sop import atr, r6, swings

ENTRY = (0.618, 0.705)
INVALID = 0.786
TPS = ((0.0, "Swing {}"), (1.272, "Fib 1,272"), (1.618, "Fib 1,618"), (2.0, "Fib 2,0"))


def impulse(df, long: bool, k: int = 3, min_atr: float = 3.5, look: int = 150):
    if df is None or len(df) < 60:
        return None
    d = df.tail(250)
    a = float(atr(d).iloc[-1])
    if not a or a != a:
        return None
    H, L = d["high"].to_numpy(), d["low"].to_numpy()
    n = len(d)
    ts = [int(t.timestamp()) for t in d.index] if hasattr(d.index, "to_pydatetime") else list(range(n))
    for i, t, p in reversed(swings(d, k)):
        if i < n - look:
            break
        if long and t == "L" and L[i:].min() >= p:
            j = i + int(np.argmax(H[i:]))
            if j - i >= 3 and H[j] - p >= min_atr * a:
                return {"a": a, "start": float(p), "end": float(H[j]), "t0": ts[i], "t1": ts[j], "bars": j - i}
        if not long and t == "H" and H[i:].max() <= p:
            j = i + int(np.argmin(L[i:]))
            if j - i >= 3 and p - L[j] >= min_atr * a:
                return {"a": a, "start": float(p), "end": float(L[j]), "t0": ts[i], "t1": ts[j], "bars": j - i}
    return None


def fib_plan(side: str, d4, price: float, obstacles=(), rr_min: float = 2.0) -> dict | None:
    """side 'LONG'/'SHORT'. obstacles = harga resistance (LONG) / support (SHORT) untuk menggeser target."""
    long = side == "LONG"
    im = impulse(d4, long)
    if not im:
        return None
    a, s0, s1 = im["a"], im["start"], im["end"]
    R = abs(s1 - s0)
    sg = 1 if long else -1
    ret = lambda x: s1 - sg * x * R  # noqa: E731  retracement dari ujung impuls
    ext = lambda x: s0 + sg * x * R  # noqa: E731  extension dari titik awal impuls
    z1, z2 = ret(ENTRY[0]), ret(ENTRY[1])
    zlo, zhi = min(z1, z2), max(z1, z2)
    inv = ret(INVALID)
    sl = s0 - sg * 0.2 * a
    invalid = (price < inv) if long else (price > inv)
    if long:  # di atas zona → limit di 0,618; di dalam zona s.d. 0,786 → harga sekarang
        entry = zhi if price > zhi else price if price >= inv else zlo
    else:
        entry = zlo if price < zlo else price if price <= inv else zhi
    risk = abs(entry - sl)
    if risk <= 0:
        return None
    obs = sorted({float(o) for o in obstacles if o and o == o})
    tps, prev = [], entry
    for x, name in TPS:
        v = s1 if x == 0 else ext(x)
        star, shifted = False, False
        blk = [o for o in obs if (prev + sg * 0.3 * a - o) * sg < 0 and (v - o) * sg > 0 and abs(v - o) <= 0.5 * a]
        if blk:
            o = min(blk) if long else max(blk)
            v, star, shifted = o - sg * 0.1 * a, True, True
        elif any(abs(o - v) <= 0.3 * a for o in obs):
            star = True
        if (v - prev) * sg <= 0.2 * a:
            continue
        tps.append({"n": f"TP{len(tps) + 1}", "v": r6(v), "fib": name.format("high" if long else "low") if x == 0 else name,
                    "rr": round(abs(v - entry) / risk, 2), "star": star, "shift": shifted})
        prev = v
    if len(tps) < 2:
        return None
    rr2 = tps[1]["rr"]
    return {
        "method": "fib", "side": side, "entry": r6(entry), "sl": r6(sl), "zone_lo": r6(zlo), "zone_hi": r6(zhi),
        "invalidation": r6(inv), "alert": r6(zhi + 0.2 * a if long else zlo - 0.2 * a), "invalid": bool(invalid),
        "tp1": tps[0]["v"], "tp2": tps[1]["v"], "tp3": tps[2]["v"] if len(tps) > 2 else None, "tp4": tps[3]["v"] if len(tps) > 3 else None,
        "tps": tps, "rr": rr2, "rr1": tps[0]["rr"], "rr2": tps[-1]["rr"], "rr_ok": bool(rr2 >= rr_min),
        "sl_pct": round(risk / entry * 100, 2), "atr_pct": round(a / price * 100, 2),
        "tp_from": "Fibonacci extension (TP1 = ujung impuls, TP2 1,272, TP3 1,618, TP4 2,0; ⭐ = digeser/bertemu resistance)" if long else
                   "Fibonacci extension (TP1 = ujung impuls, TP2 1,272, TP3 1,618, TP4 2,0; ⭐ = digeser/bertemu support)",
        "fib": {"start": r6(s0), "end": r6(s1), "t0": im["t0"], "t1": im["t1"], "bars": im["bars"],
                "levels": {k: r6(ret(float(k))) for k in ("0.5", "0.618", "0.705", "0.786")}},
    }
