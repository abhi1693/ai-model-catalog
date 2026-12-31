"""Observable catalog changes. UTC observation times are not provider effective dates."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from .base import Record
from .catalog import Route, Status
from .discovery import PageSize
from .pricing import PriceEvidence, Prices, Tariff

Kind = Literal[
    "listed", "price", "schedule", "limits", "lifecycle", "capabilities", "evidence"
]
Cursor = Annotated[int, Field(ge=0, le=9223372036854775807)]


class ChangeFilters(Record):
    q: str | None = Field(
        default=None,
        max_length=256,
        description="Search model names and provider/model IDs. Exact ID filters remain case sensitive.",
    )
    provider: str | None = None
    upstream_id: str | None = None
    kind: Kind | None = None
    since: AwareDatetime | None = Field(
        default=None, description="Include changes observed on or after this instant."
    )


class ChangeQuery(ChangeFilters):
    compact: bool = Field(
        default=False,
        description="Omit full before and after records while retaining field changes.",
    )
    before: Cursor | None = Field(
        default=None, description="Read older events with smaller IDs, newest first."
    )
    after: Cursor | None = Field(
        default=None, description="Poll for events with larger IDs, oldest first."
    )
    limit: PageSize = 20


class ChangeState(Record):
    name: str
    status: Status
    retirement: date | None = None
    replacements: list[str] = Field(default=[])
    context: int | None = None
    input_limit: int | None = None
    output_limit: int | None = None
    capabilities: dict[str, bool] = Field(default={})
    inputs: list[str] = Field(default=[])
    outputs: list[str] = Field(default=[])
    prices: Prices | None = None
    tariff: Tariff | None = None
    routes: list[Route] = Field(default=[])
    comparisons: list[PriceEvidence] = Field(default=[])
    source: str
    price_source: str | None = None
    notice_source: str | None = None


class ChangeDetail(Record):
    kind: Kind
    label: str
    before: str | None = None
    after: str | None = None
    unit: str | None = None


class Change(Record):
    id: int
    observed_at: datetime
    provider: str
    upstream_id: str
    name: str
    kinds: list[Kind]
    details: list[ChangeDetail]
    before: ChangeState | None = Field(default=None, exclude_if=lambda v: v is None)
    after: ChangeState | None = Field(default=None, exclude_if=lambda v: v is None)


class ChangePage(Record):
    items: list[Change]
    providers: list[str]
    has_more: bool
    latest_id: int
    first_observed_at: datetime | None
    last_price_change: datetime | None
