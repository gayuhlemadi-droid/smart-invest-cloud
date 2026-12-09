"""Kalkulator risiko: ukuran posisi berbasis modal, risiko per trade, jarak SL, dan biaya transaksi."""
import math

from pydantic import BaseModel, Field


class PositionInput(BaseModel):
    capital: float = Field(gt=0)
    risk_pct: float = Field(1.0, gt=0, le=100, description="Risiko per trade, % modal")
    entry: float = Field(gt=0)
    stop_loss: float = Field(gt=0)
    tp1: float | None = None
    tp2: float | None = None
    fee_buy_pct: float = 0.15
    fee_sell_pct: float = 0.25
    slippage_pct: float = 0.05
    lot_size: int = Field(1, ge=1, description="100 untuk saham IDX")
    max_position_pct: float = Field(25, gt=0, le=100)
    current_exposure_pct: float = Field(0, ge=0)
    max_exposure_pct: float = Field(100, gt=0)
    daily_loss_pct_so_far: float = Field(0, ge=0)
    daily_loss_limit_pct: float = Field(3, gt=0)
    fractional: bool = False  # kripto boleh pecahan


def position_size(x: PositionInput) -> dict:
    warnings = []
    if x.stop_loss >= x.entry:
        return {"error": "Stop loss harus di bawah harga entry (posisi beli)."}
    fb, fs, sl = x.fee_buy_pct / 100, x.fee_sell_pct / 100, x.slippage_pct / 100
    cost_in = x.entry * (1 + sl) * (1 + fb)
    out_at_sl = x.stop_loss * (1 - sl) * (1 - fs)
    risk_unit = cost_in - out_at_sl
    budget = x.capital * x.risk_pct / 100
    units = budget / risk_unit
    max_units_value = x.capital * x.max_position_pct / 100 / cost_in
    room = max(0.0, x.max_exposure_pct - x.current_exposure_pct) * x.capital / 100 / cost_in
    limit_units = min(units, max_units_value, room)
    if limit_units < units:
        warnings.append("Ukuran posisi dibatasi oleh batas maksimal per posisi atau eksposur portofolio.")
    if not x.fractional:
        lots = math.floor(limit_units / x.lot_size)
        units = lots * x.lot_size
    else:
        lots = None
        units = math.floor(limit_units * 1e6) / 1e6
    if units <= 0:
        warnings.append("Modal/risiko terlalu kecil untuk 1 lot dengan jarak stop loss ini.")
    if x.risk_pct > 2:
        warnings.append("Risiko per trade > 2% modal tergolong agresif.")
    if x.daily_loss_pct_so_far >= x.daily_loss_limit_pct:
        warnings.append("Batas kerugian harian sudah tercapai. Sebaiknya tidak membuka posisi baru hari ini.")
    value = units * cost_in
    risk_amt = units * risk_unit

    def rr(tp):
        if not tp:
            return None
        gain_unit = tp * (1 - sl) * (1 - fs) - cost_in
        return {"target": tp, "net_profit": units * gain_unit, "rr_net": gain_unit / risk_unit, "pct_move": (tp / x.entry - 1) * 100}

    return {
        "units": units, "lots": lots, "position_value": value, "position_pct_of_capital": value / x.capital * 100,
        "risk_amount": risk_amt, "risk_pct_actual": risk_amt / x.capital * 100, "risk_per_unit": risk_unit,
        "sl_distance_pct": (1 - x.stop_loss / x.entry) * 100,
        "fees_estimate": units * (x.entry * fb + x.stop_loss * fs),
        "tp1": rr(x.tp1), "tp2": rr(x.tp2),
        "exposure_after_pct": x.current_exposure_pct + value / x.capital * 100,
        "warnings": warnings,
        "note": "Risiko dihitung sampai stop loss termasuk fee dan slippage. Gap harga dapat membuat kerugian aktual lebih besar.",
    }
