"""One independently checked USD price document per Portkey provider."""

import re
from collections.abc import Iterator
from decimal import localcontext
from functools import partial

from ..schemas.pricing import Rates
from ..schemas.snapshots import ReferencePrice
from .feeds import ComparisonFeed
from .references import Object, document, pair, record, references

BASE = "https://configs.portkey.ai/pricing/"
PROVIDERS = {
    "anthropic": ("Anthropic", "anthropic"),
    "openai": ("OpenAI", "openai"),
    "gemini": ("Gemini", "google"),
    "xai": ("xAI", "x-ai"),
    "groq": ("Groq", "groq"),
    "mistral": ("Mistral", "mistral-ai"),
    "together": ("Together", "together-ai"),
    "fireworks": ("Fireworks", "fireworks-ai"),
    "openrouter": ("OpenRouter", "openrouter"),
    "typesafe": ("TypeSafe", "typesafe"),
}


def default_mode(custom: Object) -> Object | None:
    regions = record(custom.get("regions"))
    if "default" not in regions:
        return None
    modes = record(record(regions["default"]).get("execution_modes"))
    if "standard" not in modes or "off_peak" in modes:
        return None
    mode = record(modes["standard"])
    if "context_tiers" in mode:
        tiers = record(mode["context_tiers"])
        low = [
            row for key, row in tiers.items() if re.fullmatch(r"lte?-[1-9][0-9]*k", key)
        ]
        if len(low) != 1:
            return None
        mode = record(low[0])
    return record(mode.get("pricing_config", {}))


def standard(row: Object) -> Object | None:
    config = record(row["pricing_config"])
    if config.get("currency", "USD") != "USD" or "calculate" in config:
        return None
    if "custom_pricing" in row:
        selected = default_mode(record(row["custom_pricing"]))
        if (
            not selected
            or selected.get("currency", "USD") != "USD"
            or "calculate" in selected
        ):
            return None
        config = selected
    return record(config.get("pay_as_you_go", {}))


def entries(provider: str, data: Object) -> Iterator[tuple[str, object, Rates]]:
    config = record(record(data["default"])["pricing_config"])
    if config.get("currency") != "USD":
        raise ValueError("Unexpected Portkey currency")
    for key, row in data.items():
        if key == "default":
            continue
        rates = standard(record(row))
        if not rates or not {"request_token", "response_token"} <= rates.keys():
            continue
        incoming = record(rates["request_token"])
        outgoing = record(rates["response_token"])
        cached = record(rates.get("cache_read_input_token", {}))
        if (
            set(incoming) != {"price"}
            or set(outgoing) != {"price"}
            or set(cached) - {"price"}
        ):
            continue
        # Cents per token to USD per million. Never execute provider formulas.
        # Portkey serializes binary floating-point cents, e.g. 0.00009000000000000001.
        # Keep 15 significant digits on conversion, including very small charges.
        with localcontext(prec=15):
            prices = pair(
                incoming["price"], outgoing["price"], cached.get("price"), 10_000
            )
        yield provider, key, prices


def parse(provider: str, body: bytes) -> list[ReferencePrice]:
    return references(entries(provider, document(body)))


feeds = tuple(
    ComparisonFeed("Portkey " + name, BASE + slug + ".json", partial(parse, provider))
    for provider, (name, slug) in PROVIDERS.items()
)
