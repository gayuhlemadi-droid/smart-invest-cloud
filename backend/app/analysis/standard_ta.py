"""ENGINE 1 — Standard Technical Analysis.

Berdiri sendiri: tidak membaca keputusan Kalimasada. Aturan entry/exit dipakai identik
untuk sinyal live dan backtest agar hasil uji mencerminkan sinyal yang ditampilkan.
Sistem ini long-only (beli/keluar), sesuai pasar spot dan saham.
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd

from . import indicators as ind
from . import structure as st

DEFAULT_PARAMS = {
    "rsi_min": 50, "rsi_max": 70, "adx_min": 20,
    "atr_sl_mult": 1.5, "tp1_r": 1.5, "tp2_r": 3.0,
    "signal_valid_bars": 3, "buy_score_min": 60, "sell_score_max": 40,
}
MIN_BARS = 220  # EMA200 butuh riwayat cukup


def signals(df: pd.DataFrame, I: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Sinyal kausal per bar (dievaluasi saat candle tutup)."""
    c = df["close"]
    trend_ok = (c > I["ema50"]) & (I["ema20"] > I["ema50"]) & (c > I["ema200"])
    mom_ok = I["rsi14"].between(p["rsi_min"], p["rsi_max"]) & (I["adx"] > p["adx_min"]) & (I["pdi"] > I["mdi"])
    macd_up = (I["hist"] > 0) & (I["hist"].shift(1) <= 0)
    reclaim = (c > I["ema20"]) & (c.shift(1) <= I["ema20"].shift(1))
    entry = trend_ok & mom_ok & (macd_up | reclaim)
    macd_dn = (I["hist"] < 0) & (I["hist"].shift(1) >= 0)
    exit_ = (c < I["ema50"]) | (macd_dn & (I["rsi14"] < 50))
    return pd.DataFrame({"entry": entry.fillna(False), "exit": exit_.fillna(False)})


def _score(df: pd.DataFrame, I: pd.DataFrame, struct: dict, bo: dict, div: str | None, sr: dict, patterns: list[str]):
    last, c = SimpleNamespace(**I.iloc[-1].to_dict()), float(df["close"].iloc[-1])
    reasons, risks = [], []

    t = 0.0
    if c > last.ema20: t += .2
    if last.ema20 > last.ema50: t += .25
    if last.ema50 > last.ema200: t += .25
    if c > last.ema200: t += .15
    if last.adx > 20 and last.pdi > last.mdi: t += .15
    if t >= .75: reasons.append("Tren naik: harga di atas EMA 20/50/200 dan EMA tersusun bullish.")
    elif t <= .25: risks.append("Tren turun: harga di bawah EMA utama.")

    r = last.rsi14
    rsi_s = 1 if 50 <= r <= 70 else .6 if r > 70 else .5 if r >= 40 else .1
    hist_rise = I["hist"].iloc[-1] > I["hist"].iloc[-2]
    m = .4 * rsi_s + .35 * (last.hist > 0) + .25 * hist_rise
    if r > 70: risks.append(f"RSI 14 = {r:.0f} (overbought); rawan koreksi jangka pendek.")
    if r < 30: reasons.append(f"RSI 14 = {r:.0f} (oversold); potensi pantulan, belum konfirmasi tren.")
    if last.hist > 0 and hist_rise: reasons.append("MACD histogram positif dan menguat.")

    obv_slope = I["obv"].iloc[-1] - I["obv"].iloc[-21] if len(I) > 21 else 0
    up_bar = df["close"].iloc[-1] > df["open"].iloc[-1]
    v = .4 * (obv_slope > 0) + .3 * (c > last.vwap if pd.notna(last.vwap) else .5) + .3 * (up_bar and last.vol_ratio > 1.2)
    if last.vol_ratio > 2: (reasons if up_bar else risks).append(f"Volume {last.vol_ratio:.1f}× rata-rata 20 bar pada candle {'naik' if up_bar else 'turun'}.")

    s = {"naik": .35, "tidak jelas": .15, "turun": 0}[struct["trend"]]
    if bo["breakout_up"]: s += .2; reasons.append("Breakout di atas high 20 bar dengan volume.")
    if bo["false_breakout"]: s -= .15; risks.append("False breakout: harga kembali ke bawah level yang ditembus.")
    if bo["breakdown"]: s -= .2; risks.append("Breakdown di bawah low 20 bar.")
    if div == "bullish": s += .15; reasons.append("Bullish divergence RSI.")
    if div == "bearish": s -= .15; risks.append("Bearish divergence RSI.")
    if struct["mss"] == "bullish": s += .15; reasons.append("Market structure shift bullish.")
    if struct["mss"] == "bearish": s -= .15; risks.append("Market structure shift bearish.")
    if sr["support"] and (c - sr["support"][0]["price"]) < last.atr: s += .15
    if sr["resistance"] and (sr["resistance"][0]["price"] - c) < last.atr: risks.append("Dekat resistance terdekat.")
    if any("Bullish" in x or "Hammer" in x for x in patterns): s += .1
    s = float(np.clip(s, 0, 1))

    comps = {"trend": (t, 30), "momentum": (m, 25), "volume": (v, 15), "structure": (s, 30)}
    score = sum(val * w for val, w in comps.values())
    return round(score, 1), {k: round(val * w, 1) for k, (val, w) in comps.items()}, reasons, risks


