"""SMART INVESTMENT & TRADING INTELLIGENCE — API backend (FastAPI)."""
from __future__ import annotations

import logging
import os
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import security as sec
from .analysis import kalimasada, risk, screener, service
from .analysis.backtest import Costs
from .cache import cache
from .config import settings
from .data import binance, coingecko, demo, router, universe, yahoo
from .data.base import TIMEFRAMES, DataUnavailable, iso, now_utc
from .db import get_db, init_db
from .models import BacktestRun, SignalRecord
from .strategy_store import ENGINES, as_dict, get_config, history, update_config

from contextlib import asynccontextmanager

for _n in ("httpx", "httpcore"):  # cegah token/API key di URL tercatat di log
    logging.getLogger(_n).setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    from .db import SessionLocal

    with SessionLocal() as db:
        sec.announce_setup_code(db)
    yield


_docs = os.getenv("ENABLE_DOCS", "false").lower() == "true"
app = FastAPI(title="Smart Investment & Trading Intelligence API", version="1.0.0", lifespan=lifespan,
              docs_url="/api/docs" if _docs else None, redoc_url=None, openapi_url="/api/openapi.json" if _docs else None)
_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
if _origins:
    app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

_hits: dict[str, deque] = defaultdict(deque)
PUBLIC = {"/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/setup"}
SAFE = {"GET", "HEAD", "OPTIONS"}


def _resolve_user(tok: str | None):
    from .db import SessionLocal

    with SessionLocal() as db:
        u = sec.session_user(db, tok)
        return {"id": u.id, "email": u.email, "role": u.role} if u else None


@app.middleware("http")
async def guard(request: Request, call_next):
    """Satu gerbang untuk semua /api: batas laju, login, CSRF, hak akses, header keamanan."""
    from fastapi.concurrency import run_in_threadpool

    from .api.auth import client_ip

    ip = client_ip(request)
    q, now = _hits[ip], time.time()
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= settings.rate_limit_per_minute:
        return JSONResponse({"detail": "Terlalu banyak permintaan. Coba lagi sebentar."}, status_code=429)
    q.append(now)
    path = request.url.path
    if path.startswith("/api/"):
        if request.method not in SAFE and request.headers.get(sec.CSRF_HEADER) != sec.CSRF_VALUE:
            return JSONResponse({"detail": "Permintaan ditolak (CSRF)."}, status_code=403)
        if path not in PUBLIC:
            user = await run_in_threadpool(_resolve_user, request.cookies.get(sec.SESSION_COOKIE))
            if not user:
                return JSONResponse({"detail": "Silakan login."}, status_code=401)
            if user["role"] == "viewer" and request.method not in SAFE and path not in ("/api/auth/logout", "/api/auth/password"):
                return JSONResponse({"detail": "Akun viewer hanya bisa melihat."}, status_code=403)
            request.state.user = user
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


@app.exception_handler(DataUnavailable)
async def data_unavailable(_: Request, e: DataUnavailable):
    return JSONResponse({"detail": str(e), "source": e.source, "data_available": False}, status_code=503)


def require_admin(request: Request) -> str:
    u = getattr(request.state, "user", None)
    if not u or u["role"] != "admin":
        raise HTTPException(403, "Hanya admin yang boleh mengubah strategi.")
    return u["email"]


def _tf(tf: str) -> str:
    if tf not in TIMEFRAMES:
        raise HTTPException(400, f"Timeframe harus salah satu dari {list(TIMEFRAMES)}")
    return tf


def _market(m: str) -> str:
    m = m.lower()
    if m not in ("idx", "us", "crypto"):
        raise HTTPException(400, "market harus idx, us, atau crypto")
    return m


from .api import auth as auth_api  # noqa: E402
from .api import intel as intel_api  # noqa: E402

app.include_router(auth_api.router)
app.include_router(intel_api.router)


# ---------- Status ----------
@app.get("/api/health")
def health():
    return {"ok": True, "data_mode": settings.mode, "cache": cache.kind, "time": iso(now_utc())}


