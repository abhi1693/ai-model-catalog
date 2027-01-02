"""NanoGPT's public, pay-as-you-go text prices. Preserve the exact route ID."""

from collections.abc import Mapping
from decimal import Decimal, localcontext
from typing import NotRequired, TypedDict

from ..schemas.catalog import Offering
from ..schemas.changes import ChangeState
from ..schemas.pricing import CacheCost, PriceEvidence, Rate, RateOverride
from ..services.evidence import compare
from ..services.tariffs import token_prices
from .documents.tables import variant
from .feeds import ModelList, ProviderFeed, json_models
from .listings import MILLION, decimal, listing, tokens
from .nanogpt_schedule import discount, peak_rules
from .references import Object, record, rows

URL = "https://api.nano-gpt.com/api/v1/models?detailed=true"


class Model(TypedDict):
    id: str
    name: str
    pricing: Mapping[str, object]
    effective_pricing: NotRequired[Object]
    pricing_adjustments: NotRequired[list[Object]]


def amount(value: object, scale: int = 1) -> Decimal:
    # The API serializes binary float tails, e.g. 0.15800000000000003 for $0.158.
    with localcontext(prec=15):
        price = decimal(value) * scale
        integer = price.to_integral_value()
        return integer if price == integer else price.normalize()


def per_thousand(value: object) -> Decimal:
    """Convert cache and tier prices to the catalog's USD per million tokens."""
    return amount(value, 1000)


def cache_cost(pricing: Mapping[str, object], suffix: str = "") -> CacheCost | None:
    read = pricing.get("cacheReadInputPer1kTokens" + suffix)
    write = pricing.get("cacheWriteInputPer1kTokens" + suffix)
    hour = pricing.get("cacheWriteInputPer1kTokens1h" + suffix)
    if read is None and write is None and hour is None:
        return None
    writes: Decimal | dict[str, Decimal] | None = None
    if hour is not None:
        writes = {"1h": per_thousand(hour)}
        if write is not None:
            writes["5m"] = per_thousand(write)
    elif write is not None:
        writes = per_thousand(write)
    return CacheCost(
        read=per_thousand(read) if read is not None else None, write=writes
    )


def text_rates(pricing: Mapping[str, object]) -> list[Rate]:
    rates = tokens(
        amount(pricing["prompt"]), amount(pricing["completion"]), cache_cost(pricing)
    )
    previous = 0
    # "Above200k" is a field name. The supplied token boundary varies by ID.
    for key, suffix in (
        ("firstContextThresholdTokens", "AboveFirstThreshold"),
        ("highContextThresholdTokens", "Above200k"),
    ):
        if key not in pricing and not any(k.endswith(suffix) for k in pricing):
            continue
        boundary = pricing.get(key)
        if type(boundary) is not int or boundary <= previous:
            raise ValueError("Expected increasing NanoGPT context thresholds")
        variant(
            rates,
            {"context": {"gt": boundary}},
            per_thousand(pricing.get("inputPer1kTokens" + suffix)),
            per_thousand(pricing.get("outputPer1kTokens" + suffix)),
            cache_cost(pricing, suffix),
        )
        previous = boundary
    return rates


def charges(pricing: Mapping[str, object]) -> list[Rate]:
    note = pricing.get("note")
    if note == "per_request":
        return [
            Rate(
                modality="request",
                direction="request",
                unit="request",
                quantity=1,
                price=amount(pricing["request"]),
            )
        ]
    if note in ("capped_input", "varies_by_modality"):
        # These are not flat token pairs. Do not quote the uncapped price.
        return []
    if note is not None:
        raise ValueError("Unexpected NanoGPT price scheme")
    rates = text_rates(pricing)
    if "audio_input" in pricing:
        rates.append(
            Rate(
                modality="audio",
                direction="input",
                quantity=MILLION,
                price=amount(pricing["audio_input"]),
            )
        )
    if "image_output" in pricing:
        rates.append(
            Rate(
                modality="image",
                direction="output",
                quantity=MILLION,
                price=amount(pricing["image_output"]),
            )
        )
    if "video_request" in pricing:
        video = pricing["video_request"]
        if not isinstance(video, dict):
            raise ValueError("Expected NanoGPT video rates")
        incoming = amount(video["prompt"])
        cached = video.get("cached_prompt")
        variant(
            rates,
            {"input_video": {"equals": True}},
            incoming,
            amount(video["completion"]),
            CacheCost(read=amount(cached)) if cached is not None else None,
        )
        rates.append(
            Rate(modality="video", direction="input", quantity=MILLION, price=incoming)
        )
    return rates


