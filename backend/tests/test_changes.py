from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Unpack

import pytest
from fastapi.testclient import TestClient

from catalog.api import application as api
from catalog.schemas.catalog import Catalog, Offering, Source, Status
from catalog.schemas.pricing import CacheCost, Multiplier
from catalog.sources.listings import ListingFields, listing, tokens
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


def test_history_establishes_a_baseline_once_and_preserves_exact_prices(
    tmp_path: Path,
) -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History

    query = ChangeQuery(provider="alpha", upstream_id="a/B")
    store = History(tmp_path)
    store.record(book(sample()), START)
    store.record(book(sample("0.000")), START + timedelta(minutes=10))
    store.record(book(sample("9"), stale=True), START + timedelta(minutes=15))
    store.record(book(), START + timedelta(minutes=20))
    page = store.read(query)
    assert (
        page.first_observed_at == START
        and page.last_price_change is None
        and page.items == []
    )
    when = START + timedelta(hours=1)
    store.record(book(sample("1.23", context=5000), sample(key="a/b")), when)
    page = History(tmp_path).read(query)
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
    first = store.read(ChangeQuery(limit=1))
    assert first.has_more and first.items[0].kinds == ["listed"]
    assert first.items[0].details[0].after == "Active"
    rest = store.read(ChangeQuery(before=first.items[0].id))
    assert len(rest.items) == 1 and not rest.has_more
    assert not store.read(ChangeQuery(after=first.latest_id)).items
    assert len(store.read(ChangeQuery(kind="price", since=START)).items) == 1
    assert not store.read(ChangeQuery(since=when + timedelta(seconds=1))).items
    store.record(
        book(sample("1.23", context=5000, status="deprecated")),
        when + timedelta(minutes=1),
    )
    assert store.read(ChangeQuery(after=first.latest_id)).items[0].kinds == [
        "lifecycle"
    ]


def test_history_detects_cache_only_changes_and_ignores_plans(tmp_path: Path) -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History

    store = History(tmp_path)
    store.record(book(sample()), START)
    item = sample()
    assert item.tariff is not None
    item.tariff.rates[0].cache = CacheCost(write={"30m": Decimal("2.5")})
    store.record(
        book(item, sample(key="plan", access="oauth_plan")), START + timedelta(hours=1)
    )
    (event,) = store.read(ChangeQuery()).items
    assert event.details[0].label == "Cache write · 30m"
    assert event.after is not None
    assert event.after.tariff is not None
    cache = event.after.tariff.rates[0].cache
    assert cache is not None
    assert event.kinds == ["price"]
    assert cache.write == {"30m": Decimal("2.5")}


def test_change_feed_http_and_mcp_read_the_same_durable_data(remote: Remote) -> None:
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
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


def test_bad_history_file_isolated_from_catalog_requests(remote: Remote) -> None:
    (api.DATA / "history.sqlite3").write_bytes(b"bad database")
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        assert client.get("/v1/browse").is_success
        assert client.get("/v1/changes").status_code == 503


