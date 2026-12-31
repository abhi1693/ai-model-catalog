"""A source can be added without changing refresh, publication or HTTP routes."""

import asyncio
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Catalog, Offering, Source
from catalog.schemas.pricing import Prices
from catalog.schemas.snapshots import Notice, Snapshot
from catalog.services.refresh import refresh
from catalog.sources.cache import load
from catalog.sources.feeds import NoticeFeed, ProviderFeed
from catalog.sources.registry import SourceRegistry
from tests.postgres import execute

URL = "https://provider.example/models"
NOTICE = "https://provider.example/retirements"


def model(provider: str, price: str, url: str) -> Offering:
    return Offering(
        provider=provider,
        provider_name=provider.title(),
        upstream_id="org/shared",
        name="Shared",
        status="active",
        source=url,
        price_source=url,
        prices=Prices(input=Decimal(price), output=Decimal("2.00")),
    )


def parse(body: bytes) -> list[Offering]:
    # A new source need not publish JSON or use a global HTTP client.
    provider, price = body.decode().split(",")
    return [model(provider, price, URL)]


PROVIDER = ProviderFeed(provider="new", name="New", url=URL, parse=parse)
NOTICES = NoticeFeed(
    provider="new",
    name="New notices",
    url=NOTICE,
    parse=lambda text: {"org/shared": Notice(replacements=[text])},
)


async def directory(_client: httpx.AsyncClient, _direct: frozenset[str]) -> Catalog:
    url = "https://directory.example/list"
    return Catalog(
        sources=[Source(name="Directory", url=url, checked_at=None, stale=False)],
        models=[model(provider, "99", url) for provider in ("new", "other")],
    )


