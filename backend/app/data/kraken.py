"""Kraken public OHLC (tanpa API key) — cadangan bila Binance tidak bisa diakses dari lokasi server."""
import pandas as pd

from .base import DataMeta, DataUnavailable, OHLCV, finalize, iso, now_utc
from .http import get_json

BASE = "https://api.kraken.com/0/public"
SOURCE = "Kraken Spot API (cadangan)"
INTERVAL = {"15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440, "1w": 10080}
ALIAS = {"BTC": "XBT", "DOGE": "XDG"}


def klines(symbol: str, timeframe: str) -> OHLCV:
    base = symbol.upper().removesuffix("USDT")
    pair = f"{ALIAS.get(base, base)}USD"
    raw = get_json(f"{BASE}/OHLC", SOURCE, params={"pair": pair, "interval": INTERVAL[timeframe]})
    if raw.get("error"):
        raise DataUnavailable(f"{SOURCE}: {', '.join(raw['error'])}", SOURCE)
    res = raw.get("result") or {}
    rows = next((v for k, v in res.items() if k != "last"), None)
    if not rows:
        raise DataUnavailable(f"{SOURCE}: tidak ada data untuk {pair}", SOURCE)
    df = pd.DataFrame([[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[6])] for r in rows],
                      columns=["time", "open", "high", "low", "close", "volume"])
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    now = now_utc()
    meta = DataMeta(source=SOURCE, source_url=f"{BASE}/OHLC?pair={pair}&interval={INTERVAL[timeframe]}", data_type="realtime",
                    fetched_at=iso(now), market="crypto", symbol=base, currency="USD",
                    last_price=float(df["close"].iloc[-1]), last_price_time=iso(now))
    return finalize(df.set_index("time"), meta, timeframe, now)
