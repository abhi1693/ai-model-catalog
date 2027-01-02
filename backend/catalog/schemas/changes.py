"""Observable catalog changes. UTC observation times are not provider effective dates."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from .base import Record, bounds
from .catalog import IconKey, Route, SourceOrigin, Status
from .discovery import PageSize
from .pricing import ComparisonField, ListedPrices, PriceEvidence, Prices, Tariff

Kind = Literal[
    "listed", "price", "schedule", "limits", "lifecycle", "capabilities", "evidence"
]
Cursor = Annotated[int, bounds(0, 9223372036854775807)]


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
    include_price_sources: bool = Field(
        default=False,
        description="With kind=price, also return switches of the selected price source. These retain their evidence kind and do not advance last_price_change.",
    )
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


class ComparisonSummary(Record):
    """Historic comparisons can record the outcome without publishing the amounts."""

    source: str
    compared: list[ComparisonField]
    differences: list[ComparisonField]


class ChangeState(Record):
    listed_prices: ListedPrices | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    name: str
    status: Status
    retirement: date | None = None
    replacements: list[str] = Field(default_factory=list)
    context: int | None = None
    input_limit: int | None = None
    output_limit: int | None = None
    capabilities: dict[str, bool] = Field(default_factory=dict)
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    prices: Prices | None = None
    tariff: Tariff | None = None
    routes: list[Route] = Field(default_factory=list)
    comparisons: list[PriceEvidence | ComparisonSummary] = Field(default_factory=list)
    source: str
    price_source: str | None = None
    notice_source: str | None = None


class ChangeValue(Record):
    label: str
    before: str | None = None
    after: str | None = None
    before_origin: SourceOrigin | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Publisher of the previous source when identified for this provider.",
    )
    after_origin: SourceOrigin | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Publisher of the new source when identified for this provider.",
    )
    unit: str | None = None


class ChangeDetail(ChangeValue):
    kind: Kind
    route_changes: list[ChangeValue] = Field(
        default_factory=list,
        exclude_if=lambda rows: not rows,
        description="Changed charges and terms for this route, including in compact history.",
    )


class Change(Record):
    id: int
    observed_at: datetime
    provider: str
    upstream_id: str
    name: str
    kinds: list[Kind] = Field(min_length=1)
    details: list[ChangeDetail]
    before: ChangeState | None = Field(default=None, exclude_if=lambda v: v is None)
    after: ChangeState | None = Field(default=None, exclude_if=lambda v: v is None)


class ChangePage(Record):
    provider_icons: dict[str, IconKey] = Field(
        default_factory=dict, exclude_if=lambda icons: not icons
    )
    items: list[Change]
    providers: list[str]
    has_more: bool
    latest_id: int
    first_observed_at: datetime | None
    last_price_change: datetime | None
