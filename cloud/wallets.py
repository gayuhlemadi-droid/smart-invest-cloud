"""Pelacak wallet whale / orang lain (dijalankan di VPS oleh cloud/fast.py).

Wallet dikelola lewat perintah Telegram (hanya dari chat ID yang terdaftar):
  /lacak <alamat> [nama] [min_usd]   mulai melacak (jaringan dikenali otomatis dari bentuk alamat)
  /lacak <alamat> base|arb|polygon …  alamat 0x di jaringan lain (default Ethereum)
  /hapus <alamat atau nama>          berhenti melacak
  /wallet                            daftar wallet + 3 transfer terakhir
Transfer MASUK/KELUAR dengan nilai ≥ min_usd (default $100.000) dikirim ke Telegram dan tampil di dashboard (tab Wallet).
Data wallet disimpan di VPS (.wallets.json, tidak masuk git) dan ikut dienkripsi di data dashboard.

Sumber data gratis tanpa API key: mempool.space (BTC), Blockscout (Ethereum/Base/Arbitrum/Polygon),
TronGrid (TRON/TRC-20), RPC publik Solana. Harga: Binance (stablecoin = $1; token EVM memakai kurs Blockscout).
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path

import httpx

EVM = {  # kode → (nama, API Blockscout, explorer tx, koin native)
    "eth": ("Ethereum", "https://eth.blockscout.com", "https://etherscan.io/tx/", "ETH"),
    "base": ("Base", "https://base.blockscout.com", "https://basescan.org/tx/", "ETH"),
    "arb": ("Arbitrum", "https://arbitrum.blockscout.com", "https://arbiscan.io/tx/", "ETH"),
    "polygon": ("Polygon", "https://polygon.blockscout.com", "https://polygonscan.com/tx/", "POL"),
}
NAMES = {"btc": "Bitcoin", "tron": "TRON", "sol": "Solana", **{k: v[0] for k, v in EVM.items()}}
TXURL = {"btc": "https://mempool.space/tx/", "tron": "https://tronscan.org/#/transaction/", "sol": "https://solscan.io/tx/",
         **{k: v[2] for k, v in EVM.items()}}
STABLE = {"USDT", "USDC", "DAI", "FDUSD", "USDE", "TUSD", "PYUSD", "USDD", "USDC.E", "USDT0", "USD1"}
SOL_MINT = {"EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT",
            "So11111111111111111111111111111111111111112": "SOL"}
DEFAULT_MIN = 100_000
UA = {"user-agent": "SmartInvest/1.0 (pelacak wallet pribadi)"}


def detect(addr: str, hint: str = "") -> str | None:
    a = addr.strip()
    if re.fullmatch(r"0x[0-9a-fA-F]{40}", a):
        return hint if hint in EVM else "eth"
    if re.fullmatch(r"(bc1[02-9ac-hj-np-z]{11,71}|[13][1-9A-HJ-NP-Za-km-z]{25,34})", a):
        return "btc"
    if re.fullmatch(r"T[1-9A-HJ-NP-Za-km-z]{33}", a):
        return "tron"
    if re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", a):
        return "sol"
    return None


def short(a: str) -> str:
    return a if not a or len(a) < 14 else f"{a[:6]}…{a[-4:]}"


def fmt_usd(v: float) -> str:
    if v >= 1e9:
        return f"${v / 1e9:.2f} M".replace(".", ",")
    if v >= 1e6:
        return f"${v / 1e6:.2f} jt".replace(".", ",")
    return f"${v:,.0f}".replace(",", ".")


def fmt_amt(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".") if v >= 1000 else f"{v:.4g}"


class Tracker:
    def __init__(self, root: Path, send, log):
        self.f = root / ".wallets.json"
        self.send, self.log = send, log
        try:
            self.d = json.loads(self.f.read_text())
        except Exception:  # noqa: BLE001
            self.d = {}
        self.d.setdefault("wallets", [])
        self.d.setdefault("events", [])
        self.d.setdefault("seen", {})
        self.d.setdefault("removed", [])  # wallet bawaan yang dihapus pengguna (tidak ditambahkan lagi)
        self.prices: dict[str, float] = {}
        self.p_at = 0.0
        self.preset_f, self.preset_m = root / "cloud" / "whales.json", None
        self.load_presets()

    def load_presets(self):
        """Wallet besar bawaan dari cloud/whales.json (dibaca ulang bila file berubah)."""
        try:
            m = self.preset_f.stat().st_mtime
            if m == self.preset_m:
                return
            self.preset_m = m
            pre = json.loads(self.preset_f.read_text()).get("wallets") or []
        except Exception:  # noqa: BLE001
            return
        have = {w["key"] for w in self.d["wallets"]}
        for p in pre:
            key = f"{p['chain']}:{p['addr']}"
            if key in have or key in self.d["removed"] or p["chain"] not in NAMES:
                continue
            self.d["wallets"].append({"key": key, "addr": p["addr"], "chain": p["chain"], "name": p["name"][:30],
                                      "min_usd": int(p.get("min_usd") or DEFAULT_MIN), "group": p.get("group", ""),
                                      "preset": True, "added": int(time.time())})
        self.save()

    # ---------- penyimpanan ----------
    def save(self):
        self.d["events"] = self.d["events"][:100]
        self.d["seen"] = {k: v[-300:] for k, v in self.d["seen"].items() if any(w["key"] == k for w in self.d["wallets"])}
        tmp = self.f.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.d, ensure_ascii=False))
        tmp.replace(self.f)

    def find(self, q: str):
        q = q.strip().lower()
        return [w for w in self.d["wallets"] if w["addr"].lower() == q or w["name"].lower() == q]

    # ---------- harga ----------
    async def price(self, c: httpx.AsyncClient, sym: str) -> float | None:
        s = sym.upper().replace("WETH", "ETH").replace("WBTC", "BTC").replace("WSOL", "SOL").replace("MATIC", "POL")
        if s in STABLE:
            return 1.0
        if time.time() - self.p_at > 300:
            try:
                j = (await c.get("https://data-api.binance.vision/api/v3/ticker/price")).json()
                self.prices = {x["symbol"][:-4]: float(x["price"]) for x in j if x["symbol"].endswith("USDT")}
                self.p_at = time.time()
            except Exception as e:  # noqa: BLE001
                self.log("harga wallet gagal:", type(e).__name__)
        return self.prices.get(s)

    # ---------- pengambilan transfer per jaringan (hasil: daftar dict id, t, dir, amt, sym, usd, cp) ----------
    async def fetch(self, c: httpx.AsyncClient, w: dict) -> list[dict]:
        ch, a = w["chain"], w["addr"]
        if ch == "btc":
            return await self._btc(c, a)
        if ch in EVM:
            return await self._evm(c, ch, a)
        if ch == "tron":
            return await self._tron(c, a)
        if ch == "sol":
            return await self._sol(c, a)
        return []

    async def _btc(self, c, a):
        txs = (await c.get(f"https://mempool.space/api/address/{a}/txs")).json()
        px, out = await self.price(c, "BTC"), []
        for tx in txs[:25]:
            vin = sum(v["prevout"]["value"] for v in tx.get("vin", []) if (v.get("prevout") or {}).get("scriptpubkey_address") == a)
            vout = sum(v["value"] for v in tx.get("vout", []) if v.get("scriptpubkey_address") == a)
            net = (vout - vin) / 1e8
            if not net:
                continue
            cps = [v.get("scriptpubkey_address") for v in tx.get("vout", []) if v.get("scriptpubkey_address") not in (a, None)] if net < 0 else \
                  [(v.get("prevout") or {}).get("scriptpubkey_address") for v in tx.get("vin", [])]
            out.append({"id": tx["txid"], "tx": tx["txid"], "t": (tx.get("status") or {}).get("block_time") or int(time.time()),
                        "dir": "MASUK" if net > 0 else "KELUAR", "amt": abs(net), "sym": "BTC",
                        "usd": abs(net) * px if px else None, "cp": next((x for x in cps if x), "")})
        return out

    async def _evm(self, c, ch, a):
        _, api, _, native = EVM[ch]
        al, out = a.lower(), []
        j = (await c.get(f"{api}/api/v2/addresses/{a}/transactions")).json()
        px = await self.price(c, native)
        for tx in (j.get("items") or [])[:25]:
            v = int(tx.get("value") or 0) / 1e18
            if not v or tx.get("status") not in (None, "ok"):
                continue
            fr, to = ((tx.get("from") or {}).get("hash") or "").lower(), ((tx.get("to") or {}).get("hash") or "").lower()
            inn = to == al
            out.append({"id": tx["hash"], "tx": tx["hash"], "t": _ts(tx.get("timestamp")), "dir": "MASUK" if inn else "KELUAR",
                        "amt": v, "sym": native, "usd": v * px if px else None, "cp": fr if inn else to})
        await asyncio.sleep(0.4)
        j = (await c.get(f"{api}/api/v2/addresses/{a}/token-transfers", params={"type": "ERC-20"})).json()
        for it in (j.get("items") or [])[:40]:
            tok, tot = it.get("token") or {}, it.get("total") or {}
            if tok.get("reputation") not in (None, "ok") or (it.get("from") or {}).get("is_scam"):  # token spam / scam
                continue
            try:
                amt = int(tot.get("value") or 0) / 10 ** int(tot.get("decimals") or tok.get("decimals") or 18)
            except (TypeError, ValueError):
                continue
            if not amt:
                continue
            sym = (tok.get("symbol") or "?")[:12]
            rate = tok.get("exchange_rate")
            usd = amt * float(rate) if rate else (amt * p if (p := await self.price(c, sym)) else None)
            fr, to = ((it.get("from") or {}).get("hash") or "").lower(), ((it.get("to") or {}).get("hash") or "").lower()
            h = it.get("transaction_hash") or it.get("tx_hash") or ""
            inn = to == al
            out.append({"id": f"{h}:{it.get('log_index', '')}", "tx": h, "t": _ts(it.get("timestamp")), "dir": "MASUK" if inn else "KELUAR",
                        "amt": amt, "sym": sym, "usd": usd, "cp": fr if inn else to})
        return out

    async def _tron(self, c, a):
        out = []
        j = (await c.get(f"https://api.trongrid.io/v1/accounts/{a}/transactions/trc20", params={"limit": 30})).json()
        for it in j.get("data") or []:
            ti = it.get("token_info") or {}
            amt = int(it.get("value") or 0) / 10 ** int(ti.get("decimals") or 6)
            if not amt:
                continue
            sym = ti.get("symbol") or "?"
            p = await self.price(c, sym)
            inn = it.get("to") == a
            out.append({"id": f"{it['transaction_id']}:{sym}:{it.get('to')}", "tx": it["transaction_id"], "t": int(it.get("block_timestamp", 0) / 1000),
                        "dir": "MASUK" if inn else "KELUAR", "amt": amt, "sym": sym, "usd": amt * p if p else None,
                        "cp": it.get("from") if inn else it.get("to")})
        await asyncio.sleep(0.4)
        j = (await c.get(f"https://api.trongrid.io/v1/accounts/{a}/transactions", params={"limit": 30, "only_confirmed": "true"})).json()
        px = await self.price(c, "TRX")
        for it in j.get("data") or []:
            for ct in (it.get("raw_data") or {}).get("contract") or []:
                if ct.get("type") != "TransferContract":
                    continue
                v = (ct.get("parameter") or {}).get("value") or {}
                amt = int(v.get("amount") or 0) / 1e6
                if not amt:
                    continue
                inn = _tron_b58(v.get("to_address")) == a or v.get("to_address") == a
                out.append({"id": it["txID"], "tx": it["txID"], "t": int(it.get("block_timestamp", 0) / 1000), "dir": "MASUK" if inn else "KELUAR",
                            "amt": amt, "sym": "TRX", "usd": amt * px if px else None,
                            "cp": _tron_b58(v.get("owner_address") if inn else v.get("to_address"))})
        return out

    async def _sol(self, c, a):
        rpc = "https://api.mainnet-beta.solana.com"
        sig = (await c.post(rpc, json={"jsonrpc": "2.0", "id": 1, "method": "getSignaturesForAddress", "params": [a, {"limit": 10}]})).json()
        out, px = [], await self.price(c, "SOL")
        for s in sig.get("result") or []:
            if s.get("err") is not None:
                continue
            key = s["signature"]
            if key in set(self.d["seen"].get(f"sol:{a}", [])):  # transaksi yang sudah diproses tidak diambil ulang
                continue
            await asyncio.sleep(0.5)
            tx = (await c.post(rpc, json={"jsonrpc": "2.0", "id": 1, "method": "getTransaction",
                                          "params": [key, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}]})).json().get("result")
            if not tx:
                continue
            meta, keys = tx.get("meta") or {}, [k.get("pubkey") if isinstance(k, dict) else k for k in tx["transaction"]["message"]["accountKeys"]]
            t = tx.get("blockTime") or int(time.time())
            if a in keys:
                i = keys.index(a)
                d = (meta["postBalances"][i] - meta["preBalances"][i]) / 1e9
                if abs(d) > 0.01:
                    out.append({"id": f"{key}:SOL", "tx": key, "t": t, "dir": "MASUK" if d > 0 else "KELUAR", "amt": abs(d), "sym": "SOL",
                                "usd": abs(d) * px if px else None, "cp": ""})
            pre = {(b.get("mint"), b.get("owner")): float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0) for b in meta.get("preTokenBalances") or []}
            for b in meta.get("postTokenBalances") or []:
                if b.get("owner") != a:
                    continue
                mint = b.get("mint")
                d = float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0) - pre.get((mint, a), 0.0)
                if not d:
                    continue
                sym = SOL_MINT.get(mint, short(mint))
                p = await self.price(c, sym) if mint in SOL_MINT else None
                out.append({"id": f"{key}:{mint}", "tx": key, "t": t, "dir": "MASUK" if d > 0 else "KELUAR", "amt": abs(d), "sym": sym,
                            "usd": abs(d) * p if p else None, "cp": ""})
            self.d["seen"].setdefault(f"sol:{a}", []).append(key)
        return out

    # ---------- siklus pemantauan ----------
    async def check(self, c: httpx.AsyncClient, w: dict, first: bool = False):
        k = w["key"]
        try:
            items = await self.fetch(c, w)
        except Exception as e:  # noqa: BLE001
            self.log("wallet", w["name"], NAMES.get(w["chain"]), "gagal:", type(e).__name__)
            return
        seen = self.d["seen"].setdefault(k, [])
        sset = set(seen)
        new = [x for x in items if x["id"] not in sset]
        seen.extend(x["id"] for x in new)
        w["checked"] = int(time.time())
        if first:  # transaksi lama saat mulai dilacak tidak dikirim
            for x in sorted(new, key=lambda x: x["t"], reverse=True)[:2 if w.get("preset") else 5]:
                self.d["events"].append(self._ev(w, x, sent=False))
            self.d["events"].sort(key=lambda e: e["t"], reverse=True)
            return
        for x in sorted(new, key=lambda x: x["t"]):
            big = x["usd"] is not None and x["usd"] >= w["min_usd"]
            ev = self._ev(w, x, sent=big)
            self.d["events"].insert(0, ev)
            if big:
                await self.send(
                    f"🐋 {w['name']} ({NAMES[w['chain']]}) {'⬇️ MASUK' if x['dir'] == 'MASUK' else '⬆️ KELUAR'} "
                    f"{fmt_amt(x['amt'])} {x['sym']} (~{fmt_usd(x['usd'])})"
                    + (f"\n{'dari' if x['dir'] == 'MASUK' else 'ke'} {short(x['cp'])}" if x.get("cp") else "")
                    + f"\n{TXURL[w['chain']]}{x['tx']}")

    def _ev(self, w, x, sent):
        return {"t": x["t"], "name": w["name"], "chain": w["chain"], "dir": x["dir"], "amt": x["amt"], "sym": x["sym"],
                "usd": x["usd"], "cp": x.get("cp") or "", "url": TXURL[w["chain"]] + x["tx"], "big": bool(sent)}

    async def loop(self, every: int = 60):
        async with httpx.AsyncClient(timeout=25, headers=UA, follow_redirects=True) as c:
            while True:
                self.load_presets()
                for w in list(self.d["wallets"]):
                    if w.get("checked") and time.time() - w["checked"] < (240 if w.get("preset") else 50):
                        continue  # wallet bawaan dicek ±tiap 5 menit, wallet pilihan sendiri ±tiap 1 menit
                    await self.check(c, w, first=not w.get("checked"))
                    await asyncio.sleep(1.5)
                if self.d["wallets"]:
                    self.save()
                await asyncio.sleep(every)

    # ---------- perintah Telegram ----------
    def command(self, text: str) -> str | None:
        p = text.strip().split()
        if not p:
            return None
        cmd = p[0].split("@")[0].lower()
        if cmd in ("/lacak", "/track"):
            if len(p) < 2:
                return "Format: /lacak <alamat> [nama] [min_usd]\nContoh: /lacak 0x28C6…1d60 Binance14 500000\nAlamat 0x di jaringan lain: /lacak <alamat> base Nama"
            addr, rest = p[1], p[2:]
            hint = rest.pop(0).lower() if rest and rest[0].lower() in EVM else ""
            mn = DEFAULT_MIN
            if rest and re.fullmatch(r"[\d.,]+[kKmM]?", rest[-1]):
                v = rest.pop().replace(".", "").replace(",", "")
                mn = int(float(v[:-1]) * (1e3 if v[-1] in "kK" else 1e6)) if v[-1] in "kKmM" else int(v)
            ch = detect(addr, hint)
            if not ch:
                return "Alamat tidak dikenali. Didukung: Bitcoin, Ethereum/Base/Arbitrum/Polygon (0x…), TRON (T…), Solana."
            key = f"{ch}:{addr}"
            name = (" ".join(rest) or short(addr))[:30]
            for w in self.d["wallets"]:
                if w["key"] == key:
                    w.update({"name": name, "min_usd": mn}); self.save()
                    return f"Diperbarui: {name} ({NAMES[ch]}) · alert ≥ {fmt_usd(mn)}"
            if sum(1 for w in self.d["wallets"] if not w.get("preset")) >= 30:
                return "Maksimal 30 wallet. Hapus dulu dengan /hapus <nama>."
            self.d["wallets"].append({"key": key, "addr": addr, "chain": ch, "name": name, "min_usd": mn, "added": int(time.time())})
            self.save()
            return (f"✅ Mulai melacak {name} ({NAMES[ch]}) {short(addr)}\nAlert Telegram bila transfer ≥ {fmt_usd(mn)}. "
                    "Riwayat lama tidak dikirim; transfer baru dicek tiap ±1 menit. Lihat juga tab Wallet di dashboard.")
        if cmd in ("/hapus", "/untrack"):
            if len(p) < 2:
                return "Format: /hapus <alamat atau nama>"
            ws = self.find(" ".join(p[1:]))
            if not ws:
                return "Wallet tidak ditemukan. Ketik /wallet untuk melihat daftar."
            for w in ws:
                self.d["wallets"].remove(w)
                if w.get("preset"):
                    self.d["removed"].append(w["key"])
            self.save()
            return "🗑 Berhenti melacak: " + ", ".join(w["name"] for w in ws)
        if cmd in ("/bawaan", "/preset"):
            self.d["removed"] = []
            self.preset_m = None
            self.load_presets()
            return f"Daftar wallet besar bawaan dipulihkan ({sum(1 for w in self.d['wallets'] if w.get('preset'))} wallet)."
        if cmd in ("/wallet", "/wallets"):
            if not self.d["wallets"]:
                return "Belum ada wallet yang dilacak.\nTambah: /lacak <alamat> [nama] [min_usd]"
            own = [w for w in self.d["wallets"] if not w.get("preset")]
            pre = [w for w in self.d["wallets"] if w.get("preset")]
            lines = [f"• {w['name']} — {NAMES[w['chain']]} {short(w['addr'])} · alert ≥ {fmt_usd(w['min_usd'])}" for w in own]
            if pre:
                lines.append(f"\nWallet besar bawaan ({len(pre)}): " + ", ".join(w["name"] for w in pre)
                             + "\n(bursa: alert ≥ $50 jt · whale/individu: ≥ $5 jt; /hapus <nama> untuk melepas)")
            ev = [e for e in self.d["events"] if e.get("usd")][:3]
            if ev:
                lines.append("\nTerakhir:")
                lines += [f"{e['name']}: {e['dir']} {fmt_amt(e['amt'])} {e['sym']} (~{fmt_usd(e['usd'])})" for e in ev]
            return "🐋 Wallet dilacak\n" + "\n".join(lines)
        if cmd in ("/start", "/bantuan", "/help"):
            return ("Perintah pelacak wallet:\n/lacak <alamat> [nama] [min_usd] — mulai melacak\n/lacak <alamat 0x> base|arb|polygon [nama] — jaringan lain\n"
                    "/hapus <alamat/nama> — berhenti\n/wallet — daftar & transfer terakhir\n/bawaan — pulihkan daftar wallet besar bawaan\nDefault alert ≥ $100.000.")
        return None


def _ts(s) -> int:
    from datetime import datetime
    try:
        return int(datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp())
    except Exception:  # noqa: BLE001
        return int(time.time())


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _tron_b58(h):
    """Alamat TRON heksadesimal (41…) → base58 (T…)."""
    if not h or not re.fullmatch(r"41[0-9a-fA-F]{40}", h):
        return h or ""
    import hashlib
    raw = bytes.fromhex(h)
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    n, s = int.from_bytes(raw, "big"), ""
    while n:
        n, r = divmod(n, 58)
        s = _B58[r] + s
    return s


def load_public(root: Path) -> dict | None:
    """Dipakai run.py: data wallet dari VPS untuk dashboard (None bila fitur belum dipakai / bukan VPS)."""
    try:
        d = json.loads((root / ".wallets.json").read_text())
    except Exception:  # noqa: BLE001
        return None
    ws = sorted(d.get("wallets") or [], key=lambda w: bool(w.get("preset")))  # wallet pilihan sendiri di atas
    return {"wallets": [{k: w.get(k) for k in ("addr", "chain", "name", "min_usd", "checked")}
                        | {"net": NAMES.get(w["chain"], w["chain"]) + (" · bawaan" if w.get("preset") else "")} for w in ws],
            "events": (d.get("events") or [])[:60]}
