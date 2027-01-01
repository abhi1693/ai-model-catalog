"""Build the public search rows and downloads once per verified pricing window."""

import asyncio
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from itertools import batched
from time import monotonic
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import column, delete, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlmodel import col
from sqlmodel.ext.asyncio.session import AsyncSession

from ..console import elapsed_ms, log
from ..database import PublicationFile, PublicationWindow, PublicListing, database
from ..schemas.base import Record
from ..schemas.catalog import Catalog, Offering
from ..schemas.pricing import Correction
from ..schemas.publication import Manifest
from . import discovery
from .catalog_rows import Key, Row
from .catalog_store import (
    ListingCache,
    ListingVersion,
    put,
    read_catalog,
    status,
    store,
)
from .publication import CATALOG, Document, Publication

CORRECTIONS = TypeAdapter(list[Correction])


def policy(rules: list[Correction]) -> bytes:
    # Increment on incompatible changes to the projection or costing rules.
    return sha256(b"1:" + CORRECTIONS.dump_json(rules)).digest()


@dataclass(frozen=True)
class Window:
    """The only publication metadata a worker may retain between requests."""

    token: UUID
    revision: UUID
    policy: bytes
    started: datetime
    until: datetime
    listing_count: int

    def matches(self, revision: UUID, rules: list[Correction]) -> bool:
        return (
            self.revision == revision
            and self.policy == policy(rules)
            and self.started <= datetime.now(UTC) < self.until
        )


def tags(model: Offering) -> list[str]:
    return [
        *("input:" + name for name in model.inputs),
        *("output:" + name for name in model.outputs),
        *(
            "capability:" + name
            for name, allowed in model.capabilities.items()
            if allowed
        ),
        *("parameter:" + name for name, allowed in model.parameters.items() if allowed),
        *(
            "protocol:" + name
            for name in (model.details.protocols if model.details else [])
        ),
    ]


def project(
    current: Publication, listings: ListingCache, old: dict[Key, bytes]
) -> list[Row]:
    rows: list[Row] = []
    for (version, raw), model in zip(
        listings.offers.items(), current.catalog.models, strict=True
    ):
        body = model.model_dump_json(exclude_defaults=True)
        digest = sha256(version.digest + body.encode()).digest()
        if old.get(version.key) == digest:
            continue
        rows.append(
            {
                "provider": model.provider,
                "upstream_id": model.upstream_id,
                "version": version.digest,
                "digest": digest,
                "original": raw.model_dump_json(exclude_defaults=True),
                "body": body,
                "terms": discovery.searchable(model),
                "tags": tags(model),
                "model_type": model.model_type,
                "model_key": model.name.casefold(),
                "provider_key": model.provider_name.casefold(),
                "input_price": discovery.token_amount(model, "input"),
                "output_price": discovery.token_amount(model, "output"),
                "priced": model.has_rates or model.prices is not None,
                "status": model.status,
            }
        )
    return rows


def files(current: Publication, old: dict[str, str]) -> list[Row]:
    updated: list[Row] = []

    def add(name: str, document: Document) -> None:
        if old.pop(name, None) == document.digest:
            return
        updated.append(
            {
                "name": name,
                "digest": document.digest,
                "body": zlib.compress(document.body, 1),
            }
        )

    def record(value: Record) -> Document:
        return Document.wrap(value.model_dump_json().encode())

    public = current.view()
    add("export", Document.wrap(CATALOG.dump_json(public.catalog)))
    add("directory", record(public.directory))
    add("notices", record(public.notices))
    add("manifest", current.manifest(None))
    complete = current.view(current.plans)
    if current.plans:
        add(
            "complete",
            record(
                Manifest(
                    sources=current.catalog.sources,
                    providers={
                        key: current.shard(key)[0] for key in sorted(complete.groups)
                    },
                )
            ),
        )
    for key, models in complete.groups.items():
        add("shard/" + key, current.shard(key)[1])
        info = discovery.overview(current.catalog, key, models)
        if info:
            add("overview/" + key, record(info))
        # Store each plan's contribution separately instead of materializing
        # exponentially many combinations of the user's include parameters.
        if key in current.plans:
            group = discovery.BrowseIndex(
                current.catalog.model_copy(
                    update={"models": [m for m in models if m.access == "oauth_plan"]}
                ),
                current.plans,
            )
            add("directory/" + key, record(group.directory))
            add("notices/" + key, record(group.notices))
    return updated


