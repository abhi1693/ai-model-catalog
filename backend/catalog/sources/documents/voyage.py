"""Voyage prices before free credits, including billable pixels and reranking."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import Multiplier, Rate
from ..feeds import ProviderFeed
from ..listings import MILLION, listing
from .tables import tables, usd

URL = "https://docs.voyageai.com/docs/pricing.md"
EMBEDDINGS = "https://docs.voyageai.com/docs/embeddings.md"
# Explicit availability lists. The rate card groups unrelated models by price.
# https://docs.voyageai.com/docs/batch-inference.md#model-availability
BATCH = {
    "voyage-4-large",
    "voyage-4",
    "voyage-4-lite",
    "voyage-3-large",
    "voyage-3.5",
    "voyage-3.5-lite",
    "voyage-context-4",
    "voyage-context-3",
    "voyage-code-4",
    "voyage-code-3",
    "voyage-code-2",
    "rerank-2.5",
    "rerank-2.5-lite",
}
DEPRECATED = {
    "voyage-01",
    "voyage-lite-01",
    "voyage-lite-01-instruct",
    "voyage-02",
    "voyage-lite-02-instruct",
}
TOKENS = ["Model", "Price per thousand tokens", "Price per million tokens"]
FREE = "Number of free tokens"
MULTIMODAL = "Multimodal Embeddings"
HEADERS = {
    "Text Embeddings": [*TOKENS, FREE],
    "Rerankers": [*TOKENS, r"Estimated price per request\*", FREE],
    "Older models": TOKENS,
    MULTIMODAL: [
        "Model",
        TOKENS[2],
        "Price per billion pixels",
        "Number of free tokens and pixels",
    ],
}


def charges(section: str, row: list[str]) -> list[Rate]:
    if len(row) != len(HEADERS[section]):
        raise ValueError("Unexpected Voyage price row")
    if section == MULTIMODAL:
        price = usd(row[1])
    else:
        price = usd(row[2])
        if usd(row[1]) * 1000 != price:
            raise ValueError("Voyage token prices disagree")
    rates = [Rate(modality="text", direction="input", quantity=MILLION, price=price)]
    if section == MULTIMODAL:
        rates.append(
            Rate(
                modality="image",
                direction="input",
                unit="megapixel",
                quantity=1,
                price=usd(row[2]) / 1000,
            )
        )
    return rates


def model(section: str, cell: str, rates: list[Rate], batch: Multiplier) -> Offering:
    match = re.fullmatch(r"`((?:voyage|rerank)-[a-z0-9.-]+)`", cell)
    if not match:
        raise ValueError("Expected a Voyage API model ID")
    key = match[1]
    rank = key.startswith("rerank-")
    if section != "Older models" and rank != (section == "Rerankers"):
        raise ValueError("Voyage model in wrong price table")
    kind = "reranking" if rank else "embedding"
    inputs = ["text"]
    summary = None
    if rank:
        summary = "For input tokens, count all document tokens and the query once per document."
    if section == MULTIMODAL:
        inputs.extend(["image", "video"])
        summary = (
            "Enter billable input megapixels. Count each image or video frame at a minimum "
            "of 0.05 MP and a maximum of 2 MP, then add the results."
        )
    return listing(
        "voyage",
        "Voyage AI",
        URL,
        key,
        rates,
        kind=kind,
        inputs=inputs,
        outputs=[kind],
        summary=summary,
        status="deprecated" if key in DEPRECATED else "active",
        notice_source=EMBEDDINGS if key in DEPRECATED else None,
        multipliers=[batch] if key in BATCH else [],
    )


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    batch_section = text.partition("# Batch and Files API")[2].split("\n#", 1)[0]
    discount = re.search(
        r"\*\*(\d{1,2})% discount\*\* compared to our standard endpoints", batch_section
    )
    if (
        not discount
        or "fewer than 50,000 pixels" not in text
        or "over 2 million pixels" not in text
    ):
        raise ValueError("Unrecognized Voyage batch or image terms")
    batch = Multiplier.text(
        when={"batch": {"equals": True}}, factor=1 - Decimal(discount[1]) / 100
    )
    seen: set[str] = set()
    result: dict[str, Offering] = {}
    for section, header, rows in tables(text):
        if section not in HEADERS or header[0] == "Image resolution":
            continue
        if section in seen or header != HEADERS[section]:
            raise ValueError("Unexpected Voyage price columns")
        seen.add(section)
        for row in rows:
            rates = charges(section, row)
            for cell in row[0].split("<br />"):
                item = model(section, cell, rates, batch)
                if item.upstream_id in result:
                    raise ValueError("Duplicate Voyage model")
                result[item.upstream_id] = item
    if seen != HEADERS.keys():
        raise ValueError("Incomplete Voyage price list")
    return list(result.values())


feed = ProviderFeed("voyage", "Voyage AI pricing", URL, parse, pricing_only=True)
