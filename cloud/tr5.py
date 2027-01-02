"""Analisa "Technical Research 5 Tahap" (menu Futures, metode ke-2) — diterjemahkan dari materi Technical Research Modul 1–5:

  1. Trend analysis   : timeframe besar (Mingguan + Harian) → market structure HH/HL, LH/LL, EH/EL (sideways),
                        trendline (min. 2 titik), indikator trend (Moving Average, Bollinger Bands, Supertrend) → bias LONG/SHORT.
  2. Area analysis    : support/demand & resistance/supply dari horizontal line/rectangle (cluster swing), trendline,
                        indikator dinamis (EMA 13 & 21 "money magnet", Bollinger, Supertrend), Pivot, Fibonacci 0,5–0,618.
                        Semakin banyak metode bertemu di satu area → confluence makin tinggi.
  3. Pattern analysis : continuation (bull/bear flag, pennant, ascending/descending triangle) &
                        reversal (head & shoulders / inverse, double/triple top & bottom, rising/falling wedge).
  4. Trigger analysis : candlestick (hammer, inverted hammer, bullish engulfing / hanging man, shooting star, bearish engulfing)
                        + indikator osilator (RSI, Stochastic, MACD) + volume (volume bar, OBV) di timeframe kecil (1 jam / 15 menit).
  5. Entry/exit       : long di support, short di resistance; stop loss di balik swing low/high dengan jarak ≥ ATR% (anti stop hunt);
                        target di area berlawanan; risk:reward minimal 1:2 (ideal 1:3), risiko 1% per trade.

Ambang angka (toleransi ATR, panjang indikator, RSI 30/70, dsb.) adalah penerapan baku dan bisa disesuaikan.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from sop import atr, r6, structure, swings


# ---------------------------------------------------------------- indikator
def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def bollinger(c, n=20, k=2.0):
    m, sd = c.rolling(n).mean(), c.rolling(n).std()
    return m, m + k * sd, m - k * sd


def supertrend(df, n=10, mult=3.0):
    """Supertrend baku (ATR 10, pengali 3). Hasil: (arah +1 hijau / −1 merah, garis)."""
    h, lo, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    a = atr(df, n).to_numpy()
    hl2 = (h + lo) / 2
    ub, lb = hl2 + mult * a, hl2 - mult * a
    fu, fl = ub.copy(), lb.copy()
    d, line = np.ones(len(c)), np.full(len(c), np.nan)
    for i in range(1, len(c)):
        if np.isnan(a[i]):
            continue
        fu[i] = ub[i] if (ub[i] < fu[i - 1] or c[i - 1] > fu[i - 1] or np.isnan(fu[i - 1])) else fu[i - 1]
        fl[i] = lb[i] if (lb[i] > fl[i - 1] or c[i - 1] < fl[i - 1] or np.isnan(fl[i - 1])) else fl[i - 1]
        d[i] = 1 if c[i] > fu[i - 1] else -1 if c[i] < fl[i - 1] else d[i - 1]
        line[i] = fl[i] if d[i] > 0 else fu[i]
    return d, line


def rsi(c, n=14):
    dlt = c.diff()
    up, dn = dlt.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(), (-dlt.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def stoch(df, n=14, sk=3, sd=3):
    lo, hi = df["low"].rolling(n).min(), df["high"].rolling(n).max()
    k = (100 * (df["close"] - lo) / (hi - lo).replace(0, np.nan)).rolling(sk).mean()
    return k, k.rolling(sd).mean()


def macd(c):
    m = ema(c, 12) - ema(c, 26)
    s = ema(m, 9)
    return m, s, m - s


def obv(df):
    return (np.sign(df["close"].diff().fillna(0)) * df["volume"]).cumsum()


def weekly_from(d1):
    w = d1.resample("W-MON", label="left", closed="left").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return w.dropna(subset=["close"])


def _line(p1, p2, x):
    (x1, y1), (x2, y2) = p1, p2
    return y1 + (y2 - y1) * (x - x1) / (x2 - x1) if x2 != x1 else y2


# ---------------------------------------------------------------- 1. trend
def trend_step(dw, d1):
    stw, std = structure(dw) if dw is not None and len(dw) >= 60 else None, structure(d1)
    votes, items = 0, []

    def add(name, v, w, detail):
        nonlocal votes
        votes += v * w
        items.append({"name": name, "vote": v, "w": w, "detail": detail})

    for lab, st, w in (("Struktur mingguan", stw, 2), ("Struktur harian", std, 2)):
        if st:
            v = 1 if st["trend"] == "bullish" else -1 if st["trend"] == "bearish" else 0
            add(lab, v, w, f"{'/'.join(st['labels'])} → {st['trend']}" + (f"; {st['event']}" if st.get("event") else ""))
    tl = None
    if std:
        sw, n, c = std["swings"], len(d1), float(d1["close"].iloc[-1])
        ls, hs = [s for s in sw if s[1] == "L"], [s for s in sw if s[1] == "H"]
        if len(ls) >= 2 and ls[-1][2] > ls[-2][2]:
            y = _line((ls[-2][0], ls[-2][2]), (ls[-1][0], ls[-1][2]), n - 1)
            tl = {"kind": "uptrend", "value": float(y), "ok": bool(c >= y)}
            add("Trendline", 1 if c >= y else -1, 1, f"Uptrend trendline (2 higher low) di {r6(y)} — harga {'di atas (support)' if c >= y else 'menembus ke bawah (waspada reversal)'}")
        elif len(hs) >= 2 and hs[-1][2] < hs[-2][2]:
            y = _line((hs[-2][0], hs[-2][2]), (hs[-1][0], hs[-1][2]), n - 1)
            tl = {"kind": "downtrend", "value": float(y), "ok": bool(c <= y)}
            add("Trendline", -1 if c <= y else 1, 1, f"Downtrend trendline (2 lower high) di {r6(y)} — harga {'di bawah (resistance)' if c <= y else 'menembus ke atas (waspada reversal)'}")
    c = d1["close"]
    ma = ema(c, 50).iloc[-1]
    add("Moving average (EMA 50 harian)", 1 if c.iloc[-1] > ma else -1, 1, f"Harga {'di atas' if c.iloc[-1] > ma else 'di bawah'} EMA 50 ({r6(ma)})")
    mid, up, dn = (x.iloc[-1] for x in bollinger(c))
    add("Bollinger Bands (harian)", 1 if c.iloc[-1] > mid else -1, 1, f"Harga {'di atas' if c.iloc[-1] > mid else 'di bawah'} garis tengah ({r6(mid)}); band {r6(dn)}–{r6(up)}")
    sd, sl = supertrend(d1)
    add("Supertrend (harian)", int(sd[-1]), 1, f"Area {'hijau (bullish)' if sd[-1] > 0 else 'merah (bearish)'}, garis {r6(sl[-1])}")
    tot = sum(i["w"] for i in items) or 1
    struct_d = std["trend"] if std else "sideways"
    if votes >= 3 and struct_d != "bearish":
        bias = "LONG"
    elif votes <= -3 and struct_d != "bullish":
        bias = "SHORT"
    else:
        bias = "NETRAL"
    conf = abs(votes) / tot
    return {"bias": bias, "votes": votes, "max": tot, "confluence": "tinggi" if conf >= 0.7 else "sedang" if conf >= 0.45 else "rendah",
            "items": items, "trendline": {k: (r6(v) if isinstance(v, float) else v) for k, v in tl.items()} if tl else None,
            "weekly": stw["trend"] if stw else None, "daily": struct_d, "ok": bias != "NETRAL"}


# ---------------------------------------------------------------- 2. area
def _clusters(vals, tol):
    vals, out, grp = sorted(vals), [], []
    for v in vals:
        if grp and v - grp[0] > tol:  # lebar satu area dibatasi (tidak menyambung berantai)
            out.append(grp)
            grp = []
        grp.append(v)
    if grp:
        out.append(grp)
    return out


def area_step(bias, d1, d4, price, trend):
    a4 = float(atr(d4).iloc[-1])
    tol = 0.6 * a4
    lv = []  # (nama, lo, hi)
    for df, tf in ((d4, "4J"), (d1, "H")):
        sw = swings(df.tail(200), 2)
        for kind in ("H", "L"):
            for g in _clusters([p for _, t, p in sw if t == kind], 0.6 * a4):
                lv.append((f"Horizontal {tf} ({len(g)}× sentuh)" if len(g) > 1 else f"Swing {'high' if kind == 'H' else 'low'} {tf}", min(g), max(g)))
    if trend.get("trendline"):
        y = trend["trendline"]["value"]
        lv.append((f"Trendline {trend['trendline']['kind']} (H)", y, y))
    c4 = d4["close"]
    e13, e21 = ema(c4, 13).iloc[-1], ema(c4, 21).iloc[-1]
    lv.append(("EMA 13/21 'money magnet' (4J)", min(e13, e21), max(e13, e21)))
    mid, up, dn = (x.iloc[-1] for x in bollinger(c4))
    lv += [("Bollinger bawah (4J)", dn, dn), ("Bollinger atas (4J)", up, up)]
    _, stl = supertrend(d4)
    if stl[-1] == stl[-1]:
        lv.append(("Supertrend (4J)", stl[-1], stl[-1]))
    for df, tf in ((d1, "harian"), (weekly_from(d1), "mingguan")):
        if len(df) >= 2:
            ph, pl_, pc = (float(df[k].iloc[-2]) for k in ("high", "low", "close"))
            p = (ph + pl_ + pc) / 3
            lv += [(f"Pivot {tf} P", p, p), (f"Pivot {tf} S1", 2 * p - ph, 2 * p - ph), (f"Pivot {tf} R1", 2 * p - pl_, 2 * p - pl_)]
    st4 = structure(d4)
    fib = None
    if st4:
        hs, ls = [s for s in st4["swings"] if s[1] == "H"], [s for s in st4["swings"] if s[1] == "L"]
        if bias == "LONG" and hs and ls:
            h = hs[-1]
            lo_c = [s for s in ls if s[0] < h[0]]
            if lo_c and h[2] > lo_c[-1][2]:
                rng = h[2] - lo_c[-1][2]
                fib = {"from": lo_c[-1][2], "to": h[2], "lo": h[2] - 0.618 * rng, "hi": h[2] - 0.5 * rng}
        elif bias == "SHORT" and hs and ls:
            lo = ls[-1]
            hi_c = [s for s in hs if s[0] < lo[0]]
            if hi_c and hi_c[-1][2] > lo[2]:
                rng = hi_c[-1][2] - lo[2]
                fib = {"from": hi_c[-1][2], "to": lo[2], "lo": lo[2] + 0.5 * rng, "hi": lo[2] + 0.618 * rng}
        if fib:
            lv.append(("Fibonacci 0,5–0,618 (4J)", fib["lo"], fib["hi"]))
    lv = [(n, float(lo), float(hi)) for n, lo, hi in lv if lo == lo and hi == hi and lo > 0]

    def fam(name):  # 5 jenis area analysis (modul 2)
        return "Horizontal" if name.startswith(("Horizontal", "Swing")) else "Trendline" if name.startswith("Trendline") \
            else "Pivot" if name.startswith("Pivot") else "Fibonacci" if name.startswith("Fibonacci") else "Indikator"

    def zones(below):
        cand = [x for x in lv if (x[2] < price - 0.1 * a4 if below else x[1] > price + 0.1 * a4)]
        cand.sort(key=lambda x: (x[1] + x[2]) / 2, reverse=below)
        out = []
        for x in cand:
            mid = (x[1] + x[2]) / 2
            for z in out:
                if abs(mid - z["anchor"]) <= tol:
                    z["lo"], z["hi"] = max(min(z["lo"], x[1]), z["anchor"] - tol), min(max(z["hi"], x[2]), z["anchor"] + tol)
                    z["by"].append(x[0])
                    break
            else:
                out.append({"anchor": mid, "lo": max(x[1], mid - tol), "hi": min(x[2], mid + tol), "by": [x[0]]})
        for z in out:
            z["fam"] = sorted({fam(b) for b in z["by"]})
            z["n"] = len(z["fam"])
            z["dist"] = round(((z["hi"] if below else z["lo"]) / price - 1) * 100, 2)
        return out

    sup, res = zones(True), zones(False)
    near_sup = [z for z in sup[:4]]
    near_res = [z for z in res[:4]]
    pick = lambda zs: next((z for z in zs[:4] if z["n"] >= 2), zs[0] if zs else None)  # noqa: E731  area kuat terdekat
    # harga di dalam area?
    inside = [x for x in lv if x[1] - 0.25 * a4 <= price <= x[2] + 0.25 * a4]
    if bias == "LONG":
        z = pick(near_sup)
        at = bool(z) and price <= z["hi"] + 0.3 * a4
        zi = {"lo": max(min(x[1] for x in inside), price - tol), "hi": min(max(x[2] for x in inside), price + tol), "by": [x[0] for x in inside],
              "fam": sorted({fam(x[0]) for x in inside}), "dist": 0.0} if inside else None
        if zi and not at and len(zi["fam"]) >= 2:  # harga sedang berada di area kuat (≥ 2 jenis metode)
            z, at = zi | {"n": len(zi["fam"])}, True
    elif bias == "SHORT":
        z = pick(near_res)
        at = bool(z) and price >= z["lo"] - 0.3 * a4
        zi = {"lo": max(min(x[1] for x in inside), price - tol), "hi": min(max(x[2] for x in inside), price + tol), "by": [x[0] for x in inside],
              "fam": sorted({fam(x[0]) for x in inside}), "dist": 0.0} if inside else None
        if zi and not at and len(zi["fam"]) >= 2:  # harga sedang berada di area kuat (≥ 2 jenis metode)
            z, at = zi | {"n": len(zi["fam"])}, True
    else:
        z, at = None, False
    fz = lambda zz: {"lo": r6(zz["lo"]), "hi": r6(zz["hi"]), "by": sorted(set(zz["by"])), "fam": zz["fam"], "n": zz["n"], "dist": zz["dist"]}  # noqa: E731
    return {"zone": fz(z) if z else None, "at": at, "atr4": a4, "atr4_pct": round(a4 / price * 100, 2),
            "supports": [fz(x) for x in near_sup], "resistances": [fz(x) for x in near_res],
            "fib": {k: r6(v) for k, v in fib.items()} if fib else None, "ema13": r6(e13), "ema21": r6(e21),
            "ok": bool(z) and z["n"] >= 2, "tf": "4J + harian", "_sup": sup, "_res": res}


# ---------------------------------------------------------------- 3. pattern
def _fit(pts):
    if len(pts) < 2:
        return None
    x, y = np.array([p[0] for p in pts], float), np.array([p[1] for p in pts], float)
    return np.polyfit(x, y, 1)


def patterns(df, tf):
    """Deteksi pola dari swing point (k=2) 120 candle terakhir. Hasil: daftar pola yang masih relevan."""
    d = df.tail(120)
    if len(d) < 60:
        return []
    a = float(atr(d).iloc[-1])
    C = d["close"].to_numpy()
    n, c = len(C), float(C[-1])
    sw = swings(d, 2)
    hs, ls = [(i, p) for i, t, p in sw if t == "H"], [(i, p) for i, t, p in sw if t == "L"]
    out = []

    def add(name, kind, direction, status, detail):
        out.append({"name": name, "kind": kind, "dir": direction, "tf": tf, "status": status, "detail": detail})

    eq = 0.6 * a
    # double / triple bottom & top
    if len(ls) >= 2 and abs(ls[-1][1] - ls[-2][1]) <= eq and ls[-1][0] - ls[-2][0] >= 5:
        mids = [p for i, p in hs if ls[-2][0] < i < ls[-1][0]]
        neck = max(mids) if mids else None
        if neck and neck - ls[-1][1] > 1.5 * a:
            tri = len(ls) >= 3 and abs(ls[-3][1] - ls[-1][1]) <= eq
            add("Triple bottom" if tri else "Double bottom", "reversal", "bullish", "breakout neckline" if c > neck else "terbentuk, tunggu tembus neckline",
                f"Dua{'/tiga' if tri else ''} low sejajar di ±{r6(ls[-1][1])}; neckline {r6(neck)}. Bearish → bullish bila neckline ditembus.")
    if len(hs) >= 2 and abs(hs[-1][1] - hs[-2][1]) <= eq and hs[-1][0] - hs[-2][0] >= 5:
        mids = [p for i, p in ls if hs[-2][0] < i < hs[-1][0]]
        neck = min(mids) if mids else None
        if neck and hs[-1][1] - neck > 1.5 * a:
            tri = len(hs) >= 3 and abs(hs[-3][1] - hs[-1][1]) <= eq
            add("Triple top" if tri else "Double top", "reversal", "bearish", "breakdown neckline" if c < neck else "terbentuk, tunggu tembus neckline",
                f"Dua{'/tiga' if tri else ''} high sejajar di ±{r6(hs[-1][1])}; neckline {r6(neck)}. Bullish → bearish bila neckline jebol.")
    # head & shoulders / inverse
    if len(hs) >= 3:
        l, h, r = hs[-3], hs[-2], hs[-1]
        if h[1] > l[1] + 0.5 * a and h[1] > r[1] + 0.5 * a and abs(l[1] - r[1]) <= 1.2 * a:
            nl = [p for i, p in ls if l[0] < i < r[0]]
            if nl:
                neck = min(nl)
                add("Head and shoulders", "reversal", "bearish", "neckline tertembus" if c < neck else "terbentuk, tunggu tembus neckline",
                    f"Bahu kiri {r6(l[1])}, kepala {r6(h[1])}, bahu kanan {r6(r[1])}; neckline ±{r6(neck)}. Gagal membuat high baru → potensi turun.")
    if len(ls) >= 3:
        l, h, r = ls[-3], ls[-2], ls[-1]
        if h[1] < l[1] - 0.5 * a and h[1] < r[1] - 0.5 * a and abs(l[1] - r[1]) <= 1.2 * a:
            nl = [p for i, p in hs if l[0] < i < r[0]]
            if nl:
                neck = max(nl)
                add("Inverse head and shoulders", "reversal", "bullish", "neckline tertembus" if c > neck else "terbentuk, tunggu tembus neckline",
                    f"Bahu {r6(l[1])} & {r6(r[1])}, kepala {r6(h[1])}; neckline ±{r6(neck)}. Tembus neckline → potensi naik eksplosif.")
    # segitiga & wedge (3 swing terakhir)
    H3, L3 = hs[-3:], ls[-3:]
    if len(H3) >= 2 and len(L3) >= 2 and min(H3[0][0], L3[0][0]) > n - 70:
        fh, fl = _fit(H3), _fit(L3)
        sh, sl_ = fh[0] / a, fl[0] / a  # kemiringan per candle dalam satuan ATR
        top, bot = np.polyval(fh, n - 1), np.polyval(fl, n - 1)
        if top > bot:
            if abs(sh) < 0.02 and sl_ > 0.02:
                add("Ascending triangle", "continuation", "bullish", "breakout" if c > top else "konsolidasi",
                    f"Atap datar ±{r6(top)}, low makin tinggi ({len(L3)} sentuhan). Biasanya pecah ke atas setelah impuls bullish.")
            elif abs(sl_) < 0.02 and sh < -0.02:
                add("Descending triangle", "continuation", "bearish", "breakdown" if c < bot else "konsolidasi",
                    f"Lantai datar ±{r6(bot)}, high makin rendah ({len(H3)} sentuhan). Biasanya pecah ke bawah setelah impuls bearish.")
            elif sh > 0.02 and sl_ > 0.02 and sl_ > sh:
                add("Rising wedge", "reversal", "bearish", "breakdown" if c < bot else "terbentuk",
                    f"Wedge naik menyempit ({r6(bot)}–{r6(top)}). Pola pembalikan: biasanya jebol ke bawah.")
            elif sh < -0.02 and sl_ < -0.02 and sh < sl_:
                add("Falling wedge", "reversal", "bullish", "breakout" if c > top else "terbentuk",
                    f"Wedge turun menyempit ({r6(bot)}–{r6(top)}). Pola pembalikan: biasanya pecah ke atas.")
    # flag / pennant: tiang (impuls) lalu konsolidasi 6–20 candle
    for m in (8, 12, 16, 20):
        if n < m + 25:
            continue
        cons = d.iloc[-m:]
        pole = d.iloc[-m - 15:-m]
        p_move = float(pole["close"].iloc[-1] - pole["close"].iloc[0])
        rng = float(cons["high"].max() - cons["low"].min())
        if abs(p_move) < 4 * a or rng > 0.5 * abs(p_move):
            continue
        x = np.arange(m)
        sh = np.polyfit(x, cons["high"].to_numpy(), 1)[0] / a
        sl_ = np.polyfit(x, cons["low"].to_numpy(), 1)[0] / a
        up = p_move > 0
        if (sh < -0.01 and sl_ < -0.01) if up else (sh > 0.01 and sl_ > 0.01):
            name = "Bull flag" if up else "Bear flag"
        elif sh < 0 < sl_:
            name = "Bullish pennant" if up else "Bearish pennant"
        else:
            continue
        add(name, "continuation", "bullish" if up else "bearish", "konsolidasi",
            f"Tiang {p_move / pole['close'].iloc[0] * 100:+.1f}% lalu konsolidasi {m} candle. Estimasi target breakout ≈ panjang tiang.")
        break
    return out


# ---------------------------------------------------------------- 4. trigger
def trigger_step(bias, df, tf):
    if df is None or len(df) < 40 or bias == "NETRAL":
        return []
    O, H, L, C, V = (df[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
    n, out = len(C), []
    vma = pd.Series(V).rolling(20).mean().to_numpy()
    prior_dn = C[-6] > C[-2] if n > 6 else False  # turun sebelum candle sinyal
    prior_up = C[-6] < C[-2] if n > 6 else False
    for j in (n - 1, n - 2):
        rng, body = H[j] - L[j], abs(C[j] - O[j])
        if rng <= 0:
            continue
        lw, uw = min(O[j], C[j]) - L[j], H[j] - max(O[j], C[j])
        ago, vol = n - 1 - j, (V[j] / vma[j - 1]) if vma[j - 1] == vma[j - 1] and vma[j - 1] else None
        vtxt = f", volume {vol:.1f}× rata-rata" if vol else ""
        if bias == "LONG":
            if lw >= 2 * body and uw <= 0.3 * rng and prior_dn:
                out.append({"name": "Hammer", "src": "candlestick", "tf": tf, "ago": ago, "detail": "Wick bawah panjang setelah penurunan → pembeli masuk (bullish reversal)."})
            if uw >= 2 * body and lw <= 0.3 * rng and prior_dn:
                out.append({"name": "Inverted hammer", "src": "candlestick", "tf": tf, "ago": ago, "detail": "Palu terbalik di dasar penurunan → potensi bullish reversal."})
            if C[j] > O[j] and C[j - 1] < O[j - 1] and C[j] >= O[j - 1] and O[j] <= C[j - 1] and body >= 0.5 * rng:
                out.append({"name": "Bullish engulfing", "src": "candlestick", "tf": tf, "ago": ago, "detail": "Candle hijau penuh menelan candle merah sebelumnya" + vtxt + "."})
        else:
            if lw >= 2 * body and uw <= 0.3 * rng and prior_up and C[j] < O[j]:
                out.append({"name": "Hanging man", "src": "candlestick", "tf": tf, "ago": ago, "detail": "Palu merah di puncak kenaikan → potensi bearish reversal."})
            if uw >= 2 * body and lw <= 0.3 * rng and prior_up:
                out.append({"name": "Shooting star", "src": "candlestick", "tf": tf, "ago": ago, "detail": "Wick atas panjang setelah kenaikan → penjual menolak harga (bearish reversal)."})
            if C[j] < O[j] and C[j - 1] > O[j - 1] and C[j] <= O[j - 1] and O[j] >= C[j - 1] and body >= 0.5 * rng:
                out.append({"name": "Bearish engulfing", "src": "candlestick", "tf": tf, "ago": ago, "detail": "Candle merah penuh menelan candle hijau sebelumnya" + vtxt + "."})
    c = df["close"]
    r = rsi(c)
    k, dd = stoch(df)
    _, _, hist = macd(c)
    rv, rp = float(r.iloc[-1]), float(r.iloc[-4:-1].min() if bias == "LONG" else r.iloc[-4:-1].max())
    if bias == "LONG":
        if rp < 30 and rv > rp:
            out.append({"name": f"RSI keluar dari oversold ({rv:.0f})", "src": "osilator", "tf": tf, "ago": 0, "detail": "RSI sempat < 30 lalu naik → jenuh jual mulai berbalik."})
        if k.iloc[-2] < dd.iloc[-2] and k.iloc[-1] > dd.iloc[-1] and min(k.iloc[-3:]) < 20:
            out.append({"name": "Stochastic cross naik dari oversold", "src": "osilator", "tf": tf, "ago": 0, "detail": "%K memotong %D ke atas di bawah 20."})
        if hist.iloc[-2] < 0 <= hist.iloc[-1]:
            out.append({"name": "MACD cross bullish", "src": "osilator", "tf": tf, "ago": 0, "detail": "Histogram MACD berbalik positif."})
    else:
        if rp > 70 and rv < rp:
            out.append({"name": f"RSI keluar dari overbought ({rv:.0f})", "src": "osilator", "tf": tf, "ago": 0, "detail": "RSI sempat > 70 lalu turun → jenuh beli mulai berbalik."})
        if k.iloc[-2] > dd.iloc[-2] and k.iloc[-1] < dd.iloc[-1] and max(k.iloc[-3:]) > 80:
            out.append({"name": "Stochastic cross turun dari overbought", "src": "osilator", "tf": tf, "ago": 0, "detail": "%K memotong %D ke bawah di atas 80."})
        if hist.iloc[-2] > 0 >= hist.iloc[-1]:
            out.append({"name": "MACD cross bearish", "src": "osilator", "tf": tf, "ago": 0, "detail": "Histogram MACD berbalik negatif."})
    ob = obv(df)
    slope = float(ob.iloc[-1] - ob.iloc[-10])
    if (slope > 0) == (bias == "LONG") and vma[-2] == vma[-2] and V[-1] > 1.5 * vma[-2]:
        out.append({"name": "Volume & OBV mendukung", "src": "volume", "tf": tf, "ago": 0, "detail": f"Volume {V[-1] / vma[-2]:.1f}× rata-rata dan OBV searah → partisipasi pasar kuat."})
    return out


# ---------------------------------------------------------------- 5. entry/exit + ringkasan
def analyze(sym: str, price: float, d1, d4, h1, m15=None, dw=None, cfg=None) -> dict | None:
    cfg = cfg or {}
    if d1 is None or d4 is None or len(d1) < 60 or len(d4) < 60:
        return None
    if dw is None or len(dw) < 60:
        dw = weekly_from(d1)
    t = trend_step(dw, d1)
    bias = t["bias"]
    ar = area_step(bias, d1, d4, price, t)
    pats = patterns(d4, "4J") + patterns(d1, "H")
    want = "bullish" if bias == "LONG" else "bearish" if bias == "SHORT" else None
    p_ok = [p for p in pats if p["dir"] == want]
    p_bad = [p for p in pats if want and p["dir"] != want]
    trig = (trigger_step(bias, m15, "15M") if m15 is not None else []) + trigger_step(bias, h1, "1J") + trigger_step(bias, d4, "4J")
    t_candle = [x for x in trig if x["src"] == "candlestick"]
    t_ok = bool(t_candle) or sum(1 for x in trig if x["src"] != "candlestick") >= 2
    # rencana entry/exit
    plan, z, a4 = None, ar["zone"], ar["atr4"]
    rr_min = float(cfg.get("rr_min", 2))
    if z and bias != "NETRAL":
        st4 = structure(d4)
        if bias == "LONG":
            entry = min(price, z["hi"])
            swl = max([p for _, k, p in (st4["swings"] if st4 else []) if k == "L" and p < z["hi"]] or [z["lo"]])
            swl = max(swl, z["lo"] - 1.5 * a4)  # swing low terdekat di bawah/di dalam area
            sl = min(swl, z["lo"]) - 0.2 * a4
            sl = min(sl, entry * (1 - ar["atr4_pct"] / 100))  # jarak minimal = ATR% (anti stop hunt)
            tg = [x["lo"] for x in ar["_res"] if x["lo"] > entry + 0.5 * (entry - sl)]
            risk = entry - sl
        else:
            entry = max(price, z["lo"])
            swh = min([p for _, k, p in (st4["swings"] if st4 else []) if k == "H" and p > z["lo"]] or [z["hi"]])
            swh = min(swh, z["hi"] + 1.5 * a4)
            sl = max(swh, z["hi"]) + 0.2 * a4
            sl = max(sl, entry * (1 + ar["atr4_pct"] / 100))
            tg = [x["hi"] for x in ar["_sup"] if x["hi"] < entry - 0.5 * (sl - entry)]
            risk = sl - entry
        if risk > 0:
            tp1 = tg[0] if tg else (entry + 2 * risk if bias == "LONG" else entry - 2 * risk)
            tp2 = tg[1] if len(tg) > 1 else (entry + 3 * risk if bias == "LONG" else entry - 3 * risk)
            rr1, rr2 = abs(tp1 - entry) / risk, abs(tp2 - entry) / risk
            plan = {"side": bias, "entry": r6(entry), "sl": r6(sl), "tp1": r6(tp1), "tp2": r6(tp2), "rr": round(rr1, 2), "rr2": round(rr2, 2),
                    "sl_pct": round(risk / entry * 100, 2), "atr_pct": ar["atr4_pct"], "tp_src": "area berlawanan" if tg else "kelipatan risiko",
                    "rr_ok": max(rr1, rr2) >= rr_min, "risk_pct": cfg.get("risk_pct", 1)}
            try:  # TP1 = 1:1, target area menjadi TP2/TP3
                import fib
                plan = fib.ladder(plan, rr_min)
            except Exception:  # noqa: BLE001
                pass
    # Fibonacci (rencana utama bila impuls 4J valid): entry 0,618–0,705, SL di balik titik awal impuls, TP extension.
    # Area tahap 2 yang bertemu zona Fibonacci dihitung sebagai confluence; target digeser ke depan area berlawanan.
    fp = None
    if bias != "NETRAL":
        try:
            import fib
            obs = [x["lo"] for x in ar["_res"] if x["n"] >= 2] if bias == "LONG" else [x["hi"] for x in ar["_sup"] if x["n"] >= 2]
            fp = fib.fib_plan(bias, d4, price, obs, rr_min, float(cfg.get("max_sl_pct", 15)))
        except Exception:  # noqa: BLE001
            fp = None
    if fp:
        lo, hi = fp["zone_lo"], fp["zone_hi"]
        near = [x for x in (ar["_sup"] if bias == "LONG" else ar["_res"]) if x["lo"] - 0.3 * a4 <= hi and x["hi"] + 0.3 * a4 >= lo]
        fam = sorted({"Fibonacci", *[f for x in near for f in x["fam"]]})
        by = ["Fibonacci 0,618–0,705 (4J)"] + sorted({b for x in near for b in x["by"]})
        dist = 0.0 if lo <= price <= hi else round(((hi if bias == "LONG" else lo) / price - 1) * 100, 2)
        z = {"lo": lo, "hi": hi, "by": by, "fam": fam, "n": len(fam), "dist": dist}
        at = (fp["invalidation"] <= price <= hi + 0.25 * a4) if bias == "LONG" else (lo - 0.25 * a4 <= price <= fp["invalidation"])
        ar.update(zone=z, at=bool(at), ok=True, fib=None)
        plan = {**fp, "tp_src": fp["tp_from"], "rr2": fp["tps"][-1]["rr"]}
    # status & skor
    rr_ok = bool(plan and plan["rr_ok"])
    if bias == "NETRAL":
        status, why = "HINDARI", "Trend tidak jelas / sideways di timeframe besar — modul 1: tentukan bias dulu, jangan memaksa posisi."
    elif plan and plan.get("sl_pct", 0) > float(cfg.get("max_sl_pct", 15)):
        status, why = "HINDARI", f"Jarak stop loss {plan['sl_pct']:g}% terlalu lebar (maks. {float(cfg.get('max_sl_pct', 15)):g}%) — impuls/area terlalu besar, tunggu struktur baru yang lebih rapat."
    elif plan and plan.get("invalid"):
        status, why = "HINDARI", f"Harga menembus Fibonacci 0,786 ({plan['invalidation']:g}) — setup Fibonacci batal, tunggu impuls baru."
    elif not z or z["n"] < (1 if plan and plan.get("method") == "fib" else 2):
        status, why = "HINDARI", "Belum ada area support/resistance yang kuat (minimal 2 jenis metode area bertemu) di arah bias."
    elif not rr_ok:
        status, why = "HINDARI", f"Target struktur pertama hanya 1:{plan.get('rr_gate', plan['rr']):g} (minimal 1:{rr_min:g}) — modul 5: lewati setup ini." if plan else "Rencana belum bisa dihitung."
    elif not ar["at"]:
        status, why = "TUNGGU AREA", f"Bias {bias} sudah jelas, tetapi harga belum masuk area {'support' if bias == 'LONG' else 'resistance'} ({z['dist']:+.2f}%)."
    elif not t_ok:
        status, why = "TUNGGU TRIGGER", "Harga sudah di area — tunggu candlestick/indikator pemicu di 15M–4J sebelum masuk."
    else:
        status, why = "SIAP ENTRY", "Trend, area, dan trigger sejalan — eksekusi sesuai rencana & ukuran posisi."
    score = (30 * min(abs(t["votes"]) / max(t["max"], 1) / 0.8, 1) if bias != "NETRAL" else 0) \
        + (min(z["n"], 4) / 4 * 25 if z else 0) + (15 if p_ok else 0) - (5 if p_bad else 0) \
        + (15 if t_ok else 5 if trig else 0) + (15 if plan and plan.get("rr_gate", plan["rr"]) >= 3 else 10 if rr_ok else 0)
    return {"symbol": sym, "price": r6(price), "bias": bias, "status": status, "why": why, "score": int(max(0, min(100, round(score)))),
            "trend": t, "area": {k: v for k, v in ar.items() if not k.startswith("_")}, "patterns": pats, "pattern_ok": bool(p_ok),
            "pattern_conflict": bool(p_bad), "triggers": trig, "trigger_ok": t_ok, "plan": plan}


def event_text(r: dict) -> str:
    p = r["plan"]
    tr = "; ".join(x["name"] + f" ({x['tf']})" for x in r["triggers"][:2])
    return (f"🎯 {r['symbol']} SIAP ENTRY {r['bias']} · Technical Research 5 tahap\n"
            f"Trend {r['trend']['confluence']} · area {r['area']['zone']['lo']:g}–{r['area']['zone']['hi']:g} ({r['area']['zone']['n']} metode) · trigger: {tr}\n"
            f"Entry ±{p['entry']:g} · SL {p['sl']:g} ({p['sl_pct']}%) · TP1 {p['tp1']:g} · TP2 {p['tp2']:g}"
            + (f" · TP3 {p['tp3']:g}" if p.get("tp3") else "") + f" · R:R 1:{p['rr']}" + (" (Fibonacci)" if p.get("method") == "fib" else "")
            + "".join(f"\n{q['text']}" for q in (r.get("sup"), r.get("bk"), r.get("mt"), r.get("nw")) if q))
