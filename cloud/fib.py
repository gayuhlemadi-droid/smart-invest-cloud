"""Rencana entry / stop loss / take profit berbasis Fibonacci (dipakai Futures: Screening SOP & Technical Research).

Aturan (penerapan baku yang umum dipakai trader; ambang bisa disesuaikan):
  * Impuls = swing low → swing high tertinggi sesudahnya (LONG) atau swing high → swing low (SHORT) di grafik 4 jam,
    minimal 3,5× ATR dan 3 candle, belum ditembus titik awalnya, dalam ±150 candle terakhir.
  * Entry   : retracement 0,618–0,705 ("golden pocket"/OTE). 0,5 = agresif, 0,786 = batas akhir.
  * Batal   : harga menembus 0,786 (close 4 jam).
  * Stop    : di balik titik awal impuls (level 1,0) − 0,2× ATR.
  * Target  : TP1 = 1:1, TP2 = 1:2 (kelipatan risiko, supaya jaraknya merata). TP3–TP4 = dua target struktur berikutnya yang
              berjarak ≥ 0,5R: swing high/low impuls (0), extension 1,272, 1,618, 2,0. Bila ada resistance/support/likuiditas
              ≤ 0,5× ATR sebelum target struktur, target digeser ke depannya (⭐ confluence).
  * Filter  : R:R ke target struktur pertama (rr_gate) minimal rr_min (default 1:2) — sama seperti sebelum TP2 dibuat 1:2; jarak SL maks. max_sl_pct (default 15%) — impuls lebih baru dicoba
              dulu, bila semua terlalu lebar ditandai sl_wide. TP1 = ambil sebagian lalu SL ke titik masuk (break-even).
"""
from __future__ import annotations

import numpy as np

from sop import atr, r6, swings

ENTRY = (0.618, 0.705)
INVALID = 0.786
TPS = ((0.0, "Swing {}"), (1.272, "Fib 1,272"), (1.618, "Fib 1,618"), (2.0, "Fib 2,0"))


def impulses(df, long: bool, k: int = 3, min_atr: float = 3.5, look: int = 150):
    """Kandidat impuls dari yang paling baru."""
    if df is None or len(df) < 60:
        return
    d = df.tail(250)
    a = float(atr(d).iloc[-1])
    if not a or a != a:
        return
    H, L = d["high"].to_numpy(), d["low"].to_numpy()
    n = len(d)
    ts = [int(t.timestamp()) for t in d.index] if hasattr(d.index, "to_pydatetime") else list(range(n))
    for i, t, p in reversed(swings(d, k)):
        if i < n - look:
            break
        if long and t == "L" and L[i:].min() >= p:
            j = i + int(np.argmax(H[i:]))
            if j - i >= 3 and H[j] - p >= min_atr * a:
                yield {"a": a, "start": float(p), "end": float(H[j]), "t0": ts[i], "t1": ts[j], "bars": j - i}
        if not long and t == "H" and H[i:].max() <= p:
            j = i + int(np.argmin(L[i:]))
            if j - i >= 3 and p - L[j] >= min_atr * a:
                yield {"a": a, "start": float(p), "end": float(L[j]), "t0": ts[i], "t1": ts[j], "bars": j - i}


def impulse(df, long: bool, **kw):
    return next(impulses(df, long, **kw), None)


def fib_plan(side: str, d4, price: float, obstacles=(), rr_min: float = 2.0, max_sl_pct: float = 15.0) -> dict | None:
    """side 'LONG'/'SHORT'. obstacles = harga resistance (LONG) / support (SHORT) untuk menggeser target."""
    first = None
    for n, im in enumerate(impulses(d4, side == "LONG")):
        p = _build(side, im, price, obstacles, rr_min)
        if not p:
            continue
        if p["sl_pct"] <= max_sl_pct:
            return p
        first = first or p
        if n >= 5:
            break
    if first:
        first.update(sl_wide=True, rr_ok=False)
    return first


