"""Replace only complete, validated source snapshots. Retain the last good copy on failure."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx

from ..schemas.base import Record
from ..schemas.catalog import Source
from ..schemas.snapshots import Downloaded, Receipt
from .diagnostics import get, sync_failed

# Bump when a collector changes how an unchanged document is interpreted.
REVISION = 1

FETCH_ERRORS = (
    httpx.HTTPError,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
    OSError,
    ArithmeticError,
)


def save(file: Path, snapshot: Record) -> None:
    file.parent.mkdir(exist_ok=True, parents=True)
    temporary = file.with_suffix(".tmp")
    temporary.write_text(snapshot.model_dump_json(exclude_none=True))
    temporary.replace(file)


async def download[T: Downloaded](
    client: httpx.AsyncClient,
    directory: Path,
    name: str,
    url: str,
    parse: Callable[[bytes], T],
    schema: type[T],
    *,
    document_url: str | None = None,
    validate: Callable[[T], None] | None = None,
    reconcile: Callable[[T, T | None, bytes], None] | None = None,
    revision: int = REVISION,
) -> tuple[Source, T | None]:
    file = directory / f"{name}.json"
    target = document_url or url

    def previous() -> T | None:
        try:
            stored = schema.model_validate_json(file.read_bytes())
            receipt = stored.receipt
            if (
                not receipt
                or not REVISION <= receipt.revision <= revision
                or receipt.source_url != url
                or receipt.request_url != target
            ):
                return None
            if validate:
                validate(stored)
            return stored
        except FETCH_ERRORS:
            return None

    def read(response: httpx.Response) -> T:
        data = parse(response.content)
        if reconcile:
            reconcile(data, cached, response.content)
        if validate:
            validate(data)
        data.receipt = Receipt(
            source_url=url,
            request_url=target,
            revision=revision,
            etag=response.headers.get("etag") or None,
            last_modified=response.headers.get("last-modified") or None,
        )
        return data

    cached = await asyncio.to_thread(previous)
    headers = {}
    # A readable older snapshot is a fallback, never a reason to skip parsing.
    if cached and cached.receipt and cached.receipt.revision == revision:
        if cached.receipt.etag:
            headers["If-None-Match"] = cached.receipt.etag
        if cached.receipt.last_modified:
            headers["If-Modified-Since"] = cached.receipt.last_modified
    try:
        result = await get(client, target, headers=headers)
        if result.status_code == 304 and cached and headers:
            snapshot = cached.model_copy(update={"checked_at": datetime.now(UTC)})
        else:
            result.raise_for_status()
            snapshot = await asyncio.to_thread(read, result)
        await asyncio.to_thread(save, file, snapshot)
        stale = False
    except FETCH_ERRORS as error:
        sync_failed(name, error, "cache" if cached is not None else "none")
        if cached is None:
            return Source(name=name, url=url, checked_at=None, stale=True), None
        snapshot = cached
        stale = True
    return (
        Source(name=name, url=url, checked_at=snapshot.checked_at, stale=stale),
        snapshot,
    )
