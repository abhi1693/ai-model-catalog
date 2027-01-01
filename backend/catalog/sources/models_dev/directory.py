"""Fetch a bulk baseline once. Poll the upstream index and verify changed shards."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal

import httpx
from sqlalchemy import text

from ...database import database
from ...schemas.catalog import Source
from ..cache import FETCH_ERRORS, commit_snapshot, load, save, stored_payload
from ..diagnostics import get, sync_checked, sync_failed, sync_started
from ..selection import Selection
from .endpoints import BASE, CATALOG, INCLUDE, INDEX
from .parser import ProviderData, block, provider_id
from .schemas import (
    Directory,
    DirectoryContents,
    ProviderBlock,
    ProviderIndex,
    ProviderIndexEntry,
    VerifiedShard,
)


def checked_block(
    key: str, provider: ProviderData, entry: ProviderIndexEntry
) -> ProviderBlock:
    result = block(key, provider)
    validate_block(key, entry, result)
    return result


def validate_block(key: str, entry: ProviderIndexEntry, result: ProviderBlock) -> None:
    if (
        result.info.id != provider_id(key)
        or any(model.provider != result.info.id for model in result.models)
        or len(result.models) != entry.model_count
        or result.info.name != entry.name
        or {m.model_type for m in result.models} != set(entry.types)
    ):
        raise ValueError("Provider does not match manifest")


def bulk(
    body: bytes, entries: dict[str, ProviderIndexEntry]
) -> dict[str, ProviderBlock]:
    data: dict[str, ProviderData] = json.loads(body, parse_float=Decimal)
    if data.keys() != entries.keys():
        raise ValueError("Provider set mismatch")
    return {key: checked_block(key, data[key], entry) for key, entry in entries.items()}


def directory_contents(body: bytes) -> DirectoryContents:
    snapshot = DirectoryContents.model_validate_json(body)
    if snapshot.blocks.keys() != snapshot.hashes.keys():
        raise ValueError("Directory provider set mismatch")
    return snapshot


async def load_cached() -> Directory | None:
    try:
        stored = await stored_payload("directory", "index")
        if stored is None:
            return None
        checked_at, body = stored

        def decode() -> Directory:
            data = directory_contents(body.encode())
            return Directory(
                checked_at=checked_at,
                etag=data.etag,
                hashes=data.hashes,
                blocks=data.blocks,
            )

        return await asyncio.to_thread(decode)
    except FETCH_ERRORS:
        return None


async def shard(
    client: httpx.AsyncClient, key: str, entry: ProviderIndexEntry
) -> ProviderBlock:
    response = await get(client, BASE + "/providers/" + key + ".json")
    response.raise_for_status()
    body = response.content
    if len(body) != entry.bytes or hashlib.sha256(body).hexdigest()[:16] != entry.hash:
        raise ValueError("Shard checksum mismatch")
    provider: ProviderData = json.loads(body, parse_float=Decimal)
    return checked_block(key, provider, entry)


def index(body: bytes) -> dict[str, ProviderIndexEntry]:
    entries = ProviderIndex.model_validate_json(body).providers
    if any(k != v.id for k, v in entries.items()) or len(
        {provider_id(k) for k in entries}
    ) != len(entries):
        raise ValueError("Invalid or conflicting provider identifiers")
    return entries


async def baseline(
    entries: dict[str, ProviderIndexEntry], requested: list[str]
) -> dict[str, ProviderBlock]:
    # Filter in PostgreSQL so a one-provider check never transfers or decodes
    # all the other providers. Match the receipt and block in one statement.
    statement = text("""
        SELECT b.key, h.value, b.value::text
          FROM snapshots
          CROSS JOIN LATERAL json_each(payload->'blocks') b
          JOIN LATERAL json_each_text(payload->'hashes') h ON h.key=b.key
         WHERE category='directory' AND name='index'
           AND b.key = ANY(CAST(:keys AS text[]))
    """)
    async with (await database()).connect() as db:
        rows = await db.execute(statement, {"keys": requested})

    def decode() -> dict[str, ProviderBlock]:
        result: dict[str, ProviderBlock] = {}
        for key, digest, payload in rows:
            entry = entries[key]
            if entry.hash == digest:
                try:
                    group = ProviderBlock.model_validate_json(payload)
                    validate_block(key, entry, group)
                except ValueError:
                    continue
                result[key] = group
        return result

    return await asyncio.to_thread(decode)


async def selected_blocks(
    client: httpx.AsyncClient, scope: Selection
) -> tuple[dict[str, ProviderBlock], set[str]]:
    """Never certify a whole directory from a partial read or a partial write."""
    response = await get(client, INDEX + INCLUDE)
    response.raise_for_status()
    entries = index(response.content)
    owners = scope.owners
    requested = [
        k for k in entries if scope.entire(provider_id(k)) or provider_id(k) in owners
    ]
    if not requested:
        return {}, set()
    cached = await baseline(entries, requested)
    semaphore = asyncio.Semaphore(4)

    async def read(key: str) -> ProviderBlock:
        entry = entries[key]
        if key in cached:
            return cached[key]
        async with semaphore:
            try:
                saved = await load("shards", key, VerifiedShard)
                if saved and saved.digest == entry.hash:
                    validate_block(key, entry, saved.block)
                    return saved.block
            except ValueError:
                pass
            fetched = await shard(client, key, entry)
            await save(
                "shards",
                key,
                VerifiedShard(
                    checked_at=datetime.now(UTC), digest=entry.hash, block=fetched
                ),
            )
            return fetched

    # Settle all writes before allowing this job to release its scheduler lock.
    results = await asyncio.gather(
        *(read(key) for key in requested), return_exceptions=True
    )
    blocks = {}
    failed = set()
    for key, result in zip(requested, results, strict=True):
        if isinstance(result, BaseException):
            if not scope.independent or not isinstance(result, FETCH_ERRORS):
                raise result
            # Scheduled providers can make progress independently. A manual
            # selection still validates all requested IDs before publishing.
            failed.add(provider_id(key))
            continue
        blocks[key] = result
    return blocks, failed


async def refresh_directory(
    client: httpx.AsyncClient,
) -> tuple[Source, Directory] | None:
    started = sync_started("Models.dev")
    cached = await load_cached()
    try:
        headers = {"If-None-Match": cached.etag} if cached and cached.etag else {}
        response = await get(client, INDEX + INCLUDE, headers=headers)
        if response.status_code == 304 and cached and headers:
            snapshot = cached
        else:
            response.raise_for_status()
            entries = index(response.content)
            hashes = {k: v.hash for k, v in entries.items()}
            changed = [
                k for k in entries if not cached or cached.hashes.get(k) != hashes[k]
            ]
            if not cached or len(changed) > 12:
                response_all = await get(client, CATALOG + INCLUDE)
                response_all.raise_for_status()
                blocks = await asyncio.to_thread(bulk, response_all.content, entries)
            else:
                blocks = {k: v for k, v in cached.blocks.items() if k in entries}
                semaphore = asyncio.Semaphore(4)

                async def update(key: str) -> None:
                    async with semaphore:
                        blocks[key] = await shard(client, key, entries[key])

                await asyncio.gather(*(update(key) for key in changed))
            snapshot = Directory(
                checked_at=datetime.now(UTC),
                etag=response.headers.get("etag"),
                hashes=hashes,
                blocks=blocks,
            )
        snapshot = await commit_snapshot(
            "directory",
            "index",
            snapshot,
            load_cached,
            unchanged=response.status_code == 304,
        )
        sync_checked("Models.dev", response.status_code, started)
        stale = False
    except FETCH_ERRORS as error:
        sync_failed(
            "Models.dev" if cached else "Models.dev index",
            error,
            "cache" if cached else "stable_feed",
            started,
        )
        if not cached:
            return None
        snapshot = cached
        stale = True
    return (
        Source(
            name="Models.dev", url=CATALOG, checked_at=snapshot.checked_at, stale=stale
        ),
        snapshot,
    )
