import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    Field,
    HttpUrl,
    NonNegativeInt,
    PositiveInt,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from .base import Record, bounds

Amount = Annotated[Decimal, bounds(0), Field(allow_inf_nan=False)]
_AMOUNT: TypeAdapter[Decimal] = TypeAdapter(Amount)


def parse_amount(value: object, error: str) -> Decimal:
    """Apply the same amount constraints to upstream prices and nested factors."""
    try:
        return _AMOUNT.validate_python(value)
    except ValidationError as exc:
        raise ValueError(error) from exc


class PriceValidity(Record):
    valid_until: datetime | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Exclusive UTC deadline to re-evaluate these prices. An upstream refresh can change them sooner.",
    )


class PricingInfo(PriceValidity):
    pricing_status: Literal["complete", "partial", "unknown", "variable"] = Field(
        default="unknown",
        description="Coverage of the operation's core charges at standard rates. Variable pricing depends on routing or the serving provider’s reported bill.",
    )
    variable_reason: Literal["routing", "provider_reported"] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Why a variable price has no fixed quote. Older snapshots can omit this field.",
    )
    priced_components: list[str] = Field(
        default_factory=list,
        description="Base charges on this offering, excluding alternative routes and comparison sources.",
    )
    missing_components: list[str] = Field(
        default_factory=list,
        description="Core charges without a known applicable rate.",
    )


class Rates(Record):
    """USD per million tokens. Missing values are unknown."""

    input: Amount
    output: Amount
    cache_read: Amount | None = None
    cache_write: Amount | None = None
    reasoning: Amount | None = None


ComparisonField = Literal["input", "output", "cache_read"]


class PriceEvidence(Record):
    """A comparison against a separate source's standard USD text charges."""

    source: str
    input: Amount
    output: Amount
    cache_read: Amount | None = None
    differences: list[ComparisonField]


class ListedPrices(Record):
    """USD per million tokens published for reference. Excluded from fixed estimates."""

    input: Amount
    output: Amount
    cache_read: Amount | None = None
    basis: Literal["energy_cap", "energy_reference"] = Field(
        description="Energy charges are capped at these amounts with energy_cap. They may exceed them with energy_reference."
    )


class ContextRate(Rates):
    above_tokens: PositiveInt


class Prices(Rates):
    tiers: list[ContextRate] = Field(default_factory=list)


class PriceReview(Record):
    reviewed: date
    expires: date
    reason: str


class CacheRates(Record):
    read: Amount | None = None
    write: Amount | dict[str, Amount] | None = None
    storage: Amount | None = None


class CacheCost(CacheRates):
    explicit: CacheRates | None = None


def validate_test(name: str, op: str, operand: object) -> None:
    if name == "utc_hours" and (
        not isinstance(operand, str)
        or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", operand)
    ):
        raise ValueError("Expected UTC time as HH:MM")
    if name == "date" and (
        not isinstance(operand, str)
        or date.fromisoformat(operand).isoformat() != operand
    ):
        raise ValueError("Expected an ISO date")
    if name == "utc_days" and (
        not isinstance(operand, list)
        or any(
            d not in ("mon", "tue", "wed", "thu", "fri", "sat", "sun") for d in operand
        )
    ):
        raise ValueError("Expected UTC weekdays")
    if name in {
        "batch",
        "generate_audio",
        "input_video",
        "voice_control",
        "thinking",
        "speaker_labels",
        "websocket",
        "streaming",
        "multilingual",
        "diarize",
        "keyterm",
        "redact",
        "detect_entities",
    } and (op != "equals" or not isinstance(operand, bool)):
        raise ValueError("Expected a boolean flag")
    if name in {"context", "keyterms_prompt", "input_images"} and (
        type(operand) is not int or operand < 0
    ):
        raise ValueError("Expected a count")


def validate_condition(value: dict[str, object]) -> dict[str, object]:
    """The wire representation is also the condition tree. Never execute expressions."""
    if not value:
        raise ValueError("Empty condition")
    for name, test in value.items():
        if name in ("all", "any"):
            if not isinstance(test, list) or not test:
                raise ValueError("Expected a non-empty condition group")
            for child in test:
                if not isinstance(child, dict) or not child:
                    raise ValueError("Expected condition")
                validate_condition(child)
        elif name == "not":
            if not isinstance(test, dict):
                raise ValueError("Expected condition")
            validate_condition(test)
        else:
            if not isinstance(test, dict) or len(test) != 1:
                raise ValueError("Expected a single comparison")
            op, operand = next(iter(test.items()))
            validate_test(name, op, operand)
            if op == "in":
                if (
                    not isinstance(operand, list)
                    or not operand
                    or not all(isinstance(v, (int, str)) for v in operand)
                ):
                    raise ValueError("Empty selection")
            elif op not in {
                "equals",
                "gt",
                "gte",
                "lt",
                "lte",
                "min_items",
            } or not isinstance(operand, (str, int, Decimal, float)):
                raise ValueError("Invalid comparison")
    return value


