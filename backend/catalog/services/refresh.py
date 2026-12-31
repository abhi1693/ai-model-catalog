"""Collect registered sources concurrently and assemble one catalog revision."""

import asyncio

import httpx

from ..database import database
from ..schemas.catalog import Catalog
from ..sources.registry import DEFAULT_SOURCES, SourceRegistry
from .merge import assemble


async def refresh(
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    sources: SourceRegistry = DEFAULT_SOURCES,
) -> Catalog:
    await database()
    async with httpx.AsyncClient(
        transport=transport, timeout=10, headers={"User-Agent": "ai-model-catalog/0.1"}
    ) as client:
        (
            providers,
            directories,
            notices,
            comparisons,
            regions,
            supplements,
        ) = await asyncio.gather(
            asyncio.gather(*(feed.fetch(client) for feed in sources.providers)),
            asyncio.gather(
                *(load(client, sources.provider_ids) for load in sources.directories)
            ),
            asyncio.gather(*(feed.fetch(client) for feed in sources.notices)),
            asyncio.gather(*(feed.fetch(client) for feed in sources.comparisons)),
            asyncio.gather(*(feed.fetch(client) for feed in sources.regions)),
            asyncio.gather(*(feed.fetch(client) for feed in sources.supplements)),
        )
    return await asyncio.to_thread(
        assemble,
        sources,
        providers,
        directories,
        notices,
        comparisons,
        regions,
        supplements,
    )
