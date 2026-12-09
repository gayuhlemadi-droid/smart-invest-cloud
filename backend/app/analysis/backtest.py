"""Backtester long-only yang konservatif.

Aturan eksekusi (mencegah look-ahead bias):
- Sinyal dievaluasi saat candle i tutup; order dieksekusi di OPEN candle i+1.
- SL/TP dicek dari high/low candle berikutnya. Bila SL dan TP tersentuh di candle yang sama,
  diasumsikan SL lebih dulu (asumsi terburuk). Gap melewati level diisi di harga open.
- Biaya: fee beli & jual (%) + slippage/spread (%) per sisi. Hasil ditampilkan sebelum & sesudah biaya.
- In-sample vs out-of-sample dibagi berdasarkan waktu. Parameter TIDAK dioptimasi di sini,
  jadi bagian out-of-sample adalah data holdout untuk melihat konsistensi, bukan hasil tuning.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd


@dataclass
class Costs:
    fee_buy_pct: float = 0.1
    fee_sell_pct: float = 0.1
    slippage_pct: float = 0.05  # termasuk setengah spread, per sisi


@dataclass
class Trade:
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    stop_loss: float
    ret_gross: float
    ret_net: float
    r_multiple: float | None
    bars: int
    exit_reason: str
    entry_index: int


def run(
    df: pd.DataFrame,
    sig: pd.DataFrame,
    sl_fn: Callable[[int, float], float | None],
    tp_fn: Callable[[float, float], tuple[float | None, float | None]],
    costs: Costs,
    partial_tp1: bool = True,
) -> list[Trade]:
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    entry_sig, exit_sig = sig["entry"].to_numpy(bool), sig["exit"].to_numpy(bool)
    slip = costs.slippage_pct / 100
    fb, fs = costs.fee_buy_pct / 100, costs.fee_sell_pct / 100
    trades: list[Trade] = []
    n, i = len(df), 0
    while i < n - 1:
        if not entry_sig[i]:
            i += 1
            continue
        e_raw = o[i + 1]
        entry = e_raw * (1 + slip)
        sl = sl_fn(i, e_raw)
        if sl is None or not np.isfinite(sl) or sl >= e_raw:
            i += 1
            continue
        risk = e_raw - sl
        tp1, tp2 = tp_fn(e_raw, risk)
        legs: list[tuple[float, float, str]] = []  # (bobot, harga keluar mentah, alasan)
        remaining, cur_sl, j = 1.0, sl, i + 1
        while j < n and remaining > 0:
            # 1) Stop loss (prioritas, asumsi terburuk)
            if l[j] <= cur_sl:
                legs.append((remaining, min(o[j], cur_sl) if j > i + 1 else cur_sl, "stop loss" if cur_sl < e_raw else "breakeven"))
                remaining = 0
                break
            # 2) Take profit
            if tp1 and remaining == 1.0 and h[j] >= tp1:
                px = max(o[j], tp1) if j > i + 1 else tp1
                if partial_tp1 and tp2:
                    legs.append((0.5, px, "TP1"))
                    remaining, cur_sl = 0.5, e_raw  # sisa posisi: SL pindah ke titik impas
                else:
                    legs.append((1.0, px, "TP1"))
                    remaining = 0
                    break
            if tp2 and remaining > 0 and remaining < 1.0 and h[j] >= tp2:
                legs.append((remaining, max(o[j], tp2), "TP2"))
                remaining = 0
                break
            # 3) Sinyal exit saat candle tutup → eksekusi open berikutnya
            if exit_sig[j] and j + 1 < n:
                legs.append((remaining, o[j + 1], "sinyal exit"))
                remaining, j = 0, j + 1
                break
            j += 1
        if remaining > 0:  # data habis: tutup di close terakhir
            j = n - 1
            legs.append((remaining, c[j], "akhir data"))
        gross = sum(w * (px / e_raw - 1) for w, px, _ in legs)
        net = sum(w * ((px * (1 - slip)) * (1 - fs) / (entry * (1 + fb)) - 1) for w, px, _ in legs)
        exit_px = sum(w * px for w, px, _ in legs)
        trades.append(Trade(
            entry_time=df.index[i + 1].isoformat(), exit_time=df.index[min(j, n - 1)].isoformat(),
            entry_price=float(e_raw), exit_price=float(exit_px), stop_loss=float(sl),
            ret_gross=float(gross), ret_net=float(net), r_multiple=float((exit_px - e_raw) / risk) if risk > 0 else None,
            bars=int(j - i), exit_reason=" + ".join(r for _, _, r in legs), entry_index=i + 1,
        ))
        i = max(j, i + 1)
    return trades


def metrics(trades: list[Trade], net: bool = True) -> dict:
    if not trades:
        return {"trades": 0, "win_rate": None, "profit_factor": None, "avg_return_pct": None, "max_drawdown_pct": None,
                "avg_win_pct": None, "avg_loss_pct": None, "risk_reward": None, "expectancy_pct": None,
                "total_return_pct": None, "avg_bars": None, "avg_r_multiple": None}
    r = np.array([t.ret_net if net else t.ret_gross for t in trades])
    wins, losses = r[r > 0], r[r <= 0]
    eq = np.cumprod(1 + r)
    peak = np.maximum.accumulate(np.r_[1.0, eq])[1:]
    dd = (eq / peak - 1).min()
    rm = [t.r_multiple for t in trades if t.r_multiple is not None]
    return {
        "trades": len(r),
        "win_rate": round(float(len(wins) / len(r) * 100), 1),
        "profit_factor": round(float(wins.sum() / -losses.sum()), 2) if losses.sum() < 0 else None,
        "avg_return_pct": round(float(r.mean() * 100), 2),
        "max_drawdown_pct": round(float(min(dd, 0) * 100), 2),
        "avg_win_pct": round(float(wins.mean() * 100), 2) if len(wins) else None,
        "avg_loss_pct": round(float(losses.mean() * 100), 2) if len(losses) else None,
        "risk_reward": round(float(wins.mean() / -losses.mean()), 2) if len(wins) and len(losses) and losses.mean() < 0 else None,
        "expectancy_pct": round(float(r.mean() * 100), 3),
        "total_return_pct": round(float((eq[-1] - 1) * 100), 2),
        "avg_bars": round(float(np.mean([t.bars for t in trades])), 1),
        "avg_r_multiple": round(float(np.mean(rm)), 2) if rm else None,
    }


def report(df: pd.DataFrame, trades: list[Trade], oos_fraction: float = 0.3) -> dict:
    split = int(len(df) * (1 - oos_fraction))
    is_t = [t for t in trades if t.entry_index < split]
    oos_t = [t for t in trades if t.entry_index >= split]
    bh = float(df["close"].iloc[-1] / df["open"].iloc[0] - 1) * 100
    warnings = []
    if len(trades) < 30:
        warnings.append(f"Hanya {len(trades)} transaksi; sampel kecil, hasil belum dapat diandalkan secara statistik.")
    if len(oos_t) < 10:
        warnings.append("Transaksi out-of-sample < 10; konsistensi strategi belum teruji.")
    folds = walk_forward(len(df), trades, 4)
    consistent = [f for f in folds if f["trades"] >= 3]
    wf_ok = sum(1 for f in consistent if (f["profit_factor"] or 0) > 1)
    if consistent and wf_ok < len(consistent):
        warnings.append(f"Walk-forward: hanya {wf_ok} dari {len(consistent)} periode (dengan ≥3 transaksi) yang menguntungkan.")
    return {
        "walk_forward": folds,
        "period": {"start": df.index[0].isoformat(), "end": df.index[-1].isoformat(), "bars": len(df),
                   "split_at": df.index[split].isoformat() if split < len(df) else None},
        "all_net": metrics(trades, True), "all_gross": metrics(trades, False),
        "in_sample_net": metrics(is_t, True), "out_of_sample_net": metrics(oos_t, True),
        "buy_and_hold_pct": round(bh, 2),
        "trades": [t.__dict__ for t in trades[-50:]],
        "warnings": warnings,
    }


def last_swing_low_series(df: pd.DataFrame, w: int = 3) -> pd.Series:
    """Swing low terakhir yang SUDAH terkonfirmasi pada tiap bar (kausal)."""
    lo = df["low"].to_numpy()
    out = np.full(len(df), np.nan)
    cur = np.nan
    for i in range(2 * w, len(df)):
        j = i - w
        if lo[j] == lo[j - w : i + 1].min():
            cur = lo[j]
        out[i] = cur
    return pd.Series(out, index=df.index)


def walk_forward(n_bars: int, trades: list[Trade], k: int = 4) -> list[dict]:
    """Bagi riwayat menjadi k periode berurutan dan ukur kinerja tiap periode secara terpisah.
    Strategi yang hanya untung di satu periode kemungkinan overfit/kebetulan."""
    out = []
    for i in range(k):
        lo, hi = n_bars * i // k, n_bars * (i + 1) // k
        seg = [t for t in trades if lo <= t.entry_index < hi]
        m = metrics(seg, True)
        out.append({"fold": i + 1, "trades": m["trades"], "win_rate": m["win_rate"], "profit_factor": m["profit_factor"],
                     "total_return_pct": m["total_return_pct"],
                     "start": seg[0].entry_time if seg else None, "end": seg[-1].exit_time if seg else None})
    return out
