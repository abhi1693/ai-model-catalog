"""Read bounded results from one shared, committed public catalog window."""

import asyncio
import logging
import zlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from time import monotonic
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlmodel import col

from ..console import elapsed_ms, log
from ..database import (
    CatalogRevision,
    CatalogSource,
    Listing,
    ModelRow,
    ProviderRow,
    PublicationFile,
    PublicationWindow,
    PublicListing,
    RemovedNotice,
    database,
)
from ..schemas.catalog import Catalog, ModelMetadata, Offering, ReplacementInfo
from ..schemas.discovery import (
    BrowseFilters,
    BrowsePage,
    Overview,
    Page,
    Provider,
    SearchFilters,
)
from ..schemas.publication import Manifest
from ..sources.registry import public_sources
from . import catalog_rows, change_cache, discovery, search_index
from .catalog_rows import Offers
from .catalog_store import read_rows
from .publication import CATALOG, Document
from .shared_publication import Window, prepare


async def stored_file(db: AsyncConnection, name: str) -> tuple[str, bytes]:
    row = (
        await db.execute(
            select(col(PublicationFile.digest), col(PublicationFile.body)).where(
                col(PublicationFile.name) == name
            )
        )
    ).one_or_none()
    if row is None:
        raise KeyError(name)
    digest, compressed = row
    return digest, compressed


async def file(db: AsyncConnection, name: str) -> Document:
    digest, compressed = await stored_file(db, name)
    return Document(await asyncio.to_thread(zlib.decompress, compressed), digest)


# Larger exports remain available from PostgreSQL. Bound the cache copy and
# validate the uncompressed bytes before returning a shared download.
MAX_FILE = 64 * 1024 * 1024


def unpack(cached: bytes) -> Document | None:
    try:
        decoder = zlib.decompressobj()
        body = decoder.decompress(cached[32:], MAX_FILE)
    except zlib.error:
        return None
    if not decoder.eof or decoder.unused_data or sha256(body).digest() != cached[:32]:
        return None
    return Document(body, cached[:32].hex())


async def details(
    db: AsyncConnection, models: list[Offering], *, all_metadata: bool = False
) -> Catalog:
    # Use canonical relational metadata and sources from the same snapshot.
    # In particular, preserve the lab source URL (a non-serialized attribute).
    ids = {m.canonical_id for m in models if m.canonical_id}
    owners = {m.provider for m in models}
    profiles = await db.execute(
        select(ProviderRow)
        .where(col(ProviderRow.id).in_(owners))
        .order_by(col(ProviderRow.position))
    )
    metadata = select(ModelRow).where(col(ModelRow.position).is_not(None))
    if not all_metadata:
        metadata = metadata.where(col(ModelRow.canonical_id).in_(ids))
    labs = await db.execute(metadata.order_by(col(ModelRow.position)))
    result = catalog_rows.decode(
        [dict(row) for row in profiles.mappings()],
        [dict(row) for row in labs.mappings()],
        Offers([], [], [], []),
        await read_rows(db, CatalogSource),
        [],
    )
    result.sources = public_sources(result.sources)
    if all_metadata:
        result.models = models
        return result
    return discovery.select(result, models)


def combine_facets(base: BrowsePage, extra: BrowsePage) -> None:
    for field in (
        "types",
        "inputs",
        "outputs",
        "parameters",
        "protocols",
        "capabilities",
        "statuses",
    ):
        setattr(
            base, field, sorted(set(getattr(base, field)).union(getattr(extra, field)))
        )
    known = {p.id: p for p in base.providers}
    for provider in extra.providers:
        if provider.id in known:
            known[provider.id].count += provider.count
        else:
            base.providers.append(provider)
    base.providers.sort(key=lambda row: row.name.casefold())


