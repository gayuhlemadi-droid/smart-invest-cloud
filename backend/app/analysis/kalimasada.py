"""ENGINE 2 — KALIMASADA STRATEGY ANALYZER.

Berdiri sendiri dan TIDAK memakai indikator/keputusan Engine 1. Modul ini hanya menghitung
fondasi indikator Kalimasada (EMA 13/21, RSI 5/14, Stochastic 5,3,3) menjadi "fakta".
Keputusan entry/exit/SL/TP berasal SEPENUHNYA dari aturan yang dikonfigurasi pengguna.
Tanpa aturan, engine tidak memberi BUY/SELL (status NOT_CONFIGURED).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULT_PARAMS = {
    "ema_fast": 13, "ema_slow": 21,
    "rsi_fast": 5, "rsi_slow": 14,
    "stoch_k": 5, "stoch_smooth": 3, "stoch_d": 3,
    "stoch_overbought": 80, "stoch_oversold": 20,
    # Ambang RSI belum ditetapkan oleh dokumentasi Kalimasada yang diberikan; nilai umum, silakan ubah.
    "rsi_overbought": 70, "rsi_oversold": 30,
    "cross_lookback": 3,        # crossover dihitung "baru terjadi" bila dalam N candle terakhir
    "retest_tolerance_pct": 0.3,
    "signal_valid_bars": 1,     # sinyal entry hanya dari candle terakhir yang sudah selesai
}
EMPTY_RULES = {"entry": {"all": [], "any": []}, "exit": {"all": [], "any": []},
               "trend_confirm": {"all": [], "any": []}, "momentum_confirm": {"all": [], "any": []},
               "stop_loss": None, "take_profit": None, "entry_zone": None}

FACTS_DOC = {
    "ema_fast": "Nilai EMA cepat (13)", "ema_slow": "Nilai EMA lambat (21)", "close": "Harga penutupan",
    "ema_fast_above_slow": "EMA 13 di atas EMA 21", "ema_fast_below_slow": "EMA 13 di bawah EMA 21",
    "ema_golden_cross": "EMA 13 memotong ke atas EMA 21 dalam N candle terakhir",
    "ema_death_cross": "EMA 13 memotong ke bawah EMA 21 dalam N candle terakhir",
    "price_above_both_ema": "Harga tutup di atas EMA 13 dan EMA 21",
    "price_below_both_ema": "Harga tutup di bawah EMA 13 dan EMA 21",
    "price_between_ema": "Harga tutup di antara EMA 13 dan EMA 21",
    "ema_retest_bull": "Low menyentuh EMA 13/21 (± toleransi) lalu tutup di atas EMA 21",
    "ema_retest_bear": "High menyentuh EMA 13/21 (± toleransi) lalu tutup di bawah EMA 21",
    "candle_confirm_bull": "Candle hijau tutup di atas EMA 13",
    "candle_confirm_bear": "Candle merah tutup di bawah EMA 13",
    "rsi_fast": "Nilai RSI 5", "rsi_slow": "Nilai RSI 14",
    "rsi_fast_overbought": "RSI 5 di atas ambang overbought", "rsi_fast_oversold": "RSI 5 di bawah ambang oversold",
    "rsi_slow_overbought": "RSI 14 di atas ambang overbought", "rsi_slow_oversold": "RSI 14 di bawah ambang oversold",
    "rsi_fast_above_slow": "RSI 5 di atas RSI 14", "rsi_slow_above_50": "RSI 14 di atas 50",
    "rsi_bull_divergence": "Bullish divergence harga vs RSI 14 (swing terkonfirmasi)",
    "rsi_bear_divergence": "Bearish divergence harga vs RSI 14 (swing terkonfirmasi)",
    "stoch_k": "Nilai Stochastic %K (5,3)", "stoch_d": "Nilai Stochastic %D (3)",
    "stoch_golden_cross": "%K memotong ke atas %D dalam N candle terakhir",
    "stoch_death_cross": "%K memotong ke bawah %D dalam N candle terakhir",
    "stoch_overbought": "%K di atas 80", "stoch_oversold": "%K di bawah 20",
}
OPS = {"is_true", "is_false", ">", "<", ">=", "<=", "between"}


# --- Indikator milik Kalimasada (sengaja tidak mengimpor modul Engine 1) ---
def _ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def _rsi(c: pd.Series, n: int) -> pd.Series:
    d = c.diff()
    g = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    l_ = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return (100 - 100 / (1 + g / l_.replace(0, np.nan))).where(l_ != 0, 100.0).where(g.notna())


def _stoch(df: pd.DataFrame, k: int, sm: int, d: int) -> tuple[pd.Series, pd.Series]:
    ll, hh = df["low"].rolling(k).min(), df["high"].rolling(k).max()
    kk = (100 * (df["close"] - ll) / (hh - ll).replace(0, np.nan)).rolling(sm).mean()
    return kk, kk.rolling(d).mean()


def _recent(flag: pd.Series, n: int) -> pd.Series:
    return flag.fillna(False).astype(int).rolling(n, min_periods=1).max().astype(bool)


def _divergence_series(df: pd.DataFrame, osc: pd.Series, w: int = 3, hold: int = 3) -> tuple[pd.Series, pd.Series]:
    """Divergence kausal: swing fractal baru dikenali w bar setelah terjadi."""
    lo, hi, o = df["low"].to_numpy(), df["high"].to_numpy(), osc.to_numpy()
    n = len(df)
    bull, bear = np.zeros(n, bool), np.zeros(n, bool)
    lows, highs = [], []
    for i in range(2 * w, n):
        j = i - w
        if lo[j] == lo[j - w : i + 1].min():
            lows.append((lo[j], o[j]))
            if len(lows) >= 2 and lows[-1][0] < lows[-2][0] and lows[-1][1] > lows[-2][1]:
                bull[i : i + hold] = True
        if hi[j] == hi[j - w : i + 1].max():
            highs.append((hi[j], o[j]))
            if len(highs) >= 2 and highs[-1][0] > highs[-2][0] and highs[-1][1] < highs[-2][1]:
                bear[i : i + hold] = True
    return pd.Series(bull, df.index), pd.Series(bear, df.index)


def facts(df: pd.DataFrame, p: dict) -> pd.DataFrame:
    c = df["close"]
    ef, es = _ema(c, p["ema_fast"]), _ema(c, p["ema_slow"])
    rf, rs = _rsi(c, p["rsi_fast"]), _rsi(c, p["rsi_slow"])
    k, d = _stoch(df, p["stoch_k"], p["stoch_smooth"], p["stoch_d"])
    n, tol = p["cross_lookback"], p["retest_tolerance_pct"] / 100
    above = ef > es
    valid2 = es.notna() & es.shift(1).notna()
    lo_ema, hi_ema = np.minimum(ef, es), np.maximum(ef, es)
    bull_div, bear_div = _divergence_series(df, rs)
    F = pd.DataFrame({
        "close": c, "ema_fast": ef, "ema_slow": es,
        "ema_fast_above_slow": above, "ema_fast_below_slow": ef < es,
        "ema_golden_cross": _recent(above & ~above.shift(1, fill_value=True) & valid2, n),
        "ema_death_cross": _recent(~above & above.shift(1, fill_value=False) & valid2, n),
        "price_above_both_ema": c > hi_ema, "price_below_both_ema": c < lo_ema,
        "price_between_ema": (c >= lo_ema) & (c <= hi_ema),
        "ema_retest_bull": (df["low"] <= hi_ema * (1 + tol)) & (c > es),
        "ema_retest_bear": (df["high"] >= lo_ema * (1 - tol)) & (c < es),
        "candle_confirm_bull": (c > df["open"]) & (c > ef),
        "candle_confirm_bear": (c < df["open"]) & (c < ef),
        "rsi_fast": rf, "rsi_slow": rs,
        "rsi_fast_overbought": rf > p["rsi_overbought"], "rsi_fast_oversold": rf < p["rsi_oversold"],
        "rsi_slow_overbought": rs > p["rsi_overbought"], "rsi_slow_oversold": rs < p["rsi_oversold"],
        "rsi_fast_above_slow": rf > rs, "rsi_slow_above_50": rs > 50,
        "rsi_bull_divergence": bull_div, "rsi_bear_divergence": bear_div,
        "stoch_k": k, "stoch_d": d,
        "stoch_golden_cross": _recent((k > d) & (k.shift(1) <= d.shift(1)), n),
        "stoch_death_cross": _recent((k < d) & (k.shift(1) >= d.shift(1)), n),
        "stoch_overbought": k > p["stoch_overbought"], "stoch_oversold": k < p["stoch_oversold"],
    })
    warm = max(p["ema_slow"], p["rsi_slow"], p["stoch_k"] + p["stoch_smooth"] + p["stoch_d"]) + 1
    head = F.index[:warm]
    bool_cols = F.select_dtypes(include="bool").columns
    num_cols = F.columns.difference(bool_cols)
    F.loc[head, num_cols] = np.nan
    F.loc[head, bool_cols] = False
    return F


# --- Evaluasi aturan pengguna ---
def validate_rules(rules: dict) -> list[str]:
    errs = []
    for grp in ("entry", "exit", "trend_confirm", "momentum_confirm"):
        g = rules.get(grp) or {}
        for kind in ("all", "any"):
            for i, cond in enumerate(g.get(kind) or []):
                if cond.get("fact") not in FACTS_DOC:
                    errs.append(f"{grp}.{kind}[{i}]: fakta '{cond.get('fact')}' tidak dikenal")
                if cond.get("op") not in OPS:
                    errs.append(f"{grp}.{kind}[{i}]: operator '{cond.get('op')}' tidak dikenal")
                if cond.get("fact2") and cond["fact2"] not in FACTS_DOC:
                    errs.append(f"{grp}.{kind}[{i}]: fakta pembanding '{cond['fact2']}' tidak dikenal")
    sl = rules.get("stop_loss")
    if sl and sl.get("method") not in ("ema_slow", "ema_fast", "lowest_low", "percent"):
        errs.append("stop_loss.method harus ema_slow | ema_fast | lowest_low | percent")
    tp = rules.get("take_profit")
    if tp and tp.get("method") not in ("r_multiple", "percent"):
        errs.append("take_profit.method harus r_multiple | percent")
    return errs


def _cond_series(F: pd.DataFrame, cond: dict) -> pd.Series:
    s = F[cond["fact"]]
    op = cond["op"]
    if op == "is_true":
        return s.fillna(False).astype(bool)
    if op == "is_false":
        return (~s.fillna(True).astype(bool))
    other = F[cond["fact2"]] if cond.get("fact2") else cond.get("value")
    if op == "between":
        a, b = cond["value"]
        return s.between(a, b)
    return {">": s > other, "<": s < other, ">=": s >= other, "<=": s <= other}[op].fillna(False)


def group_configured(g: dict | None) -> bool:
    return bool(g and ((g.get("all") or []) or (g.get("any") or [])))


def group_series(F: pd.DataFrame, g: dict) -> pd.Series:
    res = pd.Series(True, index=F.index)
    for cond in g.get("all") or []:
        res &= _cond_series(F, cond)
    anys = g.get("any") or []
    if anys:
        a = pd.Series(False, index=F.index)
        for cond in anys:
            a |= _cond_series(F, cond)
        res &= a
    return res & F["ema_slow"].notna()


def explain_group(F: pd.DataFrame, g: dict) -> list[dict]:
    out = []
    for kind in ("all", "any"):
        for cond in g.get(kind) or []:
            val = F[cond["fact"]].iloc[-1]
            out.append({"group": kind, "condition": cond, "label": FACTS_DOC[cond["fact"]],
                        "value": None if pd.isna(val) else (bool(val) if isinstance(val, (bool, np.bool_)) else round(float(val), 4)),
                        "met": bool(_cond_series(F, cond).iloc[-1])})
    return out


def compute_levels(df: pd.DataFrame, F: pd.DataFrame, rules: dict) -> dict:
    c = float(df["close"].iloc[-1])
    out: dict = {"configured": False}
    ez = rules.get("entry_zone")
    if ez and ez.get("method") == "ema_band":
        lo, hi = sorted([float(F["ema_fast"].iloc[-1]), float(F["ema_slow"].iloc[-1])])
        out.update(entry_low=lo, entry_high=max(hi, lo), entry_basis="Area di antara EMA 13 dan EMA 21")
    else:
        out.update(entry_low=c, entry_high=c, entry_basis="Harga penutupan candle sinyal")
    entry = (out["entry_low"] + out["entry_high"]) / 2
    sl_cfg = rules.get("stop_loss")
    if sl_cfg:
        out["stop_loss"] = sl_price(df, F, sl_cfg, len(df) - 1, entry)
        out["sl_basis"] = sl_cfg
        out["configured"] = True
    tp_cfg = rules.get("take_profit")
    if tp_cfg and out.get("stop_loss") is not None:
        risk = entry - out["stop_loss"]
        t1, t2 = tp_prices(entry, risk, tp_cfg)
        out.update(tp1=t1, tp2=t2, risk_reward_tp1=(t1 - entry) / risk if risk > 0 else None,
                   risk_reward_tp2=(t2 - entry) / risk if t2 and risk > 0 else None)
    out["entry_ref"] = entry
    return out


def sl_price(df: pd.DataFrame, F: pd.DataFrame, cfg: dict, i: int, entry: float) -> float:
    buf = cfg.get("buffer_pct", 0) / 100
    m = cfg["method"]
    if m == "ema_slow":
        base = float(F["ema_slow"].iloc[i])
    elif m == "ema_fast":
        base = float(F["ema_fast"].iloc[i])
    elif m == "lowest_low":
        base = float(df["low"].iloc[max(0, i - cfg.get("lookback", 10) + 1) : i + 1].min())
    else:
        base = entry * (1 - cfg.get("percent", 3) / 100)
    return base * (1 - buf)


def tp_prices(entry: float, risk: float, cfg: dict) -> tuple[float, float | None]:
    if cfg["method"] == "percent":
        t1 = entry * (1 + cfg.get("tp1", 3) / 100)
        t2 = entry * (1 + cfg["tp2"] / 100) if cfg.get("tp2") else None
    else:
        t1 = entry + cfg.get("tp1", 1.5) * risk
        t2 = entry + cfg["tp2"] * risk if cfg.get("tp2") else None
    return t1, t2


def describe_state(F: pd.DataFrame) -> dict:
    """Deskripsi fakta (bukan keputusan)."""
    L = __import__("types").SimpleNamespace(**F.iloc[-1].to_dict())
    trend = "EMA 13 di atas EMA 21" if L.ema_fast_above_slow else "EMA 13 di bawah EMA 21"
    if L.ema_golden_cross: trend += " (golden cross baru terjadi)"
    if L.ema_death_cross: trend += " (death cross baru terjadi)"
    pos = "di atas kedua EMA" if L.price_above_both_ema else "di bawah kedua EMA" if L.price_below_both_ema else "di antara EMA 13 dan 21"
    mom = f"RSI5 {L.rsi_fast:.0f}, RSI14 {L.rsi_slow:.0f}, Stoch %K {L.stoch_k:.0f} / %D {L.stoch_d:.0f}"
    zones = [n for n, f in (("Stoch overbought", L.stoch_overbought), ("Stoch oversold", L.stoch_oversold),
                            ("RSI14 overbought", L.rsi_slow_overbought), ("RSI14 oversold", L.rsi_slow_oversold),
                            ("Stoch golden cross", L.stoch_golden_cross), ("Stoch death cross", L.stoch_death_cross),
                            ("Bullish divergence", L.rsi_bull_divergence), ("Bearish divergence", L.rsi_bear_divergence)) if f]
    return {"trend": trend, "price_position": "Harga " + pos, "momentum": mom, "flags": zones}


def analyze(df: pd.DataFrame, timeframe: str, params: dict | None, rules: dict | None, config_version: int = 0) -> dict:
    p = {**DEFAULT_PARAMS, **(params or {})}
    rules = {**EMPTY_RULES, **(rules or {})}
    base = {"engine": "kalimasada", "timeframe": timeframe, "config_version": config_version, "params": p}
    if len(df) < p["ema_slow"] + 30:
        return {**base, "recommendation": "INSUFFICIENT_DATA", "score": None, "reasons": [], "risks": ["Data candle tidak cukup."]}
    F = facts(df, p)
    L = F.iloc[-1]
    fact_values = {k: (None if pd.isna(v) else (bool(v) if isinstance(v, (bool, np.bool_)) else round(float(v), 6))) for k, v in L.items()}
    state = describe_state(F)
    out = {**base, "facts": fact_values, "state": state, "trend": state["trend"], "momentum": state["momentum"]}
    if not group_configured(rules["entry"]):
        return {**out, "recommendation": "NOT_CONFIGURED", "score": None, "configured": False,
                "reasons": ["Aturan entry Kalimasada belum dikonfigurasi. Engine hanya menampilkan fakta indikator."],
                "risks": [], "levels": {"configured": False}}
    entry_s = group_series(F, rules["entry"])
    n = p["signal_valid_bars"]
    recent = entry_s.tail(n).to_numpy()
    entry_age = int(n - 1 - np.flatnonzero(recent)[-1]) if recent.any() else None
    exit_now = bool(group_series(F, rules["exit"]).iloc[-1]) if group_configured(rules["exit"]) else False
    entry_exp = explain_group(F, rules["entry"])
    n_all = len(rules["entry"].get("all") or [])
    met_all = sum(e["met"] for e in entry_exp if e["group"] == "all")
    any_part = 1 if rules["entry"].get("any") else 0
    met_any = 1 if any_part and any(e["met"] for e in entry_exp if e["group"] == "any") else 0
    score = round(100 * (met_all + met_any) / max(1, n_all + any_part), 1)
    confirm = {g: (bool(group_series(F, rules[g]).iloc[-1]) if group_configured(rules[g]) else None)
               for g in ("trend_confirm", "momentum_confirm")}
    if exit_now:
        rec = "SELL"
    elif entry_age is not None:
        rec = "BUY"
    else:
        rec = "WAIT"
    reasons = [f"✓ {e['label']}" for e in entry_exp if e["met"]]
    risks = [f"✗ {e['label']}" for e in entry_exp if not e["met"]]
    if exit_now:
        risks.insert(0, "Kondisi exit Kalimasada terpenuhi pada candle terakhir.")
    for g, v in confirm.items():
        if v is False:
            risks.append(f"{'Konfirmasi tren' if g == 'trend_confirm' else 'Konfirmasi momentum'} belum terpenuhi.")
    lv = compute_levels(df, F, rules)
    if lv.get("stop_loss") is not None:
        lv["invalidation"] = f"Candle tutup di bawah stop loss {lv['stop_loss']:.6g} atau kondisi exit terpenuhi."
    return {**out, "configured": True, "recommendation": rec, "score": score, "signal_bar_age": entry_age,
            "exit_signal": exit_now, "entry_conditions": entry_exp,
            "exit_conditions": explain_group(F, rules["exit"]) if group_configured(rules["exit"]) else [],
            "confirmations": confirm, "levels": lv, "reasons": reasons, "risks": risks,
            "score_definition": "Persentase kondisi entry yang terpenuhi pada candle terakhir (bukan probabilitas profit)."}


def signals(df: pd.DataFrame, params: dict | None, rules: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    p = {**DEFAULT_PARAMS, **(params or {})}
    F = facts(df, p)
    entry = group_series(F, rules["entry"]) if group_configured(rules.get("entry")) else pd.Series(False, index=df.index)
    ex = group_series(F, rules["exit"]) if group_configured(rules.get("exit")) else pd.Series(False, index=df.index)
    return pd.DataFrame({"entry": entry, "exit": ex}), F
