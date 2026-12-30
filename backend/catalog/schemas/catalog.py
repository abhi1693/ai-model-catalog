from datetime import date, datetime
from typing import Literal

from pydantic import Field, PositiveInt, PrivateAttr

from .base import Record
from .pricing import BaseRate, Multiplier, PriceReview, Prices, Rate

Access = Literal["api", "oauth_plan"]
Status = Literal["listed", "active", "preview", "deprecated", "retired", "missing"]


class Protocol(Record):
    base_url: str
    path: str | None = None
    sdk: dict[str, str]
    capabilities: dict[str, object] = Field(default={})
    compatibility: dict[str, object] = Field(default={})


class Details(Record):
    description: str
    knowledge: str | None = None
    release_date: str | None = None
    last_updated: str | None = None
    phase: str | None = None
    input_formats: list[str]
    output_formats: list[str]
    request_bytes: PositiveInt | None = None
    file_limits: dict[str, dict[str, int]] = Field(default={})
    reasoning: dict[str, object] = Field(default={})
    cache: bool | dict[str, object] | None = None
    service_tiers: list[str] = Field(default=[])
    recommended_api: str
    protocols: dict[str, Protocol]
    modes: dict[str, dict[str, object]] = Field(default={})
    rates: list[Rate] = Field(default=[])
    multipliers: list[Multiplier] = Field(default=[])


class Reference(Record):
    url: str
    label: str | None = None
    type: str | None = None
    format: str | None = None
    quantization: str | None = None


class Benchmark(Record):
    name: str
    score: float
    source: str
    metric: str | None = None
    variant: str | None = None
    date: str | None = None
    version: str | None = None
    harness: str | None = None
    dataset: str | None = None


class ModelMetadata(Record):
    """Lab facts only. Host-specific prices and limits belong to offerings."""

    # Preserve the supplying directory when filtering a response, without
    # repeating its URL on each public metadata entry.
    _source_url: str | None = PrivateAttr(default=None)

    id: str
    name: str
    description: str | None = None
    family: str | None = None
    type: str | None = None
    knowledge: str | None = None
    release_date: str | None = None
    last_updated: str | None = None
    open_weights: bool | None = None
    license: str | None = None
    weights: list[Reference] = Field(default=[])
    links: list[Reference] = Field(default=[])
    benchmarks: list[Benchmark] = Field(default=[])
    modalities: dict[str, list[str]] = Field(default={})
    limit: dict[str, int] = Field(default={})
    attachment: bool | None = None
    reasoning: bool | None = None
    tool_call: bool | None = None
    temperature: bool | None = None


class ProviderInfo(Record):
    id: str
    name: str
    doc: str | None = None
    env: list[str] = Field(default=[])
    source_id: str | None = None


class Offering(Record):
    provider: str
    provider_name: str
    upstream_id: str
    model_type: str | None = None
    access: Access = "api"
    family: str | None = None
    input_limit: PositiveInt | None = None
    details: Details | None = None
    metadata_source: str | None = None
    has_rates: bool = False
    base_rates: list[BaseRate] = Field(
        default_factory=list,
        exclude_if=lambda rows: not rows,
        description="Lightweight non-text-table rates for browse results. Full rules are in details.rates.",
    )
    canonical_id: str | None = None
    name: str
    status: Status
    inputs: list[str] = Field(default=[])
    outputs: list[str] = Field(default=[])
    capabilities: dict[str, bool] = Field(default={})
    parameters: dict[str, bool] = Field(default={})
    reasoning_efforts: list[str] = Field(default=[])
    context: PositiveInt | None = None
    output_limit: PositiveInt | None = None
    open_weights: bool | None = None
    prices: Prices | None = None
    source: str
    price_source: str | None = None
    price_review: PriceReview | None = None
    retirement: date | None = None
    replacements: list[str] = Field(default=[])
    notice_source: str | None = None


class Source(Record):
    name: str
    url: str
    checked_at: datetime | None
    stale: bool


class Catalog(Record):
    schema_version: Literal[1] = 1
    sources: list[Source]
    models: list[Offering]
    metadata: dict[str, ModelMetadata] = Field(default={})
    provider_info: dict[str, ProviderInfo] = Field(default={})
