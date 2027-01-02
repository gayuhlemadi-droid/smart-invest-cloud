"""SOP Screening kripto futures — diterjemahkan dari materi Technical Research (Modul 1–5, Deep Understanding)
dan SOP Liquidity Waves (Coinglass screening, funding, OI, struktur market, entry trigger, position sizing).

Alur (semua dihitung otomatis, hanya candle yang sudah tutup):
  1. Volume  : koin perpetual diurutkan menurut volume futures 24 jam (agregat lintas bursa, CoinGecko Derivatives).
  2. Funding : >+0,03% No New Long · <−0,02% Potential Long · −0,01..+0,01% Netral; skala risiko normal/elevated/overheated.
  3. OI      : perubahan OI 4 jam & 24 jam dibandingkan arah harga → 4 skenario (konsisten / divergence).
  4. Likuiditas: heatmap likuidasi Coinglass berbayar → diganti PERKIRAAN kluster likuiditas dari equal high/low (swing).
  5. Struktur: HH/HL/LH/LL, BOS, CHoCH di 4 jam (arah) + harian (konteks besar); zona demand/supply, fib 0,5–0,618.
  6. Trigger : 1 jam — rejection candle di zona, engulfing, break konsolidasi (BoS minor), volume spike ≥2×, The Grab (+snake).
  7. Rencana : entry di zona, SL di luar swing + buffer ATR, TP di resistance/likuiditas berikutnya, R:R minimal 1:2.
Hasil: Tier 1 (Prime setup) · Tier 2 (On watch) · Tier 3 (Radar/skip). Bukan perintah transaksi.
"""
from __future__ import annotations

import logging
import re
import time

import pandas as pd

log = logging.getLogger("sop")

CG = "https://api.coingecko.com/api/v3"
OKX = "https://www.okx.com"
STABLE = {"USDT", "USDC", "DAI", "FDUSD", "TUSD", "USDE", "USDD", "PYUSD", "BUSD", "USD1", "USDP", "USDS", "EURC", "EUR", "GBP", "JPY"}
MAJOR = ("binance", "bybit", "okx", "bitget", "gate", "hyperliquid", "mexc", "bingx", "kucoin", "htx", "huobi", "deribit",
         "bitmex", "kraken", "coinbase", "bitfinex", "crypto.com", "whitebit", "bitmart", "phemex", "dydx")
FUND_PREF = ("binance", "bybit", "okx", "bitget")
SYM_OK = re.compile(r"^(?!.*USDT?$)[A-Z0-9]{2,12}$")  # buang kontrak non-kripto/aneh (mis. XYZ:NVDA, KXBTUSDT)
DEFAULT = {"universe": 30, "min_volume_usd": 200_000_000, "rr_min": 2.0, "risk_pct": 1.0, "modal_usd": None,
           # SOP Lesson 2: volume futures 24 jam minimum per kelas koin (altcoin mid-cap $200 juta)
           "vol_major": {"BTC": 8_000_000_000, "ETH": 3_000_000_000, "SOL": 800_000_000},
           "max_pump_pct": 15.0,  # SOP Lesson 1: jangan kejar koin yang sudah terbang (batas perkiraan)
           "max_tier1": 5, "max_tier2": 10}  # SOP Lesson 3: Tier 1 maks 3–5, Tier 2 maks 8–10


def _f(x):
    try:
        v = float(x)
        return v if v == v and abs(v) != float("inf") else None
    except (TypeError, ValueError):
        return None


def r6(x):
    return None if x is None else float(f"{float(x):.6g}")


def pct(a, b):
    return (a / b - 1) * 100 if a and b else None


def usd(v):
    if v is None:
        return "–"
    a = abs(v)
    return f"${v / 1e9:.2f}M" if a >= 1e9 else f"${v / 1e6:.1f}jt" if a >= 1e6 else f"${v:,.0f}"


