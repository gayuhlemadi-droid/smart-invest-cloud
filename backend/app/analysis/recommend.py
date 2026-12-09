"""TAHAP 9 — AI Decision & Recommendation Engine (berbasis aturan, dapat diuji).

- Menggabungkan faktor dengan bobot yang dapat dikonfigurasi, TANPA menghapus identitas tiap mesin
  (hasil Standard TA dan Kalimasada tetap ditampilkan terpisah).
- Faktor yang datanya tidak tersedia TIDAK dianggap positif: dikeluarkan dari rata-rata,
  menurunkan kelengkapan data dan tingkat keyakinan.
- Tanpa konfirmasi teknikal → WAIT, bukan BUY.
"""
from __future__ import annotations

import math

from ..data import defillama, derivatives, fundamentals, router, unlocks
from ..data.base import DataUnavailable

CRYPTO_WEIGHTS = {"technical": 20, "project_fundamental": 20, "team": 10, "tokenomics": 10, "whale": 15,
                  "narrative_adoption": 15, "market_liquidity": 10}
STOCK_WEIGHTS = {"fundamental": 25, "valuation": 20, "growth": 15, "quality": 10, "technical": 20,
                 "volume_flow": 5, "market_risk": 5}
FACTOR_LABEL = {
    "technical": "Analisis teknikal", "project_fundamental": "Fundamental proyek", "team": "Founder & tim",
    "tokenomics": "Tokenomics", "whale": "Whale & smart money", "narrative_adoption": "Narasi & adopsi",
    "market_liquidity": "Pasar & likuiditas", "fundamental": "Fundamental", "valuation": "Valuasi",
    "growth": "Pertumbuhan", "quality": "Kualitas bisnis", "volume_flow": "Volume & aliran dana", "market_risk": "Risiko pasar",
}


def clamp(x: float, a: float = 0, b: float = 100) -> float:
    return max(a, min(b, x))


