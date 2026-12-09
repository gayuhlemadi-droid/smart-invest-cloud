"""Jadwal token unlock dari dataset emisi terbuka DefiLlama (defillama-datasets.llama.fi, tanpa key).

Nilai USD = jumlah token × harga saat ini (estimasi). Unlock bukan berarti token pasti dijual.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from ..cache import cache
from .base import DataUnavailable, iso, now_utc
from .http import get_json

DS = "https://defillama-datasets.llama.fi"
SRC = "DefiLlama emissions dataset"


def emission_slugs() -> set[str]:
    hit = cache.get_json("unl:list")
    if hit:
        return set(hit)
    raw = get_json(f"{DS}/emissionsProtocolsList", SRC)
    cache.set_json("unl:list", raw, 12 * 3600)
    return set(raw)


def resolve(symbol: str, gecko_id: str | None = None, name: str | None = None) -> str | None:
    slugs = emission_slugs()
    cands = []
    if gecko_id:
        cands.append(gecko_id)
    if name:
        cands += [name.lower().replace(" ", "-"), name.lower().replace(" ", "")]
    try:
        from .defillama import protocols

        for p in protocols():
            if p["symbol"] == symbol.upper() or (gecko_id and p.get("gecko_id") == gecko_id):
                cands.append(p["slug"])
                cands.append(p["slug"].split("-")[0])
    except DataUnavailable:
        pass
    cands.append(symbol.lower())
    return next((c for c in cands if c in slugs), None)


def schedule(slug: str) -> dict:
    key = f"unl:{slug}"
    hit = cache.get_json(key)
    if hit:
        return hit
    raw = get_json(f"{DS}/emissions/{slug}", SRC)
    md = raw.get("metadata") or {}
    sm = raw.get("supplyMetrics") or {}
    supply = sm.get("maxSupply") or sm.get("adjustedSupply")
    now = time.time()
    events = []
    for e in md.get("unlockEvents") or []:
        ts = e.get("timestamp") or 0
        if ts < now - 86400:
            continue
        cliff = sum(a.get("amount") or 0 for a in e.get("cliffAllocations") or [])
        lin = e.get("linearAllocations") or []
        recips = [a.get("recipient") or a.get("category") for a in (e.get("cliffAllocations") or []) + lin]
        events.append({"time": int(ts), "date": iso(datetime.fromtimestamp(ts, timezone.utc)),
                       "cliff_tokens": cliff, "linear_changes": len(lin), "recipients": [r for r in recips if r][:5],
                       "pct_of_supply": cliff / supply * 100 if supply and cliff else None})
    events.sort(key=lambda e: e["time"])
    tok = raw.get("documentedData", {}).get("tokenAllocation", {})
    out = {"slug": slug, "name": raw.get("name"), "gecko_id": raw.get("gecko_id"), "max_supply": supply,
           "upcoming": events[:12], "allocation_current_pct": tok.get("current"), "allocation_final_pct": tok.get("final"),
           "notes": (md.get("notes") or [])[:3], "source": SRC, "source_url": f"https://defillama.com/unlocks/{slug}",
           "fetched_at": iso(now_utc())}
    cache.set_json(key, out, 12 * 3600)
    return out


def for_symbol(symbol: str, gecko_id: str | None = None, name: str | None = None, price: float | None = None,
               circulating: float | None = None) -> dict | None:
    slug = resolve(symbol, gecko_id, name)
    if not slug:
        return None
    s = schedule(slug)
    for e in s["upcoming"]:
        e["usd_estimate"] = e["cliff_tokens"] * price if price and e["cliff_tokens"] else None
        e["pct_of_circulating"] = e["cliff_tokens"] / circulating * 100 if circulating and e["cliff_tokens"] else None
    nxt = next((e for e in s["upcoming"] if e["cliff_tokens"]), None)
    days = (nxt["time"] - time.time()) / 86400 if nxt else None
    s["next"] = nxt
    s["days_until_next"] = round(days, 1) if days is not None else None
    s["risk"] = None
    if nxt and days is not None and days <= 30 and (nxt.get("pct_of_circulating") or 0) >= 1:
        s["risk"] = (f"Unlock {nxt['pct_of_circulating']:.1f}% suplai beredar dalam {days:.0f} hari "
                     f"({', '.join(nxt['recipients'][:3])}); potensi tekanan jual.")
    return s


def upcoming(markets: list[dict], days: int = 30, limit: int = 15) -> list[dict]:
    """Unlock terdekat untuk aset-aset dengan market cap terbesar (hasil di-cache 1 jam)."""
    ck = f"unl:upcoming:v2:{days}:{len(markets)}"
    hit = cache.get_json(ck)
    if hit is not None:
        return hit
    def is_stable(m) -> bool:
        sym, name = (m.get("symbol") or "").upper(), (m.get("name") or "").lower()
        return bool(m.get("is_stablecoin") or "USD" in sym or "dollar" in name or (m.get("price") and 0.97 <= m["price"] <= 1.03 and "usd" in name))

    def one(m):
        if is_stable(m):
            return None
        try:
            s = for_symbol(m["symbol"], m.get("id"), m.get("name"), m.get("price"), m.get("circulating_supply"))
        except DataUnavailable:
            return None
        if not s or not s.get("next") or s["days_until_next"] is None or s["days_until_next"] > days:
            return None
        n = s["next"]
        if (n.get("pct_of_circulating") or 0) < 0.1 and (n.get("usd_estimate") or 0) < 1_000_000:
            return None  # terlalu kecil untuk berdampak
        return {"symbol": m["symbol"], "name": m.get("name"), "date": n["date"], "days": s["days_until_next"],
                "tokens": n["cliff_tokens"], "usd": n.get("usd_estimate"), "pct_circulating": n.get("pct_of_circulating"),
                "recipients": n["recipients"], "source_url": s["source_url"]}

    with ThreadPoolExecutor(max_workers=6) as ex:
        rows = [r for r in ex.map(one, markets) if r]
    rows.sort(key=lambda r: r["days"])
    cache.set_json(ck, rows[:limit], 3600)
    return rows[:limit]
