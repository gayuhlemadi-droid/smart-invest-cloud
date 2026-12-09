"""Price action: swing, support/resistance, struktur pasar, breakout, divergence, pola candle.

Swing point memakai fractal dengan `w` bar di kiri dan kanan, sehingga baru terkonfirmasi
`w` bar kemudian. Fungsi di sini hanya mengembalikan swing yang SUDAH terkonfirmasi pada bar terakhir.
"""
import numpy as np
import pandas as pd


def swings(df: pd.DataFrame, w: int = 3) -> tuple[list[tuple[pd.Timestamp, float]], list[tuple[pd.Timestamp, float]]]:
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    highs, lows = [], []
    last_h = last_l = -10**9
    for i in range(w, len(df) - w):
        # Puncak/lembah datar (beberapa bar bernilai sama) dihitung satu swing saja
        if h[i] == max(h[i - w : i + w + 1]) and i - last_h > w:
            highs.append((df.index[i], float(h[i])))
            last_h = i
        if l[i] == min(l[i - w : i + w + 1]) and i - last_l > w:
            lows.append((df.index[i], float(l[i])))
            last_l = i
    return highs, lows


def support_resistance(df: pd.DataFrame, atr_val: float, lookback: int = 200, w: int = 3) -> dict:
    d = df.tail(lookback)
    highs, lows = swings(d, w)
    price = float(d["close"].iloc[-1])
    tol = max(atr_val * 0.5, price * 0.002)
    levels: list[dict] = []
    for _, p in highs + lows:
        for lv in levels:
            if abs(lv["price"] - p) <= tol:
                lv["price"] = (lv["price"] * lv["touches"] + p) / (lv["touches"] + 1)
                lv["touches"] += 1
                break
        else:
            levels.append({"price": p, "touches": 1})
    sup = sorted([lv for lv in levels if lv["price"] < price], key=lambda x: -x["price"])[:3]
    res = sorted([lv for lv in levels if lv["price"] > price], key=lambda x: x["price"])[:3]
    return {"support": [{"price": round(x["price"], 8), "touches": x["touches"]} for x in sup],
            "resistance": [{"price": round(x["price"], 8), "touches": x["touches"]} for x in res]}


def market_structure(df: pd.DataFrame, w: int = 3) -> dict:
    highs, lows = swings(df.tail(250), w)
    out = {"trend": "tidak jelas", "pattern": [], "mss": None, "last_swing_high": None, "last_swing_low": None}
    if len(highs) < 2 or len(lows) < 2:
        return out
    (_, h1), (_, h2) = highs[-2], highs[-1]
    (_, l1), (_, l2) = lows[-2], lows[-1]
    out["last_swing_high"], out["last_swing_low"] = h2, l2
    out["pattern"] = ["Higher High" if h2 > h1 else "Lower High", "Higher Low" if l2 > l1 else "Lower Low"]
    if h2 > h1 and l2 > l1:
        out["trend"] = "naik"
    elif h2 < h1 and l2 < l1:
        out["trend"] = "turun"
    close = float(df["close"].iloc[-1])
    # Market Structure Shift: struktur turun tetapi harga menutup di atas swing high terakhir (dan sebaliknya)
    if out["trend"] == "turun" and close > h2:
        out["mss"] = "bullish"
    elif out["trend"] == "naik" and close < l2:
        out["mss"] = "bearish"
    return out


def divergence(df: pd.DataFrame, osc: pd.Series, w: int = 3, lookback: int = 60) -> str | None:
    d = df.tail(lookback)
    highs, lows = swings(d, w)
    if len(lows) >= 2:
        (t1, p1), (t2, p2) = lows[-2], lows[-1]
        if p2 < p1 and osc.get(t2, np.nan) > osc.get(t1, np.nan):
            return "bullish"
    if len(highs) >= 2:
        (t1, p1), (t2, p2) = highs[-2], highs[-1]
        if p2 > p1 and osc.get(t2, np.nan) < osc.get(t1, np.nan):
            return "bearish"
    return None


