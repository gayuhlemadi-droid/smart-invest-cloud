"""Yahoo Finance chart endpoint untuk saham IDX (.JK), AS, dan indeks.

Catatan lisensi: endpoint ini tidak resmi dan datanya tertunda (delayed). Untuk produksi
komersial gunakan provider berlisensi (mis. Finnhub/Polygon untuk AS, vendor data BEI untuk IDX).
"""
import pandas as pd

from .base import DataMeta, DataUnavailable, OHLCV, finalize, iso, now_utc
from .http import get_json

BASE = "https://query1.finance.yahoo.com/v8/finance/chart"
SOURCE = "Yahoo Finance (tidak resmi, delayed)"
INDEX_MAP = {"IHSG": "^JKSE", "JKSE": "^JKSE", "SPX": "^GSPC", "SP500": "^GSPC", "NASDAQ": "^IXIC", "IXIC": "^IXIC", "DJI": "^DJI", "LQ45": "^JKLQ45"}
TF_MAP = {"15m": ("15m", "60d"), "30m": ("30m", "60d"), "1h": ("60m", "730d"), "4h": ("60m", "730d"), "1d": ("1d", "5y"), "1w": ("1wk", "10y")}


def yahoo_symbol(market: str, symbol: str) -> str:
    s = symbol.upper()
    if s in INDEX_MAP:
        return INDEX_MAP[s]
    if market == "idx" and not s.endswith(".JK") and not s.startswith("^"):
        return s + ".JK"
    return s


def chart(market: str, symbol: str, timeframe: str) -> OHLCV:
    ysym = yahoo_symbol(market, symbol)
    interval, rng = TF_MAP[timeframe]
    raw = get_json(f"{BASE}/{ysym}", SOURCE, params={"interval": interval, "range": rng, "includePrePost": "false"})
    res = (raw.get("chart") or {}).get("result")
    if not res:
        err = ((raw.get("chart") or {}).get("error") or {}).get("description", "tidak ada data")
        raise DataUnavailable(f"{SOURCE}: {ysym} — {err}", SOURCE)
    r = res[0]
    ts = r.get("timestamp") or []
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    if not ts or not q:
        raise DataUnavailable(f"{SOURCE}: {ysym} tanpa data harga", SOURCE)
    df = pd.DataFrame(
        {"open": q.get("open"), "high": q.get("high"), "low": q.get("low"), "close": q.get("close"), "volume": q.get("volume")},
        index=pd.to_datetime(ts, unit="s", utc=True),
    )
    df.index.name = "time"
    m = r.get("meta") or {}
    warnings = []
    if timeframe == "4h":
        df = df.resample("4h", origin="start_day").agg(
            {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
        ).dropna(subset=["close"])
        warnings.append("Candle 4 jam dibentuk dari agregasi candle 1 jam.")
    now = now_utc()
    last_closed = None
    if timeframe in ("1d", "1w"):
        # Bar harian/mingguan saham selesai saat sesi reguler ditutup, bukan 24 jam setelah dibuka.
        reg = (m.get("currentTradingPeriod") or {}).get("regular") or {}
        start, end = reg.get("start"), reg.get("end")
        last_closed = True
        if start and end and now.timestamp() < end and ts[-1] >= start - 3600:
            last_closed = False
        if timeframe == "1w":
            bar_start, t_now = pd.Timestamp(ts[-1], unit="s", tz="UTC").normalize(), pd.Timestamp(now)
            last_closed = bar_start + pd.Timedelta(days=7) <= t_now or (t_now.weekday() >= 5 and t_now - bar_start < pd.Timedelta(days=7))
        df.index = df.index.normalize()
    rmt = m.get("regularMarketTime")
    meta = DataMeta(
        source=SOURCE,
        source_url=f"{BASE}/{ysym}?interval={interval}&range={rng}",
        data_type="delayed",
        fetched_at=iso(now),
        market=market,
        symbol=symbol.upper(),
        currency=m.get("currency", ""),
        last_price=m.get("regularMarketPrice"),
        last_price_time=iso(pd.Timestamp(rmt, unit="s", tz="UTC")) if rmt else None,
        warnings=warnings,
    )
    return finalize(df, meta, timeframe, now, last_closed)


def quote_summary(market: str, symbol: str) -> dict:
    """Ringkasan harga dari chart harian 5 hari (untuk overview indeks)."""
    ysym = yahoo_symbol(market, symbol)
    raw = get_json(f"{BASE}/{ysym}", SOURCE, params={"interval": "1d", "range": "5d"})
    res = (raw.get("chart") or {}).get("result")
    if not res:
        raise DataUnavailable(f"{SOURCE}: {ysym} tidak tersedia", SOURCE)
    m = res[0].get("meta") or {}
    price, prev = m.get("regularMarketPrice"), m.get("chartPreviousClose") or m.get("previousClose")
    rmt = m.get("regularMarketTime")
    return {
        "symbol": symbol.upper(),
        "price": price,
        "change_pct": (price / prev - 1) * 100 if price and prev else None,
        "currency": m.get("currency", ""),
        "time": iso(pd.Timestamp(rmt, unit="s", tz="UTC")) if rmt else None,
    }
