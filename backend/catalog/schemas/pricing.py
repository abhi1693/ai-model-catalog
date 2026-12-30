from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, HttpUrl, PositiveInt, model_validator

from .base import Record

Amount = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class Rates(Record):
    """USD per million tokens. Missing values are unknown."""

    input: Amount
    output: Amount
    cache_read: Amount | None = None
    cache_write: Amount | None = None
    reasoning: Amount | None = None
    input_audio: Amount | None = None
    output_audio: Amount | None = None


class ContextRate(Rates):
    above_tokens: PositiveInt


class Prices(Rates):
    tiers: list[ContextRate] = Field(default=[])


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


class RateOverride(Record):
    when: dict[str, object]
    price: Amount | None = None
    reasoning: Amount | None = None
    cache: CacheCost | None = None


class BaseRate(Record):
    """USD per stated quantity. Modalities may differ between input and output."""

    modality: Literal["text", "audio", "image", "video", "web_search"]
    direction: Literal["input", "output", "request"]
    unit: Literal[
        "token", "character", "image", "megapixel", "second", "minute", "search"
    ] = "token"
    quantity: PositiveInt
    price: Amount


class Rate(BaseRate):
    """Base rate with cache costs and ordered conditional changes."""

    reasoning: Amount | None = None
    cache: CacheCost | None = None
    overrides: list[RateOverride] = Field(default=[])


class Multiplier(Record):
    when: dict[str, object]
    factor: Amount | dict[str, object]


class Correction(Record):
    provider: str
    upstream_id: str
    reviewed: date
    expires: date
    source: HttpUrl
    reason: str
    mode: Literal["fill_missing", "replace"]
    prices: Prices

    @model_validator(mode="after")
    def valid(self) -> Self:
        if (
            self.expires <= self.reviewed
            or self.source.scheme != "https"
            or self.source.username
            or self.source.password
        ):
            raise ValueError("Use a valid review interval and public HTTPS source")
        return self