def originals(
    rows: list[tuple[str, str, bytes, str, bytes]],
) -> tuple[ListingCache, dict[Key, bytes]]:
    listings = ListingCache()
    known: dict[Key, bytes] = {}
    for provider, upstream_id, version, body, digest in rows:
        key = provider, upstream_id
        # An invalid row is still present, so the writer must replace it even
        # when its stored digest happens to match the corrected projection.
        known[key] = b""
        try:
            model = Offering.model_validate_json(body)
        except ValueError:
            continue
        if key == (model.provider, model.upstream_id):
            listings.offers[ListingVersion(key, version)] = model
            known[key] = digest
    return listings, known


async def read_index(db: AsyncConnection) -> tuple[ListingCache, dict[Key, bytes]]:
    # Reuse validated raw records by their actual relational content, including
    # child tables. These Python objects live only for the duration of this job.
    rows = await db.execute(
        select(
            col(PublicListing.provider),
            col(PublicListing.upstream_id),
            col(PublicListing.version),
            col(PublicListing.original),
            col(PublicListing.digest),
        )
    )
    raw = [(p, key, version, body, digest) for p, key, version, body, digest in rows]
    return await asyncio.to_thread(originals, raw)


async def previous_catalog() -> Catalog:
    """Restore unselected records from the same snapshot as their source rows."""
    async with AsyncSession(await database()) as session:
        db = await session.connection(
            execution_options={"isolation_level": "REPEATABLE READ"}
        )
        listings, _ = await read_index(db)
        _, catalog, _ = await read_catalog(None, listings, session=session)
    assert catalog is not None
    return catalog


async def compile_catalog(session: AsyncSession) -> tuple[Window, Publication, int]:
    db = await session.connection()
    listings, known = await read_index(db)
    revision, catalog, rules = await read_catalog(None, listings, session=session)
    assert catalog is not None
    current = await asyncio.to_thread(Publication, catalog, rules, datetime.now(UTC))
    previous = {
        name: digest
        for name, digest in await db.execute(
            select(col(PublicationFile.name), col(PublicationFile.digest))
        )
    }
    changes = await asyncio.to_thread(project, current, listings, known)
    documents = await asyncio.to_thread(files, current, previous)
    missing = known.keys() - {v.key for v in listings.offers}
    for batch in batched(missing, 2000):
        await db.execute(
            delete(PublicListing).where(
                tuple_(column("provider"), column("upstream_id")).in_(batch)
            )
        )
    await put(db, PublicListing, changes, ("provider", "upstream_id") if known else ())
    if previous:
        await db.execute(
            delete(PublicationFile).where(
                col(PublicationFile.name).in_(previous.keys())
            )
        )
    await put(db, PublicationFile, documents, ("name",))
    window = Window(
        uuid4(),
        revision,
        policy(rules),
        current.started,
        current.until,
        len(current.catalog.models),
    )
    await put(db, PublicationWindow, [{"id": 1, **vars(window)}], ("id",))
    return window, current, len(rules)


def loaded(window: Window, started: float, corrections: int) -> None:
    log(
        "catalog.loaded",
        revision=str(window.revision),
        listings=window.listing_count,
        corrections=corrections,
        duration_ms=elapsed_ms(started),
    )


async def publish_catalog(catalog: Catalog) -> tuple[Window, Publication]:
    """Atomically replace listings, public search rows and downloads."""
    started = monotonic()

    async def derive(session: AsyncSession) -> tuple[Window, Publication, int]:
        await session.scalar(text("SELECT pg_advisory_xact_lock(8130005)"))
        return await compile_catalog(session)

    result = await store(catalog, derive)
    assert result is not None
    window, compiled, corrections = result
    loaded(window, started, corrections)
    return window, compiled


async def prepare() -> tuple[Window, Publication | None]:
    """Serialize rebuilding across workers and atomically swap the whole index."""
    started = monotonic()
    engine = await database()
    while True:
        async with AsyncSession(engine) as session, session.begin():
            db = await session.connection(
                execution_options={"isolation_level": "REPEATABLE READ"}
            )
            revision, rules = await status(session)
            saved = await session.get(PublicationWindow, 1)
            if saved:
                window = Window(**saved.model_dump(exclude={"id"}))
                if window.matches(revision, rules):
                    return window, None
            if await db.scalar(text("SELECT pg_try_advisory_xact_lock(8130005)")):
                window, compiled, corrections = await compile_catalog(session)
                break
        # A peer is already building this window. Keep the connection pool
        # available for reads and for the worker completing the publication.
        await asyncio.sleep(0.1)
    loaded(window, started, corrections)
    return window, compiled


async def activated() -> tuple[Window, Publication]:
    """Return temporary full records to just the sync or history repair job."""
    window, compiled = await prepare()
    if compiled is None:
        _, stored, rules = await read_catalog(None)
        assert stored is not None
        compiled = await asyncio.to_thread(
            Publication, stored, rules, datetime.now(UTC)
        )
    return window, compiled
