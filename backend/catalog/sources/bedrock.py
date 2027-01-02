"""Regional Bedrock On-Demand rates for separate Mantle and Runtime routes."""

from functools import partial

from ..schemas.catalog import Offering, Route
from ..schemas.pricing import CacheCost, Rate, Tariff
from . import bedrock_runtime
from .aws import RegionalOffer, on_demand
from .documents.tables import tier, variant
from .feeds import ProviderFeed, json_models
from .listings import listing, tokens

BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/current/"
REGIONS = (
    "us-east-1",
    "us-west-2",
    "eu-west-1",
    "eu-central-1",
    "ap-south-1",
    "ap-southeast-1",
)
TIERS = ("standard", "flex", "priority", "batch")
INPUT = "input-tokens"
OUTPUT = "output-tokens"
READ = "cache-read-tokens"
WRITE = "cache-write-tokens-30m"


def parse(region: str, data: RegionalOffer) -> list[Offering]:
    if data["offerCode"] != "AmazonBedrock":
        raise ValueError("Wrong AWS offer")
    prices: dict[str, dict[str, dict[str, str]]] = {}
    for sku, product in data["products"].items():
        attrs = product["attributes"]
        usage = attrs["usagetype"]
        name = attrs.get("service_tier")
        if "-mantle-" not in usage or not name or name not in TIERS:
            continue
        if (
            attrs["regionCode"] != region
            or attrs["servicecode"] != "AmazonBedrock"
            or product["sku"] != sku
        ):
            raise ValueError("Mismatched AWS region or SKU")
        model, field = usage.split("-", 1)[1].split("-mantle-")
        if not field.endswith("-" + name):
            raise ValueError("Mismatched AWS service tier")
        charge = field.removesuffix("-" + name)
        if charge not in (INPUT, OUTPUT, READ, WRITE):
            continue
        units = prices.setdefault(model, {}).setdefault(name, {})
        if charge in units:
            raise ValueError("Duplicate AWS charge")
        units[charge] = sku
    result: list[Offering] = []
    url = BASE + region + "/index.json"
    for key, by_tier in prices.items():
        rates: list[Rate] = []
        skus = {}
        dates = []
        for name in TIERS:
            charges = by_tier.get(name, {})
            if not {INPUT, OUTPUT} <= charges.keys():
                if name == "standard":
                    break
                continue
            amounts = {}
            for charge, sku in charges.items():
                amounts[charge], effective = on_demand(
                    data, sku, {"1K tokens": 1000, "1M tokens": 1}
                )
                skus[f"{name}/{charge}"] = sku
                dates.append(effective)
            cache = CacheCost(
                read=amounts.get(READ),
                write={"30m": amounts[WRITE]} if WRITE in amounts else None,
            )
            if name == "standard":
                rates = tokens(amounts[INPUT], amounts[OUTPUT], cache)
            else:
                variant(rates, tier(name), amounts[INPUT], amounts[OUTPUT], cache)
        if rates:
            route = Route(
                id="bedrock-mantle/" + region,
                region=region,
                skus=skus,
                source=url,
                tariff=Tariff(rates=rates, effective_from=max(dates)),
            )
            result.append(
                listing(
                    "amazon-bedrock", "Amazon Bedrock", url, key, [], routes=[route]
                )
            )
    # One identity can be available on both endpoints in the same region.
    by_id = {offering.upstream_id: offering for offering in result}
    for offering in bedrock_runtime.routes(region, url, data):
        existing = by_id.get(offering.upstream_id)
        if existing is None:
            by_id[offering.upstream_id] = offering
        else:
            existing.routes.extend(offering.routes)
    return list(by_id.values())


feeds = tuple(
    ProviderFeed(
        "amazon-bedrock",
        "Bedrock " + region,
        BASE + region + "/index.json",
        json_models(partial(parse, region)),
        pricing_only=True,
        revision=4,
    )
    for region in REGIONS
)
