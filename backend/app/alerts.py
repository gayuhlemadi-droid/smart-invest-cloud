"""TAHAP 11 — Alert & Notifikasi (Telegram + dalam aplikasi).

Setiap aturan hanya memicu notifikasi saat kondisinya BERUBAH menjadi benar (tidak spam).
Evaluasi dijalankan oleh proses worker terpisah (lihat worker.py).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .data import derivatives, router
from .data.base import DataUnavailable
from .models import AlertEvent, AlertRule
from .security import get_setting

log = logging.getLogger("alerts")

KINDS = {
    "price_above": "Harga di atas level", "price_below": "Harga di bawah level",
    "entry_zone": "Harga masuk area entry (Standard TA)", "ema_cross": "EMA 13/21 crossover",
    "rsi_extreme": "RSI 14 masuk area ekstrem", "rec_change": "Rekomendasi berubah",
    "funding_extreme": "Funding rate ekstrem", "oi_spike": "Open interest naik tajam",
    "whale_tx": "Transaksi whale besar", "breakout": "Breakout terkonfirmasi",
}


def send_telegram(text: str) -> tuple[bool, str]:
    """Kirim ke satu atau beberapa chat ID. TELEGRAM_CHAT_ID boleh berisi beberapa ID dipisah koma/spasi
    (mis. "7718397521, 123456789"). Penerima wajib sudah menekan Start di bot. Berhasil bila minimal satu terkirim."""
    tok, raw = (get_setting("TELEGRAM_BOT_TOKEN") or "").strip(), (get_setting("TELEGRAM_CHAT_ID") or "").strip()
    chats = [c for c in re.split(r"[,;\s]+", raw) if c]
    if not tok or not chats:
        return False, "Telegram belum dikonfigurasi."
    sent, errs = 0, []
    for i, chat in enumerate(chats, 1):
        try:
            r = httpx.post(f"https://api.telegram.org/bot{tok}/sendMessage", timeout=15,
                           json={"chat_id": chat, "text": text[:3900], "disable_web_page_preview": True})
            if r.status_code == 200 and r.json().get("ok"):
                sent += 1
            else:
                errs.append(f"penerima {i}: HTTP {r.status_code}")
        except httpx.HTTPError as e:
            errs.append(f"penerima {i}: {e.__class__.__name__}")
    if sent:
        return True, ("" if not errs else "Sebagian gagal: " + "; ".join(errs))
    return False, "Telegram menolak: " + "; ".join(errs)


def detect_chat_id() -> tuple[str | None, str]:
    """Ambil chat id dari pesan terakhir yang dikirim pengguna ke bot (pengguna kirim /start dulu)."""
    tok = (get_setting("TELEGRAM_BOT_TOKEN") or "").strip()
    if not tok:
        return None, "Isi token bot dulu."
    try:
        r = httpx.get(f"https://api.telegram.org/bot{tok}/getUpdates", timeout=15)
        js = r.json()
    except httpx.HTTPError as e:
        return None, f"Gagal menghubungi Telegram ({type(e).__name__}). Periksa koneksi internet laptop."
    except ValueError:
        return None, f"Jawaban Telegram tidak terbaca (HTTP {r.status_code})."
    if not js.get("ok"):
        desc = js.get("description") or f"HTTP {r.status_code}"
        hint = " Token tidak valid — salin ulang token dari BotFather (tanpa spasi)." if r.status_code in (401, 404) else ""
        return None, f"Telegram menolak: {desc}.{hint}"
    res = js.get("result") or []
    for u in reversed(res):
        chat = ((u.get("message") or {}).get("chat") or {})
        if chat.get("id"):
            return str(chat["id"]), chat.get("first_name") or chat.get("title") or ""
    return None, "Belum ada pesan. Buka bot Anda di Telegram, kirim /start, lalu coba lagi."


def _event(db: Session, rule: AlertRule | None, kind: str, msg: str, data: dict, telegram: bool = True) -> AlertEvent:
    ev = AlertEvent(rule_id=rule.id if rule else None, market=rule.market if rule else "", symbol=rule.symbol if rule else "",
                    kind=kind, message=msg, data=data)
    if telegram and (rule is None or rule.telegram is not False):
        ok, _ = send_telegram("🔔 Smart Invest\n" + msg)
        ev.sent_telegram = ok
    db.add(ev)
    if rule:
        rule.last_fired_at = datetime.now(timezone.utc)
    db.commit()
    return ev


def _condition(rule: AlertRule) -> tuple[bool, str, dict]:
    """Kembalikan (kondisi_benar, pesan, data). Memakai candle yang sudah tutup."""
    th = rule.threshold or {}
    sym, mkt, tf = rule.symbol, rule.market, rule.timeframe or "1d"
    if rule.kind in ("price_above", "price_below"):
        d = router.get_ohlcv(mkt, sym, "15m" if mkt == "crypto" else "1d")
        p, lvl = d.meta.last_price, float(th["level"])
        hit = p >= lvl if rule.kind == "price_above" else p <= lvl
        return hit, f"{sym} {'menembus ke atas' if rule.kind == 'price_above' else 'turun ke bawah'} {lvl:g} (harga {p:g}, {d.meta.source}).", {"price": p}
    if rule.kind in ("entry_zone", "ema_cross", "rsi_extreme", "breakout"):
        from .analysis import kalimasada, standard_ta

        d = router.get_ohlcv(mkt, sym, tf)
        if rule.kind == "ema_cross":
            F = kalimasada.facts(d.df, kalimasada.DEFAULT_PARAMS)
            L = F.iloc[-1]
            if bool(L["ema_golden_cross"]):
                return True, f"{sym} {tf}: EMA 13 memotong ke atas EMA 21 (golden cross) pada candle tertutup.", {"dir": "golden"}
            if bool(L["ema_death_cross"]):
                return True, f"{sym} {tf}: EMA 13 memotong ke bawah EMA 21 (death cross) pada candle tertutup.", {"dir": "death"}
            return False, "", {}
        r = standard_ta.analyze(d.df, tf)
        if rule.kind == "rsi_extreme":
            rsi = (r.get("indicators") or {}).get("rsi14")
            hi, lo = float(th.get("high", 70)), float(th.get("low", 30))
            if rsi is None:
                return False, "", {}
            if rsi >= hi:
                return True, f"{sym} {tf}: RSI 14 = {rsi:.0f} (≥ {hi:g}, overbought).", {"rsi": rsi}
            if rsi <= lo:
                return True, f"{sym} {tf}: RSI 14 = {rsi:.0f} (≤ {lo:g}, oversold).", {"rsi": rsi}
            return False, "", {"rsi": rsi}
        if rule.kind == "breakout":
            bo = r.get("breakout") or {}
            return bool(bo.get("breakout_up")), f"{sym} {tf}: breakout di atas high 20 candle dengan volume (terkonfirmasi candle tutup).", {}
        lv = r.get("levels") or {}
        p = d.meta.last_price
        hit = lv.get("entry_low") is not None and lv["entry_low"] <= p <= lv["entry_high"] * 1.002 and r.get("trend") != "turun"
        return hit, f"{sym}: harga {p:g} masuk area entry {lv.get('entry_low', 0):g}–{lv.get('entry_high', 0):g} (SL {lv.get('stop_loss', 0):g}).", {"price": p}
    if rule.kind in ("funding_extreme", "oi_spike"):
        s = derivatives.snapshot(sym)
        if rule.kind == "funding_extreme":
            fr, lim = s.get("funding_rate_pct"), float(th.get("abs_pct", 0.05))
            if fr is None:
                return False, "", {}
            return abs(fr) >= lim, f"{sym}: funding rate {fr:.3f}%/8 jam (ambang ±{lim:g}%).", {"funding": fr}
        oi, lim = s.get("oi_change_24h_pct"), float(th.get("pct", 15))
        if oi is None:
            return False, "", {}  # butuh ±24 jam riwayat snapshot OI
        return oi >= lim, f"{sym}: open interest naik {oi:.1f}% dalam 24 jam (ambang {lim:g}%).", {"oi_change": oi}
    return False, "", {}


def evaluate_rules(db: Session) -> dict:
    fired, errors = 0, 0
    for rule in db.scalars(select(AlertRule).where(AlertRule.active.is_(True))):
        if rule.kind in ("rec_change", "whale_tx"):
            continue  # dipicu dari proses rekomendasi/whale
        try:
            hit, msg, data = _condition(rule)
        except Exception as e:  # satu aturan bermasalah tidak boleh menghentikan aturan lain
            errors += 1
            db.rollback()
            log.warning("alert %s (%s %s) gagal: %s", rule.id, rule.kind, rule.symbol, e)
            continue
        prev = (rule.state or {}).get("hit", False)
        rule.state = {"hit": bool(hit), **{k: v for k, v in data.items() if isinstance(v, (int, float, str))}}
        rule.last_checked_at = datetime.now(timezone.utc)
        db.commit()
        if hit and not prev:
            _event(db, rule, rule.kind, msg, data)
            fired += 1
    return {"fired": fired, "errors": errors}


def on_recommendation(db: Session, market: str, symbol: str, old: str | None, new: str, score) -> None:
    if not old or old == new:
        return
    rules = db.scalars(select(AlertRule).where(AlertRule.active.is_(True), AlertRule.kind == "rec_change",
                                               AlertRule.symbol.in_([symbol.upper(), "*"]))).all()
    important = old == "BUY" and new in ("WAIT", "SELL", "AVOID")
    if rules or important:
        _event(db, rules[0] if rules else None, "rec_change", f"{symbol}: rekomendasi berubah {old} → {new} (skor {score}).",
               {"old": old, "new": new, "market": market})


def on_whale(db: Session, transfers: list[dict]) -> None:
    rules = db.scalars(select(AlertRule).where(AlertRule.active.is_(True), AlertRule.kind == "whale_tx")).all()
    for rule in rules:
        lim = float((rule.threshold or {}).get("usd", 5_000_000))
        seen = set((rule.state or {}).get("seen", []))
        for t in transfers:
            if t["usd"] >= lim and (rule.symbol in ("*", t["token"])) and t["tx_hash"] not in seen and t["flow"] != "internal":
                arah = {"exchange_inflow": "MASUK ke exchange (potensi jual, belum tentu dijual)",
                        "exchange_outflow": "KELUAR dari exchange (potensi akumulasi)"}.get(t["flow"], "antar-wallet")
                _event(db, rule, "whale_tx", f"🐋 {t['token']} ${t['usd'] / 1e6:,.1f} juta {arah} di {t['chain']}.\n{t['tx_url']}", t)
                seen.add(t["tx_hash"])
        rule.state = {"seen": list(seen)[-300:]}
        db.commit()
