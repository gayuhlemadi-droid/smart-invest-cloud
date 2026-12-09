import httpx

from ..config import settings
from .base import DataUnavailable

_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            timeout=settings.http_timeout,
            headers={"User-Agent": "Mozilla/5.0 (SmartInvest/1.0)", "Accept": "application/json"},
            follow_redirects=True,
        )
    return _client


def get_json(url: str, source: str, params: dict | None = None, headers: dict | None = None):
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