async def facets(
    db: AsyncConnection, include: list[str] | None, deprecated: bool = False
) -> BrowsePage:
    name = "notices" if deprecated else "directory"
    result = BrowsePage.model_validate_json((await file(db, name)).body)
    for plan in discovery.values(include).intersection(result.available_plans):
        extra = BrowsePage.model_validate_json((await file(db, name + "/" + plan)).body)
        combine_facets(result, extra)
    return result


def page_key(token: UUID, query: BrowseFilters) -> str:
    route = "search" if isinstance(query, SearchFilters) else "browse"
    digest = sha256(query.model_dump_json().encode()).hexdigest()
    return f"catalog:{route}:v1:{token}:{digest}"


@dataclass(frozen=True)
class Reader:
    window: Window

    @asynccontextmanager
    async def connection(self) -> AsyncIterator[tuple[AsyncConnection, UUID]]:
        # A publication can change between the revision check and this read.
        # Pin both the relational rows and projection in one MVCC snapshot.
        window = self.window
        while True:
            async with (await database()).connect() as db:
                await db.execution_options(isolation_level="REPEATABLE READ")
                token = await db.scalar(
                    select(col(PublicationWindow.token)).join(
                        CatalogRevision,
                        col(CatalogRevision.revision)
                        == col(PublicationWindow.revision),
                    )
                )
                if token == window.token:
                    yield db, window.token
                    return
            window, _ = await prepare()

    async def browse(self, filters: BrowseFilters) -> BrowsePage:
        if cached := await change_cache.cached_record(
            page_key(self.window.token, filters), BrowsePage
        ):
            return cached
        async with self.connection() as (db, token):
            result = await facets(db, filters.include, filters.deprecated)
            rows, result.total = await search_index.page(db, filters)
            result.models = [discovery.preview(m) for m in rows]
            targets = list(
                dict.fromkeys((m.provider, k) for m in rows for k in m.replacements)
            )
            related = await search_index.by_id(db, targets, required=False)
            result.related = [discovery.preview(m) for m in related]
            if filters.provider and any(
                p.id == filters.provider for p in result.providers
            ):
                result.overview = Overview.model_validate_json(
                    (await file(db, "overview/" + filters.provider)).body
                )
        await change_cache.cache_page(page_key(token, filters), result)
        return result

    async def search(self, filters: SearchFilters) -> Page:
        if cached := await change_cache.cached_record(
            page_key(self.window.token, filters), Page
        ):
            return cached
        async with self.connection() as (db, token):
            rows, total = await search_index.page(db, filters)
            sources = (await facets(db, None)).sources
            result = discovery.summaries(rows, total, sources, filters)
        await change_cache.cache_page(page_key(token, filters), result)
        return result

    async def compare(self, ids: list[str]) -> Catalog:
        keys = [
            (owner, key) for owner, _, key in (value.partition("/") for value in ids)
        ]
        async with self.connection() as (db, _):
            return await details(db, await search_index.by_id(db, keys))

    async def model(self, provider: str, upstream_id: str) -> Catalog:
        async with self.connection() as (db, _):
            return await details(
                db, await search_index.by_id(db, [(provider, upstream_id)])
            )

    async def replacements(self, provider: str, upstream_id: str) -> ReplacementInfo:
        async with self.connection() as (db, _):
            removed = (
                (
                    await db.execute(
                        select(RemovedNotice).where(
                            col(RemovedNotice.provider) == provider,
                            col(RemovedNotice.upstream_id) == upstream_id,
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if removed:
                notice = ReplacementInfo.model_validate(removed)
                notice.sources = public_sources(notice.sources)
                if notice.retirement and notice.retirement <= datetime.now(UTC).date():
                    notice.status = "retired"
                return notice
            selected = await details(
                db, await search_index.by_id(db, [(provider, upstream_id)])
            )
            return discovery.replacements(
                discovery.BrowseIndex(selected, []), provider, upstream_id
            )

    async def providers(
        self, include: list[str] | None = None, types: list[str] | None = None
    ) -> list[Provider]:
        async with self.connection() as (db, _):
            result = (await facets(db, include)).providers
            kinds = discovery.values(types)
            if not kinds or "all" in kinds:
                return result
            counts = {
                provider: count
                for provider, count in await db.execute(
                    select(col(Listing.provider), func.count())
                    .join(PublicListing, search_index.IDENTITY)
                    .where(
                        search_index.visible(include),
                        col(PublicListing.model_type).in_(kinds),
                    )
                    .group_by(col(Listing.provider))
                )
            }
            return [
                p.model_copy(update={"count": counts[p.id]})
                for p in result
                if p.id in counts
            ]

    async def paths(self) -> dict[str, list[str]]:
        async with self.connection() as (db, _):
            result: dict[str, list[str]] = {}
            for provider, upstream in await db.execute(
                select(col(Listing.provider), col(Listing.upstream_id))
                .where(col(Listing.access) == "api")
                .order_by(col(Listing.position))
            ):
                result.setdefault(provider, []).append(upstream)
            return result

    async def metadata(self, types: list[str] | None) -> dict[str, ModelMetadata]:
        async with self.connection() as (db, _):
            return discovery.visible(
                await details(db, [], all_metadata=True), types=types
            ).metadata

    async def selected(
        self,
        *,
        provider: str | None = None,
        include: list[str] | None = None,
        types: list[str] | None = None,
        deprecated: bool = False,
    ) -> Catalog:
        kinds = discovery.values(types)
        statement = (
            select(col(PublicListing.body))
            .join(Listing, search_index.IDENTITY)
            .order_by(col(Listing.position))
        )
        if provider is not None:
            statement = statement.where(col(Listing.provider) == provider)
        else:
            statement = statement.where(search_index.visible(include))
        if kinds and "all" not in kinds:
            statement = statement.where(col(PublicListing.model_type).in_(kinds))
        if deprecated:
            statement = statement.where(search_index.DEPRECATED)
        async with self.connection() as (db, _):
            payloads = (await db.scalars(statement)).all()
            rows = await asyncio.to_thread(
                lambda: [Offering.model_validate_json(body) for body in payloads]
            )
            if deprecated:
                return Catalog(sources=(await facets(db, None)).sources, models=rows)
            catalog = await details(db, rows, all_metadata=provider is None)
            return (
                discovery.visible(catalog, include, types)
                if provider is None
                else catalog
            )

    async def document(self, name: str) -> Document:
        key = f"catalog:file:v1:{self.window.token}:{name}"
        if (saved := await change_cache.cached_bytes(key)) and (
            hit := await asyncio.to_thread(unpack, saved)
        ):
            return hit
        async with self.connection() as (db, token):
            digest, compressed = await stored_file(db, name)
        body = await asyncio.to_thread(zlib.decompress, compressed)
        if (
            token == self.window.token
            and len(body) <= MAX_FILE
            and change_cache.available()
        ):
            await change_cache.cache_bytes(key, bytes.fromhex(digest) + compressed)
        return Document(body, digest)

    async def manifest(self, include: list[str] | None) -> Document:
        if not include:
            return await self.document("manifest")
        async with self.connection() as (db, _):
            base = await facets(db, include)
            if not discovery.values(include).intersection(base.available_plans):
                return await file(db, "manifest")
            complete = await file(db, "complete")
            manifest = Manifest.model_validate_json(complete.body)
            wanted = {p.id for p in base.providers}
            manifest.providers = {
                k: v for k, v in manifest.providers.items() if k in wanted
            }
            return Document.encode(manifest)

    async def export(self, include: list[str] | None, types: list[str] | None) -> bytes:
        started = monotonic()
        if types or include:
            mode = "filtered"
            selected = await self.selected(include=include, types=types)
            body = await asyncio.to_thread(lambda: CATALOG.dump_json(selected))
        else:
            mode = "shared"
            body = (await self.document("export")).body
        log(
            "catalog.export",
            level=logging.DEBUG,
            mode=mode,
            bytes=len(body),
            duration_ms=elapsed_ms(started),
        )
        return body
