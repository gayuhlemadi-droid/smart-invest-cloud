"""Smart Invest Cloud — dijalankan otomatis oleh GitHub Actions (±tiap 30 menit).

Memakai mesin analisis yang sama dengan aplikasi Smart Invest di laptop, lalu:
  1. memeriksa aturan alert (cloud/rules.json) dan mengirim ke Telegram HANYA saat kondisi baru terpenuhi,
  2. menghitung rekomendasi untuk watchlist (cloud/watchlist.json) + alert bila rekomendasi berubah,
  3. mengirim ringkasan harian sekali sehari setelah 07:30 WIB,
  4. menghitung sinyal EMA 13/21 + Stochastic 5,3,3 (kripto, 4 jam & harian) + alert saat berubah BELI/JUAL,
  5. menulis data dashboard & grafik TERENKRIPSI (AES-256-GCM, kunci dari DASH_PASSWORD) ke out/,
     yang diterbitkan workflow ke branch "site" (GitHub Pages) bersama status alert (state.enc).

Secret (GitHub → Settings → Secrets and variables → Actions):
  DASH_PASSWORD        kata sandi dashboard & kunci enkripsi data (wajib)
  TELEGRAM_BOT_TOKEN   token bot Telegram (opsional, untuk alert)
  TELEGRAM_CHAT_ID     chat ID Telegram (opsional, untuk alert)
  COINMARKETCAP_API_KEY, COINGECKO_API_KEY, FINNHUB_API_KEY, ETHERSCAN_API_KEY (opsional)

status.json TIDAK terenkripsi dan sengaja hanya berisi info teknis (waktu, jumlah, status sumber data).
"""
from __future__ import annotations

import base64
import gzip
import json
import logging
import os
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"  # diterbitkan workflow ke branch "site" (satu commit, tanpa riwayat agar repo tetap kecil)
WORK = Path(os.getenv("RUNNER_TEMP", "/tmp")) / "si-cloud"
shutil.rmtree(WORK, ignore_errors=True)
(WORK / "data").mkdir(parents=True)
os.environ.update({
    "DATABASE_URL": f"sqlite:///{WORK}/si.db",
    "DATA_DIR": str(WORK / "data"),
    "DATA_MODE": os.getenv("DATA_MODE", "live") or "live",
    "REDIS_URL": "",
    "COOKIE_SECURE": "false",
})
sys.path.insert(0, str(ROOT / "backend"))

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
for _n in ("httpx", "httpcore"):  # URL Telegram memuat token: jangan pernah tercatat di log Actions
    logging.getLogger(_n).setLevel(logging.WARNING)
log = logging.getLogger("cloud")

from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC  # noqa: E402

WIB = timezone(timedelta(hours=7))
ITER = 310_000
DAILY_AT = (7, 30)


# ---------- enkripsi (format sama dengan dekripsi WebCrypto di docs/index.html) ----------
def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _key(pw: str, salt: bytes) -> bytes:
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(pw.encode())


def encrypt(obj, pw: str) -> dict:
    salt, iv = os.urandom(16), os.urandom(12)
    raw = gzip.compress(json.dumps(obj, default=str, separators=(",", ":"), ensure_ascii=False).encode())
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITER, "gzip": True,
            "salt": _b64(salt), "iv": _b64(iv), "ct": _b64(AESGCM(_key(pw, salt)).encrypt(iv, raw, None))}


def decrypt(env: dict, pw: str):
    salt, iv, ct = (base64.b64decode(env[k]) for k in ("salt", "iv", "ct"))
    raw = AESGCM(_key(pw, salt)).decrypt(iv, ct, None)
    return json.loads(gzip.decompress(raw) if env.get("gzip") else raw)


def load_state(pw: str) -> dict:
    p = OUT / "state.enc"
    if not p.exists():
        p = ROOT / "state" / "state.enc"  # cadangan: lokasi lama
    if not (pw and p.exists()):
        return {}
    try:
        return decrypt(json.loads(p.read_text()), pw)
    except Exception as e:  # kata sandi diganti → mulai dari status kosong
        log.warning("state tidak bisa dibuka (%s); mulai baru", type(e).__name__)
        return {}


def rkey(r: dict) -> str:
    return f"{r['market']}:{r['symbol']}:{r['kind']}:{r.get('timeframe', '1d')}"


