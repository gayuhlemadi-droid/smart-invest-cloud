"""Struktur data bersama untuk semua provider."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

import pandas as pd

TIMEFRAMES: dict[str, int] = {"15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800}
MARKETS = ("idx", "us", "crypto")


class DataUnavailable(Exception):
    """Data tidak tersedia dari provider. Tidak boleh diganti data palsu."""

    def __init__(self, message: str, source: str = "") -> None:
        super().__init__(message)
        self.source = source


@dataclass
class DataMeta:
    source: str
    source_url: str
    data_type: str  # realtime | delayed | historical | demo
    fetched_at: str
    market: str = ""
    symbol: str = ""
    timeframe: str = ""
    last_closed_bar: str | None = None
    last_price: float | None = None
    last_price_time: str | None = None
    currency: str = ""
    dropped_unclosed_bar: bool = False
    stale: bool = False
    is_demo: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class OHLCV:
    df: pd.DataFrame  # index: DatetimeIndex UTC (waktu buka bar); kolom open high low close volume
    meta: DataMeta

    def to_cache(self) -> dict:
        d = self.df.reset_index()
        d["time"] = d["time"].astype("int64") // 10**9
        return {"rows": d.to_dict("records"), "meta": self.meta.to_dict()}

    @classmethod
    def from_cache(cls, raw: dict) -> "OHLCV":
        df = pd.DataFrame(raw["rows"])
        df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
        return cls(df.set_index("time"), DataMeta(**raw["meta"]))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(ts: datetime | pd.Timestamp | None) -> str | None:
    if ts is None:
        return None
    return pd.Timestamp(ts).tz_convert("UTC").isoformat() if pd.Timestamp(ts).tzinfo else pd.Timestamp(ts, tz="UTC").isoformat()


def finalize(df: pd.DataFrame, meta: DataMeta, timeframe: str, now: datetime | None = None, last_bar_closed: bool | None = None) -> OHLCV:
    """Buang candle yang belum selesai, cek kesegaran data, isi metadata.

    Candle yang belum selesai tidak pernah dipakai sebagai konfirmasi sinyal.
    """
    now = now or now_utc()
    step = pd.Timedelta(seconds=TIMEFRAMES[timeframe])
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.dropna(subset=["open", "high", "low", "close"])
    df["volume"] = df["volume"].fillna(0.0)
    if len(df) == 0:
        raise DataUnavailable("Provider tidak mengirim candle", meta.source)
    unclosed = (df.index[-1] + step > pd.Timestamp(now)) if last_bar_closed is None else (not last_bar_closed)
    if unclosed:
        df = df.iloc[:-1]
        meta.dropped_unclosed_bar = True
    if len(df) == 0:
        raise DataUnavailable("Tidak ada candle yang sudah selesai", meta.source)
    last_close_time = df.index[-1] + step
    meta.last_closed_bar = iso(df.index[-1])
    meta.timeframe = timeframe
    age = pd.Timestamp(now) - last_close_time
    # Kripto diperdagangkan 24 jam; saham tutup akhir pekan/hari libur sehingga ambangnya lebih longgar.
    limit = step * (3 if meta.market == "crypto" else 4) + (pd.Timedelta(0) if meta.market == "crypto" else pd.Timedelta(days=4))
    if age > limit:
        meta.stale = True
        meta.warnings.append(
            f"Data terakhir selesai {age.total_seconds() / 3600:.1f} jam lalu. Pasar mungkin tutup atau data terlambat; sinyal tidak final."
        )
    if meta.last_price is None:
        meta.last_price = float(df["close"].iloc[-1])
        meta.last_price_time = iso(last_close_time)
    return OHLCV(df[["open", "high", "low", "close", "volume"]].astype(float), meta)
