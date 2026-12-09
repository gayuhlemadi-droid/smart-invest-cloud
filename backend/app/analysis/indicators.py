"""Indikator teknikal dari OHLCV. Semua fungsi kausal (hanya memakai data hingga bar tersebut),
kecuali yang secara eksplisit disebut berbeda."""
import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """RSI Wilder."""
    d = close.diff()
    gain = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0).where(gain.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = close.ewm(span=fast, adjust=False).mean() - close.ewm(span=slow, adjust=False).mean()
    sig = line.ewm(span=signal, adjust=False).mean()
    out = pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})
    out.iloc[: slow - 1] = np.nan
    return out


def stochastic(df: pd.DataFrame, k: int = 5, smooth: int = 3, d: int = 3) -> pd.DataFrame:
    """Stochastic slow: %K raw periode k, dihaluskan SMA(smooth); %D = SMA(d) dari %K."""
    ll = df["low"].rolling(k, min_periods=k).min()
    hh = df["high"].rolling(k, min_periods=k).max()
    raw = 100 * (df["close"] - ll) / (hh - ll).replace(0, np.nan)
    kline = raw.rolling(smooth, min_periods=smooth).mean()
    return pd.DataFrame({"k": kline, "d": kline.rolling(d, min_periods=d).mean()})


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift()
    return pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def adx(df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    tr = true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    pdi = 100 * plus_dm.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / tr
    mdi = 100 * minus_dm.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / tr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return pd.DataFrame({"adx": dx.ewm(alpha=1 / n, adjust=False, min_periods=n).mean(), "pdi": pdi, "mdi": mdi})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    up, lo = mid + k * sd, mid - k * sd
    return pd.DataFrame({"mid": mid, "upper": up, "lower": lo, "width": (up - lo) / mid})


def obv(df: pd.DataFrame) -> pd.Series:
    sign = np.sign(df["close"].diff()).fillna(0)
    return (sign * df["volume"]).cumsum()


def vwap(df: pd.DataFrame, intraday: bool) -> pd.Series:
    """Intraday: VWAP sesi (reset tiap hari UTC). Harian/mingguan: VWAP bergulir 20 bar."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = tp * df["volume"]
    if intraday:
        day = df.index.floor("D")
        return pv.groupby(day).cumsum() / df["volume"].groupby(day).cumsum().replace(0, np.nan)
    return pv.rolling(20, min_periods=20).sum() / df["volume"].rolling(20, min_periods=20).sum().replace(0, np.nan)


def volume_spike(df: pd.DataFrame, n: int = 20) -> pd.Series:
    """Rasio volume terhadap rata-rata n bar SEBELUMNYA."""
    return df["volume"] / df["volume"].shift(1).rolling(n, min_periods=n).mean()


def volume_profile(df: pd.DataFrame, bins: int = 24, lookback: int = 120) -> dict:
    d = df.tail(lookback)
    if len(d) < 10:
        return {"poc": None, "bins": []}
    tp = (d["high"] + d["low"] + d["close"]) / 3
    edges = np.linspace(d["low"].min(), d["high"].max(), bins + 1)
    hist, _ = np.histogram(tp, bins=edges, weights=d["volume"])
    i = int(np.argmax(hist))
    total = hist.sum() or 1
    # Value area 70%
    order = np.argsort(hist)[::-1]
    acc, va = 0.0, []
    for j in order:
        acc += hist[j]
        va.append(j)
        if acc / total >= 0.7:
            break
    return {
        "poc": float((edges[i] + edges[i + 1]) / 2),
        "value_area_low": float(edges[min(va)]),
        "value_area_high": float(edges[max(va) + 1]),
        "bins": [{"low": float(edges[j]), "high": float(edges[j + 1]), "volume": float(hist[j])} for j in range(bins)],
    }


def compute_all(df: pd.DataFrame, intraday: bool) -> pd.DataFrame:
    """Tabel indikator standar (Engine 1). Kalimasada menghitung indikatornya sendiri."""
    c = df["close"]
    out = pd.DataFrame(index=df.index)
    for n in (9, 13, 20, 21, 50, 100, 200):
        out[f"ema{n}"] = ema(c, n)
    out["rsi5"], out["rsi14"] = rsi(c, 5), rsi(c, 14)
    out = out.join(macd(c)).join(stochastic(df).add_prefix("stoch_")).join(adx(df)).join(bollinger(c).add_prefix("bb_"))
    out["atr"] = atr(df)
    out["obv"] = obv(df)
    out["vwap"] = vwap(df, intraday)
    out["vol_ratio"] = volume_spike(df)
    return out
