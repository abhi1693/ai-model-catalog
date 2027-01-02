"""Abliteration prepaid prices. Each table label is followed by the API ID."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Rate
from ..feeds import ProviderFeed
from ..listings import listing
from .tables import pair, tables, usd

PROVIDER = "abliteration-ai"
URL = "https://docs.abliteration.ai/pricing.md"
HEADER = ["Model", "Input / 1M", "Cached input / 1M", "Output / 1M"]


def tool_price(text: str) -> Decimal:
    match = re.search(
        r"Each billable \[web search\]\([^)]+\) or \[web fetch\]\([^)]+\) call costs (\S+) in addition to token charges\.",
        text,
    )
    if not match:
        raise ValueError("Missing Abliteration web tool price")
    return usd(match[1])


def charges(cells: list[str], fee: Decimal) -> list[Rate]:
    incoming, read, outgoing = map(usd, cells)
    if read * 10 != incoming:
        raise ValueError("Abliteration cache discount disagrees with the rate table")
    rates = pair(
        incoming, outgoing, CacheCost(read=read, write=incoming), reasoning=True
    )
    rates.extend(
        [
            Rate(
                modality="web_search",
                direction="request",
                unit="search",
                quantity=1000,
                price=fee * 1000,
            ),
            Rate(
                modality="tool",
                direction="request",
                unit="request",
                quantity=1,
                price=fee,
            ),
        ]
    )
    return rates


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    if (
        "Rates are per 1M tokens in USD." not in text
        or "**10% of the model's standard input rate**" not in text
        or not re.search(
            r"\*\*Cache creation\*\* [^\n]+ is charged at the standard input rate", text
        )
        or "Output tokens are always billed at the standard rate." not in text
    ):
        raise ValueError("Unknown Abliteration prepaid pricing or cache terms")
    fee = tool_price(text)
    (models,) = [
        rows
        for section, header, rows in tables(text)
        if section == "Per-token rates" and header == HEADER
    ]
    seen = set()
    result = []
    deprecated = False
    for label, *cells in models:
        match = re.fullmatch(r"\*\*([^*]+)\*\*(!?)([a-z0-9][a-z0-9.-]*)", label)
        if not match or match[3] in seen:
            raise ValueError("Missing or repeated Abliteration API ID")
        name, marker, key = match.groups()
        seen.add(key)
        deprecated |= bool(marker)
        summary = "Prepaid rates. Enter billable web fetches under Tool calls and web searches separately."
        if f"The `{key}` model is available only in the Global region." in text:
            summary += " Available in the Global region only."
        result.append(
            listing(
                PROVIDER,
                "Abliteration",
                URL,
                key,
                charges(cells, fee),
                name=name,
                status="deprecated" if marker else "active",
                summary=summary,
            )
        )
    if deprecated != ("**Deprecated**" in text):
        raise ValueError("Unrecognized Abliteration model status")
    return result


feed = ProviderFeed(PROVIDER, "Abliteration pricing", URL, parse, pricing_only=True)
