import asyncio
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Unpack

import pytest
from fastapi.testclient import TestClient

from catalog import worker
from catalog.api import application as api
from catalog.schemas.catalog import Catalog, Offering, Source, Status
from catalog.schemas.pricing import CacheCost, Multiplier
from catalog.services.history import History
from catalog.sources.listings import ListingFields, listing, tokens
from tests import startup
from tests.postgres import execute
from tests.test_discovery import rpc
from tests.test_rich import Remote

START = datetime(2027, 1, 5, tzinfo=UTC)
URL = "https://rates.example.org"


def sample(
    price: str = "0",
    key: str = "a/B",
    *,
    name: str | None = None,
    status: Status = "active",
    **fields: Unpack[ListingFields],
) -> Offering:
    return listing(
        "alpha",
        "Alpha",
        URL,
        key,
        tokens(Decimal(price), Decimal(3)),
        name=name,
        status=status,
        **fields,
    )


def book(*models: Offering, stale: bool = False) -> Catalog:
    return Catalog(
        models=list(models),
        sources=[Source(name="A", url=URL, checked_at=START, stale=stale)],
    )


def test_first_token_tariff_keeps_each_new_charge_separate() -> None:
    from catalog.services.change_details import rate_changes
    from catalog.services.history import state

    after = state(sample())
    before = after.model_copy(update={"tariff": None, "prices": None})
    details = rate_changes(before, after, "price")
    assert [(d.label, d.before, d.after, d.unit) for d in details] == [
        ("Input", None, "$0.00", "per 1M tokens"),
        ("Output", None, "$3.00", "per 1M tokens"),
    ]


def test_history_follows_prices_from_the_directory_to_a_live_route(
    remote: Remote,
) -> None:
    from xml.etree import ElementTree

    from catalog.schemas.catalog import Route
    from catalog.schemas.pricing import Tariff

    model = "CohereLabs/c4ai-command-r-08-2024"
    router = "https://router.huggingface.co/v1/models"
    identity = ("huggingface", "Hugging Face")
    prices = (Decimal("0.15"), Decimal("0.60"))
    original = listing(*identity, "https://models.dev/api.json", model, tokens(*prices))
    route = Route(
        id="cohere",
        source=router,
        tariff=Tariff(rates=tokens(*prices, CacheCost())),
    )
    routed = listing(*identity, router, model, [], routes=[route])
    params = {"provider": "huggingface", "upstream_id": model, "kind": "price"}
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        record = History().record
        client.portal.call(record, book(original), START)
        client.portal.call(record, book(routed), START + timedelta(hours=1))
        full = client.get("/v1/changes", params=params).json()["items"][0]
        compact = client.get(
            "/v1/changes", params={**params, "compact": "true"}
        ).json()["items"][0]
        assert full["before"]["prices"]["input"] == "0.15"
        assert full["after"]["routes"][0]["id"] == "cohere"
        assert full["details"] == compact["details"]
        change, source, listing_source = compact["details"]
        assert change["label"] == "Pricing moved to cohere route"
        assert change["after"] == "Rates unchanged"
        assert [
            (r["label"], r["after"], r["unit"]) for r in change["route_changes"]
        ] == [
            ("Input", "$0.15", "per 1M tokens"),
            ("Output", "$0.60", "per 1M tokens"),
        ]
        assert source["label"] == "Price source"
        assert source["before"] == "models.dev"
        assert source["after"] == listing_source["after"] == "router.huggingface.co"
        for detail in [source, listing_source]:
            assert detail["before_origin"] == "third_party"
            assert detail["after_origin"] == "official"
        feed = client.get("/v1/changes.rss", params=params)
        summary = ElementTree.fromstring(feed.content).findtext(
            ".//item/description", ""
        )
        assert "Pricing moved to cohere route" in summary
        assert "Rates unchanged" in summary and "$0.15 per 1M tokens" in summary
        assert "Removed" not in summary and "Unpriced" not in summary
        assert "models.dev (third party) → router.huggingface.co (official)" in summary
        route.source = original.source
        assert route.tariff is not None
        route.tariff.rates[0].price = Decimal("0.20")
        client.portal.call(record, book(routed), START + timedelta(hours=2))
        updates = client.get("/v1/changes", params=params).json()["items"]
        rate, evidence = updates[0]["details"][0]["route_changes"]
        assert rate["after"] == "$0.20" and "after_origin" not in rate
        assert evidence["label"] == "Source"
        assert evidence["before_origin"] == "official"
        assert evidence["after_origin"] == "third_party"


def test_price_source_switches_are_opt_in_and_do_not_move_the_last_price_date(
    remote: Remote,
) -> None:
    from catalog.sources import nanogpt, openrouter
    from catalog.sources.models_dev.endpoints import CATALOG

    model = listing(
        "nano-gpt", "NanoGPT", CATALOG, "a/B", tokens(Decimal("0.1"), Decimal("0.5"))
    )
    params = {"provider": "nano-gpt", "upstream_id": "a/B", "kind": "price"}
    with TestClient(api.app, base_url="http://localhost:8100") as client:
        startup.publish(client)
        assert client.portal
        record = History().record
        client.portal.call(record, book(model), START)
        model.price_source = nanogpt.URL
        client.portal.call(record, book(model), START + timedelta(hours=1))
        # A listing-only change must not displace a price source update.
        model.source = nanogpt.URL
        client.portal.call(record, book(model), START + timedelta(hours=2))
        model.price_source = CATALOG
        client.portal.call(record, book(model), START + timedelta(hours=3))
        path = "/v1/changes"
        assert not client.get(path, params=params).json()["items"]
        options: dict[str, str | int | bool] = {
            **params,
            "compact": True,
            "include_price_sources": True,
            "limit": 1,
        }
        page = client.get(path, params=options).json()
        assert page["last_price_change"] is None and page["has_more"]
        (latest,) = page["items"]
        assert latest["kinds"] == ["evidence"] and "before" not in latest
        (change,) = latest["details"]
        assert change["before_origin"] == "official"
        assert change["after_origin"] == "third_party"
        older = client.get(path, params={**options, "before": latest["id"]}).json()
        assert not older["has_more"]
        (first,) = older["items"]
        assert first["details"][0]["after_origin"] == "official"
        newer = rpc(
            client,
            "tools/call",
            {"name": "list_changes", "arguments": {**options, "after": first["id"]}},
        )
        following = client.get(path, params={**options, "after": first["id"]}).json()
        assert newer["structuredContent"] == following
        assert following["items"] == [latest]
        # A different provider or a lookalike URL is not authoritative.
        for step, url in enumerate([openrouter.URL, nanogpt.URL + "&other=1"], 4):
            model.price_source = url
            client.portal.call(record, book(model), START + timedelta(hours=step))
            event = client.get(path, params=options).json()["items"][0]
            assert "after_origin" not in event["details"][0]


