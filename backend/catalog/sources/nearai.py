"""NEAR AI Cloud's native catalog carries richer rates than /v1/models."""

from datetime import datetime
from decimal import Decimal

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Rate, RateOverride
from .documents.tables import pair, starting_at, tier, variant
from .feeds import ProviderFeed
from .listings import MILLION, decimal, listing
from .references import Object, document, record, rows, text

URL = "https://cloud-api.near.ai/v1/model/list?limit=1000"
# These specialist operations advertise text output in the model architecture.
INPUT_ONLY = {
    "Qwen/Qwen3-Reranker-0.6B": "reranking",
    "openai/privacy-filter": "extraction",
}


def usd(value: object, quantity: int = MILLION) -> Decimal:
    price = record(value)
    amount = price["amount"]
    if (
        type(amount) is not int
        or amount < 0
        or price["currency"] != "USD"
        or price["scale"] != 9
    ):
        raise ValueError("Expected NEAR AI nano-dollars")
    return Decimal(amount) * quantity / 1_000_000_000


def cell(value: object) -> tuple[Decimal, Decimal, CacheCost]:
    rates = record(value)
    if rates.keys() - {"uncachedInput", "cachedInput", "output", "cacheWrite"}:
        raise ValueError("Unknown NEAR AI token charge")
    cache = CacheCost(
        read=decimal(text(rates["cachedInput"])),
        write=decimal(text(rates["cacheWrite"])) if "cacheWrite" in rates else None,
    )
    return decimal(text(rates["uncachedInput"])), decimal(text(rates["output"])), cache


def profile(value: object) -> tuple[Object, int | None]:
    data = record(value)
    if (
        type(data["version"]) is not int
        or data["version"] != 1
        or data["currency"] != "USD"
        or data["unit"] != "million_tokens"
        or data.keys()
        - {"version", "currency", "unit", "tiers", "longContextThreshold"}
    ):
        raise ValueError("Unknown NEAR AI pricing profile")
    threshold = data.get("longContextThreshold")
    tiers = record(data["tiers"])
    default = record(tiers["default"])
    if (
        threshold is not None
        and (type(threshold) is not int or threshold <= 0)
        or (threshold is not None) != ("long" in default)
        or tiers.keys() - {"default", "priority", "flex"}
    ):
        raise ValueError("Invalid NEAR AI context or service tiers")
    return tiers, threshold


def apply_profile(value: object, rates: list[Rate], reasoning: bool) -> None:
    tiers, threshold = profile(value)
    incoming, outgoing, cache = cell(record(tiers["default"])["short"])
    if (incoming, outgoing, cache.read) != (
        rates[0].price,
        rates[1].price,
        rates[0].cache.read if rates[0].cache else None,
    ):
        raise ValueError("NEAR AI base prices disagree")
    rates[0].cache = cache
    # Fixed order so that the combined context and service price wins over both.
    for key in ("default", "flex", "priority"):
        if key not in tiers:
            continue
        entry = record(tiers[key])
        if entry.keys() - {"short", "long"} or ("long" in entry and not threshold):
            raise ValueError("Unexpected NEAR AI tier")
        when = tier("standard" if key == "default" else key)
        if when:
            variant(rates, when, *cell(entry["short"]), reasoning=reasoning)
        if "long" in entry:
            variant(
                rates,
                {**when, "context": {"gt": threshold}},
                *cell(entry["long"]),
                reasoning=reasoning,
            )


def charges(data: Object, kind: str, reasoning: bool) -> list[Rate]:
    image = usd(data["costPerImage"], 1)
    if kind == "image":
        return [
            Rate(
                modality="image",
                direction="output",
                unit="image",
                quantity=1,
                price=image,
            )
        ]
    if image:
        raise ValueError("Unexpected image fee on NEAR AI token model")
    cached = data.get("cacheReadCostPerToken")
    rates = pair(
        usd(data["inputCostPerToken"]),
        usd(data["outputCostPerToken"]),
        CacheCost(read=usd(cached)) if cached is not None else None,
        reasoning=reasoning,
    )
    if data.get("textPricing") is not None:
        apply_profile(data["textPricing"], rates, reasoning)
    return rates if kind in ("chat", "decision") else rates[:1]


def scheduled(row: Object, kind: str, reasoning: bool) -> list[Rate]:
    rates = charges(row, kind, reasoning)
    if row.get("upcomingPricing") is None:
        return rates
    change = record(row["upcomingPricing"])
    start = starting_at(datetime.fromisoformat(text(change["effectiveAt"])))
    updated = charges(record(change["pricing"]), kind, reasoning)
    for old, new in zip(rates, updated, strict=True):
        for rule in old.overrides:
            rule.when = {**rule.when, "not": start}
        old.overrides.append(
            RateOverride(
                when=start,
                price=new.price,
                cache=new.cache,
                replace_cache=True,
                reasoning=new.reasoning,
            )
        )
        for rule in new.overrides:
            rule.when = {**rule.when, **start}
            old.overrides.append(rule)
    return rates


def model(row: Object) -> Offering | None:
    key = text(row["modelId"])
    info = record(row["metadata"])
    architecture = record(info["architecture"])
    inputs, outputs = architecture["inputModalities"], architecture["outputModalities"]
    if not isinstance(inputs, list) or not isinstance(outputs, list):
        raise TypeError("Invalid NEAR AI modalities")
    if "text" not in inputs:
        return None
    (output,) = outputs
    kinds = {
        "text": INPUT_ONLY.get(key, "chat"),
        "decisions": "decision",
        "embedding": "embedding",
        "image": "image",
    }
    kind = kinds[text(output)]
    features = info.get("supportedFeatures", [])
    context, limit = info["contextLength"], info.get("maxOutputLength")
    if (
        not isinstance(features, list)
        or type(context) is not int
        or (limit is not None and type(limit) is not int)
    ):
        raise TypeError("Invalid NEAR AI features or token limits")
    reasoning = "reasoning" in features
    return listing(
        "nearai",
        "NEAR AI Cloud",
        URL,
        key,
        scheduled(row, kind, reasoning),
        name=text(info["modelDisplayName"]),
        kind=kind,
        context=context,
        output_limit=limit if kind == "chat" else None,
        inputs=[text(i) for i in inputs],
        outputs=[kind if kind == "reranking" else text(output)],
    )


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    data = rows(payload["models"])
    limit = payload["limit"]
    if (
        type(limit) is not int
        or type(payload["offset"]) is not int
        or type(payload["total"]) is not int
        or payload["offset"] != 0
        or payload["total"] != len(data)
        or not 0 < len(data) <= limit
    ):
        raise ValueError("Incomplete NEAR AI model catalog")
    return [item for row in data if (item := model(row))]


feed = ProviderFeed(
    "nearai",
    "NEAR AI Cloud pricing",
    URL,
    parse,
    pricing_only=True,
    allow_directory_prices=False,
)
