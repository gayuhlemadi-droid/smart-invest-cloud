"""DefiLlama (publik, tanpa key): TVL protokol, pendapatan/fee, stablecoin, dan narasi per kategori."""
from __future__ import annotations

from collections import defaultdict

from ..cache import cache
from .base import DataUnavailable, iso, now_utc
from .http import get_json

API = "https://api.llama.fi"
STABLE = "https://stablecoins.llama.fi"
SRC = "DefiLlama"


def protocols() -> list[dict]:
    hit = cache.get_json("llama:protocols")
    if hit:
        return hit
    raw = get_json(f"{API}/protocols", SRC)
    if not isinstance(raw, list):
        raise DataUnavailable(f"{SRC}: format tidak dikenal", SRC)
    slim = [{
        "name": p.get("name"), "slug": p.get("slug"), "symbol": (p.get("symbol") or "").upper(),
        "category": p.get("category"), "chains": (p.get("chains") or [])[:8], "tvl": p.get("tvl"),
        "change_1d": p.get("change_1d"), "change_7d": p.get("change_7d"), "mcap": p.get("mcap"),
        "gecko_id": p.get("gecko_id"), "url": p.get("url"),
    } for p in raw if p.get("tvl")]
    cache.set_json("llama:protocols", slim, 3600)
    return slim


def protocol_for(symbol: str, gecko_id: str | None = None) -> dict | None:
    s = symbol.upper()
    cands = [p for p in protocols() if (gecko_id and p.get("gecko_id") == gecko_id) or p["symbol"] == s]
    return max(cands, key=lambda p: p.get("tvl") or 0) if cands else None


def fees(slug: str) -> dict | None:
    key = f"llama:fees:{slug}"
    hit = cache.get_json(key)
    if hit is not None:
        return hit or None
    out = {}
    for dtype in ("dailyFees", "dailyRevenue"):
        try:
            raw = get_json(f"{API}/summary/fees/{slug}", SRC, params={"dataType": dtype, "excludeTotalDataChart": "true",
                                                                       "excludeTotalDataChartBreakdown": "true"})
            out[dtype] = {"24h": raw.get("total24h"), "7d": raw.get("total7d"), "30d": raw.get("total30d"),
                          "change_1d": raw.get("change_1d")}
        except DataUnavailable:
            continue
    cache.set_json(key, out, 3600)
    return out or None


def narratives() -> list[dict]:
    """TVL & perubahan 7 hari per kategori — ukuran adopsi nyata, dibandingkan dengan narasi harga."""
    hit = cache.get_json("llama:narr")
    if hit:
        return hit
    agg: dict[str, dict] = defaultdict(lambda: {"tvl": 0.0, "tvl_7d_ago": 0.0, "protocols": 0})
    for p in protocols():
        cat, tvl, ch = p.get("category") or "Lainnya", p.get("tvl") or 0, p.get("change_7d")
        a = agg[cat]
        a["tvl"] += tvl
        a["tvl_7d_ago"] += tvl / (1 + ch / 100) if ch not in (None, -100) else tvl
        a["protocols"] += 1
    rows = [{"category": k, "tvl": v["tvl"], "tvl_change_7d_pct": (v["tvl"] / v["tvl_7d_ago"] - 1) * 100 if v["tvl_7d_ago"] else None,
             "protocols": v["protocols"]} for k, v in agg.items() if v["tvl"] > 5e7]
    rows.sort(key=lambda r: -r["tvl"])
    cache.set_json("llama:narr", rows, 3600)
    return rows


def stablecoins() -> dict:
    hit = cache.get_json("llama:stable")
    if hit:
        return hit
    raw = get_json(f"{STABLE}/stablecoins", SRC, params={"includePrices": "false"})
    assets = raw.get("peggedAssets") or []

    def tot(field):
        return sum(((a.get(field) or {}).get("peggedUSD") or 0) for a in assets)

    now, d1, d7, m1 = tot("circulating"), tot("circulatingPrevDay"), tot("circulatingPrevWeek"), tot("circulatingPrevMonth")
    out = {"total_usd": now, "change_1d_pct": (now / d1 - 1) * 100 if d1 else None,
           "change_7d_pct": (now / d7 - 1) * 100 if d7 else None, "change_30d_pct": (now / m1 - 1) * 100 if m1 else None,
           "top": [{"symbol": a.get("symbol"), "usd": (a.get("circulating") or {}).get("peggedUSD")} for a in
                   sorted(assets, key=lambda a: -((a.get("circulating") or {}).get("peggedUSD") or 0))[:6]],
           "source": SRC, "data_type": "delayed", "fetched_at": iso(now_utc())}
    cache.set_json("llama:stable", out, 3600)
    return out
