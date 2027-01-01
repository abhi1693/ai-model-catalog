"""Bound public HTTP work before reading a body or checking a publication."""

import asyncio
import logging
import os
from math import ceil
from time import monotonic
from typing import NamedTuple

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from valkey.asyncio import ValkeyError
from valkey.commands.core import AsyncScript

from ..console import log
from ..database import database
from ..schemas.errors import Error
from ..services import change_cache
from .client_ip import request_client

TOO_MANY = Error(detail="Too many requests")
READINESS_PATH = "/readyz"
PREFIX = "catalog:{rate-limit}:v1:"

# The key's remaining lifetime is the time needed to refill the bucket.
# Check all limits before spending any tokens. Valkey supplies a single clock
# and executes this whole operation atomically across API workers.
CHARGE = """
local ttl = {}
local waits = {}
local denied = false
for i, key in ipairs(KEYS) do
    ttl[i] = math.max(0, redis.call('PTTL', key)) + tonumber(ARGV[2*i - 1])
    waits[i] = math.max(0, ttl[i] - tonumber(ARGV[2*i]))
    if waits[i] > 0 then denied = true end
end
if denied then return waits end
for i, key in ipairs(KEYS) do
    redis.call('SET', key, '1', 'PX', ttl[i])
end
return {}
"""


def now_ms() -> int:
    return int(monotonic() * 1000)


def setting(name: str, default: int) -> int:
    value = os.getenv(name, str(default))
    if (
        value.isascii()
        and value.isdigit()
        and len(value) <= 5
        and 1 <= int(value) <= 60_000
    ):
        return int(value)
    raise ValueError(f"{name} must be an integer between 1 and 60000")


class Bucket:
    """Store the time until a token bucket is completely replenished."""

    def __init__(self, name: str, rpm: int, burst: int) -> None:
        prefix = "CATALOG_RATE_LIMIT" + name
        self.label = name.lstrip("_").lower() or "client"
        self.interval = ceil(60_000 / setting(prefix + "_RPM", rpm))
        self.capacity = self.interval * setting(prefix + "_BURST", burst)


class Rejection(NamedTuple):
    retry_after: int
    budget: str
    source: str


def rejection(buckets: tuple[Bucket, ...], waits: list[int], source: str) -> Rejection:
    longest = max(waits)
    return Rejection(ceil(longest / 1000), buckets[waits.index(longest)].label, source)


async def postgres_waits(buckets: tuple[Bucket, ...], keys: list[str]) -> list[int]:
    """Charge all or none, on the database clock, just like the Valkey script."""
    async with (await database()).begin() as db:
        # Every request spends the global bucket. Take the lock *before*
        # reading to get a fresh READ COMMITTED snapshot after contention.
        await db.execute(text("SELECT pg_advisory_xact_lock(19113, 1)"))
        result = await db.execute(
            text("""
            WITH charges AS (
                SELECT b.bucket, b.pos, b.capacity,
                       greatest(l.expires_at, statement_timestamp())
                           + b.step * interval '1 millisecond' AS deadline
                FROM unnest(CAST(:keys AS text[]), CAST(:steps AS bigint[]),
                            CAST(:capacities AS bigint[]))
                    WITH ORDINALITY b(bucket, step, capacity, pos)
                LEFT JOIN rate_limits l USING (bucket)
            ), waits AS (
                SELECT *, greatest(0, ceil(extract(epoch FROM
                    deadline - statement_timestamp()) * 1000) - capacity)::bigint AS wait_ms
                FROM charges
            ), spent AS (
                INSERT INTO rate_limits (bucket, expires_at)
                SELECT bucket, deadline FROM waits
                WHERE NOT EXISTS (SELECT FROM waits WHERE wait_ms > 0)
                ON CONFLICT (bucket) DO UPDATE SET expires_at = excluded.expires_at
            ), expired AS (
                DELETE FROM rate_limits WHERE bucket IN (
                    SELECT bucket FROM rate_limits
                    WHERE expires_at <= statement_timestamp()
                      AND bucket <> ALL(CAST(:keys AS text[]))
                    LIMIT 32
                )
            )
            SELECT wait_ms FROM waits ORDER BY pos
            """),
            {
                "keys": keys,
                "steps": [b.interval for b in buckets],
                "capacities": [b.capacity for b in buckets],
            },
        )
        return list(result.scalars())


class RateLimiter:
    def __init__(self) -> None:
        self.standard = (Bucket("", 120, 30), Bucket("_GLOBAL", 3000, 100))
        self.download = self.standard + (
            Bucket("_DOWNLOAD", 6, 2),
            Bucket("_GLOBAL_DOWNLOAD", 60, 5),
        )
        self._script: AsyncScript | None = None
        self._retry_at = 0

    async def check(self, client: str, download: bool) -> Rejection | None:
        buckets = self.download if download else self.standard
        keys = [client, "all"]
        if download:
            keys.extend(["download:" + client, "download:all"])
        waits = await self.shared_waits(buckets, keys)
        if waits is None:
            waits = await postgres_waits(buckets, keys)
            return rejection(buckets, waits, "postgresql") if any(waits) else None
        return rejection(buckets, waits, "valkey") if waits else None

    async def shared_waits(
        self, buckets: tuple[Bucket, ...], keys: list[str]
    ) -> list[int] | None:
        if now_ms() < self._retry_at:
            return None
        probe = self._retry_at > 0
        if probe:
            self._retry_at = now_ms() + 5000
        try:
            script = self._script
            if script is None:
                cache = change_cache.client()
                if cache is None:
                    return None
                script = cache.register_script(CHARGE)
                self._script = script
            async with asyncio.timeout(0.25):
                waits = await script(
                    keys=[PREFIX + key for key in keys],
                    args=[
                        n
                        for bucket in buckets
                        for n in (bucket.interval, bucket.capacity)
                    ],
                )
            if (
                not isinstance(waits, list)
                or len(waits) not in (0, len(keys))
                or any(not isinstance(wait, int) or wait < 0 for wait in waits)
                or (waits and not any(waits))
            ):
                raise ValueError("Invalid rate limit response")
        except (ValkeyError, OSError, ValueError) as exc:
            if not self._retry_at:
                log(
                    "rate_limit.postgresql",
                    level=logging.WARNING,
                    error=type(exc).__name__,
                )
            self._retry_at = now_ms() + 5000
            return None
        if probe:
            self._retry_at = 0
            log("rate_limit.recovered")
        return waits


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not (
            scope["path"] == READINESS_PATH and scope["method"] in {"GET", "HEAD"}
        ):
            state = scope["app"].state
            if not hasattr(state, "rate_limiter"):
                state.rate_limiter = RateLimiter()
            limiter: RateLimiter = state.rate_limiter
            try:
                denied = await limiter.check(
                    request_client(scope).key,
                    scope["path"].endswith("/v1/catalog.json"),
                )
            except SQLAlchemyError:
                # Never silently grant a fresh allowance on a disconnected worker.
                await JSONResponse({"detail": "Catalog unavailable"}, status_code=503)(
                    scope, receive, send
                )
                return
            if denied:
                # Enrich the existing bounded server access log. Avoid a second
                # log record per rejected request during a flood.
                scope["catalog.rate_limit"] = {
                    "reason": "rate_limit.exceeded",
                    "budget": denied.budget,
                    "source": denied.source,
                    "retry_after": denied.retry_after,
                }
                response = JSONResponse(
                    TOO_MANY.model_dump(),
                    status_code=429,
                    headers={
                        "Retry-After": str(denied.retry_after),
                        "Cache-Control": "no-store",
                    },
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