@pytest.mark.anyio
@pytest.mark.parametrize("routed", [False, True])
async def test_source_only_updates_for_routes_and_components_keep_the_price_date(
    routed: bool,
) -> None:
    from catalog.schemas.catalog import Route
    from catalog.schemas.changes import ChangeQuery
    from catalog.sources import huggingface
    from catalog.sources.models_dev.endpoints import CATALOG

    row = listing(
        "huggingface",
        "Hugging Face",
        huggingface.URL,
        "sample",
        tokens(Decimal(1), Decimal(2)),
    )
    assert row.tariff
    charge = row.tariff.rates[0]
    if routed:
        row.routes = [
            Route(id="west", source=CATALOG, tariff=row.tariff),
            Route(id="east", source=huggingface.URL, tariff=row.tariff),
        ]
        row.tariff = row.prices = row.price_source = None
    else:
        charge.source = CATALOG
    store = History()
    await store.record(book(row), START)
    if routed:
        row.routes[0].source = huggingface.URL
    else:
        charge.source = None  # Uses the listing's primary price source.
    await store.record(book(row), START + timedelta(hours=1))
    query = ChangeQuery(
        provider=row.provider, upstream_id=row.upstream_id, kind="price"
    )
    assert not (await store.read(query)).items
    query.include_price_sources = True
    page = await store.read(query)
    assert page.last_price_change is None
    (change,) = page.items
    assert change.kinds == ["evidence"]
    (detail,) = change.details
    assert detail.label == (
        "west route price source" if routed else "Text input price source"
    )
    assert detail.before_origin == "third_party" and detail.after_origin == "official"
    # Existing databases can contain a source switch recorded as a price edit.
    execute("UPDATE events SET kinds=ARRAY['price'] WHERE kinds=ARRAY['evidence']")
    query.limit = 2
    (archived,) = (await store.read(query)).items
    assert archived == change
    query.kind = "evidence"
    assert (await store.read(query)).items == [change]
    charge.price = Decimal("1.12")
    now = START + timedelta(hours=2)
    await store.record(book(row), now)
    query.kind = "price"
    query.include_price_sources = False
    prices = await store.read(query)
    assert prices.last_price_change == now
    assert len(prices.items) == 1 and prices.items[0].kinds == ["price"]


def test_route_move_preserves_zero_rates_and_real_changes_in_both_directions() -> None:
    from catalog.schemas.catalog import Route
    from catalog.services.change_details import rate_changes
    from catalog.services.history import state

    original = state(sample("0"))
    route = Route(id="cloud", source=URL, tariff=sample("0.05").tariff)
    routed = original.model_copy(
        update={"prices": None, "tariff": None, "routes": [route]}
    )
    (forward,) = rate_changes(original, routed, "price")
    (reverse,) = rate_changes(routed, original, "price")
    assert forward.label == "Pricing moved to cloud route"
    assert reverse.label == "Pricing moved from cloud route to default"
    assert forward.after == reverse.after == "Rates changed"
    (increase,) = forward.route_changes
    (decrease,) = reverse.route_changes
    assert increase.before == decrease.after == "$0.00"
    assert increase.after == decrease.before == "$0.05"
    route.tariff = None
    lost = rate_changes(original, routed, "price")
    assert [(d.label, d.after) for d in lost[:2]] == [("Input", None), ("Output", None)]


@pytest.mark.anyio
async def test_history_establishes_a_baseline_once_and_preserves_exact_prices() -> None:
    from catalog.schemas.changes import ChangeQuery

    query = ChangeQuery(provider="alpha", upstream_id="a/B")
    store = History()
    await store.record(book(sample()), START)
    await store.record(book(sample("0.000")), START + timedelta(minutes=10))
    await store.record(book(sample("9"), stale=True), START + timedelta(minutes=15))
    await store.record(book(), START + timedelta(minutes=20))
    page = await store.read(query)
    assert (
        page.first_observed_at == START
        and page.last_price_change is None
        and page.items == []
    )
    when = START + timedelta(hours=1)
    await store.record(book(sample("1.23", context=5000), sample(key="a/b")), when)
    page = await History().read(query)
    assert page.last_price_change == when
    assert len(page.items) == 1
    assert page.items[0].kinds == ["price", "limits"]
    assert [d.label for d in page.items[0].details] == ["Input", "Context window"]
    assert page.items[0].details[0].before == "$0.00"
    assert page.items[0].details[0].after == "$1.23"
    before, after = page.items[0].before, page.items[0].after
    assert before is not None and before.prices is not None
    assert before.prices.input == Decimal(0)
    assert after is not None and after.prices is not None
    assert after.prices.input == Decimal("1.23")
    first = await store.read(ChangeQuery(limit=1))
    assert first.has_more and first.items[0].kinds == ["listed"]
    assert first.items[0].details[0].after == "Active"
    rest = await store.read(ChangeQuery(before=first.items[0].id))
    assert len(rest.items) == 1 and not rest.has_more
    assert not (await store.read(ChangeQuery(after=first.latest_id))).items
    assert len((await store.read(ChangeQuery(kind="price", since=START))).items) == 1
    assert not (await store.read(ChangeQuery(since=when + timedelta(seconds=1)))).items
    await store.record(
        book(sample("1.23", context=5000, status="deprecated")),
        when + timedelta(minutes=1),
    )
    assert (await store.read(ChangeQuery(after=first.latest_id))).items[0].kinds == [
        "lifecycle"
    ]


