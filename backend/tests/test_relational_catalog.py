"""Round trip the public catalog through the normalized PostgreSQL relations."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from catalog.database import database
from catalog.schemas.catalog import ModelMetadata, ProviderInfo, ReplacementInfo, Route
from catalog.services.catalog_store import publish, read_catalog
from tests.test_changes import URL, book, sample


@pytest.mark.anyio
async def test_shared_canonical_identity_separate_scoped_offers_and_exact_rates() -> (
    None
):
    a = sample("0", key="org/Name")
    a.canonical_id = "lab/one"
    b = sample("0.000000000000000000123", key="org/Name")
    b.provider = b.provider_name = "bravo"
    b.canonical_id = a.canonical_id
    c = sample(key="org/name")
    d = c.model_copy(update={"provider": "bravo", "provider_name": "bravo"})
    a.routes = [Route(id="eu", region="eu", source=URL, tariff=b.tariff)]
    catalog = book(a, b, c, d)
    catalog.metadata["lab/one"] = ModelMetadata(
        id="lab/one", name="Lab One", open_weights=False
    )
    catalog.metadata["lab/one"]._source_url = URL
    catalog.provider_info["alpha"] = ProviderInfo(
        id="alpha", name="Alpha", doc=URL, env=["TEST_KEY"]
    )
    catalog.removed_notices["alpha", "old"] = ReplacementInfo(
        provider="alpha",
        upstream_id="old",
        status="retired",
        retirement=date(2026, 12, 1),
        replacements=["org/Name"],
        notice_source=URL,
        sources=catalog.sources,
    )
    await publish(catalog)
    async with (await database()).connect() as db:
        query = text("""
            SELECT p.id,l.upstream_id,m.id,m.canonical_id,l.input_price
            FROM providers p JOIN listings l ON l.provider=p.id
            JOIN models m ON m.id=l.model_id ORDER BY l.position
        """)
        rows = (await db.execute(query)).all()
        assert rows[0][2] == rows[1][2] and rows[0][3] == "lab/one"
        assert len({r[2] for r in rows}) == 3
        assert [r[0] for r in rows] == ["alpha", "bravo", "alpha", "bravo"]
        assert b.prices is not None
        assert rows[0][4] == Decimal(0) and rows[1][4] == b.prices.input
        assert await db.scalar(text("SELECT count(*) FROM listing_rates")) == 8
        assert await db.scalar(text("SELECT count(*) FROM route_rates")) == 2
        assert await db.scalar(text("SELECT region FROM listing_routes")) == "eu"
        assert await db.scalar(text("SELECT url FROM catalog_sources")) == URL
        assert await db.scalar(text("SELECT upstream_id FROM removed_notices")) == "old"
    _, restored, _ = await read_catalog(None)
    assert restored == catalog
    assert restored.metadata["lab/one"]._source_url == URL
    with pytest.raises(IntegrityError):
        async with (await database()).begin() as db:
            await db.execute(text("UPDATE listings SET model_id=-1"))
    with pytest.raises(IntegrityError):
        async with (await database()).begin() as db:
            await db.execute(text("UPDATE listing_rates SET price=-0.1"))
    await publish(book(d))
    async with (await database()).connect() as db:
        assert await db.scalar(text("SELECT count(*) FROM models")) == 1
        assert await db.scalar(text("SELECT count(*) FROM listing_routes")) == 0
        assert await db.scalar(text("SELECT count(*) FROM route_rates")) == 0
        assert await db.scalar(text("SELECT count(*) FROM listing_rates")) == 2
    assert (await read_catalog(None))[1] == book(d)


@pytest.mark.anyio
async def test_provider_icon_is_local_survives_refresh_and_invalidates_revision() -> (
    None
):
    catalog = book(sample())
    catalog.provider_info["alpha"] = ProviderInfo(id="alpha", name="Alpha")
    await publish(catalog)
    before, _, _ = await read_catalog(None)
    async with (await database()).begin() as db:
        await db.execute(
            text("UPDATE providers SET icon_key='cerebras' WHERE id='alpha'")
        )
    after, restored, _ = await read_catalog(before)
    assert after != before and restored
    assert restored.provider_info["alpha"].icon_key == "cerebras"
    await publish(catalog)
    _, restored, _ = await read_catalog(None)
    assert restored and restored.models[0].provider_icon_key == "cerebras"
    with pytest.raises(IntegrityError):
        async with (await database()).begin() as db:
            await db.execute(
                text("UPDATE providers SET icon_key='../bad' WHERE id='alpha'")
            )


@pytest.mark.anyio
async def test_mixed_source_dates_survive_republication() -> None:
    catalog = book(sample())
    catalog.sources.append(
        catalog.sources[0].model_copy(
            update={"url": URL + "/price", "published_on": date(2026, 12, 21)}
        )
    )
    for _ in range(2):
        await publish(catalog)
        assert (await read_catalog(None))[1] == catalog
        catalog.sources.reverse()


@pytest.mark.anyio
async def test_change_pages_follow_provider_icons_without_adding_events() -> None:
    from datetime import timedelta

    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History
    from tests.test_changes import START

    history = History()
    await publish(book(sample()))
    await history.record(book(sample()), START)
    await history.record(book(sample("1")), START + timedelta(minutes=10))
    before = await history.read(ChangeQuery())
    assert before.items and before.provider_icons == {}
    async with (await database()).begin() as db:
        await db.execute(
            text("UPDATE providers SET icon_key='custom' WHERE id='alpha'")
        )
    after = await history.read(ChangeQuery())
    assert after.provider_icons == {"alpha": "custom"}
    assert after.items == before.items


@pytest.mark.anyio
async def test_incomplete_bulk_copy_rolls_back_all_tables() -> None:
    async with (await database()).begin() as db:
        await db.execute(text("ALTER TABLE listing_rates ADD CHECK (price <= 5)"))
    with pytest.raises(IntegrityError):
        await publish(book(sample(key="ok"), sample("12", key="invalid")))
    async with (await database()).connect() as db:
        assert await db.scalar(text("SELECT count(*) FROM providers")) == 0
        assert await db.scalar(text("SELECT count(*) FROM models")) == 0
        assert await db.scalar(text("SELECT count(*) FROM listings")) == 0


@pytest.mark.anyio
async def test_new_listing_reorders_existing_offers_without_replacing_rates() -> None:
    a = sample("0.5", key="existing")
    a.routes = [Route(id="regional", region="eu", source=URL, tariff=a.tariff)]
    await publish(book(a))
    versions = text("""
        SELECT xmin::text FROM listing_rates WHERE upstream_id = 'existing'
        UNION ALL SELECT xmin::text FROM listing_routes
        UNION ALL SELECT xmin::text FROM route_rates
    """)
    async with (await database()).connect() as db:
        initial = list(await db.scalars(versions))
    assert len(initial) == 5
    expanded = book(sample("1", key="added"), a)
    await publish(expanded)
    assert (await read_catalog(None))[1] == expanded
    async with (await database()).connect() as db:
        assert list(await db.scalars(versions)) == initial


@pytest.mark.anyio
async def test_incremental_read_matches_a_cold_worker_when_a_profile_is_renamed() -> (
    None
):
    catalog = book(sample("0", "same"), sample("1", "changed"))
    catalog.provider_info["alpha"] = ProviderInfo(id="alpha", name="Alpha")
    await publish(catalog)
    parent, previous, _ = await read_catalog(None)
    assert previous is not None
    # A directory profile can change separately from an exact direct listing.
    catalog.provider_info["alpha"].name = "New directory name"
    catalog.models = [sample("2", "changed"), sample("3", "new"), catalog.models[0]]
    delta = await publish(catalog)
    _, warm, _ = await read_catalog(parent, previous, delta)
    _, cold, _ = await read_catalog(None)
    assert warm == cold == catalog
    catalog.models = [catalog.models[1]]
    catalog.provider_info["alpha"].name = "Alpha"
    latest = await publish(catalog)
    assert delta and latest
    assert (await read_catalog(delta.revision, warm, latest))[1] == catalog
    assert (await read_catalog(None))[1] == catalog
