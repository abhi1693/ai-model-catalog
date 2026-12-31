"""Fetch a bulk baseline once. Poll the upstream index and verify changed shards."""

import asyncio
import hashlib
import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx

from ...schemas.catalog import Source
from ..cache import FETCH_ERRORS, save
from .endpoints import BASE, CATALOG, INCLUDE, INDEX
from .parser import ProviderData, block, provider_id
from .schemas import Directory, ProviderBlock, ProviderIndexEntry

log = logging.getLogger(__name__)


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


def load_cached(file: Path) -> Directory | None:
    try:
        snapshot = Directory.model_validate_json(file.read_bytes())
        if snapshot.blocks.keys() != snapshot.hashes.keys():
            return None
        return snapshot
    except (OSError, ValueError):
        return None


async def refresh_directory(
    client: httpx.AsyncClient, path: Path
) -> tuple[Source, Directory] | None:
    file = path / "models-tariffs.json"
    cached = await asyncio.to_thread(load_cached, file)
    try:
        headers = {"If-None-Match": cached.etag} if cached and cached.etag else {}
        response = await client.get(INDEX + INCLUDE, headers=headers)
        if response.status_code == 304 and cached:
            snapshot = cached.model_copy(update={"checked_at": datetime.now(UTC)})
        else:
            response.raise_for_status()
            index = response.json()
            if index.get("version") != 1 or not index.get("providers"):
                raise ValueError("Bad manifest")
            entries = {
                key: ProviderIndexEntry.model_validate(entry)
                for key, entry in index["providers"].items()
            }
            if any(k != v.id for k, v in entries.items()) or len(
                {provider_id(k) for k in entries}
            ) != len(entries):
                raise ValueError("Invalid or conflicting provider identifiers")
            hashes = {k: v.hash for k, v in entries.items()}
            changed = [
                k for k in entries if not cached or cached.hashes.get(k) != hashes[k]
            ]
            if not cached or len(changed) > 12:
                response_all = await client.get(CATALOG + INCLUDE)
                response_all.raise_for_status()
                blocks = await asyncio.to_thread(bulk, response_all.content, entries)
            else:
                blocks = {k: v for k, v in cached.blocks.items() if k in entries}
                semaphore = asyncio.Semaphore(4)

                async def update(key: str) -> None:
                    async with semaphore:
                        response_one = await client.get(
                            BASE + "/providers/" + key + ".json"
                        )
                    response_one.raise_for_status()
                    entry = entries[key]
                    body = response_one.content
                    if (
                        len(body) != entry.bytes
                        or hashlib.sha256(body).hexdigest()[:16] != entry.hash
                    ):
                        raise ValueError("Shard checksum mismatch")
                    blocks[key] = checked_block(
                        key, json.loads(body, parse_float=Decimal), entry
                    )

                await asyncio.gather(*(update(key) for key in changed))
            snapshot = Directory(
                checked_at=datetime.now(UTC),
                etag=response.headers.get("etag"),
                hashes=hashes,
                blocks=blocks,
            )
        await asyncio.to_thread(save, file, snapshot)
        stale = False
    except FETCH_ERRORS as error:
        log.warning("Experimental index refresh failed (%s)", type(error).__name__)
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
