"""Screening "Potensi 2×": koin kripto yang berpeluang naik 2× atau lebih dalam ±3–6 bulan.

Tidak ada indikator yang bisa memastikan harga naik 2×. Modul ini menggabungkan faktor-faktor yang dalam riset & praktik
paling konsisten mendahului kenaikan besar di kripto, lalu MENGUJI-nya ke data historis (backtest) supaya peluangnya
terukur, bukan sekadar klaim:

  1. Tren mingguan      : harga di atas EMA 21 minggu yang menanjak, EMA 10W > EMA 21W, SMA 50 hari > SMA 200 hari.
  2. Kekuatan relatif   : kenaikan 13 minggu dibanding BTC dan dibanding koin lain (momentum lintas-aset — faktor
                          yang paling konsisten di studi pasar kripto, mis. Liu & Tsyvinski 2021, Liu-Tsyvinski-Wu 2022).
  3. Breakout dari basis: menembus/mendekati tertinggi 26 minggu setelah konsolidasi, didahului kompresi Bollinger
                          mingguan (volatilitas menyempit → biasanya diikuti ekspansi).
  4. Volume & akumulasi : volume 4 minggu vs 26 minggu, kemiringan OBV mingguan.
  5. Ruang naik         : jarak ke all-time high (ATH) — target 2× yang masih di bawah ATH lebih realistis.
  6. Pasokan & ukuran   : kapitalisasi kecil–menengah lebih mudah berlipat; rasio FDV/MC tinggi = risiko unlock.
  Penalti: terlalu jauh di atas EMA 21W / RSI mingguan > 80 (sudah terlambat), likuiditas tipis, pasar BTC melemah.

Backtest: skor teknikal (faktor 1–5, hanya memakai data sampai minggu itu) dihitung untuk setiap koin & minggu,
lalu dicek apakah harga tertinggi 26 minggu berikutnya ≥ 2× harga penutupan. Hasilnya (peluang historis per kelompok
skor) ditampilkan apa adanya — termasuk bias survivorship (hanya koin yang masih terdaftar sekarang).

Dijalankan oleh cloud/pwa.py tiap siklus terbit; dihitung ulang maks. tiap 6 jam (sisanya meneruskan hasil lama dari
branch site). Hasil dienkripsi dengan DASH_PASSWORD → out/moon.enc. Data: CoinGecko (kapitalisasi, FDV, ATH) +
Binance data-api (candle harian & mingguan pasangan USDT).
"""
from __future__ import annotations

import base64
import gzip
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

BN = "https://data-api.binance.vision/api/v3"
CG = "https://api.coingecko.com/api/v3"
EVERY_H = 6
SCHEMA = 2  # naikkan bila isi hasil berubah (2 = + fundamental/tim/berita)
HORIZON_W = 26
STABLE = {"USDT", "USDC", "DAI", "FDUSD", "TUSD", "USDE", "USDD", "PYUSD", "BUSD", "USD1", "USDP", "USDS", "EURC", "EUR",
          "GBP", "JPY", "AEUR", "EURI", "XUSD", "BFUSD", "RLUSD", "USDF", "FRAX", "LUSD", "GHO", "CRVUSD", "USDB", "PAXG", "XAUT"}
SKIP_WORDS = ("wrapped", "staked", "bridged", "liquid staking", "restaked", " usd", "tether", "binance-peg")
W = {"trend": 25, "rs": 20, "breakout": 20, "volume": 15, "room": 10, "supply": 10}


# ---------------------------------------------------------------- util
def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def encrypt(obj, pw: str) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=310000).derive(pw.encode())
    raw = gzip.compress(json.dumps(obj, default=str, separators=(",", ":"), ensure_ascii=False).encode())
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": 310000, "gzip": True, "salt": _b64(salt), "iv": _b64(iv),
            "ct": _b64(AESGCM(key).encrypt(iv, raw, None))}


def r6(x):
    if x is None or not np.isfinite(x):
        return None
    x = float(x)
    a = abs(x)
    return round(x, 2 if a >= 100 else 4 if a >= 1 else 6 if a >= 0.01 else 10)


