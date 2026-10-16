"""Optional Redis-backed primitives with an in-process fallback.

When ``REDIS_URL`` is unset (the default for local dev) a small in-memory
implementation is used, so the app runs with zero extra services. When Redis is
configured it is used for cross-process state (e.g. login rate limiting across
multiple API workers).

Everything degrades gracefully: any Redis error falls back to the in-process
store rather than failing the request.
"""

from __future__ import annotations

import logging
import threading
import time

from app.core.config import settings

logger = logging.getLogger("asset.cache")

_lock = threading.Lock()
# key -> (expires_at_epoch_seconds, count)
_memory: dict[str, tuple[float, int]] = {}

_redis_client = None
_redis_failed = False


def get_redis():
    """Return a Redis client when configured & reachable, else ``None``."""
    global _redis_client, _redis_failed
    if not settings.redis_url or _redis_failed:
        return None
    if _redis_client is not None:
        return _redis_client
    try:
        import redis  # imported lazily so the package is optional in dev

        _redis_client = redis.Redis.from_url(
            settings.redis_url, decode_responses=True, socket_timeout=2
        )
        _redis_client.ping()
    except Exception as exc:  # pragma: no cover - depends on external service
        logger.warning("Redis unavailable (%s); using in-process fallback", exc)
        _redis_client = None
        _redis_failed = True
    return _redis_client


# --- In-process store ---------------------------------------------------------

def _memory_peek(key: str) -> int:
    now = time.time()
    with _lock:
        expires_at, count = _memory.get(key, (0.0, 0))
        if expires_at < now:
            _memory.pop(key, None)
            return 0
        return count


def _memory_incr(key: str, window_s: int) -> int:
    now = time.time()
    with _lock:
        expires_at, count = _memory.get(key, (0.0, 0))
        if expires_at < now:
            expires_at, count = now + window_s, 0
        count += 1
        _memory[key] = (expires_at, count)
        return count


def reset_local_store() -> None:
    """Clear the in-process store (used by tests)."""
    with _lock:
        _memory.clear()


# --- Public API ---------------------------------------------------------------

def counter_value(key: str) -> int:
    """Current count for ``key`` within its window (0 if absent/expired)."""
    client = get_redis()
    if client is not None:
        try:
            return int(client.get(key) or 0)
        except Exception:  # pragma: no cover
            pass
    return _memory_peek(key)


def increment(key: str, window_s: int) -> int:
    """Increment ``key``, (re)setting its TTL to ``window_s`` seconds."""
    client = get_redis()
    if client is not None:
        try:
            pipe = client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window_s)
            result = pipe.execute()
            return int(result[0])
        except Exception:  # pragma: no cover
            pass
    return _memory_incr(key, window_s)


def is_limited(key: str, limit: int) -> bool:
    """True when ``key`` has already reached ``limit`` (0 disables the check)."""
    if limit <= 0:
        return False
    return counter_value(key) >= limit
