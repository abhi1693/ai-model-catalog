"""Collect registered sources concurrently and assemble one catalog revision."""

import asyncio

import httpx

from ..database import database
from ..schemas.catalog import Catalog
from ..sources.registry import DEFAULT_SOURCES, SourceRegistry
from ..sources.selection import Selection
from .merge import assemble
from .partial import combine
from .shared_publication import previous_catalog
from .sync import Run


async def refresh(
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    sources: SourceRegistry = DEFAULT_SOURCES,
    selection: Selection | None = None,
    report: Run | None = None,
) -> Catalog:
    await database()
    direct = sources.provider_ids
    prior = Catalog(sources=[], models=[])
    if selection is not None:
        sources = sources.selected(selection)
        try:
            prior = await previous_catalog()
        except LookupError:
            pass

    async with httpx.AsyncClient(
        transport=transport, timeout=10, headers={"User-Agent": "ai-model-catalog/0.1"}
    ) as client:
        providers = [
            asyncio.create_task(feed.fetch(client)) for feed in sources.providers
        ]
        directories = [
            asyncio.ensure_future(load(client, direct)) for load in sources.directories
        ]
        notices = [asyncio.create_task(feed.fetch(client)) for feed in sources.notices]
        comparisons = [
            asyncio.create_task(
                feed.fetch(
                    client,
                    cache_only=selection is not None and not selection.references,
                )
            )
            for feed in sources.comparisons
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
    books = [task.result() for task in comparisons]
    current = await asyncio.to_thread(
        assemble,
        sources,
        [task.result() for task in providers],
        [task.result() for task in directories],
        [task.result() for task in notices],
        [] if selection and selection.references else books,
        [task.result() for task in regions],
        [task.result() for task in supplements],
    )
    if report:
        report.observe(sources, current.sources)
        if selection and selection.references:
            report.observe(sources, [source for source, _ in books])
    if selection is None:
        return current
    return await asyncio.to_thread(
        combine, prior, current, selection, sources, books, report
    )
