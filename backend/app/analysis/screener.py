"""Stock & Crypto Screener (timeframe harian).

Skor hanya dibangun dari data yang benar-benar tersedia. Faktor yang datanya belum ada
(fundamental saham, whale, on-chain) TIDAK dianggap positif; ia menurunkan kelengkapan data
dan tingkat keyakinan.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ..cache import cache
from ..config import settings
from ..data import router
from ..data.base import DataUnavailable, iso, now_utc
from ..data.universe import CRYPTO_CATEGORY, CRYPTO_FALLBACK, IDX, US
from . import indicators as ind
from . import standard_ta

CATEGORIES = [(85, "Strong Opportunity"), (70, "Buy Watchlist"), (50, "Wait / Neutral"), (30, "Weak"), (0, "Avoid")]


def category(score: float) -> str:
    return next(name for th, name in CATEGORIES if score >= th)


def _flags(df, std: dict) -> dict:
    I = ind.compute_all(df, intraday=False)
    rsi, hist, obv, c = I["rsi14"], I["hist"], I["obv"], df["close"]
    bb_w = I["bb_width"]
    bo = std["breakout"]
    dist = bo.get("distance_to_high_pct")
    squeeze = bool(bb_w.iloc[-1] < bb_w.tail(60).median()) if bb_w.notna().sum() > 60 else False
    price_chg20 = float(c.iloc[-1] / c.iloc[-21] - 1) if len(c) > 21 else 0
    return {
        "unusual_volume": bool(I["vol_ratio"].iloc[-1] > 2),
        "momentum_rising": bool(rsi.iloc[-1] > 50 and rsi.iloc[-1] > rsi.iloc[-6] and hist.iloc[-1] > hist.iloc[-2] > hist.iloc[-3]),
        "near_breakout": bool(dist is not None and 0 <= dist <= 3 and squeeze),
        "breakout": bool(bo["breakout_up"]),
        "accumulation": bool(obv.iloc[-1] > obv.iloc[-21] and abs(price_chg20) <= 0.05) if len(obv) > 21 else False,
        "reversal_potential": bool(std.get("divergence") == "bullish" or std["structure"].get("mss") == "bullish"
                                   or (rsi.iloc[-1] < 35 and any("Bullish" in p or "Hammer" in p for p in std.get("candles", [])))),
        "vol_ratio": round(float(I["vol_ratio"].iloc[-1]), 2) if np.isfinite(I["vol_ratio"].iloc[-1]) else None,
        "change_20d_pct": round(price_chg20 * 100, 2),
    }


FLAG_TEXT = {
    "unusual_volume": "Volume tidak biasa (>2× rata-rata)", "momentum_rising": "Momentum meningkat",
    "near_breakout": "Mendekati breakout (≤3% dari high 20 hari, volatilitas menyempit)", "breakout": "Breakout terkonfirmasi",
    "accumulation": "Indikasi akumulasi (OBV naik, harga mendatar)", "reversal_potential": "Potensi pembalikan tren",
}


def _market_score(m: dict) -> tuple[float, list[str], list[str]]:
    """Skor pasar & likuiditas kripto (0..1) dari data CoinGecko."""
    reasons, risks = [], []
    mcap, vol = m.get("market_cap") or 0, m.get("volume_24h") or 0
    size = min(1, max(0, math.log10(mcap / 1e8) / math.log10(500))) if mcap > 0 else 0
    liq = min(1, (vol / mcap) / 0.1) if mcap else 0
    circ, mx = m.get("circulating_supply"), m.get("max_supply") or m.get("total_supply")
    dil = min(1, max(0, (circ / mx - 0.3) / 0.6)) if circ and mx else 0.4
    if m.get("fdv") and mcap and m["fdv"] / mcap > 2:
        risks.append(f"FDV {m['fdv'] / mcap:.1f}× market cap: potensi tekanan suplai dari unlock.")
    if mcap and mcap < 1e8:
        risks.append("Market cap < $100 juta: rawan volatilitas ekstrem dan manipulasi.")
    if mcap and vol / mcap < 0.01:
        risks.append("Volume 24 jam < 1% market cap: likuiditas tipis.")
    if size > .7:
        reasons.append("Kapitalisasi besar dan likuid.")
    return .45 * size + .35 * liq + .2 * dil, reasons, risks


def _evaluate(market: str, symbol: str, extra: dict | None = None) -> dict | None:
    try:
        d = router.get_ohlcv(market, symbol, "1d")
    except DataUnavailable as e:
        return {"market": market, "symbol": symbol, "error": str(e)}
    std = standard_ta.analyze(d.df, "1d")
    if std["score"] is None:
        return {"market": market, "symbol": symbol, "error": "Data historis belum cukup"}
    fl = _flags(d.df, std)
    tech = std["score"] / 100
    reasons = std["reasons"][:3] + [FLAG_TEXT[k] for k in FLAG_TEXT if fl.get(k)]
    risks = list(std["risks"][:3])
    available = {"technical": True, "market_liquidity": False, "fundamental": False, "whale": False}
    if market == "crypto" and extra:
        ms, r2, k2 = _market_score(extra)
        available["market_liquidity"] = True
        score = 100 * (.6 * tech + .4 * ms)
        reasons += r2
        risks += k2
    else:
        score = 100 * tech
        risks.append("Data fundamental belum terhubung; skor hanya teknikal.")
    if d.meta.stale:
        risks.insert(0, "Data terlambat.")
    completeness = sum(available.values()) / len(available)
    clarity = abs(score - 50) / 50
    confidence = round(100 * completeness * (0.6 + 0.4 * clarity))
    meta = d.meta
    return {
        "market": market, "symbol": symbol, "name": (extra or {}).get("name") or symbol,
        "sector": (IDX.get(symbol) or US.get(symbol) or (None, CRYPTO_CATEGORY.get(symbol, "")))[1],
        "score": round(score, 1), "category": category(score), "recommendation": std["recommendation"],
        "technical_score": std["score"], "trend": std["trend"], "flags": fl, "reasons": reasons, "risks": risks,
        "timeframe": "1D — swing beberapa hari hingga minggu", "confidence": confidence,
        "data_completeness": available, "price": meta.last_price, "price_time": meta.last_price_time,
        "currency": meta.currency, "market_cap": (extra or {}).get("market_cap"),
        "levels": {k: std["levels"].get(k) for k in ("entry_low", "entry_high", "stop_loss", "tp1", "tp2", "risk_reward_tp1")},
        "source": meta.source, "data_type": meta.data_type, "is_demo": meta.is_demo,
    }


def run(market: str, limit: int = 40) -> dict:
    mode = settings.mode
    key = f"screener:{mode}:{market}:{limit}"
    hit = cache.get_json(key)
    if hit:
        return hit
    extras: dict[str, dict] = {}
    warnings = []
    if market == "crypto":
        try:
            rows, _ = router.crypto_markets(100)
            rows = [r for r in rows if not r.get("is_stablecoin")][:limit]
            extras = {r["symbol"]: r for r in rows}
            symbols = list(extras)
        except DataUnavailable as e:
            warnings.append(f"Data market cap tidak tersedia ({e}); memakai daftar cadangan tanpa skor likuiditas.")
            symbols = CRYPTO_FALLBACK
    else:
        symbols = list((IDX if market == "idx" else US).keys())[:limit]
    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(lambda s: _evaluate(market, s, extras.get(s)), symbols))
    ok = [r for r in results if r and "error" not in r]
    failed = [r for r in results if r and "error" in r]
    ok.sort(key=lambda r: -r["score"])
    out = {
        "market": market, "generated_at": iso(now_utc()), "count": len(ok),
        "top10": ok[:10],
        "lists": {
            "strong_buy": [r for r in ok if r["category"] == "Strong Opportunity" and r["recommendation"] == "BUY"][:10],
            "unusual_volume": [r for r in ok if r["flags"]["unusual_volume"]][:10],
            "momentum_rising": [r for r in ok if r["flags"]["momentum_rising"]][:10],
            "near_breakout": [r for r in ok if r["flags"]["near_breakout"] or r["flags"]["breakout"]][:10],
            "accumulation": [r for r in ok if r["flags"]["accumulation"]][:10],
            "reversal": [r for r in ok if r["flags"]["reversal_potential"]][:10],
        },
        "all": ok, "failed": failed, "warnings": warnings,
        "is_demo": settings.is_demo,
        "note": "Skor tinggi bukan kepastian keuntungan. Kategori: 85–100 Strong Opportunity, 70–84 Buy Watchlist, 50–69 Wait/Neutral, 30–49 Weak, 0–29 Avoid.",
    }
    cache.set_json(key, out, 900)
    return out
