"""Public pay-as-you-go listings pinned to a single LLM Gateway provider."""

from datetime import UTC, datetime
from decimal import Decimal

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Condition, Rate, RateOverride
from .documents.tables import starting_at
from .feeds import ProviderFeed
from .listings import MILLION, decimal, listing
from .llmgateway_rates import TOKEN_KEYS, service_tiers, token, token_rates
from .references import Object, document, record, rows, text

URL = "https://api.llmgateway.io/v1/models?mapped=true"
PROVIDER = "llmgateway-providers"
DYNAMIC = {"llmgateway/auto", "llmgateway/smart", "llmgateway/custom"}
KINDS = {
    "text": "chat",
    "embedding": "embedding",
    "decision": "decision",
    "rerank": "reranking",
    "transcription": "transcription",
}
BASE_COLUMNS = {
    "prompt",
    "completion",
    "image",
    "request",
    "input_cache_read",
    "input_cache_write",
    "input_cache_write_1h",
}
CHARGES = TOKEN_KEYS | {
    "content_filter",
    "image",
    "request",
    "request_unit",
    "web_search",
    "peak",
    "discount",
    "tiers",
    "input_audio",
    "input_audio_cache_read",
    "input_audio_hour",
}


def pinned(row: Object, key: str) -> tuple[Object, Object]:
    (mapping,) = rows(row["providers"])
    price = record(mapping["pricing"])
    if (
        not key.startswith(text(mapping["providerId"]) + "/")
        or row["free"] is not False
    ):
        raise ValueError("Invalid gateway provider mapping")
    if record(row["pricing"]) != {**price, "internal_reasoning": "0"}:
        raise ValueError("Gateway prices disagree with the pinned mapping")
    if not BASE_COLUMNS <= price.keys() or price.keys() - CHARGES:
        raise ValueError("Unexpected gateway billing component")
    return mapping, price


def limits(mapping: Object) -> tuple[int | None, int | None]:
    context = mapping.get("context_length")
    limit = mapping.get("max_output")
    if context is not None and (type(context) is not int or context <= 0):
        raise ValueError("Invalid gateway context")
    if limit is not None and (
        type(limit) is not int or not context or not 0 < limit <= context
    ):
        raise ValueError("Invalid gateway output limit")
    return context, limit


def discount_tokens(price: Object) -> Decimal | None:
    if "discount" not in price:
        return None
    discount = decimal(price["discount"])
    if not 0 < discount <= Decimal("0.5"):
        raise ValueError("Invalid gateway traffic discount")
    # Gateway reports the filed token rate before the traffic discount.
    if {"peak", "tiers", "input_audio", "input_audio_hour"} & price.keys():
        raise ValueError("Unverified gateway discount combination")
    for key in TOKEN_KEYS.intersection(price):
        price[key] = decimal(price[key]) * (1 - discount)
    return discount


def extra_rates(price: Object) -> list[Rate]:
    result = []
    image = decimal(price["image"])
    if image:
        result.append(
            Rate(
                modality="image",
                direction="input",
                unit="image",
                quantity=1,
                price=image,
            )
        )
    if "input_audio_cache_read" in price and "input_audio" not in price:
        raise ValueError("Missing gateway audio token rate")
    if "input_audio" in price:
        cache = (
            CacheCost(read=token(price, "input_audio_cache_read"))
            if "input_audio_cache_read" in price
            else None
        )
        result.append(
            Rate(
                modality="audio",
                direction="input",
                quantity=MILLION,
                price=token(price, "input_audio"),
                cache=cache,
            )
        )
    if "web_search" in price:
        result.append(
            Rate(
                modality="web_search",
                direction="request",
                unit="search",
                quantity=1000,
                price=decimal(price["web_search"]) * 1000,
            )
        )
    return result


