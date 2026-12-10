"""Smart Invest Cloud — dijalankan otomatis oleh GitHub Actions (±tiap 30 menit).

Memakai mesin analisis yang sama dengan aplikasi Smart Invest di laptop, lalu:
  1. memeriksa aturan alert (cloud/rules.json) dan mengirim ke Telegram HANYA saat kondisi baru terpenuhi,
  2. menghitung rekomendasi untuk watchlist (cloud/watchlist.json) + alert bila rekomendasi berubah,
  3. mengirim ringkasan harian sekali sehari setelah 07:30 WIB,
  4. menulis data dashboard TERENKRIPSI ke docs/data.enc (AES-256-GCM, kunci dari DASH_PASSWORD),
  5. menyimpan status alert antar-jalan di state/state.enc (juga terenkripsi).

Secret (GitHub → Settings → Secrets and variables → Actions):
  DASH_PASSWORD        kata sandi dashboard & kunci enkripsi data (wajib)
  TELEGRAM_BOT_TOKEN   token bot Telegram (opsional, untuk alert)
  TELEGRAM_CHAT_ID     chat ID Telegram (opsional, untuk alert)
  COINMARKETCAP_API_KEY, COINGECKO_API_KEY, FINNHUB_API_KEY, ETHERSCAN_API_KEY (opsional)

docs/status.json TIDAK terenkripsi dan sengaja hanya berisi info teknis (waktu, jumlah, status sumber data).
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
    p = ROOT / "state" / "state.enc"
    if not (pw and p.exists()):
        return {}
    try:
        return decrypt(json.loads(p.read_text()), pw)
    except Exception as e:  # kata sandi diganti → mulai dari status kosong
        log.warning("state tidak bisa dibuka (%s); mulai baru", type(e).__name__)
        return {}


def rkey(r: dict) -> str:
    return f"{r['market']}:{r['symbol']}:{r['kind']}:{r.get('timeframe', '1d')}"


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

    # Riwayat harga penutupan (±120 hari) untuk grafik di dashboard — memakai cache data yang sama
    from app.data import router as data_router

    want = {("crypto", "BTC"), ("crypto", "ETH"), ("idx", "IHSG"), ("us", "SPX")}
    want |= {(m, s) for m, syms in watch.items() for s in syms}
    want |= {(m, r["symbol"]) for m, rows in scan.items() for r in rows}
    series = {}
    for m, s in sorted(want):
        try:
            df = data_router.get_ohlcv(m, s, "1d").df.tail(120)
            series[f"{m}:{s}"] = {"t": [int(x.timestamp()) // 86400 for x in df.index],
                                  "c": [round(float(v), 8) for v in df["close"]]}
        except Exception:  # noqa: BLE001
            continue
    out["series"] = series
    status["series"] = len(series)

    # 5) Riwayat alert (gabung yang baru dengan yang lama, simpan 60 terakhir)
    with SessionLocal() as db:
        new_events = [{"time": e.created_at.astimezone(WIB).isoformat(timespec="minutes"), "kind": e.kind, "message": e.message,
                       "telegram": bool(e.sent_telegram)} for e in db.scalars(select(AlertEvent).order_by(AlertEvent.id.desc()))]
        rule_states = {f"{r.market}:{r.symbol}:{r.kind}:{r.timeframe}": r.state or {} for r in db.scalars(select(AlertRule))}
        last_recs = {}
        for rr in db.scalars(select(RecommendationRecord).order_by(RecommendationRecord.id)):
            last_recs[f"{rr.market}:{rr.symbol}"] = {"rec": rr.recommendation, "score": rr.score}
    events = (new_events + (state.get("events") or []))[:60]
    out["events"] = events
    status["new_events"] = len(new_events)

    state.update({"rules": rule_states, "recs": last_recs, "events": events, "updated_at": out["generated_at"]})
    oi_file = WORK / "data" / "oi_snapshots.json"
    if oi_file.exists():
        state["oi"] = json.loads(oi_file.read_text())

    status["duration_sec"] = round(time.time() - t0, 1)
    (ROOT / "state").mkdir(exist_ok=True)
    if pw:
        (ROOT / "docs" / "data.enc").write_text(json.dumps(encrypt(out, pw)))
        (ROOT / "state" / "state.enc").write_text(json.dumps(encrypt(state, pw)))
    else:
        status["errors"].append("DASH_PASSWORD belum diisi di GitHub Secrets: data dashboard tidak ditulis.")
    (ROOT / "docs" / "status.json").write_text(json.dumps(status, indent=1, ensure_ascii=False, default=str))
    log.info("selesai dalam %.1f dtk; event baru: %d", status["duration_sec"], len(new_events))
    return 0


if __name__ == "__main__":
    sys.exit(main())
