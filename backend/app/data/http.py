import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from ..config import settings
from .base import DataUnavailable

_client: httpx.Client | None = None
CACHE_DIR = Path(__file__).resolve().parents[3] / ".cache" / "yahoo"
CLOSED_TTL = 3600  # bursa tutup: ambil ulang paling cepat 1 jam sekali


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            timeout=settings.http_timeout,
            headers={"User-Agent": "Mozilla/5.0 (SmartInvest/1.0)", "Accept": "application/json"},
            follow_redirects=True,
        )
    return _client


def _closed_key(url: str, params: dict | None):
    """Berkas cache untuk data Yahoo milik bursa yang SEDANG TUTUP (harganya tidak berubah); None = selalu ambil baru.
    IDX dianggap buka Senin–Jumat 08.45–16.45 WIB, bursa AS 13.20–21.20 UTC (mencakup jam musim panas & dingin). Hanya aktif di VPS."""
    if not os.getenv("SI_FAST") or "finance.yahoo.com" not in url or (params or {}).get("range") == "1y":
        return None  # range 1y = pemindaian harian (cloud/scan.py), tidak perlu disimpan
    sym = url.rsplit("/", 1)[-1].upper()
    if "=" in sym:  # emas (GC=F) & kurs diperdagangkan hampir 24 jam
        return None
    now = datetime.now(timezone.utc)
    idx = sym.endswith(".JK") or sym.startswith("^JK")
    t = now + timedelta(hours=7) if idx else now
    m = t.hour * 60 + t.minute
    if t.weekday() < 5 and ((525 <= m <= 1005) if idx else (800 <= m <= 1280)):
        return None
    k = hashlib.sha1((url + repr(sorted((params or {}).items()))).encode()).hexdigest()
    return CACHE_DIR / f"{k}.json"


def get_json(url: str, source: str, params: dict | None = None, headers: dict | None = None):
    f = _closed_key(url, params)
    if f is not None:
        try:
            if time.time() - f.stat().st_mtime < CLOSED_TTL:
                return json.loads(f.read_bytes())
        except (OSError, ValueError):
            pass
    d = _fetch(url, source, params, headers)
    if f is not None and ((d.get("chart") or {}).get("result") if isinstance(d, dict) else None):
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(d))
            tmp.replace(f)
        except OSError:
            pass
    return d


def _fetch(url: str, source: str, params: dict | None = None, headers: dict | None = None):
    try:
        r = client().get(url, params=params, headers=headers)
    except httpx.HTTPError as e:
        raise DataUnavailable(f"{source}: koneksi gagal ({e.__class__.__name__})", source) from e
    if r.status_code == 429:
        raise DataUnavailable(f"{source}: batas permintaan API tercapai (429). Coba lagi nanti.", source)
    if r.status_code == 451:
        raise DataUnavailable(f"{source}: diblokir untuk wilayah server ini (451).", source)
    if r.status_code >= 400:
        raise DataUnavailable(f"{source}: HTTP {r.status_code}", source)
    try:
        return r.json()
    except ValueError as e:
        raise DataUnavailable(f"{source}: respons bukan JSON", source) from e
