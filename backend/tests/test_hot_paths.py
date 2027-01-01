"""Guard against repeated work as more clients and providers share a publication."""

import asyncio
import os
from collections import Counter
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from catalog.api import application as api
from catalog.schemas.catalog import Catalog, Offering
from catalog.schemas.discovery import BrowseFilters, SortColumn
from catalog.schemas.pricing import Correction
from catalog.services import catalog_store, discovery
from catalog.services.publication import Publication
from catalog.services.shared_publication import policy, prepare
from tests import startup
from tests.postgres import corrections, execute
from tests.test_changes import START, book, sample
from tests.test_rich import Remote


def test_paging_and_filtering_share_one_stable_price_order_per_view(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    offers = [
        sample("5", "a"),
        sample("0", "b"),
        sample("5", "c"),
        sample("2", "d"),
    ]
    offers[-1].prices = offers[-1].tariff = None
    index = Publication(book(*offers), [], START).view()
    measured: Counter[str] = Counter()
    original = discovery.sort_value

    def measure(row: Offering, column: SortColumn) -> str | int | Decimal | None:
        measured[row.upstream_id] += 1
        return original(row, column)

    monkeypatch.setattr(discovery, "sort_value", measure)
    for descending, expected in [
        (False, ["b", "a", "c", "d"]),
        (True, ["a", "c", "b", "d"]),
    ]:
        measured.clear()
        filters = BrowseFilters(sort="Input", descending=descending, limit=2)
        page = discovery.browse(index, filters)
        filters.offset = 2
        more = discovery.browse(index, filters)
        assert [m.upstream_id for m in page.models + more.models] == expected
        filters.offset = 0
        filters.status = "active"
        assert discovery.browse(index, filters).models == page.models
        assert measured == Counter(expected)
    assert [m.upstream_id for m in index.catalog.models] == ["a", "b", "c", "d"]


def listing_versions() -> dict[tuple[str, str], str]:
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        return {
            (owner, key): version
            for owner, key, version in db.execute(
                "SELECT provider,upstream_id,xmin::text FROM public_listings"
            )
        }


def test_refresh_reuses_unchanged_database_rows_but_reads_each_new_version(
    remote: Remote,
) -> None:
    data, _, state = remote
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        first = listing_versions()
        assert ("alpha", "org/model") in first
        checked = client.get("/v1/browse").json()["sources"]
        startup.publish(client)
        assert listing_versions() == first
        assert client.get("/v1/browse").json()["sources"] != checked
        data["alpha"]["models"]["org/model"]["name"] = "New name"
        state["version"] = "next"
        startup.publish(client)
        latest = client.get("/v1/model?provider=alpha&upstream_id=org/model").json()
        assert latest["models"][0]["name"] == "New name"
        assert listing_versions()["alpha", "org/model"] != first["alpha", "org/model"]
        execute("UPDATE providers SET icon_key='custom' WHERE id='alpha'")
        startup.publish(client)
        updated = client.get("/v1/model?provider=alpha&upstream_id=org/model").json()
        assert updated["models"][0]["provider_icon_key"] == "custom"


def test_peer_refresh_reuses_unchanged_offers_across_missed_revisions(
    remote: Remote,
) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        publish = catalog_store.publish
        first = book(sample("1", "same"), sample("2", "changed"), sample(key="gone"))
        client.portal.call(publish, first)
        original = Catalog.model_validate_json(client.get("/v1/catalog.json").content)
        before = listing_versions()
        # Neither publication goes through this worker's refresh scheduler.
        client.portal.call(publish, book(sample("3", "changed"), sample("1", "same")))
        latest = book(
            sample("4", "changed"), sample(key="new"), sample("1", "same"), stale=True
        )
        client.portal.call(publish, latest)
        current = Catalog.model_validate_json(client.get("/v1/catalog.json").content)
        assert current == Publication(latest, [], START).catalog
        after = listing_versions()
        assert after["alpha", "same"] == before["alpha", "same"]
        assert after["alpha", "changed"] != before["alpha", "changed"]
        assert ("alpha", "gone") not in after
        assert original == Publication(first, [], START).catalog


@pytest.mark.usefixtures("repeated_downloads")
def test_default_export_reuses_bytes_only_until_the_next_publication(
    remote: Remote,
) -> None:
    from fastapi import Response

    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        first = client.portal.call(api.get_catalog)
        with patch.object(
            Publication, "__init__", side_effect=AssertionError("rebuilt export")
        ):
            second = client.portal.call(api.get_catalog)
        assert isinstance(first, Response) and isinstance(second, Response)
        assert first.body == second.body
        data = client.get("/v1/catalog.json").json()
        assert Catalog.model_validate_json(bytes(first.body)) == Catalog.model_validate(
            data
        )
        assert {m["provider"] for m in data["models"]} == {"alpha", "special"}
        scoped = client.get("/v1/catalog.json?include=openai-codex").json()
        assert {m["provider"] for m in scoped["models"]} == {
            "alpha",
            "special",
            "openai-codex",
        }
        typed = client.get("/v1/catalog.json?type=chat").json()
        assert {m["provider"] for m in typed["models"]} == {"alpha"}
        assert client.get("/v1/catalog.json").content == first.body
        execute("UPDATE providers SET icon_key='new-icon' WHERE id='alpha'")
        updated = client.get("/v1/catalog.json").json()
        assert updated["provider_info"]["alpha"]["icon_key"] == "new-icon"
        execute("DELETE FROM catalog_revision")
        assert client.get("/v1/catalog.json").status_code == 503


def test_comparison_and_mcp_detail_use_existing_identity_index(remote: Remote) -> None:
    from catalog.services import search_index
    from tests.test_discovery import rpc

    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        with (
            patch.object(
                Publication, "__init__", side_effect=AssertionError("rebuilt catalog")
            ),
            patch.object(search_index, "by_id", wraps=search_index.by_id) as lookups,
        ):
            ids = ["alpha/org/model", "special/org/model"]
            result = client.get("/v1/compare", params={"ids": ids}).json()
            assert [m["provider"] for m in result["models"]] == ["alpha", "special"]
            params = {"provider": "alpha", "upstream_id": "org/model"}
            call = rpc(client, "tools/call", {"name": "get_model", "arguments": params})
            assert (
                Catalog.model_validate(call["structuredContent"]).models[0]
                == Catalog.model_validate(result).models[0]
            )
            assert [call.args[1] for call in lookups.await_args_list] == [
                [("alpha", "org/model"), ("special", "org/model")],
                [("alpha", "org/model")],
            ]
            # Explicitly compared subscription IDs are still available.
            ids[1] = "openai-codex/org/model"
            other = client.get("/v1/compare", params={"ids": ids}).json()
            assert other["models"][1]["provider"] == "openai-codex"


@pytest.mark.anyio
async def test_history_search_supports_indexed_literal_substrings() -> None:
    from datetime import timedelta

    from sqlalchemy import text

    from catalog.database import database
    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History

    history = History()
    await history.record(book(sample()), START)
    await history.record(
        book(
            sample(),
            sample(key="a_B!", name="Blue 50% Off"),
            sample(key="aZB!", name="Blue 500 Off"),
        ),
        START + timedelta(minutes=5),
    )
    for term in ("blue 50%", "a_B!", "ALPHA/a_B!", "% off", "_"):
        page = await history.read(ChangeQuery(q=term))
        assert [row.upstream_id for row in page.items] == ["a_B!"]
    assert len((await history.read(ChangeQuery(q="!"))).items) == 2
    async with (await database()).begin() as db:
        # With just two events the planner normally prefers a sequential scan.
        # Prove that this exact search can use the index even on a fresh schema.
        await db.execute(text("SET LOCAL enable_seqscan=off"))
        statement = text("""
            EXPLAIN SELECT id FROM events WHERE
              lower(provider || '/' || model || ' ' || (current->>'name'))
              LIKE '%blue%' ESCAPE '!'
        """)
        plan = await db.scalars(statement)
        assert "events_search" in "\n".join(plan)


def test_concurrent_readers_share_a_single_revision_rebuild(remote: Remote) -> None:
    async def burst() -> None:
        with (
            patch.object(api, "prepare", wraps=prepare) as rebuild,
            patch.object(
                api, "current_status", wraps=catalog_store.current_status
            ) as checks,
        ):
            served = await asyncio.gather(*(api.publication() for _ in range(24)))
            assert all(item is served[0] for item in served)
            assert (await served[0].model("alpha", "org/model")).provider_info[
                "alpha"
            ].icon_key == "instant"
            assert rebuild.await_count == 1
            assert checks.await_count == 1

    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        execute("UPDATE providers SET icon_key='instant' WHERE id='alpha'")
        client.portal.call(burst)


def test_late_reader_observes_new_correction_despite_cancelled_peer(
    remote: Remote,
) -> None:
    async def run() -> None:
        # Prime the reader after the independent worker publishes the baseline.
        assert (await api.publication()).window.policy == policy([])
        read = asyncio.Event()
        resume = asyncio.Event()

        async def delayed() -> tuple[UUID, list[Correction]]:
            snapshot = await catalog_store.current_status()
            read.set()
            await resume.wait()
            return snapshot

        with patch.object(api, "current_status", side_effect=delayed) as checks:
            first = asyncio.create_task(api.publication())
            peer = asyncio.create_task(api.publication())
            await read.wait()
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            await asyncio.to_thread(
                corrections,
                {
                    "provider": "alpha",
                    "upstream_id": "org/model",
                    "source": "https://example.org/rates",
                    "reason": "Adjusted input price",
                    "mode": "replace",
                    "reviewed": "2026-01-01",
                    "expires": "2099-01-01",
                    "tariff": {
                        "rates": [
                            {
                                "modality": "text",
                                "direction": "input",
                                "quantity": 1000000,
                                "price": "0.8",
                            }
                        ]
                    },
                },
            )
            late = asyncio.create_task(api.publication())
            await asyncio.sleep(0)
            resume.set()
            assert (await peer).window.policy == policy([])
            updated = await late
            assert updated.window.policy != policy([])
            model = (await updated.model("alpha", "org/model")).models[0]
            assert model.tariff and model.tariff.rates[0].price == Decimal("0.8")
            assert checks.await_count == 2

    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        client.portal.call(run)


def test_failed_revision_check_fails_all_waiters_and_next_check_recovers(
    remote: Remote,
) -> None:
    async def run() -> None:
        with patch.object(api, "current_status", side_effect=SQLAlchemyError) as checks:
            results = await asyncio.gather(
                *(api.publication() for _ in range(4)), return_exceptions=True
            )
            assert all(
                isinstance(r, HTTPException) and r.status_code == 503 for r in results
            )
            assert checks.await_count == 1
        assert (await api.publication()).window.listing_count > 0

    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        client.portal.call(run)


def test_combined_filters_reuse_only_observed_facets_across_queries() -> None:
    class Capabilities(dict[str, bool]):
        pass

    offered = book(
        sample("0", "first", context=20, inputs=["text"], outputs=["text"]),
        sample("3", "second", context=40, inputs=["text", "image"], outputs=["text"]),
        sample("1", "third", context=60, inputs=["text"], outputs=["text"]),
    )
    for model in offered.models:
        model.capabilities = Capabilities(
            tools=True, vision=model.upstream_id == "second"
        )
        model.model_type = "chat"
        model.parameters = {"logprobs": True}
    index = Publication(offered, [], START).view()
    filters = BrowseFilters(
        sort="Input",
        type=["chat,embedding"],
        capability=["tools"],
        input=["text"],
        output=["text"],
        parameter=["logprobs"],
    )
    capabilities = offered.models[0].capabilities
    with patch.object(capabilities, "get", wraps=capabilities.get) as lookup:
        for minimum, expected in [
            (1, ["first", "third", "second"]),
            (30, ["third", "second"]),
            (50, ["third"]),
        ]:
            filters.min_context = minimum
            page = discovery.browse(index, filters)
            assert [m.upstream_id for m in page.models] == expected
        filters.min_context = None
        filters.capability.append("vision")
        assert [m.upstream_id for m in discovery.browse(index, filters).models] == [
            "second"
        ]
        filters.input.append("unknown")
        assert discovery.browse(index, filters).total == 0
        assert lookup.call_count <= 1
    assert ("input", "unknown") not in index.categories


def test_directory_reuses_only_the_verified_payload_and_isolates_merging(
    remote: Remote,
) -> None:
    from catalog.sources.models_dev.directory import load_cached

    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.portal
        original = client.portal.call(load_cached)
        assert original
        startup.publish(client)
        rechecked = client.portal.call(load_cached)
        assert rechecked and rechecked.checked_at > original.checked_at
        assert rechecked.blocks["alpha"] == original.blocks["alpha"]
        assert rechecked.blocks["alpha"] is not original.blocks["alpha"]
        assert rechecked.blocks["alpha"].models[0].comparisons == []
        # Keep the receipt and timestamp but invalidate the actual database body.
        execute(
            """UPDATE snapshots SET payload='{}' WHERE category='directory' AND name='index'"""
        )
        assert client.portal.call(load_cached) is None
