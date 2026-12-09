"""Endpoint tahap 7–12: rekomendasi, ringkasan harian, derivatif & sentimen, proyek, whale,
portofolio & jurnal, alert, dan backtest batch/walk-forward."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import alerts as al
from ..analysis import portfolio as pf
from ..analysis import recommend, service
from ..data import cmc, coingecko, defillama, derivatives, fundamentals, router as data_router, unlocks, whale
from ..data.base import TIMEFRAMES, DataUnavailable, iso, now_utc
from ..db import get_db
from ..models import AlertEvent, AlertRule, DailySummary, JournalEntry, ProjectInfo, RecommendationRecord, StockFundamentalManual
from ..security import get_setting
from ..strategy_store import as_dict, get_config
from .auth import admin, current

router = APIRouter(prefix="/api")


def _mkt(m: str) -> str:
    if m not in ("idx", "us", "crypto"):
        raise HTTPException(400, "market harus idx, us, atau crypto")
    return m


def project_dict(p: ProjectInfo | None) -> dict | None:
    if not p:
        return None
    return {"symbol": p.symbol, "team": p.team or [], "investors": p.investors or [], "team_rating": p.team_rating,
            "notes": p.notes, "updated_at": p.updated_at.isoformat() if p.updated_at else None}


def whale_cached(db: Session) -> dict | None:
    return whale.summary(db, 24) if get_setting("ETHERSCAN_API_KEY") else None


def make_recommendation(db: Session, market: str, symbol: str) -> dict:
    symbol = symbol.upper()
    kcfg = as_dict(get_config(db, "kalimasada"))
    scfg = as_dict(get_config(db, "standard"))
    weights = as_dict(get_config(db, "rec_crypto" if market == "crypto" else "rec_stock"))["params"]
    analysis = service.analyze_asset(market, symbol, "1d", kcfg, scfg["params"])
    proj = db.scalar(select(ProjectInfo).where(ProjectInfo.symbol == symbol)) if market == "crypto" else None
    rec = recommend.build(market, symbol, analysis, weights, pf.holds(db, market, symbol), project_dict(proj),
                          whale_cached(db) if market == "crypto" else None)
    prev = db.scalar(select(RecommendationRecord).where(RecommendationRecord.market == market, RecommendationRecord.symbol == symbol)
                     .order_by(RecommendationRecord.id.desc()))
    db.add(RecommendationRecord(market=market, symbol=symbol, recommendation=rec["recommendation"], score=rec["score"],
                                confidence=rec["confidence_pct"], payload={k: rec[k] for k in ("decision_reason", "main_risks", "entry_area", "stop_loss", "tp1", "tp2")}))
    db.commit()
    al.on_recommendation(db, market, symbol, prev.recommendation if prev else None, rec["recommendation"], rec["score"])
    rec["previous"] = {"recommendation": prev.recommendation, "time": prev.created_at.isoformat()} if prev else None
    rec["chart_link"] = f"/analyze?market={market}&symbol={symbol}&tf=1d"
    return rec


@router.get("/recommend/{market}/{symbol}")
def recommend_one(market: str, symbol: str, db: Session = Depends(get_db)):
    return make_recommendation(db, _mkt(market), symbol)


# ---------- Ringkasan harian ----------
def build_daily(db: Session, per_market: int = 5) -> dict:
    from ..analysis import screener

    items, errors = [], []
    for m in ("crypto", "idx", "us"):
        try:
            top = screener.run(m, 40)["top10"][:per_market]
        except DataUnavailable as e:
            errors.append(f"{m}: {e}")
            continue
        for r in top:
            try:
                rec = make_recommendation(db, m, r["symbol"])
                items.append({k: rec[k] for k in ("asset", "price", "recommendation", "decision_reason", "score", "confidence_pct",
                                                  "data_completeness_pct", "entry_area", "stop_loss", "tp1", "tp2", "risk_reward",
                                                  "main_risks", "chart_link")})
            except DataUnavailable as e:
                errors.append(f"{r['symbol']}: {e}")
    market = {}
    for name, fn in (("fear_greed", derivatives.fear_greed), ("stablecoins", defillama.stablecoins)):
        if data_router.settings.is_demo:
            break
        try:
            market[name] = fn()
        except DataUnavailable as e:
            errors.append(f"{name}: {e}")
    buys = [i for i in items if i["recommendation"] == "BUY"]
    watch = sorted([i for i in items if i["recommendation"] == "WAIT" and (i["score"] or 0) >= 65], key=lambda i: -(i["score"] or 0))
    avoid = [i for i in items if i["recommendation"] == "AVOID"]
    lines = [f"{len(items)} aset teratas dianalisis: {len(buys)} BUY, {len(watch)} kandidat menunggu konfirmasi, {len(avoid)} AVOID."]
    if (fg := market.get("fear_greed")):
        lines.append(f"Sentimen kripto: Fear & Greed {fg['value']} ({fg['label']}).")
    if (sc := market.get("stablecoins")) and sc.get("change_7d_pct") is not None:
        lines.append(f"Suplai stablecoin {'naik' if sc['change_7d_pct'] > 0 else 'turun'} {abs(sc['change_7d_pct']):.2f}% dalam 7 hari "
                     f"({'likuiditas masuk' if sc['change_7d_pct'] > 0 else 'likuiditas keluar'}).")
    if not buys:
        lines.append("Belum ada setup BUY yang terkonfirmasi; prioritas: tunggu (WAIT).")
    payload = {"generated_at": iso(now_utc()), "headline": lines, "buy": buys, "watch": watch[:8], "avoid": avoid,
               "items": items, "market": market, "errors": errors, "is_demo": data_router.settings.is_demo,
               "disclaimer": "Ringkasan berdasarkan data yang tersedia saat dibuat; bukan jaminan keuntungan."}
    from datetime import timedelta

    db.add(DailySummary(day=datetime.now(timezone(timedelta(hours=7))).date().isoformat(), payload=payload))
    db.commit()
    return payload


def daily_telegram_text(p: dict) -> str:
    out = ["📊 Ringkasan harian Smart Invest" + (" (DEMO)" if p.get("is_demo") else "")] + p["headline"]
    for i in p["buy"][:5]:
        out.append(f"🟢 BUY {i['asset']['symbol']} skor {i['score']} · entry {i['entry_area'][0]:.6g}–{i['entry_area'][1]:.6g} · SL {i['stop_loss']:.6g}")
    for i in p["watch"][:5]:
        out.append(f"⚪ Pantau {i['asset']['symbol']} skor {i['score']}: {i['decision_reason']}")
    out.append("Analisis probabilistik, bukan jaminan keuntungan.")
    return "\n".join(out)


@router.get("/summary/daily")
def daily(db: Session = Depends(get_db)):
    row = db.scalar(select(DailySummary).order_by(DailySummary.id.desc()))
    return row.payload if row else None


@router.post("/summary/daily/run")
def daily_run(_: dict = Depends(admin), db: Session = Depends(get_db)):
    return build_daily(db)


# ---------- Derivatif & sentimen ----------
@router.get("/derivatives/{symbol}")
def deriv(symbol: str):
    return derivatives.snapshot(symbol)


@router.get("/sentiment")
def sentiment():
    out: dict = {"errors": []}
    for k, fn in (("fear_greed", derivatives.fear_greed), ("stablecoins", defillama.stablecoins), ("narratives", defillama.narratives),
                  ("altseason", cmc.altcoin_season), ("cmc_fear_greed", cmc.fear_greed)):  # memakai cache dashboard bila ada
        try:
            out[k] = fn()
        except DataUnavailable as e:
            out["errors"].append(f"{k}: {e}")
    try:
        out["categories"] = sorted(fundamentals.categories(), key=lambda c: -(c["market_cap"] or 0))[:25]
    except DataUnavailable as e:
        out["errors"].append(f"categories: {e}")
    majors = []
    for s in ("BTC", "ETH", "SOL", "BNB", "XRP"):
        try:
            d = derivatives.snapshot(s)
            majors.append({k: d.get(k) for k in ("symbol", "funding_rate_pct", "open_interest_usd", "oi_change_24h_pct",
                                                 "price_change_24h_pct", "long_short_ratio", "signals")})
        except DataUnavailable as e:
            out["errors"].append(f"{s}: {e}")
    out["derivatives"] = majors
    out["fetched_at"] = iso(now_utc())
    return out


# ---------- Proyek kripto ----------
@router.get("/project/{symbol}")
def project(symbol: str, db: Session = Depends(get_db)):
    symbol = symbol.upper()
    out: dict = {"symbol": symbol, "errors": []}
    try:
        out["coin"] = fundamentals.coin_detail(symbol)
    except DataUnavailable as e:
        out["errors"].append(str(e))
    try:
        proto = defillama.protocol_for(symbol, (out.get("coin") or {}).get("id"))
        out["protocol"] = proto
        out["fees"] = defillama.fees(proto["slug"]) if proto else None
    except DataUnavailable as e:
        out["errors"].append(str(e))
    out["info"] = project_dict(db.scalar(select(ProjectInfo).where(ProjectInfo.symbol == symbol)))
    c = out.get("coin") or {}
    try:
        u = unlocks.for_symbol(symbol, c.get("id"), c.get("name"), c.get("price"), c.get("circulating_supply"))
    except DataUnavailable as e:
        u, out["errors"] = None, out["errors"] + [str(e)]
    out["unlock"] = u or {"available": False, "note": "Token ini tidak tercatat di dataset emisi DefiLlama. Perhatikan rasio FDV/market cap."}
    return out


class Person(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    role: str = Field("", max_length=120)
    background: str = Field("", max_length=600)
    source_url: str = Field(max_length=500)

    @field_validator("source_url")
    @classmethod
    def https_only(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("Sumber wajib berupa tautan https://")
        return v


class Investor(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    round: str = Field("", max_length=60)
    date: str = Field("", max_length=20)
    amount: str = Field("", max_length=40)
    source_url: str = Field(max_length=500)

    @field_validator("source_url")
    @classmethod
    def https_only(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("Sumber wajib berupa tautan https://")
        return v


class ProjectIn(BaseModel):
    team: list[Person] = Field(default_factory=list, max_length=30)
    investors: list[Investor] = Field(default_factory=list, max_length=30)
    team_rating: int | None = Field(None, ge=1, le=5)
    notes: str = Field("", max_length=3000)


@router.put("/project/{symbol}")
def project_put(symbol: str, body: ProjectIn, db: Session = Depends(get_db)):
    symbol = symbol.upper()[:30]
    p = db.scalar(select(ProjectInfo).where(ProjectInfo.symbol == symbol)) or ProjectInfo(symbol=symbol)
    p.team, p.investors = [x.model_dump() for x in body.team], [x.model_dump() for x in body.investors]
    p.team_rating, p.notes, p.updated_at = body.team_rating, body.notes, datetime.now(timezone.utc)
    db.add(p)
    db.commit()
    return project_dict(p)


# ---------- Whale ----------
@router.get("/whale")
def whale_summary(hours: int = Query(24, ge=1, le=168), db: Session = Depends(get_db)):
    if not get_setting("ETHERSCAN_API_KEY"):
        return {"available": False, "reason": "Etherscan API key belum diisi di halaman Pengaturan."}
    return {"available": True, "tracked": [{"chain": whale.CHAINS[c][0], "token": s, "min_usd": th} for c, s, _, _, th in whale.TOKENS],
            **whale.summary(db, hours)}


@router.post("/whale/refresh")
def whale_refresh(_: dict = Depends(admin), db: Session = Depends(get_db)):
    key = get_setting("ETHERSCAN_API_KEY")
    if not key:
        raise HTTPException(400, "Etherscan API key belum diisi.")
    return whale.refresh(db, key)


@router.get("/whale/labels")
def whale_labels():
    return {"labels": whale.labels(), "note": "Label default adalah estimasi; tambahkan/ubah label yang sudah Anda verifikasi."}


class LabelIn(BaseModel):
    address: str = Field(pattern=r"^0x[0-9a-fA-F]{40}$")
    label: str | None = Field(None, max_length=60)


@router.put("/whale/labels")
def whale_label_put(body: LabelIn, _: dict = Depends(admin)):
    whale.save_custom_label(body.address, body.label)
    return {"ok": True}


# ---------- Portofolio & jurnal ----------
@router.get("/portfolio")
def portfolio(db: Session = Depends(get_db)):
    cap = get_setting("CAPITAL")
    try:
        capf = float(cap) if cap else None
    except ValueError:
        capf = None
    return pf.compute(db, capf)


class JournalIn(BaseModel):
    market: str = Field(pattern="^(idx|us|crypto)$")
    symbol: str = Field(min_length=1, max_length=30)
    side: str = Field(pattern="^(buy|sell)$")
    quantity: float = Field(gt=0)
    price: float = Field(gt=0)
    fee: float = Field(0, ge=0)
    strategy: str = Field("", max_length=20)
    reason: str = Field("", max_length=2000)
    executed_at: datetime | None = None


@router.post("/journal")
def journal_add(body: JournalIn, u: dict = Depends(current), db: Session = Depends(get_db)):
    sym = body.symbol.upper().strip()
    if body.side == "sell":
        q = sum(r.quantity if r.side == "buy" else -r.quantity for r in
                db.scalars(select(JournalEntry).where(JournalEntry.market == body.market, JournalEntry.symbol == sym)))
        if body.quantity > q + 1e-9:
            raise HTTPException(422, f"Jumlah jual melebihi kepemilikan ({q:g}).")
    e = JournalEntry(user_id=u["id"], market=body.market, symbol=sym, side=body.side, quantity=body.quantity, price=body.price,
                     fee=body.fee, strategy=body.strategy, reason=body.reason, executed_at=body.executed_at or datetime.now(timezone.utc))
    db.add(e)
    db.commit()
    return {"ok": True, "id": e.id}


@router.delete("/journal/{jid}")
def journal_del(jid: int, db: Session = Depends(get_db)):
    e = db.get(JournalEntry, jid)
    if not e:
        raise HTTPException(404, "Tidak ditemukan.")
    db.delete(e)
    db.commit()
    return {"ok": True}


# ---------- Alert ----------
class RuleIn(BaseModel):
    market: str = Field(pattern="^(idx|us|crypto)$")
    symbol: str = Field(min_length=1, max_length=30)
    kind: str
    timeframe: str = "1d"
    threshold: dict = Field(default_factory=dict)
    telegram: bool = True

    @field_validator("kind")
    @classmethod
    def kind_ok(cls, v):
        if v not in al.KINDS:
            raise ValueError("Jenis alert tidak dikenal")
        return v

    @field_validator("timeframe")
    @classmethod
    def tf_ok(cls, v):
        if v not in TIMEFRAMES:
            raise ValueError("Timeframe tidak dikenal")
        return v


@router.get("/alerts/kinds")
def alert_kinds():
    return al.KINDS


@router.get("/alerts/rules")
def rules(db: Session = Depends(get_db)):
    return [{"id": r.id, "market": r.market, "symbol": r.symbol, "kind": r.kind, "label": al.KINDS.get(r.kind, r.kind),
             "timeframe": r.timeframe, "threshold": r.threshold, "active": r.active, "telegram": r.telegram is not False,
             "state": r.state, "last_checked_at": r.last_checked_at.isoformat() if r.last_checked_at else None,
             "last_fired_at": r.last_fired_at.isoformat() if r.last_fired_at else None}
            for r in db.scalars(select(AlertRule).order_by(AlertRule.id.desc()))]


@router.post("/alerts/rules")
def rule_add(body: RuleIn, u: dict = Depends(current), db: Session = Depends(get_db)):
    if body.kind in ("price_above", "price_below") and "level" not in body.threshold:
        raise HTTPException(422, "Isi level harga.")
    r = AlertRule(user_id=u["id"], market=body.market, symbol=body.symbol.upper(), kind=body.kind, timeframe=body.timeframe,
                  threshold=body.threshold, telegram=body.telegram, state={})
    db.add(r)
    db.commit()
    return {"ok": True, "id": r.id}


@router.post("/alerts/rules/{rid}/toggle")
def rule_toggle(rid: int, db: Session = Depends(get_db)):
    r = db.get(AlertRule, rid)
    if not r:
        raise HTTPException(404, "Tidak ditemukan.")
    r.active = not r.active
    db.commit()
    return {"active": r.active}


@router.delete("/alerts/rules/{rid}")
def rule_del(rid: int, db: Session = Depends(get_db)):
    r = db.get(AlertRule, rid)
    if r:
        db.delete(r)
        db.commit()
    return {"ok": True}


@router.get("/alerts/events")
def events(db: Session = Depends(get_db)):
    rows = db.scalars(select(AlertEvent).order_by(AlertEvent.id.desc()).limit(100)).all()
    return [{"id": e.id, "kind": e.kind, "label": al.KINDS.get(e.kind, e.kind), "symbol": e.symbol, "message": e.message,
             "telegram": e.sent_telegram, "read": e.read, "time": e.created_at.isoformat()} for e in rows]


@router.post("/alerts/events/read")
def events_read(db: Session = Depends(get_db)):
    for e in db.scalars(select(AlertEvent).where(AlertEvent.read.is_(False))):
        e.read = True
    db.commit()
    return {"ok": True}


@router.post("/alerts/check-now")
def check_now(_: dict = Depends(admin), db: Session = Depends(get_db)):
    return al.evaluate_rules(db)


@router.post("/telegram/test")
def tg_test(_: dict = Depends(admin)):
    ok, err = al.send_telegram("✅ Tes notifikasi Smart Invest berhasil.")
    if not ok:
        raise HTTPException(400, err)
    return {"ok": True}


@router.post("/telegram/detect-chat")
def tg_detect(a: dict = Depends(admin), db: Session = Depends(get_db)):
    from ..security import set_setting

    cid, info = al.detect_chat_id()
    if not cid:
        raise HTTPException(400, info)
    set_setting(db, "TELEGRAM_CHAT_ID", cid, a["email"])
    return {"chat_id": cid, "name": info}


# ---------- Backtest batch (validasi multi-aset) ----------
class BatchIn(BaseModel):
    market: str = Field(pattern="^(idx|us|crypto)$")
    symbols: list[str] = Field(min_length=1, max_length=15)
    timeframe: str = "1d"


@router.post("/backtest-batch")
def backtest_batch(body: BatchIn, db: Session = Depends(get_db)):
    if body.timeframe not in TIMEFRAMES:
        raise HTTPException(400, "Timeframe tidak dikenal")
    kcfg = as_dict(get_config(db, "kalimasada"))
    scfg = as_dict(get_config(db, "standard"))
    rows, agg = [], {"standard": [], "kalimasada": []}
    for s in body.symbols:
        res = service.backtest_asset(body.market, s, [body.timeframe], kcfg, None, 0.3, scfg["params"])["results"][body.timeframe]
        row = {"symbol": s.upper(), "error": res.get("error")}
        for eng in ("standard", "kalimasada"):
            r = res.get(eng) or {}
            if "all_net" in r:
                row[eng] = {"all": r["all_net"], "oos": r["out_of_sample_net"], "walk_forward": r.get("walk_forward")}
                agg[eng].append(r["all_net"])
            else:
                row[eng] = {"error": r.get("error")}
        rows.append(row)

    def pool(ms):
        n = sum(m["trades"] for m in ms)
        if not n:
            return None
        return {"assets": len(ms), "trades": n,
                "win_rate": sum((m["win_rate"] or 0) * m["trades"] for m in ms) / n,
                "assets_profitable": sum(1 for m in ms if (m["total_return_pct"] or 0) > 0),
                "median_return_pct": sorted(m["total_return_pct"] or 0 for m in ms)[len(ms) // 2]}

    return {"rows": rows, "summary": {k: pool(v) for k, v in agg.items()},
            "note": "Konsistensi lintas aset lebih penting daripada hasil terbaik satu aset (menghindari overfitting)."}



# ---------- Fundamental saham (isian manual dari laporan keuangan) ----------
class FundIn(BaseModel):
    period: str = Field(min_length=2, max_length=30)
    source_url: str = Field(max_length=500)
    values: dict[str, float | None]

    @field_validator("source_url")
    @classmethod
    def https_only(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("Sumber wajib berupa tautan https:// (mis. laporan keuangan di idx.co.id)")
        return v

    @field_validator("values")
    @classmethod
    def known(cls, v: dict) -> dict:
        bad = [k for k in v if k not in fundamentals.MANUAL_FIELDS]
        if bad:
            raise ValueError(f"Kolom tidak dikenal: {bad}")
        return v


@router.get("/fundamental/{market}/{symbol}")
def fund_get(market: str, symbol: str):
    market = _mkt(market)
    m = fundamentals.manual(market, symbol)
    auto = None
    if not m:
        try:
            auto = fundamentals.get_stock_fundamentals(market, symbol)
        except DataUnavailable as e:
            auto = {"error": str(e)}
    return {"fields": fundamentals.MANUAL_FIELDS, "manual": m, "auto": auto}


@router.put("/fundamental/{market}/{symbol}")
def fund_put(market: str, symbol: str, body: FundIn, db: Session = Depends(get_db)):
    market = _mkt(market)
    if market == "crypto":
        raise HTTPException(400, "Untuk kripto gunakan halaman Proyek.")
    sym = symbol.upper()[:30]
    r = db.scalar(select(StockFundamentalManual).where(StockFundamentalManual.market == market, StockFundamentalManual.symbol == sym)) \
        or StockFundamentalManual(market=market, symbol=sym)
    r.period, r.source_url, r.values, r.updated_at = body.period, body.source_url, body.values, datetime.now(timezone.utc)
    db.add(r)
    db.commit()
    from ..cache import cache  # noqa: F401
    return {"ok": True}


# ---------- Dashboard pusat kendali ----------
def _regime(parts: dict[str, tuple[float | None, float]]) -> dict:
    avail = {k: v for k, v in parts.items() if v[0] is not None}
    tw = sum(w for _, w in avail.values())
    score = round(sum(s * w for s, w in avail.values()) / tw, 1) if tw else None
    if score is None:
        label, advice = "Data belum cukup", "Tunggu data tersedia."
    elif score >= 65:
        label, advice = "Risk-on", "Tren mendukung: boleh akumulasi bertahap pada setup BUY yang terkonfirmasi, tetap pakai stop loss."
    elif score >= 40:
        label, advice = "Netral / selektif", "Pilih aset terkuat saja, ukuran posisi lebih kecil, utamakan konfirmasi."
    else:
        label, advice = "Risk-off", "Prioritaskan menjaga modal: kurangi posisi baru, tunggu tren membaik."
    return {"score": score, "label": label, "advice": advice,
            "components": {k: {"score": None if v[0] is None else round(v[0], 1), "weight": v[1]} for k, v in parts.items()}}


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    from concurrent.futures import ThreadPoolExecutor

    from ..analysis import standard_ta
    from ..cache import cache

    hit = cache.get_json(f"dash:{data_router.settings.mode}")
    errors: list[str] = []

    def safe(name, fn):
        try:
            return fn()
        except (DataUnavailable, KeyError, ValueError, TypeError) as e:
            errors.append(f"{name}: {e}")
            return None

    def trend(market, sym):
        d = data_router.get_ohlcv(market, sym, "1d")
        r = standard_ta.analyze(d.df, "1d")
        return {"symbol": sym, "score": r.get("score"), "trend": r.get("trend"), "recommendation": r.get("recommendation"),
                "price": d.meta.last_price, "time": d.meta.last_price_time, "source": d.meta.source}

    if hit:
        base = hit
    else:
        jobs = {
            "btc": lambda: trend("crypto", "BTC"), "eth": lambda: trend("crypto", "ETH"),
            "ihsg": lambda: trend("idx", "IHSG"), "spx": lambda: trend("us", "SPX"),
            "fng": derivatives.fear_greed, "cmc": cmc.all_indices,
            "stable": defillama.stablecoins, "btc_deriv": lambda: derivatives.snapshot("BTC"),
            "global": coingecko.global_data,
        }
        if data_router.settings.is_demo:
            jobs = {k: v for k, v in jobs.items() if k in ("btc", "eth", "ihsg", "spx")}
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = {k: ex.submit(safe, k, fn) for k, fn in jobs.items()}
            res = {k: f.result() for k, f in futs.items()}
        cm = res.pop("cmc", None) or {}
        errors += cm.get("errors", [])
        res.update({k: cm.get(k) for k in ("cmc_fng", "altseason", "cmc100")})
        try:
            rows, _ = data_router.crypto_markets(100)
            unl = [] if data_router.settings.is_demo else unlocks.upcoming([r for r in rows if not r.get("is_stablecoin")][:80], 30, 12)
        except DataUnavailable as e:
            unl, _ = [], errors.append(f"unlocks: {e}")
        sc = (res.get("stable") or {}).get("change_7d_pct")
        alt = (res.get("altseason") or {}).get("value")
        crypto_reg = _regime({"Tren BTC (1D)": ((res.get("btc") or {}).get("score"), 40),
                              "Tren ETH (1D)": ((res.get("eth") or {}).get("score"), 20),
                              "Likuiditas stablecoin 7 hari": (recommend.lin(sc, -2, 2), 20),
                              "Altcoin Season Index": (alt, 20)})
        stock_reg = _regime({"Tren IHSG (1D)": ((res.get("ihsg") or {}).get("score"), 50),
                             "Tren S&P 500 (1D)": ((res.get("spx") or {}).get("score"), 50)})
        notes = []
        fng = res.get("fng") or res.get("cmc_fng")
        if fng and fng.get("value") is not None:
            v = fng["value"]
            if v <= 20:
                notes.append(f"Fear & Greed {v} (ketakutan ekstrem): secara historis sering dekat area akumulasi jangka panjang, "
                             "tetapi bukan sinyal beli sendiri; tunggu konfirmasi tren.")
            elif v >= 80:
                notes.append(f"Fear & Greed {v} (keserakahan ekstrem): rawan koreksi; pertimbangkan ambil sebagian untung.")
        dv = res.get("btc_deriv") or {}
        for sgn in dv.get("signals", []):
            notes.append(sgn["text"])
        if alt is not None:
            notes.append(f"Altcoin Season Index {alt}: {(res.get('altseason') or {}).get('label')}.")
        base = {"generated_at": iso(now_utc()), "is_demo": data_router.settings.is_demo, "trends": {k: res.get(k) for k in ("btc", "eth", "ihsg", "spx")},
                "regime": {"crypto": crypto_reg, "stocks": stock_reg, "notes": notes},
                "sentiment": {"fear_greed": res.get("fng"), "cmc_fear_greed": res.get("cmc_fng"), "altseason": res.get("altseason"),
                              "cmc100": res.get("cmc100"), "stablecoins": res.get("stable"), "global": res.get("global"),
                              "btc_derivatives": {k: dv.get(k) for k in ("funding_rate_pct", "open_interest_usd", "oi_change_24h_pct", "source")} if dv else None},
                "unlocks": unl, "errors": errors}
        cache.set_json(f"dash:{data_router.settings.mode}", base, 120)
    # Bagian pribadi (tidak di-cache): portofolio, alert, ringkasan
    cap = get_setting("CAPITAL")
    try:
        p = pf.compute(db, float(cap) if cap else None)
        port = {**p["totals"], "positions": [{k: x[k] for k in ("market", "symbol", "value", "unrealized_pct", "currency")} for x in p["positions"][:6]]}
    except Exception as e:  # noqa: BLE001
        port = {"error": str(e)}
    evs = db.scalars(select(AlertEvent).order_by(AlertEvent.id.desc()).limit(5)).all()
    unread = sum(1 for _ in db.scalars(select(AlertEvent.id).where(AlertEvent.read.is_(False))))
    daily_row = db.scalar(select(DailySummary).order_by(DailySummary.id.desc()))
    daily_p = daily_row.payload if daily_row else None
    wh = None
    if get_setting("ETHERSCAN_API_KEY"):
        s = whale.summary(db, 24)
        wh = {"net_flow_usd": s["net_flow_usd"], "stablecoin_net_to_exchange_usd": s["stablecoin_net_to_exchange_usd"],
              "top": s["accumulation_top10"][:5]}
    return {**base, "portfolio": port, "alerts": {"unread": unread, "latest": [{"message": e.message, "time": e.created_at.isoformat()} for e in evs]},
            "daily": {"generated_at": daily_p["generated_at"], "headline": daily_p["headline"], "buy": daily_p["buy"][:5],
                      "watch": daily_p["watch"][:5]} if daily_p else None,
            "whale": wh}
