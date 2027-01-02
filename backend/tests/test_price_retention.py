from datetime import timedelta

import httpx
import pytest

from catalog.schemas.catalog import Catalog, Offering, Route
from catalog.services.discovery import select
from catalog.sources import cerebras, retention
from catalog.sources.documents import mistral
from catalog.sources.feeds import ProviderFeed
from catalog.sources.registry import SourceRegistry
from tests import test_rate_sheets as sheets
from tests.rate_fixtures import PRICES
from tests.test_estimates import quote
from tests.test_rate_sheets import CLOUD, load
from tests.test_sources import model, read

URL = "https://new.example/pricing"
DIRECTORY = "https://models.dev/api.json"


async def directory(_client: httpx.AsyncClient, _ids: frozenset[str]) -> Catalog:
    return Catalog(sources=[], models=[model("new", "99", DIRECTORY)])


def parse(body: bytes) -> list[Offering]:
    item = model("new", "1", URL)
    if body == b"missing":
        item.upstream_id = "other"
    if body == b"gap":
        item.prices = None
        item.price_source = None
        item.name = "Updated"
    if body == b"free":
        item = model("new", "0", URL)
    return [item]


@pytest.mark.parametrize(
    "pricing_only,requires_listing", [(False, False), (True, False), (True, True)]
)
def test_direct_tables_survive_partial_sync(
    pricing_only: bool, requires_listing: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    feed = ProviderFeed(
        "new",
        "New",
        URL,
        parse,
        pricing_only=pricing_only,
        requires_listing=requires_listing,
    )

    def sync(body: str) -> Catalog:
        return read(
            SourceRegistry(providers=(feed,), directories=(directory,)),
            {
                URL: httpx.Response(
                    304 if not body else 200, text=body, headers={"etag": '"r1"'}
                )
            },
        )

    checked = sync("priced").sources[0].checked_at
    assert checked
    for body in ("missing", "gap", ""):
        catalog = sync(body)
        row = next(m for m in catalog.models if m.upstream_id == "org/shared")
        assert row.price_source == URL and row.prices and row.prices.input == 1
        assert row.source == (DIRECTORY if pricing_only else URL)
        receipt = select(catalog, [row]).sources[0]
        assert receipt.stale and receipt.checked_at == checked

    monkeypatch.setattr(retention, "now", lambda: checked + timedelta(hours=24))
    expired = sync("").models[0]
    assert expired.price_source == DIRECTORY
    if not pricing_only:
        assert expired.name == "Updated"
    recovered = sync("free").models[0]
    assert (
        recovered.prices
        and recovered.prices.input == 0
        and not recovered.retained_prices
    )


def test_separate_price_sheet_keeps_original_receipt() -> None:
    checked = next(s.checked_at for s in load().sources if s.url == CLOUD)
    catalog = load(PRICES.replace("/models/current.md", "/models/other.md"))
    row = next(m for m in catalog.models if m.upstream_id == "current-latest")
    assert row.price_source == CLOUD
    assert row.retained_prices == {CLOUD: checked}
    assert quote(row, input_tokens=1000).total is None
    assert not next(
        m for m in load().models if m.upstream_id == "current-latest"
    ).retained_prices


def test_regional_omission_only_affects_one_route() -> None:
    tariff = next(m.tariff for m in load().models if m.upstream_id == "current-latest")

    def region(key: str) -> ProviderFeed:
        def routes(body: bytes) -> list[Offering]:
            item = parse(body)[0]
            item.source = URL + key
            item.price_source = None
            item.prices = None
            item.routes = [Route(id=key, source=item.source, tariff=tariff, region=key)]
            return [item]

        return ProviderFeed("new", key, URL + key, routes)

    registry = SourceRegistry(
        regions=(region("east"), region("west")), directories=(directory,)
    )

    def sync(body: str) -> Catalog:
        return read(
            registry,
            {
                URL + "east": httpx.Response(200, text=body),
                URL + "west": httpx.Response(200, text="priced"),
            },
        )

    sync("priced")
    catalog = sync("missing")
    row = catalog.models[0]
    assert {r.id for r in row.routes} == {"east", "west"}
    assert {s.url for s in select(catalog, [row]).sources if s.stale} == {URL + "east"}
    assert quote(row, route="east", input_tokens=1000).total is None
    assert quote(row, route="west", input_tokens=1000).total is not None


def test_missing_inventory_alias_does_not_refresh_its_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    checked = next(s.checked_at for s in load().sources if s.url == mistral.URL)
    monkeypatch.setattr(
        sheets, "MODEL_INDEX", sheets.MODEL_INDEX.replace(", `current-latest`", "")
    )
    for _ in range(2):
        catalog = load()
        held = next(m for m in catalog.models if m.upstream_id == "current-latest")
        assert held.price_source == CLOUD
        assert held.retained_prices[CLOUD] == checked
        assert quote(held, input_tokens=1000).total is None
        assert not next(
            m
            for m in catalog.models
            if m.provider == "mistral" and m.upstream_id == "current"
        ).retained_prices
    monkeypatch.setenv("CATALOG_PRICE_GRACE_HOURS", "0")
    assert all(m.upstream_id != "current-latest" for m in load().models)


@pytest.mark.anyio
async def test_sheet_rechecks_do_not_renew_retained_rates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from catalog.sources.registry import DEFAULT_SOURCES

    feed = next(f for f in DEFAULT_SOURCES.supplements if f.url == CLOUD)
    partial = PRICES.replace("/models/current.md", "/models/other.md")
    replies = iter(
        [
            httpx.Response(200, text=PRICES),
            httpx.Response(200, text=partial, headers={"etag": '"r2"'}),
            httpx.Response(304),
            httpx.Response(200, text=partial),
        ]
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: next(replies))
    ) as client:
        _, initial = await feed.fetch(client)
        _, held = await feed.fetch(client)
        assert initial and held and held.last_seen
        key = next(iter(held.last_seen))
        assert held.tariffs[key] == initial.tariffs[key]
        monkeypatch.setattr(
            retention, "now", lambda: initial.checked_at + timedelta(hours=24)
        )
        for _ in range(2):
            _, expired = await feed.fetch(client)
            assert expired and key not in expired.tariffs


def test_cerebras_retains_verified_chat_price() -> None:
    def sync(extra: dict[str, object]) -> Catalog:
        item = {"id": "chat", "name": "Chat", **extra}
        return read(
            SourceRegistry(providers=(cerebras.feed,)),
            {cerebras.URL: httpx.Response(200, json={"data": [item]})},
        )

    first = sync({"pricing": {"prompt": "0.000001", "completion": "0.000002"}})
    row = sync({}).models[0]
    assert row.model_type == "chat" and row.prices and row.prices.input == 1
    assert row.retained_prices == {cerebras.URL: first.sources[0].checked_at}
