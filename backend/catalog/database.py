"""PostgreSQL storage shared by the collectors, publication and change feed."""

import os
from asyncio import Lock
from datetime import date, datetime
from decimal import Decimal
from time import monotonic
from typing import ClassVar
from uuid import UUID

from sqlalchemy import (
    URL,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    literal_column,
    make_url,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSON, JSONB
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlmodel import Field, SQLModel

from .console import elapsed_ms, log


class SyncSchedule(SQLModel, table=True):
    __tablename__: ClassVar[str] = "sync_schedules"
    __table_args__ = (
        CheckConstraint("interval_seconds BETWEEN 60 AND 2592000"),
        CheckConstraint("last_result IN ('completed','partial','failed')"),
    )

    target: str = Field(primary_key=True)
    interval_seconds: int | None = None
    paused: bool = False
    last_run_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    last_result: str | None = None
    next_run_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class RateLimit(SQLModel, table=True):
    __tablename__: ClassVar[str] = "rate_limits"

    bucket: str = Field(primary_key=True)
    expires_at: datetime = Field(sa_type=DateTime(timezone=True), index=True)


class StoredSnapshot(SQLModel, table=True):
    __tablename__: ClassVar[str] = "snapshots"

    __table_args__ = (CheckConstraint("json_typeof(payload) = 'object'"),)

    category: str = Field(primary_key=True)
    name: str = Field(primary_key=True)
    checked_at: datetime = Field(sa_type=DateTime(timezone=True))
    # Preserve ordering in the upstream directory and nested model mappings.
    payload: dict[str, object] = Field(sa_type=JSON)


class PriceCorrection(SQLModel, table=True):
    __tablename__: ClassVar[str] = "corrections"
    __table_args__ = (
        CheckConstraint("expires > reviewed"),
        CheckConstraint("mode IN ('replace', 'fill_missing')"),
        CheckConstraint("jsonb_typeof(tariff) = 'object'"),
        CheckConstraint("length(trim(reason)) > 0"),
    )

    id: int | None = Field(default=None, primary_key=True)
    provider: str
    upstream_id: str
    mode: str
    reviewed: date
    expires: date
    source: str
    reason: str
    tariff: dict[str, object] = Field(sa_type=JSONB)


class Baseline(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("octet_length(digest) = 32"),
        CheckConstraint("jsonb_typeof(state) = 'object'"),
    )

    provider: str = Field(primary_key=True)
    model: str = Field(primary_key=True)
    first_seen: datetime = Field(sa_type=DateTime(timezone=True))
    last_price: datetime | None = Field(sa_type=DateTime(timezone=True))
    digest: bytes
    state: dict[str, object] = Field(sa_type=JSONB)


# Keep the expression identical in the index and in ORM queries. Bind parameters
# for the separators or JSON key would prevent a generic plan using the index.
EVENT_LABEL = literal_column(
    "lower((((provider || '/') || model) || ' ') || (current ->> 'name'))", Text()
)


class Event(SQLModel, table=True):
    __tablename__: ClassVar[str] = "events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["provider", "model"], ["baseline.provider", "baseline.model"]
        ),
        Index("events_model_cursor", "provider", "model", "id"),
        Index("events_provider_cursor", "provider", "id"),
        Index("events_observed", "observed"),
        Index(
            "events_search",
            EVENT_LABEL.label("search"),
            postgresql_using="gin",
            postgresql_ops={"search": "gin_trgm_ops"},
        ),
        Index("events_kinds", "kinds", postgresql_using="gin"),
        CheckConstraint(
            "cardinality(kinds) > 0 AND kinds <@ ARRAY['listed','price','schedule','limits','lifecycle','capabilities','evidence']::text[]"
        ),
        CheckConstraint("jsonb_typeof(current) = 'object'"),
        CheckConstraint("previous IS NOT NULL OR kinds = ARRAY['listed']::text[]"),
    )

    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    observed: datetime = Field(sa_type=DateTime(timezone=True))
    provider: str
    model: str
    kinds: list[str] = Field(sa_type=ARRAY(Text))
    previous: dict[str, object] | None = Field(sa_type=JSONB(none_as_null=True))
    current: dict[str, object] = Field(sa_type=JSONB)


class ProviderRow(SQLModel, table=True):
    __tablename__: ClassVar[str] = "providers"
    __table_args__ = (
        CheckConstraint("length(trim(id)) > 0 AND length(trim(name)) > 0"),
        CheckConstraint("position >= 0"),
        CheckConstraint("icon_key ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$'"),
    )

    id: str = Field(primary_key=True)
    name: str
    # Only directory profiles belong in the API's provider_info mapping.
    position: int | None
    source_id: str | None
    doc: str | None
    env: list[str] = Field(sa_type=ARRAY(Text))
    icon_key: str | None = None