def read(sources: SourceRegistry, responses: dict[str, httpx.Response]) -> Catalog:
    seen = []

    def request(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        return responses[str(req.url)]

    catalog = asyncio.run(refresh(httpx.MockTransport(request), sources=sources))
    assert sorted(seen) == sorted(responses)
    return catalog


def test_a_registered_provider_and_notice_are_isolated_by_exact_identity() -> None:
    registry = SourceRegistry(
        providers=(PROVIDER,), directories=(directory,), notices=(NOTICES,)
    )
    responses = {
        URL: httpx.Response(200, text="new,0"),
        NOTICE: httpx.Response(200, text="org/new"),
    }
    catalog = read(registry, responses)
    assert len(catalog.models) == 2
    new, other = catalog.models
    assert new.prices is not None
    assert new.prices.input == Decimal(0) and new.has_rates
    assert new.source == new.price_source == URL
    assert (new.status, new.replacements, new.notice_source) == (
        "deprecated",
        ["org/new"],
        NOTICE,
    )
    assert other.prices is not None
    assert (
        other.prices.input == Decimal(99)
        and other.status == "active"
        and not other.replacements
    )
    assert other.provider == "other"
    checked = catalog.sources[0].checked_at
    assert checked is not None
    for invalid in [
        httpx.Response(503),
        httpx.Response(200, text="other,10"),
        httpx.Response(200, text="new,-2"),
    ]:
        catalog = read(
            registry,
            {URL: invalid, NOTICE: httpx.Response(200, text="org/updated")},
        )
        assert catalog.sources[0].stale and catalog.sources[0].checked_at == checked
        prices = catalog.models[0].prices
        assert prices is not None and prices.input == Decimal(0)
        assert catalog.models[0].replacements == ["org/updated"]
        assert not catalog.sources[-1].stale
    recovered = read(
        registry,
        {URL: httpx.Response(200, text="new,1.25"), NOTICE: httpx.Response(502)},
    )
    prices = recovered.models[0].prices
    assert prices is not None and prices.input == Decimal("1.25")
    assert not recovered.sources[0].stale
    assert recovered.sources[-1].stale and recovered.models[0].replacements == [
        "org/updated"
    ]


def test_only_registered_feeds_run_and_invalid_results_are_not_published() -> None:
    failed = read(
        SourceRegistry(providers=(PROVIDER,)),
        {URL: httpx.Response(200, text="wrong,1")},
    )
    assert not failed.models and failed.sources[0].stale
    assert failed.sources[0].checked_at is None
    assert asyncio.run(load("tariffs", "New", Snapshot)) is None
    missing = replace(PROVIDER, parse=lambda _: [])
    assert not read(
        SourceRegistry(providers=(missing,)), {URL: httpx.Response(200)}
    ).models


def test_registry_rejects_ambiguous_ownership_and_cache_paths() -> None:
    with pytest.raises(ValueError):
        SourceRegistry(providers=(PROVIDER, replace(PROVIDER, name="Other")))
    with pytest.raises(ValueError):
        SourceRegistry(providers=(PROVIDER,), notices=(replace(NOTICES, name="New"),))
    with pytest.raises(ValueError):
        SourceRegistry(notices=(NOTICES, replace(NOTICES, name="Second")))
    for bad in ["../escape", "", "/tmp/model", "bad\\name"]:
        with pytest.raises(ValueError):
            SourceRegistry(providers=(replace(PROVIDER, name=bad),))
    with pytest.raises(ValueError):
        SourceRegistry(
            providers=(replace(PROVIDER, url="http://provider.example/models"),)
        )


def test_text_classification_survives_reading_last_good_direct_snapshot() -> None:
    from catalog.sources.openrouter import feed

    body = {
        "data": [
            {
                "id": "old/text",
                "name": "Text",
                "architecture": {"output_modalities": ["text"]},
            },
            {
                "id": "old/audio",
                "name": "Audio",
                "architecture": {"output_modalities": ["audio"]},
            },
        ]
    }
    registry = SourceRegistry(providers=(feed,))
    fresh = read(registry, {feed.url: httpx.Response(200, json=body)})
    assert [m.model_type for m in fresh.models] == ["chat", None]
    # The last good snapshot is allowed to contain just the raw provider fields.

    execute(
        """UPDATE snapshots SET payload=payload::jsonb #- '{models,0,model_type}'"""
    )
    fallback = read(registry, {feed.url: httpx.Response(503)})
    assert fallback.sources[0].stale
    assert fallback.models == fresh.models


def test_a_reassigned_feed_name_cannot_relabel_a_cached_providers_prices() -> None:
    read(
        SourceRegistry(providers=(PROVIDER,)),
        {URL: httpx.Response(200, text="new,0")},
    )
    other = replace(
        PROVIDER, provider="different", url="https://different.example/models"
    )
    catalog = read(SourceRegistry(providers=(other,)), {other.url: httpx.Response(503)})
    assert not catalog.models
    assert catalog.sources[0].checked_at is None and catalog.sources[0].stale


def test_conditional_refresh_rechecks_validated_snapshot_without_reparsing() -> None:
    calls = []

    def server(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(
                200,
                text="new,3",
                headers={
                    "ETag": '"first"',
                    "Last-Modified": "Wed, 06 Jan 2027 08:00:00 GMT",
                },
            )
        return httpx.Response(304) if len(calls) == 2 else httpx.Response(500)

    def collect(feed: ProviderFeed) -> Catalog:
        return asyncio.run(
            refresh(
                httpx.MockTransport(server),
                sources=SourceRegistry(providers=(feed,)),
            )
        )

    first = collect(PROVIDER)
    initial_check = first.sources[0].checked_at
    assert initial_check is not None
    second = collect(
        replace(PROVIDER, parse=lambda body: pytest.fail("304 has no body"))
    )
    assert calls[1].headers.get("If-None-Match") == '"first"'
    assert calls[1].headers.get("If-Modified-Since") == "Wed, 06 Jan 2027 08:00:00 GMT"
    assert second.models == first.models and not second.sources[0].stale
    rechecked = second.sources[0].checked_at
    assert rechecked is not None and rechecked > initial_check
    fallback = collect(PROVIDER)
    assert fallback.sources[0].stale
    assert fallback.sources[0].checked_at == rechecked
    changed = collect(replace(PROVIDER, url="https://other.example/pricing"))
    assert "If-None-Match" not in calls[-1].headers and not changed.models


def test_invalid_snapshot_cannot_be_revalidated_by_a_304() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers)
        return (
            httpx.Response(200, text="new,0", headers={"etag": '"ok"'})
            if len(seen) == 1
            else httpx.Response(304)
        )

    def collect() -> Catalog:
        return asyncio.run(
            refresh(
                httpx.MockTransport(handler),
                sources=SourceRegistry(providers=(PROVIDER,)),
            )
        )

    assert collect().models
    execute(
        """UPDATE snapshots SET payload=jsonb_set(payload::jsonb, '{models,0,provider}', '"wrong"')"""
    )
    bad = collect()
    assert not bad.models and bad.sources[0].checked_at is None
    assert "If-None-Match" not in seen[-1]


def test_conditional_notice_is_bound_to_document_as_well_as_public_url() -> None:
    seen = []

    def run(document_url: str) -> Source:
        def server(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            if len(seen) == 1:
                return httpx.Response(200, text="next", headers={"etag": '"1"'})
            return httpx.Response(304)

        notices = replace(NOTICES, document_url=document_url)
        response = asyncio.run(
            refresh(
                httpx.MockTransport(server),
                sources=SourceRegistry(notices=(notices,)),
            )
        )
        return response.sources[0]

    assert run(NOTICE + ".md").checked_at
    changed = run(NOTICE + ".txt")
    assert changed.stale and not changed.checked_at
    assert "if-none-match" not in seen[-1].headers


def test_conditional_check_does_not_rewrite_snapshot_body() -> None:
    registry = SourceRegistry(providers=(PROVIDER,))
    first = read(
        registry, {URL: httpx.Response(200, text="new,1", headers={"etag": '"v1"'})}
    )
    execute(
        """CREATE FUNCTION prevent_body_update() RETURNS trigger LANGUAGE plpgsql AS $$
               BEGIN RAISE EXCEPTION 'unexpected rewrite'; END; $$;
               CREATE TRIGGER immutable_body BEFORE UPDATE OF payload ON snapshots
               FOR EACH ROW EXECUTE FUNCTION prevent_body_update()"""
    )
    second = read(registry, {URL: httpx.Response(304)})
    assert not second.sources[0].stale
    assert second.sources[0].checked_at != first.sources[0].checked_at
    failed = read(registry, {URL: httpx.Response(200, text="new,2")})
    assert failed.sources[0].stale
    assert failed.sources[0].checked_at == second.sources[0].checked_at
    assert failed.models == first.models


@pytest.mark.anyio
async def test_slow_writer_cannot_replace_a_newer_snapshot() -> None:
    from datetime import UTC, datetime, timedelta

    from catalog.sources.cache import recheck, save

    now = datetime.now(UTC)
    old = Snapshot(checked_at=now, models=[model("new", "1", URL)])
    new = Snapshot(
        checked_at=now + timedelta(minutes=1), models=[model("new", "2", URL)]
    )
    await save("tariffs", "New", new)
    with pytest.raises(ValueError):
        await save("tariffs", "New", old)
    with pytest.raises(ValueError):
        await recheck("tariffs", "New", old)
    assert await load("tariffs", "New", Snapshot) == new


@pytest.mark.anyio
@pytest.mark.parametrize("failure", [asyncio.CancelledError, RuntimeError])
async def test_interrupted_refresh_drains_siblings_before_closing_the_client(
    failure: type[BaseException],
) -> None:
    ready = asyncio.Event()
    finished: set[str] = set()
    waiting: set[str] = set()
    release = asyncio.Event()

    async def check(request: httpx.Request) -> httpx.Response:
        if str(request.url) == URL:
            await ready.wait()
            raise failure()
        waiting.add(str(request.url))
        if len(waiting) == 2:
            ready.set()
        try:
            await release.wait()
        finally:
            await asyncio.sleep(0)
            finished.add(str(request.url))
        return httpx.Response(503)

    other = replace(PROVIDER, name="Other", provider="other", url=URL + "/other")
    sources = SourceRegistry(providers=(PROVIDER, other), notices=(NOTICES,))
    try:
        async with asyncio.timeout(5):
            with pytest.raises(failure):
                await refresh(httpx.MockTransport(check), sources=sources)
        assert finished == {NOTICE, other.url}
    finally:
        release.set()


@pytest.mark.anyio
async def test_shutdown_lets_each_source_finish_cancellation_once() -> None:
    ready = asyncio.Event()
    waiting: set[str] = set()
    drained: set[str] = set()
    blocked = asyncio.Event()

    async def check(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        waiting.add(url)
        if len(waiting) == 2:
            ready.set()
        try:
            await blocked.wait()
        finally:
            if url == NOTICE:
                # A slow cleanup can outlive the first cancelled sibling.
                await asyncio.sleep(0.05)
            drained.add(url)
        return httpx.Response(503)

    sources = SourceRegistry(providers=(PROVIDER,), notices=(NOTICES,))
    async with asyncio.timeout(5):
        run = asyncio.create_task(refresh(httpx.MockTransport(check), sources=sources))
        await ready.wait()
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run
    assert drained == {URL, NOTICE}


@pytest.mark.anyio
async def test_shutdown_drains_an_inflight_snapshot_read() -> None:
    from sqlalchemy import text

    from catalog.database import database
    from catalog.sources.cache import stored_payload

    async with asyncio.timeout(5):
        async with (await database()).begin() as locker:
            await locker.execute(text("LOCK TABLE snapshots IN ACCESS EXCLUSIVE MODE"))
            read = asyncio.create_task(stored_payload("tariffs", "New"))
            blocked = text(
                "SELECT EXISTS (SELECT FROM pg_locks WHERE NOT granted "
                "AND relation = 'snapshots'::regclass AND mode = 'AccessShareLock')"
            )
            while not await locker.scalar(blocked):
                await asyncio.sleep(0.01)
            read.cancel()
            # Wait until the lock releases before returning the connection.
            done, _ = await asyncio.wait([read], timeout=0.1)
            assert not done
        with pytest.raises(asyncio.CancelledError):
            await read
        assert await stored_payload("tariffs", "New") is None