@pytest.mark.anyio
async def test_history_detects_cache_only_changes_and_ignores_plans() -> None:
    from catalog.schemas.changes import ChangeQuery

    store = History()
    await store.record(book(sample()), START)
    item = sample()
    assert item.tariff is not None
    item.tariff.rates[0].cache = CacheCost(write={"30m": Decimal("2.5")})
    await store.record(
        book(item, sample(key="plan", access="oauth_plan")), START + timedelta(hours=1)
    )
    (event,) = (await store.read(ChangeQuery())).items
    assert event.details[0].label == "Cache write · 30m"
    assert event.after is not None
    assert event.after.tariff is not None
    cache = event.after.tariff.rates[0].cache
    assert cache is not None
    assert event.kinds == ["price"]
    assert cache.write == {"30m": Decimal("2.5")}


def test_change_feed_http_and_mcp_read_the_same_durable_data(remote: Remote) -> None:
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        path = "/v1/changes"
        params = {"provider": "alpha", "upstream_id": "org/model"}
        first = client.get(path, params=params)
        assert first.status_code == 200 and first.json()["first_observed_at"]
        assert first.json()["items"] == []
        bad_queries: Sequence[Mapping[str, str | int]] = [
            {"limit": 0},
            {"limit": 51},
            {"after": -1},
            {"kind": "nonsense"},
            {"since": "2027-01-05"},
            {"extra": "no"},
        ]
        for invalid in bad_queries:
            assert client.get(path, params=invalid).status_code == 422
        result = rpc(
            client, "tools/call", {"name": "list_changes", "arguments": params}
        )
        assert result["structuredContent"] == first.json()


def test_unavailable_baseline_isolated_from_catalog_requests(remote: Remote) -> None:
    execute("ALTER TABLE baseline RENAME COLUMN state TO unavailable")
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        assert client.get("/v1/browse").is_success
        assert client.get("/v1/changes").status_code == 503


@pytest.mark.anyio
async def test_change_groups_are_atomic_for_filters_cursors_and_search() -> None:
    from catalog.schemas.changes import ChangeQuery

    store = History()
    await store.record(book(sample(name="Blue Moon")), START)
    await store.record(
        book(
            sample(
                price="0.5",
                name="Blue Moon",
                status="deprecated",
                replacements=["next"],
                notice_source=URL,
                capabilities={"tools": True},
            )
        ),
        START + timedelta(hours=1),
    )
    await store.record(
        book(sample(price="1", name="Blue Moon", capabilities={"tools": True})),
        START + timedelta(hours=2),
    )
    page = await store.read(ChangeQuery(kind="lifecycle", limit=1))
    assert page.has_more and page.providers == ["alpha"]
    assert page.items[0].id == page.latest_id
    past = await store.read(
        ChangeQuery(before=page.items[0].id, q="BLUE moon", compact=True)
    )
    assert len(past.items) == 1 and not past.has_more
    (first,) = past.items
    assert first.kinds == ["price", "lifecycle", "capabilities", "evidence"]
    assert first.before is None and first.after is None and first.name == "Blue Moon"
    assert {d.label for d in first.details} >= {
        "Status",
        "Replacement",
        "Notice source",
        "Tools",
    }
    assert not (await store.read(ChangeQuery(q="%"))).items
    assert len((await store.read(ChangeQuery(q="ALPHA/A/b"))).items) == 2
    assert not (await store.read(ChangeQuery(provider="Alpha"))).items
    assert (await store.read(ChangeQuery(after=first.id))).items == page.items


@pytest.mark.anyio
async def test_filtered_page_includes_global_cursor_and_providers_in_one_read() -> None:
    from sqlalchemy import event

    from catalog.database import database
    from catalog.schemas.changes import ChangeQuery

    store = History()
    await store.record(book(sample()), START)
    assert (await store.read(ChangeQuery())).providers == []
    await store.record(
        book(sample("1"), sample().model_copy(update={"provider": "zulu"})),
        START + timedelta(hours=1),
    )
    await store.record(book(sample("2")), START + timedelta(hours=2))
    statements: list[str] = []

    def count(_conn: object, _cursor: object, sql: str, *_args: object) -> None:
        statements.append(sql)

    engine = (await database()).sync_engine
    event.listen(engine, "before_cursor_execute", count)
    try:
        page = await store.read(ChangeQuery(provider="zulu", limit=1))
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert page.providers == ["alpha", "zulu"]
    assert page.latest_id == 3
    assert [item.id for item in page.items] == [2]
    assert page.first_observed_at is None
    # Set isolation, verify the revision, read global metadata, stream the page.
    assert len(statements) <= 4