def usd(v):
    if v is None or not np.isfinite(v):
        return "–"
    a = abs(v)
    return f"${idn(v / 1e9, 2)} M" if a >= 1e9 else f"${idn(v / 1e6, 0)} jt" if a >= 1e6 else f"${idn(v, 0)}"


def idn(x, d=2):
    s = f"{x:,.{d}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def pr(x):
    if x is None:
        return "–"
    a = abs(x)
    return idn(x, 2 if a >= 1 else 4 if a >= 0.01 else 8)


def clip01(x):
    return float(min(1.0, max(0.0, x)))


# ---------------------------------------------------------------- data
def _get(c: httpx.Client, url, **params):
    for k in range(3):
        try:
            r = c.get(url, params=params or None, timeout=25)
            if r.status_code == 429:
                time.sleep(5 + 5 * k)
                continue
            r.raise_for_status()
            return r.json()
        except Exception:  # noqa: BLE001
            time.sleep(1 + k)
    return None


def universe(c: httpx.Client, errors: list) -> list[dict]:
    key = os.getenv("COINGECKO_API_KEY", "").strip()
    h = {"x-cg-demo-api-key": key} if key else {}
    mk = []
    for page in (1, 2):
        try:
            r = c.get(f"{CG}/coins/markets", headers=h, timeout=30, params={
                "vs_currency": "usd", "order": "market_cap_desc", "per_page": 250, "page": page,
                "price_change_percentage": "7d,30d,200d,1y"})
            r.raise_for_status()
            mk += r.json()
        except Exception as e:  # noqa: BLE001
            errors.append(f"CoinGecko halaman {page}: {type(e).__name__}")
        time.sleep(2)
    info = _get(c, f"{BN}/exchangeInfo", permissions="SPOT") or {}
    pairs = {s["baseAsset"].upper(): s["symbol"] for s in info.get("symbols", [])
             if s.get("quoteAsset") == "USDT" and s.get("status") == "TRADING"}
    if not pairs:
        errors.append("Binance exchangeInfo kosong")
    out, seen = [], set()
    for m in mk:
        sym = (m.get("symbol") or "").upper()
        name = (m.get("name") or "")
        if not sym or sym in seen or sym in STABLE or sym not in pairs:
            continue
        if any(w in name.lower() for w in SKIP_WORDS):
            continue
        seen.add(sym)
        out.append({"sym": sym, "pair": pairs[sym], "name": name, "id": m.get("id"), "rank": m.get("market_cap_rank"),
                    "mc": m.get("market_cap"), "fdv": m.get("fully_diluted_valuation"), "vol24": m.get("total_volume"),
                    "ath": m.get("ath"), "ath_date": (m.get("ath_date") or "")[:10], "price_cg": m.get("current_price"),
                    "circ": m.get("circulating_supply"), "total": m.get("total_supply"), "max": m.get("max_supply"),
                    "chg7": m.get("price_change_percentage_7d_in_currency"),
                    "chg30": m.get("price_change_percentage_30d_in_currency"),
                    "chg200": m.get("price_change_percentage_200d_in_currency"),
                    "chg1y": m.get("price_change_percentage_1y_in_currency")})
    return out