def test_change_groups_are_atomic_for_filters_cursors_and_search(
    tmp_path: Path,
) -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History

    store = History(tmp_path)
    store.record(book(sample(name="Blue Moon")), START)
    store.record(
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
    store.record(
        book(sample(price="1", name="Blue Moon", capabilities={"tools": True})),
        START + timedelta(hours=2),
    )
    page = store.read(ChangeQuery(kind="lifecycle", limit=1))
    assert page.has_more and page.providers == ["alpha"]
    assert page.items[0].id == page.latest_id
    past = store.read(ChangeQuery(before=page.items[0].id, q="BLUE moon", compact=True))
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
    assert not store.read(ChangeQuery(q="%")).items
    assert len(store.read(ChangeQuery(q="ALPHA/A/b")).items) == 2
    assert not store.read(ChangeQuery(provider="Alpha")).items
    assert store.read(ChangeQuery(after=first.id)).items == page.items


def test_change_rss_is_filterable_conditional_and_escapes_untrusted_labels(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xml.etree import ElementTree

    from catalog.schemas.catalog import Route

    monkeypatch.setenv("CATALOG_SITE_URL", "https://catalog.example")
    monkeypatch.setenv("CATALOG_API", "https://api.example")
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        path = "/v1/changes.rss"
        empty = client.get(path)
        assert empty.status_code == 200
        assert empty.headers["content-type"].startswith("application/rss+xml")
        assert ElementTree.fromstring(empty.content).findall("./channel/item") == []
        store = api.app.state.history
        key = "lab/a&b ?#+"
        name = "A & B <test>"
        store.record(book(sample(key=key, name=name)), START)
        changed = sample("0.45", key=key, name=name, context=10000)
        changed.routes = [
            Route(id="east & west", source=URL, tariff=sample("0.345").tariff)
        ]
        store.record(book(changed), START + timedelta(hours=1))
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
        api.app.state.history = None
        assert client.get(path).status_code == 503


def test_rss_links_do_not_reflect_an_untrusted_host(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CATALOG_SITE_URL", raising=False)
    monkeypatch.delenv("CATALOG_API", raising=False)
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        path = "/v1/changes.rss"
        assert "http://127.0.0.1:3000/changes" in client.get(path).text
        assert (
            "evil.example"
            not in client.get(path, headers={"Host": "evil.example"}).text
        )


def test_compact_history_reports_changes_to_conditional_rates_and_explicit_cache(
    tmp_path: Path,
) -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import CacheRates, RateOverride
    from catalog.services.history import History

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
    store = History(tmp_path)
    store.record(book(row), START)
    rate.overrides[0].price = Decimal(4)
    explicit.read = Decimal(0)
    row.tariff.multipliers[0].factor = {"text": "1.2"}
    store.record(book(row), START + timedelta(hours=1))
    (event,) = store.read(ChangeQuery(compact=True)).items
    assert event.kinds == ["price"] and event.before is None
    updates = {d.label: (d.before, d.after, d.unit) for d in event.details}
    assert updates["Batch · Context > 10,000 · Input"] == (
        "$2.00",
        "$4.00",
        "per 1M tokens",
    )
    assert updates["Explicit cache read"] == ("$0.50", "$0.00", "per 1M tokens")
    assert updates["Region us · Text"] == ("1.1×", "1.2×", None)


def test_unverified_additional_charge_cannot_create_a_price_event(
    tmp_path: Path,
) -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import Rate
    from catalog.services.history import History

    store = History(tmp_path)
    row = sample()
    store.record(book(row), START)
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
    store.record(latest, START + timedelta(hours=1))
    assert not store.read(ChangeQuery()).items
    latest.sources[-1].stale = False
    store.record(latest, START + timedelta(hours=2))
    assert store.read(ChangeQuery()).items[0].observed_at == START + timedelta(hours=2)


def test_rss_keeps_the_local_https_scheme_for_links_and_subscription(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CATALOG_SITE_URL", raising=False)
    monkeypatch.delenv("CATALOG_API", raising=False)
    with TestClient(api.app, base_url="https://127.0.0.1:8100") as client:
        feed = client.get("/v1/changes.rss").text
        assert "https://127.0.0.1:3000/changes" in feed
        assert "https://127.0.0.1:8100/v1/changes.rss" in feed


def test_history_read_failure_does_not_break_the_catalog(remote: Remote) -> None:
    with TestClient(api.app) as client:
        assert client.get("/v1/changes").is_success
        (api.DATA / "history.sqlite3").write_bytes(b"broken after startup")
        assert client.get("/v1/changes").status_code == 503
        assert client.get("/v1/browse").is_success


def test_periodic_refresh_records_an_updated_publication(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    import pytest

    from tests.test_rich import provider

    items, _, version = remote
    with TestClient(api.app) as client:
        assert client.get("/v1/changes").json()["items"] == []
        items["alpha"] = provider(price="4")
        version["version"] = "v2"
        ticks: list[float] = []
        sleep = asyncio.sleep

        async def tick(seconds: float) -> None:
            if seconds != 1800:
                await sleep(seconds)
                return
            if ticks:
                raise asyncio.CancelledError
            ticks.append(seconds)

        with monkeypatch.context() as clock:
            clock.setattr("asyncio.sleep", tick)
            with pytest.raises(asyncio.CancelledError):
                asyncio.run(api.update(api.app))
        assert ticks == [1800]
        (event,) = client.get("/v1/changes?kind=price").json()["items"]
        assert event["after"]["prices"]["input"] == "4"


def test_history_preserves_nested_conditions_add_ons_and_cache_units(
    tmp_path: Path,
) -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import RateOverride
    from catalog.services.history import History

    store = History(tmp_path)
    row = sample()
    store.record(book(row), START)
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
    store.record(book(row), START + timedelta(hours=1))
    (event,) = store.read(ChangeQuery(compact=True)).items
    amounts = {d.label: (d.after, d.unit) for d in event.details}
    assert amounts["Storage"] == ("$2.00", "per 1M token-hours")
    assert amounts["Cache write"] == ("$1.00", "per 1M tokens")
    assert amounts["Except Batch · Input"] == ("2×", None)
    assert amounts["Output"] == (None, "per 1M tokens")
    scope = "(Service tier flex, fast or No batch) · "
    assert amounts[scope + "Output add-on"][0] == "$1.00"
    assert amounts[scope + "Reasoning"][0] == "$3.00"


def test_history_distinguishes_scheduled_prices_from_base_price_edits(
    tmp_path: Path,
) -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History

    store = History(tmp_path)
    row = sample("1")
    store.record(book(row), START)
    assert row.prices is not None
    row.prices.input = Decimal("0.5")
    later = START + timedelta(hours=1)
    store.record(book(row), later)
    page = store.read(ChangeQuery(provider="alpha", upstream_id=row.upstream_id))
    assert page.last_price_change == later
    (event,) = page.items
    assert event.kinds == ["schedule"]
    (detail,) = event.details
    assert (detail.label, detail.before, detail.after) == ("Input", "$1.00", "$0.50")
    row.tariff = None
    row.prices.input = Decimal(2)
    store.record(book(row), later + timedelta(hours=1))
    (changed,) = store.read(ChangeQuery(kind="price")).items
    assert changed.details[0].after == "$2.00"


def test_history_describes_routes_rule_updates_and_source_disagreements(
    tmp_path: Path,
) -> None:
    from catalog.schemas.catalog import Route
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.history import History

    store = History(tmp_path)
    row = sample()
    store.record(book(row), START)

    def refresh(hour: int) -> dict[str, str | None]:
        store.record(book(row), START + timedelta(hours=hour))
        event = store.read(ChangeQuery(limit=1, compact=True)).items[0]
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
    assert refresh(1) == {
        "west route": "Added",
    }
    row.routes[0].context = 32768
    row.comparisons[0].input = Decimal(1)
    row.comparisons[0].differences = ["input"]
    assert refresh(2) == {
        "west route": "Updated",
        "other.example comparison": "Different input $1.00 per 1M tokens",
    }
    row.routes.clear()
    row.comparisons.clear()
    assert refresh(3) == {
        "west route": "Removed",
        "other.example comparison": "Removed",
    }
    assert row.tariff is not None
    row.tariff.notes.append("Additional limits apply.")
    assert refresh(4) == {"Pricing rules": "Updated"}


def test_reasoning_amounts_distinguish_free_from_missing_or_included() -> None:
    from catalog.services.change_details import amounts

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


def test_compact_route_history_includes_exact_changes_from_each_saved_tariff(
    tmp_path: Path,
) -> None:
    from catalog.schemas.catalog import Route
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import Tariff
    from catalog.services.history import History

    def route(name: str, cost: str, cache: str) -> Route:
        return Route(
            id=name,
            source=URL,
            tariff=Tariff(
                rates=tokens(Decimal(cost), Decimal(4), CacheCost(read=Decimal(cache)))
            ),
        )

    store = History(tmp_path)
    row = sample()
    row.routes = [route("fireworks-ai", "3", "0.30"), route("west", "0", "0")]
    store.record(book(row), START)
    row.routes = [
        route("sail-research", "0.345", "0"),
        route("fireworks-ai", "1.50", "0.15"),
    ]
    row.routes[1].context = 262144
    store.record(book(row), START + timedelta(hours=1))
    (event,) = store.read(ChangeQuery(kind="price", compact=True)).items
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


def test_route_terms_are_explained_even_when_prices_do_not_move(tmp_path: Path) -> None:
    from catalog.schemas.catalog import Route
    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History

    store = History(tmp_path)
    row = sample("1")
    route = Route(id="east", source=URL, tariff=row.tariff)
    row.tariff = None
    row.routes = [route]
    store.record(book(row), START)
    assert route.tariff
    route.region = "us-east-1"
    route.skus = {"Input": "new-sku"}
    route.output_limit = 2048
    route.tariff.effective_from = START.date()
    route.tariff.notes.append("Available to all accounts.")
    store.record(book(row), START + timedelta(hours=1))
    (event,) = store.read(ChangeQuery(compact=True)).items
    (updated,) = event.details
    assert {v.label: v.after for v in updated.route_changes} == {
        "Region": "us-east-1",
        "Input SKU": "new-sku",
        "Max output": "2,048",
        "Effective from": START.date().isoformat(),
        "Notes": "Available to all accounts.",
    }


def test_history_reads_recorded_kinds_after_modality_normalization(
    tmp_path: Path,
) -> None:
    import sqlite3
    from contextlib import closing

    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History, state

    store = History(tmp_path)
    store.record(book(sample(outputs=["text"])), START)
    store.record(book(sample(outputs=["embedding"])), START + timedelta(hours=1))
    # Simulate an existing event written before the spelling was standardized.
    prior = state(sample(outputs=["embeddings"]))
    prior.outputs = ["embeddings"]
    with closing(sqlite3.connect(store.file)) as db, db:
        db.execute(
            "UPDATE events SET previous=? WHERE kind='capabilities' AND provider=? AND model=?",
            (prior.model_dump_json(), "alpha", "a/B"),
        )
    for compact in (False, True):
        (event,) = store.read(ChangeQuery(kind="capabilities", compact=compact)).items
        assert event.kinds == ["capabilities"]
        (detail,) = event.details
        assert (detail.before, detail.after) == ("embeddings", "embedding")
    store.record(book(sample(outputs=["embedding"])), START + timedelta(hours=2))
    assert len(store.read(ChangeQuery()).items) == 1


def test_first_observed_deprecated_model_is_not_announced_as_a_product_launch(
    tmp_path: Path,
) -> None:
    from datetime import date

    from catalog.schemas.changes import ChangeFilters, ChangeQuery
    from catalog.services.history import History
    from catalog.services.rss import feed

    history = History(tmp_path)
    history.record(book(sample()), START)
    older = sample(key="prior", status="deprecated")
    older.retirement = date(2027, 4, 30)
    history.record(book(sample(), older), START + timedelta(hours=1))
    page = history.read(ChangeQuery(kind="listed"))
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


def test_reference_agreement_stays_off_the_feed_but_real_conflicts_and_resolutions_remain(
    tmp_path: Path,
) -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.history import History

    store = History(tmp_path)
    row = sample()

    def observe(hour: int) -> None:
        store.record(book(row), START + timedelta(hours=hour))

    observe(0)
    check = PriceEvidence(
        source="https://www.llm-prices.com/current-v1.json",
        input=Decimal(0),
        output=Decimal(3),
        differences=[],
    )
    row.comparisons = [check]
    observe(1)
    row.comparisons = []
    observe(2)
    assert store.read(ChangeQuery()).latest_id == 0
    row.comparisons = [check]
    check.differences = ["output"]
    check.output = Decimal(4)
    observe(3)
    check.output = Decimal(5)
    observe(4)
    check.differences = []
    check.output = Decimal(3)
    observe(5)
    rows = store.read(ChangeQuery(kind="evidence")).items
    assert len(rows) == 3
    assert [m.details[0].after for m in rows] == [
        "Disagreement resolved",
        "Different output $5.00 per 1M tokens",
        "Different output $4.00 per 1M tokens",
    ]
    assert rows[0].details[0].label == "llm-prices.com comparison"


def test_old_confirmation_rows_cannot_fill_pages_or_hide_mixed_events(
    tmp_path: Path,
) -> None:
    import sqlite3
    from contextlib import closing

    from catalog.schemas.changes import ChangeFilters, ChangeQuery
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.history import History, state
    from catalog.services.rss import feed

    store = History(tmp_path)
    row = sample()
    store.record(book(row), START)
    first = sample(price="1")
    store.record(book(first), START + timedelta(minutes=1))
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
    with closing(sqlite3.connect(store.file)) as db, db:
        # Replay a pre-existing observation that logged every confirmed match.
        when = db.execute("SELECT observed FROM events WHERE kind='price'").fetchone()[
            0
        ]
        db.execute(
            "INSERT INTO events(observed,provider,model,kind,previous,current) VALUES (?,?,?,?,?,?)",
            (when, "alpha", "a/B", "evidence", state(row).model_dump_json(), after),
        )
        for minute in (2, 3, 4):
            instant = (START + timedelta(minutes=minute)).isoformat()
            db.execute(
                "INSERT INTO events(observed,provider,model,kind,previous,current) VALUES (?,?,?,?,?,?)",
                (instant, "alpha", "a/B", "evidence", before, after),
            )
    store.record(book(sample(price="2")), START + timedelta(minutes=5))
    newest = store.read(ChangeQuery(limit=1))
    assert newest.has_more and newest.items[0].kinds == ["price"]
    earlier = store.read(ChangeQuery(limit=1, before=newest.items[0].id))
    assert not earlier.has_more
    assert earlier.items[0].kinds == ["price"] and earlier.items[0].id == 2
    assert not store.read(ChangeQuery(kind="evidence")).items
    forward = store.read(ChangeQuery(after=earlier.items[0].id, limit=1))
    assert not forward.has_more and forward.items == newest.items
    assert len(store.read(ChangeQuery(limit=2)).items) == 2
    document = feed(earlier, ChangeFilters(), URL, URL, "/v1/changes.rss")
    assert b"Base prices match" not in document.body and b"Pricing" in document.body


def test_reference_change_does_not_reprice_nested_decimal_multipliers(
    tmp_path: Path,
) -> None:
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.history import History

    row = sample()
    assert row.tariff
    row.tariff.multipliers = [
        Multiplier.text(when={"batch": {"equals": True}}, factor=Decimal("0.5"))
    ]
    store = History(tmp_path)
    store.record(book(row), START)
    row.comparisons = [
        PriceEvidence(
            source="https://other.example",
            input=Decimal(1),
            output=Decimal(3),
            differences=["input"],
        )
    ]
    store.record(book(row), START + timedelta(hours=2))
    page = store.read(ChangeQuery(provider=row.provider, upstream_id=row.upstream_id))
    assert page.items[0].kinds == ["evidence"]
    assert page.last_price_change is None
    row.tariff.multipliers[0] = Multiplier.text(
        when={"batch": {"equals": True}}, factor=Decimal("0.4")
    )
    store.record(book(row), START + timedelta(hours=3))
    (detail,) = store.read(ChangeQuery(kind="price")).items[0].details
    assert (detail.label, detail.before, detail.after) == (
        "Batch · Text",
        "0.5×",
        "0.4×",
    )


def test_old_rounding_corrections_never_become_price_or_resolution_alerts(
    tmp_path: Path,
) -> None:
    import sqlite3
    from contextlib import closing

    from catalog.schemas.changes import ChangeQuery, ComparisonSummary
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.history import History, state, timestamp

    store = History(tmp_path)
    row = sample()
    store.record(book(row), START)
    row = sample("0.3")
    verified = START + timedelta(hours=1)
    store.record(book(row), verified)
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
    noisy = timestamp(verified + timedelta(hours=1))
    with closing(sqlite3.connect(store.file)) as db, db:
        for kind in ("evidence", "price"):
            db.execute(
                "INSERT INTO events(observed,provider,model,kind,previous,current) VALUES (?,?,?,?,?,?)",
                (
                    noisy,
                    row.provider,
                    row.upstream_id,
                    kind,
                    prior.model_dump_json(),
                    current.model_dump_json(),
                ),
            )
        db.execute(
            "UPDATE baseline SET last_price=? WHERE provider=? AND model=?",
            (noisy, row.provider, row.upstream_id),
        )
    page = store.read(ChangeQuery(provider=row.provider, upstream_id=row.upstream_id))
    assert page.last_price_change == verified
    assert [item.kinds for item in page.items] == [["price"]]
    assert not store.read(ChangeQuery(kind="evidence")).items
    assert not store.read(ChangeQuery(kind="price", after=1)).items


def test_disagreement_uses_feed_name_and_pairs_each_rate_with_its_charge(
    tmp_path: Path,
) -> None:
    from catalog.schemas.changes import ChangeFilters, ChangeQuery
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.history import History
    from catalog.services.rss import feed
    from tests.references import GENAI

    store = History(tmp_path)
    row = sample()
    store.record(book(row), START)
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
    store.record(catalog, START + timedelta(hours=1))
    page = store.read(ChangeQuery(kind="evidence", compact=True))
    (detail,) = page.items[0].details
    assert detail.label == "genai-prices comparison"
    assert detail.after == "Different input $2.00, output $5.00 per 1M tokens"
    rss = feed(page, ChangeFilters(), URL, URL, "/v1/changes.rss").body.decode()
    assert "genai-prices comparison" in rss and "raw.githubusercontent.com" not in rss


def test_only_spurious_old_price_event_does_not_set_last_price_time(
    tmp_path: Path,
) -> None:
    import sqlite3
    from contextlib import closing

    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History, state, timestamp

    store = History(tmp_path)
    row = sample()
    store.record(book(row), START)
    recorded = state(row).model_dump_json()
    when = timestamp(START + timedelta(hours=1))
    with closing(sqlite3.connect(store.file)) as db, db:
        db.execute(
            "INSERT INTO events(observed,provider,model,kind,previous,current) VALUES (?,?,?,?,?,?)",
            (when, row.provider, row.upstream_id, "price", recorded, recorded),
        )
        db.execute(
            "UPDATE baseline SET last_price=? WHERE provider=? AND model=?",
            (when, row.provider, row.upstream_id),
        )
    page = store.read(ChangeQuery(provider=row.provider, upstream_id=row.upstream_id))
    assert not page.items
    assert page.first_observed_at == START
    assert page.last_price_change is None
