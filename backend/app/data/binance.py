"""Binance public market data (tanpa API key). Spot USDT pairs."""
import os

import pandas as pd

from .base import DataMeta, DataUnavailable, OHLCV, finalize, iso, now_utc
from .http import get_json

# data-api.binance.vision adalah endpoint market data publik Binance.
BASE = os.getenv("BINANCE_BASE_URL", "https://data-api.binance.vision").rstrip("/")
SOURCE = "Binance Spot API"


def pair(symbol: str) -> str:
    s = symbol.upper().replace("/", "").replace("-", "")
    return s if s.endswith(("USDT", "FDUSD", "USDC")) else s + "USDT"


def klines(symbol: str, timeframe: str, limit: int = 500) -> OHLCV:
    p = pair(symbol)
    raw = get_json(f"{BASE}/api/v3/klines", SOURCE, params={"symbol": p, "interval": timeframe, "limit": min(limit, 1000)})
    if not isinstance(raw, list) or not raw:
        raise DataUnavailable(f"{SOURCE}: tidak ada data untuk {p}", SOURCE)
    df = pd.DataFrame(
        [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])] for r in raw],
        columns=["time", "open", "high", "low", "close", "volume"],
    )
    df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
    df = df.set_index("time")
    now = now_utc()
    meta = DataMeta(
        source=SOURCE,
        source_url=f"{BASE}/api/v3/klines?symbol={p}&interval={timeframe}",
        data_type="realtime",
        fetched_at=iso(now),
        market="crypto",
        symbol=symbol.upper(),
        currency="USDT",
        last_price=float(df["close"].iloc[-1]),  # termasuk candle berjalan; hanya untuk tampilan harga
        last_price_time=iso(now),
    )
    return finalize(df, meta, timeframe, now)


def klines_history(symbol: str, timeframe: str, total: int = 3000) -> OHLCV:
    """Riwayat lebih panjang untuk backtest (paginasi mundur memakai endTime)."""
    p = pair(symbol)
    rows: list = []
    end = None
    while len(rows) < total:
        params = {"symbol": p, "interval": timeframe, "limit": 1000}
        if end is not None:
            params["endTime"] = end
        raw = get_json(f"{BASE}/api/v3/klines", SOURCE, params=params)
        if not raw:
            break
        rows = raw + rows
        end = int(raw[0][0]) - 1
        if len(raw) < 1000:
            break
    if not rows:
        raise DataUnavailable(f"{SOURCE}: tidak ada data untuk {p}", SOURCE)
    df = pd.DataFrame([[int(r[0]), *map(float, r[1:6])] for r in rows[-total:]],
                      columns=["time", "open", "high", "low", "close", "volume"])
    df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
    now = now_utc()
    meta = DataMeta(source=SOURCE, source_url=f"{BASE}/api/v3/klines?symbol={p}&interval={timeframe}",
                    data_type="historical", fetched_at=iso(now), market="crypto", symbol=symbol.upper(), currency="USDT")
    return finalize(df.set_index("time"), meta, timeframe, now)


def ticker_24h(symbols: list[str]) -> list[dict]:
    import json

    pairs = [pair(s) for s in symbols]
    raw = get_json(f"{BASE}/api/v3/ticker/24hr", SOURCE, params={"symbols": json.dumps(pairs, separators=(",", ":"))})
    out = []
    for r in raw:
        out.append(
            {
                "symbol": r["symbol"].removesuffix("USDT"),
                "price": float(r["lastPrice"]),
                "change_pct": float(r["priceChangePercent"]),
                "quote_volume": float(r["quoteVolume"]),
                "time": iso(pd.Timestamp(int(r["closeTime"]), unit="ms", tz="UTC")),
            }
        )
    return out
