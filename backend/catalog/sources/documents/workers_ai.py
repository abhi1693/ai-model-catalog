"""Exact prices on Cloudflare's Workers AI model cards, before account credits."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Rate, RateOverride
from ..feeds import ProviderFeed
from ..listings import MILLION, listing, tokens
from .tables import tables, usd

PROVIDER = "cloudflare-workers-ai"
URL = "https://developers.cloudflare.com/workers-ai/llms-full.txt"
CARD = re.compile(
    r"^([^•\n]+) • .+\n\nModel ID\n\n`(@cf/[\w.-]+/[\w.-]+)` Copy$", re.MULTILINE
)
PRICE = re.compile(r"^\| Unit Pricing \| ([^|\n]+) \|$", re.MULTILINE)
KLEIN = {
    "@cf/black-forest-labs/flux-2-klein-4b",
    "@cf/black-forest-labs/flux-2-klein-9b",
}
IMAGE_PRICE = re.compile(
    r"(\$\S+) per first MP \(1024x1024\) <br> (\$\S+) per subsequent MP "
    r"<br> (\$\S+) per input image MP"
)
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


def image_rates(cell: str) -> list[Rate]:
    match = IMAGE_PRICE.fullmatch(cell)
    if not match:
        raise ValueError("Unrecognized Workers AI image charges")
    first, extra, incoming = map(usd, match.groups())
    return [
        Rate(
            modality="image",
            direction="input",
            unit="megapixel",
            quantity=1,
            price=incoming,
        ),
        Rate(
            modality="image",
            direction="output",
            unit="megapixel",
            quantity=1,
            minimum=Decimal(1),
            price=first,
            additional_unit_price=extra if extra != first else None,
        ),
    ]


def image_models(text: str, keys: set[str]) -> list[Offering]:
    # These cards link to the full platform table instead of stating unit prices.
    if not keys:
        return []
    section = text.partition("\n## Image model pricing\n")[2].split("\n## ", 1)[0]
    note = next(
        (line for line in section.splitlines() if all(key in line for key in KLEIN)), ""
    )
    if (
        " 1 MP minimum." not in note
        or "Output above 1 MP and input images are billed proportionally per MP."
        not in note
    ):
        raise ValueError("Unrecognized Workers AI image minimum or rounding")
    ((_, header, rows),) = tables(section)
    if header != ["Model", "Price in Tokens", "Price in Neurons"]:
        raise ValueError("Unrecognized Workers AI image pricing table")
    models = []
    for key, cell, _ in rows:
        if key not in keys:
            continue
        models.append(
            listing(
                PROVIDER,
                "Cloudflare Workers AI",
                URL,
                key,
                image_rates(cell),
                kind="image",
                inputs=["text", "image"],
                outputs=["image"],
            )
        )
    if sorted(m.upstream_id for m in models) != sorted(keys):
        raise ValueError("Missing or duplicate Workers AI image pricing")
    return models


def parse(body: bytes) -> list[Offering]:
    # The summary rounds token prices and includes older models. Require the
    # exact ID on an individual model page for every supported charge.
    result = []
    text = body.decode().replace("\r\n", "\n")
    images: set[str] = set()
    for page in text.split("\n---\n"):
        if "\nModel ID\n" not in page:
            continue
        match = CARD.search(page)
        if not match or page.count("\nModel ID\n") != 1:
            raise ValueError("Ambiguous Workers AI model identifier")
        task, key = match.groups()
        if task == "Text-to-Image" and key in KLEIN:
            if key in images:
                raise ValueError("Duplicate Workers AI image card")
            images.add(key)
            continue
        if task not in TASKS or "| Unit Pricing |" not in page:
            continue
        result.append(model(task, key, page))
    if not {"chat", "embedding", "speech", "transcription"} <= {
        m.model_type for m in result
    }:
        raise ValueError("Incomplete Workers AI model cards")
    return result + image_models(text, images)


feed = ProviderFeed(
    PROVIDER, "Cloudflare Workers AI pricing", URL, parse, pricing_only=True, revision=2
)
