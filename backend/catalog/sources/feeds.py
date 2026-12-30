"""Source contracts. Each adapter owns its format and exact upstream identities."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

from ..schemas.catalog import Catalog, Offering, Source
from ..schemas.snapshots import Announcements, Notice, Snapshot
from .cache import download

type DirectoryLoader = Callable[
    [httpx.AsyncClient, Path, frozenset[str]], Awaitable[Catalog]
]
type ModelParser = Callable[[bytes], list[Offering]]


def json_models(parse: Callable[[dict[str, Any]], list[Offering]]) -> ModelParser:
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

    async def fetch(
        self, client: httpx.AsyncClient, path: Path
    ) -> tuple[Source, Snapshot | None]:
        def parse(body: bytes) -> Snapshot:
            return Snapshot(checked_at=datetime.now(UTC), models=self.parse(body))

        def validate(snapshot: Snapshot) -> None:
            for item in snapshot.models:
                if item.provider != self.provider:
                    raise ValueError("Feed returned another provider's offering")
                if item.model_type is None and item.outputs == ["text"]:
                    item.model_type = self.text_model_type
                item.has_rates = item.prices is not None or bool(
                    item.details and item.details.rates
                )

        return await download(
            client, path, self.name, self.url, parse, Snapshot, validate=validate
        )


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
        )