# ---------------------------------------------------------------- data
def futures_universe(get_json, headers) -> tuple[list[dict], str]:
    """Agregat per koin dari CoinGecko /derivatives (perpetual, bursa utama). Volume & OI dalam USD, funding dalam %/8 jam."""
    raw = get_json(f"{CG}/derivatives", "CoinGecko Derivatives", headers=headers)
    agg: dict[str, dict] = {}
    for r in raw or []:
        if r.get("contract_type") != "perpetual":
            continue
        base, sym, mkt = (r.get("index_id") or "").upper(), (r.get("symbol") or "").upper(), (r.get("market") or "").lower()
        if not base or base in STABLE or "USD" not in sym or not any(k in mkt for k in MAJOR) or not SYM_OK.match(base):
            continue
        vol, oi, fr, ch, px = (_f(r.get(k)) for k in ("volume_24h", "open_interest", "funding_rate", "price_percentage_change_24h", "price"))
        if not px or px <= 0:
            continue
        a = agg.setdefault(base, {"vol": 0.0, "oi": 0.0, "rows": []})
        a["vol"] += vol or 0
        a["oi"] += oi or 0
        a["rows"].append({"m": mkt, "oi": oi or 0, "vol": vol or 0, "fr": fr if fr is not None and abs(fr) < 5 else None, "ch": ch, "px": px})
    out = []
    for base, a in agg.items():
        rows = sorted(a["rows"], key=lambda x: -(x["vol"] or 0))
        top = rows[0]
        fr, fsrc = None, None
        for pref in FUND_PREF:  # funding dari bursa acuan (seperti tampilan Coinglass), bukan rata-rata bursa kecil
            hit = next((x for x in rows if pref in x["m"] and x["fr"] is not None), None)
            if hit:
                fr, fsrc = hit["fr"], hit["m"]
                break
        if fr is None:
            fx = [x for x in rows if x["fr"] is not None and x["oi"]]
            if fx:
                fr, fsrc = sum(x["fr"] * x["oi"] for x in fx) / sum(x["oi"] for x in fx), "rata-rata OI"
        out.append({"symbol": base, "price": top["px"], "chg24": top["ch"], "vol24": a["vol"], "oi": a["oi"],
                    "funding": fr, "funding_src": fsrc, "n_ex": len(rows)})
    out.sort(key=lambda x: -x["vol24"])
    # Pengaman satuan: funding CoinGecko seharusnya sudah dalam persen (0,01 = 0,01%). Bila tampak pecahan, kalikan 100.
    fs = sorted(abs(x["funding"]) for x in out[:40] if x["funding"])
    if fs and fs[len(fs) // 2] < 0.0015:
        for x in out:
            if x["funding"] is not None:
                x["funding"] *= 100
    return out, "CoinGecko Derivatives (agregat bursa utama)"


def okx_universe(get_json) -> tuple[list[dict], str]:
    """Cadangan bila CoinGecko gagal: perpetual USDT di OKX (volume & OI hanya OKX)."""
    d = get_json(f"{OKX}/api/v5/market/tickers", "OKX", params={"instType": "SWAP"}).get("data") or []
    oi = get_json(f"{OKX}/api/v5/public/open-interest", "OKX", params={"instType": "SWAP"}).get("data") or []
    oim = {x.get("instId"): _f(x.get("oiUsd")) for x in oi}
    out = []
    for x in d:
        inst = x.get("instId") or ""
        if not inst.endswith("-USDT-SWAP"):
            continue
        base = inst.split("-")[0]
        last, op, vc = _f(x.get("last")), _f(x.get("open24h")), _f(x.get("volCcy24h"))
        if not last or base in STABLE or not SYM_OK.match(base):
            continue
        out.append({"symbol": base, "price": last, "chg24": pct(last, op), "vol24": (vc or 0) * last, "oi": oim.get(inst) or 0,
                    "funding": None, "funding_src": None, "n_ex": 1})
    out.sort(key=lambda x: -x["vol24"])
    return out, "OKX (cadangan; volume & OI hanya OKX)"


def okx_funding(get_json, base: str):
    try:
        d = (get_json(f"{OKX}/api/v5/public/funding-rate", "OKX", params={"instId": f"{base}-USDT-SWAP"}).get("data") or [{}])[0]
        f = _f(d.get("fundingRate"))
        return f * 100 if f is not None else None
    except Exception:  # noqa: BLE001
        return None


def okx_fund_hist(get_json, base: str):
    """Riwayat funding OKX (terbaru dulu, %) untuk cek lonjakan 24 jam."""
    try:
        d = get_json(f"{OKX}/api/v5/public/funding-rate-history", "OKX", params={"instId": f"{base}-USDT-SWAP", "limit": 6}).get("data") or []
        v = [_f(x.get("realizedRate") or x.get("fundingRate")) for x in d]
        return [x * 100 for x in v if x is not None] or None
    except Exception:  # noqa: BLE001
        return None


def okx_oi(get_json, base: str):
    """Riwayat OI per jam dari OKX (USD). Dipakai bila snapshot agregat sendiri belum 24 jam."""
    try:
        d = get_json(f"{OKX}/api/v5/rubik/stat/contracts/open-interest-volume", "OKX", params={"ccy": base, "period": "1H"}).get("data") or []
    except Exception:  # noqa: BLE001
        return None
    v = [_f(x[1]) for x in d if len(x) > 1]
    v = [x for x in v if x]
    if len(v) < 6:
        return None
    return {"c4": pct(v[0], v[4]), "c24": pct(v[0], v[24]) if len(v) > 24 else None, "src": "OKX (riwayat OI per jam)"}


def okx_candles(get_json, base: str, tf: str):
    bar = {"15m": "15m", "1h": "1H", "4h": "4H", "1d": "1Dutc"}[tf]
    d = get_json(f"{OKX}/api/v5/market/candles", "OKX", params={"instId": f"{base}-USDT-SWAP", "bar": bar, "limit": 300}).get("data") or []
    rows = [x for x in d if len(x) > 8 and x[8] == "1"]
    if len(rows) < 60:
        raise ValueError("candle OKX kurang")
    df = pd.DataFrame([[int(x[0]), *map(float, x[1:6])] for x in rows], columns=["t", "open", "high", "low", "close", "volume"])
    df.index = pd.to_datetime(df.pop("t"), unit="ms", utc=True)
    return df.sort_index()


# ---------------------------------------------------------------- analisis
def atr(df, n=14) -> pd.Series:
    h, lo, c = df["high"], df["low"], df["close"]
    pc = c.shift()
    tr = pd.concat([h - lo, (h - pc).abs(), (lo - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def swings(df, k=2) -> list[tuple[int, str, float]]:
    H, L = df["high"].to_numpy(), df["low"].to_numpy()
    out = []
    for i in range(k, len(df) - k):
        if H[i] > H[i - k:i].max() and H[i] >= H[i + 1:i + k + 1].max():
            out.append((i, "H", float(H[i])))
        if L[i] < L[i - k:i].min() and L[i] <= L[i + 1:i + k + 1].min():
            out.append((i, "L", float(L[i])))
    return out


def structure(df, k=2) -> dict | None:
    if df is None or len(df) < 60:
        return None
    a = float(atr(df).iloc[-1])
    sw = swings(df, k)
    hs, ls = [s for s in sw if s[1] == "H"], [s for s in sw if s[1] == "L"]
    if len(hs) < 2 or len(ls) < 2 or not a:
        return None
    tol = 0.25 * a

    def lab(cur, prev, kind):
        if abs(cur - prev) <= tol:
            return "EH" if kind == "H" else "EL"
        return ("HH" if cur > prev else "LH") if kind == "H" else ("HL" if cur > prev else "LL")

    lh, ll = lab(hs[-1][2], hs[-2][2], "H"), lab(ls[-1][2], ls[-2][2], "L")
    if lh == "HH" and ll == "HL":
        trend = "bullish"
    elif lh == "LH" and ll == "LL":
        trend = "bearish"
    else:
        trend = "sideways"
    C = df["close"].to_numpy()
    n = len(C)
    up_i = next((j for j in range(hs[-1][0] + 1, n) if C[j] > hs[-1][2]), None)
    dn_i = next((j for j in range(ls[-1][0] + 1, n) if C[j] < ls[-1][2]), None)
    event, ev_i = None, None
    if up_i is not None and (dn_i is None or up_i > dn_i):
        ev_i = up_i
        event = "BOS bullish" if trend == "bullish" else "CHoCH bullish" if trend == "bearish" else "Breakout range"
    elif dn_i is not None:
        ev_i = dn_i
        event = "BOS bearish" if trend == "bearish" else "CHoCH bearish" if trend == "bullish" else "Breakdown range"
    bias = trend
    if event == "CHoCH bearish" or event == "Breakdown range":
        bias = "bearish" if trend == "sideways" else "transisi"
    elif event == "CHoCH bullish" or event == "Breakout range":
        bias = "bullish" if trend == "sideways" else "transisi"
    e21 = df["close"].ewm(span=21, adjust=False).mean().iloc[-1]
    return {"trend": trend, "bias": bias, "labels": [lh, ll], "event": event,
            "event_bars_ago": (n - 1 - ev_i) if ev_i is not None else None,
            "swing_high": hs[-1][2], "swing_low": ls[-1][2], "atr": a, "atr_pct": a / C[-1] * 100,
            "ema21": float(e21), "swings": sw, "close": float(C[-1])}


def levels(df, st, price) -> dict:
    sw, a = st["swings"], st["atr"]
    tol = 0.5 * a
    highs = sorted({round(p, 12) for _, t, p in sw if t == "H"})
    lows = sorted({round(p, 12) for _, t, p in sw if t == "L"})
    res = [p for p in highs if p > price * 1.002][:3]
    sup = sorted([p for p in lows if p < price * 0.998], reverse=True)[:3]

    def clusters(vals):
        vals, out, grp = sorted(vals), [], []
        for v in vals:
            if grp and v - grp[-1] > tol:
                if len(grp) >= 2:
                    out.append((min(grp), max(grp), len(grp)))
                grp = []
            grp.append(v)
        if len(grp) >= 2:
            out.append((min(grp), max(grp), len(grp)))
        return out

    hs = [p for _, t, p in sw[-40:] if t == "H"]
    lw = [p for _, t, p in sw[-40:] if t == "L"]
    liq_up = [c for c in clusters(hs) if c[0] > price][:2]
    liq_dn = [c for c in clusters(lw) if c[1] < price][-2:]
    return {"resistance": res, "support": sup,
            "liq_above": [{"lo": r6(c[0]), "hi": r6(c[1]), "n": c[2]} for c in liq_up],
            "liq_below": [{"lo": r6(c[0]), "hi": r6(c[1]), "n": c[2]} for c in liq_dn]}


def zone_from(df, st, side: str):
    """Zona demand (bullish) = candle swing low terakhir; supply (bearish) = candle swing high terakhir."""
    a, sw = st["atr"], st["swings"]
    O, H, L, C = (df[c].to_numpy() for c in ("open", "high", "low", "close"))
    if side == "bullish":
        i = next((s[0] for s in reversed(sw) if s[1] == "L"), None)
        if i is None:
            return None
        lo, body = float(L[i]), float(min(O[i], C[i]))
        hi = min(max(body, lo + 0.3 * a), lo + 1.0 * a)
        return {"lo": lo, "hi": hi, "bar": i}
    i = next((s[0] for s in reversed(sw) if s[1] == "H"), None)
    if i is None:
        return None
    hi, body = float(H[i]), float(max(O[i], C[i]))
    lo = max(min(body, hi - 0.3 * a), hi - 1.0 * a)
    return {"lo": lo, "hi": hi, "bar": i}


def fib_zone(st, side):
    hs = [s for s in st["swings"] if s[1] == "H"]
    ls = [s for s in st["swings"] if s[1] == "L"]
    if not hs or not ls:
        return None
    if side == "bullish":
        h = hs[-1]
        lo_c = [s for s in ls if s[0] < h[0]]
        if not lo_c:
            return None
        lo = lo_c[-1][2]
        rng = h[2] - lo
        return {"lo": h[2] - 0.618 * rng, "hi": h[2] - 0.5 * rng} if rng > 0 else None
    lo = ls[-1]
    hi_c = [s for s in hs if s[0] < lo[0]]
    if not hi_c:
        return None
    rng = hi_c[-1][2] - lo[2]
    return {"lo": lo[2] + 0.5 * rng, "hi": lo[2] + 0.618 * rng} if rng > 0 else None


def triggers(df1, side: str, zone, a4) -> list[dict]:
    """Trigger entry di 1 jam (3 candle tutup terakhir)."""
    if df1 is None or len(df1) < 40 or side not in ("bullish", "bearish"):
        return []
    O, H, L, C, V = (df1[c].to_numpy() for c in ("open", "high", "low", "close", "volume"))
    a1 = atr(df1).to_numpy()
    vma = pd.Series(V).rolling(20).mean().to_numpy()
    n, bull, out = len(C), side == "bullish", []
    for j in (n - 1, n - 2, n - 3):
        rng, body = H[j] - L[j], abs(C[j] - O[j])
        if rng <= 0:
            continue
        lw, uw = min(O[j], C[j]) - L[j], H[j] - max(O[j], C[j])
        ago = n - 1 - j
        near = bool(zone) and L[j] <= zone["hi"] + 0.25 * a4 and H[j] >= zone["lo"] - 0.25 * a4
        t = df1.index[j].isoformat()
        if bull:
            if lw >= 2 * body and lw >= 0.5 * rng and C[j] >= L[j] + 0.6 * rng and near:
                out.append({"kind": "rejection", "name": "Rejection candle (wick bawah panjang) di zona demand", "ago": ago, "t": t})
            if C[j] > O[j] and C[j - 1] < O[j - 1] and C[j] >= O[j - 1] and O[j] <= C[j - 1] and body >= 0.5 * rng:
                out.append({"kind": "engulfing", "name": "Bullish engulfing", "ago": ago, "t": t})
            hi12, lo12 = H[j - 12:j].max(), L[j - 12:j].min()
            if a1[j] == a1[j] and hi12 - lo12 <= 3 * a1[j] and C[j] > hi12:
                out.append({"kind": "bos", "name": "Break konsolidasi (BoS minor) ke atas", "ago": ago, "t": t})
            if vma[j - 1] == vma[j - 1] and V[j] >= 2 * vma[j - 1] and C[j] > O[j]:
                out.append({"kind": "volume", "name": f"Volume spike {V[j] / vma[j - 1]:.1f}× rata-rata", "ago": ago, "t": t})
            lo20 = L[j - 20:j].min()
            if L[j] < lo20 and C[j] > lo20:
                snake = j + 1 < n and C[j + 1] > O[j + 1] and (C[j + 1] - O[j + 1]) >= 0.6 * (H[j + 1] - L[j + 1])
                out.append({"kind": "grab", "name": "The Grab bullish (sapu likuiditas bawah lalu close kembali)" + (" + snake" if snake else ""), "ago": ago, "t": t})
        else:
            if uw >= 2 * body and uw >= 0.5 * rng and C[j] <= H[j] - 0.6 * rng and near:
                out.append({"kind": "rejection", "name": "Rejection candle (wick atas panjang) di zona supply", "ago": ago, "t": t})
            if C[j] < O[j] and C[j - 1] > O[j - 1] and C[j] <= O[j - 1] and O[j] >= C[j - 1] and body >= 0.5 * rng:
                out.append({"kind": "engulfing", "name": "Bearish engulfing", "ago": ago, "t": t})
            hi12, lo12 = H[j - 12:j].max(), L[j - 12:j].min()
            if a1[j] == a1[j] and hi12 - lo12 <= 3 * a1[j] and C[j] < lo12:
                out.append({"kind": "bos", "name": "Break konsolidasi (BoS minor) ke bawah", "ago": ago, "t": t})
            if vma[j - 1] == vma[j - 1] and V[j] >= 2 * vma[j - 1] and C[j] < O[j]:
                out.append({"kind": "volume", "name": f"Volume spike {V[j] / vma[j - 1]:.1f}× rata-rata (jual)", "ago": ago, "t": t})
            hi20 = H[j - 20:j].max()
            if H[j] > hi20 and C[j] < hi20:
                snake = j + 1 < n and C[j + 1] < O[j + 1] and (O[j + 1] - C[j + 1]) >= 0.6 * (H[j + 1] - L[j + 1])
                out.append({"kind": "grab", "name": "The Grab bearish (sapu likuiditas atas lalu close kembali)" + (" + snake" if snake else ""), "ago": ago, "t": t})
    return out


def funding_status(f):
    if f is None:
        return {"code": "na", "label": "–", "note": "Data funding tidak tersedia."}
    if f > 0.03:
        return {"code": "nolong", "label": "NO NEW LONG", "note": "Funding > +0,03%: long terlalu ramai, jangan buka long baru."}
    if f < -0.02:
        return {"code": "potlong", "label": "POTENTIAL LONG", "note": "Funding < −0,02%: short dominan, peluang long setelah konfirmasi (short squeeze)."}
    if -0.01 <= f <= 0.01:
        return {"code": "netral", "label": "NETRAL", "note": "Funding −0,01% s/d +0,01%: kondisi paling netral/sehat."}
    if f > 0:
        return {"code": "agak", "label": "AGAK TINGGI", "note": "Funding +0,01% s/d +0,03%: mulai condong long, masih bisa tapi waspada."}
    return {"code": "agakneg", "label": "AGAK NEGATIF", "note": "Funding −0,02% s/d −0,01%: condong short."}


def funding_risk(f):
    if f is None:
        return None
    if f > 0.20:
        return "OVERHEATED"
    if f > 0.10:
        return "TINGGI"
    if f > 0.05:
        return "ELEVATED"
    if f < -0.05:
        return "NEGATIF"
    return "NORMAL"


def oi_scenario(pc, oc):
    if pc is None or oc is None:
        return None
    if abs(oc) < 2:
        return {"code": 0, "label": "OI datar", "read": "Tidak ada komitmen baru yang berarti.", "bias": "netral", "consistent": None}
    up, oup = pc >= 0, oc > 0
    if up and oup:
        return {"code": 1, "label": "Harga naik + OI naik", "read": "Uang baru masuk, posisi long bertambah — tren kuat & sehat.", "bias": "bullish", "consistent": True}
    if up and not oup:
        return {"code": 2, "label": "Harga naik + OI turun", "read": "Short ditutup (short squeeze), bukan buying asli — pump bisa gagal.", "bias": "bullish lemah", "consistent": False}
    if not up and oup:
        return {"code": 3, "label": "Harga turun + OI naik", "read": "Seller baru masuk agresif, short bertambah — downtrend berlanjut.", "bias": "bearish", "consistent": False}
    return {"code": 4, "label": "Harga turun + OI turun", "read": "Long dilikuidasi/ditutup, seller mulai habis — potensi reversal (cari demand).", "bias": "bearish lemah", "consistent": True}


def _dedupe(vals, tol):
    out = []
    for v in vals:
        if not out or abs(v - out[-1]) > tol:
            out.append(v)
    return out


def plan(side, zone, st, lv, price, rr_min):
    if not zone or side not in ("bullish", "bearish"):
        return None
    a = st["atr"]
    if side == "bullish":
        entry = min(price, zone["hi"])
        sl = zone["lo"] - 0.3 * a
        risk = entry - sl
        tg = [p for p in lv["resistance"] if p - entry >= 0.8 * risk] + [c["lo"] for c in lv["liq_above"] if c["lo"] - entry >= 0.8 * risk]
        tg = _dedupe(sorted(tg), 0.25 * a)
        tp1 = tg[0] if tg else entry + 2 * risk
        tp2 = tg[1] if len(tg) > 1 else max(tp1 + risk, entry + 3 * risk)
        alert = zone["hi"] + 0.2 * a
        inval = zone["lo"]
    else:
        entry = max(price, zone["lo"])
        sl = zone["hi"] + 0.3 * a
        risk = sl - entry
        tg = [p for p in lv["support"] if entry - p >= 0.8 * risk] + [c["hi"] for c in lv["liq_below"] if entry - c["hi"] >= 0.8 * risk]
        tg = _dedupe(sorted(tg, reverse=True), 0.25 * a)
        tp1 = tg[0] if tg else entry - 2 * risk
        tp2 = tg[1] if len(tg) > 1 else min(tp1 - risk, entry - 3 * risk)
        alert = zone["lo"] - 0.2 * a
        inval = zone["hi"]
    if risk <= 0:
        return None
    rr = abs(tp1 - entry) / risk
    return {"side": "LONG" if side == "bullish" else "SHORT", "entry": r6(entry), "alert": r6(alert), "invalidation": r6(inval),
            "sl": r6(sl), "tp1": r6(tp1), "tp2": r6(tp2), "rr": round(float(rr), 2), "rr_ok": bool(rr >= rr_min),
            "sl_pct": round(float(risk / entry * 100), 2), "zone_lo": r6(zone["lo"]), "zone_hi": r6(zone["hi"]),
            "tp_from": "resistance/likuiditas" if tg else "kelipatan risiko (tidak ada resistance di atas)"}


def evaluate(u, d1, d4, h1, oi, cfg, mcap, es4=None, spot_vol=None, fhist=None):
    price = u["price"]
    ref = float((h1 if h1 is not None and len(h1) else d4)["close"].iloc[-1]) if (h1 is not None or d4 is not None) else None
    if ref and (not price or abs(price / ref - 1) > 0.15):  # beda satuan kontrak (mis. 1000PEPE) → pakai harga grafik
        price = ref
    st4, std = structure(d4), structure(d1)
    rows: list[dict] = []
    vthr = (cfg.get("vol_major") or {}).get(u["symbol"], cfg["min_volume_usd"])
    vol_ok = u["vol24"] >= vthr
    ratio = (u["vol24"] / mcap * 100) if mcap else None
    fs, frisk = funding_status(u["funding"]), funding_risk(u["funding"])
    sc = oi_scenario(u["chg24"], oi.get("c24") if oi else None)
    side = None
    if st4 and st4["bias"] in ("bullish", "bearish"):
        side = st4["bias"]
    elif std and std["bias"] in ("bullish", "bearish") and st4 and st4["trend"] != ("bearish" if std["bias"] == "bullish" else "bullish"):
        side = std["bias"]
    zone = zone_from(d4, st4, side) if (st4 and side) else None
    lv = levels(d4, st4, price) if st4 else {"resistance": [], "support": [], "liq_above": [], "liq_below": []}
    pl = plan(side, zone, st4, lv, price, cfg["rr_min"]) if st4 else None
    if st4 and side:  # rencana utama Fibonacci (entry 0,618–0,705, TP extension); rencana lama jadi cadangan
        try:
            import fib
            obs = (lv["resistance"] + [c["lo"] for c in lv["liq_above"]]) if side == "bullish" else (lv["support"] + [c["hi"] for c in lv["liq_below"]])
            fp = fib.fib_plan("LONG" if side == "bullish" else "SHORT", d4, price, obs, cfg["rr_min"])
            if fp and not fp["invalid"] and not fp.get("sl_wide"):
                pl, zone = fp, {"lo": fp["zone_lo"], "hi": fp["zone_hi"]}
            else:
                pl = fib.ladder(pl, cfg["rr_min"])  # TP1 = 1:1
        except Exception:  # noqa: BLE001
            pass
    fz = fib_zone(st4, side) if (st4 and side) else None
    trig = triggers(h1, side, zone, st4["atr"]) if (st4 and side) else []

    def add(key, ok, title, detail, core=False):
        rows.append({"key": key, "ok": None if ok is None else bool(ok), "title": title, "detail": detail, "core": core})

    add("volume", vol_ok, "Volume futures 24 jam di atas ambang", f"{usd(u['vol24'])} di {u['n_ex']} bursa (ambang {usd(vthr)}"
        + (" untuk koin ini" if u["symbol"] in (cfg.get("vol_major") or {}) else " untuk altcoin mid-cap") + ")."
        + ("" if vol_ok else " Volume tipis: skip atau perkecil ukuran posisi drastis."), True)
    add("vol_mcap", None if ratio is None else ratio >= 10, "Rasio volume / market cap ≥ 10% (velocity)",
        (f"{ratio:.1f}%" + (" — volume melebihi market cap (sangat responsif)." if ratio >= 100 else "")) if ratio is not None else "Market cap tidak tersedia.", True)
    ch = u["chg24"]
    if side in ("bullish", "bearish") and ch is not None:
        want_up = side == "bullish"
        add("momentum", (ch > 0) if want_up else (ch < 0), f"Harga 24 jam searah ({'positif' if want_up else 'negatif'})", f"{ch:+.2f}% dalam 24 jam.")
        fomo = abs(ch) > cfg["max_pump_pct"] and ((ch > 0) == want_up)
        add("fomo", not fomo, "Tidak mengejar harga yang sudah terbang",
            f"Sudah bergerak {ch:+.2f}% (> {cfg['max_pump_pct']:g}%) — tunggu pullback sehat, jangan FOMO." if fomo else f"Gerak 24 jam {ch:+.2f}% masih wajar.", True)
    if spot_vol is not None and u["vol24"]:
        sr = spot_vol / u["vol24"] * 100
        add("spot", sr >= 10, "Volume spot ikut aktif", f"Spot {usd(spot_vol)} = {sr:.0f}% dari volume futures"
            + ("" if sr >= 10 else " — futures ramai tapi spot tipis: kemungkinan permainan leverage (perkiraan, ambang 10%).") + ".")
    f = u["funding"]
    if side == "bearish":
        f_ok = None if f is None else (f >= -0.02 and f < 0.10)
    else:
        f_ok = None if f is None else (-0.05 < f <= 0.03)
    add("funding", f_ok, "Funding rate sehat", f"{f:+.4f}% per 8 jam — {fs['label']} (risiko {frisk})." if f is not None else "Tidak ada data.", True)
    if fhist and len(fhist) >= 3:
        jump = fhist[0] - min(fhist[1:4])
        add("fspike", jump <= 0.03, "Funding tidak melonjak 24 jam", f"Funding OKX 24 jam terakhir: {' → '.join(f'{x:+.3f}%' for x in reversed(fhist[:4]))}"
            + (f" — naik {jump:+.3f} poin (spike, long makin crowded)." if jump > 0.03 else "."), side == "bullish")
    if sc:
        want = {"bullish": (1,), "bearish": (3,)}.get(side, ())
        oi_ok = sc["code"] in want if side else None
        add("oi", oi_ok, "OI mendukung arah", f"{sc['label']} (harga {u['chg24']:+.2f}%, OI 24j {oi['c24']:+.1f}%): {sc['read']}", True)
    else:
        add("oi", None, "OI mendukung arah", "Perubahan OI 24 jam belum tersedia.", True)
    if oi and oi.get("c4") is not None:
        c4 = oi["c4"]
        add("oi4", c4 > 2, "OI 4 jam naik (uang baru masuk)", f"OI 4 jam {c4:+.1f}%" + (" — ada posisi baru dibuka agresif." if c4 > 2 else " — belum ada uang baru yang berarti."))
    if st4:
        st_ok = side is not None and st4["bias"] == side
        add("struktur", st_ok, "Struktur 4 jam valid",
            f"{'+'.join(st4['labels'])} → {st4['trend']}" + (f"; {st4['event']} {st4['event_bars_ago']} candle lalu" if st4["event"] else "")
            + (" (CHoCH = awal pembalikan, belum entry)" if st4["event"] and "CHoCH" in st4["event"] else ""), True)
    else:
        add("struktur", False, "Struktur 4 jam valid", "Data grafik 4 jam tidak tersedia.", True)
    if std:
        htf_ok = side is not None and std["trend"] != ("bearish" if side == "bullish" else "bullish")
        add("htf", htf_ok, "Timeframe harian tidak berlawanan", f"Harian {'+'.join(std['labels'])} → {std['trend']}" + (f"; {std['event']}" if std["event"] else ""))
    if pl:
        inside = pl["zone_lo"] <= price <= pl["zone_hi"]
        dist = (price - pl["zone_hi"]) / price * 100 if side == "bullish" else (pl["zone_lo"] - price) / price * 100
        near = inside or (0 <= dist <= st4["atr_pct"])
        add("lokasi", near, "Harga di area entry", "Harga di dalam zona." if inside else
            f"Harga {abs(dist):.1f}% {'di atas' if side == 'bullish' else 'di bawah'} zona — tunggu retest ke {pl['zone_lo']:g}–{pl['zone_hi']:g}.")
        add("rr", pl["rr_ok"], f"Risk : Reward ≥ 1:{cfg['rr_min']:g}", f"Target struktur pertama 1:{pl.get('rr_gate', pl['rr'])} (SL {pl['sl_pct']}% dari entry).", True)
    else:
        add("rr", False, f"Risk : Reward ≥ 1:{cfg['rr_min']:g}", "Rencana belum bisa dihitung (arah/zone tidak jelas).", True)
    add("trigger", bool(trig), "Trigger entry 1 jam", "; ".join(f"{t['name']} ({t['ago']} candle lalu)" if t["ago"] else t["name"] + " (candle terakhir)" for t in trig)
        or "Belum ada (tunggu rejection candle / BoS minor / volume spike di zona).")

    core = {r["key"]: r["ok"] for r in rows if r["core"]}
    fails = [r for r in rows if r["core"] and r["ok"] is False]
    if not vol_ok:
        tier, why = 3, "Volume di bawah ambang — likuiditas tipis."
    elif side is None:
        tier, why = 3, "Struktur tidak jelas / sideways — tidak ada arah."
    elif frisk in ("OVERHEATED", "TINGGI") and side == "bullish":
        tier, why = 3, "Funding overheated — risiko long squeeze."
    elif all(v is not False for v in core.values()) and core.get("struktur") and core.get("rr"):
        tier, why = 1, "Semua kriteria inti lolos — prime setup."
    elif core.get("struktur") and len(fails) <= 2:
        tier, why = 2, "Menarik, tetapi belum prime: " + ", ".join(r["title"].lower() for r in fails) + " belum terpenuhi."
    else:
        tier, why = 3, "Terlalu banyak kriteria yang gagal."
    loc_ok = next((r["ok"] for r in rows if r["key"] == "lokasi"), False)
    ready = tier == 1 and bool(trig) and bool(loc_ok)
    if tier == 1:
        action = ("SIAP: trigger muncul di zona — eksekusi sesuai rencana & ukuran posisi." if ready else
                  f"Pasang alert di {pl['alert']:g}; tunggu harga masuk zona {pl['zone_lo']:g}–{pl['zone_hi']:g} + trigger 1 jam.")
    elif tier == 2:
        action = "Pantau. Syarat naik ke Tier 1: " + ", ".join(r["title"].lower() for r in fails) + "."
    else:
        action = "Hindari trading agresif; tinjau ulang nanti."
    alert_text = None
    if pl and side in ("bullish", "bearish"):
        zn = "demand" if side == "bullish" else "supply"
        why2 = [f"retest zona {zn} 4J {pl['zone_lo']:g}–{pl['zone_hi']:g}"]
        if oi and oi.get("c24") is not None:
            why2.append(f"OI 24j {oi['c24']:+.0f}%")
        if f is not None:
            why2.append(f"funding {fs['label'].lower()}")
        alert_text = (f"{u['symbol']}/USDT — {pl['alert']:g} — {', '.join(why2)} — tunggu trigger 1J/15M (rejection/engulfing/BoS minor) "
                      f"lalu {pl['side']}; SL {pl['sl']:g}, TP1 {pl['tp1']:g}, R:R 1:{pl['rr']}. Close 4J {'di bawah' if side == 'bullish' else 'di atas'} "
                      f"{pl['invalidation']:g} = setup batal.")
        if tier == 1 and not ready:
            action = "Alert: " + alert_text
    quant = None
    if sc and side:
        quant = "Quant trigger mendukung " + ("long" if sc["code"] in (1, 4) and (f or 0) >= -0.05 else "short" if sc["code"] in (2, 3) else "–")
    return {
        "symbol": u["symbol"], "price": r6(price), "chg24": u["chg24"], "vol24": u["vol24"], "oi": u["oi"], "funding": f,
        "funding_src": u["funding_src"], "funding_status": fs, "funding_risk": frisk, "vol_mcap": ratio,
        "oi_c4": oi.get("c4") if oi else None, "oi_c24": oi.get("c24") if oi else None, "oi_src": oi.get("src") if oi else None,
        "scenario": sc, "side": side, "tier": tier, "tier_why": why, "ready": bool(ready), "action": action,
        "st4": {k: (r6(v) if isinstance(v, float) else v) for k, v in st4.items() if k != "swings"} if st4 else None,
        "std": {k: (r6(v) if isinstance(v, float) else v) for k, v in std.items() if k != "swings"} if std else None,
        "levels": {"resistance": [r6(x) for x in lv["resistance"]], "support": [r6(x) for x in lv["support"]],
                   "liq_above": lv["liq_above"], "liq_below": lv["liq_below"]},
        "fib": {k: r6(v) for k, v in fz.items()} if fz else None, "plan": pl, "triggers": trig, "checks": rows,
        "es4": es4, "quant": quant, "alert_text": alert_text,
    }


# ---------------------------------------------------------------- hanya kripto
TRADFI = {"XAU", "XAG", "XPT", "XPD", "WTI", "BRENT", "NATGAS", "COPPER", "SPX", "NDX", "DJI", "US30", "NAS100", "SPX500", "EURUSD", "GBPUSD",
          "USDJPY", "AUDUSD", "DXY", "VIX", "TSLA", "NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "GOOG", "META", "NFLX", "AMD", "INTC", "MU", "COIN",
          "MSTR", "HOOD", "PLTR", "ORCL", "AVGO", "TSM", "BABA", "CRCL", "SPY", "QQQ", "ANTHROPIC", "OPENAI", "SPACEX", "STRIPE", "CIRCLE"}


def crypto_only(uni: list[dict], get_json, markets) -> tuple[list[dict], list[str]]:
    """Kontrak dianggap kripto bila (1) OKX tidak menandainya sebagai TradFi (instCategory ≠ 1), (2) koinnya punya pasar SPOT
    kripto (OKX/Binance) atau masuk 250 besar CoinGecko, dan (3) bukan ticker saham/komoditas yang dikenal."""
    cat, crypto = {}, set()
    try:  # OKX: instCategory 1 = kripto, 3 = saham, 4 = komoditas, 5 = forex, 6 = obligasi (bila tersedia)
        for x in get_json(f"{OKX}/api/v5/public/instruments", "OKX", params={"instType": "SWAP"}).get("data") or []:
            inst = x.get("instId") or ""
            if inst.endswith("-USDT-SWAP") and x.get("instCategory") not in (None, ""):
                cat[inst[:-10]] = str(x.get("instCategory"))
    except Exception:  # noqa: BLE001
        pass
    try:
        for x in get_json(f"{OKX}/api/v5/market/tickers", "OKX", params={"instType": "SPOT"}).get("data") or []:
            inst = x.get("instId") or ""
            if inst.endswith("-USDT"):
                crypto.add(inst[:-5])
    except Exception:  # noqa: BLE001
        pass
    try:
        for x in get_json("https://data-api.binance.vision/api/v3/ticker/price", "Binance") or []:
            sy = x.get("symbol") or ""
            if sy.endswith("USDT"):
                crypto.add(sy[:-4])
    except Exception:  # noqa: BLE001
        pass
    try:
        for c in markets(250, 1):
            crypto.add((c.get("symbol") or "").upper())
    except Exception:  # noqa: BLE001
        pass
    keep, drop = [], []
    for u in uni:
        s = u["symbol"]
        bad = s in TRADFI or cat.get(s, "1") != "1" or (len(crypto) > 200 and s not in crypto)
        (drop if bad else keep).append(u if not bad else s)
    return keep, drop


# ---------------------------------------------------------------- runner
def run(cfg_in: dict, watch_crypto: list[str], state: dict, now, es_all: dict, ohlc_fn, charts: dict) -> dict:
    from app.data import router
    from app.data.coingecko import _headers, markets
    from app.data.http import get_json

    cfg = {**DEFAULT, **(cfg_in or {})}
    # Daftar koin = semua perpetual USDT OKX (luas & stabil); data CoinGecko (agregat lintas bursa) dipakai bila tersedia.
    cg, note = {}, None
    for attempt in (1, 2):  # API gratis CoinGecko sering 429 karena langkah lain juga memanggilnya → tunggu lalu ulangi sekali
        try:
            cg = {u["symbol"]: u for u in futures_universe(get_json, _headers())[0]}
            break
        except Exception as e:  # noqa: BLE001
            note = f"CoinGecko: {str(e)[:120]}"
            log.warning("CoinGecko derivatives gagal (percobaan %d: %s)", attempt, e)
            if attempt == 1:
                time.sleep(25)
    try:
        uni, src = okx_universe(get_json)
    except Exception as e:  # noqa: BLE001
        log.warning("OKX tickers gagal (%s)", e)
        uni, src = [], ""
    if uni:
        for u in uni:
            c = cg.get(u["symbol"])
            if c and c["vol24"] >= u["vol24"]:
                u.update({"vol24": c["vol24"], "oi": c["oi"] or u["oi"], "funding": c["funding"], "funding_src": c["funding_src"], "n_ex": c["n_ex"],
                          "oi_tag": "cg" if c["oi"] else "okx"})
        uni.sort(key=lambda x: -x["vol24"])
        src = "OKX + CoinGecko Derivatives (volume/OI/funding agregat lintas bursa bila tersedia)" if cg else src
    else:
        uni, src = list(cg.values()), "CoinGecko Derivatives (agregat bursa utama)"
    if note and not cg:
        src += f" · {note}"
    if not uni:
        raise RuntimeError("universe futures kosong")
    # Futures khusus kripto: buang perpetual saham AS / komoditas / forex (mis. MU, ANTHROPIC, TSLA, XAU).
    uni, dropped = crypto_only(uni, get_json, markets)
    if dropped:
        log.info("SOP: %d perpetual non-kripto dibuang (%s)", len(dropped), ", ".join(dropped[:15]))
    if not uni:
        raise RuntimeError("universe futures kripto kosong")
    by = {u["symbol"]: u for u in uni}
    pick = [u["symbol"] for u in uni[: int(cfg["universe"])]]
    pick += [s for s in watch_crypto if s in by and s not in pick]
    for s in pick:
        if by[s]["funding"] is None:
            by[s]["funding"], by[s]["funding_src"] = okx_funding(get_json, s), "okx"
    spot = {}
    try:  # volume spot (USDT) OKX untuk cek "futures ramai tapi spot tipis" (SOP Lesson 6)
        for x in get_json(f"{OKX}/api/v5/market/tickers", "OKX", params={"instType": "SPOT"}).get("data") or []:
            inst = x.get("instId") or ""
            if inst.endswith("-USDT"):
                spot[inst[:-5]] = _f(x.get("volCcy24h"))
    except Exception:  # noqa: BLE001
        pass
    mc = {}
    try:
        for c in markets(250, 1):
            mc.setdefault(c["symbol"], c.get("market_cap"))
    except Exception:  # noqa: BLE001
        pass
    # snapshot OI agregat per jam (disimpan di state) → perubahan 4j/24j lintas bursa setelah data cukup
    hour = int(time.time() // 3600)
    snaps = state.get("sop_oi2") or {}  # {koin: {jam: [oi, sumber]}} — hanya dibandingkan bila sumbernya sama
    for s in pick:
        tag = by[s].get("oi_tag") or ("cg" if by[s]["n_ex"] > 1 else "okx")
        by[s]["oi_tag"] = tag
        h = {int(k): v for k, v in (snaps.get(s) or {}).items() if int(k) >= hour - 30}
        if by[s]["oi"] and (hour not in h or h[hour][1] != tag):
            h[hour] = [by[s]["oi"], tag]
        snaps[s] = {str(k): v for k, v in h.items()}
    state["sop_oi2"] = {s: snaps[s] for s in pick}
    state.pop("sop_oi", None)

    def own(s, back):
        h = snaps.get(s) or {}
        for d in (back, back - 1, back + 1):
            v = h.get(str(hour - d))
            if v and v[1] == by[s]["oi_tag"] and v[0]:
                return pct(by[s]["oi"], v[0])
        return None

    rows, errors = [], []
    nw = nl = None
    try:  # kondisi berita, guncangan BTC, kalender ekonomi (cloud/news.py) — keterangan waktu masuk, tidak mengubah tier/status
        import news
        try:
            b15 = router.get_ohlcv("crypto", "BTC", "15m").df
        except Exception:  # noqa: BLE001
            b15 = okx_candles(get_json, "BTC", "15m")

        def kirim(txt):
            from app import alerts as al
            return bool(cfg.get("news_telegram", True) and al.send_telegram(txt)[0])
        nw = news.run(state, now, b15, charts, kirim)
        nl = news.ringkas(nw)
        errors += [f"BERITA {e}" for e in nw["err"]]
    except Exception as e:  # noqa: BLE001
        errors.append(f"BERITA: {type(e).__name__}: {str(e)[:80]}")
    try:  # analisa breakout H4 (cloud/brk.py) butuh keadaan BTC harian
        btc1d = router.get_ohlcv("crypto", "BTC", "1d").df
    except Exception:  # noqa: BLE001
        try:
            btc1d = okx_candles(get_json, "BTC", "1d")
        except Exception:  # noqa: BLE001
            btc1d = None
    for s in pick:
        u = by[s]
        o24, o4 = own(s, 24), own(s, 4)
        oi = {"c4": o4, "c24": o24, "src": ("agregat lintas bursa" if by[s]["oi_tag"] == "cg" else "OKX") + " (snapshot per jam)"} if o24 is not None else None
        if oi is None:
            oi = okx_oi(get_json, s)
            time.sleep(0.45)  # batas OKX rubik 5 permintaan / 2 detik
        dfs = {}
        for tf in ("1d", "4h", "1h"):
            try:
                dfs[tf] = router.get_ohlcv("crypto", s, tf).df
            except Exception:  # noqa: BLE001
                try:
                    dfs[tf] = okx_candles(get_json, s, tf)
                except Exception as e:  # noqa: BLE001
                    dfs[tf] = None
                    errors.append(f"{s} {tf}: {type(e).__name__}")
        try:
            es4 = ((es_all.get(f"crypto:{s}") or {}).get("4h") or {}).get("signal")
            fh = okx_fund_hist(get_json, s)
            time.sleep(0.25)
            r = evaluate(u, dfs["1d"], dfs["4h"], dfs["1h"], oi or {}, cfg, mc.get(s), es4, spot.get(s), fh)
            if r["tier"] == 1 and not r["ready"] and r["plan"] and r["st4"] and any(c["key"] == "lokasi" and c["ok"] for c in r["checks"]):
                try:  # SOP Lesson 8: turun ke 15M untuk trigger presisi
                    d15 = router.get_ohlcv("crypto", s, "15m").df
                    t15 = triggers(d15, r["side"], {"lo": r["plan"]["zone_lo"], "hi": r["plan"]["zone_hi"]}, r["st4"]["atr"])
                except Exception:  # noqa: BLE001
                    t15 = []
                if t15:
                    for t in t15:
                        t["name"] += " (15M)"
                    r["triggers"] = t15 + r["triggers"]
                    r["ready"] = True
                    r["action"] = "SIAP: trigger muncul di zona — eksekusi sesuai rencana & ukuran posisi."
                    for c in r["checks"]:
                        if c["key"] == "trigger":
                            c["ok"], c["title"] = True, "Trigger entry 1 jam / 15 menit"
                            c["detail"] = "; ".join(t["name"] for t in r["triggers"][:3])
        except Exception as e:  # noqa: BLE001
            errors.append(f"{s}: {type(e).__name__}: {str(e)[:80]}")
            continue
        try:  # metode ke-2: Technical Research 5 tahap (cloud/tr5.py)
            import tr5
            try:
                dw = router.get_ohlcv("crypto", s, "1w").df
            except Exception:  # noqa: BLE001
                dw = None
            t5 = tr5.analyze(s, r["price"], dfs["1d"], dfs["4h"], dfs["1h"], None, dw, cfg)
            if t5 and t5["status"] == "TUNGGU TRIGGER":  # modul 4: turun ke 15 menit untuk trigger presisi
                try:
                    t5 = tr5.analyze(s, r["price"], dfs["1d"], dfs["4h"], dfs["1h"], router.get_ohlcv("crypto", s, "15m").df, dw, cfg) or t5
                except Exception:  # noqa: BLE001
                    pass
            if t5 and nl:
                t5["nw"] = {"text": nl}
            r["tr5"] = t5
        except Exception as e:  # noqa: BLE001
            errors.append(f"{s} TR5: {type(e).__name__}: {str(e)[:80]}")
        try:  # analisa tambahan Daily: garis, supply/demand, stochastic, potensi squeeze (cloud/sqz.py) — keterangan saja
            import sqz
            r["sqz"] = sqz.analyze(dfs["1d"], r["price"], r.get("chg24"), r.get("funding"), fh, r.get("oi_c24"))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{s} SQZ: {type(e).__name__}: {str(e)[:80]}")
        try:  # penyaring breakout & retest H4 + indikator 15m–Daily untuk ① dan ② (cloud/brk.py) + rekam jejak nyata
            import brk
            import mtf
            try:
                m15 = router.get_ohlcv("crypto", s, "15m").df
            except Exception:  # noqa: BLE001
                try:
                    m15 = okx_candles(get_json, s, "15m")
                except Exception:  # noqa: BLE001
                    m15 = None
            brk.apply(r, brk.sides(s, r["price"], dfs["4h"], dfs["1d"], btc1d), mtf.analyze({"15m": m15, "1h": dfs["1h"], "4h": dfs["4h"], "1d": dfs["1d"]}))
            brk.log_row(state, r, dfs["1h"], time.time())
        except Exception as e:  # noqa: BLE001
            errors.append(f"{s} BRK: {type(e).__name__}: {str(e)[:80]}")
        rows.append(r)
        key = f"crypto:{s}"
        have = charts.get(key) or {}
        if not ("4h" in have and "1h" in have):
            ch = {}
            for tf, n in (("4h", 180), ("1h", 240), ("1d", 365)):
                if dfs.get(tf) is not None and tf not in have:
                    ch[tf] = ohlc_fn(dfs[tf], n)
            if ch:
                charts[f"sop:{s}"] = ch
    # SOP Lesson 1 & 3: urut OI 4 jam terbesar; Tier 1 maks 5, Tier 2 maks 10 (sisanya turun tier)
    rows.sort(key=lambda r: (r["tier"], not r["ready"], -(r["oi_c4"] if r["oi_c4"] is not None else -999), -(r["vol24"] or 0)))
    for t, cap in ((1, int(cfg["max_tier1"])), (2, int(cfg["max_tier2"]))):
        for r in [x for x in rows if x["tier"] == t][cap:]:
            r["tier"], r["ready"] = t + 1, False
            r["tier_why"] = f"Tier {t} penuh (maks {cap} koin, SOP watchlist) — prioritas lebih rendah. " + r["tier_why"]
    rows.sort(key=lambda r: (r["tier"], not r["ready"], -(r["oi_c4"] if r["oi_c4"] is not None else -999), -(r["vol24"] or 0)))
    btc = by.get("BTC")
    try:
        import brk
        brk_pub = brk.public(state, btc1d)
    except Exception as e:  # noqa: BLE001
        brk_pub = None
        errors.append(f"BRK: {type(e).__name__}: {str(e)[:80]}")
    # ringkasan syarat inti yang menahan koin (tampil di daftar Futures) → terlihat kenapa Tier 1 / siap entry jarang
    nm = {"volume": "volume", "vol_mcap": "volume/market cap", "fomo": "FOMO", "funding": "funding", "oi": "OI", "struktur": "struktur 4J", "rr": "R:R"}
    fl = [[c["key"] for c in r["checks"] if c["core"] and c["ok"] is False] for r in rows]
    cnt = {k: sum(k in x for x in fl) for k in nm}
    one = {k: sum(x == [k] for x in fl) for k in nm}
    show = lambda d: ", ".join(f"{nm[k]} {v}" for k, v in sorted(d.items(), key=lambda t: -t[1]) if v) or "–"  # noqa: E731
    src += f" · Tidak lolos: {show(cnt)} · Hanya kurang satu syarat: {show(one)}"
    return {"news": nw, "brk": brk_pub, "generated_at": now.isoformat(timespec="minutes"), "source": src, "source_note": note, "config": cfg, "rows": rows,
            "counts": {t: sum(1 for r in rows if r["tier"] == t) for t in (1, 2, 3)},
            "btc": {"funding": btc["funding"], "chg24": btc["chg24"], "vol24": btc["vol24"], "oi": btc["oi"]} if btc else None,
            "errors": errors[:20]}


def events(res: dict, state: dict, now, send_daily: bool) -> tuple[list[dict], str | None]:
    """Event Telegram: koin naik ke Tier 1 dan trigger entry baru di zona; ringkasan screening pagi."""
    prev = state.get("sop_last") or {}
    first = not prev
    nl = None
    try:
        import news
        nl = news.ringkas(res.get("news"))
    except Exception:  # noqa: BLE001
        pass
    cur, evs = {}, []
    cfg = res["config"]
    for r in res["rows"]:
        s, pl = r["symbol"], r["plan"]
        trig_t = max((t["t"] for t in r["triggers"]), default=None)
        loc = next((c["ok"] for c in r["checks"] if c["key"] == "lokasi"), False)
        zone = bool(r["tier"] == 1 and loc and pl)
        cur[s] = {"tier": r["tier"], "trig": trig_t, "side": r["side"], "zone": zone, "ready": bool(r["ready"])}
        p = prev.get(s) or {}
        if first:
            continue
        side = "LONG" if r["side"] == "bullish" else "SHORT"
        size = ""
        if pl:
            per = abs(pl["entry"] - pl["sl"])
            if cfg.get("modal_usd"):
                q = cfg["modal_usd"] * cfg["risk_pct"] / 100 / per
                size = f" Ukuran posisi (risiko {cfg['risk_pct']:g}% dari modal ${cfg['modal_usd']:,.0f}): {q:.6g} {s} ≈ ${q * pl['entry']:,.0f}."
            else:
                size = f" Ukuran posisi = (modal × {cfg['risk_pct']:g}%) ÷ {per:.6g}."
        if r["tier"] == 1 and p.get("tier") != 1 and pl:
            evs.append({"kind": "sop_tier1", "short": f"⭐ TIER 1 ({side}) {r.get('alert_text') or s}"})
        if r["ready"] and trig_t and pl and (trig_t != p.get("trig") or not p.get("ready", True)):
            names = ", ".join(t["name"] for t in r["triggers"][:2])
            evs.append({"kind": "sop_entry", "short": f"🎯 {s} SIAP ENTRY {side} — trigger 1 jam: {names}. Harga {r['price']:g} · Entry ±{pl['entry']:g}, "
                                                    f"SL {pl['sl']:g}, TP1 {pl['tp1']:g}, TP2 {pl['tp2']:g}, R:R 1:{pl['rr']}.{size}" + (f" {nl}" if nl else "")})
        elif zone and not p.get("zone", zone):  # format lama (tanpa "zone") tidak memicu alert massal
            evs.append({"kind": "sop_zone", "short": f"📍 {s} MASUK AREA ENTRY {side}: harga {r['price']:g}, zona {pl['zone_lo']:g}–{pl['zone_hi']:g}. "
                                                   f"Tunggu trigger 1 jam (rejection/engulfing/BoS minor). SL {pl['sl']:g} · TP1 {pl['tp1']:g} · R:R 1:{pl['rr']}."})
        if p.get("tier") == 1 and r["tier"] != 1:
            evs.append({"kind": "sop_drop", "short": f"⚠️ {s} turun dari Tier 1 ke Tier {r['tier']}: {r['tier_why']}"})
    state["sop_last"] = cur
    daily = None
    if send_daily:
        t1 = [r for r in res["rows"] if r["tier"] == 1]
        t2 = [r for r in res["rows"] if r["tier"] == 2]
        lines = [f"📋 Screening SOP · {now.strftime('%d %b %H:%M')} WIB",
                 f"{len(res['rows'])} koin futures volume terbesar dicek · Tier 1: {len(t1)} · Tier 2: {len(t2)}"]
        if res.get("btc") and res["btc"]["funding"] is not None and res["btc"]["chg24"] is not None:
            lines.append(f"BTC: {res['btc']['chg24']:+.2f}% 24j · funding {res['btc']['funding']:+.4f}%")
        nw = res.get("news")
        if nw:
            lines.append("\n📰 " + (nl or "Berita & pasar kripto: normal, tidak ada guncangan besar 24 jam terakhir."))
            ev = [e for e in nw["agenda"] if 0 <= e["t"] - now.timestamp() <= 7 * 86400]
            if ev:
                lines.append("📅 " + " · ".join(f"{news.jam_wib(e['t'])} {e['nama']}" for e in ev[:3]))
            ing = news.pengingat(now.timestamp())
            if ing:
                lines.append("⏰ " + ing)
        if t1:
            lines.append("\n⭐ TIER 1 — Prime setup")
            for r in t1[:8]:
                pl = r["plan"]
                lines.append(f"• {r['symbol']} {'LONG' if r['side'] == 'bullish' else 'SHORT'} · zona {pl['zone_lo']:g}–{pl['zone_hi']:g} · SL {pl['sl']:g} · "
                             f"TP1 {pl['tp1']:g} · R:R 1:{pl['rr']}" + (" · 🎯 trigger aktif" if r["ready"] else ""))
        if t2:
            lines.append("\n👀 TIER 2 — On watch")
            for r in t2[:8]:
                miss = [c["title"].lower() for c in r["checks"] if c["core"] and c["ok"] is False]
                lines.append(f"• {r['symbol']} ({r['side']}) — kurang: {', '.join(miss) or '–'}")
        if not t1 and not t2:
            lines.append("\nTidak ada setup layak hari ini. Quality > quantity — tidak wajib entry setiap hari.")
        lines.append("\nDetail & rencana: tab Screening di dashboard. Bukan perintah transaksi.")
        daily = "\n".join(lines)
    return evs, daily
