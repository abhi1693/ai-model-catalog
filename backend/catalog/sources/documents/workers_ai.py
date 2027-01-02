"""Exact prices on Cloudflare's Workers AI model cards, before account credits."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Rate, RateOverride
from ..feeds import ProviderFeed
from ..listings import MILLION, listing, tokens
from .tables import usd
from .workers_images import IMAGE_MODELS, image_prices

PROVIDER = "cloudflare-workers-ai"
URL = "https://developers.cloudflare.com/workers-ai/llms-full.txt"
CARD = re.compile(
    r"^([^•\n]+) • .+\n\nModel ID\n\n`(@cf/[\w.-]+/[\w.-]+)` Copy$", re.MULTILINE
)
PRICE = re.compile(r"^\| Unit Pricing \| ([^|\n]+) \|$", re.MULTILINE)
TASKS = {
    "Text Generation": ("chat", "text", "text"),
    "Image-to-Text": ("chat", "image", "text"),
    "Translation": ("translation", "text", "text"),
    "Text Embeddings": ("embedding", "text", "embedding"),
    "Multimodal Embeddings": ("embedding", "text", "embedding"),
    "Text Classification": ("classification", "text", "text"),
    "Automatic Speech Recognition": ("transcription", "audio", "text"),
    "Text-to-Speech": ("speech", "text", "audio"),
    "Image Classification": ("classification", "image", "text"),
}


def audio_rate(prices: dict[str, Decimal]) -> Rate:
    normal = prices.pop("audio minute", None)
    socket = prices.pop("audio minute (websocket)", None)
    base = normal if normal is not None else socket
    if prices or base is None:
        raise ValueError("Unrecognized Workers AI audio rate")
    overrides = []
    if socket is not None:
        overrides.append(
            RateOverride(when={"websocket": {"equals": True}}, price=socket)
        )
    return Rate(
        modality="audio",
        direction="input",
        unit="minute",
        quantity=1,
        price=base,
        require_match=normal is None,
        overrides=overrides,
    )


def charges(task: str, prices: dict[str, Decimal], card: str) -> list[Rate]:
    if task == "Automatic Speech Recognition":
        return [audio_rate(prices)]
    if task == "Text-to-Speech" and prices.keys() == {"1k characters"}:
        return [
            Rate(
                modality="text",
                direction="input",
                unit="character",
                quantity=MILLION,
                price=prices["1k characters"] * 1000,
            )
        ]
    if task == "Image Classification" and prices.keys() == {"inference request"}:
        return [
            Rate(
                modality="request",
                direction="request",
                unit="request",
                quantity=1,
                price=prices["inference request"],
            )
        ]
    return token_rates(task, prices, card)


def token_rates(task: str, prices: dict[str, Decimal], card: str) -> list[Rate]:
    if "M input tokens" not in prices:
        raise ValueError("Missing Workers AI input price")
    incoming = prices.pop("M input tokens")
    if (
        task in {"Text Embeddings", "Multimodal Embeddings", "Text Classification"}
        and not prices
    ):
        return [
            Rate(modality="text", direction="input", quantity=MILLION, price=incoming)
        ]
    if task not in {"Text Generation", "Image-to-Text", "Translation"}:
        raise ValueError("Unexpected Workers AI operation")
    outgoing = prices.pop("M output tokens", None)
    if outgoing is None and re.search(
        r"\b(?:do|does) not charge for output tokens\.", card
    ):
        outgoing = Decimal(0)
    cached = prices.pop("M cached input tokens", None)
    if prices or outgoing is None:
        raise ValueError("Incomplete Workers AI token rates")
    return tokens(
        incoming, outgoing, CacheCost(read=cached) if cached is not None else None
    )


def model(task: str, key: str, page: str) -> Offering:
    (cell,) = PRICE.findall(page)
    prices: dict[str, Decimal] = {}
    for entry in cell.split(", "):
        amount, unit = entry.split(" per ", 1)
        if unit in prices:
            raise ValueError("Duplicate Workers AI unit")
        prices[unit] = usd(amount)
    kind, input_kind, output_kind = TASKS[task]
    # Both BGE cards are filed under Text Classification but return scores.
    if key in {"@cf/baai/bge-reranker-base", "@cf/baai/bge-reranker-base-v2"}:
        kind = output_kind = "reranking"
    return listing(
        PROVIDER,
        "Cloudflare Workers AI",
        URL,
        key,
        charges(task, prices, page),
        kind=kind,
        inputs=[input_kind],
        outputs=[output_kind],
    )


def parse(body: bytes) -> list[Offering]:
    # The summary rounds token prices and includes older models. Require the
    # exact ID on an individual model page for every supported charge.
    result = []
    text = body.decode().replace("\r\n", "\n")
    images: dict[str, str | None] = {}
    for page in text.split("\n---\n"):
        if "\nModel ID\n" not in page:
            continue
        match = CARD.search(page)
        if not match or page.count("\nModel ID\n") != 1:
            raise ValueError("Ambiguous Workers AI model identifier")
        task, key = match.groups()
        if task == "Text-to-Image" and key in IMAGE_MODELS:
            if key in images:
                raise ValueError("Duplicate Workers AI image card")
            if "| Unit Pricing |" in page:
                (images[key],) = PRICE.findall(page)
            else:
                images[key] = None
            continue
        if task not in TASKS or "| Unit Pricing |" not in page:
            continue
        result.append(model(task, key, page))
    if not {"chat", "embedding", "speech", "transcription"} <= {
        m.model_type for m in result
    }:
        raise ValueError("Incomplete Workers AI model cards")
    for key, rates in image_prices(text, images).items():
        has_input = any(rate.direction == "input" for rate in rates)
        result.append(
            listing(
                PROVIDER,
                "Cloudflare Workers AI",
                URL,
                key,
                rates,
                kind="image",
                inputs=["text", "image"] if has_input else ["text"],
                outputs=["image"],
            )
        )
    return result


feed = ProviderFeed(
    PROVIDER, "Cloudflare Workers AI pricing", URL, parse, pricing_only=True, revision=3
)
