"""Orkestrasi: ambil data → jalankan Engine 1 & 2 secara terpisah → bandingkan → backtest."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ..config import settings
from ..data import router
from ..data.base import DataUnavailable, OHLCV
from ..data.universe import describe
from . import backtest as bt
from . import comparison, kalimasada, standard_ta

HIGHER = {"15m": ["1h", "4h"], "1h": ["4h", "1d"], "4h": ["1d", "1w"], "1d": ["1w"], "1w": []}


def default_costs(market: str) -> bt.Costs:
    if market == "idx":
        return bt.Costs(settings.fee_idx_buy_pct, settings.fee_idx_sell_pct, 0.1)
    if market == "us":
        return bt.Costs(settings.fee_us_pct, settings.fee_us_pct, 0.05)
    return bt.Costs(settings.fee_crypto_pct, settings.fee_crypto_pct, 0.05)


def _fetch(market: str, symbol: str, tfs: list[str], history: bool = False) -> dict[str, OHLCV | DataUnavailable]:
    fn = router.get_history if history else router.get_ohlcv

    def one(tf):
        try:
            return tf, fn(market, symbol, tf)
        except DataUnavailable as e:
            return tf, e

    with ThreadPoolExecutor(max_workers=4) as ex:
        return dict(ex.map(one, tfs))


def analyze_asset(market: str, symbol: str, timeframe: str, kal_cfg: dict, std_params: dict | None = None) -> dict:
    tfs = [timeframe] + HIGHER[timeframe]
    data = _fetch(market, symbol, tfs)
    main = data[timeframe]
    if isinstance(main, DataUnavailable):
        raise main
    df, meta = main.df, main.meta
    std_by_tf = {}
    for tf, d in data.items():
        std_by_tf[tf] = standard_ta.analyze(d.df, tf, std_params) if isinstance(d, OHLCV) else {"score": None, "trend": None, "error": str(d)}
    std = std_by_tf[timeframe]
    kal = kalimasada.analyze(df, timeframe, kal_cfg.get("params"), kal_cfg.get("rules"), kal_cfg.get("version", 0))
    mtf = standard_ta.mtf_summary(std_by_tf, timeframe)
    if meta.stale:
        std["stale_data"] = kal["stale_data"] = True
        for r in (std, kal):
            if r.get("recommendation") == "BUY":
                r["recommendation"] = "WAIT"
                r.setdefault("risks", []).insert(0, "Data terlambat: BUY diturunkan menjadi WAIT sampai data terbaru tersedia.")
    if std.get("recommendation") == "BUY" and mtf["alignment"] == "bertentangan":
        std["risks"].insert(0, "Timeframe lebih besar berlawanan arah; peluang lebih rendah.")
    candles = df.tail(400)
    chart = {
        "candles": [{"time": int(t.timestamp()), "open": r.open, "high": r.high, "low": r.low, "close": r.close, "volume": r.volume}
                    for t, r in candles.iterrows()],
    }
    F = kalimasada.facts(df, {**kalimasada.DEFAULT_PARAMS, **(kal_cfg.get("params") or {})}).tail(400)
    from .indicators import compute_all

    I = compute_all(df, timeframe in ("15m", "1h", "4h")).tail(400)

    def series(s):
        return [{"time": int(t.timestamp()), "value": float(v)} for t, v in s.items() if np.isfinite(v)]

    chart["standard"] = {k: series(I[k]) for k in ("ema20", "ema50", "ema200", "bb_upper", "bb_lower", "vwap", "rsi14", "hist", "macd", "signal")}
    chart["kalimasada"] = {k: series(F[k].astype(float)) for k in ("ema_fast", "ema_slow", "rsi_fast", "rsi_slow", "stoch_k", "stoch_d")}
    return {
        "asset": {"market": market, "symbol": symbol.upper(), **describe(market, symbol)},
        "data": meta.to_dict(),
        "standard": std,
        "kalimasada": kal,
        "mtf": {**mtf, "details": {tf: {"score": r.get("score"), "recommendation": r.get("recommendation"), "trend": r.get("trend"),
                                        "error": r.get("error")} for tf, r in std_by_tf.items()}},
        "comparison": comparison.compare(std, kal),
        "chart": chart,
        "disclaimer": "Analisis probabilistik, bukan jaminan keuntungan atau saran investasi pribadi.",
    }


def backtest_asset(market: str, symbol: str, timeframes: list[str], kal_cfg: dict, costs: bt.Costs | None = None,
                   oos_fraction: float = 0.3, std_params: dict | None = None) -> dict:
    costs = costs or default_costs(market)
    data = _fetch(market, symbol, timeframes, history=True)
    out: dict = {"asset": {"market": market, "symbol": symbol.upper()}, "costs": costs.__dict__, "oos_fraction": oos_fraction,
                 "results": {}, "notes": [
                     "Standard TA dan Kalimasada diuji terpisah dengan data dan biaya yang sama.",
                     "Backtest memakai TP berbasis kelipatan R; tampilan live Standard TA dapat memakai level resistance.",
                     "Daftar aset saat ini mengandung survivorship bias (emiten delisting tidak ikut diuji).",
                 ]}
    p = {**standard_ta.DEFAULT_PARAMS, **(std_params or {})}
    rules = kal_cfg.get("rules") or {}
    for tf, d in data.items():
        if isinstance(d, DataUnavailable):
            out["results"][tf] = {"error": str(d)}
            continue
        df = d.df
        res: dict = {"data": d.meta.to_dict()}
        # Engine 1
        from .indicators import compute_all

        I = compute_all(df, tf in ("15m", "1h", "4h"))
        sig = standard_ta.signals(df, I, p)
        swl = bt.last_swing_low_series(df)
        atr = I["atr"].to_numpy()

        def std_sl(i, e, atr=atr, swl=swl.to_numpy()):
            a = atr[i]
            if not np.isfinite(a):
                return None
            s = swl[i]
            return s - .2 * a if np.isfinite(s) and 0 < e - s < 3 * a else e - p["atr_sl_mult"] * a

        tr = bt.run(df, sig, std_sl, lambda e, r: (e + p["tp1_r"] * r, e + p["tp2_r"] * r), costs)
        res["standard"] = bt.report(df, tr, oos_fraction)
        # Engine 2
        if not kalimasada.group_configured(rules.get("entry")):
            res["kalimasada"] = {"error": "Aturan entry Kalimasada belum dikonfigurasi."}
        elif not rules.get("stop_loss") and not kalimasada.group_configured(rules.get("exit")):
            res["kalimasada"] = {"error": "Butuh aturan stop loss atau exit agar bisa diuji."}
        else:
            ksig, F = kalimasada.signals(df, kal_cfg.get("params"), rules)
            sl_cfg, tp_cfg = rules.get("stop_loss"), rules.get("take_profit")

            def k_sl(i, e, F=F, df=df):
                if sl_cfg:
                    return kalimasada.sl_price(df, F, sl_cfg, i, e)
                return e * 0.5  # tanpa SL: exit hanya dari aturan exit (batas teknis 50% agar perhitungan R tetap ada)

            def k_tp(e, r):
                return kalimasada.tp_prices(e, r, tp_cfg) if tp_cfg else (None, None)

            ktr = bt.run(df, ksig, k_sl, k_tp, costs)
            res["kalimasada"] = bt.report(df, ktr, oos_fraction)
            res["kalimasada"]["config_version"] = kal_cfg.get("version", 0)
        out["results"][tf] = res
    return out
