from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, Field, PositiveInt, PrivateAttr

from .base import Record, bounds
from .pricing import (
    BaseRate,
    Condition,
    ListedPrices,
    PriceEvidence,
    PriceReview,
    Prices,
    PricingInfo,
    Rate,
    Rates,
    Tariff,
)

Access = Literal["api", "oauth_plan"]
SourceOrigin = Literal["official", "third_party"]
Status = Literal["active", "preview", "deprecated", "retired", "missing"]


def singular(value: str) -> str:
    return {"embeddings": "embedding", "decisions": "decision"}.get(value, value)


def modalities(values: list[str]) -> list[str]:
    return list(dict.fromkeys(map(singular, values)))


Modalities = Annotated[list[str], AfterValidator(modalities)]
ModelType = Annotated[str, AfterValidator(singular)]


class Protocol(Record):
    base_url: str
    path: str | None = None
    sdk: dict[str, str]
    capabilities: dict[str, object] = Field(default_factory=dict)
    compatibility: dict[str, object] = Field(default_factory=dict)


class Details(Record):
    description: str
    knowledge: str | None = None
    release_date: str | None = None
    last_updated: str | None = None
    phase: str | None = None
    input_formats: list[str]
    output_formats: list[str]
    request_bytes: PositiveInt | None = None
    file_limits: dict[str, dict[str, int]] = Field(default_factory=dict)
    reasoning: dict[str, object] = Field(default_factory=dict)
    cache: bool | dict[str, object] | None = None
    service_tiers: list[str] = Field(default_factory=list)
    recommended_api: str
    protocols: dict[str, Protocol]
    modes: dict[str, dict[str, object]] = Field(default_factory=dict)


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

    @property
    def source_url(self) -> str | None:
        return self._source_url

    @source_url.setter
    def source_url(self, url: str | None) -> None:
        self._source_url = url

    id: str
    name: str
    description: str | None = None
    family: str | None = None
    type: ModelType | None = None
    knowledge: str | None = None
    release_date: str | None = None
    last_updated: str | None = None
    open_weights: bool | None = None
    license: str | None = None
    weights: list[Reference] = Field(default_factory=list)
    links: list[Reference] = Field(default_factory=list)
    benchmarks: list[Benchmark] = Field(default_factory=list)
    modalities: dict[str, Modalities] = Field(default_factory=dict)
    limit: dict[str, int] = Field(default_factory=dict)
    attachment: bool | None = None
    reasoning: bool | None = None
    tool_call: bool | None = None
    temperature: bool | None = None


IconKey = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]


class ProviderInfo(Record):
    icon_key: IconKey | None = Field(
        default=None,
        exclude_if=lambda key: key is None,
        description="Optional local artwork key. Defaults to the provider ID.",
    )
    id: str
    name: str
    doc: str | None = None
    env: list[str] = Field(default_factory=list)
    source_id: str | None = None


class Route(Record):
    region: str | None = Field(default=None, exclude_if=lambda x: x is None)
    skus: dict[str, str] = Field(default_factory=dict, exclude_if=lambda x: not x)
    id: str
    source: str
    context: PositiveInt | None = None
    output_limit: PositiveInt | None = None
    tariff: Tariff | None = None


class NoticeEvidence(Record):
    notice_retained: bool = Field(
        default=False,
        exclude_if=lambda value: not value,
        description="The last official notice is absent or incomplete in the latest source.",
    )
    notice_last_seen: datetime | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Last verified time of a retained notice, when known.",
    )


class Offering(NoticeEvidence, PricingInfo):
    price_last_seen: AwareDatetime | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Last verified time for retained prices absent from the latest provider listing. These prices are stale.",
    )
    listed_prices: ListedPrices | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    comparison_basis: Rates | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Standard text rates used for source comparisons when live prices follow a schedule.",
    )
    comparisons: list[PriceEvidence] = Field(
        default_factory=list, exclude_if=lambda rows: not rows
    )
    summary: str | None = Field(default=None, exclude_if=lambda x: x is None)
    routes: list[Route] = Field(default_factory=list, exclude_if=lambda rows: not rows)
    discount: Annotated[Decimal, bounds(0, 1)] | None = Field(
        default=None, exclude_if=lambda x: x is None
    )
    cache_block_tokens: PositiveInt | None = Field(
        default=None, exclude_if=lambda x: x is None
    )
    provider: str
    provider_name: str
    provider_icon_key: IconKey | None = Field(
        default=None, exclude_if=lambda key: key is None
    )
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
        description="Lightweight non-text-table rates for browse results. Full rules are in tariff.rates.",
    )
    canonical_id: str | None = None
    name: str
    status: Status
    inputs: Modalities = Field(default_factory=list)
    outputs: Modalities = Field(default_factory=list)
    capabilities: dict[str, bool] = Field(default_factory=dict)
    parameters: dict[str, bool] = Field(default_factory=dict)
    reasoning_efforts: list[str] = Field(default_factory=list)
    context: PositiveInt | None = None
    output_limit: PositiveInt | None = None
    open_weights: bool | None = None
    tariff: Tariff | None = None
    current_rates: list[Rate] | None = Field(
        default=None, exclude_if=lambda x: x is None
    )
    applied_rules: list[Condition] = Field(
        default_factory=list, exclude_if=lambda x: not x
    )
    prices: Prices | None = None
    source: str
    price_source: str | None = None
    price_review: PriceReview | None = None
    retirement: date | None = None
    replacements: list[str] = Field(default_factory=list)
    notice_source: str | None = None


class Source(Record):
    origin: SourceOrigin | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Publisher of this feed. Official means the named provider's own feed. Omitted for unclassified URLs. Check stale and checked_at separately.",
    )
    provider: str | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Provider ID for which this feed is official, including a gateway's own routes.",
    )
    published_on: date | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Upstream publication date when the source declares one.",
    )
    name: str
    url: str
    checked_at: datetime | None
    stale: bool


class ReplacementInfo(NoticeEvidence):
    provider: str
    upstream_id: str
    status: Status
    retirement: date | None
    replacements: list[str]
    notice_source: str | None
    sources: list[Source]


ProviderChecks = dict[str, tuple[datetime | None, bool]]


class Catalog(Record):
    # Partial updates to a shared source carry per-provider times and staleness
    # internally. The public source has one conservative verification time.
    _checks: dict[str, ProviderChecks] = PrivateAttr(default_factory=dict)

    @property
    def provider_checks(self) -> dict[str, ProviderChecks]:
        return self._checks

    # Searchable by exact ID through /replacements, never included in listing exports.
    removed_notices: dict[tuple[str, str], ReplacementInfo] = Field(
        default_factory=dict, exclude=True, repr=False
    )
    schema_version: Literal[1] = 1
    sources: list[Source]
    models: list[Offering]
    metadata: dict[str, ModelMetadata] = Field(default_factory=dict)
    provider_info: dict[str, ProviderInfo] = Field(default_factory=dict)
