"""Data DEMO sintetis — HANYA untuk pengujian. Selalu berlabel is_demo=True dan tidak pernah
dipakai di mode live, sehingga tidak tercampur dengan data pasar aktual."""
import hashlib

import numpy as np
import pandas as pd

from .base import TIMEFRAMES, DataMeta, OHLCV, finalize, iso, now_utc

DEMO_WARNING = "DATA DEMO — sintetis untuk pengujian, bukan harga pasar."


def _seed(*parts: str) -> int:
    return int(hashlib.sha256("|".join(parts).encode()).hexdigest()[:8], 16)


def ohlcv(market: str, symbol: str, timeframe: str, bars: int = 600) -> OHLCV:
    rng = np.random.default_rng(_seed(market, symbol.upper(), timeframe))
    step = pd.Timedelta(seconds=TIMEFRAMES[timeframe])
    now = now_utc()
    end = pd.Timestamp(now).floor("15min" if timeframe == "15m" else "h")
    idx = pd.date_range(end=end, periods=bars, freq=step, tz="UTC")
    base = {"crypto": 100.0, "us": 150.0, "idx": 4000.0}[market]
    vol = {"crypto": 0.02, "us": 0.012, "idx": 0.015}[market] * np.sqrt(TIMEFRAMES[timeframe] / 86400) ** 0.5
    drift = rng.normal(0, 0.0008)
    regime = np.sin(np.linspace(0, rng.uniform(2, 6) * np.pi, bars)) * vol * 0.6
    rets = rng.normal(drift, vol, bars) + regime * 0.15
    close = base * rng.uniform(0.3, 3) * np.exp(np.cumsum(rets))
    open_ = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, vol / 4, bars))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, vol / 2, bars)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, vol / 2, bars)))
    volume = rng.lognormal(12, 0.5, bars) * (1 + 3 * (rng.random(bars) > 0.97))
    df = pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx)
    df.index.name = "time"
    meta = DataMeta(
        source="DEMO",
        source_url="",
        data_type="demo",
        fetched_at=iso(now),
        market=market,
        symbol=symbol.upper(),
        currency={"crypto": "USDT", "us": "USD", "idx": "IDR"}[market],
        is_demo=True,
        warnings=[DEMO_WARNING],
    )
    return finalize(df, meta, timeframe, now)


def crypto_markets(symbols: list[str]) -> list[dict]:
    out = []
    for i, s in enumerate(symbols):
        rng = np.random.default_rng(_seed("mkt", s))
        mcap = float(10 ** rng.uniform(8, 11.5))
        circ = float(rng.uniform(0.2, 1.0))
        out.append(
            {
                "id": s.lower(), "symbol": s, "name": f"{s} (DEMO)", "price": float(rng.uniform(0.1, 500)),
                "market_cap": mcap, "rank": i + 1, "fdv": mcap / circ, "volume_24h": mcap * float(rng.uniform(0.005, 0.2)),
                "circulating_supply": circ * 1e9, "total_supply": 1e9, "max_supply": 1e9,
                "ath_change_pct": float(-rng.uniform(5, 90)), "change_24h_pct": float(rng.normal(0, 4)),
                "change_7d_pct": float(rng.normal(0, 10)), "change_30d_pct": float(rng.normal(0, 20)),
                "last_updated": iso(now_utc()), "is_stablecoin": False, "is_demo": True,
            }
        )
    return out
