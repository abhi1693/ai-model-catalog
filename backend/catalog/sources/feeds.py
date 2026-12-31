"""Source contracts. Each adapter owns its format and exact upstream identities."""

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import TypedDict

import httpx

from ..schemas.catalog import Catalog, Offering, Source
from ..schemas.snapshots import (
    Announcements,
    Notice,
    ReferenceBook,
    ReferencePrice,
    Snapshot,
)
from .cache import REVISION, download
from .lifecycle import NOTICE_REVISION, retain_notices

type DirectoryLoader = Callable[
    [httpx.AsyncClient, Path, frozenset[str]], Awaitable[Catalog]
]
type ModelParser = Callable[[bytes], list[Offering]]


class ModelList[T](TypedDict):
    data: list[T]


def json_models[T](parse: Callable[[T], list[Offering]]) -> ModelParser:
    """Keep fractional amounts exact when decoding a JSON provider feed."""

    def decode(body: bytes) -> list[Offering]:
        return parse(json.loads(body, parse_float=Decimal))

    return decode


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
    notices: Callable[[bytes, list[Offering]], Mapping[str, Notice | None]] | None = (
        None
    )

    async def fetch(
        self, client: httpx.AsyncClient, path: Path
    ) -> tuple[Source, Snapshot | None]:
        def parse(body: bytes) -> Snapshot:
            return Snapshot(
                checked_at=datetime.now(UTC),
                models=self.parse(body),
            )

        def reconcile(
            current: Snapshot, previous: Snapshot | None, body: bytes
        ) -> None:
            assert self.notices is not None
            current.notices = retain_notices(
                path,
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

        return await download(
            client,
            path / "tariffs",
            self.name,
            self.url,
            parse,
            Snapshot,
            validate=validate,
            reconcile=reconcile if self.notices else None,
            revision=NOTICE_REVISION if self.notices else REVISION,
        )


@dataclass(frozen=True)
class ComparisonFeed:
    name: str
    url: str
    parse: Callable[[bytes], list[ReferencePrice]]
    published_on: Callable[[bytes], date] | None = None

    async def fetch(
        self, client: httpx.AsyncClient, path: Path
    ) -> tuple[Source, ReferenceBook | None]:
        def parse(body: bytes) -> ReferenceBook:
            return ReferenceBook(
                checked_at=datetime.now(UTC),
                entries=self.parse(body),
                published_on=self.published_on(body) if self.published_on else None,
            )

        def reconcile(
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
            path / "references",
            self.name,
            self.url,
            parse,
            ReferenceBook,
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

    async def fetch(
        self, client: httpx.AsyncClient, path: Path
    ) -> tuple[Source, Announcements | None]:
        def reconcile(
            current: Announcements, previous: Announcements | None, _body: bytes
        ) -> None:
            current.notices = retain_notices(
                path, self.provider, self.url, previous, current.notices
            )

        def parse(body: bytes) -> Announcements:
            return Announcements(
                checked_at=datetime.now(UTC), notices=self.parse(body.decode())
            )

        return await download(
            client,
            path,
            self.name,
            self.url,
            parse,
            Announcements,
            document_url=self.document_url,
            revision=NOTICE_REVISION,
            reconcile=reconcile,
        )