def fixed_rate(price: Object, kind: str) -> Rate:
    if any(decimal(price[k]) for k in BASE_COLUMNS - {"request"}):
        raise ValueError("Mixed gateway fixed and token charges")
    extra = price.keys() - BASE_COLUMNS
    amount = decimal(price["request"])
    if kind == "transcription" and extra == {"input_audio_hour"} and not amount:
        hourly = decimal(price["input_audio_hour"])
        if hourly:
            return Rate(
                modality="audio",
                direction="input",
                unit="hour",
                quantity=1,
                price=hourly,
            )
    if (
        kind == "reranking"
        and extra == {"request_unit"}
        and price["request_unit"] == "search_unit"
        and amount
    ):
        return Rate(
            modality="rerank",
            direction="request",
            unit="search_unit",
            quantity=1,
            price=amount,
        )
    raise ValueError("Unexpected gateway request charge")


def charges(
    price: Object, kind: str, context: int | None, reasoning: bool
) -> list[Rate]:
    if (
        "input_audio_hour" in price
        or "request_unit" in price
        or decimal(price["request"])
    ):
        return [fixed_rate(price, kind)]
    rates = token_rates(price, context, reasoning)
    if not rates[0].price or bool(rates[1].price) != (
        kind in ("chat", "transcription")
    ):
        raise ValueError("Missing or unexpected gateway token charge")
    extras = extra_rates(price)
    if kind in ("embedding", "reranking"):
        if extras:
            raise ValueError("Unexpected charge for an input-only gateway model")
        return rates[:1]
    return [*rates, *extras]


def expire(item: Offering, value: object) -> None:
    assert item.tariff is not None
    stop = datetime.fromisoformat(text(value))
    before: Condition = {"not": starting_at(stop)}
    utc = stop.astimezone(UTC)
    if not utc.hour and not utc.minute:
        item.tariff.effective_until = utc.date()
        return
    # Some mappings shut down during the UTC day. Gate every variant so
    # neither the base table nor a peak override can outlive the mapping.
    for rate in item.tariff.rates:
        rate.require_match = True
        for change in rate.overrides:
            change.when = {"all": [before, change.when]}
        rate.overrides.insert(0, RateOverride(when=before))


def model(row: Object, key: str) -> Offering | None:
    architecture = record(row["architecture"])
    outputs = architecture["output_modalities"]
    if not isinstance(outputs, list) or not outputs:
        raise TypeError("Missing gateway outputs")
    if key in DYNAMIC or (len(outputs) != 1 and not key.startswith("quiver/arrow-")):
        return None
    kind = KINDS.get(text(outputs[0]))
    if not kind:
        return None
    advertised = record(row["pricing"])
    if kind == "transcription" and not {"input_audio", "input_audio_hour"}.intersection(
        advertised
    ):
        return None
    mapping, price = pinned(row, key)
    context, limit = limits(mapping)
    inputs = architecture["input_modalities"]
    reasoning = mapping["reasoning"]
    if not isinstance(inputs, list) or not isinstance(reasoning, bool):
        raise TypeError("Invalid gateway capabilities")
    if kind == "transcription":
        inputs = ["audio"] if "input_audio_hour" in price else ["text", "audio"]
        outputs = ["text"]
    elif kind == "reranking":
        outputs = [kind]
    discount = discount_tokens(price)
    summary = None
    if "content_filter" in price:
        # Charged only on rejection, never on successful requests.
        fee = decimal(price["content_filter"])
        summary = f"A provider policy rejection costs ${fee:f}."
    item = listing(
        PROVIDER,
        "LLM Gateway",
        URL,
        key,
        charges(price, kind, context, reasoning),
        name=text(row["name"]),
        kind=kind,
        discount=discount,
        summary=summary,
        context=context,
        inputs=[text(i) for i in inputs],
        outputs=[text(o) for o in outputs],
        output_limit=limit if kind == "chat" else None,
        multipliers=service_tiers(mapping),
        capabilities={"reasoning": reasoning},
    )
    if "deactivated_at" in mapping:
        expire(item, mapping["deactivated_at"])
    return item


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    if payload.keys() != {"data"}:
        raise ValueError("Incomplete gateway model list")
    data = rows(payload["data"])
    result = []
    seen = set()
    for row in data:
        key = text(row["id"])
        if key in seen:
            raise ValueError("Duplicate gateway model ID")
        seen.add(key)
        if item := model(row, key):
            result.append(item)
    if not result:
        raise ValueError("No pinned gateway models")
    return result


feed = ProviderFeed(
    PROVIDER, "LLM Gateway pricing", URL, parse, allow_directory_prices=False
)
