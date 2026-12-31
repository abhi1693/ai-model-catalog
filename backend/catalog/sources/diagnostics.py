"""Summarize failed checks without retaining exception messages or response data."""

import logging
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal, NamedTuple

import httpx
from sqlalchemy.exc import SQLAlchemyError

type Fetch = Callable[
    [httpx.AsyncClient, str, dict[str, str] | None], Awaitable[httpx.Response]
]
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
    if sync := _sync.get():
        return await sync.fetch(client, url, headers)
    return await client.get(url, headers=headers)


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


def sync_failed(name: str, error: Exception, fallback: Fallback) -> None:
    failure = Failure(name, reason(error), fallback)
    logging.getLogger(__name__).warning("%s sync failed (%s, fallback=%s)", *failure)
    if sync := _sync.get():
        sync.failures.append(failure)
