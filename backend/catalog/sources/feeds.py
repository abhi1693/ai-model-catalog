"""Source contracts. Each adapter owns its format and exact upstream identities."""

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TypedDict

import httpx

from ..schemas.catalog import Catalog, Offering, Source
from ..schemas.changes import ChangeState
from ..schemas.pricing import Tariff
from ..schemas.snapshots import (
    Announcements,
    Notice,
    RateSheet,
    ReferenceBook,
    ReferencePrice,
    Snapshot,
)
from .cache import REVISION, PublicQuery, download
from .lifecycle import NOTICE_REVISION, retain_notices

type DirectoryLoader = Callable[[httpx.AsyncClient, frozenset[str]], Awaitable[Catalog]]
type ModelParser = Callable[[bytes], list[Offering]]


class ModelList[T](TypedDict):
    data: list[T]


def json_models[T](parse: Callable[[T], list[Offering]]) -> ModelParser:
    """Keep fractional amounts exact when decoding a JSON provider feed."""

    def decode(body: bytes) -> list[Offering]:
        return parse(json.loads(body, parse_float=Decimal))

    return decode


def retirement_notices(
    _body: bytes, models: list[Offering]
) -> dict[str, Notice | None]:
    return {
        item.upstream_id: (
            Notice(retirement=item.retirement) if item.retirement else None
        )
        for item in models
    }


def retain_missing(current: Snapshot, previous: Snapshot, cutoff: datetime) -> None:
    """An explicit listing, including one without usable rates, always wins."""
    reported = {item.upstream_id for item in current.models}
    for item in previous.models:
        seen = item.price_last_seen or previous.checked_at
        if item.has_rates and item.upstream_id not in reported and seen > cutoff:
            current.models.append(item.model_copy(update={"price_last_seen": seen}))


@dataclass(frozen=True)
class ProviderFeed:
    provider: str
    name: str
    url: str
    parse: ModelParser
    allow_directory_prices: bool = True
    text_model_type: str | None = None
    pricing_only: bool = False
    inventory_only: bool = False
    requires_listing: bool = False
    revision: int = REVISION
    retention_cutoff: Callable[[], datetime] | None = None
    normalize_history: Callable[[ChangeState], None] | None = None
    price_keys: Callable[[bytes], dict[str, str]] | None = None
    notices: Callable[[bytes, list[Offering]], Mapping[str, Notice | None]] | None = (
        None
    )
    query: PublicQuery | None = None
    document_url: str | None = None

    async def fetch(self, client: httpx.AsyncClient) -> tuple[Source, Snapshot | None]:
        def parse(body: bytes) -> Snapshot:
            return Snapshot(
                checked_at=datetime.now(UTC),
                models=self.parse(body),
                price_keys=self.price_keys(body) if self.price_keys else {},
            )

        async def reconcile(
            current: Snapshot, previous: Snapshot | None, body: bytes
        ) -> None:
            if self.retention_cutoff and previous:
                retain_missing(current, previous, self.retention_cutoff())
            if self.notices:
                current.notices = await retain_notices(
                    self.provider,
                    self.url,
                    previous,
                    self.notices(body, current.models),
                )

        def validate(snapshot: Snapshot) -> None:
            for item in snapshot.models:
                if item.provider != self.provider:
                    raise ValueError("Feed returned another provider's offering")
                if item.model_type is None and item.outputs == ["text"]:
                    item.model_type = self.text_model_type
                item.has_rates = (
                    item.prices is not None
                    or bool(item.tariff)
                    or any(r.tariff for r in item.routes)
                )

        source, snapshot = await download(
            client,
            "tariffs",
            self.name,
            self.url,
            parse,
            Snapshot,
            query=self.query,
            document_url=self.document_url,
            validate=validate,
            reconcile=reconcile if self.notices or self.retention_cutoff else None,
            revision=(
                max(self.revision, NOTICE_REVISION) if self.notices else self.revision
            ),
        )
        if self.retention_cutoff and snapshot:
            # A 304 rechecks the feed, never the listings missing from it.
            cutoff = self.retention_cutoff()
            snapshot.models = [
                item
                for item in snapshot.models
                if item.price_last_seen is None or item.price_last_seen > cutoff
            ]
        return source, snapshot


@dataclass(frozen=True)
class RateFeed:
    """A separate provider price list can fill missing tariffs for known API IDs."""

    provider: str
    name: str
    url: str
    parse: Callable[[bytes], dict[str, Tariff]]
    prefer_over_directory: bool = False

    async def fetch(self, client: httpx.AsyncClient) -> tuple[Source, RateSheet | None]:
        def parse(body: bytes) -> RateSheet:
            return RateSheet(checked_at=datetime.now(UTC), tariffs=self.parse(body))

        return await download(
            client,
            "sheets",
            self.name,
            self.url,
            parse,
            RateSheet,
        )


@dataclass(frozen=True)
class ComparisonFeed:
    name: str
    url: str
    parse: Callable[[bytes], list[ReferencePrice]]
    published_on: Callable[[bytes], date] | None = None

    async def fetch(
        self, client: httpx.AsyncClient, *, cache_only: bool = False
    ) -> tuple[Source, ReferenceBook | None]:
        def parse(body: bytes) -> ReferenceBook:
            return ReferenceBook(
                checked_at=datetime.now(UTC),
                entries=self.parse(body),
                published_on=self.published_on(body) if self.published_on else None,
            )

        async def reconcile(
            data: ReferenceBook, prior: ReferenceBook | None, _body: bytes
        ) -> None:
            published = data.published_on
            if published and (
                published > data.checked_at.date()
                or (prior and prior.published_on and published < prior.published_on)
            ):
                raise ValueError("Unexpected price publication date")

        source, book = await download(
            client,
            "references",
            self.name,
            self.url,
            parse,
            ReferenceBook,
            cache_only=cache_only,
            reconcile=reconcile,
        )
        if book:
            source.published_on = book.published_on
        return source, book


@dataclass(frozen=True)
class NoticeFeed:
    provider: str
    name: str
    url: str
    parse: Callable[[str], dict[str, Notice]]
    document_url: str | None = None
    revision: int = NOTICE_REVISION

    async def fetch(
        self, client: httpx.AsyncClient
    ) -> tuple[Source, Announcements | None]:
        async def reconcile(
            current: Announcements, previous: Announcements | None, _body: bytes
        ) -> None:
            current.notices = await retain_notices(
                self.provider, self.url, previous, current.notices
            )

        def parse(body: bytes) -> Announcements:
            return Announcements(
                checked_at=datetime.now(UTC), notices=self.parse(body.decode())
            )

        return await download(
            client,
            "notices",
            self.name,
            self.url,
            parse,
            Announcements,
            document_url=self.document_url,
            revision=self.revision,
            reconcile=reconcile,
        )
