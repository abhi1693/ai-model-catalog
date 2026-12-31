"""Mistral links each USD price row to the same document as its API aliases."""

import re
from decimal import Decimal

from ...schemas.pricing import CacheCost, Rate, Tariff
from ..feeds import RateFeed
from ..listings import MILLION, tokens
from .mistral import MODEL_LINK
from .tables import tables

URL = "https://docs.mistral.ai/inference/pricing.md"
HEADER = ["Model", "Input", "Cached input", "Output"]
PRICE = re.compile(
    r"\$(\d+(?:\.\d+)?) (?:\([0-9.]+€\) )?/(M Tokens|1000 Pages|Min|M Chars)"
)


def charge(cell: str) -> tuple[Decimal, str]:
    match = PRICE.fullmatch(cell)
    if not match:
        raise ValueError("Expected a USD amount and a Mistral billing unit")
    return Decimal(match[1]), match[2]


def token_value(cell: str) -> Decimal:
    amount, unit = charge(cell)
    if unit != "M Tokens":
        raise ValueError("Inconsistent Mistral token prices")
    return amount


def rates(incoming: str, cached: str, outgoing: str) -> list[Rate]:
    value, unit = charge(incoming)
    if unit == "M Tokens" and outgoing != "-":
        cache = CacheCost(read=token_value(cached)) if cached != "-" else None
        return tokens(value, token_value(outgoing), cache)
    if cached != "-":
        raise ValueError("Unexpected Mistral cache unit")
    if unit == "1000 Pages":
        rate = Rate(
            modality="document",
            direction="input",
            unit="page",
            price=value,
            quantity=1000,
        )
    elif unit == "Min":
        rate = Rate(
            modality="audio", direction="input", unit="minute", price=value, quantity=1
        )
    else:
        rate = Rate(
            modality="text",
            direction="input",
            unit="character" if unit == "M Chars" else "token",
            price=value,
            quantity=MILLION,
        )
    result = [rate]
    if outgoing != "-":
        result.append(
            Rate(
                modality="text",
                direction="output",
                quantity=MILLION,
                price=token_value(outgoing),
            )
        )
    return result


def parse(body: bytes) -> dict[str, Tariff]:
    result: dict[str, Tariff] = {}
    for section, header, entries in tables(body.decode()):
        if header != HEADER or section not in {
            "Generalist models",
            "OCR Models",
            "Audio models",
            "Embedding models",
        }:
            continue
        for label, incoming, cached, outgoing in entries:
            page = re.fullmatch(MODEL_LINK, label)
            # A price without a stated quantity is insufficient evidence.
            if not page or "/" not in incoming:
                continue
            if page[1] in result:
                raise ValueError("Duplicate Mistral rate sheet row")
            result[page[1]] = Tariff(rates=rates(incoming, cached, outgoing))
    return result


feed = RateFeed("mistral", "Mistral pricing", URL, parse)
