"""Einfaches Fixed-Window-Rate-Limit. Redis, wenn verfügbar; sonst Prozess-lokal."""

import threading
import time
from typing import Protocol

from fastapi import HTTPException, Request, status


class RateLimitBackend(Protocol):
    def hit(self, key: str, window_seconds: int) -> int: ...
    def reset(self) -> None: ...


class MemoryBackend:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, tuple[float, int]] = {}

    def hit(self, key: str, window_seconds: int) -> int:
        now = time.monotonic()
        with self._lock:
            expires, count = self._data.get(key, (0.0, 0))
            if expires <= now:
                expires, count = now + window_seconds, 0
            count += 1
            self._data[key] = (expires, count)
            if len(self._data) > 10_000:
                self._data = {k: v for k, v in self._data.items() if v[0] > now}
            return count

    def reset(self) -> None:
        with self._lock:
            self._data.clear()


class RedisBackend:
    def __init__(self, url: str) -> None:
        import redis

        self._r = redis.Redis.from_url(url, socket_timeout=1)

    def hit(self, key: str, window_seconds: int) -> int:
        k = f"rl:{key}"
        pipe = self._r.pipeline()
        pipe.incr(k)
        pipe.expire(k, window_seconds, nx=True)
        return int(pipe.execute()[0])

    def reset(self) -> None:  # pragma: no cover
        pass


class RateLimiter:
    def __init__(self, backend: RateLimitBackend, enabled: bool = True):
        self.backend = backend
        self.enabled = enabled
        self._fallback = MemoryBackend()

    def check(self, scope: str, identity: str, limit: int, window_seconds: int) -> None:
        if not self.enabled:
            return
        key = f"{scope}:{identity}"
        try:
            count = self.backend.hit(key, window_seconds)
        except Exception:  # noqa: BLE001 - Redis-Ausfall: lokal weiter begrenzen statt öffnen
            count = self._fallback.hit(key, window_seconds)
        if count > limit:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Zu viele Anfragen. Bitte später erneut versuchen.",
                headers={"Retry-After": str(window_seconds)},
            )


def client_ip(request: Request) -> str:
    # Bewusst kein X-Forwarded-For: ohne vertrauenswürdigen Proxy wäre es fälschbar.
    return request.client.host if request.client else "unknown"
