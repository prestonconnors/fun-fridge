"""Small thread-safe, last-good cache for external provider responses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Callable, Generic, TypeVar


T = TypeVar("T")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True, slots=True)
class CacheResult(Generic[T]):
    value: T | None
    status: str
    updated_at: datetime | None
    error_code: str | None = None


class LastGoodCache(Generic[T]):
    """Cache a successful value and return it as stale after refresh failures."""

    def __init__(
        self,
        ttl_seconds: int,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._ttl = timedelta(seconds=ttl_seconds)
        self._clock = clock
        self._value: T | None = None
        self._updated_at: datetime | None = None
        self._lock = Lock()

    def get(self, fetcher: Callable[[], T]) -> CacheResult[T]:
        now = self._clock()
        if self._is_fresh(now):
            return CacheResult(self._value, "ok", self._updated_at)

        with self._lock:
            now = self._clock()
            if self._is_fresh(now):
                return CacheResult(self._value, "ok", self._updated_at)

            try:
                value = fetcher()
            except Exception as exc:  # Provider exceptions are deliberately sanitized.
                if self._value is not None:
                    return CacheResult(
                        self._value,
                        "stale",
                        self._updated_at,
                        type(exc).__name__,
                    )
                return CacheResult(None, "unavailable", None, type(exc).__name__)

            self._value = value
            self._updated_at = now
            return CacheResult(value, "ok", self._updated_at)

    def _is_fresh(self, now: datetime) -> bool:
        return bool(
            self._value is not None
            and self._updated_at is not None
            and now - self._updated_at < self._ttl
        )
