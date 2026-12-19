"""Fundamental, narasi, tim & berita untuk tab "Potensi 2×" (dipanggil cloud/moon.py).

Sumber (gratis): CoinGecko /coins/{id} (deskripsi, kategori/sektor, tautan, investor dari kategori "Portfolio"),
DefiLlama (TVL, fee & pendapatan protokol), GitHub API (aktivitas developer; field developer_data CoinGecko
sudah tidak tersedia sejak Agt 2026), Google News RSS (berita 30 hari), dan cloud/teams.json (data tim/pendiri
& jadwal unlock yang dikurasi). Semua bersifat best-effort: sumber yang gagal hanya dilewati.

Prinsip (sesuai riset): fundamental dipakai terutama sebagai FILTER RISIKO (unlock besar, tim bermasalah,
berita hack/hukum), bukan pemilih pemenang — faktor fundamental belum teruji backtest, jadi tidak dicampur
ke skor teknikal kecuali sebagai penalti.
"""
from __future__ import annotations

import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote_plus

import httpx

CG = "https://api.coingecko.com/api/v3"
LL = "https://api.llama.fi"
GH = "https://api.github.com"
ROOT = Path(__file__).resolve().parent
CACHE = Path(os.getenv("MOON_CACHE") or ROOT.parent / ".cache" / "moon")
DETAIL_TTL, GH_TTL, NEWS_TTL = 7 * 86400, 3 * 86400, 5 * 3600
MAX_DETAIL, MAX_GH, MAX_NEWS = int(os.getenv("FUND_MAX_DETAIL", 18)), 15, 40

NOT_NARR = re.compile(r"ecosystem|portfolio|launchpool|launchpad|airdrop|made in|index|holdings|alleged|binance|coinbase|"
                      r"world liberty|gmci|proof of|tokens? \(?ERC|bep-20|erc-20|spl|fan token|halal|tron|ftx|exchange-based|"
                      r"mineable|governance|delisted|parallelized|pump\.fun|alpha|x402|^.{0,3}$", re.I)
NEG = {"hack": ["hack", "exploit", "drained", "stolen", "attack", "vulnerab", "breach"],
       "hukum": ["lawsuit", "sued", "sues", " sec ", "charged", "fraud", "scam", "rug", "probe", "investigat", "arrest", "indict", "settle"],
       "tim": ["steps down", "resign", "depart", "exits", "leaves", "fired", "layoff", "co-founder quits"],
       "delist": ["delist", "suspend", "halt", "outage", "insolv", "bankrupt", "margin call", "default"],
       "jual": ["unlock", "sell-off", "selloff", "dump", "whale sells", "liquidat", "plunge", "crash", "slump"]}
POS = {"produk": ["mainnet", "upgrade", "launch", "testnet", "release", "roadmap", "integrat"],
       "kemitraan": ["partner", "collaborat", "adopt", "join", "selects", "teams up"],
       "listing": ["listing", "lists ", "listed", "etf", "etp", "approval", "approved"],
       "dana": ["raises", "funding", "backed", "invest", "treasury", "buyback", "burn", "acquire"],
       "harga": ["surge", "rally", "soar", "jumps", "gains", "breakout", "record", "all-time high", "climbs"]}
TAG_ID = {"hack": "keamanan", "hukum": "hukum/regulasi", "tim": "perubahan tim", "delist": "gangguan/delisting", "jual": "tekanan jual",
          "produk": "produk/upgrade", "kemitraan": "kemitraan/adopsi", "listing": "listing/ETF", "dana": "pendanaan/buyback", "harga": "reli harga"}
RED = ("hack", "hukum", "tim", "delist")


def _load(name: str) -> dict:
    try:
        return json.loads((CACHE / name).read_text())
    except Exception:  # noqa: BLE001
        return {}


def _save(name: str, obj: dict) -> None:
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = CACHE / (name + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False))
        tmp.replace(CACHE / name)
    except Exception:  # noqa: BLE001
        pass


def _j(c: httpx.Client, url: str, headers=None, **params):
    for k in range(2):
        try:
            r = c.get(url, params=params or None, headers=headers, timeout=40)
            if r.status_code == 429:
                time.sleep(8 * (k + 1))
                continue
            if r.status_code >= 400:
                return None
            return r.json()
        except Exception:  # noqa: BLE001
            time.sleep(2)
    return None


