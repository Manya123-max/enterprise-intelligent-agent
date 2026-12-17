"""
Query cache & hit-rate telemetry — uses Redis when `redis` package & server are available,
falling back to an in-memory TTL store so metrics are always tracked.
"""
import hashlib
import json
import time
from collections import OrderedDict
from typing import Optional
from app.core.config import settings

_MAX_LOCAL_ENTRIES = 256
_local_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_local_hits = 0
_local_misses = 0


def _get_redis_client():
    try:
        import redis
        client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=1.0)
        client.ping()
        return client
    except Exception:
        return None


def make_cache_key(query: str, user_role: str, collection_id: Optional[int], connector_ids: list[int]) -> str:
    payload = json.dumps(
        {
            "q": query.strip().lower(),
            "role": user_role,
            "col": collection_id,
            "cids": sorted(connector_ids),
        },
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
    return f"nexus:qcache:{digest}"


def get_cached_response(key: str) -> Optional[dict]:
    global _local_hits, _local_misses
    client = _get_redis_client()
    if client is not None:
        try:
            raw = client.get(key)
            if raw:
                client.incr("nexus:metrics:cache_hits")
                return json.loads(raw)
            client.incr("nexus:metrics:cache_misses")
            return None
        except Exception:
            pass

    entry = _local_cache.get(key)
    if entry and entry[0] > time.time():
        _local_hits += 1
        _local_cache.move_to_end(key)
        return entry[1]
    if entry:
        _local_cache.pop(key, None)
    _local_misses += 1
    return None


def set_cached_response(key: str, value: dict, ttl_seconds: int = 300) -> None:
    if ttl_seconds <= 0:
        return
    client = _get_redis_client()
    if client is not None:
        try:
            client.setex(key, ttl_seconds, json.dumps(value))
            return
        except Exception:
            pass

    if len(_local_cache) >= _MAX_LOCAL_ENTRIES:
        _local_cache.popitem(last=False)
    _local_cache[key] = (time.time() + ttl_seconds, value)


def get_cache_stats() -> dict:
    client = _get_redis_client()
    if client is not None:
        started = time.perf_counter()
        try:
            client.ping()
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            hits = int(client.get("nexus:metrics:cache_hits") or 0)
            misses = int(client.get("nexus:metrics:cache_misses") or 0)
            entries = len(client.keys("nexus:qcache:*"))
            total = hits + misses
            return {
                "backend": "redis",
                "healthy": True,
                "latency_ms": latency_ms,
                "hits": hits,
                "misses": misses,
                "entries": entries,
                "hit_rate_pct": round((hits / total) * 100, 1) if total else 0.0,
            }
        except Exception:
            pass

    now = time.time()
    entries = sum(1 for exp, _ in _local_cache.values() if exp > now)
    total = _local_hits + _local_misses
    return {
        "backend": "memory",
        "healthy": True,
        "latency_ms": 0.1,
        "hits": _local_hits,
        "misses": _local_misses,
        "entries": entries,
        "hit_rate_pct": round((_local_hits / total) * 100, 1) if total else 0.0,
    }
