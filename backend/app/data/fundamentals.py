"""Fundamental: proyek kripto (CoinGecko) dan emiten saham AS (Finnhub).

Tim & investor proyek kripto TIDAK diambil otomatis (tidak ada sumber gratis yang terverifikasi);
pengguna mengisinya beserta tautan sumber di halaman Proyek.
"""
from __future__ import annotations

from ..cache import cache
from ..config import settings
from .base import DataUnavailable, iso, now_utc
from .coingecko import BASE as CG, _headers
from .http import get_json

# ---------------- Kripto ----------------


def coin_id(symbol: str) -> str | None:
    from . import router

    try:
        rows, _ = router.crypto_markets(250)
    except DataUnavailable:
        rows = []
    for r in rows:
        if r["symbol"] == symbol.upper():
            return r["id"]
    hit = cache.get_json(f"cg:search:{symbol.upper()}")
    if hit:
        return hit
    raw = get_json(f"{CG}/search", "CoinGecko API", params={"query": symbol}, headers=_headers())
    coins = [c for c in raw.get("coins", []) if (c.get("symbol") or "").upper() == symbol.upper()]
    cid = coins[0]["id"] if coins else None
    if cid:
        cache.set_json(f"cg:search:{symbol.upper()}", cid, 86400)
    return cid


def coin_detail(symbol: str) -> dict:
    cid = coin_id(symbol)
    if not cid:
        raise DataUnavailable(f"CoinGecko: {symbol} tidak ditemukan", "CoinGecko API")
    key = f"cg:coin:{cid}"
    hit = cache.get_json(key)
    if hit:
        return hit
    c = get_json(f"{CG}/coins/{cid}", "CoinGecko API", headers=_headers(), params={
        "localization": "false", "tickers": "false", "market_data": "true", "community_data": "true",
        "developer_data": "true", "sparkline": "false"})
    md, dev, links = c.get("market_data") or {}, c.get("developer_data") or {}, c.get("links") or {}
    usd = lambda d: (d or {}).get("usd")  # noqa: E731
    out = {
        "id": cid, "symbol": (c.get("symbol") or "").upper(), "name": c.get("name"),
        "categories": [x for x in (c.get("categories") or []) if x][:8],
        "description": ((c.get("description") or {}).get("en") or "").split("\r\n")[0][:900],
        "homepage": next((x for x in links.get("homepage") or [] if x), None),
        "github": [x for x in ((links.get("repos_url") or {}).get("github") or []) if x][:3],
        "genesis_date": c.get("genesis_date"), "hashing_algorithm": c.get("hashing_algorithm"),
        "market_cap": usd(md.get("market_cap")), "fdv": usd(md.get("fully_diluted_valuation")),
        "volume_24h": usd(md.get("total_volume")), "price": usd(md.get("current_price")),
        "circulating_supply": md.get("circulating_supply"), "total_supply": md.get("total_supply"),
        "max_supply": md.get("max_supply"), "ath_change_pct": usd(md.get("ath_change_percentage")),
        "change_30d_pct": md.get("price_change_percentage_30d"), "change_1y_pct": md.get("price_change_percentage_1y"),
        "rank": c.get("market_cap_rank"),
        "developer": {"stars": dev.get("stars"), "forks": dev.get("forks"), "commits_4w": dev.get("commit_count_4_weeks"),
                      "contributors": dev.get("pull_request_contributors"), "closed_issues": dev.get("closed_issues")},
        "watchlist_users": c.get("watchlist_portfolio_users"),
        "source": "CoinGecko API", "fetched_at": iso(now_utc()),
    }
    cache.set_json(key, out, 3600)
    return out


def categories() -> list[dict]:
    hit = cache.get_json("cg:cats")
    if hit:
        return hit
    raw = get_json(f"{CG}/coins/categories", "CoinGecko API", headers=_headers())
    rows = [{"id": c.get("id"), "name": c.get("name"), "market_cap": c.get("market_cap"),
             "market_cap_change_24h_pct": c.get("market_cap_change_24h"), "volume_24h": c.get("volume_24h")}
            for c in raw if c.get("market_cap")]
    cache.set_json("cg:cats", rows, 3600)
    return rows


