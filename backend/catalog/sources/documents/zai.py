"""Z.ai international API prices, including the older tables in the accordion."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Rate
from ..feeds import ProviderFeed
from ..listings import listing, tokens
from .tables import tables, usd

URL = "https://docs.z.ai/guides/overview/pricing.md"
TOKEN_HEADER = ["Model", "Input", "Cached Input", "Cached Input Storage", "Output"]


def amount(cell: str) -> Decimal:
    return Decimal(0) if cell == "Free" else usd(cell)


def chat(row: list[str]) -> Offering:
    label, incoming, read, storage, outgoing = row
    # Z.ai prints the API codes in uppercase on the price card. Do not
    # derive IDs from qualifying text, display names or partner offerings.
    if not re.fullmatch(r"GLM-[A-Za-z0-9.-]+", label):
        raise ValueError("Unrecognized Z.ai model code")
    cache = None
    if read not in {"-", r"\\"} or storage != read:
        if storage not in {"Free", "Limited-time Free"}:
            raise ValueError("Unrecognized Z.ai cache storage terms")
        cache = CacheCost(read=amount(read), storage=Decimal(0))
    return listing(
        "zai",
        "Z.ai",
        URL,
        label.lower(),
        tokens(amount(incoming), amount(outgoing), cache),
        name=label,
    )


def image_rate(price: str) -> Offering:
    rate = Rate(
        modality="image",
        direction="output",
        unit="image",
        quantity=1,
        price=amount(price),
    )
    return listing(
        "zai",
        "Z.ai",
        URL,
        "glm-image",
        [rate],
        name="GLM-Image",
        kind="image",
        inputs=["text"],
        outputs=["image"],
    )


def parse(body: bytes) -> list[Offering]:
    text = re.sub(r"^> ?", "", body.decode(), flags=re.MULTILINE)
    if "All prices are in USD." not in text:
        raise ValueError("Missing Z.ai currency")
    result: list[Offering] = []
    latest = False
    for section in re.split(r"^### ", text, flags=re.MULTILINE)[1:]:
        title, _, content = section.partition("\n")
        image = title == "Image Generation Models"
        if not image and title not in {"Latest Models", "Text Models", "Vision Models"}:
            continue
        unit = "image" if image else "1M tokens"
        if not content.lstrip().startswith(f"Prices per {unit}."):
            raise ValueError("Unexpected Z.ai billing unit")
        ((_, header, rows),) = tables(content)
        if header != (["Model", "Price"] if image else TOKEN_HEADER):
            raise ValueError("Unexpected Z.ai columns")
        if image:
            # CogView's published family name is not a dated API ID.
            result.extend(
                image_rate(price) for label, price in rows if label == "GLM-Image"
            )
        else:
            result.extend(chat(row) for row in rows)
            latest |= title == "Latest Models"
    if not latest:
        raise ValueError("Missing current Z.ai prices")
    return result


feed = ProviderFeed("zai", "Z.ai pricing", URL, parse, pricing_only=True)
