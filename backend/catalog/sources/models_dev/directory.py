"""Fetch a bulk baseline once. Poll the upstream index and verify changed shards."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache

import httpx

from ...schemas.catalog import Source
from ..cache import FETCH_ERRORS, commit_snapshot, stored_payload
from ..diagnostics import get, sync_checked, sync_failed, sync_started
from .endpoints import BASE, CATALOG, INCLUDE, INDEX
from .parser import ProviderData, block, provider_id
from .schemas import (
    Directory,
    DirectoryContents,
    ProviderBlock,
    ProviderIndex,
    ProviderIndexEntry,
)


def checked_block(
    key: str, provider: ProviderData, entry: ProviderIndexEntry
) -> ProviderBlock:
    result = block(key, provider)
    if (
        len(result.models) != entry.model_count
        or result.info.name != entry.name
        or {m.model_type for m in result.models} != set(entry.types)
    ):
        raise ValueError("Provider does not match manifest")
    return result


def bulk(
    body: bytes, entries: dict[str, ProviderIndexEntry]
) -> dict[str, ProviderBlock]:
    data: dict[str, ProviderData] = json.loads(body, parse_float=Decimal)
    if data.keys() != entries.keys():
        raise ValueError("Provider set mismatch")
    return {key: checked_block(key, data[key], entry) for key, entry in entries.items()}


@lru_cache(maxsize=1)
def directory_contents(body: bytes) -> DirectoryContents:
    # A 304 advances the check time alone. Only identical PostgreSQL content can
    # reuse the large parsed directory, even if a receipt is missing or reused.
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
            entries = ProviderIndex.model_validate_json(response.content).providers
            if any(k != v.id for k, v in entries.items()) or len(
                {provider_id(k) for k in entries}
            ) != len(entries):
                raise ValueError("Invalid or conflicting provider identifiers")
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
                        response_one = await get(
                            client, BASE + "/providers/" + key + ".json"
                        )
                    response_one.raise_for_status()
                    entry = entries[key]
                    body = response_one.content
                    if (
                        len(body) != entry.bytes
                        or hashlib.sha256(body).hexdigest()[:16] != entry.hash
                    ):
                        raise ValueError("Shard checksum mismatch")
                    provider: ProviderData = json.loads(body, parse_float=Decimal)
                    blocks[key] = checked_block(key, provider, entry)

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