def scheduled_costs(data: object) -> list[Decimal]:
    row = record(data)
    keys = ("inputPer1kTokens", "outputPer1kTokens", "cacheReadInputPer1kTokens")
    if row.keys() != set(keys):
        raise ValueError("Incomplete NanoGPT scheduled prices")
    return [per_thousand(row[k]) for k in keys]


def model_rates(row: Model) -> list[Rate]:
    pricing = row["pricing"]
    effective = row.get("effective_pricing", {})
    if (
        "pricing_adjustments" not in row
        and effective.get("pricing_type") != "scheduled"
    ):
        return charges(pricing)
    if (
        effective.get("pricing_type") != "scheduled"
        or effective["source"] != "schedule"
        or effective["currency"] != "USD"
        or effective["unit"] != "per_1k_tokens"
        or pricing.keys()
        != {"prompt", "completion", "cacheReadInputPer1kTokens", "unit", "currency"}
    ):
        raise ValueError("Unsupported NanoGPT scheduled charges")
    (rule,) = rows(row.get("pricing_adjustments", []))
    factor = discount(rule)
    regular = scheduled_costs(effective["list_price"])
    reduced = [amount(value * factor) for value in regular]
    observed = [
        amount(pricing["prompt"]),
        amount(pricing["completion"]),
        per_thousand(pricing["cacheReadInputPer1kTokens"]),
    ]
    if observed != scheduled_costs(effective["effective_price"]) or observed != (
        reduced if rule["active"] else regular
    ):
        raise ValueError("NanoGPT prices disagree with the active discount")
    # Use one off-peak comparison basis even when fetched at peak. Publish
    # complete list-price overrides so a price is never discounted twice.
    rates = tokens(reduced[0], reduced[1], CacheCost(read=reduced[2]))
    for when in peak_rules(rule):
        variant(rates, when, regular[0], regular[1], CacheCost(read=regular[2]))
    return rates


def parse(payload: ModelList[Model]) -> list[Offering]:
    models = []
    for row in payload["data"]:
        pricing = row["pricing"]
        if pricing["currency"] != "USD" or pricing["unit"] != "per_million_tokens":
            raise ValueError("Unexpected NanoGPT pricing unit")
        # The automatic model selector's two zero placeholders are not a free offer.
        routed = row["id"] == "auto-model"
        rates = [] if routed else model_rates(row)
        item = listing("nano-gpt", "NanoGPT", URL, row["id"], rates, name=row["name"])
        item.price_source = URL
        if routed:
            item.pricing_status = "variable"
        models.append(item)
    return models


def normalize_charge(rate: Rate | RateOverride) -> None:
    if rate.price is not None:
        rate.price = amount(rate.price)
    if cache := rate.cache:
        if cache.read is not None:
            cache.read = amount(cache.read)
        if isinstance(cache.write, dict):
            cache.write = {ttl: amount(cost) for ttl, cost in cache.write.items()}
        elif cache.write is not None:
            cache.write = amount(cache.write)


def normalize_history(item: ChangeState) -> None:
    """Older snapshots stored NanoGPT's unrounded token, tier and cache amounts."""
    if not item.tariff:
        return
    for rate in item.tariff.rates:
        if rate.source and rate.source != URL:
            continue
        normalize_charge(rate)
        for override in rate.overrides:
            normalize_charge(override)
    if item.prices and (prices := token_prices(item.tariff.rates)):
        item.prices = prices
        item.comparisons = [
            compare(prices, row, row.source) if isinstance(row, PriceEvidence) else row
            for row in item.comparisons
        ]


feed = ProviderFeed(
    "nano-gpt",
    "NanoGPT pricing",
    URL,
    json_models(parse),
    pricing_only=True,
    allow_directory_prices=False,
    revision=3,
    normalize_history=normalize_history,
)
