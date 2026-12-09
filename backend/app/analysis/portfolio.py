"""TAHAP 10 — Portofolio & Trading Journal. Posisi dihitung dari jurnal transaksi (FIFO)."""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..data import router
from ..data.base import DataUnavailable
from ..models import JournalEntry


def compute(db: Session, capital: float | None = None) -> dict:
    rows = db.scalars(select(JournalEntry).order_by(JournalEntry.executed_at, JournalEntry.id)).all()
    lots: dict[tuple, deque] = defaultdict(deque)
    closed: list[dict] = []
    fees: dict[tuple, float] = defaultdict(float)
    for r in rows:
        key = (r.market, r.symbol)
        fees[key] += r.fee or 0
        if r.side == "buy":
            lots[key].append({"qty": r.quantity, "price": r.price, "fee": r.fee or 0, "time": r.executed_at, "strategy": r.strategy})
            continue
        qty = r.quantity
        sell_fee_per_unit = (r.fee or 0) / r.quantity if r.quantity else 0
        while qty > 1e-12 and lots[key]:
            lot = lots[key][0]
            take = min(qty, lot["qty"])
            buy_fee = lot["fee"] * take / lot["qty"] if lot["qty"] else 0
            pnl = take * (r.price - lot["price"]) - buy_fee - sell_fee_per_unit * take
            closed.append({"market": r.market, "symbol": r.symbol, "qty": take, "buy_price": lot["price"], "sell_price": r.price,
                           "pnl": pnl, "ret_pct": (r.price / lot["price"] - 1) * 100, "strategy": lot["strategy"] or r.strategy or "-",
                           "opened": lot["time"].isoformat(), "closed": r.executed_at.isoformat()})
            lot["fee"] -= buy_fee
            lot["qty"] -= take
            qty -= take
            if lot["qty"] <= 1e-12:
                lots[key].popleft()
    positions = []
    for (mkt, sym), q in lots.items():
        qty = sum(l["qty"] for l in q)
        if qty <= 1e-12:
            continue
        cost = sum(l["qty"] * l["price"] + l["fee"] for l in q)
        price, ptime, err, cur = None, None, None, ""
        try:
            d = router.get_ohlcv(mkt, sym, "1d")
            price, ptime, cur = d.meta.last_price, d.meta.last_price_time, d.meta.currency
        except DataUnavailable as e:
            err = str(e)
        value = qty * price if price else None
        positions.append({"market": mkt, "symbol": sym, "quantity": qty, "avg_price": cost / qty, "cost": cost,
                          "price": price, "price_time": ptime, "currency": cur, "value": value,
                          "unrealized_pnl": value - cost if value is not None else None,
                          "unrealized_pct": (value / cost - 1) * 100 if value and cost else None, "error": err})
    total_value = sum(p["value"] or p["cost"] for p in positions)
    for p in positions:
        p["allocation_pct"] = (p["value"] or p["cost"]) / total_value * 100 if total_value else None
    # Evaluasi per strategi
    by_strat: dict[str, list] = defaultdict(list)
    for c in closed:
        by_strat[c["strategy"]].append(c)
    strategies = []
    for s, cs in by_strat.items():
        wins = [c for c in cs if c["pnl"] > 0]
        loss = [c for c in cs if c["pnl"] <= 0]
        gl = -sum(c["pnl"] for c in loss)
        strategies.append({"strategy": s, "trades": len(cs), "win_rate": len(wins) / len(cs) * 100,
                           "profit_factor": sum(c["pnl"] for c in wins) / gl if gl > 0 else None,
                           "total_pnl": sum(c["pnl"] for c in cs), "avg_ret_pct": sum(c["ret_pct"] for c in cs) / len(cs)})
    today = datetime.now(timezone.utc).date().isoformat()
    realized_today = sum(c["pnl"] for c in closed if c["closed"][:10] == today)
    # Drawdown dari kurva PnL terealisasi
    eq, peak, mdd = 0.0, 0.0, 0.0
    for c in sorted(closed, key=lambda c: c["closed"]):
        eq += c["pnl"]
        peak = max(peak, eq)
        mdd = min(mdd, eq - peak)
    currencies = sorted({p["currency"] for p in positions if p["currency"]})
    return {
        "positions": sorted(positions, key=lambda p: -(p["value"] or p["cost"])),
        "closed_trades": closed[-100:][::-1],
        "strategies": strategies,
        "totals": {"value": total_value, "cost": sum(p["cost"] for p in positions),
                   "unrealized_pnl": sum(p["unrealized_pnl"] or 0 for p in positions),
                   "realized_pnl": sum(c["pnl"] for c in closed), "realized_today": realized_today,
                   "max_drawdown_realized": mdd, "fees_paid": sum(fees.values()),
                   "exposure_pct": total_value / capital * 100 if capital else None, "capital": capital},
        "mixed_currency_warning": len(currencies) > 1 and f"Posisi memakai beberapa mata uang ({', '.join(currencies)}); total dijumlahkan tanpa konversi kurs.",
        "journal": [{"id": r.id, "market": r.market, "symbol": r.symbol, "side": r.side, "quantity": r.quantity, "price": r.price,
                     "fee": r.fee, "strategy": r.strategy, "reason": r.reason, "executed_at": r.executed_at.isoformat()}
                    for r in rows][::-1][:200],
    }


def holds(db: Session, market: str, symbol: str) -> bool:
    q = 0.0
    for r in db.scalars(select(JournalEntry).where(JournalEntry.market == market, JournalEntry.symbol == symbol.upper())):
        q += r.quantity if r.side == "buy" else -r.quantity
    return q > 1e-12