def test_change_rss_is_filterable_conditional_and_escapes_untrusted_labels(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xml.etree import ElementTree

    from catalog.schemas.catalog import Route

    monkeypatch.setenv("CATALOG_SITE_URL", "https://catalog.example")
    monkeypatch.setenv("CATALOG_API", "https://api.example")
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        path = "/v1/changes.rss"
        empty = client.get(path)
        assert empty.status_code == 200
        assert empty.headers["content-type"].startswith("application/rss+xml")
        assert ElementTree.fromstring(empty.content).findall("./channel/item") == []
        store = History()
        key = "lab/a&b ?#+"
        name = "A & B <test>"
        assert client.portal
        client.portal.call(store.record, book(sample(key=key, name=name)), START)
        changed = sample("0.45", key=key, name=name, context=10000)
        changed.routes = [
            Route(id="east & west", source=URL, tariff=sample("0.345").tariff)
        ]
        client.portal.call(store.record, book(changed), START + timedelta(hours=1))
        params = {"provider": "alpha", "q": "a&b", "kind": "price"}
        response = client.get(path, params=params)
        root = ElementTree.fromstring(response.content)
        assert root.attrib["version"] == "2.0"
        channel = root.find("channel")
        assert channel is not None
        assert channel.findtext("link", "").startswith(
            "https://catalog.example/changes"
        )
        self_link = channel.find("{http://www.w3.org/2005/Atom}link")
        assert self_link is not None
        assert self_link.attrib["href"].startswith(
            "https://api.example/v1/changes.rss?"
        )
        (item,) = channel.findall("item")
        assert name in item.findtext("title", "")
        assert (
            item.findtext("link")
            == "https://catalog.example/models/alpha/lab/a%26b%20%3F%23%2B"
        )
        description = item.findtext("description", "")
        assert "Input" in description and "$0.45" in description
        assert "Context window" in description
        assert (
            "east &amp; west route Added<br>Input $0.345 per 1M tokens" in description
        )
        assert item.findtext("pubDate") == "Tue, 05 Jan 2027 01:00:00 GMT"
        guid = item.find("guid")
        assert guid is not None
        assert guid.attrib["isPermaLink"] == "false"
        assert item.findtext("guid") == ElementTree.fromstring(
            client.get(path).content
        ).findtext("channel/item/guid")
        assert (
            client.get(
                path, params=params, headers={"If-None-Match": response.headers["ETag"]}
            ).status_code
            == 304
        )
        assert client.head(path, params=params).headers["content-length"] == str(
            len(response.content)
        )
        assert client.get(path + "?kind=unknown").status_code == 422
        assert client.get(path + "?before=3").status_code == 422
        assert not ElementTree.fromstring(
            client.get(path + "?provider=other").content
        ).findall("channel/item")
        execute("DELETE FROM history_revision")
        assert client.get(path).status_code == 503


def test_rss_links_do_not_reflect_an_untrusted_host(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CATALOG_SITE_URL", raising=False)
    monkeypatch.delenv("CATALOG_API", raising=False)
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        path = "/v1/changes.rss"
        assert "http://127.0.0.1:3000/changes" in client.get(path).text
        assert (
            "evil.example"
            not in client.get(path, headers={"Host": "evil.example"}).text
        )


@pytest.mark.anyio
async def test_compact_history_reports_changes_to_conditional_rates_and_explicit_cache() -> (
    None
):
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import CacheRates, RateOverride

    row = sample()
    assert row.tariff is not None
    rate = row.tariff.rates[0]
    rate.overrides = [
        RateOverride(
            when={"batch": {"equals": True}, "context": {"gt": 10000}}, price=Decimal(2)
        )
    ]
    explicit = CacheRates(read=Decimal("0.5"))
    rate.cache = CacheCost(explicit=explicit)
    row.tariff.multipliers = [
        Multiplier.text(when={"region": {"equals": "us"}}, factor=Decimal("1.1"))
    ]
    store = History()
    await store.record(book(row), START)
    rate.overrides[0].price = Decimal(4)
    explicit.read = Decimal(0)
    row.tariff.multipliers[0].factor = {"text": "1.2"}
    await store.record(book(row), START + timedelta(hours=1))
    (event,) = (await store.read(ChangeQuery(compact=True))).items
    assert event.kinds == ["price"] and event.before is None
    updates = {d.label: (d.before, d.after, d.unit) for d in event.details}
    assert updates["Batch · Context > 10,000 · Input"] == (
        "$2.00",
        "$4.00",
        "per 1M tokens",
    )
    assert updates["Explicit cache read"] == ("$0.50", "$0.00", "per 1M tokens")
    assert updates["Region us · Text"] == ("1.1×", "1.2×", None)


@pytest.mark.anyio
async def test_unverified_additional_charge_cannot_create_a_price_event() -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import Rate

    store = History()
    row = sample()
    await store.record(book(row), START)
    url = "https://media.example"
    assert row.tariff is not None
    row.tariff.rates.append(
        Rate(
            modality="image",
            direction="output",
            unit="image",
            quantity=1,
            price=Decimal(1),
            source=url,
        )
    )
    latest = book(row)
    latest.sources.append(Source(name="Media", url=url, checked_at=START, stale=True))
    await store.record(latest, START + timedelta(hours=1))
    assert not (await store.read(ChangeQuery())).items
    latest.sources[-1].stale = False
    await store.record(latest, START + timedelta(hours=2))
    assert (await store.read(ChangeQuery())).items[0].observed_at == START + timedelta(
        hours=2
    )


def test_rss_keeps_the_local_https_scheme_for_links_and_subscription(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CATALOG_SITE_URL", raising=False)
    monkeypatch.delenv("CATALOG_API", raising=False)
    with TestClient(api.app, base_url="https://127.0.0.1:8100") as client:
        startup.publish(client)
        feed = client.get("/v1/changes.rss").text
        assert "https://127.0.0.1:3000/changes" in feed
        assert "https://127.0.0.1:8100/v1/changes.rss" in feed


def test_history_read_failure_does_not_break_the_catalog(remote: Remote) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.get("/v1/changes").is_success
        execute("DROP TABLE events")
        assert client.get("/v1/changes").status_code == 503
        assert client.get("/v1/browse").is_success


def test_periodic_refresh_records_an_updated_publication(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:

    import pytest

    from tests.test_rich import provider

    items, _, version = remote
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.get("/v1/changes").json()["items"] == []
        items["alpha"] = provider(price="4")
        version["version"] = "v2"
        execute("UPDATE sync_schedules SET next_run_at=now() WHERE target='@directory'")
        ticks: list[float] = []
        sleep = asyncio.sleep

        async def tick(seconds: float) -> None:
            if seconds != worker.POLL_SECONDS:
                await sleep(seconds)
                return
            if ticks:
                raise asyncio.CancelledError
            ticks.append(seconds)

        with monkeypatch.context() as clock:
            clock.setattr("asyncio.sleep", tick)
            from concurrent.futures import CancelledError

            assert client.portal
            with pytest.raises(CancelledError):
                client.portal.call(startup.run_scheduler)
        assert ticks == [worker.POLL_SECONDS]
        (event,) = client.get("/v1/changes?kind=price").json()["items"]
        assert event["after"]["prices"]["input"] == "4"


@pytest.mark.anyio
async def test_history_preserves_nested_conditions_add_ons_and_cache_units() -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import RateOverride

    store = History()
    row = sample()
    await store.record(book(row), START)
    assert row.tariff is not None
    incoming, outgoing = row.tariff.rates
    incoming.cache = CacheCost(write=Decimal(1), storage=Decimal(2))
    incoming.multipliers = [
        Multiplier(when={"not": {"batch": {"equals": True}}}, factor=Decimal(2))
    ]
    outgoing.require_match = True
    outgoing.overrides = [
        RateOverride(
            when={
                "any": [
                    {"service_tier": {"in": ["flex", "fast"]}},
                    {"batch": {"equals": False}},
                ]
            },
            add=Decimal(1),
            reasoning=Decimal(3),
        )
    ]
    await store.record(book(row), START + timedelta(hours=1))
    (event,) = (await store.read(ChangeQuery(compact=True))).items
    amounts = {d.label: (d.after, d.unit) for d in event.details}
    assert amounts["Storage"] == ("$2.00", "per 1M token-hours")
    assert amounts["Cache write"] == ("$1.00", "per 1M tokens")
    assert amounts["Except Batch · Input"] == ("2×", None)
    assert amounts["Output"] == (None, "per 1M tokens")
    scope = "(Service tier fast, flex or No batch) · "
    assert amounts[scope + "Output add-on"][0] == "$1.00"
    assert amounts[scope + "Reasoning"][0] == "$3.00"


@pytest.mark.anyio
async def test_history_distinguishes_scheduled_prices_from_base_price_edits() -> None:
    from catalog.schemas.changes import ChangeQuery

    store = History()
    row = sample("1")
    await store.record(book(row), START)
    assert row.prices is not None
    row.prices.input = Decimal("0.5")
    later = START + timedelta(hours=1)
    await store.record(book(row), later)
    page = await store.read(ChangeQuery(provider="alpha", upstream_id=row.upstream_id))
    assert page.last_price_change == later
    (event,) = page.items
    assert event.kinds == ["schedule"]
    (detail,) = event.details
    assert (detail.label, detail.before, detail.after) == ("Input", "$1.00", "$0.50")
    row.tariff = None
    row.prices.input = Decimal(2)
    await store.record(book(row), later + timedelta(hours=1))
    (changed,) = (await store.read(ChangeQuery(kind="price"))).items
    assert changed.details[0].after == "$2.00"


@pytest.mark.anyio
async def test_history_describes_routes_rule_updates_and_source_disagreements() -> None:
    from catalog.schemas.catalog import Route
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import PriceEvidence

    store = History()
    row = sample()
    await store.record(book(row), START)

    async def refresh(hour: int) -> dict[str, str | None]:
        await store.record(book(row), START + timedelta(hours=hour))
        event = (await store.read(ChangeQuery(limit=1, compact=True))).items[0]
        return {detail.label: detail.after for detail in event.details}

    row.routes = [Route(id="west", source=URL)]
    row.comparisons = [
        PriceEvidence(
            source="https://other.example",
            input=Decimal(0),
            output=Decimal(3),
            differences=[],
        )
    ]
    assert await refresh(1) == {
        "west route": "Added",
    }
    row.routes[0].context = 32768
    row.comparisons[0].input = Decimal(1)
    row.comparisons[0].differences = ["input"]
    assert await refresh(2) == {
        "west route": "Updated",
        "other.example comparison": "Different input $1.00 per 1M tokens",
    }
    row.routes.clear()
    row.comparisons.clear()
    assert await refresh(3) == {
        "west route": "Removed",
        "other.example comparison": "Removed",
    }
    assert row.tariff is not None
    row.tariff.notes.append("Additional limits apply.")
    assert await refresh(4) == {"Notes": "Additional limits apply."}


def test_history_explains_a_newly_confirmed_reasoning_price_at_the_output_rate() -> (
    None
):
    from catalog.services.change_details import rate_changes
    from catalog.services.history import state

    before = state(sample("1"))
    after = before.model_copy(deep=True)
    assert after.tariff is not None
    output = after.tariff.rates[1]
    output.reasoning = output.price
    (confirmed,) = rate_changes(before, after, "price")
    assert confirmed.label == "Reasoning tokens"
    assert (confirmed.before, confirmed.after) == (
        "Unknown",
        "Billed at the output rate",
    )
    (withdrawn,) = rate_changes(after, before, "price")
    assert (withdrawn.before, withdrawn.after) == (confirmed.after, "Unknown")


def test_reasoning_amounts_distinguish_free_from_missing_or_included() -> None:
    from catalog.services.change_rates import amounts

    tariff = sample().tariff
    assert tariff is not None
    output = tariff.rates[1]
    key = ("Reasoning", "per 1M tokens")
    assert key not in amounts(tariff)
    output.reasoning = output.price
    assert key not in amounts(tariff)
    output.reasoning = Decimal(0)
    assert amounts(tariff)[key] == "$0.00"
    output.reasoning = Decimal("0.0125")
    assert amounts(tariff)[key] == "$0.0125"


@pytest.mark.anyio
async def test_compact_route_history_includes_exact_changes_from_each_saved_tariff() -> (
    None
):
    from catalog.schemas.catalog import Route
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import Tariff

    def route(name: str, cost: str, cache: str) -> Route:
        return Route(
            id=name,
            source=URL,
            tariff=Tariff(
                rates=tokens(Decimal(cost), Decimal(4), CacheCost(read=Decimal(cache)))
            ),
        )

    store = History()
    row = sample()
    row.routes = [route("fireworks-ai", "3", "0.30"), route("west", "0", "0")]
    await store.record(book(row), START)
    row.routes = [
        route("sail-research", "0.345", "0"),
        route("fireworks-ai", "1.50", "0.15"),
    ]
    row.routes[1].context = 262144
    await store.record(book(row), START + timedelta(hours=1))
    (event,) = (await store.read(ChangeQuery(kind="price", compact=True))).items
    assert event.before is None and event.after is None
    updated, added, removed = event.details
    assert (updated.label, updated.after) == ("fireworks-ai route", "Updated")
    assert [(r.label, r.before, r.after, r.unit) for r in updated.route_changes] == [
        ("Input", "$3.00", "$1.50", "per 1M tokens"),
        ("Cache read", "$0.30", "$0.15", "per 1M tokens"),
        ("Context window", None, "262,144", None),
    ]
    assert (added.label, added.after) == ("sail-research route", "Added")
    assert [(r.before, r.after) for r in added.route_changes] == [
        (None, "$0.345"),
        (None, "$0.00"),
        (None, "$4.00"),
    ]
    assert (removed.label, removed.after) == ("west route", "Removed")
    assert [(r.before, r.after) for r in removed.route_changes] == [
        ("$0.00", None),
        ("$0.00", None),
        ("$4.00", None),
    ]


@pytest.mark.anyio
async def test_route_terms_are_explained_even_when_prices_do_not_move() -> None:
    from catalog.schemas.catalog import Route
    from catalog.schemas.changes import ChangeQuery

    store = History()
    row = sample("1")
    route = Route(id="east", source=URL, tariff=row.tariff)
    row.tariff = None
    row.routes = [route]
    await store.record(book(row), START)
    assert route.tariff
    route.region = "us-east-1"
    route.skus = {"Input": "new-sku"}
    route.output_limit = 2048
    route.tariff.effective_from = START.date()
    route.tariff.notes.append("Available to all accounts.")
    await store.record(book(row), START + timedelta(hours=1))
    (event,) = (await store.read(ChangeQuery(compact=True))).items
    (updated,) = event.details
    assert {v.label: v.after for v in updated.route_changes} == {
        "Region": "us-east-1",
        "Input SKU": "new-sku",
        "Max output": "2,048",
        "Effective from": START.date().isoformat(),
        "Notes": "Available to all accounts.",
    }


@pytest.mark.anyio
async def test_history_reads_recorded_kinds_after_modality_normalization() -> None:
    import os

    import psycopg

    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import state

    store = History()
    await store.record(book(sample(outputs=["text"])), START)
    await store.record(book(sample(outputs=["embedding"])), START + timedelta(hours=1))
    # Simulate an existing event written before the spelling was standardized.
    prior = state(sample(outputs=["embeddings"]))
    prior.outputs = ["embeddings"]
    async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as db:
        await db.execute(
            "UPDATE events SET previous=%s WHERE kinds @> ARRAY['capabilities'] AND provider=%s AND model=%s",
            (prior.model_dump_json(), "alpha", "a/B"),
        )
    for compact in (False, True):
        (event,) = (
            await store.read(ChangeQuery(kind="capabilities", compact=compact))
        ).items
        assert event.kinds == ["capabilities"]
        (detail,) = event.details
        assert (detail.before, detail.after) == ("embeddings", "embedding")
    await store.record(book(sample(outputs=["embedding"])), START + timedelta(hours=2))
    assert len((await store.read(ChangeQuery())).items) == 1


@pytest.mark.anyio
async def test_first_observed_deprecated_model_is_not_announced_as_a_product_launch() -> (
    None
):
    from datetime import date

    from catalog.schemas.changes import ChangeFilters, ChangeQuery
    from catalog.services.rss import feed

    history = History()
    await history.record(book(sample()), START)
    older = sample(key="prior", status="deprecated")
    older.retirement = date(2027, 4, 30)
    await history.record(book(sample(), older), START + timedelta(hours=1))
    page = await history.read(ChangeQuery(kind="listed"))
    (row,) = page.items
    assert [(d.label, d.after) for d in row.details] == [
        ("Status", "Deprecated"),
        ("Retirement", "2027-04-30"),
    ]
    rss = feed(
        page, ChangeFilters(kind="listed"), URL, URL, "/v1/changes.rss"
    ).body.decode()
    assert "First seen" in rss and "New model" not in rss
    assert "Deprecated" in rss and "2027-04-30" in rss


@pytest.mark.anyio
async def test_reference_agreement_stays_off_the_feed_but_real_conflicts_and_resolutions_remain() -> (
    None
):
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import PriceEvidence

    store = History()
    row = sample()

    async def observe(hour: int) -> None:
        await store.record(book(row), START + timedelta(hours=hour))

    await observe(0)
    check = PriceEvidence(
        source="https://www.llm-prices.com/current-v1.json",
        input=Decimal(0),
        output=Decimal(3),
        differences=[],
    )
    row.comparisons = [check]
    await observe(1)
    row.comparisons = []
    await observe(2)
    assert (await store.read(ChangeQuery())).latest_id == 0
    row.comparisons = [check]
    check.differences = ["output"]
    check.output = Decimal(4)
    await observe(3)
    check.output = Decimal(5)
    await observe(4)
    check.differences = []
    check.output = Decimal(3)
    await observe(5)
    rows = (await store.read(ChangeQuery(kind="evidence"))).items
    assert len(rows) == 3
    assert [m.details[0].after for m in rows] == [
        "Disagreement resolved",
        "Different output $5.00 per 1M tokens",
        "Different output $4.00 per 1M tokens",
    ]
    assert rows[0].details[0].label == "llm-prices.com comparison"


@pytest.mark.anyio
async def test_old_confirmation_rows_cannot_fill_pages_or_hide_mixed_events() -> None:
    import os

    import psycopg

    from catalog.schemas.changes import ChangeFilters, ChangeQuery
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.history import state
    from catalog.services.rss import feed

    store = History()
    row = sample()
    await store.record(book(row), START)
    first = sample(price="1")
    await store.record(book(first), START + timedelta(minutes=1))
    matched = sample(price="1")
    matched.comparisons = [
        PriceEvidence(
            source="https://prices.example",
            input=Decimal(1),
            output=Decimal(3),
            differences=[],
        )
    ]
    before = state(first).model_dump_json()
    after = state(matched).model_dump_json()
    async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as db:
        # Replay a pre-existing observation that logged every confirmed match.
        await db.execute(
            "UPDATE events SET kinds=ARRAY['price','evidence'],current=%s WHERE kinds=ARRAY['price']",
            (after,),
        )
        for minute in (2, 3, 4):
            instant = (START + timedelta(minutes=minute)).isoformat()
            await db.execute(
                "INSERT INTO events(observed,provider,model,kinds,previous,current) VALUES (%s,%s,%s,%s,%s,%s)",
                (instant, "alpha", "a/B", ["evidence"], before, after),
            )
    await store.record(book(sample(price="2")), START + timedelta(minutes=5))
    newest = await store.read(ChangeQuery(limit=1))
    assert newest.has_more and newest.items[0].kinds == ["price"]
    earlier = await store.read(ChangeQuery(limit=1, before=newest.items[0].id))
    assert not earlier.has_more
    assert earlier.items[0].kinds == ["price"] and earlier.items[0].id == 1
    assert not (await store.read(ChangeQuery(kind="evidence"))).items
    forward = await store.read(ChangeQuery(after=earlier.items[0].id, limit=1))
    assert not forward.has_more and forward.items == newest.items
    assert len((await store.read(ChangeQuery(limit=2))).items) == 2
    document = feed(earlier, ChangeFilters(), URL, URL, "/v1/changes.rss")
    assert b"Base prices match" not in document.body and b"Pricing" in document.body


@pytest.mark.anyio
async def test_reference_change_does_not_reprice_nested_decimal_multipliers() -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import PriceEvidence

    row = sample()
    assert row.tariff
    row.tariff.multipliers = [
        Multiplier.text(when={"batch": {"equals": True}}, factor=Decimal("0.5"))
    ]
    store = History()
    await store.record(book(row), START)
    row.comparisons = [
        PriceEvidence(
            source="https://other.example",
            input=Decimal(1),
            output=Decimal(3),
            differences=["input"],
        )
    ]
    await store.record(book(row), START + timedelta(hours=2))
    page = await store.read(
        ChangeQuery(provider=row.provider, upstream_id=row.upstream_id)
    )
    assert page.items[0].kinds == ["evidence"]
    assert page.last_price_change is None
    row.tariff.multipliers[0] = Multiplier.text(
        when={"batch": {"equals": True}}, factor=Decimal("0.4")
    )
    await store.record(book(row), START + timedelta(hours=3))
    (detail,) = (await store.read(ChangeQuery(kind="price"))).items[0].details
    assert (detail.label, detail.before, detail.after) == (
        "Batch · Text",
        "0.5×",
        "0.4×",
    )


@pytest.mark.anyio
async def test_old_rounding_corrections_never_become_price_or_resolution_alerts() -> (
    None
):
    import os

    import psycopg

    from catalog.schemas.changes import ChangeQuery, ComparisonSummary
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.history import state

    store = History()
    row = sample()
    await store.record(book(row), START)
    row = sample("0.3")
    verified = START + timedelta(hours=1)
    await store.record(book(row), verified)
    current = state(row)
    prior = state(row)
    prior.comparisons = [
        PriceEvidence(
            source="https://ref.example",
            input=Decimal("0.30000000000000004"),
            output=Decimal(3),
            differences=["input"],
        ),
        ComparisonSummary(
            source="https://another.example",
            compared=["input", "output"],
            differences=["output"],
        ),
    ]
    current.comparisons = [
        PriceEvidence(
            source="https://ref.example",
            input=Decimal("0.30"),
            output=Decimal(3),
            differences=[],
        ),
        PriceEvidence(
            source="https://another.example",
            input=Decimal("0.30"),
            output=Decimal(4),
            differences=["output"],
        ),
    ]
    for version, amount in ((prior, "0.8000000000000001"), (current, "0.80")):
        version.comparisons.append(
            PriceEvidence(
                source="https://different.example",
                input=Decimal(amount),
                output=Decimal(3),
                differences=["input"],
            )
        )
    noisy = verified + timedelta(hours=1)
    async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as db:
        await db.execute(
            "INSERT INTO events(observed,provider,model,kinds,previous,current) VALUES (%s,%s,%s,%s,%s,%s)",
            (
                noisy,
                row.provider,
                row.upstream_id,
                ["evidence", "price"],
                prior.model_dump_json(),
                current.model_dump_json(),
            ),
        )
        await db.execute(
            "UPDATE baseline SET last_price=%s WHERE provider=%s AND model=%s",
            (noisy, row.provider, row.upstream_id),
        )
    page = await store.read(
        ChangeQuery(provider=row.provider, upstream_id=row.upstream_id)
    )
    assert page.last_price_change == verified
    assert [item.kinds for item in page.items] == [["price"]]
    assert not (await store.read(ChangeQuery(kind="evidence"))).items
    assert not (await store.read(ChangeQuery(kind="price", after=1))).items


@pytest.mark.anyio
async def test_disagreement_uses_feed_name_and_pairs_each_rate_with_its_charge() -> (
    None
):
    from catalog.schemas.changes import ChangeFilters, ChangeQuery
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.rss import feed
    from tests.references import GENAI

    store = History()
    row = sample()
    await store.record(book(row), START)
    row.comparisons = [
        PriceEvidence(
            source=GENAI,
            input=Decimal(2),
            output=Decimal(5),
            differences=["input", "output"],
        )
    ]
    catalog = book(row)
    catalog.sources.append(
        Source(name="genai-prices", url=GENAI, checked_at=START, stale=False)
    )
    await store.record(catalog, START + timedelta(hours=1))
    page = await store.read(ChangeQuery(kind="evidence", compact=True))
    (detail,) = page.items[0].details
    assert detail.label == "genai-prices comparison"
    assert detail.after == "Different input $2.00, output $5.00 per 1M tokens"
    rss = feed(page, ChangeFilters(), URL, URL, "/v1/changes.rss").body.decode()
    assert "genai-prices comparison" in rss and "raw.githubusercontent.com" not in rss


@pytest.mark.anyio
async def test_only_spurious_old_price_event_does_not_set_last_price_time() -> None:
    import os

    import psycopg

    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import state

    store = History()
    row = sample()
    await store.record(book(row), START)
    recorded = state(row).model_dump_json()
    when = START + timedelta(hours=1)
    async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as db:
        await db.execute(
            "INSERT INTO events(observed,provider,model,kinds,previous,current) VALUES (%s,%s,%s,%s,%s,%s)",
            (when, row.provider, row.upstream_id, ["price"], recorded, recorded),
        )
        await db.execute(
            "UPDATE baseline SET last_price=%s WHERE provider=%s AND model=%s",
            (when, row.provider, row.upstream_id),
        )
    page = await store.read(
        ChangeQuery(provider=row.provider, upstream_id=row.upstream_id)
    )
    assert not page.items
    assert page.first_observed_at == START
    assert page.last_price_change is None


def test_catalog_requires_postgresql(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    for url in ("", "sqlite:///history.sqlite3"):
        monkeypatch.setenv("DATABASE_URL", url)
        with TestClient(api.app) as client:
            assert client.get("/v1/browse").status_code == 503
            assert client.get("/v1/changes").status_code == 503


@pytest.mark.anyio
async def test_concurrent_refreshes_record_one_change() -> None:

    from catalog.schemas.changes import ChangeQuery

    store = History()
    await store.record(book(sample()), START)
    await asyncio.gather(
        *(
            History().record(book(sample("2")), START + timedelta(minutes=i))
            for i in (1, 2)
        )
    )
    page = await store.read(ChangeQuery())
    assert [item.kinds for item in page.items] == [["price"]]


@pytest.mark.anyio
async def test_multi_field_change_stores_one_indexed_event() -> None:
    from sqlalchemy import text

    from catalog.database import database

    history = History()
    await history.record(book(sample()), START)
    await history.record(book(sample("2", context=9000)), START + timedelta(minutes=1))
    async with (await database()).connect() as db:
        assert await db.scalar(text("SELECT count(*) FROM events")) == 1
        assert await db.scalar(text("SELECT kinds FROM events")) == ["price", "limits"]


@pytest.mark.anyio
async def test_archive_drops_float_tails_without_losing_price_or_source_changes() -> (
    None
):
    import os

    import psycopg

    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import state
    from catalog.sources.nanogpt import URL as nano

    store = History()
    model = "reka/reka-flash-3"
    directory = "https://models.dev/api.json"

    def offer(source: str, price: str, read: str) -> Offering:
        return listing(
            "nano-gpt",
            "NanoGPT",
            directory,
            model,
            tokens(Decimal(price), Decimal("0.21"), CacheCost(read=Decimal(read))),
        ).model_copy(update={"price_source": source})

    # A real movement precedes a source switch and a subsequent rounding correction.
    old = offer(directory, "0.1050000000001", "0.0605")
    current = offer(directory, "0.105", "0.0605")
    await store.record(book(old), START)
    real = START + timedelta(hours=1)
    await store.record(book(current), real)
    noisy = offer(nano, "0.10500000000000001", "0.06050000000000001")
    clean = offer(nano, "0.105", "0.0605")
    async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as db:
        for hour, before, after, kinds in [
            (2, current, noisy, ["price", "evidence"]),
            (3, noisy, clean, ["price"]),
        ]:
            await db.execute(
                "INSERT INTO events(observed,provider,model,kinds,previous,current) VALUES (%s,%s,%s,%s,%s,%s)",
                (
                    START + timedelta(hours=hour),
                    clean.provider,
                    model,
                    kinds,
                    state(before).model_dump_json(),
                    state(after).model_dump_json(),
                ),
            )
    query = ChangeQuery(provider=clean.provider, upstream_id=model, limit=1)
    page = await store.read(query)
    assert page.last_price_change == real
    assert page.has_more and page.items[0].kinds == ["evidence"]
    (source,) = page.items[0].details
    assert (source.label, source.before, source.after) == (
        "Price source",
        "models.dev",
        "api.nano-gpt.com",
    )
    query.kind = "price"
    query.compact = True
    prices = await store.read(query)
    assert not prices.has_more and len(prices.items) == 1
    (change,) = prices.items[0].details
    assert (change.label, change.before, change.after) == (
        "Input",
        "$0.1050000000001",
        "$0.105",
    )
    query.after = prices.items[0].id
    assert not (await store.read(query)).items


@pytest.mark.anyio
async def test_rounding_is_confined_to_the_source_that_serializes_float_prices() -> (
    None
):
    from catalog.schemas.changes import ChangeQuery
    from catalog.sources.nanogpt import URL as nano

    store = History()
    for hour, price in enumerate(("0.10500000000000001", "0.105")):
        raw = sample(price)
        from_nano = sample(price, key="nano")
        from_nano.provider = "nano-gpt"
        from_nano.price_source = nano
        await store.record(book(raw, from_nano), START + timedelta(hours=hour))
    page = await store.read(ChangeQuery(kind="price"))
    assert [x.provider for x in page.items] == ["alpha"]
    assert page.items[0].details[0].before == "$0.10500000000000001"
