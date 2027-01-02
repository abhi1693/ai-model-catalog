"""Compare the common standard token fields without inventing missing prices."""

from typing import Literal

from ..schemas.catalog import Offering
from ..schemas.pricing import PriceEvidence, Rates


def compare(prices: Rates, other: Rates | PriceEvidence, url: str) -> PriceEvidence:
    differences: list[Literal["input", "output", "cache_read"]] = []
    if prices.input != other.input:
        differences.append("input")
    if prices.output != other.output:
        differences.append("output")
    if (
        prices.cache_read is not None
        and other.cache_read is not None
        and prices.cache_read != other.cache_read
    ):
        differences.append("cache_read")
    return PriceEvidence(
        input=other.input,
        output=other.output,
        cache_read=other.cache_read,
        source=url,
        differences=differences,
    )


def richer(direct: Offering, extra: Offering) -> bool:
    """A bare document pair can corroborate a complete directory tariff."""
    if not direct.prices or not extra.prices or not extra.tariff or not direct.tariff:
        return False
    if direct.tariff.multipliers or any(
        r.modality != "text"
        or r.overrides
        or r.reasoning is not None
        or r.cache
        and (r.cache.write is not None or r.cache.storage is not None)
        for r in direct.tariff.rates
    ):
        return False
    if direct.prices.cache_read is not None and extra.prices.cache_read is None:
        return False
    if compare(direct.prices, extra.prices, extra.source).differences:
        return False
    return (
        bool(extra.tariff.multipliers)
        or (direct.prices.cache_read is None and extra.prices.cache_read is not None)
        or any(
            r.modality == "text"
            and (r.overrides or r.cache and r.cache.write is not None)
            for r in extra.tariff.rates
        )
    )