# ---------------- Saham ----------------
def stock_fundamentals(market: str, symbol: str) -> dict:
    """Fundamental saham dari sumber resmi: Finnhub (saham AS, key gratis).
    Saham IDX belum punya sumber API gratis yang resmi; faktornya ditandai tidak tersedia."""
    from ..security import get_setting

    key = f"fund:{market}:{symbol.upper()}"
    hit = cache.get_json(key)
    if hit:
        return hit
    if market == "idx":
        raise DataUnavailable("Fundamental saham IDX belum punya sumber API gratis resmi (cek laporan keuangan di idx.co.id).", "—")
    fk = get_setting("FINNHUB_API_KEY")
    if not fk:
        raise DataUnavailable("Isi Finnhub API key (gratis) di Pengaturan untuk fundamental saham AS.", "Finnhub")
    m = get_json("https://finnhub.io/api/v1/stock/metric", "Finnhub", params={"symbol": symbol.upper(), "metric": "all", "token": fk})
    mm = m.get("metric") or {}
    if not mm:
        raise DataUnavailable(f"Finnhub: tidak ada data fundamental untuk {symbol.upper()}", "Finnhub")
    out = {"symbol": symbol.upper(), "source": "Finnhub", "fetched_at": iso(now_utc()), "currency": "USD",
           "pe": mm.get("peTTM"), "pb": mm.get("pbAnnual"), "roe_pct": mm.get("roeTTM"), "roa_pct": mm.get("roaTTM"),
           "profit_margin_pct": mm.get("netProfitMarginTTM"), "operating_margin_pct": mm.get("operatingMarginTTM"),
           "revenue_growth_pct": mm.get("revenueGrowthTTMYoy"), "earnings_growth_pct": mm.get("epsGrowthTTMYoy"),
           "debt_to_equity": mm.get("totalDebt/totalEquityAnnual"), "current_ratio": mm.get("currentRatioAnnual"),
           "dividend_yield_pct": mm.get("dividendYieldIndicatedAnnual"), "beta": mm.get("beta"),
           "free_cashflow": (mm.get("freeCashFlowTTM") or mm.get("fcfPerShareTTM")),
           "market_cap": (mm.get("marketCapitalization") or 0) * 1e6 or None}
    cache.set_json(key, out, 6 * 3600)
    return out


def demo_stock_fundamentals(symbol: str) -> dict:
    import hashlib

    h = int(hashlib.sha256(symbol.encode()).hexdigest()[:6], 16)
    r = lambda a, b, k: a + (b - a) * (((h >> k) & 255) / 255)  # noqa: E731
    return {"symbol": symbol, "source": "DEMO", "is_demo": True, "pe": r(5, 40, 0), "pb": r(0.6, 6, 3), "roe_pct": r(-5, 30, 5),
            "profit_margin_pct": r(-5, 30, 7), "revenue_growth_pct": r(-15, 35, 9), "earnings_growth_pct": r(-30, 40, 11),
            "debt_to_equity": r(0.1, 2.5, 13), "current_ratio": r(0.6, 3, 2), "dividend_yield_pct": r(0, 7, 4),
            "free_cashflow": r(-1, 1, 6) * 1e9, "beta": r(0.5, 1.8, 8), "fetched_at": iso(now_utc())}


MANUAL_FIELDS = ("pe", "pb", "roe_pct", "roa_pct", "profit_margin_pct", "operating_margin_pct", "revenue_growth_pct",
                 "earnings_growth_pct", "debt_to_equity", "current_ratio", "dividend_yield_pct", "free_cashflow")


def manual(market: str, symbol: str) -> dict | None:
    from sqlalchemy import select

    from ..db import SessionLocal
    from ..models import StockFundamentalManual

    with SessionLocal() as db:
        r = db.scalar(select(StockFundamentalManual).where(StockFundamentalManual.market == market,
                                                           StockFundamentalManual.symbol == symbol.upper()))
        if not r:
            return None
        return {"symbol": r.symbol, "source": f"Diisi pengguna dari laporan keuangan ({r.period})", "source_url": r.source_url,
                "period": r.period, "fetched_at": r.updated_at.isoformat(), "manual": True,
                **{k: r.values.get(k) for k in MANUAL_FIELDS}}


def get_stock_fundamentals(market: str, symbol: str) -> dict:
    if settings.is_demo:
        return demo_stock_fundamentals(symbol.upper())
    m = manual(market, symbol)
    if m:
        return m
    return stock_fundamentals(market, symbol)
