"""Fast L1 (in-memory) + L2 (Redis) cache with O(1) per-database invalidation."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from typing import Any

try:
    import redis  # type: ignore
except ImportError:  # pragma: no cover
    redis = None  # type: ignore

_LOCK = threading.Lock()
_L1_CACHE: dict[str, tuple[float, Any]] = {}
_L1_VERSIONS: dict[str, tuple[float, int]] = {}
_REDIS_CLIENT: Any = None
_REDIS_INIT_URL: str | None = None
_REDIS_DISABLED_UNTIL: float = 0.0


def _get_redis_client():
    """Return a cached Redis client if REDIS_URL is configured and reachable."""
    global _REDIS_CLIENT, _REDIS_INIT_URL, _REDIS_DISABLED_UNTIL

    if redis is None or "PYTEST_CURRENT_TEST" in os.environ:
        return None
    redis_url = (os.environ.get("REDIS_URL") or "").strip()
    if not redis_url:
        return None

    now = time.monotonic()
    if now < _REDIS_DISABLED_UNTIL:
        return None

    if _REDIS_CLIENT is not None and _REDIS_INIT_URL == redis_url:
        return _REDIS_CLIENT

    with _LOCK:
        if _REDIS_CLIENT is not None and _REDIS_INIT_URL == redis_url:
            return _REDIS_CLIENT
        try:
            client = redis.Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
            client.ping()
            _REDIS_CLIENT = client
            _REDIS_INIT_URL = redis_url
            return _REDIS_CLIENT
        except Exception:
            _REDIS_CLIENT = None
            _REDIS_DISABLED_UNTIL = time.monotonic() + 30.0
            return None


def _db_scope(db_path: str) -> str:
    norm = os.path.abspath(db_path).lower()
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]


def _get_db_version(scope: str) -> int:
    now = time.monotonic()
    with _LOCK:
        cached_ver = _L1_VERSIONS.get(scope)
        if cached_ver is not None and cached_ver[0] > now:
            return cached_ver[1]

    client = _get_redis_client()
    if client is not None:
        try:
            val = client.get(f"dod:ver:{scope}")
            if val is not None:
                ver = int(val)
                with _LOCK:
                    _L1_VERSIONS[scope] = (now + 5.0, ver)
                return ver
            client.set(f"dod:ver:{scope}", 1, nx=True)
        except Exception:
            pass
    with _LOCK:
        ver = _L1_VERSIONS[scope][1] if scope in _L1_VERSIONS else 1
        _L1_VERSIONS[scope] = (now + 5.0, ver)
        return ver


def cache_get(db_path: str, key_parts: str) -> Any | None:
    """Fetch cached JSON-serializable value from L1 memory or L2 Redis."""
    scope = _db_scope(db_path)
    ver = _get_db_version(scope)
    full_key = f"dod:v{ver}:{scope}:{key_parts}"

    now = time.monotonic()
    with _LOCK:
        hit = _L1_CACHE.get(full_key)
        if hit is not None:
            exp, val = hit
            if exp > now:
                return val
            _L1_CACHE.pop(full_key, None)

    client = _get_redis_client()
    if client is not None:
        try:
            raw = client.get(full_key)
            if raw is not None:
                parsed = json.loads(raw)
                with _LOCK:
                    _L1_CACHE[full_key] = (now + 60.0, parsed)
                return parsed
        except Exception:
            pass
    return None


def cache_set(db_path: str, key_parts: str, value: Any, ttl_seconds: int = 300) -> None:
    """Store JSON-serializable value in both L1 memory and L2 Redis."""
    scope = _db_scope(db_path)
    ver = _get_db_version(scope)
    full_key = f"dod:v{ver}:{scope}:{key_parts}"
    now = time.monotonic()

    with _LOCK:
        if len(_L1_CACHE) > 500:
            _L1_CACHE.clear()
        _L1_CACHE[full_key] = (now + min(ttl_seconds, 60), value)

    client = _get_redis_client()
    if client is not None:
        try:
            client.setex(full_key, ttl_seconds, json.dumps(value, ensure_ascii=False))
        except Exception:
            pass


def invalidate_db_cache(db_path: str) -> None:
    """Invalidate all cached entries for a database in O(1) by bumping its version."""
    scope = _db_scope(db_path)
    now = time.monotonic()
    with _LOCK:
        prev_ver = _L1_VERSIONS[scope][1] if scope in _L1_VERSIONS else 1
        _L1_VERSIONS[scope] = (now + 5.0, prev_ver + 1)
        prefix = f":{scope}:"
        for k in [k for k in _L1_CACHE if prefix in k]:
            _L1_CACHE.pop(k, None)

    client = _get_redis_client()
    if client is not None:
        try:
            new_ver = int(client.incr(f"dod:ver:{scope}"))
            with _LOCK:
                _L1_VERSIONS[scope] = (time.monotonic() + 5.0, new_ver)
        except Exception:
            pass


def get_redis_health() -> dict[str, Any]:
    """Return Redis connection status for diagnostics."""
    redis_url = (os.environ.get("REDIS_URL") or "").strip()
    if not redis_url:
        return {"configured": False, "connected": False}
    client = _get_redis_client()
    if client is None:
        return {"configured": True, "connected": False}
    try:
        return {"configured": True, "connected": bool(client.ping())}
    except Exception:
        return {"configured": True, "connected": False}
