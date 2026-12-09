"""CoinMarketCap Keyless Public API (resmi, tanpa key): Fear & Greed, Altcoin Season Index, CMC100."""
from __future__ import annotations

from ..cache import cache
from .base import DataUnavailable, iso, now_utc
from .http import get_json

BASE = "https://pro-api.coinmarketcap.com/public-api"
SRC = "CoinMarketCap (keyless public API)"


def _get(path: str, key: str, ttl: int, params: dict | None = None) -> dict:
    """Pakai API key Basic (gratis) bila diisi di Pengaturan; jika tidak, jalur keyless.
    Saat kena batas (429), jeda 10 menit agar tidak membebani server CoinMarketCap."""
    from ..security import get_setting

    hit = cache.get_json(key)
    if hit:
        return hit
    if cache.get_json("cmc:cooldown"):
        raise DataUnavailable(f"{SRC}: sedang jeda setelah batas permintaan tercapai; dicoba lagi dalam ≤10 menit.", SRC)
    api_key = get_setting("COINMARKETCAP_API_KEY")
    url = f"https://pro-api.coinmarketcap.com{path}" if api_key else f"{BASE}{path}"
    try:
        raw = get_json(url, SRC, params=params, headers={"X-CMC_PRO_API_KEY": api_key} if api_key else None)
    except DataUnavailable as e:
        if "429" in str(e):
            cache.set_json("cmc:cooldown", 1, 600)
        raise
    st = raw.get("status") or {}
    if str(st.get("error_code", "0")) not in ("0", "", "None"):
        raise DataUnavailable(f"{SRC}: {st.get('error_message') or st.get('error_code')}", SRC)
    data = raw.get("data")
    if not data:
        raise DataUnavailable(f"{SRC}: data kosong", SRC)
    cache.set_json(key, data, ttl)
    return data


def fear_greed() -> dict:
    d = _get("/v3/fear-and-greed/latest", "cmc:fng", 1800)
    return {"value": d.get("value"), "label": d.get("value_classification"), "time": d.get("update_time"), "source": SRC}


def altcoin_season() -> dict:
    d = _get("/v1/altcoin-season-index/latest", "cmc:alt", 1800)
    v = d.get("altcoin_index")
    label = None if v is None else ("Altcoin season" if v >= 75 else "Bitcoin season" if v <= 25 else "Netral (campuran)")
    return {"value": v, "label": label, "altcoin_marketcap": d.get("altcoin_marketcap"), "yearly_high": d.get("yearly_high"),
            "yearly_low": d.get("yearly_low"), "time": d.get("snapshot_time"), "source": SRC,
            "note": "≥75 = mayoritas altcoin top mengungguli BTC (90 hari); ≤25 = BTC lebih unggul."}


def cmc100() -> dict:
    d = _get("/v3/index/cmc100-latest", "cmc:100", 1800)
    return {"value": d.get("value"), "change_24h_pct": d.get("value_24h_percentage_change"), "time": d.get("last_update"),
            "top": [{"symbol": c.get("symbol"), "weight": c.get("weight")} for c in (d.get("constituents") or [])[:10]],
            "source": SRC, "fetched_at": iso(now_utc())}


def all_indices() -> dict:
    """Ambil ketiga indeks berurutan (bukan bersamaan) agar tidak memicu batas permintaan."""
    out, errors = {}, []
    for k, fn in (("cmc_fng", fear_greed), ("altseason", altcoin_season), ("cmc100", cmc100)):
        try:
            out[k] = fn()
        except DataUnavailable as e:
            out[k] = None
            errors.append(f"{k}: {e}")
            if "jeda" in str(e) or "429" in str(e):
                break
    out["errors"] = errors
    return out