def breakout(df: pd.DataFrame, vol_ratio: pd.Series, n: int = 20) -> dict:
    hh = df["high"].shift(1).rolling(n).max()
    ll = df["low"].shift(1).rolling(n).min()
    c = df["close"]
    up = (c > hh) & (vol_ratio > 1.5)
    dn = (c < ll) & (vol_ratio > 1.5)
    # False breakout: dalam 3 bar terakhir sempat menembus high n-bar, tetapi kini kembali di bawahnya
    pierced = (df["high"] > hh).tail(4).iloc[:-1].any()
    level = float(hh.iloc[-1]) if pd.notna(hh.iloc[-1]) else None
    false_up = bool(pierced and level is not None and c.iloc[-1] < level and not up.iloc[-1])
    dist = (level - c.iloc[-1]) / c.iloc[-1] if level else None
    return {
        "breakout_up": bool(up.iloc[-1]),
        "breakdown": bool(dn.iloc[-1]),
        "false_breakout": false_up,
        "range_high": level,
        "range_low": float(ll.iloc[-1]) if pd.notna(ll.iloc[-1]) else None,
        "distance_to_high_pct": round(dist * 100, 2) if dist is not None else None,
    }


def liquidity_sweep(df: pd.DataFrame, w: int = 3) -> str | None:
    highs, lows = swings(df.iloc[:-1].tail(120), w)
    last = df.iloc[-1]
    if lows and last["low"] < lows[-1][1] < last["close"]:
        return "bullish (sapu likuiditas di bawah swing low lalu tutup di atasnya)"
    if highs and last["high"] > highs[-1][1] > last["close"]:
        return "bearish (sapu likuiditas di atas swing high lalu tutup di bawahnya)"
    return None


def fair_value_gaps(df: pd.DataFrame, lookback: int = 50) -> list[dict]:
    d = df.tail(lookback)
    out = []
    h, l = d["high"].to_numpy(), d["low"].to_numpy()
    for i in range(2, len(d)):
        if l[i] > h[i - 2]:
            lo, hi, kind = h[i - 2], l[i], "bullish"
        elif h[i] < l[i - 2]:
            lo, hi, kind = h[i], l[i - 2], "bearish"
        else:
            continue
        after = d.iloc[i + 1 :]
        filled = bool(((after["low"] <= lo) if kind == "bullish" else (after["high"] >= hi)).any())
        if not filled:
            out.append({"type": kind, "low": float(lo), "high": float(hi), "time": d.index[i - 1].isoformat()})
    return out[-3:]


def order_blocks(df: pd.DataFrame, atr_s: pd.Series, lookback: int = 80) -> list[dict]:
    """Heuristik: candle berlawanan terakhir sebelum gerakan impulsif > 2×ATR dalam 3 bar."""
    d = df.tail(lookback)
    a = atr_s.reindex(d.index)
    out = []
    for i in range(len(d) - 3):
        move = d["close"].iloc[i + 3] - d["close"].iloc[i]
        if pd.isna(a.iloc[i]) or abs(move) < 2 * a.iloc[i]:
            continue
        bar = d.iloc[i]
        if move > 0 and bar["close"] < bar["open"]:
            out.append({"type": "bullish", "low": float(bar["low"]), "high": float(bar["high"]), "time": d.index[i].isoformat()})
        elif move < 0 and bar["close"] > bar["open"]:
            out.append({"type": "bearish", "low": float(bar["low"]), "high": float(bar["high"]), "time": d.index[i].isoformat()})
    return out[-3:]


def candle_patterns(df: pd.DataFrame) -> list[str]:
    if len(df) < 3:
        return []
    p, c = df.iloc[-2], df.iloc[-1]
    body = abs(c["close"] - c["open"])
    rng = c["high"] - c["low"] or 1e-12
    upper = c["high"] - max(c["close"], c["open"])
    lower = min(c["close"], c["open"]) - c["low"]
    out = []
    if c["close"] > c["open"] and p["close"] < p["open"] and c["close"] >= p["open"] and c["open"] <= p["close"]:
        out.append("Bullish Engulfing")
    if c["close"] < c["open"] and p["close"] > p["open"] and c["close"] <= p["open"] and c["open"] >= p["close"]:
        out.append("Bearish Engulfing")
    if lower >= 2 * body and upper <= body and body / rng < 0.4:
        out.append("Hammer / Pin Bar bawah")
    if upper >= 2 * body and lower <= body and body / rng < 0.4:
        out.append("Shooting Star / Pin Bar atas")
    if body / rng < 0.1:
        out.append("Doji")
    return out
