"""Bedrock Runtime token meters for supported models and inference profiles."""

from collections.abc import Iterator
from decimal import Decimal

from ..schemas.catalog import Offering, Route
from ..schemas.pricing import CacheCost, Rate, Tariff
from .aws import RegionalOffer, on_demand
from .bedrock_profiles import INPUT, OUTPUT, READ, WRITE, profiles
from .documents.tables import pair, tier, variant
from .listings import listing


def charges(amounts: dict[str, Decimal]) -> tuple[Decimal, Decimal, CacheCost | None]:
    if not {INPUT, OUTPUT} <= amounts.keys():
        raise ValueError("Incomplete Bedrock Runtime token prices")
    cache = None
    if READ in amounts or WRITE in amounts:
        cache = CacheCost(
            read=amounts.get(READ),
            write={"5m": amounts[WRITE]} if WRITE in amounts else None,
        )
    return amounts[INPUT], amounts[OUTPUT], cache


def token_rates(prices: dict[str, dict[str, Decimal]], reasoning: bool) -> list[Rate]:
    if "standard" not in prices:
        raise ValueError("Missing Bedrock Runtime standard prices")
    result = pair(*charges(prices["standard"]), reasoning=reasoning)
    for service, amounts in prices.items():
        if service != "standard":
            variant(result, tier(service), *charges(amounts), reasoning=reasoning)
    return result


def routes(
    region: str, url: str, data: RegionalOffer, found: dict[str, str]
) -> Iterator[Offering]:
    for profile in profiles(region):
        prices: dict[str, dict[str, Decimal]] = {}
        dates = []
        skus = {}
        for service, field, usage in profile.meters():
            sku = found.get(usage)
            if not sku:
                continue
            price, effective = on_demand(data, sku, {"1K tokens": 1000, "1M tokens": 1})
            prices.setdefault(service, {})[field] = price
            skus[f"{service}/{field}"] = sku
            dates.append(effective)
        if not prices:
            continue
        rates = token_rates(prices, reasoning=profile.stem == "Nova2.0Lite")
        route = Route(
            id=f"bedrock-runtime/{region}",
            region=region,
            skus=skus,
            source=url,
            tariff=Tariff(rates=rates, effective_from=max(dates)),
        )
        yield listing(
            "amazon-bedrock",
            "Amazon Bedrock",
            url,
            profile.model_id,
            [],
            routes=[route],
        )
