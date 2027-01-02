"""AssemblyAI LLM Gateway chat rates for the serving provider selected by default."""

import re
from datetime import UTC, datetime
from decimal import Decimal

from ..schemas.catalog import Offering, Route
from ..schemas.pricing import CacheCost, Condition, Rate, Tariff
from .documents.tables import pair, variant
from .feeds import ProviderFeed, retirement_notices
from .listings import decimal, listing
from .references import Object, document, record, rows, text

PROVIDER = "assemblyai-llm-gateway"
URL = "https://llmgw.us.assemblyai.com/v1/models"
PRICE_KEYS = {
    "geo",
    "tier",
    "endpoints",
    "input",
    "output",
    "cached_input",
    "cache_write",
}


def token_bands(data: object) -> dict[int, Decimal]:
    bands = rows(data)
    if any(row.keys() != {"prompt_size", "price"} for row in bands):
        raise ValueError("Invalid AssemblyAI token price")
    if len(bands) == 1 and bands[0]["prompt_size"] == "all":
        return {0: decimal(bands[0]["price"])}
    first, last = bands
    match = re.fullmatch(r"0-([1-9][0-9]*)K", text(first["prompt_size"]))
    if not match or last["prompt_size"] != match[1] + "K+":
        raise ValueError("Inconsistent AssemblyAI prompt ranges")
    return {0: decimal(first["price"]), int(match[1]) * 1000: decimal(last["price"])}


def cache_prices(price: Object) -> CacheCost | None:
    read = decimal(price["cached_input"]) if "cached_input" in price else None
    writes: dict[str, Decimal] = {}
    for item in rows(price.get("cache_write", [])):
        ttl = text(item["ttl"])
        if ttl not in {"5m", "1h", "30m", "12h"} or ttl in writes:
            raise ValueError("Unknown or duplicate AssemblyAI cache duration")
        writes[ttl] = decimal(item["price"])
    if read is None and not writes:
        return None
    return CacheCost(read=read, write=writes or None)


def check_base(
    summary: Object, incoming: Decimal, outgoing: Decimal, cache: CacheCost | None
) -> None:
    # The top-level table includes global comparison figures even when that
    # route cannot be selected. Check only the published, selectable regions.
    expected = {"prompt": incoming, "completions": outgoing}
    if cache and cache.read is not None:
        expected["input_cache_read"] = cache.read
    if cache and isinstance(cache.write, dict):
        for duration, amount in cache.write.items():
            if duration != "12h":
                key = (
                    "input_cache_write_1h" if duration == "1h" else "input_cache_write"
                )
                expected[key] = amount
    if {key: decimal(value) for key, value in summary.items()} != expected:
        raise ValueError("AssemblyAI regional and provider prices disagree")


type Charges = tuple[Decimal, Decimal, CacheCost | None]


def tier_charges(price: Object) -> dict[int, Charges]:
    incoming = token_bands(price["input"])
    outgoing = token_bands(price["output"])
    if incoming.keys() != outgoing.keys():
        raise ValueError("Mismatched AssemblyAI input and output ranges")
    cache = cache_prices(price)
    return {
        limit: (amount, outgoing[limit], cache) for limit, amount in incoming.items()
    }


def region_rates(
    prices: dict[str, Object], summary: Object, context: int, reasoning: bool
) -> list[Rate]:
    bands = {tier: tier_charges(price) for tier, price in prices.items()}
    base = bands["default"].pop(0)
    check_base(summary, *base)
    rates = pair(*base, reasoning=reasoning)
    # Apply a tier's base before its long-prompt price even if the API returned
    # the faster tier first. Each replacement includes its own cache charges.
    for tier in sorted(bands):
        for threshold, charges in bands[tier].items():
            if threshold >= context:
                continue
            when: Condition = {}
            if tier != "default":
                when["service_tier"] = {"equals": tier}
            if threshold:
                when["context"] = {"gt": threshold}
            variant(rates, when, *charges, reasoning=reasoning)
    return rates


def chat_prices(host: Object, regions: object) -> dict[str, dict[str, Object]]:
    grouped: dict[str, dict[str, Object]] = {}
    for price in rows(host["prices"]):
        endpoints = price["endpoints"]
        if not isinstance(endpoints, list) or "chat_completions" not in endpoints:
            continue
        geo, tier = text(price["geo"]), text(price["tier"])
        tiers = grouped.setdefault(geo, {})
        if (
            geo not in {"us", "eu", "global"}
            or tier not in {"default", "fast", "ultrafast"}
            or tier in tiers
            or price.keys() - PRICE_KEYS
        ):
            raise ValueError("Invalid AssemblyAI chat route")
        tiers[tier] = price
    if (
        "us" not in grouped
        or not isinstance(regions, list)
        or sorted(regions) != sorted(grouped)
        or any("default" not in tiers for tiers in grouped.values())
    ):
        raise ValueError("Incomplete AssemblyAI chat regions")
    return grouped


def model(item: Object) -> Offering:
    key = text(item["id"])
    host_id = text(record(item["default_provider"])["id"])
    (host,) = [p for p in rows(item["providers"]) if p["id"] == host_id]
    top = record(item["top_provider"])
    context, limit = item["context_length"], top["max_completion_tokens"]
    if (
        type(context) is not int
        or context != top["context_length"]
        or type(limit) is not int
        or not 0 < limit <= context
    ):
        raise ValueError("Invalid AssemblyAI token limits")
    parameters = item["supported_parameters"]
    if not isinstance(parameters, list) or not all(
        isinstance(x, str) for x in parameters
    ):
        raise TypeError("Invalid AssemblyAI supported parameters")
    reasoning = "reasoning_effort" in parameters
    summary = record(item["pricing"])
    prices = chat_prices(host, item["available_regions"])
    rates = {
        geo: region_rates(tiers, record(summary[geo]), context, reasoning)
        for geo, tiers in prices.items()
    }
    # The catalog region defaults to global, but AssemblyAI's global routing
    # is opt-in. Keep it an explicit route and price the US endpoint by default.
    standard = rates.pop("us")
    row = listing(
        PROVIDER,
        "AssemblyAI LLM Gateway",
        URL,
        key,
        standard,
        name=text(item["name"]),
        inputs=["text", "image"] if "image_input" in parameters else ["text"],
        context=context,
        output_limit=limit,
        summary=f"Chat completions via {text(host['name'])}. Default prices apply to the US endpoint.",
        capabilities={
            key: True
            for key, flag in (("reasoning", "reasoning_effort"), ("tools", "tools"))
            if flag in parameters
        },
        routes=[
            Route(
                id=geo,
                source=URL,
                tariff=Tariff(rates=rates[geo]),
                context=context,
                output_limit=limit,
            )
            for geo in sorted(rates)
        ],
    )
    end = item["retirement_date"]
    if type(end) is not int or not 0 <= end <= 253402300799:
        raise ValueError("Invalid AssemblyAI retirement date")
    if end:
        row.retirement = datetime.fromtimestamp(end, UTC).date()
    return row


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    if payload.keys() != {"data"}:
        raise ValueError("Expected a complete AssemblyAI gateway model list")
    models = [model(item) for item in rows(payload["data"])]
    if not models or len({row.upstream_id for row in models}) != len(models):
        raise ValueError("Empty or duplicate AssemblyAI gateway model list")
    return models


feed = ProviderFeed(
    PROVIDER,
    "AssemblyAI LLM Gateway pricing",
    URL,
    parse,
    allow_directory_prices=False,
    notices=retirement_notices,
)
