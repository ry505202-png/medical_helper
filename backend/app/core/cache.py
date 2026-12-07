"""Thread-safe in-memory TTL cache for expensive forecast computations."""

from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from time import monotonic


@dataclass(frozen=True, slots=True)
class _CacheEntry[T]:
    """Internal cache entry storing value and monotonic expiration timestamp."""

    value: T
    expires_at: float


class TTLCache[T]:
    """Bounded thread-safe key-value cache with time-to-live expiration.

    Attributes:
        ttl_seconds: Number of seconds before an entry expires.
        max_entries: Maximum number of cached keys before oldest eviction.
    """

    def __init__(self, ttl_seconds: int = 300, max_entries: int = 64) -> None:
        """Initialize the TTL cache with positive TTL and capacity bounds."""
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be at least 1.")
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1.")
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._entries: dict[str, _CacheEntry[T]] = {}
        self._lock = Lock()

    def get(self, key: str) -> T | None:
        """Return cached value if present and unexpired, otherwise None.

        Args:
            key: Cache lookup key.

        Returns:
            Cached value or None when missing/expired.
        """
        now = monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                del self._entries[key]
                return None
            return entry.value

    def set(self, key: str, value: T) -> None:
        """Store a value under key with configured TTL expiration.

        Args:
            key: Cache key.
            value: Value to store.
        """
        expires_at = monotonic() + self.ttl_seconds
        with self._lock:
            if key not in self._entries and len(self._entries) >= self.max_entries:
                oldest_key = next(iter(self._entries))
                del self._entries[oldest_key]
            self._entries[key] = _CacheEntry(value=value, expires_at=expires_at)

    def clear(self) -> None:
        """Remove all entries from the cache."""
        with self._lock:
            self._entries.clear()
