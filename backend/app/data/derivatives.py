"""Derivatif kripto & sentimen dari sumber publik tanpa key.

- Binance USDⓈ-M Futures → Bybit → OKX → CoinGecko Derivatives (agregat): funding rate, open interest, rasio long/short.
  Di Indonesia situs bursa luar negeri diblokir ISP; aplikasi TIDAK memakai VPN/proxy untuk mengakalinya,
  melainkan beralih ke agregator CoinGecko yang dapat diakses.
- alternative.me: Crypto Fear & Greed Index.
Data likuidasi per-order tidak tersedia lewat REST publik Binance, jadi zona likuidasi tidak ditampilkan.
"""
from __future__ import annotations

import os

from ..cache import cache
from .base import DataUnavailable, iso, now_utc
from .binance import pair
from .http import get_json

FAPI = os.getenv("BINANCE_FUTURES_URL", "https://fapi.binance.com").rstrip("/")
SRC = "Binance Futures API"


def _f(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def snapshot(symbol: str) -> dict:
    """Coba Binance Futures, lalu Bybit, lalu OKX (semua API publik tanpa key). Sumber yang dipakai selalu dicantumkan."""
    p = pair(symbol)
    key = f"deriv:{p}"
    hit = cache.get_json(key)
    if hit:
        return hit
    errors = []
    for fn in (_binance, _bybit, _okx, _coingecko):
        name = fn.__name__.strip("_")
        if cache.get_json(f"deriv:down:{name}"):
            errors.append(f"{name}: tidak dapat diakses (dicek ulang tiap jam)")
            continue
        try:
            out = fn(symbol)
            break
        except (DataUnavailable, KeyError, IndexError, TypeError, ValueError) as e:
            msg = str(e) if isinstance(e, DataUnavailable) else f"{name}: format tidak dikenal"
            errors.append(msg)
            if "koneksi gagal" in msg or "(451)" in msg:
                cache.set_json(f"deriv:down:{name}", 1, 3600)  # jangan coba ulang tiap permintaan
    else:
        raise DataUnavailable("Data derivatif tidak tersedia: " + " | ".join(errors), SRC)
    out["signals"] = interpret(out)
    if errors:
        out["fallback_note"] = "Sumber utama gagal: " + " | ".join(errors)
    cache.set_json(key, out, 120)
    return out


def _binance(symbol: str) -> dict:
    p = pair(symbol)
    prem = get_json(f"{FAPI}/fapi/v1/premiumIndex", SRC, params={"symbol": p})
    oi_hist = get_json(f"{FAPI}/futures/data/openInterestHist", SRC, params={"symbol": p, "period": "1h", "limit": 48})
    ls = get_json(f"{FAPI}/futures/data/globalLongShortAccountRatio", SRC, params={"symbol": p, "period": "1h", "limit": 24})
    taker = get_json(f"{FAPI}/futures/data/takerlongshortRatio", SRC, params={"symbol": p, "period": "1h", "limit": 24})
    t24 = get_json(f"{FAPI}/fapi/v1/ticker/24hr", SRC, params={"symbol": p})
    if not isinstance(oi_hist, list) or not oi_hist:
        raise DataUnavailable(f"{SRC}: tidak ada kontrak futures untuk {p}", SRC)
    oi_now = _f(oi_hist[-1].get("sumOpenInterestValue"))
    oi_24 = _f(oi_hist[-25].get("sumOpenInterestValue")) if len(oi_hist) >= 25 else _f(oi_hist[0].get("sumOpenInterestValue"))
    funding = _f(prem.get("lastFundingRate"))
    out = {
        "symbol": symbol.upper(), "pair": p, "source": SRC, "data_type": "realtime", "fetched_at": iso(now_utc()),
        "mark_price": _f(prem.get("markPrice")),
        "funding_rate_pct": funding * 100 if funding is not None else None,
        "next_funding_time": prem.get("nextFundingTime"),
        "open_interest_usd": oi_now,
        "oi_change_24h_pct": (oi_now / oi_24 - 1) * 100 if oi_now and oi_24 else None,
        "price_change_24h_pct": _f(t24.get("priceChangePercent")),
        "futures_volume_24h_usd": _f(t24.get("quoteVolume")),
        "long_short_ratio": _f(ls[-1].get("longShortRatio")) if ls else None,
        "long_pct": _f(ls[-1].get("longAccount")) * 100 if ls and _f(ls[-1].get("longAccount")) is not None else None,
        "taker_buy_sell_ratio": _f(taker[-1].get("buySellRatio")) if taker else None,
        "oi_history": [{"time": int(x["timestamp"]) // 1000, "value": _f(x["sumOpenInterestValue"])} for x in oi_hist],
    }
    return out


BYBIT = "https://api.bybit.com"
OKX = "https://www.okx.com"


def _bybit(symbol: str) -> dict:
    p, src = pair(symbol), "Bybit API (publik)"
    t = get_json(f"{BYBIT}/v5/market/tickers", src, params={"category": "linear", "symbol": p})
    lst = (t.get("result") or {}).get("list") or []
    if not lst:
        raise DataUnavailable(f"{src}: tidak ada kontrak {p}", src)
    x = lst[0]
    oi = get_json(f"{BYBIT}/v5/market/open-interest", src, params={"category": "linear", "symbol": p, "intervalTime": "1h", "limit": 48})
    hist = list(reversed((oi.get("result") or {}).get("list") or []))
    ls = get_json(f"{BYBIT}/v5/market/account-ratio", src, params={"category": "linear", "symbol": p, "period": "1h", "limit": 1})
    lr = ((ls.get("result") or {}).get("list") or [{}])[0]
    buy, sell = _f(lr.get("buyRatio")), _f(lr.get("sellRatio"))
    o_now = _f(hist[-1]["openInterest"]) if hist else None
    o_24 = _f(hist[-25]["openInterest"]) if len(hist) >= 25 else (_f(hist[0]["openInterest"]) if hist else None)
    fr, pc = _f(x.get("fundingRate")), _f(x.get("price24hPcnt"))
    return {
        "symbol": symbol.upper(), "pair": p, "source": src, "data_type": "realtime", "fetched_at": iso(now_utc()),
        "mark_price": _f(x.get("markPrice")), "funding_rate_pct": fr * 100 if fr is not None else None,
        "next_funding_time": x.get("nextFundingTime"), "open_interest_usd": _f(x.get("openInterestValue")),
        "oi_change_24h_pct": (o_now / o_24 - 1) * 100 if o_now and o_24 else None,
        "price_change_24h_pct": pc * 100 if pc is not None else None, "futures_volume_24h_usd": _f(x.get("turnover24h")),
        "long_short_ratio": buy / sell if buy and sell else None, "long_pct": buy * 100 if buy is not None else None,
        "taker_buy_sell_ratio": None,
        "oi_history": [{"time": int(h["timestamp"]) // 1000, "value": _f(h["openInterest"])} for h in hist],
    }


def _okx(symbol: str) -> dict:
    base, src = symbol.upper().removesuffix("USDT"), "OKX API (publik)"
    inst = f"{base}-USDT-SWAP"
    fr = get_json(f"{OKX}/api/v5/public/funding-rate", src, params={"instId": inst})
    frd = (fr.get("data") or [{}])[0]
    if not frd:
        raise DataUnavailable(f"{src}: tidak ada kontrak {inst}", src)
    tk = (get_json(f"{OKX}/api/v5/market/ticker", src, params={"instId": inst}).get("data") or [{}])[0]
    oi = (get_json(f"{OKX}/api/v5/public/open-interest", src, params={"instType": "SWAP", "instId": inst}).get("data") or [{}])[0]
    hist_raw = get_json(f"{OKX}/api/v5/rubik/stat/contracts/open-interest-volume", src, params={"ccy": base, "period": "1H"}).get("data") or []
    hist = list(reversed(hist_raw[:48]))
    lsr = get_json(f"{OKX}/api/v5/rubik/stat/contracts/long-short-account-ratio", src, params={"ccy": base, "period": "1H"}).get("data") or []
    last, open24 = _f(tk.get("last")), _f(tk.get("open24h"))
    o_now = _f(hist[-1][1]) if hist else None
    o_24 = _f(hist[-25][1]) if len(hist) >= 25 else None
    f = _f(frd.get("fundingRate"))
    return {
        "symbol": symbol.upper(), "pair": inst, "source": src, "data_type": "realtime", "fetched_at": iso(now_utc()),
        "mark_price": last, "funding_rate_pct": f * 100 if f is not None else None, "next_funding_time": frd.get("nextFundingTime"),
        "open_interest_usd": _f(oi.get("oiUsd")) or o_now,
        "oi_change_24h_pct": (o_now / o_24 - 1) * 100 if o_now and o_24 else None,
        "price_change_24h_pct": (last / open24 - 1) * 100 if last and open24 else None,
        "futures_volume_24h_usd": None, "long_short_ratio": _f(lsr[0][1]) if lsr else None, "long_pct": None,
        "taker_buy_sell_ratio": None,
        "oi_history": [{"time": int(h[0]) // 1000, "value": _f(h[1])} for h in hist],
    }


def interpret(d: dict) -> list[dict]:
    """Aturan interpretasi yang transparan. Label = level: info | warning."""
    sig = []
    fr, oi, pc, ls = d.get("funding_rate_pct"), d.get("oi_change_24h_pct"), d.get("price_change_24h_pct"), d.get("long_short_ratio")
    if fr is not None:
        if fr >= 0.05:
            sig.append({"level": "warning", "text": f"Funding rate tinggi ({fr:.3f}%/8 jam): posisi long membayar mahal, pasar condong overleveraged long."})
        elif fr <= -0.03:
            sig.append({"level": "warning", "text": f"Funding rate negatif ({fr:.3f}%/8 jam): mayoritas short; rawan short squeeze bila harga naik."})
    if oi is not None and pc is not None:
        if pc > 1 and oi > 5:
            sig.append({"level": "info", "text": "Harga dan open interest naik: posisi long baru masuk (tren didukung leverage)."})
        elif pc > 1 and oi < -5:
            sig.append({"level": "info", "text": "Harga naik tetapi open interest turun: kenaikan didorong short covering, belum tentu berkelanjutan."})
        elif pc < -1 and oi > 5:
            sig.append({"level": "warning", "text": "Harga turun dan open interest naik: posisi short baru bertambah."})
        elif pc < -1 and oi < -5:
            sig.append({"level": "info", "text": "Harga dan open interest turun: posisi long ditutup/likuidasi (deleveraging)."})
    if fr is not None and oi is not None and fr >= 0.05 and oi > 10:
        sig.append({"level": "warning", "text": "Overleveraged: funding tinggi dan OI naik >10% dalam 24 jam. Risiko long squeeze meningkat."})
    if ls is not None and fr is not None:
        if ls > 2.5 and fr > 0.03:
            sig.append({"level": "warning", "text": f"Rasio akun long/short {ls:.2f}: mayoritas trader ritel long; potensi long squeeze."})
        if ls < 0.8 and fr < 0:
            sig.append({"level": "warning", "text": f"Rasio akun long/short {ls:.2f} dan funding negatif: potensi short squeeze."})
    return sig


def _cg_tickers() -> list[dict]:
    from .coingecko import BASE, _headers

    hit = cache.get_json("cg:deriv")
    if hit:
        return hit
    raw = get_json(f"{BASE}/derivatives", "CoinGecko API", headers=_headers())
    rows = [{"market": r.get("market"), "symbol": r.get("symbol"), "index_id": (r.get("index_id") or "").upper(),
             "price": _f(r.get("price")), "change": _f(r.get("price_percentage_change_24h")),
             "funding": _f(r.get("funding_rate")), "oi": _f(r.get("open_interest")), "vol": _f(r.get("volume_24h"))}
            for r in raw if r.get("contract_type") == "perpetual" and r.get("open_interest")]
    cache.set_json("cg:deriv", rows, 300)
    return rows


def _coingecko(symbol: str) -> dict:
    """Ringkasan derivatif lintas bursa dari CoinGecko (funding dalam %, OI dalam USD).
    Perubahan OI 24 jam dihitung dari snapshot per jam yang disimpan aplikasi sendiri."""
    import time

    base, src = symbol.upper().removesuffix("USDT"), "CoinGecko Derivatives (agregat lintas bursa)"
    rows = [r for r in _cg_tickers() if r["index_id"] == base and (r["symbol"] or "").upper().endswith(("USDT", "USD", "USDC"))]
    rows = sorted(rows, key=lambda r: -(r["oi"] or 0))[:8]
    if not rows:
        raise DataUnavailable(f"CoinGecko: tidak ada kontrak perpetual {base}", "CoinGecko API")
    tot_oi = sum(r["oi"] or 0 for r in rows)
    fr_rows = [r for r in rows if r["funding"] is not None]
    fr = sum(r["funding"] * (r["oi"] or 0) for r in fr_rows) / sum(r["oi"] or 0 for r in fr_rows) if fr_rows else None
    hour = int(time.time() // 3600)
    oi_24 = _oi_store(base, hour, tot_oi)
    top = rows[0]
    return {
        "symbol": base, "pair": f"{base} (gabungan {len(rows)} bursa)", "source": src, "data_type": "delayed", "fetched_at": iso(now_utc()),
        "mark_price": top["price"], "funding_rate_pct": fr, "next_funding_time": None, "open_interest_usd": tot_oi,
        "oi_change_24h_pct": (tot_oi / oi_24 - 1) * 100 if oi_24 else None,
        "oi_change_note": None if oi_24 else "Perubahan OI 24 jam tersedia setelah aplikasi mengumpulkan data 24 jam.",
        "price_change_24h_pct": top["change"], "futures_volume_24h_usd": sum(r["vol"] or 0 for r in rows),
        "long_short_ratio": None, "long_pct": None, "taker_buy_sell_ratio": None, "oi_history": [],
        "exchanges": [{"market": r["market"], "funding_rate_pct": r["funding"], "open_interest_usd": r["oi"]} for r in rows],
    }


def fear_greed() -> dict:
    hit = cache.get_json("fng")
    if hit:
        return hit
    raw = get_json("https://api.alternative.me/fng/", "alternative.me", params={"limit": 30})
    data = raw.get("data") or []
    if not data:
        raise DataUnavailable("Fear & Greed Index tidak tersedia", "alternative.me")
    out = {
        "value": int(data[0]["value"]), "label": data[0]["value_classification"],
        "history": [{"time": int(x["timestamp"]), "value": int(x["value"])} for x in data][::-1],
        "source": "alternative.me Crypto Fear & Greed Index", "data_type": "delayed", "fetched_at": iso(now_utc()),
    }
    cache.set_json("fng", out, 1800)
    return out


_OI_LOCK = __import__("threading").Lock()


def _oi_store(base: str, hour: int, value: float) -> float | None:
    """Simpan snapshot OI per jam ke disk (volume data, tahan restart) dan kembalikan nilai ±24 jam lalu.
    Toleran celah: memakai snapshot terdekat di rentang 23–25 jam lalu."""
    import json
    import os

    from ..security import _data_file as data_path

    path = data_path("oi_snapshots.json")
    with _OI_LOCK:
        try:
            db = json.loads(path.read_text()) if path.exists() else {}
        except (OSError, ValueError):
            db = {}
        h = {int(k): v for k, v in (db.get(base) or {}).items() if int(k) >= hour - 30}
        h.setdefault(hour, value)
        db[base] = {str(k): v for k, v in h.items()}
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(db))
            os.replace(tmp, path)
        except OSError:
            pass
    for d in (24, 23, 25):
        if (hour - d) in h:
            return h[hour - d]
    return None