class ModelRow(SQLModel, table=True):
    """Canonical identities may be shared. An unlinked model belongs to one exact listing."""

    __tablename__: ClassVar[str] = "models"
    __table_args__ = (
        UniqueConstraint("canonical_id"),
        UniqueConstraint("local_provider", "local_upstream_id"),
        CheckConstraint(
            "(canonical_id IS NOT NULL AND local_provider IS NULL AND local_upstream_id IS NULL) OR "
            "(canonical_id IS NULL AND local_provider IS NOT NULL AND local_upstream_id IS NOT NULL)"
        ),
        CheckConstraint(
            "position IS NULL OR (position >= 0 AND canonical_id IS NOT NULL AND name IS NOT NULL)"
        ),
        CheckConstraint("octet_length(digest) = 32"),
    )

    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    canonical_id: str | None
    local_provider: str | None = Field(foreign_key="providers.id")
    local_upstream_id: str | None
    position: int | None
    name: str | None
    family: str | None
    model_type: str | None
    description: str | None
    open_weights: bool | None
    license: str | None
    source_url: str | None
    attributes: dict[str, object] = Field(sa_type=JSON)
    digest: bytes


class Listing(SQLModel, table=True):
    """Provider-specific availability, limits and prices. One row per exact upstream ID."""

    __tablename__: ClassVar[str] = "listings"
    __table_args__ = (
        CheckConstraint("position >= 0"),
        CheckConstraint("octet_length(digest) = 32"),
        CheckConstraint("length(trim(upstream_id)) > 0 AND length(trim(name)) > 0"),
        CheckConstraint(
            "status IN ('active','preview','deprecated','retired','missing')"
        ),
        CheckConstraint("access IN ('api','oauth_plan')"),
        CheckConstraint("context > 0 AND input_limit > 0 AND output_limit > 0"),
        CheckConstraint("(input_price IS NULL) = (output_price IS NULL)"),
        CheckConstraint("input_price >= 0 AND output_price >= 0"),
        Index("listings_model_provider", "model_id", "provider"),
        Index("listings_access_type_status", "access", "model_type", "status"),
        Index(
            "listings_retirement",
            "retirement",
            postgresql_where=text("retirement IS NOT NULL"),
        ),
    )

    provider: str = Field(primary_key=True, foreign_key="providers.id")
    upstream_id: str = Field(primary_key=True)
    model_id: int = Field(foreign_key="models.id", sa_type=BigInteger)
    position: int
    digest: bytes
    name: str
    provider_name: str | None
    access: str
    status: str
    model_type: str | None
    family: str | None
    context: int | None = Field(sa_type=BigInteger)
    input_limit: int | None = Field(sa_type=BigInteger)
    output_limit: int | None = Field(sa_type=BigInteger)
    open_weights: bool | None
    has_rates: bool
    input_price: Decimal | None = Field(sa_type=Numeric)
    output_price: Decimal | None = Field(sa_type=Numeric)
    inputs: list[str] = Field(sa_type=ARRAY(Text))
    outputs: list[str] = Field(sa_type=ARRAY(Text))
    capabilities: dict[str, bool] = Field(sa_type=JSON)
    parameters: dict[str, bool] = Field(sa_type=JSON)
    source: str
    metadata_source: str | None
    price_source: str | None
    notice_source: str | None
    retirement: date | None
    replacements: list[str] = Field(sa_type=ARRAY(Text))
    # Variable protocol details, conditions, tiers and review evidence.
    attributes: dict[str, object] = Field(sa_type=JSON)


class ListingRoute(SQLModel, table=True):
    __tablename__: ClassVar[str] = "listing_routes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["provider", "upstream_id"],
            ["listings.provider", "listings.upstream_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("position >= 0 AND context > 0 AND output_limit > 0"),
        Index("listing_routes_region", "region", "provider"),
    )

    provider: str = Field(primary_key=True)
    upstream_id: str = Field(primary_key=True)
    position: int = Field(primary_key=True)
    route_id: str
    region: str | None
    source: str
    context: int | None = Field(sa_type=BigInteger)
    output_limit: int | None = Field(sa_type=BigInteger)
    skus: dict[str, str] = Field(sa_type=JSON)
    tariff: dict[str, object] | None = Field(sa_type=JSON(none_as_null=True))


class RateRow(SQLModel):
    provider: str = Field(primary_key=True)
    upstream_id: str = Field(primary_key=True)
    position: int = Field(primary_key=True)
    modality: str
    direction: str
    unit: str
    quantity: int = Field(sa_type=BigInteger)
    price: Decimal = Field(sa_type=Numeric)
    attributes: dict[str, object] = Field(sa_type=JSON)


