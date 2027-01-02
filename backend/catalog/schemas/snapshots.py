"""Validated source data kept in PostgreSQL between successful refreshes."""

from datetime import date, datetime
from typing import Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from .base import Record
from .catalog import Offering
from .pricing import Rates, Tariff


class Notice(Record):
    # A confirmed withdrawal closes this exact route even if a directory
    # continues to list it. This is distinct from a future retirement date.
    withdrawn_at: AwareDatetime | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    status: Literal["deprecated", "retired"] = "deprecated"
    retirement: date | None = None
    replacements: list[str] = Field(default_factory=list)
    retained: bool = Field(default=False, exclude_if=lambda value: not value)
    last_seen: datetime | None = None


class Receipt(Record):
    source_url: str
    request_url: str
    revision: int
    etag: str | None = None
    last_modified: str | None = None


class Checked(Record):
    checked_at: datetime


class Downloaded(Checked):
    receipt: Receipt | None = None


class RateSheet(Downloaded):
    tariffs: dict[str, Tariff] = Field(min_length=1)

    last_seen: dict[str, AwareDatetime] = Field(
        default_factory=dict, exclude_if=lambda value: not value
    )


class Snapshot(Downloaded):
    retained: list[Offering] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )
    price_keys: dict[str, str] = Field(
        default_factory=dict, exclude_if=lambda value: not value
    )
    notices: dict[str, Notice] = Field(default_factory=dict)
    models: list[Offering] = Field(min_length=1)

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len({(m.provider, m.upstream_id) for m in self.models}) != len(self.models):
            raise ValueError("Duplicate provider model")
        return self


class ReferencePrice(Record):
    provider: str
    upstream_id: str
    rates: Rates


class ReferenceBook(Downloaded):
    published_on: date | None = None
    entries: list[ReferencePrice] = Field(min_length=1)


class Announcements(Downloaded):
    notices: dict[str, Notice] = Field(min_length=1)
