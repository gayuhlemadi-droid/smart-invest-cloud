"""Pemantau cepat di VPS (layanan smartinvest-fast).

Harga Futures live dari WebSocket publik OKX (detik) dibandingkan dengan rencana setup Tier 1 hasil screening terbaru
(out/data.enc, didekripsi dengan DASH_PASSWORD). Alert Telegram langsung dikirim saat:
  📍 harga masuk area entry (menyentuh level alert di depan zona demand/supply),
  🎯 trigger entry muncul di candle 15 menit / 1 jam yang BARU tutup (rejection, engulfing, BoS minor, volume spike, The Grab).
Tiap setup hanya diberi tahu sekali (status di .fast_state.json). Bukan perintah transaksi.
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx
import pandas as pd
import websockets
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
import sop  # noqa: E402  (fungsi trigger yang sama dengan screening)
import news  # noqa: E402  (kondisi berita & guncangan pasar)
import wallets  # noqa: E402  (pelacak wallet whale, dikelola lewat perintah Telegram)

PW = os.environ.get("DASH_PASSWORD", "")
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHATS = [c for c in re.split(r"[,;\s]+", os.environ.get("TELEGRAM_CHAT_ID", "")) if c]
STATE_F = ROOT / ".fast_state.json"
OKX_WS = "wss://ws.okx.com:8443/ws/v5/public"
OKX = "https://www.okx.com"
CODE = [Path(__file__), ROOT / "cloud" / "wallets.py"]  # bila salah satu berubah → restart
SELF_MTIME = [p.stat().st_mtime for p in CODE]
PLANS: dict[str, dict] = {}
PRICE: dict[str, float] = {}
TOUCHED: dict[str, float] = {}  # simbol → waktu terakhir harga di area entry
BERITA = {"txt": ""}  # peringatan berita untuk pesan entry (kosong bila normal)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def decrypt(env: dict, pw: str):
    salt, iv, ct = (base64.b64decode(env[k]) for k in ("salt", "iv", "ct"))
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=env["iter"]).derive(pw.encode())
    raw = AESGCM(key).decrypt(iv, ct, None)
    return json.loads(gzip.decompress(raw) if env.get("gzip") else raw)


def load_state() -> dict:
    try:
        return json.loads(STATE_F.read_text())
    except Exception:  # noqa: BLE001
        return {}


STATE = load_state()


def save_state():
    keep = dict(sorted(STATE.items(), key=lambda kv: kv[1])[-500:])
    STATE.clear(); STATE.update(keep)
    STATE_F.write_text(json.dumps(STATE))


async def tg(text: str):
    if not (TOKEN and CHATS):
        return log("TG (tidak dikirim):", text[:120])
    async with httpx.AsyncClient(timeout=20) as c:
        for chat in CHATS:
            try:
                await c.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={"chat_id": chat, "text": text[:4000]})
            except Exception as e:  # noqa: BLE001  (token tidak pernah dicetak)
                log("TG gagal:", type(e).__name__)


def once(key: str) -> bool:
    if key in STATE:
        return False
    STATE[key] = time.time(); save_state(); return True


def reload_plans() -> bool:
    try:
        f = ROOT / "live" / "data.enc"  # salinan stabil dari loop.sh (out/ dihapus tiap siklus)
        if not f.exists():
            f = ROOT / "out" / "data.enc"
        d = decrypt(json.loads(f.read_text()), PW)
    except Exception as e:  # noqa: BLE001
        log("rencana belum bisa dibaca:", type(e).__name__); return False
    rows = (d.get("sop") or {}).get("rows") or []
    new = {r["symbol"]: r for r in rows if r.get("tier") == 1 and r.get("plan") and r.get("side") in ("bullish", "bearish")}
    n = news.ringkas((d.get("sop") or {}).get("news"))
    BERITA["txt"] = f"{n}\n" if n else ""
    changed = set(new) != set(PLANS)
    PLANS.clear(); PLANS.update(new)
    return changed


def side_txt(r):
    return "LONG" if r["side"] == "bullish" else "SHORT"


async def on_price(sym: str, p: float):
    PRICE[sym] = p
    r = PLANS.get(sym)
    if not r:
        return
    pl = r["plan"]
    bull = r["side"] == "bullish"
    hit = p <= pl["alert"] if bull else p >= pl["alert"]
    gone = p < pl["sl"] if bull else p > pl["sl"]
    if hit and not gone:
        TOUCHED[sym] = time.time()
        if once(f"zone:{sym}:{pl['zone_lo']}:{pl['zone_hi']}"):
            await tg(f"📍 {sym} MASUK AREA ENTRY {side_txt(r)} — harga live {p:g}\n"
                     f"Zona {pl['zone_lo']:g}–{pl['zone_hi']:g} · SL {pl['sl']:g} · TP1 {pl['tp1']:g} · TP2 {pl['tp2']:g} · R:R 1:{pl['rr']}\n"
                     f"{BERITA['txt']}Tunggu trigger candle 15M/1J tutup (rejection/engulfing/BoS minor) sebelum entry.\nBukan perintah transaksi.")


async def candles(c: httpx.AsyncClient, sym: str, bar: str):
    j = (await c.get(f"{OKX}/api/v5/market/candles", params={"instId": f"{sym}-USDT-SWAP", "bar": bar, "limit": 100})).json()
    rows = [x for x in j.get("data") or [] if len(x) > 8 and x[8] == "1"]
    df = pd.DataFrame([[int(x[0]), *map(float, x[1:6])] for x in rows], columns=["t", "open", "high", "low", "close", "volume"])
    df.index = pd.to_datetime(df.pop("t"), unit="ms", utc=True)
    return df.sort_index()


async def trigger_loop():
    last = {}
    async with httpx.AsyncClient(timeout=20) as c:
        while True:
            now = time.time()
            for tf, sec, bar in (("15M", 900, "15m"), ("1J", 3600, "1H")):
                slot = int(now // sec)
                if last.get(tf) == slot or now - slot * sec < 8:  # tunggu 8 detik setelah candle tutup
                    continue
                last[tf] = slot
                for sym, r in list(PLANS.items()):
                    if now - TOUCHED.get(sym, 0) > 3 * 3600:  # hanya koin yang 3 jam terakhir menyentuh area entry
                        continue
                    try:
                        df = await candles(c, sym, bar)
                    except Exception as e:  # noqa: BLE001
                        log("candle", sym, tf, type(e).__name__); continue
                    pl = r["plan"]
                    trig = [t for t in sop.triggers(df, r["side"], {"lo": pl["zone_lo"], "hi": pl["zone_hi"]}, (r.get("st4") or {}).get("atr") or 0) if t["ago"] == 0]
                    if trig and once(f"trig:{sym}:{tf}:{trig[0]['t']}"):
                        await tg(f"🎯 {sym} SIAP ENTRY {side_txt(r)} — trigger {tf} baru tutup: {'; '.join(t['name'] for t in trig[:2])}\n"
                                 f"Harga {PRICE.get(sym, r['price']):g} · Entry ±{pl['entry']:g} · SL {pl['sl']:g} · TP1 {pl['tp1']:g} · TP2 {pl['tp2']:g} · R:R 1:{pl['rr']}\n"
                                 f"{BERITA['txt']}Hitung ukuran posisi dulu (risiko 1–2% modal). Bukan perintah transaksi.")
                    await asyncio.sleep(0.3)
            await asyncio.sleep(5)


async def ws_loop():
    while True:
        syms = sorted(PLANS)
        if not syms:
            await asyncio.sleep(20); continue
        try:
            async with websockets.connect(OKX_WS, ping_interval=None, open_timeout=20) as ws:
                await ws.send(json.dumps({"op": "subscribe", "args": [{"channel": "tickers", "instId": f"{s}-USDT-SWAP"} for s in syms]}))
                log("WebSocket OKX tersambung:", ", ".join(syms))
                while sorted(PLANS) == syms:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=25)
                    except asyncio.TimeoutError:
                        await ws.send("ping"); continue
                    if msg == "pong":
                        continue
                    d = json.loads(msg)
                    for x in d.get("data") or []:
                        if x.get("instId", "").endswith("-USDT-SWAP") and x.get("last"):
                            await on_price(x["instId"][:-10], float(x["last"]))
        except Exception as e:  # noqa: BLE001
            log("WebSocket terputus:", type(e).__name__); await asyncio.sleep(5)


async def housekeeping():
    first = True
    while True:
        if [p.stat().st_mtime for p in CODE] != SELF_MTIME:  # kode diperbarui → keluar, systemd menyalakan ulang
            log("kode berubah, restart"); os._exit(0)
        if reload_plans() or first:
            log("rencana Tier 1:", ", ".join(sorted(PLANS)) or "–")
        if first:
            first = False
            STATE.setdefault("_boot_msg", time.time()); save_state()  # pesan aktif sudah dikirim saat pemasangan
            if time.time() - STATE["_boot_msg"] > 86400:  # pesan aktif maks. 1×/hari (restart karena update kode tidak dikirim)
                STATE["_boot_msg"] = time.time(); save_state()
                await tg(f"✅ Smart Invest VPS aktif — memantau {len(PLANS)} setup Tier 1 secara live (detik).")
            else:
                log("aktif — memantau", len(PLANS), "setup Tier 1")
        await asyncio.sleep(60)


async def tg_poll(tr):
    """Perintah Telegram (/lacak, /hapus, /wallet) — hanya dari chat ID yang terdaftar di VPS."""
    if not (TOKEN and CHATS):
        return
    off = STATE.get("_tg_offset", 0)
    async with httpx.AsyncClient(timeout=40) as c:
        while True:
            try:
                j = (await c.get(f"https://api.telegram.org/bot{TOKEN}/getUpdates", params={"offset": off, "timeout": 25})).json()
                for u in j.get("result") or []:
                    off = u["update_id"] + 1
                    msg = u.get("message") or {}
                    chat, text = str((msg.get("chat") or {}).get("id", "")), msg.get("text") or ""
                    if chat not in CHATS or not text.startswith("/"):
                        continue
                    try:
                        resp = tr.command(text)
                    except Exception as e:  # noqa: BLE001
                        resp = f"Perintah gagal: {type(e).__name__}"
                    if resp:
                        await c.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={"chat_id": chat, "text": resp[:4000],
                                                                                              "disable_web_page_preview": True})
                if STATE.get("_tg_offset") != off:
                    STATE["_tg_offset"] = off; save_state()
            except Exception as e:  # noqa: BLE001  (token tidak pernah dicetak)
                log("Telegram getUpdates:", type(e).__name__); await asyncio.sleep(10)


async def main():
    if not PW:
        sys.exit("DASH_PASSWORD belum diisi")
    tr = wallets.Tracker(ROOT, tg, log)
    await asyncio.gather(housekeeping(), ws_loop(), trigger_loop(), tr.loop(), tg_poll(tr))


if __name__ == "__main__":
    asyncio.run(main())
