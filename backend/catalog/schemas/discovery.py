from datetime import date
from typing import Annotated, Literal

from pydantic import Field, NonNegativeInt

from .base import Record, bounds
from .catalog import (
    Access,
    Catalog,
    IconKey,
    Offering,
    ProviderInfo,
    Source,
    Status,
)
from .pricing import BaseRate, PricingInfo

PageSize = Annotated[int, bounds(1, 50)]
Offset = NonNegativeInt


SortColumn = Literal["Model", "Provider", "Input", "Output", "Context", "Status"]


class Summary(PricingInfo):
    provider: str
    upstream_id: str
    name: str
    status: Status
    retirement: date | None = Field(
        default=None,
        exclude_if=lambda day: day is None,
        description="Provider retirement date, effective from 00:00 UTC when known.",
    )
    context: int | None
    model_type: str | None
    access: Access
    has_rates: bool
    base_rates: list[BaseRate] = Field(
        default_factory=list, exclude_if=lambda rows: not rows
    )
    input_usd_per_million: str | None
    output_usd_per_million: str | None
    source: str


class Page(Record):
    total: int
    has_more: bool
    results: list[Summary]
    sources: list[Source]


class Provider(Record):
    icon_key: IconKey | None = Field(default=None, exclude_if=lambda key: key is None)
    source_id: str | None = Field(default=None, exclude_if=lambda value: value is None)
    id: str
    name: str
    count: int


class Overview(ProviderInfo):
    count: int
    priced: int
    deprecated: int
    types: dict[str, int]
    protocols: list[str]


class BrowsePage(Catalog):
    available_plans: list[str] = Field(default_factory=list)
    overview: Overview | None = None
    types: list[str] = Field(default_factory=list)
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    parameters: list[str] = Field(default_factory=list)
    protocols: list[str] = Field(default_factory=list)
    total: int
    providers: list[Provider]
    capabilities: list[str]
    statuses: list[Status]
    related: list[Offering]


class BrowseFilters(Record):
    q: str = Field(default="", min_length=0, max_length=512)
    provider: str | None = None
    capability: list[str] = Field(default_factory=list)
    status: Status | None = None
    deprecated: bool = False
    sort: SortColumn | None = None
    descending: bool = False
    limit: PageSize = 20
    offset: Offset = 0
    type: list[str] = Field(default_factory=list)
    include: list[str] = Field(default_factory=list)
    input: list[str] = Field(default_factory=list)
    output: list[str] = Field(default_factory=list)
    parameter: list[str] = Field(default_factory=list)
    protocol: str | None = None
    min_context: Annotated[int, bounds(1)] | None = None
    open_weights: bool | None = None
    priced: bool | None = None
    canonical_id: str | None = None


class SearchFilters(BrowseFilters):
    limit: PageSize = 5