# ---------- sinyal EMA 13/21 + Stochastic 5,3,3 (aturan baku, dapat disesuaikan) ----------
def es_signal(df) -> dict | None:
    """Hanya memakai candle yang sudah tutup. Aturan:
    - Tren: EMA13 > EMA21 = naik, sebaliknya turun.
    - Stochastic (5,3,3): %K = SMA3 dari %K mentah 5 periode, %D = SMA3 dari %K. <20 jenuh jual, >80 jenuh beli.
    - Pemicu beli: %K memotong ke atas %D dalam 2 candle terakhir dan %K sempat < 20 (3 candle terakhir).
    - Pemicu jual: %K memotong ke bawah %D dalam 2 candle terakhir dan %K sempat > 80.
    - BELI  = tren naik + (pemicu beli ATAU EMA baru golden cross ≤3 candle dan %K < 80)
    - JUAL  = tren turun + (pemicu jual ATAU EMA baru death cross ≤3 candle dan %K > 20)
    - WASPADA = tren naik tapi %K > 80;  PANTAU = tren turun tapi %K < 20;  TAHAN / HINDARI = sisanya."""
    if df is None or len(df) < 30:
        return None
    c, h, lo = df["close"], df["high"], df["low"]
    e13, e21 = c.ewm(span=13, adjust=False).mean(), c.ewm(span=21, adjust=False).mean()
    lo5, hi5 = lo.rolling(5).min(), h.rolling(5).max()
    k = (100 * (c - lo5) / (hi5 - lo5).where(hi5 > lo5)).rolling(3).mean()
    d = k.rolling(3).mean()
    up = (e13 > e21).tolist()
    K, Dv = k.tolist(), d.tolist()
    if any(v != v for v in K[-4:] + Dv[-4:]):  # NaN
        return None
    n = len(up)
    ema_up = any(up[i] and not up[i - 1] for i in range(n - 3, n))
    ema_dn = any((not up[i]) and up[i - 1] for i in range(n - 3, n))
    kx_up = any(K[i] > Dv[i] and K[i - 1] <= Dv[i - 1] for i in range(n - 2, n))
    kx_dn = any(K[i] < Dv[i] and K[i - 1] >= Dv[i - 1] for i in range(n - 2, n))
    buy_t, sell_t = kx_up and min(K[-3:]) < 20, kx_dn and max(K[-3:]) > 80
    trend_up, kk = up[-1], K[-1]
    if trend_up and (buy_t or (ema_up and kk < 80)):
        sig = "BELI"
    elif (not trend_up) and (sell_t or (ema_dn and kk > 20)):
        sig = "JUAL"
    elif trend_up and kk > 80:
        sig = "WASPADA"
    elif (not trend_up) and kk < 20:
        sig = "PANTAU"
    else:
        sig = "TAHAN" if trend_up else "HINDARI"
    return {"signal": sig, "trend": "naik" if trend_up else "turun", "ema13": float(e13.iloc[-1]), "ema21": float(e21.iloc[-1]),
            "gap_pct": float((e13.iloc[-1] / e21.iloc[-1] - 1) * 100), "k": round(kk, 1), "d": round(Dv[-1], 1),
            "buy_trigger": bool(buy_t), "sell_trigger": bool(sell_t), "ema_cross_up": bool(ema_up), "ema_cross_down": bool(ema_dn),
            "bar_time": df.index[-1].isoformat(), "close": float(c.iloc[-1])}


def ohlc(df, n: int) -> dict:
    d = df.tail(n)
    r = lambda col: [float(f"{v:.6g}") for v in d[col]]  # noqa: E731  (6 angka penting cukup untuk grafik)
    return {"t": [int(x.timestamp()) for x in d.index], "o": r("open"), "h": r("high"), "l": r("low"), "c": r("close")}


# ---------- pemeriksaan sumber data (untuk status.json) ----------
def probe_sources() -> dict:
    from app.data import coingecko, defillama, derivatives, router

    checks = {
        "harga_kripto": lambda: router.get_ohlcv("crypto", "BTC", "1d").meta.source,
        "harga_idx": lambda: router.get_ohlcv("idx", "IHSG", "1d").meta.source,
        "harga_us": lambda: router.get_ohlcv("us", "SPX", "1d").meta.source,
        "coingecko": lambda: coingecko.global_data().get("source", "ok"),
        "defillama": lambda: defillama.stablecoins().get("source", "ok"),
        "fear_greed": lambda: derivatives.fear_greed().get("source", "ok"),
        "derivatif_btc": lambda: derivatives.snapshot("BTC").get("source", "ok"),
    }
    out = {}
    for name, fn in checks.items():
        try:
            out[name] = {"ok": True, "source": str(fn())[:80]}
        except Exception as e:  # noqa: BLE001
            out[name] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:160]}"}
    return out


