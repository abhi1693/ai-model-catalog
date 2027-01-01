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
        providers = [
            asyncio.create_task(feed.fetch(client)) for feed in sources.providers
        ]
        directories = [
            asyncio.ensure_future(load(client, sources.provider_ids))
            for load in sources.directories
        ]
        notices = [asyncio.create_task(feed.fetch(client)) for feed in sources.notices]
        comparisons = [
            asyncio.create_task(feed.fetch(client)) for feed in sources.comparisons
        ]
        regions = [asyncio.create_task(feed.fetch(client)) for feed in sources.regions]
        supplements = [
            asyncio.create_task(feed.fetch(client)) for feed in sources.supplements
        ]
        checks = (
            *providers,
            *directories,
            *notices,
            *comparisons,
            *regions,
            *supplements,
        )
        try:
            await asyncio.gather(*checks)
        except BaseException:
            # gather returns at the first failure. Finish every transaction before
            # closing the HTTP client or letting shutdown dispose the database pool.
            for check in checks:
                # Cancelling gather already cancelled its children. A second
                # cancellation can interrupt the driver's PostgreSQL cleanup.
                if not isinstance(check, asyncio.Task) or not check.cancelling():
                    check.cancel()
            await asyncio.gather(*checks, return_exceptions=True)
            raise
    return await asyncio.to_thread(
        assemble,
        sources,
        [task.result() for task in providers],
        [task.result() for task in directories],
        [task.result() for task in notices],
        [task.result() for task in comparisons],
        [task.result() for task in regions],
        [task.result() for task in supplements],
    )