class ListingRate(RateRow, table=True):
    __tablename__: ClassVar[str] = "listing_rates"
    __table_args__ = (
        ForeignKeyConstraint(
            ["provider", "upstream_id"],
            ["listings.provider", "listings.upstream_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("position >= 0 AND quantity > 0 AND price >= 0"),
        UniqueConstraint("provider", "upstream_id", "modality", "direction", "unit"),
    )


class RouteRate(RateRow, table=True):
    __tablename__: ClassVar[str] = "route_rates"
    __table_args__ = (
        ForeignKeyConstraint(
            ["provider", "upstream_id", "route_position"],
            [
                "listing_routes.provider",
                "listing_routes.upstream_id",
                "listing_routes.position",
            ],
            ondelete="CASCADE",
        ),
        CheckConstraint("position >= 0 AND quantity > 0 AND price >= 0"),
        UniqueConstraint(
            "provider", "upstream_id", "route_position", "modality", "direction", "unit"
        ),
    )

    route_position: int = Field(primary_key=True)


class CatalogSource(SQLModel, table=True):
    __tablename__: ClassVar[str] = "catalog_sources"
    __table_args__ = (CheckConstraint("position >= 0"),)

    position: int = Field(primary_key=True, sa_column_kwargs={"autoincrement": False})
    name: str
    url: str = Field(index=True)
    checked_at: datetime | None = Field(sa_type=DateTime(timezone=True))
    published_on: date | None
    stale: bool
    provider_checks: dict[str, object] = Field(
        default_factory=dict,
        sa_type=JSONB,
        sa_column_kwargs={"server_default": text("'{}'::jsonb")},
    )


class RemovedNotice(SQLModel, table=True):
    __tablename__: ClassVar[str] = "removed_notices"

    provider: str = Field(primary_key=True, foreign_key="providers.id")
    upstream_id: str = Field(primary_key=True)
    status: str
    retirement: date | None
    replacements: list[str] = Field(sa_type=ARRAY(Text))
    notice_source: str | None
    notice_retained: bool
    notice_last_seen: datetime | None = Field(sa_type=DateTime(timezone=True))
    sources: list[dict[str, object]] = Field(sa_type=JSON)


class CatalogRevision(SQLModel, table=True):
    __tablename__: ClassVar[str] = "catalog_revision"
    __table_args__ = (CheckConstraint("id = 1"), CheckConstraint("listing_count > 0"))

    id: int = Field(primary_key=True)
    revision: UUID
    listing_count: int


class PublicationWindow(SQLModel, table=True):
    __tablename__: ClassVar[str] = "publication_window"
    __table_args__ = (
        CheckConstraint("id=1 AND started < until AND listing_count > 0"),
    )

    id: int = Field(primary_key=True, sa_column_kwargs={"autoincrement": False})
    token: UUID
    revision: UUID
    policy: bytes
    started: datetime = Field(sa_type=DateTime(timezone=True))
    until: datetime = Field(sa_type=DateTime(timezone=True))
    listing_count: int


class PublicListing(SQLModel, table=True):
    """Derived fields for the current corrected and time-resolved publication."""

    __tablename__: ClassVar[str] = "public_listings"
    __table_args__ = (
        Index(
            "public_terms",
            "terms",
            postgresql_using="gin",
            postgresql_ops={"terms": "gin_trgm_ops"},
        ),
        Index("public_tags", "tags", postgresql_using="gin"),
    )

    provider: str = Field(primary_key=True)
    upstream_id: str = Field(primary_key=True)
    version: bytes
    digest: bytes
    original: str = Field(sa_type=Text)
    body: str = Field(sa_type=Text)
    terms: str = Field(sa_type=Text)
    tags: list[str] = Field(sa_type=ARRAY(Text))
    model_type: str | None
    model_key: str = Field(sa_type=Text)
    provider_key: str = Field(sa_type=Text)
    input_price: Decimal | None = Field(sa_type=Numeric)
    output_price: Decimal | None = Field(sa_type=Numeric)
    priced: bool
    status: str


class PublicationFile(SQLModel, table=True):
    __tablename__: ClassVar[str] = "publication_files"

    name: str = Field(primary_key=True)
    digest: str
    body: bytes


class HistoryRevision(SQLModel, table=True):
    __tablename__: ClassVar[str] = "history_revision"
    __table_args__ = (CheckConstraint("id = 1"),)

    id: int = Field(primary_key=True)
    revision: UUID
    sources: dict[str, str] = Field(sa_type=JSONB)


_lock = Lock()
_engine: AsyncEngine | None = None


def database_url() -> URL:
    url = make_url(os.environ.get("DATABASE_URL", ""))
    if url.drivername not in {"postgresql", "postgresql+psycopg"}:
        raise SQLAlchemyError("DATABASE_URL must specify PostgreSQL")
    return url.set(drivername="postgresql+psycopg")


async def database() -> AsyncEngine:
    global _engine
    async with _lock:
        if _engine is None:
            started = monotonic()
            engine = create_async_engine(
                database_url(),
                pool_pre_ping=True,
                connect_args={"connect_timeout": 5},
                hide_parameters=True,
            )
            try:
                async with engine.connect() as connection:
                    await connection.execute(
                        text("SELECT revision FROM catalog_revision LIMIT 0")
                    )
            except Exception:
                await engine.dispose()
                raise
            _engine = engine
            log("database.ready", duration_ms=elapsed_ms(started))
        return _engine


async def close_database() -> None:
    global _engine, _lock
    async with _lock:
        if _engine is not None:
            await _engine.dispose()
            _engine = None
            log("database.closed")
        # Like the connection pool, a contended lock belongs to the lifespan's event loop.
        _lock = Lock()