def main() -> int:
    t0 = time.time()
    now = datetime.now(WIB)
    pw = os.getenv("DASH_PASSWORD", "").strip()
    tg = bool(os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"))
    status: dict = {"generated_at": now.isoformat(timespec="seconds"), "dash_password_set": bool(pw),
                    "telegram_set": tg, "errors": [], "steps": {}}
    state = load_state(pw)

    if state.get("oi"):
        (WORK / "data" / "oi_snapshots.json").write_text(json.dumps(state["oi"]))

    from sqlalchemy import select

    from app import alerts as al
    from app.analysis import screener
    from app.api import intel
    from app.db import SessionLocal, init_db
    from app.models import AlertEvent, AlertRule, RecommendationRecord

    init_db()
    rules = json.loads((ROOT / "cloud" / "rules.json").read_text())
    watch = json.loads((ROOT / "cloud" / "watchlist.json").read_text())
    with SessionLocal() as db:
        for k, v in (state.get("recs") or {}).items():
            m, s = k.split(":", 1)
            db.add(RecommendationRecord(market=m, symbol=s, recommendation=v["rec"], score=v.get("score"), payload={}))
        for r in rules:
            db.add(AlertRule(market=r["market"], symbol=r["symbol"].upper(), kind=r["kind"], timeframe=r.get("timeframe", "1d"),
                             threshold=r.get("threshold") or {}, active=True, telegram=True,
                             state=(state.get("rules") or {}).get(rkey(r)) or {}))
        db.commit()

    out: dict = {"generated_at": now.isoformat(timespec="seconds")}

    def step(name, fn):
        s = time.time()
        try:
            res = fn()
            status["steps"][name] = {"ok": True, "sec": round(time.time() - s, 1)}
            return res
        except Exception as e:  # noqa: BLE001  satu langkah gagal tidak menghentikan yang lain
            status["steps"][name] = {"ok": False, "sec": round(time.time() - s, 1), "error": f"{type(e).__name__}: {str(e)[:200]}"}
            log.exception("langkah %s gagal", name)
            return None

    status["sources"] = step("probe", probe_sources)

    # 1) Alert berbasis aturan (hanya saat kondisi berubah menjadi terpenuhi)
    with SessionLocal() as db:
        status["alerts"] = step("alerts", lambda: al.evaluate_rules(db))

    # 2) Rekomendasi watchlist (+ alert perubahan rekomendasi)
    recs = []
    with SessionLocal() as db:
        for m, syms in watch.items():
            for s in syms:
                r = step(f"rec:{m}:{s}", lambda m=m, s=s: intel.make_recommendation(db, m, s))
                if r:
                    recs.append({k: r.get(k) for k in ("asset", "price", "recommendation", "decision_reason", "score", "confidence_pct",
                                                       "data_completeness_pct", "entry_area", "stop_loss", "tp1", "tp2", "risk_reward",
                                                       "main_risks", "previous")})
    out["watchlist"] = recs

    # 3) Ringkasan harian sekali sehari setelah 07:30 WIB
    today = now.date().isoformat()
    if (now.hour, now.minute) >= DAILY_AT and state.get("last_daily") != today:
        with SessionLocal() as db:
            p = step("daily", lambda: intel.build_daily(db))
        if p:
            if tg:
                al.send_telegram(intel.daily_telegram_text(p))
            state["last_daily"] = today
            state["daily"] = {"generated_at": p["generated_at"], "headline": p["headline"], "buy": p["buy"][:5], "watch": p["watch"][:5]}
    out["daily"] = state.get("daily")

    # 4) Data dashboard
    with SessionLocal() as db:
        d = step("dashboard", lambda: intel.dashboard(db=db))
    if d:
        for k in ("portfolio", "alerts", "daily", "whale"):
            d.pop(k, None)
        out.update(d)
    scan = {}
    for m in ("crypto", "idx", "us"):
        res = step(f"screener:{m}", lambda m=m: screener.run(m, 40))
        if res:
            scan[m] = [{**{k: r.get(k) for k in ("symbol", "name", "sector", "price", "price_time", "currency", "score", "category",
                                                  "trend", "recommendation", "technical_score", "confidence", "levels", "market_cap",
                                                  "source")},
                        "flags": [f for f, v in (r.get("flags") or {}).items() if v is True],
                        "reasons": (r.get("reasons") or [])[:5], "risks": (r.get("risks") or [])[:4]}
                       for r in (res.get("all") or [])[:40]]
    out["screener"] = scan
    out["rules"] = rules

    # Grafik OHLC (1D ±1 tahun; kripto juga 4 jam ±30 hari) + sinyal EMA 13/21 + Stochastic 5,3,3 (kripto)
    from app.data import router as data_router

    want = {("crypto", "BTC"), ("crypto", "ETH"), ("idx", "IHSG"), ("us", "SPX")}
    want |= {(m, s) for m, syms in watch.items() for s in syms}
    want |= {(m, r["symbol"]) for m, rows in scan.items() for r in rows}
    spark, charts, es = {}, {}, {}

    def load_charts():
        for m, s in sorted(want):
            key = f"{m}:{s}"
            try:
                d1 = data_router.get_ohlcv(m, s, "1d").df
            except Exception:  # noqa: BLE001
                continue
            spark[key] = {"c": [float(f"{v:.6g}") for v in d1["close"].tail(60)]}
            charts[key] = {"1d": ohlc(d1, 365 if m == "crypto" else 260)}
            if m == "crypto":
                sig = {"1d": es_signal(d1)}
                try:
                    d4 = data_router.get_ohlcv(m, s, "4h").df
                    charts[key]["4h"] = ohlc(d4, 180)
                    sig["4h"] = es_signal(d4)
                except Exception:  # noqa: BLE001
                    sig["4h"] = None
                es[key] = sig

    step("charts", load_charts)
    out["series"] = spark
    out["es"] = es
    status["series"] = len(charts)

    # Alert Telegram saat sinyal EMA+Stoch watchlist kripto BERUBAH menjadi BELI atau JUAL
    es_prev = state.get("es_last") or {}
    es_events = []
    for s in watch.get("crypto", []):
        for tf in ("4h", "1d"):
            cur = (es.get(f"crypto:{s}") or {}).get(tf)
            if not cur:
                continue
            k = f"{s}:{tf}"
            if es_prev.get(k) and es_prev[k] != cur["signal"] and cur["signal"] in ("BELI", "JUAL"):
                why = ("Stochastic berbalik naik dari jenuh jual" if cur["buy_trigger"] else "EMA13 baru memotong ke atas EMA21") \
                    if cur["signal"] == "BELI" else \
                    ("Stochastic berbalik turun dari jenuh beli" if cur["sell_trigger"] else "EMA13 baru memotong ke bawah EMA21")
                msg = (f"{'🟢' if cur['signal'] == 'BELI' else '🔴'} {s} {tf.upper()}: sinyal EMA13/21 + Stoch 5,3,3 → {cur['signal']} "
                       f"({why}; %K {cur['k']}, harga {cur['close']:g}). Bukan perintah transaksi.")
                sent = al.send_telegram("🔔 Smart Invest\n" + msg)[0] if tg else False
                es_events.append({"time": now.isoformat(timespec="minutes"), "kind": "ema_stoch", "message": msg, "telegram": bool(sent)})
            es_prev[k] = cur["signal"]
    state["es_last"] = es_prev

    # 5) Riwayat alert (gabung yang baru dengan yang lama, simpan 60 terakhir)
    with SessionLocal() as db:
        new_events = [{"time": e.created_at.astimezone(WIB).isoformat(timespec="minutes"), "kind": e.kind, "message": e.message,
                       "telegram": bool(e.sent_telegram)} for e in db.scalars(select(AlertEvent).order_by(AlertEvent.id.desc()))]
        rule_states = {f"{r.market}:{r.symbol}:{r.kind}:{r.timeframe}": r.state or {} for r in db.scalars(select(AlertRule))}
        last_recs = {}
        for rr in db.scalars(select(RecommendationRecord).order_by(RecommendationRecord.id)):
            last_recs[f"{rr.market}:{rr.symbol}"] = {"rec": rr.recommendation, "score": rr.score}
    new_events = es_events + new_events
    events = (new_events + (state.get("events") or []))[:60]
    out["events"] = events
    status["new_events"] = len(new_events)

    state.update({"rules": rule_states, "recs": last_recs, "events": events, "updated_at": out["generated_at"]})
    oi_file = WORK / "data" / "oi_snapshots.json"
    if oi_file.exists():
        state["oi"] = json.loads(oi_file.read_text())

    status["duration_sec"] = round(time.time() - t0, 1)
    OUT.mkdir(exist_ok=True)
    if pw:
        (OUT / "data.enc").write_text(json.dumps(encrypt(out, pw)))
        (OUT / "charts.enc").write_text(json.dumps(encrypt(charts, pw)))
        (OUT / "state.enc").write_text(json.dumps(encrypt(state, pw)))
    else:
        status["errors"].append("DASH_PASSWORD belum diisi di GitHub Secrets: data dashboard tidak ditulis.")
    (OUT / "status.json").write_text(json.dumps(status, indent=1, ensure_ascii=False, default=str))
    log.info("selesai dalam %.1f dtk; event baru: %d", status["duration_sec"], len(new_events))
    return 0


if __name__ == "__main__":
    sys.exit(main())
