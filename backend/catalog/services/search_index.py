"""Select a page from the shared, corrected PostgreSQL search index."""

from sqlalchemy import ColumnElement, and_, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlmodel import col

from ..database import Listing, ModelRow, PublicListing
from ..schemas.catalog import Offering
from ..schemas.discovery import BrowseFilters
from .discovery import values

IDENTITY = and_(
    col(Listing.provider) == col(PublicListing.provider),
    col(Listing.upstream_id) == col(PublicListing.upstream_id),
)
DEPRECATED = col(PublicListing.status).in_(("deprecated", "retired"))


def visible(include: list[str] | None) -> ColumnElement[bool]:
    api = col(Listing.access) == "api"
    extra = values(include)
    return or_(api, col(Listing.provider).in_(extra)) if extra else api


def conditions(f: BrowseFilters) -> list[ColumnElement[bool]]:
    where = [visible(f.include)]
    if f.provider:
        where.append(col(Listing.provider) == f.provider)
    if f.status:
        where.append(col(PublicListing.status) == f.status)
    if f.deprecated:
        where.append(DEPRECATED)
    if f.q:
        where.append(col(PublicListing.terms).contains(f.q.casefold(), autoescape=True))
    if f.min_context:
        where.append(col(Listing.context) >= min(f.min_context, 2**63))
    if f.canonical_id:
        where.append(
            col(Listing.model_id).in_(
                select(col(ModelRow.id)).where(
                    col(ModelRow.canonical_id) == f.canonical_id
                )
            )
        )
    if f.open_weights is not None:
        where.append(col(Listing.open_weights) == f.open_weights)
    if f.priced is not None:
        where.append(col(PublicListing.priced) == f.priced)
    types = values(f.type)
    if types and "all" not in types:
        where.append(col(PublicListing.model_type).in_(types))
    required = [
        *("capability:" + v for v in set(f.capability)),
        *("parameter:" + v for v in set(f.parameter)),
        *("input:" + v for v in values(f.input)),
        *("output:" + v for v in values(f.output)),
    ]
    if f.protocol:
        required.append("protocol:" + f.protocol)
    if required:
        where.append(col(PublicListing.tags).bool_op("@>")(required))
    return where


async def page(db: AsyncConnection, f: BrowseFilters) -> tuple[list[Offering], int]:
    filters = conditions(f)
    total = (
        await db.scalar(
            select(func.count())
            .select_from(PublicListing)
            .join(Listing, IDENTITY)
            .where(*filters)
        )
        or 0
    )
    if f.offset >= total:
        return [], total
    statement = select(col(PublicListing.body)).join(Listing, IDENTITY).where(*filters)
    if f.sort:
        column = {
            "Model": col(PublicListing.model_key).collate("C"),
            "Provider": col(PublicListing.provider_key).collate("C"),
            "Input": col(PublicListing.input_price),
            "Output": col(PublicListing.output_price),
            "Status": col(PublicListing.status).collate("C"),
            "Context": col(Listing.context),
        }[f.sort]
        statement = statement.order_by(
            (column.desc() if f.descending else column.asc()).nulls_last()
        )
    rows = await db.scalars(
        statement.order_by(col(Listing.position)).offset(f.offset).limit(f.limit)
    )
    return [Offering.model_validate_json(row) for row in rows], total


async def by_id(
    db: AsyncConnection, keys: list[tuple[str, str]], *, required: bool = True
) -> list[Offering]:
    if not keys:
        return []
    rows = await db.execute(
        select(
            col(PublicListing.provider),
            col(PublicListing.upstream_id),
            col(PublicListing.body),
        ).where(
            tuple_(col(PublicListing.provider), col(PublicListing.upstream_id)).in_(
                keys
            )
        )
    )
    known = {(p, k): Offering.model_validate_json(payload) for p, k, payload in rows}
    if required and any(key not in known for key in keys):
        raise ValueError(
            "Unknown provider or upstream_id. Use search_models for exact IDs."
        )
    return [known[key] for key in keys if key in known]
