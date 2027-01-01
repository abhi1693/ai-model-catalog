"""Publish and load consistent relational catalog revisions."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from dataclasses import dataclass, field
from itertools import batched
from time import monotonic
from typing import NamedTuple
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Json
from sqlalchemy import (
    JSON,
    Table,
    column,
    delete,
    inspect,
    select as rows_of,
    text,
    true,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlmodel import SQLModel, col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..console import elapsed_ms, log
from ..database import (
    CatalogRevision,
    CatalogSource,
    Listing,
    ListingRate,
    ListingRoute,
    ModelRow,
    PriceCorrection,
    ProviderRow,
    RemovedNotice,
    RouteRate,
    database,
)
from ..schemas.catalog import Catalog, Offering
from ..schemas.pricing import Correction
from . import catalog_rows
from .catalog_rows import Identity, Key, Offers, Row


async def copy_rows(
    db: AsyncConnection, model: type[SQLModel], rows: list[Row]
) -> None:
    """Use the same transaction and SQLModel column types for fresh batches."""
    mapper = inspect(model)
    assert mapper is not None
    table = mapper.local_table
    assert isinstance(table, Table)
    fields = list(rows[0])
    json_fields = {name for name in fields if isinstance(table.c[name].type, JSON)}
    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(table.name), sql.SQL(", ").join(map(sql.Identifier, fields))
    )
    driver = (await db.get_raw_connection()).driver_connection
    assert isinstance(driver, psycopg.AsyncConnection)
    try:
        async with driver.cursor() as cursor, cursor.copy(statement) as stream:
            for row in rows:
                await stream.write_row(
                    [
                        (
                            Json(row[name])
                            if name in json_fields and row[name] is not None
                            else row[name]
                        )
                        for name in fields
                    ]
                )
    except psycopg.IntegrityError as error:
        raise IntegrityError("COPY", None, error) from error
    except psycopg.Error as error:
        raise SQLAlchemyError("Bulk catalog insert failed") from error


async def put(
    db: AsyncConnection,
    table: type[SQLModel],
    rows: list[Row],
    keys: tuple[str, ...] = (),
) -> None:
    if not rows:
        return
    if not keys:
        await copy_rows(db, table, rows)
        return
    stmt = insert(table)
    stmt = stmt.on_conflict_do_update(
        index_elements=list(keys),
        set_={name: stmt.excluded[name] for name in rows[0] if name not in keys},
    )
    # RETURNING enables batched insertmanyvalues with psycopg.
    await db.execute(stmt.returning(1), rows)


async def save_models(
    db: AsyncConnection, catalog: Catalog
) -> tuple[dict[Identity, int], list[int]]:
    desired = await asyncio.to_thread(catalog_rows.models, catalog)
    old = {
        (canonical, provider, upstream): (model_id, digest)
        for model_id, canonical, provider, upstream, digest in await db.execute(
            rows_of(
                col(ModelRow.id),
                col(ModelRow.canonical_id),
                col(ModelRow.local_provider),
                col(ModelRow.local_upstream_id),
                col(ModelRow.digest),
            )
        )
    }
    new = []
    changed = []
    model_ids: dict[Identity, int] = {}
    for key, row in desired.items():
        existing = old.pop(key, None)
        if existing is None:
            new.append(row)
        else:
            model_ids[key] = existing[0]
            if row["digest"] != existing[1]:
                changed.append({"id": existing[0], **row})
    await put(db, ModelRow, changed, ("id",))
    if new:
        result = await db.execute(
            insert(ModelRow).returning(
                col(ModelRow.id),
                col(ModelRow.canonical_id),
                col(ModelRow.local_provider),
                col(ModelRow.local_upstream_id),
            ),
            new,
        )
        for model_id, canonical, provider, upstream in result:
            model_ids[canonical, provider, upstream] = model_id
    return model_ids, [row[0] for row in old.values()]


async def save_offers(
    db: AsyncConnection,
    catalog: Catalog,
    names: dict[str, str],
    model_ids: dict[Identity, int],
) -> list[Key]:
    existing: dict[Key, tuple[int, bytes, int]] = {
        (provider, key): (position, digest, model_id)
        for provider, key, position, digest, model_id in await db.execute(
            rows_of(
                col(Listing.provider),
                col(Listing.upstream_id),
                col(Listing.position),
                col(Listing.digest),
                col(Listing.model_id),
            )
        )
    }
    known = set(existing)
    offers = await asyncio.to_thread(
        catalog_rows.changed_offers, catalog, names, model_ids, existing
    )
    if offers.moves:
        # An insertion can shift the entire directory. Update just the integer
        # positions in one statement and leave the rates and routes untouched.
        await db.execute(
            text("""
                UPDATE listings AS l SET position = moved.pos
                FROM unnest(CAST(:providers AS text[]), CAST(:ids AS text[]),
                            CAST(:positions AS integer[])) AS moved(provider, upstream_id, pos)
                WHERE (l.provider, l.upstream_id) = (moved.provider, moved.upstream_id)
            """),
            {
                "providers": [key[0] for key in offers.moves],
                "ids": [key[1] for key in offers.moves],
                "positions": list(offers.moves.values()),
            },
        )
    # Deleting a listing cascades only to its current routes and rates. Verified
    # observations retain their own immutable model and provider identities.
    for removed in batched(existing, 2000):
        await db.execute(
            delete(Listing).where(
                tuple_(col(Listing.provider), col(Listing.upstream_id)).in_(removed)
            )
        )
    written = [
        (
            catalog_rows.text_value(row["provider"]),
            catalog_rows.text_value(row["upstream_id"]),
        )
        for row in offers.listings
    ]
    replaced = [key for key in written if key in known]
    for batch in batched(replaced, 2000):
        for child in (ListingRate, ListingRoute):
            await db.execute(
                delete(child).where(
                    tuple_(col(child.provider), col(child.upstream_id)).in_(batch)
                )
            )
    await put(
        db, Listing, offers.listings, ("provider", "upstream_id") if replaced else ()
    )
    await put(db, ListingRate, offers.rates)
    await put(db, ListingRoute, offers.routes)
    await put(db, RouteRate, offers.route_rates)
    return written


async def publish(catalog: Catalog) -> None:
    """Commit just the source relations, e.g. when restoring an existing catalog."""
    if catalog.models:
        await store(catalog)


async def store[T](
    catalog: Catalog,
    derive: Callable[[AsyncSession], Awaitable[T]] | None = None,
) -> T | None:
    """Make the new revision visible only after its derived data is ready."""
    if not catalog.models:
        raise ValueError("No usable listings")
    started = monotonic()
    profiles = catalog_rows.providers(catalog)
    names = {
        catalog_rows.text_value(p["id"]): catalog_rows.text_value(p["name"])
        for p in profiles
    }
    async with AsyncSession(await database()) as session, session.begin():
        db = await session.connection()
        await db.execute(text("SELECT pg_advisory_xact_lock(8130003)"))
        # Omit icon_key from refresh writes. Local choices survive a provider's absence.
        await db.execute(
            update(ProviderRow)
            .where(
                col(ProviderRow.id).not_in(names.keys()),
                col(ProviderRow.position).is_not(None),
            )
            .values(position=None)
        )
        await put(db, ProviderRow, profiles, ("id",))
        # Serialize publication with icon edits that invalidate the current revision.
        await db.scalar(rows_of(col(CatalogRevision.revision)).with_for_update())
        revision = uuid4()
        model_ids, obsolete = await save_models(db, catalog)
        written = await save_offers(db, catalog, names, model_ids)
        for ids in batched(obsolete, 2000):
            await db.execute(delete(ModelRow).where(col(ModelRow.id).in_(ids)))
        await db.execute(delete(CatalogSource))
        await put(db, CatalogSource, catalog_rows.source_rows(catalog))
        await db.execute(delete(RemovedNotice))
        await put(db, RemovedNotice, catalog_rows.notices(catalog))
        await put(
            db,
            CatalogRevision,
            [{"id": 1, "revision": revision, "listing_count": len(catalog.models)}],
            ("id",),
        )
        projection = await derive(session) if derive else None
    log(
        "catalog.published",
        revision=str(revision),
        providers=len(profiles),
        models=len(model_ids),
        listings=len(catalog.models),
        written=len(written),
        duration_ms=elapsed_ms(started),
    )
    return projection


async def status(db: AsyncSession) -> tuple[UUID, list[Correction]]:
    rows = (
        await db.exec(
            select(CatalogRevision.revision, PriceCorrection)
            .outerjoin(PriceCorrection, true())
            .order_by(col(PriceCorrection.id))
        )
    ).all()
    if not rows:
        raise LookupError("No published catalog")
    revision = rows[0][0]
    rules = [
        Correction.model_validate(row, from_attributes=True)
        for _, row in rows
        if row is not None
    ]
    return revision, rules


async def current_status() -> tuple[UUID, list[Correction]]:
    """Read the committed revision and corrections in the same statement."""
    async with AsyncSession(await database()) as db:
        return await status(db)


async def read_rows(
    db: AsyncConnection, table: type[SQLModel], keys: list[Key] | None = None
) -> list[Row]:
    statement = rows_of(table)
    if keys is not None:
        if not keys:
            return []
        statement = statement.where(
            tuple_(column("provider"), column("upstream_id")).in_(keys)
        )
    if table is not RemovedNotice:
        statement = statement.order_by("position")
    return [dict(row) for row in (await db.execute(statement)).mappings()]


class ListingVersion(NamedTuple):
    key: Key
    digest: bytes


@dataclass
class ListingCache:
    """Job-local inputs restored from the shared index for incremental assembly."""

    offers: dict[ListingVersion, Offering] = field(default_factory=dict)

    def changed(self, versions: list[ListingVersion]) -> list[Key] | None:
        if not self.offers:
            return None
        keys = [version.key for version in versions if version not in self.offers]
        # Bound the composite IN lists for large replacements.
        return keys if len(keys) <= 2000 else None

    def merge(self, versions: list[ListingVersion], catalog: Catalog) -> None:
        loaded = {(m.provider, m.upstream_id): m for m in catalog.models}
        refreshed = {
            version: (
                loaded[version.key] if version.key in loaded else self.offers[version]
            )
            for version in versions
        }
        catalog.models = list(refreshed.values())
        self.offers = refreshed


async def listing_versions(db: AsyncConnection) -> list[ListingVersion]:
    # Direct SQL edits can leave the feed digest untouched. Compare the rows
    # that decode_offers uses, including rates, routes and inherited fields.
    # Ignore only the listing's position. Query order already carries it.
    statement = text("""
        WITH children AS (
            SELECT provider, upstream_id, 'rate' || r::text AS part FROM listing_rates r
            UNION ALL
            SELECT provider, upstream_id, 'route' || r::text FROM listing_routes r
            UNION ALL
            SELECT provider, upstream_id, 'route_rate' || r::text FROM route_rates r
        ), versions AS (
            SELECT provider, upstream_id, array_agg(part ORDER BY part COLLATE "C") AS parts
            FROM children GROUP BY provider, upstream_id
        )
        SELECT l.provider, l.upstream_id, sha256(convert_to(ROW(
                   jsonb_populate_record(l, '{"position": null}'),
                   p.name, p.icon_key, m.canonical_id, v.parts
               )::text, 'UTF8'))
        FROM listings l
        JOIN providers p ON l.provider = p.id
        JOIN models m ON l.model_id = m.id
        LEFT JOIN versions v USING (provider, upstream_id)
        ORDER BY l.position
    """)
    return [
        ListingVersion((provider, upstream), digest)
        for provider, upstream, digest in await db.execute(statement)
    ]


async def read_catalog(
    cached: UUID | None,
    listings: ListingCache | None = None,
    *,
    session: AsyncSession | None = None,
) -> tuple[UUID, Catalog | None, list[Correction]]:
    """Read the relations in a fixed number of queries, only for a new revision."""
    started = monotonic()
    # The publication builder already holds a repeatable-read snapshot and
    # its advisory lock. Never check out a second pool connection for it.
    async with (
        nullcontext(session) if session else AsyncSession(await database())
    ) as db:
        connection = (
            await db.connection()
            if session
            else await db.connection(
                execution_options={"isolation_level": "REPEATABLE READ"}
            )
        )
        revision, rules = await status(db)
        if revision == cached:
            return revision, None, rules
        header = await db.get(CatalogRevision, 1)
        if header is None:
            raise LookupError("No published catalog")
        # Compare within the same snapshot as the child rows, even when
        # another worker published several revisions since our last read.
        versions = await listing_versions(connection) if listings is not None else []
        keys = listings.changed(versions) if listings is not None else None
        offers = Offers(
            await read_rows(connection, Listing, keys),
            await read_rows(connection, ListingRate, keys),
            await read_rows(connection, ListingRoute, keys),
            await read_rows(connection, RouteRate, keys),
        )
        expected = header.listing_count if keys is None else len(keys)
        if len(offers.listings) != expected or (
            listings is not None and len(versions) != header.listing_count
        ):
            raise ValueError("Incomplete catalog revision")
        profiles = await read_rows(connection, ProviderRow)
        models = await read_rows(connection, ModelRow)
        sources = await read_rows(connection, CatalogSource)
        removed = await read_rows(connection, RemovedNotice)
    catalog = await asyncio.to_thread(
        catalog_rows.decode, profiles, models, offers, sources, removed
    )
    if listings is not None:
        listings.merge(versions, catalog)
    log(
        "catalog.read",
        level=logging.DEBUG,
        revision=str(revision),
        mode="full" if keys is None else "incremental",
        listings_read=len(offers.listings),
        duration_ms=elapsed_ms(started),
    )
    return revision, catalog, rules
