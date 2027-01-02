"""Public pay-as-you-go listings pinned to a single LLM Gateway provider."""

from datetime import UTC, datetime
from decimal import Decimal

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Condition, Rate, RateOverride
from ..schemas.snapshots import Notice
from .documents.tables import starting_at
from .feeds import ProviderFeed
from .listings import MILLION, decimal, listing
from .llmgateway_media import COLUMNS as MEDIA_COLUMNS, media_kind, media_rates
from .llmgateway_rates import TOKEN_KEYS, service_tiers, token, token_rates
from .references import Object, document, record, rows, text

URL = "https://api.llmgateway.io/v1/models?mapped=true&include_deactivated=true"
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


def pinned(row: Object, columns: set[str]) -> tuple[Object, Object]:
    (mapping,) = rows(row["providers"])
    price = record(mapping["pricing"])
    if row["free"] is not False:
        raise ValueError("Invalid gateway provider mapping")
    if record(row["pricing"]) != {**price, "internal_reasoning": "0"}:
        raise ValueError("Gateway prices disagree with the pinned mapping")
    if not BASE_COLUMNS <= price.keys() or price.keys() - columns:
        raise ValueError("Unexpected gateway billing component")
    return mapping, price


def limits(mapping: Object, *, separate: bool = False) -> tuple[int | None, int | None]:
    context = mapping.get("context_length")
    limit = mapping.get("max_output")
    if context is not None and (type(context) is not int or context <= 0):
        raise ValueError("Invalid gateway context")
    if limit is not None and (
        type(limit) is not int
        or limit <= 0
        or (not separate and (not context or limit > context))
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


def operation(outputs: list[object], key: str, price: Object) -> str | None:
    if len(outputs) != 1 and not key.startswith("quiver/arrow-"):
        return None
    kind = KINDS.get(text(outputs[0]))
    if kind == "transcription" and not {"input_audio", "input_audio_hour"}.intersection(
        price
    ):
        return None
    return kind


def modalities(
    raw: object, outputs: list[object], kind: str, price: Object
) -> tuple[list[str], list[str]]:
    if not isinstance(raw, list):
        raise TypeError("Invalid gateway modalities")
    if kind == "extraction":
        return ["document", "image"], ["text"]
    if kind == "transcription":
        return (["audio"] if "input_audio_hour" in price else ["text", "audio"]), [
            "text"
        ]
    return [text(i) for i in raw], (
        [kind] if kind == "reranking" else [text(o) for o in outputs]
    )


def token_limits(
    kind: str, price: Object, mapping: Object
) -> tuple[int | None, int | None]:
    if kind == "extraction" or "input_character" in price:
        return None, None
    context, limit = limits(mapping, separate=kind == "speech")
    return context, limit if kind in ("chat", "speech", "image", "realtime") else None


def description(price: Object) -> str | None:
    if "content_filter" not in price:
        return None
    # Charged only on rejection, never on successful requests.
    fee = decimal(price["content_filter"])
    return f"A provider policy rejection costs ${fee:f}."


def model(row: Object, key: str) -> Offering | None:
    architecture = record(row["architecture"])
    outputs = architecture["output_modalities"]
    if not isinstance(outputs, list) or not outputs:
        raise TypeError("Missing gateway outputs")
    if key in DYNAMIC:
        return None
    advertised = record(row["pricing"])
    media = media_kind(outputs, advertised)
    kind = media or operation(outputs, key, advertised)
    if not kind:
        return None
    mapping, price = pinned(row, BASE_COLUMNS | MEDIA_COLUMNS if media else CHARGES)
    reasoning = mapping["reasoning"]
    if not isinstance(reasoning, bool):
        raise TypeError("Invalid gateway reasoning flag")
    if media and mapping.get("service_tiers"):
        raise ValueError("Unverified gateway media service tiers")
    inputs, outputs = modalities(architecture["input_modalities"], outputs, kind, price)
    context, limit = token_limits(kind, price, mapping)
    discount = discount_tokens(price)
    item = listing(
        PROVIDER,
        "LLM Gateway",
        URL,
        key,
        (
            media_rates(kind, price, reasoning)
            if media
            else charges(price, kind, context, reasoning)
        ),
        name=text(row["name"]),
        kind=kind,
        discount=discount,
        summary=description(price),
        context=None if kind == "speech" else context,
        inputs=inputs,
        outputs=outputs,
        output_limit=limit,
        multipliers=service_tiers(mapping),
        capabilities={"reasoning": reasoning},
    )
    if kind == "speech":
        item.input_limit = context
    if "deactivated_at" in mapping:
        expire(item, mapping["deactivated_at"])
    return item


def entries(body: bytes) -> list[Object]:
    payload = document(body)
    if payload.keys() != {"data"}:
        raise ValueError("Incomplete gateway model list")
    return rows(payload["data"])


def deactivation(row: Object, key: str) -> datetime | None:
    if key in DYNAMIC:
        return None
    (mapping,) = rows(row["providers"])
    value = mapping.get("deactivated_at")
    if row.get("deactivated_at", value) != value or not key.startswith(
        text(mapping["providerId"]) + "/"
    ):
        raise ValueError("Mismatched gateway deactivation")
    if value is None:
        return None
    instant = datetime.fromisoformat(text(value))
    starting_at(instant)
    return instant.astimezone(UTC)


def notices(body: bytes, models: list[Offering]) -> dict[str, Notice | None]:
    result: dict[str, Notice | None] = {}
    active = {m.upstream_id for m in models}
    now = datetime.now(UTC)
    for row in entries(body):
        key = text(row["id"])
        end = deactivation(row, key)
        if end is None or end > now or key in active:
            result[key] = None
            continue
        # The public retirement date means midnight UTC. Keep a non-midnight
        # withdrawal precise instead of reporting an earlier cutoff.
        day = end.date() if not end.hour and not end.minute else None
        result[key] = Notice(status="retired", retirement=day, withdrawn_at=end)
    return result


def parse(body: bytes, *, at: datetime | None = None) -> list[Offering]:
    now = at or datetime.now(UTC)
    data = entries(body)
    result = []
    seen = set()
    for row in data:
        key = text(row["id"])
        if key in seen:
            raise ValueError("Duplicate gateway model ID")
        seen.add(key)
        end = deactivation(row, key)
        if end is not None and end <= now:
            # Archived mappings can have obsolete pricing formats. They are
            # lifecycle evidence only and must never create live listings.
            continue
        if item := model(row, key):
            result.append(item)
    if not result:
        raise ValueError("No pinned gateway models")
    return result


feed = ProviderFeed(
    PROVIDER,
    "LLM Gateway pricing",
    URL,
    parse,
    allow_directory_prices=False,
    notices=notices,
    revision=3,
)
