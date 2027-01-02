"""Apply matched Azure OpenAI retail meters to known Azure API listings."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from urllib.parse import quote

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Condition, Rate, RateOverride
from .azure_meters import Band, identify, price
from .documents.tables import tier, variant
from .feeds import ProviderFeed
from .listings import MILLION, listing, tokens
from .references import document, rows, text

# A fixed query for the reviewed product families. Include Data Zone
# meters from one billing region in each zone. Keep Global rates separate.
FILTER = (
    "((productName eq 'Azure OpenAI' and (contains(skuName,'4.1') or "
    "contains(skuName,'text-embedding-3-'))) or productName eq 'Azure OpenAI GPT5' "
    "or productName eq 'Azure OpenAI Embedding') and (armRegionName eq 'eastus2' "
    "or ((armRegionName eq 'swedencentral' or armRegionName eq 'australiaeast') "
    "and (contains(skuName,' D') or contains(skuName,'dzone'))))"
)
URL = (
    "https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&$filter="
    + quote(FILTER, safe="()")
)
LONG_CONTEXT = {"gpt-5.4", "gpt-5.4-pro"}
type Charges = dict[str, Decimal]


def condition(band: Band) -> Condition:
    when = tier(band.tier)
    if band.region != "global":
        when["region"] = {"equals": band.region}
    if band.long:
        when["context"] = {"gt": 272000}
    return when


def cache(key: str, band: Band, amounts: Charges) -> CacheCost | None:
    # No cached input meter exists for these combinations. Don't carry
    # Standard cache prices into a batch that only has input and output.
    uncached = key in {"gpt-5-pro", "gpt-5.4-pro"} or (
        key.startswith("gpt-4.1") and band.tier == "batch"
    )
    if uncached:
        if "cache" in amounts:
            raise ValueError("Unexpected Azure cache price")
        return None
    if "cache" not in amounts:
        raise ValueError(f"Missing Azure cache read price for {key} {band}")
    return CacheCost(read=amounts["cache"])


def rates(key: str, table: dict[Band, Charges]) -> list[Rate]:
    if Band() not in table:
        raise ValueError(f"Missing Azure Global prices for {key}")
    base = table[Band()]
    variants = sorted(table, key=lambda b: (b.size, b.region, b.tier, b.long))
    if key.startswith("text-embedding-"):
        return [
            Rate(
                modality="text",
                direction="input",
                quantity=MILLION,
                price=base["input"],
                overrides=[
                    RateOverride(when=condition(b), price=table[b]["input"])
                    for b in variants
                    if b != Band()
                ],
            )
        ]
    for band, amounts in table.items():
        if not {"input", "output"} <= amounts.keys():
            raise ValueError(f"Missing Azure input or output price for {key} {band}")
        if (
            key in LONG_CONTEXT
            and band.tier != "priority"
            and Band(band.region, band.tier, not band.long) not in table
        ):
            raise ValueError(f"Incomplete Azure context prices for {key} {band}")
    result = tokens(base["input"], base["output"], cache(key, Band(), base))
    for band in variants:
        if band == Band():
            continue
        amounts = table[band]
        variant(
            result,
            condition(band),
            amounts["input"],
            amounts["output"],
            cache(key, band, amounts),
        )
    return result


@dataclass
class Meters:
    start: date = date.min
    table: dict[Band, Charges] = field(default_factory=dict)

    def add(self, band: Band, field_name: str, amount: Decimal, start: date) -> None:
        charges = self.table.setdefault(band, {})
        if field_name in charges:
            raise ValueError("Duplicate Azure price")
        charges[field_name] = amount
        self.start = max(self.start, start)

    def model(self, key: str) -> Offering:
        embed = key.startswith("text-embedding-")
        item = listing(
            "azure",
            "Azure",
            URL,
            key,
            rates(key, self.table),
            kind="embedding" if embed else "chat",
            inputs=["text"],
            outputs=["embedding" if embed else "text"],
        )
        assert item.tariff
        item.tariff.effective_from = self.start
        return item


def parse(body: bytes) -> list[Offering]:
    page = document(body)
    items = rows(page["Items"])
    if (
        page["BillingCurrency"] != "USD"
        or page["CustomerEntityType"] != "Retail"
        or page["NextPageLink"]
        or page["Count"] != len(items)
    ):
        raise ValueError("Expected a complete Azure USD retail page")
    selected: dict[str, Meters] = {}
    for row in items:
        product = text(row["productName"])
        sku = text(row["skuName"])
        if meter := identify(product, sku.lower(), text(row["armRegionName"])):
            key, band, charge = meter
            selected.setdefault(key, Meters()).add(
                band, charge, *price(row, product, sku)
            )
    return [selected[key].model(key) for key in sorted(selected)]


feed = ProviderFeed(
    "azure",
    "Azure OpenAI retail prices",
    URL,
    parse,
    pricing_only=True,
    allow_directory_prices=False,
    requires_listing=True,
)
