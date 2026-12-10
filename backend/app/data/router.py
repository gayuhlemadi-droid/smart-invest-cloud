"""Satu pintu pengambilan data: pilih provider, cache, dan pisahkan mode live vs DEMO."""
from ..cache import cache
from ..config import settings
from . import binance, coingecko, demo, yahoo
from .base import MARKETS, TIMEFRAMES, DataUnavailable, OHLCV

TTL = {"15m": 60, "30m": 90, "1h": 120, "4h": 300, "1d": 900, "1w": 1800}


def get_ohlcv(market: str, symbol: str, timeframe: str) -> OHLCV:
    market, symbol = market.lower(), symbol.upper().strip()
    if market not in MARKETS:
        raise DataUnavailable(f"Pasar tidak dikenal: {market}")
    if timeframe not in TIMEFRAMES:
        raise DataUnavailable(f"Timeframe tidak didukung: {timeframe}")
    mode = settings.mode
    key = f"ohlcv:{mode}:{market}:{symbol}:{timeframe}"
    hit = cache.get_json(key)
    if hit:
        return OHLCV.from_cache(hit)
    if settings.is_demo:
        data = demo.ohlcv(market, symbol, timeframe)
    elif market == "crypto":
        try:
            data = binance.klines(symbol, timeframe)
        except DataUnavailable as e:
            from . import kraken  # cadangan bila Binance memblokir lokasi server

            try:
                data = kraken.klines(symbol, timeframe)
            except Exception:  # cadangan gagal → laporkan galat sumber utama
                raise e from None
    else:
        data = yahoo.chart(market, symbol, timeframe)
    cache.set_json(key, data.to_cache(), TTL[timeframe])
    return data


def crypto_markets(limit: int = 100) -> tuple[list[dict], dict]:
    """Daftar kripto berdasar kapitalisasi + metadata sumber."""
    from .base import iso, now_utc

    mode = settings.mode
    key = f"cg:markets:{mode}:{limit}"
    hit = cache.get_json(key)
    if hit:
        return hit["rows"], hit["meta"]
    if settings.is_demo:
        from .universe import CRYPTO_FALLBACK

        rows = demo.crypto_markets(CRYPTO_FALLBACK)
        meta = {"source": "DEMO", "data_type": "demo", "fetched_at": iso(now_utc()), "is_demo": True, "warnings": [demo.DEMO_WARNING]}
    else:
        rows = coingecko.markets(per_page=limit)
        meta = {"source": coingecko.SOURCE, "data_type": "delayed", "fetched_at": iso(now_utc()), "is_demo": False,
                "warnings": [], "source_url": f"{coingecko.BASE}/coins/markets"}
    cache.set_json(key, {"rows": rows, "meta": meta}, 300)
    return rows, meta


def get_history(market: str, symbol: str, timeframe: str) -> OHLCV:
    """Riwayat panjang untuk backtest. Saham: Yahoo sudah memberi rentang maksimum per interval."""
    if settings.is_demo:
        return demo.ohlcv(market, symbol, timeframe, bars=2500)
    if market != "crypto":
        return get_ohlcv(market, symbol, timeframe)
    key = f"hist:{market}:{symbol.upper()}:{timeframe}"
    hit = cache.get_json(key)
    if hit:
        return OHLCV.from_cache(hit)
    data = binance.klines_history(symbol, timeframe)
    cache.set_json(key, data.to_cache(), TTL[timeframe] * 5)
    return data