@app.get("/api/modules")
def modules():
    g = sec.get_setting

    def st(ok: bool, need: str):
        return {"active": ok, "requires": need}

    return {
        "data_mode": settings.mode,
        "modules": {
            "market_data_crypto": st(True, "Binance & CoinGecko (publik)"),
            "market_data_stocks": st(True, "Yahoo Finance (tidak resmi, delayed)"),
            "ai_recommendation": st(True, "Berbasis aturan, bobot dapat diatur"),
            "derivatives": st(True, "Binance/Bybit/OKX Futures, Fear & Greed, DefiLlama (publik)"),
            "fundamental_stocks": st(True, "Saham AS: Finnhub (key gratis); IDX: isian dari laporan keuangan"),
            "whale_onchain": st(bool(g("ETHERSCAN_API_KEY")), "Isi Etherscan API key (gratis) di Pengaturan"),
            "alerts": st(bool(g("TELEGRAM_BOT_TOKEN") and g("TELEGRAM_CHAT_ID")), "Hubungkan bot Telegram di Pengaturan"),
            "foreign_flow_idx": st(False, "Butuh vendor data BEI berlisensi (belum ada sumber gratis andal)"),
        },
    }


# ---------- Market ----------
@app.get("/api/market/overview")
def overview():
    key = f"overview:{settings.mode}"
    hit = cache.get_json(key)
    if hit:
        return hit
    items: list[dict] = []
    if settings.is_demo:
        for mkt, sym in (("idx", "IHSG"), ("us", "SPX"), ("us", "NASDAQ"), ("crypto", "BTC"), ("crypto", "ETH")):
            d = demo.ohlcv(mkt, sym, "1d")
            c = d.df["close"]
            items.append({"symbol": sym, "price": float(c.iloc[-1]), "change_pct": float((c.iloc[-1] / c.iloc[-2] - 1) * 100),
                          "time": d.meta.last_price_time, "source": "DEMO", "data_type": "demo", "is_demo": True})
        glob = {"total_market_cap_usd": None, "btc_dominance_pct": None, "source": "DEMO", "is_demo": True,
                "error": "Tidak tersedia di mode DEMO"}
    else:
        def idx_q(pair):
            mkt, sym = pair
            try:
                return {**yahoo.quote_summary(mkt, sym), "source": yahoo.SOURCE, "data_type": "delayed"}
            except DataUnavailable as e:
                return {"symbol": sym, "error": str(e), "source": yahoo.SOURCE}

        with ThreadPoolExecutor(4) as ex:
            items = list(ex.map(idx_q, [("idx", "IHSG"), ("us", "SPX"), ("us", "NASDAQ"), ("us", "DJI")]))
        try:
            for t in binance.ticker_24h(["BTC", "ETH"]):
                items.append({**t, "source": binance.SOURCE, "data_type": "realtime"})
        except DataUnavailable as e:
            items += [{"symbol": s, "error": str(e), "source": binance.SOURCE} for s in ("BTC", "ETH")]
        try:
            glob = {**coingecko.global_data(), "source": coingecko.SOURCE, "data_type": "delayed"}
        except DataUnavailable as e:
            glob = {"error": str(e), "source": coingecko.SOURCE}
    out = {"items": items, "crypto_global": glob, "fetched_at": iso(now_utc()), "is_demo": settings.is_demo}
    cache.set_json(key, out, 60)
    return out


@app.get("/api/search")
def search(q: str = Query(min_length=1, max_length=30)):
    return universe.search(q)


@app.get("/api/ohlcv/{market}/{symbol}")
def ohlcv(market: str, symbol: str, tf: str = "1d"):
    d = router.get_ohlcv(_market(market), symbol, _tf(tf))
    rows = d.df.tail(500)
    return {"meta": d.meta.to_dict(),
            "candles": [{"time": int(t.timestamp()), **{k: float(v) for k, v in r.items()}} for t, r in rows.iterrows()]}


# ---------- Analisis ----------
@app.get("/api/analyze/{market}/{symbol}")
def analyze(market: str, symbol: str, tf: str = "1d", db: Session = Depends(get_db)):
    kcfg = as_dict(get_config(db, "kalimasada"))
    scfg = as_dict(get_config(db, "standard"))
    res = service.analyze_asset(_market(market), symbol, _tf(tf), kcfg, scfg["params"])
    for eng in ("standard", "kalimasada"):
        r = res[eng]
        db.add(SignalRecord(market=market, symbol=symbol.upper(), timeframe=tf, engine=eng,
                            recommendation=r.get("recommendation", ""), score=r.get("score") or 0,
                            config_version=kcfg["version"] if eng == "kalimasada" else scfg["version"],
                            payload={k: r.get(k) for k in ("reasons", "risks", "levels")}, data_meta=res["data"]))
    db.commit()
    return res