def idn(x, d=1):
    s = f"{x:,.{d}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def usd(v):
    if v is None:
        return "–"
    a = abs(v)
    return f"${idn(v / 1e9, 2)} M" if a >= 1e9 else f"${idn(v / 1e6, 1)} jt" if a >= 1e6 else f"${idn(v, 0)}"


def clip01(x):
    return max(0.0, min(1.0, float(x)))


# ---------------------------------------------------------------- CoinGecko detail (cache 7 hari)
def _clean(html: str) -> str:
    t = re.sub(r"<[^>]+>", "", html or "")
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > 1100:
        cut = t[:1100]
        t = cut[:cut.rfind(". ") + 1] if ". " in cut else cut + "…"
    return t


def cg_details(c: httpx.Client, ids: list[str], errors: list) -> dict:
    cache = _load("cg_detail.json")
    key = os.getenv("COINGECKO_API_KEY", "").strip()
    h = {"x-cg-demo-api-key": key} if key else None
    now, n = time.time(), 0
    for cid in ids:
        if not cid or (cid in cache and now - cache[cid].get("_t", 0) < DETAIL_TTL):
            continue
        if n >= MAX_DETAIL:
            break
        n += 1
        d = _j(c, f"{CG}/coins/{cid}", headers=h, localization="false", tickers="false", market_data="false",
               community_data="false", developer_data="false", sparkline="false")
        time.sleep(1.5 if key else 4.5)
        if not d:
            errors.append(f"CoinGecko detail {cid}")
            continue
        L = d.get("links") or {}
        cats = [x for x in (d.get("categories") or []) if x]
        cache[cid] = {
            "_t": now, "desc": _clean((d.get("description") or {}).get("en", "")), "cats": cats,
            "home": next((u for u in (L.get("homepage") or []) if u), ""), "wp": L.get("whitepaper") or "",
            "x": L.get("twitter_screen_name") or "", "gh": [u for u in ((L.get("repos_url") or {}).get("github") or []) if u][:3],
            "genesis": d.get("genesis_date") or "", "country": d.get("country_origin") or "", "algo": d.get("hashing_algorithm") or "",
            "watch": d.get("watchlist_portfolio_users"), "up": d.get("sentiment_votes_up_percentage"),
        }
    _save("cg_detail.json", cache)
    return cache


# ---------------------------------------------------------------- DefiLlama (TVL, fee, revenue)
def llama(c: httpx.Client, errors: list) -> dict:
    out: dict[str, dict] = {}
    prot = _j(c, f"{LL}/protocols") or []
    if not prot:
        errors.append("DefiLlama protocols")
    slug2g, parent2g = {}, {}
    for p in prot:
        if p.get("gecko_id") and p.get("parentProtocol"):
            parent2g[p["parentProtocol"]] = p["gecko_id"]
    for p in prot:
        g = p.get("gecko_id") or parent2g.get(p.get("parentProtocol") or "")
        if not g:
            continue
        slug2g[p.get("slug")] = g
        slug2g[(p.get("name") or "").lower()] = g
        tvl = p.get("tvl") or 0
        o = out.setdefault(g, {"tvl": 0.0, "_w": 0.0, "cat": p.get("category"), "slug": p.get("slug")})
        o["tvl"] += tvl
        if p.get("change_7d") is not None and tvl:
            o["_w"] += tvl * p["change_7d"]
        if tvl and (not o.get("_top") or tvl > o["_top"]):
            o["_top"], o["cat"], o["slug"] = tvl, p.get("category"), p.get("slug")
    for ch in _j(c, f"{LL}/v2/chains") or []:
        g = ch.get("gecko_id")
        if g:
            o = out.setdefault(g, {"tvl": 0.0, "_w": 0.0, "cat": "Chain"})
            o["tvl"] = max(o["tvl"], ch.get("tvl") or 0)
            o["chain"] = True
            slug2g[(ch.get("name") or "").lower()] = g
    for kind in ("fees", "revenue"):
        q = {"excludeTotalDataChart": "true", "excludeTotalDataChartBreakdown": "true"}
        if kind == "revenue":
            q["dataType"] = "dailyRevenue"
        ov = _j(c, f"{LL}/overview/fees", **q) or {}
        if not ov:
            errors.append(f"DefiLlama {kind}")
        agg: dict[str, list] = {}
        for p in ov.get("protocols") or []:
            g = slug2g.get(p.get("slug")) or slug2g.get((p.get("name") or "").lower()) or slug2g.get((p.get("displayName") or "").lower())
            if not g:
                continue
            a = agg.setdefault(g, [0.0, 0.0])
            a[0] += p.get("total30d") or 0
            a[1] += p.get("total7d") or 0
        for g, (m30, w7) in agg.items():
            o = out.setdefault(g, {"tvl": 0.0, "_w": 0.0})
            o[f"{kind}30"] = m30
            o[f"{kind}7"] = w7
    for o in out.values():
        o["tvl_chg7"] = round(o["_w"] / o["tvl"], 1) if o.get("tvl") and o["_w"] else None
        o.pop("_w", None)
        o.pop("_top", None)
    return out


