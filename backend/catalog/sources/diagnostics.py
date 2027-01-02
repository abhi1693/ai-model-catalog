"""Summarize failed checks without retaining exception messages or response data."""

import logging
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic
from typing import Literal, NamedTuple

import httpx
from sqlalchemy.exc import SQLAlchemyError

from ..console import elapsed_ms, log

type Fetch = Callable[[httpx.AsyncClient, httpx.Request], Awaitable[httpx.Response]]
type Fallback = Literal["cache", "none", "stable_feed"]


class Failure(NamedTuple):
    source: str
    reason: str
    fallback: Fallback


class Sync(NamedTuple):
    fetch: Fetch
    failures: list[Failure]


# Concurrent adapters share the current refresh's diagnostics.
_sync: ContextVar[Sync | None] = ContextVar("sync", default=None)


@contextmanager
def capture_failures(fetch: Fetch) -> Generator[list[Failure], None, None]:
    sync = Sync(fetch, [])
    token = _sync.set(sync)
    try:
        yield sync.failures
    finally:
        _sync.reset(token)


async def get(
    client: httpx.AsyncClient, url: str, *, headers: dict[str, str] | None = None
) -> httpx.Response:
    return await send(client, client.build_request("GET", url, headers=headers))


async def send(client: httpx.AsyncClient, request: httpx.Request) -> httpx.Response:
    if sync := _sync.get():
        return await sync.fetch(client, request)
    return await client.send(request)


def reason(error: Exception) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"http_{error.response.status_code}"
    if isinstance(error, httpx.TimeoutException):
        return "timeout"
    if isinstance(error, httpx.HTTPError):
        return "network"
    if isinstance(error, SQLAlchemyError):
        return "database"
    if isinstance(error, OSError):
        return "storage"
    return "invalid_data"


def sync_started(name: str) -> float:
    log("source.started", level=logging.DEBUG, source=name)
    return monotonic()


def sync_checked(name: str, status: int, started: float) -> None:
    log(
        "source.checked",
        source=name,
        status=status,
        outcome="unchanged" if status == 304 else "updated",
        duration_ms=elapsed_ms(started),
    )


def sync_failed(
    name: str, error: Exception, fallback: Fallback, started: float
) -> None:
    failure = Failure(name, reason(error), fallback)
    log(
        "source.failed",
        level=logging.WARNING,
        source=name,
        reason=failure.reason,
        fallback=fallback,
        duration_ms=elapsed_ms(started),
    )
    if sync := _sync.get():
        sync.failures.append(failure)