Condition = Annotated[dict[str, object], AfterValidator(validate_condition)]
Modality = Literal[
    "document",
    "text",
    "audio",
    "image",
    "video",
    "web_search",
    "maps_search",
    "request",
    "rerank",
    "session",
    "video_session",
    "standby",
    "tool",
]
Direction = Literal["input", "output", "request"]
Unit = Literal[
    "page",
    "megapixel_second",
    "token",
    "character",
    "image",
    "megapixel",
    "tile_512",
    "tile_512_step",
    "step",
    "second",
    "minute",
    "search",
    "request",
    "song",
    "search_unit",
    "grounded_prompt",
    "hour",
    "message",
]


class RateOverride(Record):
    replace_cache: bool = Field(default=False, exclude_if=lambda v: not v)
    replace_reasoning: bool = Field(
        default=False,
        exclude_if=lambda v: not v,
        description="When true, a missing reasoning price clears the previous rate.",
    )
    when: Condition
    price: Amount | None = None
    add: Amount | None = Field(
        default=None,
        description="Surcharge per rate quantity after base price changes.",
    )
    reasoning: Amount | None = None
    cache: CacheCost | None = None


class BaseRate(Record):
    """USD per stated quantity. Modalities may differ between input and output."""

    modality: Modality
    direction: Direction
    unit: Unit = "token"
    quantity: PositiveInt
    price: Amount
    additional_unit_price: Amount | None = Field(
        default=None,
        exclude_if=lambda v: v is None,
        description=(
            "When present, price covers the first output megapixel per request. "
            "Each additional megapixel is billed proportionally at this USD rate."
        ),
    )
    require_match: bool = Field(default=False, exclude_if=lambda v: not v)


def valid_factors(value: dict[str, object]) -> dict[str, object]:
    if not value:
        raise ValueError("Empty factor")
    for child in value.values():
        if isinstance(child, dict):
            valid_factors(child)
        else:
            parse_amount(child, "Invalid multiplier")
    return value


class Multiplier(Record):
    when: Condition
    factor: Amount | Annotated[dict[str, object], AfterValidator(valid_factors)]

    @classmethod
    def text(cls, *, when: Condition, factor: Decimal) -> Self:
        factors: dict[str, object] = {"text": factor}
        return cls(when=when, factor=factors)


class Rate(BaseRate):
    """Base rate with cache costs and ordered conditional changes."""

    reasoning: Amount | None = None
    cache: CacheCost | None = None
    overrides: list[RateOverride] = Field(default_factory=list)
    included_daily: NonNegativeInt | None = None
    included_monthly: NonNegativeInt | None = None
    minimum: Amount | None = None
    source: str | None = None
    multipliers: list[Multiplier] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )


def validate_tiles(rates: list[Rate]) -> None:
    tiles = [r for r in rates if r.unit in {"tile_512", "step", "tile_512_step"}]
    if not tiles:
        return
    if any(r.modality != "image" or r.quantity != 1 for r in tiles):
        raise ValueError("Expected a price for one image tile or step")
    charges = {(r.direction, r.unit) for r in tiles}
    if charges not in (
        {("output", "tile_512"), ("output", "step")},
        {("output", "tile_512_step")},
        {("output", "tile_512_step"), ("input", "tile_512_step")},
    ):
        raise ValueError("Incomplete or mixed image tile rates")


class Tariff(Record):
    """One provider's published charges before any workload-specific adjustments."""

    currency: Literal["USD"] = "USD"
    rates: list[Rate] = Field(min_length=1)
    multipliers: list[Multiplier] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    effective_from: date | None = None
    effective_until: date | None = None

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len({(r.modality, r.direction, r.unit) for r in self.rates}) != len(
            self.rates
        ):
            raise ValueError("Duplicate charge")
        validate_tiles(self.rates)
        for rate in self.rates:
            if rate.additional_unit_price is not None and (
                (rate.modality, rate.direction, rate.unit)
                != ("image", "output", "megapixel")
                or rate.quantity != 1
                or rate.minimum != 1
                or rate.require_match
                or rate.overrides
                or rate.multipliers
                or self.multipliers
                or rate.included_daily is not None
                or rate.included_monthly is not None
                or rate.cache is not None
                or rate.reasoning is not None
            ):
                raise ValueError("Unsupported additional unit price")
        if (
            self.effective_from
            and self.effective_until
            and self.effective_from >= self.effective_until
        ):
            raise ValueError("Invalid tariff interval")
        return self


class Correction(Record):
    provider: str
    upstream_id: str
    reviewed: date
    expires: date
    source: HttpUrl
    reason: str
    mode: Literal["fill_missing", "replace"]
    tariff: Tariff

    @model_validator(mode="after")
    def valid(self) -> Self:
        if any(r.source is not None for r in self.tariff.rates):
            raise ValueError("A correction has one reviewed source")
        if (
            self.expires <= self.reviewed
            or self.source.scheme != "https"
            or self.source.username
            or self.source.password
        ):
            raise ValueError("Use a valid review interval and public HTTPS source")
        return self
