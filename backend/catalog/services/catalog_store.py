"""Publish relational catalog revisions atomically and rebuild worker indexes on demand."""

import asyncio
import logging
from dataclasses import dataclass
from itertools import batched
from time import monotonic
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Json
from sqlalchemy import (
    JSON,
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
from ..schemas.catalog import Catalog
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
    fields = list(rows[0])
    json_fields = {field for field in fields if isinstance(table.c[field].type, JSON)}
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
        (str(row["provider"]), str(row["upstream_id"])) for row in offers.listings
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


@dataclass(frozen=True)
class ListingChanges:
    """Only the publishing worker can prove which stored listings were untouched."""

    parent: UUID
    revision: UUID
    written: list[Key]


async def publish(catalog: Catalog) -> ListingChanges | None:
    if not catalog.models:
        return None
    started = monotonic()
    profiles = catalog_rows.providers(catalog)
    names = {str(p["id"]): str(p["name"]) for p in profiles}
    async with (await database()).begin() as db:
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
        parent = await db.scalar(
            rows_of(col(CatalogRevision.revision)).with_for_update()
        )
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
    log(
        "catalog.published",
        revision=str(revision),
        providers=len(profiles),
        models=len(model_ids),
        listings=len(catalog.models),
        written=len(written),
        duration_ms=elapsed_ms(started),
    )
    # Bound the composite IN lists. Large replacements take the full read path.
    if parent is None or len(written) > 2000:
        return None
    return ListingChanges(parent, revision, written)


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


async def read_catalog(
    cached: UUID | None,
    previous: Catalog | None = None,
    changes: ListingChanges | None = None,
) -> tuple[UUID, Catalog | None, list[Correction]]:
    """Read the relations in a fixed number of queries, only for a new revision."""
    started = monotonic()
    async with AsyncSession(await database()) as db:
        connection = await db.connection(
            execution_options={"isolation_level": "REPEATABLE READ"}
        )
        revision, rules = await status(db)
        if revision == cached:
            return revision, None, rules
        header = await db.get(CatalogRevision, 1)
        if header is None:
            raise LookupError("No published catalog")
        # An intervening write (including a provider icon edit) or an unrelated
        # publication makes the delta unsafe. Rebuild fully in that case.
        keys = None
        order = None
        if (
            previous is not None
            and changes is not None
            and changes.parent == cached
            and changes.revision == revision
        ):
            keys = changes.written
            order = [
                (provider, upstream)
                for provider, upstream in await connection.execute(
                    rows_of(col(Listing.provider), col(Listing.upstream_id)).order_by(
                        col(Listing.position)
                    )
                )
            ]
        offers = Offers(
            await read_rows(connection, Listing, keys),
            await read_rows(connection, ListingRate, keys),
            await read_rows(connection, ListingRoute, keys),
            await read_rows(connection, RouteRate, keys),
        )
        size = len(order) if order is not None else len(offers.listings)
        if size != header.listing_count or (
            keys is not None and len(offers.listings) != len(keys)
        ):
            raise ValueError("Incomplete catalog revision")
        profiles = await read_rows(connection, ProviderRow)
        models = await read_rows(connection, ModelRow)
        sources = await read_rows(connection, CatalogSource)
        removed = await read_rows(connection, RemovedNotice)
    catalog = await asyncio.to_thread(
        catalog_rows.decode, profiles, models, offers, sources, removed
    )
    if order is not None and previous is not None:
        items = {(m.provider, m.upstream_id): m for m in previous.models}
        items.update({(m.provider, m.upstream_id): m for m in catalog.models})
        catalog.models = [items[key] for key in order]
    log(
        "catalog.read",
        level=logging.DEBUG,
        revision=str(revision),
        mode="full" if keys is None else "incremental",
        listings_read=len(offers.listings),
        duration_ms=elapsed_ms(started),
    )
    return revision, catalog, rules
