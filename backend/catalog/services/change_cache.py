"""Bounded Valkey cache for immutable revisions of catalog and history results."""

import asyncio
import logging
import os
from hashlib import sha256
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID

from valkey.asyncio import Sentinel, Valkey, ValkeyError

from ..console import log
from ..schemas.base import Record
from ..schemas.changes import ChangePage, ChangeQuery

_client: Valkey | None = None
_sentinel: Sentinel | None = None
_TIMEOUT = 0.25
_BACKOFF = 5.0
_retry_at = 0.0


def endpoints(nodes: str) -> list[tuple[str, int]]:
    result = []
    for node in nodes.split(","):
        address = urlsplit("//" + node.strip())
        if not address.hostname or address.username or address.path:
            raise ValueError("Expected Sentinel host:port")
        result.append((address.hostname, address.port or 26379))
    return result


def client() -> Valkey | None:
    global _client, _sentinel
    if _client is not None:
        return _client
    nodes = os.getenv("VALKEY_SENTINELS")
    url = os.getenv("VALKEY_URL")
    if nodes:
        master = os.getenv("VALKEY_SENTINEL_MASTER")
        if not master:
            raise ValueError("Missing VALKEY_SENTINEL_MASTER")
        _sentinel = Sentinel(  # type: ignore[no-untyped-call]  # valkey-py lacks constructor annotations.
            endpoints(nodes),
            sentinel_kwargs={
                "username": os.getenv("VALKEY_SENTINEL_USERNAME"),
                "password": os.getenv("VALKEY_SENTINEL_PASSWORD"),
                "socket_timeout": _TIMEOUT,
                "socket_connect_timeout": _TIMEOUT,
            },
            username=os.getenv("VALKEY_USERNAME"),
            password=os.getenv("VALKEY_PASSWORD"),
            socket_timeout=_TIMEOUT,
            socket_connect_timeout=_TIMEOUT,
        )
        _client = _sentinel.master_for(master)
    elif url:
        _client = Valkey.from_url(
            url, socket_timeout=_TIMEOUT, socket_connect_timeout=_TIMEOUT
        )
    if _client is not None:
        log("cache.configured", mode="sentinel" if nodes else "standalone")
    return _client


async def close_cache() -> None:
    global _client, _sentinel, _retry_at
    _retry_at = 0.0
    if _client:
        await _client.aclose()
        _client = None
        log("cache.closed")
    if _sentinel:
        for node in _sentinel.sentinels:
            await node.aclose()
        _sentinel = None


def page_key(revision: UUID, query: ChangeQuery) -> str:
    digest = sha256(query.model_dump_json().encode()).hexdigest()
    return f"catalog:changes:v3:{revision}:{digest}"


def available() -> bool:
    return monotonic() >= _retry_at and bool(
        os.getenv("VALKEY_SENTINELS") or os.getenv("VALKEY_URL")
    )


def back_off(action: str, error: Exception) -> None:
    global _retry_at
    if monotonic() >= _retry_at:
        log(
            "cache.unavailable",
            level=logging.WARNING,
            mode="sentinel" if os.getenv("VALKEY_SENTINELS") else "standalone",
            action=action,
            error=type(error).__name__,
            fallback="postgresql",
            retry_seconds=_BACKOFF,
        )
        _retry_at = monotonic() + _BACKOFF


async def cached_bytes(key: str) -> bytes | None:
    global _retry_at
    if monotonic() < _retry_at:
        return None
    # After an outage allow only one probe while other requests use PostgreSQL.
    probe = _retry_at > 0
    if probe:
        _retry_at = monotonic() + _BACKOFF
    try:
        cache = client()
        if cache is None:
            return None
        async with asyncio.timeout(_TIMEOUT):
            body = await cache.get(key)
    except (ValkeyError, OSError, ValueError) as error:
        back_off("read", error)
        return None
    if probe:
        _retry_at = 0.0
        log("cache.recovered")
    if not body:
        log("cache.miss", level=logging.DEBUG)
        return None
    return body if isinstance(body, bytes) else None


async def cached_record[T: Record](key: str, schema: type[T]) -> T | None:
    body = await cached_bytes(key)
    if not body:
        return None
    try:
        page = schema.model_validate_json(body)
    except ValueError:
        # Repair an invalid entry on the next write without disabling Valkey.
        log("cache.invalid", level=logging.WARNING, fallback="postgresql")
        return None
    log("cache.hit", level=logging.DEBUG)
    return page


async def cached_page(key: str) -> ChangePage | None:
    return await cached_record(key, ChangePage)


async def cache_page(key: str, page: Record) -> None:
    if _client is not None:
        await cache_bytes(key, page.model_dump_json().encode())


async def cache_bytes(key: str, body: bytes) -> None:
    if _client is None or monotonic() < _retry_at:
        return
    try:
        async with asyncio.timeout(_TIMEOUT):
            await _client.set(key, body, ex=300)
    except (ValkeyError, OSError) as error:
        back_off("write", error)
    else:
        log("cache.stored", level=logging.DEBUG)