def _build(side, im, price, obstacles, rr_min):
    long = side == "LONG"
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
    t1, t2 = entry + sg * risk, entry + sg * 2 * risk
    val = lambda x: s1 if x == 0 else ext(x)  # noqa: E731

    def struktur(prev, lv, gap, room):
        """Target Fibonacci setelah `prev`, digeser ke depan resistance/support bila berdekatan."""
        res = []
        for x, name in lv:
            v, star, shifted = val(x), False, False
            blk = [o for o in obs if (prev + sg * 0.3 * a - o) * sg < 0 and (v - o) * sg > 0 and abs(v - o) <= 0.5 * a]
            if blk:
                o = min(blk) if long else max(blk)
                v, star, shifted = o - sg * 0.1 * a, True, True
            elif any(abs(o - v) <= 0.3 * a for o in obs):
                star = True
            if (v - prev) * sg <= max(0.2 * a, gap * risk) or len(res) >= room:
                continue
            res.append({"v": r6(v), "fib": name.format("high" if long else "low") if x == 0 else name,
                        "rr": round(abs(v - entry) / risk, 2), "star": star, "shift": shifted})
            prev = v
        return res

    # syarat R:R tetap dinilai dari target struktur pertama setelah TP1 (aturan lama), bukan dari TP2 yang selalu 1:2
    lv = [(x, name) for x, name in TPS if (val(x) - t1) * sg > 0.3 * risk]
    gate = struktur(t1, lv[1:] if len(lv) > 3 else lv, 0.3, 3)
    if not gate:
        return None
    gate = gate[0]["rr"]
    tps = [{"v": r6(t1), "fib": "1:1", "rr": 1.0, "star": False, "shift": False},
           {"v": r6(t2), "fib": "2R", "rr": 2.0, "star": any(abs(o - t2) <= 0.3 * a for o in obs), "shift": False}] + struktur(t2, TPS, 0.5, 2)
    tps = [{"n": f"TP{i + 1}", **t} for i, t in enumerate(tps)]
    return {
        "method": "fib", "side": side, "entry": r6(entry), "sl": r6(sl), "zone_lo": r6(zlo), "zone_hi": r6(zhi),
        "invalidation": r6(inv), "alert": r6(zhi + 0.2 * a if long else zlo - 0.2 * a), "invalid": bool(invalid), "sl_wide": False,
        "tp1": tps[0]["v"], "tp2": tps[1]["v"], "tp3": tps[2]["v"] if len(tps) > 2 else None, "tp4": tps[3]["v"] if len(tps) > 3 else None,
        "tps": tps, "rr": 2.0, "rr1": 1.0, "rr2": tps[-1]["rr"], "rr_gate": gate, "rr_ok": bool(gate >= rr_min),
        "sl_pct": round(risk / entry * 100, 2), "atr_pct": round(a / price * 100, 2),
        "tp_from": "TP1 = 1:1, TP2 = 1:2, lalu swing high / Fibonacci 1,272 · 1,618 · 2,0 (⭐ = digeser/bertemu resistance)" if long else
                   "TP1 = 1:1, TP2 = 1:2, lalu swing low / Fibonacci 1,272 · 1,618 · 2,0 (⭐ = digeser/bertemu support)",
        "fib": {"start": r6(s0), "end": r6(s1), "t0": im["t0"], "t1": im["t1"], "bars": im["bars"],
                "levels": {k: r6(ret(float(k))) for k in ("0.5", "0.618", "0.705", "0.786")}},
    }


def ladder(pl: dict | None, rr_min: float = 2.0) -> dict | None:
    """Rencana lama (tp1/tp2 dari area) → TP1 = 1:1, TP2 = 1:2, lalu target area ≥ 0,5R lebih jauh atau kelipatan risiko (maks. 4 TP)."""
    if not pl or pl.get("tps"):
        return pl
    e, sl = pl["entry"], pl["sl"]
    risk = abs(e - sl)
    if not risk:
        return pl
    sg = 1 if pl.get("side") == "LONG" else -1
    tps, prev = [{"n": f"TP{m}", "v": r6(e + sg * m * risk), "fib": "1:1" if m == 1 else "2R", "rr": float(m), "star": False, "shift": False} for m in (1, 2)], e + sg * 2 * risk
    cand = [(v, "Area") for v in (pl.get("tp1"), pl.get("tp2")) if v] + [(e + sg * m * risk, f"{m}R") for m in (3, 4)]
    for v, name in sorted(cand, key=lambda t: sg * t[0]):
        if (v - prev) * sg >= 0.499 * risk and len(tps) < 4:
            tps.append({"n": f"TP{len(tps) + 1}", "v": r6(v), "fib": name, "rr": round(abs(v - e) / risk, 2), "star": False, "shift": False})
            prev = v
    out = dict(pl)
    out.update(tps=tps, tp1=tps[0]["v"], tp2=tps[1]["v"], tp3=tps[2]["v"] if len(tps) > 2 else None, tp4=tps[3]["v"] if len(tps) > 3 else None,
               rr=2.0, rr_gate=max(pl["rr"], pl.get("rr2") or 0), rr1=1.0, rr2=tps[-1]["rr"], rr_ok=bool(pl.get("rr_ok")))  # kelayakan tetap dari target area asli
    return out