def klines(c: httpx.Client, pair: str, tf: str, limit: int) -> pd.DataFrame | None:
    j = _get(c, f"{BN}/klines", symbol=pair, interval=tf, limit=limit)
    if not j:
        return None
    df = pd.DataFrame([[int(k[0]) // 1000, float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[7])] for k in j],
                      columns=["t", "open", "high", "low", "close", "qvol"])
    return df


# ---------------------------------------------------------------- indikator (vektor, tanpa melihat masa depan)
def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def weekly_features(w: pd.DataFrame, btc_ret13: pd.Series | None) -> pd.DataFrame:
    """Fitur teknikal mingguan per baris (hanya data s.d. minggu tsb)."""
    c, h, v = w["close"], w["high"], w["qvol"]
    f = pd.DataFrame(index=w.index)
    f["close"] = c
    f["e10"], f["e21"] = ema(c, 10), ema(c, 21)
    f["e21_slope"] = f["e21"] / f["e21"].shift(4) - 1
    f["ext"] = c / f["e21"] - 1  # jarak di atas EMA 21W
    f["ret4"], f["ret13"] = c / c.shift(4) - 1, c / c.shift(13) - 1
    f["rs13"] = f["ret13"] - (btc_ret13.reindex(w["t"]).to_numpy() if btc_ret13 is not None else 0)
    f["hh26"] = h.shift(1).rolling(26, min_periods=20).max()  # tertinggi 26 minggu SEBELUMNYA
    f["brk"] = c / f["hh26"] - 1
    m, sd = c.rolling(20).mean(), c.rolling(20).std()
    f["bbw"] = (4 * sd / m)
    f["bbw_pct"] = f["bbw"].rolling(104, min_periods=40).rank(pct=True)
    f["squeeze"] = f["bbw_pct"].rolling(8).min()  # pernah sangat sempit dalam 8 minggu terakhir?
    f["vol_ratio"] = v.rolling(4).mean() / v.rolling(26, min_periods=13).mean()
    obv = (np.sign(c.diff().fillna(0)) * v).cumsum()
    f["obv_slope"] = (obv - obv.shift(8)) / (v.rolling(26, min_periods=13).mean() * 8)
    f["rsi"] = rsi(c)
    f["ath_run"] = h.cummax()
    f["room"] = f["ath_run"] / c  # kelipatan ke ATH (berjalan)
    f["age"] = np.arange(len(w))
    return f


def tech_parts(f: pd.DataFrame, rs_pct: pd.Series | float = 0.5) -> pd.DataFrame:
    """Nilai 0..1 per faktor teknikal (bisa vektor untuk backtest)."""
    p = pd.DataFrame(index=f.index)
    p["trend"] = (0.4 * (f["close"] > f["e21"]) + 0.3 * (f["e10"] > f["e21"]) + 0.3 * (f["e21_slope"] > 0)).astype(float)
    rs_abs = (f["rs13"].clip(-0.5, 1.5) + 0.5) / 2.0
    p["rs"] = 0.5 * rs_abs.clip(0, 1) + 0.5 * (rs_pct if np.isscalar(rs_pct) else rs_pct.reindex(f.index).fillna(0.5))
    brk = np.where(f["brk"] >= 0, 1.0, np.where(f["brk"] >= -0.10, 0.7, np.where(f["brk"] >= -0.25, 0.35, 0.0)))
    p["breakout"] = 0.7 * brk + 0.3 * (1 - f["squeeze"].fillna(0.5)).clip(0, 1)
    p["volume"] = 0.6 * ((f["vol_ratio"].fillna(1) - 0.8) / 1.2).clip(0, 1) + 0.4 * (f["obv_slope"].fillna(0) > 0)
    p["room"] = ((f["room"] - 1) / 2.0).clip(0, 1)  # ≥3× ke ATH = penuh
    over = np.where((f["ext"] > 1.0) | (f["rsi"] > 82), 0.15, np.where(f["ext"] > 0.6, 0.07, 0.0)) + (f["ret4"] > 1.5).astype(float) * 0.10
    p["penalty"] = over
    return p


def tech_score(p: pd.DataFrame) -> pd.Series:
    tw = W["trend"] + W["rs"] + W["breakout"] + W["volume"] + W["room"]
    s = (W["trend"] * p["trend"] + W["rs"] * p["rs"] + W["breakout"] * p["breakout"] + W["volume"] * p["volume"]
         + W["room"] * p["room"]) / tw
    return (100 * (s - p["penalty"])).clip(0, 100)


# ---------------------------------------------------------------- backtest
def backtest(feats: dict[str, pd.DataFrame], weeks: dict[str, pd.DataFrame]) -> dict:
    rows = []
    for sym, f in feats.items():
        w = weeks[sym]
        hi = w["high"].to_numpy()
        n = len(w)
        if n < 60 + HORIZON_W:
            continue
        fwd = np.full(n, np.nan)
        low = w["low"].to_numpy()
        fdd = np.full(n, np.nan)
        for i in range(n - HORIZON_W):
            fwd[i] = hi[i + 1:i + 1 + HORIZON_W].max()
            fdd[i] = low[i + 1:i + 1 + HORIZON_W].min()
        d = pd.DataFrame({"t": w["t"], "close": w["close"], "fwd": fwd, "fdd": fdd, "age": f["age"], "ret13": f["ret13"]})
        d["sym"] = sym
        d = pd.concat([d, tech_parts(f)], axis=1)
        rows.append(d)
    if not rows:
        return {}
    a = pd.concat(rows, ignore_index=True)
    a = a[(a["age"] >= 52) & a["fwd"].notna()]
    # peringkat RS lintas-koin per minggu (tanpa melihat masa depan)
    a["rs"] = a["rs"] - 0.25 + 0.5 * a.groupby("t")["ret13"].rank(pct=True).fillna(0.5)  # ganti 0,5 tetap → peringkat lintas-koin minggu itu
    a["score"] = tech_score(a)
    a["hit"] = a["fwd"] >= 2 * a["close"]
    a["crash"] = a["fdd"] <= 0.6 * a["close"]
    buckets = []
    for lo_, hi_, lab in ((0, 40, "< 40"), (40, 55, "40–55"), (55, 70, "55–70"), (70, 101, "≥ 70")):
        s = a[(a["score"] >= lo_) & (a["score"] < hi_)]
        if len(s):
            buckets.append({"label": lab, "n": int(len(s)), "hit": round(float(s["hit"].mean()) * 100, 1),
                            "crash": round(float(s["crash"].mean()) * 100, 1),
                            "med_max": round(float((s["fwd"] / s["close"] - 1).median()) * 100, 0)})
    return {"base_hit": round(float(a["hit"].mean()) * 100, 1), "base_crash": round(float(a["crash"].mean()) * 100, 1),
            "n": int(len(a)), "coins": int(a["sym"].nunique()), "horizon_w": HORIZON_W,
            "from": pd.to_datetime(a["t"].min(), unit="s").strftime("%Y-%m"),
            "to": pd.to_datetime(a["t"].max(), unit="s").strftime("%Y-%m"), "buckets": buckets}


def hist_prob(bt: dict, score: float):
    for b in bt.get("buckets", []):
        lo_ = {"< 40": 0, "40–55": 40, "55–70": 55, "≥ 70": 70}[b["label"]]
        hi_ = {"< 40": 40, "40–55": 55, "55–70": 70, "≥ 70": 101}[b["label"]]
        if lo_ <= score < hi_:
            return b
    return None


# ---------------------------------------------------------------- analisa per koin (saat ini)
def analyze_coin(u: dict, w: pd.DataFrame, d: pd.DataFrame | None, f: pd.DataFrame, rs_pct: float, btc: dict, bt: dict) -> dict:
    x = f.iloc[-1]
    price = float(d["close"].iloc[-1]) if d is not None and len(d) else float(x["close"])
    p = tech_parts(f.iloc[[-1]], rs_pct).iloc[0]
    # fundamental (hanya data saat ini)
    mc, fdv, vol24, ath = u.get("mc") or 0, u.get("fdv") or 0, u.get("vol24") or 0, u.get("ath") or float(x["ath_run"])
    ath = max(ath or 0, float(x["ath_run"]))
    room = ath / price if price else 1
    fdv_mc = (fdv / mc) if mc and fdv else None
    size = 1.0 if 30e6 <= mc <= 1.5e9 else 0.7 if 1.5e9 < mc <= 5e9 else 0.4 if mc > 5e9 else 0.5
    unlock = 1.0 if fdv_mc is None or fdv_mc <= 1.3 else 0.7 if fdv_mc <= 2 else 0.35 if fdv_mc <= 4 else 0.1
    supply = 0.5 * size + 0.5 * unlock
    room_s = clip01((room - 1) / 2.0)
    parts = {"trend": float(p["trend"]), "rs": float(p["rs"]), "breakout": float(p["breakout"]),
             "volume": float(p["volume"]), "room": room_s, "supply": supply}
    raw = sum(W[k] * v for k, v in parts.items()) / sum(W.values())
    pen = float(p["penalty"])
    liq_pen = 0.10 if vol24 < 3e6 else 0.05 if vol24 < 8e6 else 0.0
    reg = 1.0 if btc.get("bull") else 0.85
    score = max(0.0, min(100.0, 100 * (raw - pen - liq_pen) * reg))
    # tingkat & rencana
    e21, hh26 = float(x["e21"]), float(x["hh26"]) if np.isfinite(x["hh26"]) else None
    swing_low = float(w["low"].tail(13).min())
    if hh26 and price >= hh26:  # sudah breakout → beli saat retest level breakout
        buy_hi, buy_lo = min(price, hh26 * 1.03), max(hh26 * 0.95, e21)
        inval = max(e21 * 0.97, hh26 * 0.85)
    elif e21 < price:  # di atas EMA 21W, belum breakout → beli di pullback ke EMA 21W s.d. harga sekarang
        buy_hi, buy_lo = price, max(e21, price * 0.88)
        inval = max(e21 * 0.94, swing_low * 0.98)
    else:  # masih di bawah EMA 21W → spekulatif; tunggu tembus EMA 21W
        buy_hi, buy_lo = e21 * 1.02, max(price * 0.95, swing_low)
        inval = swing_low * 0.97
    if inval >= min(buy_lo, buy_hi):
        inval = min(buy_lo, buy_hi) * 0.92
    res = []
    wh = w["high"].to_numpy()
    for i in range(2, len(wh) - 2):  # puncak mingguan di atas harga = resistance berikutnya
        if wh[i] == wh[i - 2:i + 3].max() and wh[i] > price * 1.05:
            res.append(float(wh[i]))
    res = sorted(set(round(v, 10) for v in res))[:4]
    # alasan (kalimat lengkap)
    R, K = [], []
    if parts["trend"] >= 0.7:
        R.append(("Tren", f"Harga {pr(price)} berada {idn(x['ext'] * 100, 0)}% di atas EMA 21 minggu ({pr(e21)}) dan EMA 21W "
                  f"{'menanjak' if x['e21_slope'] > 0 else 'mendatar'} ({idn(x['e21_slope'] * 100, 1)}% dalam 4 minggu); "
                  f"EMA 10W {'di atas' if x['e10'] > x['e21'] else 'di bawah'} EMA 21W. Tren mingguan sudah naik — "
                  "kenaikan 2× hampir selalu terjadi di fase tren naik mingguan, bukan saat harga masih di bawah EMA 21W."))
    elif parts["trend"] > 0:
        R.append(("Tren", f"Tren mingguan baru sebagian pulih: harga {'di atas' if x['close'] > e21 else 'di bawah'} EMA 21W "
                  f"({pr(e21)}), kemiringan EMA 21W {idn(x['e21_slope'] * 100, 1)}%. Butuh konfirmasi penutupan mingguan "
                  "di atas EMA 21W yang menanjak."))
    else:
        R.append(("Tren", f"Tren mingguan masih turun (harga di bawah EMA 21W {pr(e21)} yang menurun) — belum ada konfirmasi pembalikan."))
    R.append(("Kekuatan relatif", f"Kenaikan 13 minggu {idn(x['ret13'] * 100, 0)}% vs BTC {idn(btc.get('ret13', 0) * 100, 0)}% "
              f"(selisih {idn(x['rs13'] * 100, 0)} poin), lebih kuat dari {idn(rs_pct * 100, 0)}% koin lain di daftar. "
              "Momentum lintas-koin adalah faktor yang paling konsisten di riset pasar kripto: koin yang memimpin "
              "cenderung terus memimpin beberapa minggu–bulan ke depan."))
    if hh26:
        if x["brk"] >= 0:
            R.append(("Breakout", f"Menembus tertinggi 26 minggu sebelumnya ({pr(hh26)}, +{idn(x['brk'] * 100, 1)}%)"
                      + (" setelah lebar Bollinger mingguan sempat berada di 15% tersempit dua tahun terakhir — pola "
                         "kompresi → ekspansi yang sering mengawali gerakan besar." if (x["squeeze"] or 1) <= 0.15 else ".")))
        else:
            R.append(("Breakout", f"Masih {idn(-x['brk'] * 100, 1)}% di bawah tertinggi 26 minggu ({pr(hh26)}). Penembusan "
                      "level ini dengan volume besar adalah pemicu konfirmasi."
                      + (" Volatilitas mingguan sedang menyempit (Bollinger sempit) — energi sedang terkumpul." if (x["squeeze"] or 1) <= 0.15 else "")))
    R.append(("Volume", f"Rata-rata volume 4 minggu {idn(x['vol_ratio'] or 0, 2)}× rata-rata 26 minggu; OBV mingguan "
              f"{'naik (akumulasi)' if (x['obv_slope'] or 0) > 0 else 'turun (distribusi)'}. "
              + ("Kenaikan harga yang didukung volume lebih tahan lama." if (x["vol_ratio"] or 0) >= 1.2 else
                 "Volume belum menguat — kenaikan tanpa volume rawan gagal.")))
    R.append(("Ruang naik", f"Harga {idn((1 - price / ath) * 100, 0)}% di bawah ATH {pr(ath)}"
              + (f" ({u['ath_date']})" if u.get("ath_date") else "") + f" → ATH = {idn(room, 1)}× harga sekarang. "
              + (f"Target 2× ({pr(price * 2)}) masih di bawah ATH, jadi tidak perlu 'menembus langit' — cukup kembali ke wilayah harga lama."
                 if room >= 2 else "Target 2× berada DI ATAS ATH — perlu harga tertinggi baru (lebih sulit, tapi koin di price discovery bisa bergerak cepat).")))
    R.append(("Kapitalisasi & pasokan", f"Market cap {usd(mc)} (peringkat #{u.get('rank') or '–'})"
              + (f", FDV {usd(fdv)} → FDV/MC {idn(fdv_mc, 2)}×" if fdv_mc else "")
              + f", volume 24 jam {usd(vol24)}. "
              + ("Ukuran kecil–menengah lebih mudah berlipat dibanding koin raksasa. " if mc and mc <= 1.5e9 else
                 "Kapitalisasi besar butuh aliran dana sangat besar untuk 2×. " if mc and mc > 5e9 else "")
              + ("Sebagian besar token sudah beredar (risiko unlock kecil)." if fdv_mc and fdv_mc <= 1.3 else
                 "Masih banyak token terkunci — jadwal unlock bisa menekan harga." if fdv_mc and fdv_mc > 2 else "")))
    if 0 < pen < 0.15:
        K.append(f"Harga sudah {idn(x['ext'] * 100, 0)}% di atas EMA 21W — jangan kejar; tunggu pullback ke zona beli.")
    elif pen >= 0.15:
        K.append(f"Sudah terlalu panas: {idn(x['ext'] * 100, 0)}% di atas EMA 21W / RSI mingguan {idn(x['rsi'], 0)} — rawan koreksi; lebih aman menunggu pullback ke zona beli.")
    if (x["ret4"] or 0) > 1.0:
        K.append(f"Naik {idn(x['ret4'] * 100, 0)}% dalam 4 minggu — sebagian potensi mungkin sudah terjadi.")
    if fdv_mc and fdv_mc > 2:
        K.append(f"FDV {idn(fdv_mc, 1)}× market cap — cek jadwal unlock token sebelum masuk.")
    if vol24 < 8e6:
        K.append(f"Likuiditas tipis (volume 24 jam {usd(vol24)}) — selisih harga besar & mudah dimanipulasi; kecilkan ukuran posisi.")
    if not btc.get("bull"):
        K.append("BTC di bawah rata-rata 200 hari (pasar lemah) — altcoin biasanya ikut turun lebih dalam; skor sudah dikurangi 15%.")
    if mc and mc < 30e6:
        K.append("Kapitalisasi sangat kecil (< $30 jt) — spekulatif, volatilitas ekstrem.")
    K.append(f"Batal bila penutupan MINGGUAN di bawah {pr(inval)} (di bawah EMA 21W / swing low 13 minggu).")
    tp = tech_parts(f.iloc[[-1]], rs_pct)
    tscore = float(tech_score(tp).iloc[0])  # skor teknikal yang sama persis dengan backtest
    hp = hist_prob(bt, tscore)
    label = "Tinggi" if score >= 70 else "Sedang" if score >= 55 else "Spekulatif" if score >= 40 else "Rendah"
    ys = 0.3 if room >= 2 else 0.0
    return {
        "symbol": u["sym"], "name": u["name"], "cg_id": u.get("id"), "rank": u.get("rank"), "price": r6(price), "score": round(score, 1), "label": label,
        "tscore": round(tscore, 1), "parts": {k: round(v, 3) for k, v in parts.items()}, "penalty": round(pen + liq_pen, 3),
        "mc": mc, "fdv": fdv, "fdv_mc": r6(fdv_mc) if fdv_mc else None, "vol24": vol24, "ath": r6(ath), "ath_date": u.get("ath_date"),
        "room": round(room, 2), "chg7": u.get("chg7"), "chg30": u.get("chg30"), "chg200": u.get("chg200"), "chg1y": u.get("chg1y"),
        "ret13": round(float(x["ret13"]) * 100, 1), "rs13": round(float(x["rs13"]) * 100, 1), "rs_pct": round(rs_pct * 100, 0),
        "ext": round(float(x["ext"]) * 100, 1), "rsi_w": round(float(x["rsi"]), 1) if np.isfinite(x["rsi"]) else None,
        "vol_ratio": r6(x["vol_ratio"]), "e21": r6(e21), "hh26": r6(hh26), "brk": round(float(x["brk"]) * 100, 1) if np.isfinite(x["brk"]) else None,
        "plan": {"buy_lo": r6(min(buy_lo, buy_hi)), "buy_hi": r6(max(buy_lo, buy_hi)), "inval": r6(inval), "t2x": r6(price * 2),
                 "res": [r6(v) for v in res], "ath": r6(ath), "sl_pct": round((1 - inval / max(buy_lo, buy_hi)) * 100, 1),
                 "rr2x": round((price * 2 - max(buy_lo, buy_hi)) / max(max(buy_lo, buy_hi) - inval, 1e-12), 1)},
        "reasons": [{"k": k, "t": t} for k, t in R], "risks": K, "hist": hp, "_ys": ys,
    }


# ---------------------------------------------------------------- utama
def build() -> dict:
    t0, errors = time.time(), []
    with httpx.Client(headers={"User-Agent": "smart-invest"}, follow_redirects=True) as c:
        uni = universe(c, errors)
        if not uni:
            raise RuntimeError("universe kosong: " + "; ".join(errors))
        if not any(u["sym"] == "BTC" for u in uni):
            uni.insert(0, {"sym": "BTC", "pair": "BTCUSDT", "name": "Bitcoin"})

        def fetch(u):
            return u["sym"], klines(c, u["pair"], "1w", 400), klines(c, u["pair"], "1d", 260)

        with ThreadPoolExecutor(6) as ex:
            got = list(ex.map(fetch, uni))
    W_, D_ = {s: w for s, w, _ in got if w is not None and len(w) >= 40}, {s: d for s, _, d in got if d is not None}
    if "BTC" not in W_:
        raise RuntimeError("data BTC tidak tersedia")
    bw = W_["BTC"]
    btc_ret13 = pd.Series((bw["close"] / bw["close"].shift(13) - 1).to_numpy(), index=bw["t"])
    bd = D_.get("BTC")
    btc = {"ret13": float(btc_ret13.iloc[-1]), "price": float(bw["close"].iloc[-1])}
    if bd is not None and len(bd) >= 200:
        sma200 = float(bd["close"].tail(200).mean())
        btc.update(bull=bool(bd["close"].iloc[-1] > sma200), sma200=r6(sma200),
                   dist=round((bd["close"].iloc[-1] / sma200 - 1) * 100, 1))
    else:
        btc["bull"] = bool(bw["close"].iloc[-1] > ema(bw["close"], 30).iloc[-1])
    feats = {s: weekly_features(w, btc_ret13) for s, w in W_.items()}
    bt = backtest(feats, W_)
    ret13_now = pd.Series({s: f["ret13"].iloc[-1] for s, f in feats.items() if np.isfinite(f["ret13"].iloc[-1])})
    rs_rank = ret13_now.rank(pct=True)
    umap = {u["sym"]: u for u in uni}
    rows = []
    for s, f in feats.items():
        if s == "BTC" or s not in umap or len(f) < 30:
            continue
        try:
            rows.append(analyze_coin(umap[s], W_[s], D_.get(s), f, float(rs_rank.get(s, 0.5)), btc, bt))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{s}: {type(e).__name__}")
    rows.sort(key=lambda r: r["score"], reverse=True)
    rows = rows[:60]
    for r in rows:
        r.pop("_ys", None)
    narr = {}
    try:  # fundamental, narasi, tim & berita (penalti risiko ke skor) — best-effort
        import fund
        narr = fund.enrich(rows, umap, btc, errors)
        rows.sort(key=lambda r: r["score"], reverse=True)
    except Exception as e:  # noqa: BLE001
        errors.append(f"fundamental: {type(e).__name__}: {str(e)[:80]}")
    return {"narr": narr, "generated_at": pd.Timestamp.now(tz="Asia/Jakarta").isoformat(timespec="minutes"), "t": int(time.time()),
            "btc": btc, "backtest": bt, "universe": len(uni), "analyzed": len(feats) - 1, "rows": rows,
            "weights": W, "errors": errors[:30], "duration_sec": round(time.time() - t0, 1)}


LOCAL = Path(__file__).resolve().parent.parent / ".cache" / "moon.enc"


def _previous() -> dict | None:
    found = []
    try:
        found.append(json.loads(subprocess.run(["git", "show", "FETCH_HEAD:moon.enc"], capture_output=True, check=True, timeout=30).stdout))
    except Exception:  # noqa: BLE001
        pass
    try:
        found.append(json.loads(LOCAL.read_text()))
    except Exception:  # noqa: BLE001
        pass
    found = [d for d in found if isinstance(d, dict) and d.get("ct")]
    return max(found, key=lambda d: (int(d.get("s") or 0), int(d.get("t", 0)))) if found else None


def _keep(env: dict) -> None:
    try:
        LOCAL.parent.mkdir(parents=True, exist_ok=True)
        LOCAL.write_text(json.dumps(env))
    except Exception:  # noqa: BLE001
        pass


def archive(out: Path) -> str:
    """Dipanggil cloud/pwa.py: hitung ulang tiap EVERY_H jam (butuh DASH_PASSWORD), selebihnya teruskan hasil lama."""
    prev = _previous()
    pw = os.getenv("DASH_PASSWORD", "").strip()
    due = (not prev or time.time() - int(prev.get("t", 0)) >= EVERY_H * 3600 or os.getenv("MOON_FORCE")
           or prev.get("s") != SCHEMA)  # format hasil berubah → hitung ulang segera
    if pw and due:
        try:
            res = build()
            env = encrypt(res, pw)
            env["t"], env["s"] = res["t"], SCHEMA
            (out / "moon.enc").write_text(json.dumps(env))
            _keep(env)
            return f"dihitung ({res['analyzed']} koin, {res['duration_sec']} dtk)"
        except Exception as e:  # noqa: BLE001
            note = f"gagal: {type(e).__name__}: {str(e)[:80]}"
        if prev:
            prev["s"] = SCHEMA  # jangan ulangi tiap siklus bila gagal; coba lagi setelah EVERY_H jam
            (out / "moon.enc").write_text(json.dumps(prev))
        return note
    if prev:
        (out / "moon.enc").write_text(json.dumps(prev))
        return "teruskan hasil lama"
    return "lewati (belum ada data / tanpa kata sandi)"


if __name__ == "__main__":  # uji lokal: python cloud/moon.py → cetak ringkasan
    r = build()
    print(json.dumps({k: r[k] for k in ("btc", "backtest", "analyzed", "duration_sec", "errors")}, indent=1, ensure_ascii=False))
    for x in r["rows"][:15]:
        print(x["symbol"], x["score"], x["label"], x["room"], x["rs_pct"])
