"""CoinGecko API (free/demo plan). Data pasar & tokenomics dasar."""
from ..config import settings
from .base import DataUnavailable
from .http import get_json

BASE = "https://api.coingecko.com/api/v3"
SOURCE = "CoinGecko API"
STABLES = {"usdt", "usdc", "dai", "fdusd", "tusd", "usde", "usds", "pyusd", "usdd", "busd", "frax", "usd1", "susde", "rlusd"}


def _headers() -> dict:
    from ..security import get_setting

    key = get_setting("COINGECKO_API_KEY")
    return {"x-cg-demo-api-key": key} if key else {}


def markets(per_page: int = 100, page: int = 1) -> list[dict]:
    raw = get_json(
        f"{BASE}/coins/markets",
        SOURCE,
        params={
            "vs_currency": "usd",
            "order": "market_cap_desc",
            "per_page": per_page,
            "page": page,
            "price_change_percentage": "24h,7d,30d",
        },
        headers=_headers(),
    )
    if not isinstance(raw, list):
        raise DataUnavailable(f"{SOURCE}: format tidak dikenal", SOURCE)
    out = []
    for c in raw:
        out.append(
            {
                "id": c.get("id"),
                "symbol": (c.get("symbol") or "").upper(),
                "name": c.get("name"),
                "price": c.get("current_price"),
                "market_cap": c.get("market_cap"),
                "rank": c.get("market_cap_rank"),
                "fdv": c.get("fully_diluted_valuation"),
                "volume_24h": c.get("total_volume"),
                "circulating_supply": c.get("circulating_supply"),
                "total_supply": c.get("total_supply"),
                "max_supply": c.get("max_supply"),
                "ath": c.get("ath"),
                "ath_change_pct": c.get("ath_change_percentage"),
                "change_24h_pct": c.get("price_change_percentage_24h_in_currency", c.get("price_change_percentage_24h")),
                "change_7d_pct": c.get("price_change_percentage_7d_in_currency"),
                "change_30d_pct": c.get("price_change_percentage_30d_in_currency"),
                "last_updated": c.get("last_updated"),
                "is_stablecoin": (c.get("symbol") or "").lower() in STABLES,
            }
        )
    return out


def global_data() -> dict:
    raw = get_json(f"{BASE}/global", SOURCE, headers=_headers())
    d = raw.get("data") or {}
    try:
        return {
            "total_market_cap_usd": d["total_market_cap"]["usd"],
            "total_volume_usd": d["total_volume"]["usd"],
            "btc_dominance_pct": d["market_cap_percentage"]["btc"],
            "eth_dominance_pct": d["market_cap_percentage"].get("eth"),
            "market_cap_change_24h_pct": d.get("market_cap_change_percentage_24h_usd"),
            "updated_at": d.get("updated_at"),
        }
    except (KeyError, TypeError) as e:
        raise DataUnavailable(f"{SOURCE}: data global tidak lengkap", SOURCE) from e