# ---------------------------------------------------------------- GitHub (cache 3 hari)
def github(c: httpx.Client, urls: dict[str, list], errors: list) -> dict:
    cache = _load("github.json")
    now, n = time.time(), 0
    hdr = {"Accept": "application/vnd.github+json"}
    for sym, lst in urls.items():
        if not lst or (sym in cache and now - cache[sym].get("_t", 0) < GH_TTL):
            continue
        if n >= MAX_GH:
            break
        n += 1
        m = re.match(r"https?://github\.com/([^/#?]+)(?:/([^/#?]+))?", lst[0].strip())
        if not m:
            continue
        own, repo = m.group(1), (m.group(2) or "").removesuffix(".git")
        res = {"_t": now, "url": lst[0]}
        try:
            if repo:
                r = _j(c, f"{GH}/repos/{own}/{repo}", headers=hdr) or {}
                cm = _j(c, f"{GH}/repos/{own}/{repo}/commits", headers=hdr, per_page=100,
                        since=datetime.fromtimestamp(now - 90 * 86400, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"))
                res.update(last=r.get("pushed_at"), stars=r.get("stargazers_count"), commits90=len(cm) if isinstance(cm, list) else None)
            else:
                rs = _j(c, f"{GH}/orgs/{own}/repos", headers=hdr, sort="pushed", per_page=50) or _j(c, f"{GH}/users/{own}/repos", headers=hdr, sort="pushed", per_page=50) or []
                ts = [x.get("pushed_at") for x in rs if isinstance(x, dict) and x.get("pushed_at") and not x.get("fork")]
                lim = datetime.fromtimestamp(now - 30 * 86400, timezone.utc).isoformat()
                res.update(last=max(ts) if ts else None, active30=sum(1 for t in ts if t >= lim[:19]), repos=len(ts),
                           stars=sum(x.get("stargazers_count") or 0 for x in rs if isinstance(x, dict)))
        except Exception as e:  # noqa: BLE001
            errors.append(f"GitHub {sym}: {type(e).__name__}")
        cache[sym] = res
        time.sleep(0.7)
    _save("github.json", cache)
    return cache


def _days_since(iso):
    try:
        return (time.time() - datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()) / 86400
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- berita (Google News RSS, 30 hari)
def _tags(title: str) -> list[str]:
    t = f" {title.lower()} "
    out = [k for k, ws in NEG.items() if any(w in t for w in ws)]
    out += [k for k, ws in POS.items() if any(w in t for w in ws)]
    return out


def news(c: httpx.Client, rows: list[dict], errors: list) -> dict:
    cache = _load("news.json")
    now, n, fails = time.time(), 0, 0
    for r in rows:
        sym = r["symbol"]
        if sym in cache and now - cache[sym].get("_t", 0) < NEWS_TTL:
            continue
        if n >= MAX_NEWS or fails >= 4:
            break
        n += 1
        nm = r["name"]
        q = f'"{nm}" crypto when:30d' if nm.lower() != sym.lower() else f'"{nm}" crypto token when:30d'
        url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-US&gl=US&ceid=US:en"
        try:
            x = c.get(url, timeout=20)
            if x.status_code != 200:
                fails += 1
                continue
            items = []
            for it in ET.fromstring(x.content).iter("item"):
                title = (it.findtext("title") or "").strip()
                src = (it.findtext("source") or "").strip()
                if src and title.endswith(" - " + src):
                    title = title[: -len(src) - 3]
                try:
                    ts = int(parsedate_to_datetime(it.findtext("pubDate") or "").timestamp())
                except Exception:  # noqa: BLE001
                    ts = 0
                if nm.lower().split()[0] not in title.lower() and sym.lower() not in title.lower():
                    continue  # judul tidak menyebut koinnya → kemungkinan tidak relevan
                items.append({"title": title[:180], "src": src[:40], "t": ts, "url": (it.findtext("link") or "")[:400], "tags": _tags(title)})
            items.sort(key=lambda i: i["t"], reverse=True)
            cache[sym] = {"_t": now, "items": items[:12], "n": len(items)}
        except Exception as e:  # noqa: BLE001
            fails += 1
            errors.append(f"berita {sym}: {type(e).__name__}")
        time.sleep(1.2)
    if fails >= 4:
        errors.append("Google News tidak dapat dijangkau (dilewati)")
    for k in list(cache):
        if now - cache[k].get("_t", 0) > 7 * 86400:
            cache.pop(k)
    _save("news.json", cache)
    return cache


# ---------------------------------------------------------------- penggabungan
def _teams() -> dict:
    try:
        return json.loads((ROOT / "teams.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"coins": {}, "unlocks": {}}


def _founder_snip(desc: str) -> str:
    m = re.search(r"([^.]*\b(?:co-?founded|founded|created|developed|launched|built)\b(?:\s+in\s+\d{4})?\s+by\s+[^.]{3,170}\.)", desc or "", re.I)
    return m.group(1).strip() if m else ""


def enrich(rows: list[dict], umap: dict, btc: dict, errors: list) -> dict:
    """Tambahkan r['fund'] ke setiap baris, terapkan penalti risiko ke r['score'], dan kembalikan ringkasan narasi pasar."""
    T = _teams()
    with httpx.Client(headers={"User-Agent": "Mozilla/5.0 (smart-invest)"}, follow_redirects=True) as c:
        det = cg_details(c, [r.get("cg_id") for r in rows], errors)
        try:
            ll = llama(c, errors)
        except Exception as e:  # noqa: BLE001
            ll = {}
            errors.append(f"DefiLlama: {type(e).__name__}")
        gh = github(c, {r["symbol"]: (det.get(r.get("cg_id") or "", {}) or {}).get("gh") for r in rows}, errors)
        nw = news(c, rows, errors)
    # momentum narasi: median perubahan 30 hari per kategori (dari seluruh koin yang detailnya sudah ada)
    by_cat: dict[str, list] = {}
    for u in umap.values():
        dd = det.get(u.get("id") or "")
        if not dd or u.get("chg30") is None:
            continue
        for k in dd.get("cats", []):
            if not NOT_NARR.search(k):
                by_cat.setdefault(k, []).append(u["chg30"])
    med = {k: sorted(v)[len(v) // 2] for k, v in by_cat.items() if len(v) >= 3}
    rank = sorted(med, key=med.get, reverse=True)
    narr_top = [{"k": k, "chg30": round(med[k], 1), "n": len(by_cat[k])} for k in rank[:8]]
    today = datetime.now(timezone.utc).date()
    for r in rows:
        sym, cid = r["symbol"], r.get("cg_id") or ""
        d = det.get(cid) or {}
        L = ll.get(cid) or {}
        tm = (T.get("coins") or {}).get(sym)
        cats = d.get("cats", [])
        sectors = [k for k in cats if not NOT_NARR.search(k)][:5]
        investors = [k.replace(" Portfolio", "") for k in cats if k.endswith("Portfolio")][:8]
        ecos = [k.replace(" Ecosystem", "") for k in cats if k.endswith("Ecosystem")][:5]
        best = max((k for k in sectors if k in med), key=lambda k: med[k], default=None)
        nrank = (rank.index(best) + 1) if best else None
        # tokenomics & unlock
        fdv_mc = r.get("fdv_mc")
        ul = []
        for x in (T.get("unlocks") or {}).get(sym, []):
            try:
                dd_ = (datetime.fromisoformat(x["date"]).date() - today).days
            except Exception:  # noqa: BLE001
                continue
            if 0 <= dd_ <= 120:
                ul.append({**x, "days": dd_})
        ul30 = sum(x["pct"] for x in ul if x["days"] <= 30)
        ul90 = sum(x["pct"] for x in ul if x["days"] <= 90)
        # fee / pendapatan / TVL
        mc = r.get("mc") or 0
        fees30, rev30, tvl = L.get("fees30"), L.get("revenue30"), L.get("tvl") or None
        pf = mc / (fees30 * 12.17) if fees30 and fees30 > 0 and mc else None
        ps = mc / (rev30 * 12.17) if rev30 and rev30 > 0 and mc else None
        mctvl = mc / tvl if tvl and mc else None
        # developer
        g = gh.get(sym) or {}
        gd = _days_since(g.get("last")) if g.get("last") else None
        # berita
        it = (nw.get(sym) or {}).get("items", [])
        cnt: dict[str, int] = {}
        for i in it:
            for k in i["tags"]:
                cnt[k] = cnt.get(k, 0) + 1
        neg = sum(cnt.get(k, 0) for k in NEG)
        pos = sum(cnt.get(k, 0) for k in POS)
        red = [k for k in RED if cnt.get(k)]
        # skor fundamental (rata-rata tertimbang komponen yang datanya ada)
        comp = {}
        if fdv_mc:
            comp["tokenomics"] = (25, clip01((3 - fdv_mc) / 1.8))
        if ul or sym in (T.get("unlocks") or {}):
            comp["unlock"] = (15, clip01(1 - ul90 / 8))
        if pf or mctvl:
            v = clip01((200 - pf) / 190) if pf else clip01((5 - mctvl) / 4.5)
            if L.get("tvl_chg7") is not None:
                v = clip01(v + (0.1 if L["tvl_chg7"] > 5 else -0.1 if L["tvl_chg7"] < -10 else 0))
            comp["nilai"] = (20, v)
        if gd is not None:
            comp["developer"] = (15, 1.0 if gd <= 7 else 0.75 if gd <= 30 else 0.4 if gd <= 90 else 0.15 if gd <= 180 else 0.0)
        if nrank:
            comp["narasi"] = (15, clip01(1 - (nrank - 1) / max(len(rank) - 1, 1)))
        if tm:
            comp["tim"] = (10, {"Tinggi": 1.0, "Sedang": 0.6, "Rendah": 0.15}.get(tm.get("trust"), 0.5))
        if it:
            comp["berita"] = (10, clip01(0.5 + 0.08 * (pos - neg) - 0.2 * len(red)))
        wsum = sum(w for w, _ in comp.values())
        fscore = round(100 * sum(w * v for w, v in comp.values()) / wsum, 0) if wsum else None
        cover = round(100 * wsum / 110)
        # penalti risiko → skor utama
        pen, flags = 0.0, []
        if ul30 >= 5:
            pen += 15; flags.append(f"Unlock besar {idn(ul30, 1)}% suplai dalam 30 hari — riset Keyrock: 90% unlock menekan harga, mulai ±30 hari sebelumnya.")
        elif ul90 >= 2:
            pen += 5; flags.append(f"Unlock {idn(ul90, 1)}% suplai dalam 90 hari ke depan.")
        if tm and tm.get("trust") == "Rendah":
            pen += 6; flags.append("Tingkat kepercayaan tim/pengelola: Rendah.")
        if red:
            pen += 6; flags.append("Judul berita 30 hari menyebut isu " + ", ".join(TAG_ID[k] for k in red) + " (deteksi otomatis) — baca beritanya dulu sebelum masuk.")
        if gd is not None and gd > 180:
            pen += 4; flags.append(f"Tidak ada aktivitas GitHub publik ±{idn(gd, 0)} hari.")
        if pen:
            r["score_tech"] = r["score"]
            r["score"] = round(max(0.0, r["score"] - pen), 1)
            r["label"] = "Tinggi" if r["score"] >= 70 else "Sedang" if r["score"] >= 55 else "Spekulatif" if r["score"] >= 40 else "Rendah"
            r["risks"] = flags + r["risks"]
        # narasi & profil (Bahasa Indonesia)
        pro = []
        if sectors:
            s = f"Sektor/narasi: {', '.join(sectors[:4])}."
            if best:
                s += f" Narasi terkuatnya '{best}' bergerak {idn(med[best], 1)}% (median 30 hari), peringkat {nrank} dari {len(rank)} narasi yang dipantau."
            pro.append(s)
        if d.get("genesis"):
            pro.append(f"Diluncurkan {d['genesis']}" + (f", asal {d['country']}" if d.get("country") else "") + ".")
        if ecos:
            pro.append("Berjalan di ekosistem: " + ", ".join(ecos) + ".")
        if tvl:
            pro.append(f"TVL {usd(tvl)}" + (f" ({'+' if L['tvl_chg7'] > 0 else ''}{idn(L['tvl_chg7'], 1)}% 7 hari)" if L.get("tvl_chg7") is not None else "")
                       + (f", market cap/TVL {idn(mctvl, 2)}×" if mctvl else "") + ".")
        if fees30:
            pro.append(f"Fee 30 hari {usd(fees30)}" + (f", pendapatan protokol {usd(rev30)}" if rev30 else "")
                       + (f" → market cap ÷ fee tahunan ±{idn(pf, 0)}×" if pf else "") + (" (murah)" if pf and pf < 25 else " (mahal)" if pf and pf > 150 else "") + ".")
        elif not tvl:
            pro.append("Tidak ada data TVL/fee di DefiLlama — nilai token belum bisa diukur dari pendapatan (umum untuk L1/memecoin/AI).")
        why_buy, why_not = [], []
        P = r.get("parts", {})
        if P.get("trend", 0) >= 0.7: why_buy.append("Tren mingguan naik (harga di atas EMA 21W yang menanjak).")
        if P.get("rs", 0) >= 0.7: why_buy.append(f"Memimpin pasar: kenaikan 13 minggu {idn(r.get('ret13') or 0, 0)}%, lebih kuat dari {idn(r.get('rs_pct') or 0, 0)}% koin lain.")
        if P.get("breakout", 0) >= 0.8: why_buy.append("Menembus/menempel tertinggi 26 minggu.")
        if P.get("volume", 0) >= 0.7: why_buy.append("Volume & OBV menunjukkan akumulasi.")
        if (r.get("room") or 0) >= 3: why_buy.append(f"ATH masih {idn(r['room'], 1)}× harga — target 2× tidak perlu rekor baru.")
        if fdv_mc and fdv_mc <= 1.3: why_buy.append("Hampir semua token sudah beredar (FDV ≈ market cap) — risiko dilusi kecil.")
        if pf and pf < 40: why_buy.append(f"Valuasi murah terhadap fee nyata (±{idn(pf, 0)}× fee tahunan).")
        if L.get("tvl_chg7") is not None and L["tvl_chg7"] > 5: why_buy.append(f"TVL tumbuh {idn(L['tvl_chg7'], 1)}% dalam 7 hari.")
        if gd is not None and gd <= 14: why_buy.append("Developer aktif (kode diperbarui dalam 2 minggu terakhir).")
        if nrank and nrank <= max(3, len(rank) // 4) and med[best] > 0: why_buy.append(f"Berada di narasi yang sedang memimpin ('{best}').")
        if tm and tm.get("trust") == "Tinggi": why_buy.append("Tim publik dengan rekam jejak kuat.")
        if pos > neg and pos >= 2: why_buy.append(f"Arus berita 30 hari cenderung positif ({pos} positif vs {neg} negatif).")
        if P.get("trend", 1) < 0.4: why_not.append("Tren mingguan belum naik — beli sekarang berarti menebak dasar.")
        if r.get("ext") and r["ext"] > 60: why_not.append(f"Sudah {idn(r['ext'], 0)}% di atas EMA 21W — rawan koreksi.")
        if fdv_mc and fdv_mc > 2: why_not.append(f"FDV {idn(fdv_mc, 1)}× market cap — token terkunci masih banyak.")
        if ul: why_not.append("Jadwal unlock: " + "; ".join(f"{x['date']} {x['note']}" for x in ul[:3]) + ".")
        if pf and pf > 150: why_not.append(f"Valuasi mahal terhadap fee (±{idn(pf, 0)}× fee tahunan).")
        if L.get("tvl_chg7") is not None and L["tvl_chg7"] < -10: why_not.append(f"TVL turun {idn(-L['tvl_chg7'], 1)}% dalam 7 hari.")
        if tm and tm.get("trust") == "Rendah": why_not.append("Kepercayaan tim rendah: " + tm.get("why", ""))
        if not tm and not _founder_snip(d.get("desc", "")): why_not.append("Identitas tim belum terverifikasi di data aplikasi — cek sendiri sebelum membeli.")
        if red: why_not.append("Ada berita " + ", ".join(TAG_ID[k] for k in red) + " dalam 30 hari terakhir.")
        if (r.get("vol24") or 0) < 8e6: why_not.append("Likuiditas tipis — mudah digerakkan, sulit keluar di harga bagus.")
        if not btc.get("bull"): why_not.append("Pasar secara umum lemah (BTC di bawah rata-rata 200 hari) — altcoin cenderung ikut turun.")
        # kesimpulan
        pl = r.get("plan", {})
        severe = ul30 >= 5 or (tm and tm.get("trust") == "Rendah") or sum(cnt.get(k, 0) for k in RED) >= 2
        if severe:
            concl = "TUNDA / HATI-HATI: teknikal mungkin menarik, tetapi ada risiko fundamental yang serius (lihat daftar risiko). Lebih aman menunggu risiko itu lewat."
        elif r["score"] >= 60 and len(why_buy) >= max(3, len(why_not)):
            concl = f"LAYAK DIPERTIMBANGKAN (porsi kecil): alasan beli lebih banyak dari alasan menahan diri. Masuk hanya di zona beli, batal bila penutupan mingguan di bawah level batal."
        elif r["score"] >= 45:
            concl = "PANTAU: sebagian faktor sudah mendukung, tetapi belum lengkap. Tunggu konfirmasi (penutupan mingguan di atas EMA 21W / breakout dengan volume)."
        else:
            concl = "BELUM: faktor pendukung masih lemah; simpan di watchlist."
        nws = [{"title": i["title"], "src": i["src"], "t": i["t"], "url": i["url"], "tags": [TAG_ID[k] for k in i["tags"]],
                "neg": any(k in NEG for k in i["tags"])} for i in it[:8]]
        top_tags = sorted(cnt, key=cnt.get, reverse=True)[:4]
        nsum = (f"{(nw.get(sym) or {}).get('n', len(it))} berita relevan dalam 30 hari. Tema dominan: "
                + (", ".join(f"{TAG_ID[k]} ({cnt[k]})" for k in top_tags) if top_tags else "umum/tanpa tema khusus")
                + f". Nada: {'cenderung positif' if pos > neg + 1 else 'cenderung negatif' if neg > pos + 1 else 'campuran/netral'} ({pos} positif, {neg} negatif)."
                ) if it else ""
        r["fund"] = {
            "score": fscore, "cover": cover, "comp": {k: round(v, 2) for k, (w, v) in comp.items()},
            "sectors": sectors, "best": best, "best_chg30": round(med[best], 1) if best else None, "nrank": nrank, "ncount": len(rank),
            "investors": investors, "ecos": ecos, "profile": pro, "desc": d.get("desc", ""), "founder_snip": _founder_snip(d.get("desc", "")),
            "links": {"home": d.get("home", ""), "x": d.get("x", ""), "gh": (d.get("gh") or [""])[0], "wp": d.get("wp", ""), "cg": cid},
            "tvl": tvl, "tvl_chg7": L.get("tvl_chg7"), "fees30": fees30, "rev30": rev30, "pf": round(pf, 1) if pf else None,
            "ps": round(ps, 1) if ps else None, "mctvl": round(mctvl, 2) if mctvl else None, "llcat": L.get("cat"),
            "dev": {"days": round(gd) if gd is not None else None, "commits90": g.get("commits90"), "active30": g.get("active30"),
                    "repos": g.get("repos"), "stars": g.get("stars"), "url": g.get("url")},
            "team": tm, "unlocks": ul, "ul30": round(ul30, 2), "ul90": round(ul90, 2),
            "news": nws, "news_sum": nsum, "pen": pen, "why_buy": why_buy, "why_not": why_not, "concl": concl,
            "has_detail": bool(d),
        }
    return {"narr_top": narr_top, "detail_cached": len(det), "news_cached": len(nw), "llama": len(ll)}