def levels(df: pd.DataFrame, I: pd.DataFrame, sr: dict, struct: dict, p: dict) -> dict:
    c, a = float(df["close"].iloc[-1]), float(I["atr"].iloc[-1])
    entry_lo = max(float(I["ema20"].iloc[-1]), c - .5 * a)
    entry_lo = min(entry_lo, c)
    entry = (entry_lo + c) / 2
    swing_low = struct.get("last_swing_low")
    if swing_low and 0 < entry - swing_low < 3 * a:
        sl, sl_basis = swing_low - .2 * a, "di bawah swing low terakhir − 0,2 ATR"
    else:
        sl, sl_basis = entry - p["atr_sl_mult"] * a, f"{p['atr_sl_mult']} × ATR di bawah entry"
    risk = entry - sl
    res = [x["price"] for x in sr["resistance"]]
    tp1 = next((x for x in res if x - entry >= risk), entry + p["tp1_r"] * risk)
    nxt = next((x for x in res if x > tp1 and x - entry <= 5 * risk), None)
    tp2 = nxt if nxt else max(entry + p["tp2_r"] * risk, tp1 + .5 * risk)
    return {
        "entry_low": entry_lo, "entry_high": c, "entry_ref": entry, "stop_loss": sl, "sl_basis": sl_basis,
        "tp1": tp1, "tp2": tp2, "risk_reward_tp1": (tp1 - entry) / risk if risk > 0 else None,
        "risk_reward_tp2": (tp2 - entry) / risk if risk > 0 else None,
        "invalidation": f"Candle tutup di bawah {sl:.6g} atau di bawah EMA 50 ({float(I['ema50'].iloc[-1]):.6g}).",
    }


def analyze(df: pd.DataFrame, timeframe: str, params: dict | None = None) -> dict:
    p = {**DEFAULT_PARAMS, **(params or {})}
    if len(df) < MIN_BARS:
        return {"engine": "standard", "timeframe": timeframe, "recommendation": "INSUFFICIENT_DATA", "score": None,
                "reasons": [], "risks": [f"Hanya {len(df)} candle; butuh minimal {MIN_BARS} untuk EMA 200."], "confidence": 0}
    intraday = timeframe in ("15m", "1h", "4h")
    I = ind.compute_all(df, intraday)
    struct = st.market_structure(df)
    sr = st.support_resistance(df, float(I["atr"].iloc[-1]))
    bo = st.breakout(df, I["vol_ratio"])
    div = st.divergence(df, I["rsi14"])
    pats = st.candle_patterns(df)
    score, comps, reasons, risks = _score(df, I, struct, bo, div, sr, pats)
    sig = signals(df, I, p)
    n = p["signal_valid_bars"]
    recent_entry = sig["entry"].tail(n)
    entry_age = int(n - 1 - np.flatnonzero(recent_entry.to_numpy())[-1]) if recent_entry.any() else None
    exit_now = bool(sig["exit"].iloc[-1])
    if entry_age is not None and not exit_now and score >= p["buy_score_min"]:
        rec = "BUY"
        reasons.insert(0, f"Sinyal entry Standard TA aktif ({'candle terakhir' if entry_age == 0 else f'{entry_age} candle lalu'}).")
    elif exit_now and score <= p["sell_score_max"]:
        rec = "SELL"
        risks.insert(0, "Kondisi exit Standard TA terpenuhi (tutup di bawah EMA 50 atau MACD berbalik turun).")
    else:
        rec = "WAIT"
    last = I.iloc[-1]
    L = SimpleNamespace(**last.to_dict())
    return {
        "engine": "standard", "timeframe": timeframe, "recommendation": rec, "score": score, "components": comps,
        "trend": struct["trend"], "structure": struct,
        "momentum": "bullish" if L.hist > 0 and L.rsi14 > 50 else "bearish" if L.hist < 0 and L.rsi14 < 50 else "netral",
        "signal_bar_age": entry_age, "exit_signal": exit_now,
        "levels": levels(df, I, sr, struct, p), "support_resistance": sr, "breakout": bo, "divergence": div,
        "liquidity_sweep": st.liquidity_sweep(df), "fvg": st.fair_value_gaps(df),
        "order_blocks": st.order_blocks(df, I["atr"]), "candles": pats,
        "volume_profile": {k: v for k, v in ind.volume_profile(df).items() if k != "bins"},
        "indicators": {k: (None if pd.isna(v) else round(float(v), 6)) for k, v in last.items()},
        "reasons": reasons, "risks": risks, "params": p,
    }


def mtf_summary(results: dict[str, dict], primary: str) -> dict:
    """Bandingkan arah timeframe kecil dengan timeframe besar."""
    order = ["15m", "1h", "4h", "1d", "1w"]

    def bias(r: dict) -> str:
        if r.get("score") is None:
            return "n/a"
        return "bullish" if r["score"] >= 60 and r["trend"] != "turun" else "bearish" if r["score"] <= 40 else "netral"

    rows = {tf: bias(r) for tf, r in results.items()}
    higher = [rows[tf] for tf in order if tf in rows and order.index(tf) > order.index(primary) and rows[tf] != "n/a"]
    pb = rows.get(primary, "n/a")
    if not higher or pb in ("n/a", "netral"):
        status = "belum bisa dinilai" if not higher else "netral"
    elif all(h == pb for h in higher):
        status = "searah"
    elif any(h != pb and h != "netral" for h in higher):
        status = "bertentangan"
    else:
        status = "sebagian searah"
    return {"bias": rows, "primary": primary, "alignment": status}