class BacktestIn(BaseModel):
    timeframes: list[str] = Field(default_factory=lambda: ["1h", "4h", "1d"])
    fee_buy_pct: float | None = None
    fee_sell_pct: float | None = None
    slippage_pct: float | None = None
    oos_fraction: float = Field(0.3, ge=0.1, le=0.5)


@app.post("/api/backtest/{market}/{symbol}")
def run_backtest(market: str, symbol: str, body: BacktestIn, db: Session = Depends(get_db)):
    market = _market(market)
    tfs = [_tf(t) for t in body.timeframes][:5]
    base = service.default_costs(market)
    costs = Costs(body.fee_buy_pct if body.fee_buy_pct is not None else base.fee_buy_pct,
                  body.fee_sell_pct if body.fee_sell_pct is not None else base.fee_sell_pct,
                  body.slippage_pct if body.slippage_pct is not None else base.slippage_pct)
    kcfg = as_dict(get_config(db, "kalimasada"))
    scfg = as_dict(get_config(db, "standard"))
    res = service.backtest_asset(market, symbol, tfs, kcfg, costs, body.oos_fraction, scfg["params"])
    for tf, r in res["results"].items():
        for eng in ("standard", "kalimasada"):
            if isinstance(r.get(eng), dict) and "all_net" in r[eng]:
                db.add(BacktestRun(market=market, symbol=symbol.upper(), timeframe=tf, engine=eng,
                                   config_version=kcfg["version"] if eng == "kalimasada" else scfg["version"],
                                   settings={"costs": costs.__dict__, "oos_fraction": body.oos_fraction},
                                   metrics={k: r[eng][k] for k in ("all_net", "all_gross", "in_sample_net", "out_of_sample_net")},
                                   data_meta=r["data"]))
    db.commit()
    return res


@app.get("/api/screener/{market}")
def run_screener(market: str, limit: int = Query(40, ge=5, le=100)):
    return screener.run(_market(market), limit)


# ---------- Strategi ----------
@app.get("/api/strategy/{engine}")
def get_strategy(engine: str, db: Session = Depends(get_db)):
    if engine not in ENGINES:
        raise HTTPException(404, "Engine tidak dikenal")
    return as_dict(get_config(db, engine))


@app.get("/api/strategy/kalimasada/facts")
def kalimasada_facts():
    return {"facts": kalimasada.FACTS_DOC, "operators": sorted(kalimasada.OPS),
            "stop_loss_methods": ["ema_slow", "ema_fast", "lowest_low", "percent"],
            "take_profit_methods": ["r_multiple", "percent"], "entry_zone_methods": ["ema_band", "close"]}


class StrategyUpdate(BaseModel):
    params: dict | None = None
    rules: dict | None = None
    note: str = Field(min_length=3, max_length=500, description="Alasan perubahan (wajib, untuk riwayat)")


@app.put("/api/strategy/{engine}")
def put_strategy(engine: str, body: StrategyUpdate, db: Session = Depends(get_db), actor: str = Depends(require_admin)):
    if engine in ("rec_crypto", "rec_stock") and body.params:
        if any(not isinstance(v, (int, float)) or v < 0 or v > 100 for v in body.params.values()):
            raise HTTPException(422, "Bobot harus angka 0–100.")
    if engine not in ENGINES:
        raise HTTPException(404, "Engine tidak dikenal")
    if engine == "kalimasada" and body.rules is not None:
        errs = kalimasada.validate_rules(body.rules)
        if errs:
            raise HTTPException(422, {"errors": errs})
    return as_dict(update_config(db, engine, body.params, body.rules, body.note, actor))


@app.get("/api/strategy/{engine}/history")
def strategy_history(engine: str, db: Session = Depends(get_db)):
    return history(db, engine)


# ---------- Risiko ----------
@app.post("/api/risk/position")
def position(body: risk.PositionInput):
    return risk.position_size(body)
