"""In-region Amazon Bedrock Mantle On-Demand SKUs, scoped to exact catalog IDs.

A product's display label is never an identifier. Regional usage types encode
the Mantle model ID and charge. Ignore global routing, custom models, runtime
and provisioned throughput rather than transferring their rates to this API.
"""

from datetime import date, datetime
from decimal import Decimal
from functools import partial
from typing import Any

from ..schemas.catalog import Offering, Route
from ..schemas.pricing import CacheCost, Tariff
from .documents.tables import tier, variant
from .feeds import ProviderFeed, json_models
from .listings import decimal, listing, tokens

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


def price(data: dict[str, Any], sku: str) -> tuple[Decimal, date]:
    (term,) = data["terms"]["OnDemand"][sku].values()
    (dimension,) = term["priceDimensions"].values()
    if (
        term["sku"] != sku
        or dimension["unit"] not in {"1K tokens", "1M tokens"}
        or dimension["beginRange"] != "0"
        or dimension["endRange"] != "Inf"
        or dimension.get("appliesTo")
    ):
        raise ValueError("Ambiguous Bedrock price dimension")
    return decimal(dimension["pricePerUnit"]["USD"]) * (
        1000 if dimension["unit"] == "1K tokens" else 1
    ), datetime.fromisoformat(term["effectiveDate"]).date()


def parse(region: str, data: dict[str, Any]) -> list[Offering]:
    if data["offerCode"] != "AmazonBedrock":
        raise ValueError("Wrong AWS offer")
    prices: dict[str, dict[str, dict[str, str]]] = {}
    for sku, product in data["products"].items():
        attrs = product["attributes"]
        usage = attrs["usagetype"]
        name = attrs.get("service_tier")
        if "-mantle-" not in usage or name not in TIERS:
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
    result = []
    url = BASE + region + "/index.json"
    for key, by_tier in prices.items():
        rates = []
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
                amounts[charge], effective = price(data, sku)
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
    return result


feeds = tuple(
    ProviderFeed(
        "amazon-bedrock",
        "Bedrock " + region,
        BASE + region + "/index.json",
        json_models(partial(parse, region)),
        pricing_only=True,
    )
    for region in REGIONS
)
