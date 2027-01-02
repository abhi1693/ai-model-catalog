"""Two refreshes share PostgreSQL but have independent clients and catalogs."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import delete
from sqlmodel import col

from catalog.console import console
from catalog.database import StoredSnapshot, database
from catalog.schemas.catalog import Catalog
from catalog.schemas.snapshots import Receipt, Snapshot
from catalog.services.catalog_store import publish, read_catalog
from catalog.services.refresh import refresh
from catalog.sources.cache import load, save
from catalog.sources.models_dev import endpoints
from tests.browser import directory, upstreams
from tests.market import MARKET_LISTINGS
from tests.test_console import events
from tests.test_sources import PROVIDER, URL, model


def browser_listings() -> frozenset[tuple[str, str]]:
    aliases = {"fireworks-ai": "fireworks", "google": "gemini"}
    return (
        MARKET_LISTINGS
        | {
            (aliases.get(provider, provider), key)
            for provider, row in directory().items()
            for key in row["models"]
        }
        | {
            ("cerebras", "inkling-2-small"),
            ("cerebras", "gpt-oss-120b"),
            ("openrouter", "lab/scale"),
            ("openrouter", "lab/partial"),
            ("openrouter", "lab/auto"),
            ("openrouter", "test/model:batch"),
            ("openrouter", "test/model%3Abatch"),
            *(("openrouter", f"test/model-{i}") for i in range(18)),
        }
    )


@pytest.mark.anyio
async def test_two_cold_publishers_and_overlapping_warm_refreshes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fixtures = upstreams()
    expected = sorted(browser_listings())
    barriers: dict[httpx.URL, asyncio.Barrier] = {}
    conditional: set[str] = set()

    async def respond(request: httpx.Request) -> httpx.Response:
        # Both clients have read the same row (or no row) before either HTTP
        # result can reach PostgreSQL. Do not depend on thread scheduling.
        url = str(request.url)
        if url == endpoints.STABLE:
            return httpx.Response(503)
        # Only the index determines whether the other directory URLs are used.
        if url not in {endpoints.LABS, endpoints.CATALOG + endpoints.INCLUDE}:
            await barriers.setdefault(request.url, asyncio.Barrier(2)).wait()
        if phase == "recheck" and request.headers.get("if-none-match") == '"unchanged"':
            conditional.add(url)
            return httpx.Response(304)
        response = await fixtures.handle_async_request(request)
        response.headers["ETag"] = '"unchanged"'
        return response

    async def worker() -> Catalog:
        collected = await refresh(httpx.MockTransport(respond))
        await publish(collected)
        return collected

    with console("backend"):
        async with asyncio.timeout(30):
            for phase in ("cold", "warm", "recheck"):
                async with asyncio.TaskGroup() as tasks:
                    first = tasks.create_task(worker())
                    second = tasks.create_task(worker())
                _, stored, _ = await read_catalog(None)
                assert stored is not None
                for catalog in first.result(), second.result(), stored:
                    assert (
                        sorted((m.provider, m.upstream_id) for m in catalog.models)
                        == expected
                    ), phase
                    assert not [s.name for s in catalog.sources if s.stale]
    assert endpoints.INDEX + endpoints.INCLUDE in conditional
    assert endpoints.LABS in conditional
    records = events(capsys)
    assert not [row for row in records if row["event"] == "source.failed"]
    assert [
        row["listings"] for row in records if row["event"] == "catalog.published"
    ] == [len(expected)] * 6


@pytest.mark.anyio
@pytest.mark.parametrize("status", [200, 304])
async def test_losing_refresh_uses_the_winners_content_receipt_and_check_time(
    status: int,
) -> None:
    now = datetime.now(UTC)
    original = Snapshot(
        checked_at=now,
        models=[model("new", "1", URL)],
        receipt=Receipt(source_url=URL, request_url=URL, revision=1, etag='"old"'),
    )
    winner = Snapshot(
        checked_at=now + timedelta(minutes=1),
        models=[model("new", "2", URL)],
        receipt=Receipt(source_url=URL, request_url=URL, revision=1, etag='"new"'),
    )
    if status == 304:
        await save("tariffs", "New", original)

    async def respond(request: httpx.Request) -> httpx.Response:
        if status == 304:
            assert request.headers["If-None-Match"] == '"old"'
        await save("tariffs", "New", winner)
        return httpx.Response(status, text="new,3")

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        source, snapshot = await PROVIDER.fetch(client)
    assert snapshot is not None
    assert snapshot.models[0].prices == winner.models[0].prices
    assert snapshot.receipt == winner.receipt
    assert snapshot.checked_at == source.checked_at == winner.checked_at
    assert not source.stale
    assert await load("tariffs", "New", Snapshot) == winner


@pytest.mark.anyio
@pytest.mark.parametrize("problem", ["provider", "url", "revision", "deleted"])
async def test_recheck_cannot_certify_an_unusable_replacement(problem: str) -> None:
    now = datetime.now(UTC)
    receipt = Receipt(source_url=URL, request_url=URL, revision=2, etag='"old"')
    cached = Snapshot(checked_at=now, models=[model("new", "1", URL)], receipt=receipt)
    await save("tariffs", "New", cached)

    async def respond(request: httpx.Request) -> httpx.Response:
        assert request.headers["If-None-Match"] == '"old"'
        if problem == "deleted":
            async with (await database()).begin() as db:
                await db.execute(
                    delete(StoredSnapshot).where(
                        col(StoredSnapshot.category) == "tariffs",
                        col(StoredSnapshot.name) == "New",
                    )
                )
        else:
            winner = cached.model_copy(
                deep=True, update={"checked_at": now + timedelta(seconds=1)}
            )
            assert winner.receipt
            if problem == "url":
                winner.receipt.request_url = URL + "/other"
            elif problem == "revision":
                winner.receipt.revision = 1
            else:
                winner.models[0].provider = "other"
            await save("tariffs", "New", winner)
        return httpx.Response(304)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        source, snapshot = await replace(PROVIDER, revision=2).fetch(client)
    assert source.stale and source.checked_at == now
    assert snapshot and snapshot.models[0].provider == "new"
    assert snapshot.receipt == receipt
