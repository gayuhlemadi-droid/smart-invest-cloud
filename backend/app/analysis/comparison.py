"""STRATEGY COMPARISON ENGINE — menyandingkan Engine 1 dan Engine 2 tanpa mencampur keputusannya."""


def _fmt_levels(lv: dict | None) -> dict:
    lv = lv or {}
    return {
        "entry": [lv.get("entry_low"), lv.get("entry_high")] if lv.get("entry_low") is not None else None,
        "stop_loss": lv.get("stop_loss"),
        "tp1": lv.get("tp1"), "tp2": lv.get("tp2"),
        "rr": lv.get("risk_reward_tp1"),
    }


def compare(std: dict, kal: dict) -> dict:
    s_rec, k_rec = std.get("recommendation"), kal.get("recommendation")
    sl, kl = _fmt_levels(std.get("levels")), _fmt_levels(kal.get("levels"))
    table = [
        {"parameter": "Trend", "standard": std.get("trend"), "kalimasada": kal.get("trend")},
        {"parameter": "Momentum", "standard": std.get("momentum"), "kalimasada": kal.get("momentum")},
        {"parameter": "Entry", "standard": sl["entry"], "kalimasada": kl["entry"]},
        {"parameter": "Stop Loss", "standard": sl["stop_loss"], "kalimasada": kl["stop_loss"]},
        {"parameter": "Target Profit 1", "standard": sl["tp1"], "kalimasada": kl["tp1"]},
        {"parameter": "Target Profit 2", "standard": sl["tp2"], "kalimasada": kl["tp2"]},
        {"parameter": "Risk/Reward", "standard": sl["rr"], "kalimasada": kl["rr"]},
        {"parameter": "Skor", "standard": std.get("score"), "kalimasada": kal.get("score")},
        {"parameter": "Rekomendasi", "standard": s_rec, "kalimasada": k_rec},
    ]
    notes = []
    if k_rec == "NOT_CONFIGURED":
        status = "Kalimasada belum dikonfigurasi"
    elif "INSUFFICIENT_DATA" in (s_rec, k_rec):
        status = "Data belum cukup"
    elif s_rec == k_rec == "BUY":
        status = "Kedua strategi sepakat BUY"
    elif s_rec == k_rec == "WAIT":
        status = "Kedua strategi sepakat WAIT"
    elif s_rec == k_rec == "SELL":
        status = "Kedua strategi sepakat SELL"
    else:
        status = "Sinyal berbeda"
    sa, ka = std.get("signal_bar_age"), kal.get("signal_bar_age")
    if s_rec == k_rec == "BUY" and sa is not None and ka is not None and sa != ka:
        notes.append(f"{'Standard TA' if sa > ka else 'Kalimasada'} memberi sinyal lebih dulu ({abs(sa - ka)} candle).")
    elif s_rec == "BUY" and k_rec != "BUY":
        notes.append("Standard TA sudah memberi sinyal; Kalimasada belum.")
    elif k_rec == "BUY" and s_rec != "BUY":
        notes.append("Kalimasada sudah memberi sinyal; Standard TA belum.")
    if std.get("stale_data") or kal.get("stale_data"):
        notes.append("Sinyal belum terkonfirmasi karena data terlambat.")
    if s_rec == "WAIT" and k_rec == "WAIT":
        notes.append("Sinyal belum terkonfirmasi oleh kedua strategi.")
    notes.append("Skor lebih tinggi tidak berarti strategi lebih akurat. Lihat hasil backtest masing-masing.")
    return {"status": status, "table": table, "notes": notes}
