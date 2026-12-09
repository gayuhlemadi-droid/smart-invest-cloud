"""Whale tracking on-chain lewat Etherscan API V2 (satu key untuk banyak jaringan EVM).

Aturan sesuai spesifikasi:
- Transfer ke exchange BUKAN bukti penjualan; hanya "potensi tekanan jual".
- Transfer antar-alamat exchange dianggap perpindahan internal dan tidak dihitung sebagai arus.
- Duplikat dicegah dengan kunci unik (chain, tx_hash, log_index).
- Label exchange di bawah adalah ESTIMASI dari daftar alamat publik; setiap alamat dapat
  diverifikasi lewat tautan explorer. Tidak ada klaim identitas pribadi pemilik wallet.
- Bitcoin & Solana belum didukung (butuh penyedia lain).
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import WhaleTransfer
from .base import DataUnavailable
from .http import get_json

log = logging.getLogger("whale")
V2 = "https://api.etherscan.io/v2/api"
CHAINS = {1: ("Ethereum", "https://etherscan.io"), 8453: ("Base", "https://basescan.org"),
          42161: ("Arbitrum", "https://arbiscan.io"), 137: ("Polygon", "https://polygonscan.com"),
          56: ("BNB Chain", "https://bscscan.com")}

# (chain_id, simbol, kontrak, simbol harga, ambang USD)
TOKENS = [
    (1, "USDT", "0xdAC17F958D2ee523a2206206994597C13D831ec7", "USDT", 2_000_000),
    (1, "USDC", "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", "USDC", 2_000_000),
    (1, "WETH", "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2", "ETH", 1_000_000),
    (1, "LINK", "0x514910771AF9Ca656af840dff83E8264EcF986CA", "LINK", 500_000),
    (1, "UNI", "0x1f9840a85d5aF5bf1D1762F925BDADdC4201F984", "UNI", 500_000),
    (1, "AAVE", "0x7Fc66500c84A76Ad7e9c93437bFc5Ac33E2DDaE9", "AAVE", 500_000),
    (1, "LDO", "0x5A98FcBEA516Cf06857215779Fd812CA3beF1B32", "LDO", 300_000),
    (1, "PEPE", "0x6982508145454Ce325dDbE47a25d4ec3d2311933", "PEPE", 500_000),
    (1, "SHIB", "0x95aD61b0a150d79219dCF64E1E6Cc01f0B64C4cE", "SHIB", 500_000),
    (42161, "ARB", "0x912CE59144191C1204E64559FE8253a0e49E6548", "ARB", 300_000),
    (42161, "USDC", "0xaf88d065e77c8cC2239327C5EDb3A432268e5831", "USDC", 1_000_000),
    (8453, "USDC", "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "USDC", 1_000_000),
    (137, "USDC", "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359", "USDC", 500_000),
    (56, "USDT", "0x55d398326f99059fF775485246999027B3197955", "USDT", 1_000_000),
]

# Label ESTIMASI (daftar alamat exchange yang dipublikasikan explorer). Verifikasi lewat tautan explorer.
DEFAULT_LABELS = {
    "0x28c6c06298d514db089934071355e5743bf21d60": "Binance (estimasi)",
    "0x21a31ee1afc51d94c2efccaa2092ad1028285549": "Binance (estimasi)",
    "0xdfd5293d8e347dfe59e90efd55b2956a1343963d": "Binance (estimasi)",
    "0xf977814e90da44bfa03b6295a0616a897441acec": "Binance (estimasi)",
    "0x71660c4005ba85c37ccec55d0c4493e66fe775d3": "Coinbase (estimasi)",
    "0xa9d1e08c7793af67e9d92fe308d5697fb81d3e43": "Coinbase (estimasi)",
    "0x6cc5f688a315f3dc28a7781717a9a798a59fda7b": "OKX (estimasi)",
    "0x77134cbc06cb00b66f4c7e623d5fdbf6777635ec": "Bitfinex (estimasi)",
}


def labels() -> dict[str, str]:
    from ..security import _data_file

    f = _data_file("exchange_labels.json")
    custom = {}
    if f.exists():
        try:
            custom = {k.lower(): v for k, v in json.loads(f.read_text()).items()}
        except ValueError:
            custom = {}
    return {**DEFAULT_LABELS, **custom}


def save_custom_label(address: str, label: str | None) -> None:
    from ..security import _data_file

    f = _data_file("exchange_labels.json")
    data = json.loads(f.read_text()) if f.exists() else {}
    a = address.strip().lower()
    if label:
        data[a] = label.strip()[:60]
    else:
        data.pop(a, None)
    f.write_text(json.dumps(data, indent=1))


def classify(frm: str, to: str, lab: dict[str, str]) -> tuple[str, str | None]:
    fe, te = lab.get(frm.lower()), lab.get(to.lower())
    if fe and te:
        return "internal", f"{fe} → {te}"
    if te:
        return "exchange_inflow", te
    if fe:
        return "exchange_outflow", fe
    return "wallet_transfer", None


def _prices() -> dict[str, float]:
    from . import router

    try:
        rows, _ = router.crypto_markets(250)
    except DataUnavailable:
        rows = []
    p = {r["symbol"]: r["price"] for r in rows if r.get("price")}
    p.update({"USDT": 1.0, "USDC": 1.0})
    return p


def refresh(db: Session, api_key: str) -> dict:
    """Ambil transfer besar terbaru untuk semua token yang dipantau. Aman dipanggil berulang (deduplikasi)."""
    lab, prices = labels(), _prices()
    status, added = [], 0
    for chain, sym, contract, psym, threshold in TOKENS:
        price = prices.get(psym)
        if not price:
            status.append({"chain": CHAINS[chain][0], "token": sym, "ok": False, "error": "harga USD tidak tersedia"})
            continue
        time.sleep(0.25)  # batas paket gratis: 5 permintaan/detik
        try:
            raw = get_json(V2, "Etherscan API V2", params={"chainid": chain, "module": "account", "action": "tokentx",
                                                           "contractaddress": contract, "page": 1, "offset": 200,
                                                           "sort": "desc", "apikey": api_key})
        except DataUnavailable as e:
            status.append({"chain": CHAINS[chain][0], "token": sym, "ok": False, "error": str(e)})
            continue
        if str(raw.get("status")) != "1" or not isinstance(raw.get("result"), list):
            status.append({"chain": CHAINS[chain][0], "token": sym, "ok": False,
                           "error": str(raw.get("result") or raw.get("message"))[:160]})
            continue
        n = 0
        for t in raw["result"]:
            amt = int(t["value"]) / 10 ** int(t.get("tokenDecimal") or 18)
            usd = amt * price
            if usd < threshold:
                continue
            flow, lbl = classify(t["from"], t["to"], lab)
            row = WhaleTransfer(
                chain=CHAINS[chain][0], tx_hash=t["hash"], log_index=int(t.get("logIndex") or 0),
                from_address=t["from"], to_address=t["to"], token=sym, amount=amt, usd_value=usd, flow_type=flow,
                label_source=f"estimate:{lbl}" if lbl else "", confidence=0.6 if lbl else 0.3, source="Etherscan API V2",
                block_time=datetime.fromtimestamp(int(t["timeStamp"]), timezone.utc))
            try:
                with db.begin_nested():
                    db.add(row)
                n += 1
            except IntegrityError:
                pass  # sudah tercatat → tidak dihitung dua kali
        db.commit()
        added += n
        status.append({"chain": CHAINS[chain][0], "token": sym, "ok": True, "new": n})
    return {"added": added, "status": status}


def summary(db: Session, hours: int = 24) -> dict:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = db.scalars(select(WhaleTransfer).where(WhaleTransfer.block_time >= since).order_by(WhaleTransfer.block_time.desc())).all()
    per: dict[str, dict] = {}
    for r in rows:
        k = r.token if r.token not in ("USDT", "USDC") else "Stablecoin"
        d = per.setdefault(k, {"token": k, "inflow_usd": 0.0, "outflow_usd": 0.0, "wallet_usd": 0.0, "count": 0})
        d["count"] += 1
        if r.flow_type == "exchange_inflow":
            d["inflow_usd"] += r.usd_value or 0
        elif r.flow_type == "exchange_outflow":
            d["outflow_usd"] += r.usd_value or 0
        elif r.flow_type == "wallet_transfer":
            d["wallet_usd"] += r.usd_value or 0
    for d in per.values():
        d["net_outflow_usd"] = d["outflow_usd"] - d["inflow_usd"]
    tokens = sorted(per.values(), key=lambda d: -d["net_outflow_usd"])
    explorer = {v[0]: v[1] for v in CHAINS.values()}

    def tx(r: WhaleTransfer) -> dict:
        base = explorer.get(r.chain, "")
        return {"chain": r.chain, "token": r.token, "amount": r.amount, "usd": r.usd_value, "flow": r.flow_type,
                "label": (r.label_source or "").removeprefix("estimate:") or None, "label_is_estimate": bool(r.label_source),
                "from": r.from_address, "to": r.to_address, "tx_hash": r.tx_hash, "time": r.block_time.isoformat(),
                "tx_url": f"{base}/tx/{r.tx_hash}", "confidence": r.confidence, "source": r.source}

    return {
        "hours": hours,
        "tokens": tokens,
        "accumulation_top10": [d for d in tokens if d["token"] != "Stablecoin" and d["net_outflow_usd"] > 0][:10],
        "buy_alerts": [tx(r) for r in rows if r.flow_type == "exchange_outflow"][:20],
        "sell_alerts": [tx(r) for r in rows if r.flow_type == "exchange_inflow"][:20],
        "feed": [tx(r) for r in rows if r.flow_type != "internal"][:60],
        "net_flow_usd": sum(d["net_outflow_usd"] for d in tokens if d["token"] != "Stablecoin"),
        "stablecoin_net_to_exchange_usd": -per.get("Stablecoin", {}).get("net_outflow_usd", 0.0),
        "notes": [
            "Arus keluar dari exchange = potensi akumulasi; arus masuk ke exchange = potensi tekanan jual. Keduanya BUKAN bukti transaksi jual/beli.",
            "Label exchange adalah estimasi dari daftar alamat publik; klik transaksi untuk memverifikasi di explorer.",
            "Perpindahan antar-alamat exchange dianggap internal dan tidak dihitung.",
            "Bitcoin dan Solana belum dipantau; PnL per wallet butuh penyedia berbayar (Nansen/Arkham).",
        ],
    }
