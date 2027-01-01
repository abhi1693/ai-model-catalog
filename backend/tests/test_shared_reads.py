"""Verify the SQL read path against the same catalog's public, corrected values."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from catalog.api import application as api
from catalog.schemas.discovery import BrowseFilters, BrowsePage, Page, SearchFilters
from catalog.services import discovery
from catalog.services.publication import Publication
from tests import startup
from tests.test_changes import START, book, sample
from tests.test_rich import Remote


def test_warm_workers_share_compiled_results_without_holding_the_catalog(
    remote: Remote,
) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        expected = client.get("/v1/browse").json()
        shard = client.get("/v1/shards/alpha.json").content
        assert not isinstance(getattr(api.app.state, "publication", None), Publication)
        assert not getattr(api.app.state, "listings", None)
    with (
        patch.object(
            Publication,
            "__init__",
            side_effect=AssertionError("recompiled unchanged catalog"),
        ),
        TestClient(api.app) as second,
    ):
        assert second.get("/v1/browse").json() == expected
        assert second.get("/v1/shards/alpha.json").content == shard
        direct = second.get("/v1/model?provider=alpha&upstream_id=org/model").json()
        assert direct["models"][0]["upstream_id"] == "org/model"


@pytest.mark.parametrize(
    "order", ["Provider", "Model", "Input", "Output", "Status", "Context"]
)
def test_database_filters_and_order_match_the_publication(
    remote: Remote, order: str
) -> None:
    from catalog.services.catalog_store import publish, read_catalog

    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        rows = [
            sample("3", "a", name="a%_test", context=500, inputs=["image", "text"]),
            sample("0", "b", name="A%_test", context=600, inputs=["text"]),
            sample("3", "c", name="groß", context=500, inputs=["text"]),
            sample("1", "d", name="lower"),
        ]
        rows[-1].tariff = rows[-1].prices = None
        rows[-1].status = "deprecated"
        rows[-1].replacements = ["c"]
        for row in rows:
            row.capabilities = {"tools": True}
            row.parameters = {"logprobs": True}
            row.model_type = "chat"
        catalog = book(*rows)
        client.portal.call(publish, catalog)
        _, stored, _ = client.portal.call(read_catalog, None)
        assert stored
        view = Publication(stored, [], START).view()
        for filters in [
            BrowseFilters.model_validate(
                {"sort": order, "descending": desc, "limit": 2, "offset": offset}
            )
            for desc in (True, False)
            for offset in (0, 2)
        ] + [
            BrowseFilters(q="%_", provider="alpha"),
            BrowseFilters(q="GROSS"),
            BrowseFilters(deprecated=True),
            BrowseFilters(
                min_context=500,
                input=["text"],
                capability=["tools"],
                parameter=["logprobs"],
                type=["chat,image"],
            ),
            BrowseFilters(priced=False),
            BrowseFilters(offset=999),
            BrowseFilters(protocol="unknown"),
        ]:
            params = filters.model_dump(exclude_defaults=True, exclude_none=True)
            actual = BrowsePage.model_validate_json(
                client.get("/v1/browse", params=params).content
            )
            expected = discovery.browse(view, filters)
            assert actual.model_dump(mode="json") == expected.model_dump(mode="json")
            page = Page.model_validate_json(
                client.get("/v1/search", params=params).content
            )
            assert page.model_dump(mode="json") == discovery.search(
                view, SearchFilters.model_validate(params)
            ).model_dump(mode="json")


def test_shared_query_cache_recovers_from_a_bad_value_and_new_revisions(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    from uuid import uuid4

    from valkey import Valkey

    from catalog.api import rate_limit
    from catalog.services.catalog_store import publish

    monkeypatch.setattr(rate_limit, "PREFIX", "test:" + uuid4().hex + ":")
    url = os.getenv("CATALOG_TEST_VALKEY_URL")
    if not url:
        pytest.skip("Set CATALOG_TEST_VALKEY_URL for the Valkey integration test")
    monkeypatch.setenv("VALKEY_URL", url)
    with TestClient(api.app) as client, Valkey.from_url(url) as cache:
        startup.publish(client)
        assert client.portal
        first = client.get("/v1/browse?q=example")
        assert first.status_code == 200
        keys = list(
            cache.scan_iter(
                match=f"catalog:browse:v1:{api.app.state.reader.window.token}:*"
            )
        )
        assert keys
        for key in keys:
            assert b"example" not in key
            assert 0 < cache.ttl(key) <= 300
            cache.set(key, b"bad-data", ex=60)
        assert client.get("/v1/browse?q=example").json() == first.json()
        client.portal.call(publish, book(sample("6", key="new")))
        assert client.get("/v1/browse").json()["models"][0]["upstream_id"] == "new"


def test_all_type_filters_use_the_published_classification(remote: Remote) -> None:
    from catalog.services.catalog_store import publish

    row = sample("0", "omni-moderation-latest")
    row.provider, row.provider_name, row.model_type = "openai", "OpenAI", "chat"
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        client.portal.call(publish, book(row))
        for route in ("/v1/browse", "/v1/search"):
            assert client.get(route, params={"type": "chat"}).json()["total"] == 0
            assert client.get(route, params={"type": "moderation"}).json()["total"] == 1
        assert client.get("/v1/providers.json?type=chat").json() == []
        assert client.get("/v1/providers.json?type=moderation").json()[0]["count"] == 1
        assert (
            client.get("/v1/catalog.json?type=moderation").json()["models"][0][
                "model_type"
            ]
            == "moderation"
        )


def test_malformed_projection_is_recreated_from_verified_relations(
    remote: Remote,
) -> None:
    from tests.postgres import execute

    with TestClient(api.app) as client:
        startup.publish(client)
        execute("UPDATE public_listings SET original='broken' WHERE provider='alpha'")
        execute("UPDATE providers SET icon_key='updated' WHERE id='alpha'")
        data = client.get("/v1/model?provider=alpha&upstream_id=org/model")
        assert data.status_code == 200
        assert data.json()["models"][0]["provider_icon_key"] == "updated"


def test_history_initialized_by_another_worker_recovers_without_restart(
    remote: Remote,
) -> None:
    from catalog.services.history import History
    from tests.postgres import execute

    execute("ALTER TABLE baseline RENAME COLUMN state TO missing")
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        assert client.get("/v1/changes").status_code == 503
        execute("ALTER TABLE baseline RENAME COLUMN missing TO state")
        client.portal.call(History().record, book(sample()), START)
        assert client.get("/v1/changes").status_code == 200


@pytest.mark.usefixtures("repeated_downloads")
def test_valkey_reuses_compressed_verified_downloads_across_clients(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    import zlib
    from uuid import uuid4

    from valkey import Valkey

    from catalog.api import rate_limit
    from catalog.services import reader

    url = os.getenv("CATALOG_TEST_VALKEY_URL")
    if not url:
        pytest.skip("Set CATALOG_TEST_VALKEY_URL for the Valkey integration test")
    monkeypatch.setattr(rate_limit, "PREFIX", "test:" + uuid4().hex + ":")
    monkeypatch.setenv("VALKEY_URL", url)
    with Valkey.from_url(url) as cache:
        with TestClient(api.app) as client:
            startup.publish(client)
            original = client.get("/v1/catalog.json").content
            key = f"catalog:file:v1:{api.app.state.reader.window.token}:export"
            cached = cache.get(key)
            assert isinstance(cached, bytes)
            assert len(cached) < len(original)
            assert zlib.decompress(cached[32:]) == original
        with TestClient(api.app) as client:
            with patch.object(
                reader, "stored_file", side_effect=AssertionError("missed Valkey")
            ):
                assert client.get("/v1/catalog.json").content == original
            for damaged in [
                cached[:32] + b"invalid",
                cached[:32] + zlib.compress(b"wrong"),
            ]:
                cache.set(key, damaged, ex=60)
                assert client.get("/v1/catalog.json").content == original
                assert cache.get(key) == cached


@pytest.mark.anyio
async def test_building_the_publication_uses_one_database_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from catalog import database
    from catalog.services.catalog_store import publish
    from catalog.services.shared_publication import prepare

    await publish(book(sample()))
    await database.close_database()
    engine = create_async_engine(
        database.database_url(), pool_size=1, max_overflow=0, pool_timeout=0.4
    )
    try:
        monkeypatch.setattr(database, "_engine", engine)
        win, fresh = await prepare()
        assert fresh and win.listing_count == 1
        assert (await prepare()) == (win, None)
    finally:
        await engine.dispose()