def lin(x, x0, x1) -> float | None:
    """Petakan x secara linear: x0 → 0, x1 → 100."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    return clamp((x - x0) / (x1 - x0) * 100)


def logs(x, lo, hi) -> float | None:
    if not x or x <= 0:
        return None
    return clamp((math.log10(x) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) * 100)


def avg(*vals) -> float | None:
    v = [x for x in vals if x is not None]
    return sum(v) / len(v) if v else None


class F:
    """Wadah hasil satu faktor."""

    def __init__(self) -> None:
        self.score: float | None = None
        self.reasons: list[str] = []
        self.risks: list[str] = []
        self.data: dict = {}
        self.source = ""
        self.missing = ""


# ---------------- Faktor kripto ----------------
def crypto_factors(symbol: str, std: dict, project_info: dict | None, whale_summary: dict | None) -> tuple[dict[str, F], dict]:
    fs = {k: F() for k in CRYPTO_WEIGHTS}
    ctx: dict = {}
    # Teknikal
    t = fs["technical"]
    t.score, t.source = std.get("score"), "Standard TA 1D"
    t.reasons, t.risks = std.get("reasons", [])[:3], std.get("risks", [])[:3]
    # Data pasar
    mkt = None
    try:
        rows, _ = router.crypto_markets(250)
        mkt = next((r for r in rows if r["symbol"] == symbol), None)
    except DataUnavailable:
        pass
    detail = None
    try:
        detail = fundamentals.coin_detail(symbol) if not router.settings.is_demo else None
    except DataUnavailable as e:
        ctx["detail_error"] = str(e)
    ctx["coin"] = detail
    m = detail or mkt or {}
    mcap, vol = m.get("market_cap"), m.get("volume_24h")
    # Tokenomics
    tk = fs["tokenomics"]
    circ, mx, tot, fdv = m.get("circulating_supply"), m.get("max_supply"), m.get("total_supply"), m.get("fdv")
    ratio = circ / (mx or tot) if circ and (mx or tot) else None
    fdv_ratio = fdv / mcap if fdv and mcap else None
    tk.score = avg(lin(ratio, 0.2, 0.9) if ratio is not None else None, lin(fdv_ratio, 5, 1) if fdv_ratio else None)
    tk.data = {"circulating_ratio": ratio, "fdv_to_mcap": fdv_ratio, "max_supply": mx, "total_supply": tot}
    tk.source = "CoinGecko"
    if fdv_ratio and fdv_ratio > 2:
        tk.risks.append(f"FDV {fdv_ratio:.1f}× market cap: masih banyak token belum beredar (risiko unlock/dilusi).")
    if ratio is not None and ratio > 0.85:
        tk.reasons.append(f"{ratio * 100:.0f}% suplai sudah beredar; risiko dilusi rendah.")
    if not mx:
        tk.risks.append("Tidak ada suplai maksimum; perhatikan laju inflasi token.")
    unl = None
    if not router.settings.is_demo:
        try:
            unl = unlocks.for_symbol(symbol, (detail or {}).get("id"), (detail or mkt or {}).get("name"),
                                     (detail or mkt or {}).get("price"), circ)
        except DataUnavailable:
            unl = None
    ctx["unlocks"] = unl
    if unl and unl.get("risk"):
        tk.risks.append(unl["risk"])
        tk.score = (tk.score or 50) * 0.7
    elif unl and unl.get("next"):
        tk.reasons.append(f"Unlock berikutnya {unl['days_until_next']:.0f} hari lagi (DefiLlama).")
    elif unl and not unl.get("next"):
        tk.reasons.append("Tidak ada jadwal unlock cliff ke depan menurut DefiLlama.")
    else:
        tk.risks.append("Jadwal unlock tidak tercatat di dataset DefiLlama untuk token ini.")
    if tk.score is None:
        tk.missing = "Data suplai tidak tersedia."
    # Pasar & likuiditas (+ derivatif)
    ml = fs["market_liquidity"]
    deriv = None
    if not router.settings.is_demo:
        try:
            deriv = derivatives.snapshot(symbol)
        except DataUnavailable:
            deriv = None
    ctx["derivatives"] = deriv
    funding_pen = None
    if deriv and deriv.get("funding_rate_pct") is not None:
        fr = deriv["funding_rate_pct"]
        funding_pen = 100 - clamp(abs(fr) / 0.1 * 100)
    ml.score = avg(logs(mcap, 1e8, 1e11), lin((vol / mcap) if vol and mcap else None, 0.005, 0.1), funding_pen)
    ml.source = "CoinGecko + Binance Futures"
    if mcap and mcap < 1e8:
        ml.risks.append("Market cap < $100 juta: sangat volatil dan rawan manipulasi.")
    if vol and mcap and vol / mcap < 0.01:
        ml.risks.append("Volume harian < 1% market cap: likuiditas tipis.")
    for sgn in (deriv or {}).get("signals", []):
        (ml.risks if sgn["level"] == "warning" else ml.reasons).append(sgn["text"])
    # Fundamental proyek + narasi/adopsi (DefiLlama + aktivitas developer)
    pf, na = fs["project_fundamental"], fs["narrative_adoption"]
    proto = None
    if not router.settings.is_demo:
        try:
            proto = defillama.protocol_for(symbol, (detail or {}).get("id"))
        except DataUnavailable:
            proto = None
    ctx["protocol"] = proto
    fee = None
    if proto:
        try:
            fee = defillama.fees(proto["slug"])
        except DataUnavailable:
            fee = None
    ctx["fees"] = fee
    dev = (detail or {}).get("developer") or {}
    rev30 = ((fee or {}).get("dailyRevenue") or {}).get("30d")
    fee30 = ((fee or {}).get("dailyFees") or {}).get("30d")
    pf.score = avg(logs((proto or {}).get("tvl"), 1e7, 1e10), logs(fee30, 1e5, 1e8), logs(rev30, 5e4, 5e7),
                   lin(dev.get("commits_4w"), 0, 120) if dev.get("commits_4w") is not None else None)
    pf.source = "DefiLlama + CoinGecko developer data"
    if proto:
        pf.reasons.append(f"TVL ${proto['tvl'] / 1e6:,.0f} juta ({proto.get('category')}).")
    if fee30:
        pf.reasons.append(f"Fee protokol 30 hari ${fee30 / 1e6:,.1f} juta (penggunaan nyata).")
    if dev.get("commits_4w"):
        pf.reasons.append(f"{dev['commits_4w']} commit GitHub dalam 4 minggu.")
    if pf.score is None:
        pf.missing = "Tidak ada data TVL/fee/developer untuk aset ini."
    if proto and proto.get("change_7d") is not None:
        ch7 = proto["change_7d"]
        cat = next((c for c in defillama.narratives() if c["category"] == proto.get("category")), None)
        price30 = (detail or mkt or {}).get("change_30d_pct")
        na.score = avg(lin(ch7, -15, 15), lin((cat or {}).get("tvl_change_7d_pct"), -10, 10))
        na.data = {"tvl_change_7d_pct": ch7, "category": proto.get("category"),
                   "category_tvl_change_7d_pct": (cat or {}).get("tvl_change_7d_pct"), "price_change_30d_pct": price30}
        if ch7 > 5:
            na.reasons.append(f"TVL naik {ch7:.1f}% dalam 7 hari (adopsi bertambah).")
        if price30 and price30 > 40 and ch7 < 0:
            na.risks.append("Harga naik tajam sementara TVL turun: indikasi hype melebihi pertumbuhan penggunaan.")
        na.source = "DefiLlama"
    else:
        na.missing = "Bukan protokol DeFi terdaftar di DefiLlama; adopsi on-chain belum terukur."
    if detail and detail.get("categories"):
        na.data["categories"] = detail["categories"]
    # Tim
    tm = fs["team"]
    if project_info and project_info.get("team_rating") and any(x.get("source_url") for x in project_info.get("team", [])):
        tm.score = project_info["team_rating"] * 20
        tm.source = "Diisi pengguna (bersumber)"
        tm.reasons.append(f"Penilaian tim oleh pengguna: {project_info['team_rating']}/5 berdasarkan {len(project_info['team'])} anggota bersumber.")
    else:
        tm.missing = "Data tim belum diisi di halaman Proyek (wajib dengan tautan sumber)."
    # Whale
    wh = fs["whale"]
    tok = next((t for t in (whale_summary or {}).get("tokens", []) if t["token"] in (symbol, "W" + symbol)), None)
    if tok and (tok["inflow_usd"] + tok["outflow_usd"]) > 0:
        r = tok["net_outflow_usd"] / (tok["inflow_usd"] + tok["outflow_usd"])
        wh.score = clamp(50 + 50 * r)
        wh.data = tok
        wh.source = "Etherscan (24 jam)"
        if r > 0.2:
            wh.reasons.append(f"Arus bersih keluar exchange ${tok['net_outflow_usd'] / 1e6:,.1f} juta (potensi akumulasi).")
        elif r < -0.2:
            wh.risks.append(f"Arus bersih masuk exchange ${-tok['net_outflow_usd'] / 1e6:,.1f} juta (potensi tekanan jual, belum tentu dijual).")
    else:
        wh.missing = "Token tidak dipantau atau Etherscan API key belum diisi."
    return fs, ctx


# ---------------- Faktor saham ----------------
def stock_factors(market: str, symbol: str, std: dict) -> tuple[dict[str, F], dict]:
    fs = {k: F() for k in STOCK_WEIGHTS}
    ctx: dict = {}
    t = fs["technical"]
    t.score, t.source = std.get("score"), "Standard TA 1D"
    t.reasons, t.risks = std.get("reasons", [])[:3], std.get("risks", [])[:3]
    try:
        fd = fundamentals.get_stock_fundamentals(market, symbol)
    except DataUnavailable as e:
        fd = None
        ctx["fundamental_error"] = str(e)
    ctx["fundamentals"] = fd
    src = (fd or {}).get("source", "")
    if fd:
        f = fs["fundamental"]
        f.score = avg(lin(fd.get("roe_pct"), 0, 25), lin(fd.get("profit_margin_pct"), 0, 25),
                      lin(fd.get("debt_to_equity"), 2.5, 0.2) if fd.get("debt_to_equity") is not None else None,
                      lin(fd.get("current_ratio"), 0.7, 2.0))
        f.source = src
        if (fd.get("roe_pct") or 0) > 15:
            f.reasons.append(f"ROE {fd['roe_pct']:.1f}%: profitabilitas tinggi.")
        if (fd.get("debt_to_equity") or 0) > 2:
            f.risks.append(f"Debt/Equity {fd['debt_to_equity']:.2f}×: utang tinggi.")
        if (fd.get("profit_margin_pct") or 0) < 0:
            f.risks.append("Margin laba negatif (perusahaan rugi).")
        v = fs["valuation"]
        pe, pb = fd.get("pe"), fd.get("pb")
        v.score = avg(lin(pe, 40, 8) if pe and pe > 0 else (0 if pe is not None and pe <= 0 else None),
                      lin(pb, 6, 0.8) if pb else None, lin(fd.get("dividend_yield_pct"), 0, 6))
        v.source = src
        if pe and 0 < pe < 12:
            v.reasons.append(f"PER {pe:.1f}× tergolong murah.")
        if pe and pe > 35:
            v.risks.append(f"PER {pe:.1f}× tergolong mahal.")
        g = fs["growth"]
        g.score = avg(lin(fd.get("revenue_growth_pct"), -10, 25), lin(fd.get("earnings_growth_pct"), -20, 30))
        g.source = src
        if (fd.get("earnings_growth_pct") or 0) > 15:
            g.reasons.append(f"Laba tumbuh {fd['earnings_growth_pct']:.0f}% YoY.")
        if (fd.get("revenue_growth_pct") or 0) < 0:
            g.risks.append("Pendapatan menurun YoY.")
        q = fs["quality"]
        fcf = fd.get("free_cashflow")
        q.score = avg(lin(fd.get("operating_margin_pct"), 0, 30), 100 if fcf and fcf > 0 else (0 if fcf is not None else None),
                      lin(fd.get("roa_pct"), 0, 10))
        q.source = src
        if fcf is not None and fcf < 0:
            q.risks.append("Free cash flow negatif.")
    else:
        for k in ("fundamental", "valuation", "growth", "quality"):
            fs[k].missing = ctx.get("fundamental_error", "Data fundamental tidak tersedia.")
    vf = fs["volume_flow"]
    ind = std.get("indicators") or {}
    vr = ind.get("vol_ratio")
    vf.score = avg(lin(vr, 0.5, 2.0) if vr is not None else None, std.get("components", {}).get("volume", 0) / 15 * 100 if std.get("components") else None)
    vf.source = "Volume & OBV (Standard TA)"
    vf.risks.append("Foreign flow IDX belum tersedia (butuh vendor data berlisensi)." if market == "idx" else "Data institutional flow belum tersedia.")
    mr = fs["market_risk"]
    try:
        idx_sym = "IHSG" if market == "idx" else "SPX"
        from . import standard_ta

        d = router.get_ohlcv(market, idx_sym, "1d")
        idx_std = standard_ta.analyze(d.df, "1d")
        beta = (fd or {}).get("beta")
        mr.score = avg(idx_std.get("score"), lin(beta, 2.0, 0.6) if beta else None)
        mr.data = {"index": idx_sym, "index_trend": idx_std.get("trend"), "index_score": idx_std.get("score"), "beta": beta}
        mr.source = f"Tren {idx_sym} + beta"
        if idx_std.get("trend") == "turun":
            mr.risks.append(f"Indeks {idx_sym} sedang tren turun.")
    except DataUnavailable:
        mr.missing = "Data indeks tidak tersedia."
    return fs, ctx


# ---------------- Gabungan & keputusan ----------------
def combine(fs: dict[str, F], weights: dict[str, float]) -> tuple[float | None, float]:
    avail = {k: f for k, f in fs.items() if f.score is not None and weights.get(k, 0) > 0}
    tw = sum(weights.values()) or 1
    aw = sum(weights[k] for k in avail)
    if not aw:
        return None, 0.0
    return round(sum(weights[k] * f.score for k, f in avail.items()) / aw, 1), aw / tw


def decide(score: float | None, completeness: float, std: dict, mtf_alignment: str, held: bool,
           critical: list[str], stale: bool) -> tuple[str, str]:
    if score is None or std.get("recommendation") == "INSUFFICIENT_DATA" or completeness < 0.4:
        return "WAIT", "INSUFFICIENT DATA: kelengkapan data belum cukup untuk keputusan."
    if held:
        if score < 35 or (std.get("recommendation") == "SELL" and score < 50):
            return "SELL", "Skor gabungan lemah dan/atau sinyal exit teknikal aktif."
        return "HOLD", "Posisi dipertahankan; belum ada sinyal keluar yang kuat."
    if critical:
        return "AVOID", "Ada risiko kritis: " + "; ".join(critical)
    if score < 30:
        return "AVOID", "Skor gabungan sangat rendah."
    if stale:
        return "WAIT", "Data terlambat; tunggu data terbaru."
    if score >= 70 and std.get("recommendation") == "BUY" and mtf_alignment != "bertentangan":
        return "BUY", "Skor gabungan tinggi dan sinyal entry teknikal terkonfirmasi."
    if score >= 70:
        return "WAIT", "Kandidat menarik, tetapi belum ada konfirmasi entry teknikal (atau timeframe besar berlawanan)."
    return "WAIT", "Belum memenuhi syarat BUY."


def build(market: str, symbol: str, analysis: dict, weights: dict[str, float], held: bool,
          project_info: dict | None = None, whale_summary: dict | None = None) -> dict:
    std, kal, meta = analysis["standard"], analysis["kalimasada"], analysis["data"]
    if market == "crypto":
        fs, ctx = crypto_factors(symbol, std, project_info, whale_summary)
    else:
        fs, ctx = stock_factors(market, symbol, std)
    score, completeness = combine(fs, weights)
    critical = []
    if market == "crypto":
        coin = ctx.get("coin") or {}
        mcap, vol = coin.get("market_cap"), coin.get("volume_24h")
        if mcap and mcap < 1e8 and vol and vol / mcap < 0.01:
            critical.append("market cap kecil dan likuiditas tipis")
        if coin.get("fdv") and mcap and coin["fdv"] / mcap > 5:
            critical.append("FDV > 5× market cap")
    else:
        fd = ctx.get("fundamentals") or {}
        if (fd.get("profit_margin_pct") or 0) < 0 and (fd.get("debt_to_equity") or 0) > 2:
            critical.append("rugi dengan utang tinggi")
    clarity = abs((score or 50) - 50) / 50
    mtf = analysis["mtf"]["alignment"]
    conf = 100 * completeness * (0.55 + 0.45 * clarity) * (0.8 if mtf == "bertentangan" else 1) * (0.7 if meta.get("stale") else 1)
    rec, why = decide(score, completeness, std, mtf, held, critical, meta.get("stale"))
    lv = std.get("levels") or {}
    technical_reasons = fs["technical"].reasons
    fundamental_reasons = [r for k, f in fs.items() if k not in ("technical", "whale") for r in f.reasons]
    risks = critical + [r for f in fs.values() for r in f.risks]
    whale_txt = fs["whale"].reasons + fs["whale"].risks if "whale" in fs else []
    return {
        "asset": analysis["asset"],
        "price": {"value": meta.get("last_price"), "time": meta.get("last_price_time"), "currency": meta.get("currency"),
                  "source": meta.get("source"), "data_type": meta.get("data_type"), "is_demo": meta.get("is_demo")},
        "recommendation": rec, "decision_reason": why, "score": score,
        "data_completeness_pct": round(completeness * 100), "confidence_pct": round(conf),
        "timeframe": "1D — swing (beberapa hari hingga minggu)",
        "entry_area": [lv.get("entry_low"), lv.get("entry_high")], "stop_loss": lv.get("stop_loss"),
        "tp1": lv.get("tp1"), "tp2": lv.get("tp2"), "risk_reward": lv.get("risk_reward_tp1"),
        "technical_reasons": technical_reasons, "fundamental_reasons": fundamental_reasons,
        "whale_activity": whale_txt or (["Data whale belum tersedia untuk aset ini."] if market == "crypto" else ["Tidak berlaku untuk saham."]),
        "main_risks": list(dict.fromkeys(risks))[:8],
        "invalidation": lv.get("invalidation"),
        "held": held,
        "engines": {"standard": {"recommendation": std.get("recommendation"), "score": std.get("score")},
                    "kalimasada": {"recommendation": kal.get("recommendation"), "score": kal.get("score")},
                    "mtf_alignment": mtf},
        "factors": [{"key": k, "label": FACTOR_LABEL[k], "weight": weights.get(k, 0), "score": None if f.score is None else round(f.score, 1),
                     "available": f.score is not None, "source": f.source, "missing": f.missing, "data": f.data,
                     "reasons": f.reasons, "risks": f.risks} for k, f in fs.items()],
        "context": {"derivatives": ctx.get("derivatives"), "protocol": ctx.get("protocol"), "fees": ctx.get("fees"),
                    "unlocks": ctx.get("unlocks"),
                    "coin": ctx.get("coin"), "fundamentals": ctx.get("fundamentals")},
        "separation": {
            "facts": "Harga, indikator, TVL, fee, suplai, arus on-chain: angka dari sumber yang disebut.",
            "estimates": "Label exchange, nilai wajar, skor faktor: estimasi berdasarkan aturan.",
            "interpretation": "Rekomendasi dan alasan: interpretasi aturan, bukan kepastian.",
        },
        "disclaimer": "Analisis probabilistik, bukan jaminan keuntungan atau saran investasi pribadi.",
    }
