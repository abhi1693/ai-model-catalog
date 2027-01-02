"""Azure OpenAI consumption meters for Global, Data Zone and Regional deployments."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from .listings import decimal
from .references import Object, text

BASE = "Azure OpenAI"
FIVE = "Azure OpenAI GPT5"
EMBED = "Azure OpenAI Embedding"
PRODUCTS = {BASE: "DZH318Z0HHG7", FIVE: "DZH318Z0T9WD", EMBED: "DZH318XZPC51"}
# Billing SKU stems and model IDs are separate namespaces. In particular,
# Azure uses different stems for priority and standard on the same model.
MODELS = {
    BASE: {
        "gpt 4.1": "gpt-4.1",
        "gpt 4.1 mini": "gpt-4.1-mini",
        "gpt 4.1 nano": "gpt-4.1-nano",
    },
    FIVE: {
        "gpt 5": "gpt-5",
        "5": "gpt-5",
        "gpt 5 mini": "gpt-5-mini",
        "5 mini": "gpt-5-mini",
        "gpt 5 nano": "gpt-5-nano",
        "gpt 5 pro": "gpt-5-pro",
        "gpt-5-codex": "gpt-5-codex",
        "gpt 5.1": "gpt-5.1",
        "5.1": "gpt-5.1",
        "5.1 codex": "gpt-5.1-codex",
        "5.1 codex mini": "gpt-5.1-codex-mini",
        "5.1 codex max": "gpt-5.1-codex-max",
        "gpt 5.2": "gpt-5.2",
        "5.2": "gpt-5.2",
        "5.2 codex": "gpt-5.2-codex",
        "5.3 codex": "gpt-5.3-codex",
        "5.4": "gpt-5.4",
        "5.4 pro": "gpt-5.4-pro",
        "5.4 mini": "gpt-5.4-mini",
        "5.4 nano": "gpt-5.4-nano",
    },
}
BILLING_ZONES = {"eastus2": "us", "swedencentral": "eu", "australiaeast": "apac"}
ZONES = {
    "gl": "global",
    "glbl": "global",
    "data zone": "zone",
    "dzone": "zone",
    "dz": "zone",
    "regnl": "eastus2",
}
CHARGES = {
    "inpt": "input",
    "inp": "input",
    "outp": "output",
    "out": "output",
    "outpt": "output",
    "opt": "output",
    "cached inp": "cache",
    "cd inp": "cache",
    "cchd inpt": "cache",
    "inpt cchd": "cache",
    "ccchd-inp": "cache",
}
TEXT = re.compile(
    r"(.+?)( longco)?( batch| pp)?[ -]"
    r"(cached inp|cd inp|cchd inpt|inpt cchd|ccchd-inp|inpt|inp|outp|out|outpt|opt)"
    r"[ -](gl|glbl|data zone|dzone|dz|regnl)"
)


@dataclass(frozen=True)
class Band:
    region: str = "global"
    tier: str = "standard"
    long: bool = False

    @property
    def size(self) -> int:
        return (
            int(self.region != "global") + int(self.tier != "standard") + int(self.long)
        )


def region(scope: str, arm: str) -> str:
    if scope == "zone" and arm in BILLING_ZONES:
        return BILLING_ZONES[arm]
    if arm != "eastus2":
        raise ValueError("Unexpected Azure billing region")
    return scope


def identify(product: str, sku: str, arm: str) -> tuple[str, Band, str] | None:
    if product == BASE and (
        embed := re.fullmatch(
            r"(text-embedding-3-(?:small|large))-(glbl|regional)", sku
        )
    ):
        return (
            embed[1],
            Band(region("global" if embed[2] == "glbl" else "eastus2", arm)),
            "input",
        )
    if product == EMBED and (
        zone := re.fullmatch(r"text embedding 3 (small|large) dz", sku)
    ):
        return "text-embedding-3-" + zone[1], Band(region("zone", arm)), "input"
    if not (match := TEXT.fullmatch(sku)):
        return None
    name, long, tier, charge, scope = match.groups()
    key = MODELS.get(product, {}).get(name)
    if not key:
        return None
    service = {None: "standard", " batch": "batch", " pp": "priority"}[tier]
    area = region(ZONES[scope], arm)
    # Microsoft only supports Priority on Global and US Data Zone deployments.
    if service == "priority" and area not in {"global", "us"}:
        return None
    return key, Band(area, service, bool(long)), CHARGES[charge]


def price(row: Object, product: str, sku: str) -> tuple[Decimal, date]:
    unit = row["unitOfMeasure"]
    pid = PRODUCTS[product]
    if (
        row["serviceName"] != "Foundry Models"
        or row["productId"] != pid
        or not text(row["skuId"]).startswith(pid + "/")
        or row["type"] != "Consumption"
        or row["tierMinimumUnits"] != 0
        or row["currencyCode"] != "USD"
        or row["unitPrice"] != row["retailPrice"]
        or unit not in {"1K", "1M"}
        or row["meterName"] != sku + (" Tokens" if unit == "1K" else " 1M Tokens")
    ):
        raise ValueError("Invalid Azure OpenAI consumption meter")
    start = datetime.fromisoformat(text(row["effectiveStartDate"]))
    return decimal(row["retailPrice"]) * (1000 if unit == "1K" else 1), start.date()
