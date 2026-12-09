"""Cache: Redis bila REDIS_URL tersedia, selain itu cache memori dengan TTL."""
import json
import logging
import time
from typing import Any

from .config import settings

log = logging.getLogger(__name__)


class _MemoryCache:
    def __init__(self) -> None:
        self._d: dict[str, tuple[float, str]] = {}

    def get(self, key: str) -> str | None:
        item = self._d.get(key)
        if not item:
            return None
        exp, val = item
        if exp < time.time():
            self._d.pop(key, None)
            return None
        return val

    def set(self, key: str, value: str, ttl: int) -> None:
        if len(self._d) > 5000:
            self._d.clear()
        self._d[key] = (time.time() + ttl, value)


class Cache:
    def __init__(self) -> None:
        self.backend: Any = _MemoryCache()
        self.kind = "memory"
        if settings.redis_url:
            try:
                import redis

                r = redis.Redis.from_url(settings.redis_url, socket_timeout=2, decode_responses=True)
                r.ping()
                self.backend, self.kind = r, "redis"
            except Exception as e:  # pragma: no cover - tergantung infrastruktur
                log.warning("Redis tidak tersedia (%s); memakai cache memori", e)

    def get_json(self, key: str) -> Any | None:
        try:
            raw = self.backend.get(key)
        except Exception:
            return None
        return json.loads(raw) if raw else None

    def set_json(self, key: str, value: Any, ttl: int) -> None:
        try:
            if self.kind == "redis":
                self.backend.set(key, json.dumps(value, default=str), ex=ttl)
            else:
                self.backend.set(key, json.dumps(value, default=str), ttl)
        except Exception as e:  # pragma: no cover
            log.warning("Gagal menulis cache: %s", e)


cache = Cache()
