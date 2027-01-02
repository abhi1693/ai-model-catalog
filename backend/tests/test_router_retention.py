from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Catalog, Offering
from catalog.services.discovery import select
from catalog.services.history import state
from catalog.sources import huggingface, retention
from catalog.sources.registry import SourceRegistry
from tests.test_estimates import quote
from tests.test_sources import model, read

URL = huggingface.URL
DIRECTORY = "https://models.dev/api.json"


async def directory(_client: httpx.AsyncClient, _ids: frozenset[str]) -> Catalog:
    return Catalog(sources=[], models=[model("huggingface", "99", DIRECTORY)])


def route(key: str, price: int = 1, status: str = "live") -> dict[str, object]:
    return {
        "id": key,
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
        "providers": [
            {
                "provider": "cohere",
                "status": status,
                "pricing": {"input": price, "output": 2},
            }
        ],
    }


def sync(*items: dict[str, object], status: int = 200) -> Catalog:
    registry = SourceRegistry(providers=(huggingface.feed,), directories=(directory,))
    response = httpx.Response(
        status, json={"data": list(items)}, headers={"etag": '"r1"'}
    )
    return read(registry, {URL: response})


def shared(catalog: Catalog) -> Offering:
    return next(m for m in catalog.models if m.upstream_id == "org/shared")


def test_router_omission_preserves_price_and_check_until_recovery() -> None:
    other = route("another/shared")
    assert shared(sync(other)).source == DIRECTORY
    original = sync(route("org/shared"), other)
    checked = original.sources[0].checked_at
    assert checked
    empty = dict(route("org/shared"), providers=[])
    for catalog in (
        sync(other),
        sync(other, empty),
        sync(status=304),
        sync(status=503),
    ):
        held = shared(catalog)
        assert held.source == URL
        assert state(held) == state(shared(original))
        assert held.retained_prices[URL] == checked
        receipt = select(catalog, [held]).sources[0]
        assert receipt.stale and receipt.checked_at == checked
        stale = quote(held, route="cohere", input_tokens=1000)
        assert stale.total is None and stale.subtotal == Decimal("0.001")
        assert "stale" in stale.warnings[0]
        if not catalog.sources[0].stale:
            live = next(m for m in catalog.models if m.upstream_id == "another/shared")
            assert not select(catalog, [live]).sources[0].stale
    recovered = shared(sync(route("org/shared", 3), other))
    assert not recovered.retained_prices
    assert quote(recovered, route="cohere", input_tokens=1000).total == Decimal("0.003")


def test_router_expiration_and_explicit_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other = route("another/shared")
    original = sync(route("org/shared"), other)
    checked = original.sources[0].checked_at
    assert checked
    monkeypatch.setenv("CATALOG_PRICE_GRACE_HOURS", "2")
    monkeypatch.setattr(retention, "now", lambda: checked + timedelta(minutes=119))
    assert shared(sync(other)).source == URL
    monkeypatch.setattr(retention, "now", lambda: checked + timedelta(hours=2))
    assert shared(sync(status=304)).source == DIRECTORY
    assert shared(sync(other)).source == DIRECTORY
    monkeypatch.setattr(retention, "now", lambda: datetime.now(UTC))
    sync(route("org/shared"), other)
    offline = shared(sync(route("org/shared", status="offline"), other))
    assert not offline.routes and not offline.has_rates and not offline.prices
    assert shared(sync(other)).source == DIRECTORY
    sync(route("org/shared"), other)
    monkeypatch.setenv("CATALOG_PRICE_GRACE_HOURS", "0")
    assert shared(sync(other)).source == DIRECTORY


def test_published_omission_is_stale_without_price_or_source_events() -> None:
    from fastapi.testclient import TestClient

    from catalog.api import app
    from catalog.services.history import History
    from catalog.services.shared_publication import publish_catalog

    other = route("another/shared")
    live = route("org/shared")
    original = sync(live, other)
    absent = sync(other)
    back = sync(live, other)
    checked = original.sources[0].checked_at
    assert checked
    params = {"provider": "huggingface", "upstream_id": "org/shared"}
    with TestClient(app) as client:
        assert client.portal
        for index, catalog in enumerate([original, absent, back]):
            window, view = client.portal.call(publish_catalog, catalog)
            client.portal.call(History().record, view.catalog, window.started)
            result = client.get("/v1/model", params=params).json()
            item = result["models"][0]
            source = next(s for s in result["sources"] if s["url"] == URL)
            assert source["origin"] == "official"
            assert item["routes"][0]["id"] == "cohere"
            assert source["stale"] == (index == 1)
            if index == 1:
                assert datetime.fromisoformat(item["retained_prices"][URL]) == checked
                assert source["checked_at"] == item["retained_prices"][URL]
            else:
                assert "retained_prices" not in item
            estimate = client.get(
                "/v1/estimate",
                params={**params, "input_tokens": "1000", "route": "cohere"},
            ).json()
            assert (estimate["total"] is None) == (index == 1)
        history = client.get(
            "/v1/changes",
            params={**params, "kind": "price", "include_price_sources": "true"},
        ).json()
        assert history["items"] == []
