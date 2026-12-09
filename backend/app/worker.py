"""Proses latar: evaluasi alert, pembaruan whale, ringkasan harian. Dijalankan sebagai layanan terpisah
(`python -m app.worker`) agar tidak berjalan ganda di beberapa worker API."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

from . import alerts
from .db import SessionLocal, init_db
from .security import get_setting

logging.basicConfig(level=logging.INFO, format="%(asctime)s worker %(levelname)s %(message)s")
log = logging.getLogger("worker")
# httpx mencatat URL lengkap per request; URL Telegram memuat token bot → jangan pernah masuk log.
for _n in ("httpx", "httpcore"):
    logging.getLogger(_n).setLevel(logging.WARNING)
WIB = timezone(timedelta(hours=7))
DAILY_AT = (7, 30)  # 07:30 WIB


def _has_daily(day: str) -> bool:
    from sqlalchemy import select

    from .models import DailySummary

    with SessionLocal() as db:
        return db.scalar(select(DailySummary.id).where(DailySummary.day == day)) is not None


def main() -> None:
    init_db()
    last = {"alerts": 0.0, "whale": 0.0, "daily": ""}
    log.info("Worker berjalan: alert tiap 5 menit, whale tiap 10 menit, ringkasan harian %02d:%02d WIB", *DAILY_AT)
    while True:
        now = time.time()
        try:
            if now - last["alerts"] >= 300:
                with SessionLocal() as db:
                    log.info("alert: %s", alerts.evaluate_rules(db))
                last["alerts"] = now
            key = get_setting("ETHERSCAN_API_KEY")
            if key and now - last["whale"] >= 600:
                from .data import whale

                with SessionLocal() as db:
                    res = whale.refresh(db, key)
                    log.info("whale: %s transfer baru", res["added"])
                    if res["added"]:
                        alerts.on_whale(db, whale.summary(db, 2)["feed"])
                last["whale"] = now
            t = datetime.now(WIB)
            today = t.date().isoformat()
            if (t.hour, t.minute) >= DAILY_AT and last["daily"] != today and not _has_daily(today):
                from .api.intel import build_daily, daily_telegram_text

                with SessionLocal() as db:
                    p = build_daily(db)
                    alerts.send_telegram(daily_telegram_text(p))
                last["daily"] = today
                log.info("ringkasan harian dibuat")
        except Exception as e:  # worker tidak boleh mati karena satu kegagalan
            log.exception("siklus gagal: %s", e)
        time.sleep(30)


if __name__ == "__main__":
    main()
