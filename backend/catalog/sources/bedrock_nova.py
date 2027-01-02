"""Bedrock Runtime token meters for supported Nova inference profiles."""

from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from ..schemas.catalog import Offering, Route
from ..schemas.pricing import CacheCost, Rate, Tariff
from .aws import RegionalOffer, on_demand
from .documents.tables import pair, tier, variant
from .listings import listing

GEO = {
    "us-east-1": "us",
    "us-west-2": "us",
    "eu-central-1": "eu",
    "eu-west-1": "eu",
    "ap-south-1": "apac",
    "ap-southeast-1": "apac",
}
PRO = "amazon.nova-pro-v1:0"
LITE = "amazon.nova-lite-v1:0"
MICRO = "amazon.nova-micro-v1:0"
LITE2 = "amazon.nova-2-lite-v1:0"
INPUT = "input-tokens"
OUTPUT = "output-tokens"
READ = "cache-read-input-token-count"
WRITE = "cache-write-input-token-count"


@dataclass(frozen=True)
class Profile:
    model_id: str
    stem: str
    services: tuple[str, ...]

    def meters(self) -> Iterator[tuple[str, str, str]]:
        # Batch follows the global suffix. Flex and Priority precede it.
        scope = "-cross-region-global" if self.model_id.startswith("global.") else ""
        for service in self.services:
            mode = "" if service == "standard" else "-" + service
            suffix = scope + mode if service == "batch" else mode + scope
            fields = (
                (INPUT, OUTPUT)
                if service in ("batch", "latency-optimized")
                else (INPUT, OUTPUT, READ, WRITE)
            )
            for field in fields:
                yield service, field, f"{self.stem}-{field}{suffix}"


def profiles(region: str) -> Iterator[Profile]:
    # The AWS model cards identify the profile IDs and their source regions.
    # Geographic inference uses the calling region's ordinary on-demand meters.
    geo = GEO[region]
    standard = ("standard", "batch")
    tiers = (*standard, "flex", "priority")
    if region == "us-east-1":
        yield Profile(MICRO, "NovaMicro", standard)
        yield Profile(LITE, "NovaLite", standard)
        yield Profile(PRO, "NovaPro", tiers)
    elif region == "us-west-2":
        yield Profile(LITE, "NovaLite", ("standard",))
    yield Profile(f"{geo}.{LITE}", "NovaLite", standard)
    pro = (*tiers, "latency-optimized") if geo == "us" else tiers
    yield Profile(f"{geo}.{PRO}", "NovaPro", pro)
    if geo in ("us", "eu"):
        yield Profile(f"{geo}.{MICRO}", "NovaMicro", standard)
        yield Profile(f"{geo}.{LITE2}", "Nova2.0Lite", tiers)
    yield Profile(f"global.{LITE2}", "Nova2.0Lite", tiers)


def charges(amounts: dict[str, Decimal]) -> tuple[Decimal, Decimal, CacheCost | None]:
    if not {INPUT, OUTPUT} <= amounts.keys():
        raise ValueError("Incomplete Nova token prices")
    cache = None
    if READ in amounts or WRITE in amounts:
        cache = CacheCost(
            read=amounts.get(READ),
            write={"5m": amounts[WRITE]} if WRITE in amounts else None,
        )
    return amounts[INPUT], amounts[OUTPUT], cache


def token_rates(prices: dict[str, dict[str, Decimal]], reasoning: bool) -> list[Rate]:
    if "standard" not in prices:
        raise ValueError("Missing Nova standard prices")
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
