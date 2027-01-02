"""Replace only complete, validated source snapshots. Retain the last good copy on failure."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
from sqlalchemy import Text, cast, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..database import StoredSnapshot, database
from ..schemas.catalog import Source
from ..schemas.snapshots import Checked, Downloaded, Receipt
from .diagnostics import get, send, sync_checked, sync_failed, sync_started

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
    SQLAlchemyError,
    ArithmeticError,
)


class SnapshotConflict(ValueError):
    """Another transaction changed the snapshot before this write."""


async def has_snapshot(category: str, name: str) -> bool:
    async with AsyncSession(await database()) as db:
        statement = select(StoredSnapshot.checked_at).where(
            StoredSnapshot.category == category, StoredSnapshot.name == name
        )
        return await db.scalar(statement) is not None


async def stored_payload(category: str, name: str) -> tuple[datetime, str] | None:
    statement = select(
        StoredSnapshot.checked_at, cast(col(StoredSnapshot.payload), Text)
    ).where(col(StoredSnapshot.category) == category, col(StoredSnapshot.name) == name)
    async with AsyncSession(await database()) as db:
        read = asyncio.create_task(db.exec(statement))
        try:
            row = (await asyncio.shield(read)).one_or_none()
        except asyncio.CancelledError:
            # Let an in-flight snapshot finish before releasing its connection.
            # A locked table must not hold up shutdown indefinitely.
            with suppress(TimeoutError):
                await asyncio.wait_for(asyncio.gather(read, return_exceptions=True), 2)
            raise
    if row is None:
        return None
    checked_at, body = row
    return checked_at.astimezone(UTC), body


async def load[T: Checked](category: str, name: str, schema: type[T]) -> T | None:
    stored = await stored_payload(category, name)
    if stored is None:
        return None
    checked_at, body = stored

    def decode() -> T:
        return schema.model_validate({**json.loads(body), "checked_at": checked_at})

    return await asyncio.to_thread(decode)


async def save(category: str, name: str, snapshot: Checked) -> None:
    payload = await asyncio.to_thread(
        snapshot.model_dump, mode="json", exclude={"checked_at"}, exclude_defaults=True
    )
    statement = insert(StoredSnapshot).values(
        category=category, name=name, checked_at=snapshot.checked_at, payload=payload
    )
    async with (await database()).begin() as db:
        result = await db.execute(
            statement.on_conflict_do_update(
                index_elements=["category", "name"],
                set_={
                    "payload": statement.excluded.payload,
                    "checked_at": statement.excluded.checked_at,
                },
                where=col(StoredSnapshot.checked_at) <= statement.excluded.checked_at,
            ).returning(col(StoredSnapshot.checked_at))
        )
        if result.scalar_one_or_none() is None:
            raise SnapshotConflict("A newer snapshot is already available")


async def recheck[T: Checked](category: str, name: str, cached: T) -> T:
    """A 304 verifies only the exact copy that supplied the request headers."""
    now = datetime.now(UTC)
    statement = (
        update(StoredSnapshot)
        .where(
            col(StoredSnapshot.category) == category,
            col(StoredSnapshot.name) == name,
            col(StoredSnapshot.checked_at) == cached.checked_at,
        )
        .values(checked_at=now)
    )
    async with (await database()).begin() as db:
        result = await db.execute(statement.returning(col(StoredSnapshot.checked_at)))
        if result.scalar_one_or_none() is None:
            raise SnapshotConflict("Snapshot changed during recheck")
    return cached.model_copy(update={"checked_at": now})


async def commit_snapshot[T: Checked](
    category: str,
    name: str,
    snapshot: T,
    reload: Callable[[], Awaitable[T | None]],
    *,
    unchanged: bool,
) -> T:
    try:
        if unchanged:
            return await recheck(category, name, snapshot)
        await save(category, name, snapshot)
        return snapshot
    except SnapshotConflict:
        # The write transaction has released its connection. Read the winning
        # payload and timestamp together, using the source's normal validator.
        winner = await reload()
        if winner is None or winner.checked_at <= snapshot.checked_at:
            raise
        return winner


@dataclass(frozen=True)
class PublicQuery:
    """A fixed GraphQL read used by a provider's public price page."""

    url: str
    query: str
    headers: tuple[tuple[str, str], ...] = ()

    def request(self, client: httpx.AsyncClient) -> httpx.Request:
        return client.build_request(
            "POST", self.url, headers=dict(self.headers), json={"query": self.query}
        )


async def download[T: Downloaded](
    client: httpx.AsyncClient,
    category: str,
    name: str,
    url: str,
    parse: Callable[[bytes], T],
    schema: type[T],
    *,
    document_url: str | None = None,
    query: PublicQuery | None = None,
    validate: Callable[[T], None] | None = None,
    reconcile: Callable[[T, T | None, bytes], Awaitable[None]] | None = None,
    revision: int = REVISION,
    cache_only: bool = False,
) -> tuple[Source, T | None]:
    target = query.url if query else document_url or url

    async def previous(minimum_revision: int = revision) -> T | None:
        try:
            stored = await load(category, name, schema)
            if stored is None:
                return None
            receipt = stored.receipt
            if (
                not receipt
                or not minimum_revision <= receipt.revision <= revision
                or receipt.source_url != url
                or receipt.request_url != target
            ):
                return None
            if validate:
                validate(stored)
            return stored
        except FETCH_ERRORS:
            return None

    async def read(response: httpx.Response) -> T:
        data = await asyncio.to_thread(parse, response.content)
        if validate:
            validate(data)
        if reconcile:
            await reconcile(data, cached, response.content)
        data.receipt = Receipt(
            source_url=url,
            request_url=target,
            revision=revision,
            etag=response.headers.get("etag") or None,
            last_modified=response.headers.get("last-modified") or None,
        )
        return data

    if cache_only:
        saved = await previous(REVISION)
        return (
            Source(
                name=name,
                url=url,
                checked_at=saved.checked_at if saved else None,
                stale=saved is None,
            ),
            saved,
        )
    started = sync_started(name)
    # A competing writer must use the current parser to count as fresh.
    # Older, readable revisions are eligible only as a fallback.
    cached = await previous(REVISION)
    headers = {}
    if not query and cached and cached.receipt and cached.receipt.revision == revision:
        if cached.receipt.etag:
            headers["If-None-Match"] = cached.receipt.etag
        if cached.receipt.last_modified:
            headers["If-Modified-Since"] = cached.receipt.last_modified
    try:
        result = (
            await send(client, query.request(client))
            if query
            else await get(client, target, headers=headers)
        )
        if result.status_code == 304 and cached and headers:
            snapshot = cached
        else:
            result.raise_for_status()
            snapshot = await read(result)
        snapshot = await commit_snapshot(
            category, name, snapshot, previous, unchanged=result.status_code == 304
        )
        sync_checked(name, result.status_code, started)
        stale = False
    except FETCH_ERRORS as error:
        sync_failed(name, error, "cache" if cached is not None else "none", started)
        if cached is None:
            return Source(name=name, url=url, checked_at=None, stale=True), None
        snapshot = cached
        stale = True
    return (
        Source(name=name, url=url, checked_at=snapshot.checked_at, stale=stale),
        snapshot,
    )
