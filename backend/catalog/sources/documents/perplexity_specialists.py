"""Perplexity Agent's standard search, embedding and decision prices."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import Multiplier, Rate
from ..listings import MILLION, listing, tokens
from .tables import tables, tier, usd

PROVIDER = "perplexity-agent"
NAME = "Perplexity Agent"
URL = "https://docs.perplexity.ai/llms-full.txt"
EMBEDDING = ["Model", "Dimensions", r"Price (\$/1M tokens)"]
EMBED_HEADERS = {
    "Standard Embeddings": EMBEDDING,
    "Contextualized Embeddings": EMBEDDING,
    "Contextualized Embeddings v2": [*EMBEDDING, r"Images (\$/1M tokens)"],
}
DECISIONS = ["Model", r"Price (\$/1M input tokens)", "Output tokens", "Per-request fee"]


def search_fee(price: Decimal) -> Rate:
    return Rate(
        modality="web_search",
        direction="request",
        unit="search",
        quantity=1000,
        price=price * 1000,
    )


def standard_search(text: str) -> Rate:
    _, tools = text.split("### Tool Pricing")
    tools = tools.split("\n## ", 1)[0]
    ((_, header, rows),) = tables(tools)
    if header != ["Tool", "Price", "Description"]:
        raise ValueError("Unknown Agent tool columns")
    (amount,) = [
        price
        for tool, price, _ in rows
        if tool == "**`web_search` (standard)**" and price.endswith(" per invocation")
    ]
    return search_fee(usd(amount.removesuffix(" per invocation")))


def embedding(row: list[str]) -> Offering:
    key, _, price, *image = row
    if not re.fullmatch(r"`pplx-embed-[a-z0-9.-]+`", key):
        raise ValueError("Invalid Perplexity embedding ID")
    inputs = ["text"]
    rates = [
        Rate(modality="text", direction="input", quantity=MILLION, price=usd(price))
    ]
    if image:
        inputs.append("image")
        rates.append(
            Rate(
                modality="image",
                direction="input",
                quantity=MILLION,
                price=usd(image[0]),
            )
        )
    return listing(
        PROVIDER,
        NAME,
        URL,
        key[1:-1],
        rates,
        kind="embedding",
        inputs=inputs,
        outputs=["embedding"],
    )


def ground_fees(text: str) -> list[Rate]:
    search = re.search(r"Each search costs (\\?\$[0-9.]+) ", text)
    fetch = re.search(
        r"Each successful URL fetch costs (\\?\$[0-9]+(?:\.[0-9]+)?)[.;]", text
    )
    if not search or not fetch or "bill input tokens at the same prices" not in text:
        raise ValueError("Unrecognized Perplexity Decisions charges")
    return [
        search_fee(usd(search[1])),
        Rate(
            modality="tool",
            direction="request",
            unit="request",
            quantity=1,
            price=usd(fetch[1]),
        ),
    ]


def decision(row: list[str], fees: list[Rate]) -> Offering:
    key, price, output, request = row
    if (
        not re.fullmatch(r"`(?:pplx-decider-[a-z0-9.-]+|guardian-[0-9]+-decider)`", key)
        or output != "Free"
        or request != "None"
    ):
        raise ValueError("Unexpected Perplexity Decisions pricing")
    return listing(
        PROVIDER,
        NAME,
        URL,
        key[1:-1],
        [*tokens(usd(price), Decimal(0)), *fees],
        kind="decision",
        inputs=["text", "image"],
        outputs=["decision"],
        summary="Use the reported input token total. For web grounding, count each completed search and enter successful URL fetches as tool calls.",
        multipliers=[Multiplier.text(when=tier("batch"), factor=Decimal(1))],
    )


def specialists(text: str) -> list[Offering]:
    models: list[Offering] = []
    seen = set()
    for title, header, rows in tables(text):
        if title not in EMBED_HEADERS:
            continue
        if (
            title in seen
            or header != EMBED_HEADERS[title]
            or any(len(r) != len(header) for r in rows)
        ):
            raise ValueError("Invalid Perplexity embedding columns")
        seen.add(title)
        models.extend(embedding(row) for row in rows)
    if seen != EMBED_HEADERS.keys():
        raise ValueError("Missing Perplexity embedding prices")
    _, decisions = text.split("## Decisions API Pricing")
    ((_, header, rows),) = tables(decisions.split("\n### ", 1)[0])
    if header != DECISIONS:
        raise ValueError("Invalid Decisions columns")
    fees = ground_fees(decisions)
    models.extend(decision(row, fees) for row in rows)
    return models
