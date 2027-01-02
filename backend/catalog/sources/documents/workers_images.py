"""Read exact USD amounts for current text-to-image cards on Workers AI."""

import re
from decimal import Decimal

from ...schemas.pricing import Rate
from .tables import tables, usd

KLEIN = {
    "@cf/black-forest-labs/flux-2-klein-4b",
    "@cf/black-forest-labs/flux-2-klein-9b",
}
MEGAPIXEL_PRICE = re.compile(
    r"(\$\S+) per first MP \(1024x1024\) <br> (\$\S+) per subsequent MP "
    r"<br> (\$\S+) per input image MP"
)
PER_STEP = "@cf/black-forest-labs/flux-2-dev"
LUCID = "@cf/leonardo/lucid-origin"
IMAGE_MODELS = KLEIN | {
    PER_STEP,
    "@cf/black-forest-labs/flux-1-schnell",
    LUCID,
    "@cf/leonardo/phoenix-1.0",
}
TILE_PRICE = re.compile(r"(\$\S+) per 512x512 tile <br> (\$\S+) per step")
CARD_PRICE = re.compile(r"(\$\S+) per 512 by 512 tile, (\$\S+) per step")
TILE_STEP_PRICE = re.compile(
    r"(\$\S+) per input 512x512 tile, per step <br> "
    r"(\$\S+) per output 512x512 tile, per step"
)


def check_minimum(section: str, key: str) -> None:
    note = next((line for line in section.splitlines() if f"`{key}`" in line), "")
    if (
        " 1 MP minimum." not in note
        or "Output above 1 MP and input images are billed proportionally per MP."
        not in note
    ):
        raise ValueError("Unrecognized Workers AI image minimum or rounding")


def megapixel_rates(cell: str) -> list[Rate]:
    match = MEGAPIXEL_PRICE.fullmatch(cell)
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


def check_card(key: str, card: str, tile: Decimal, step: Decimal) -> None:
    match = CARD_PRICE.fullmatch(card)
    if not match or usd(match[2]) != step:
        raise ValueError("Conflicting Workers AI step price")
    shown = usd(match[1])
    # Only Lucid Origin's card rounds its tile charge to three places.
    if shown != tile and not (
        key == LUCID and shown > 0 and shown == tile.quantize(Decimal("0.001"))
    ):
        raise ValueError("Conflicting Workers AI tile price")


def tile_rates(key: str, cell: str, card: str | None) -> list[Rate]:
    if key == PER_STEP:
        pair = TILE_STEP_PRICE.fullmatch(cell)
        if not pair:
            raise ValueError("Unrecognized Workers AI tile prices per step")
        incoming, outgoing = map(usd, pair.groups())
        return [
            Rate(
                modality="image",
                direction="input",
                unit="tile_512_step",
                quantity=1,
                price=incoming,
            ),
            Rate(
                modality="image",
                direction="output",
                unit="tile_512_step",
                quantity=1,
                price=outgoing,
            ),
        ]
    separate = TILE_PRICE.fullmatch(cell)
    if not separate:
        raise ValueError("Unrecognized Workers AI tile or step price")
    tile, step = map(usd, separate.groups())
    if card is not None:
        check_card(key, card, tile, step)
    return [
        Rate(
            modality="image",
            direction="output",
            unit="tile_512",
            quantity=1,
            price=tile,
        ),
        Rate(modality="image", direction="output", unit="step", quantity=1, price=step),
    ]


def image_prices(text: str, cards: dict[str, str | None]) -> dict[str, list[Rate]]:
    if not cards:
        return {}
    section = text.partition("\n## Image model pricing\n")[2].split("\n## ", 1)[0]
    for key in cards.keys() & KLEIN:
        check_minimum(section, key)
    ((_, header, rows),) = tables(section)
    if header != ["Model", "Price in Tokens", "Price in Neurons"]:
        raise ValueError("Unrecognized Workers AI image pricing table")
    result: dict[str, list[Rate]] = {}
    for key, cell, _ in rows:
        if key not in cards:
            continue
        if key in result:
            raise ValueError("Duplicate Workers AI image pricing")
        result[key] = (
            megapixel_rates(cell) if key in KLEIN else tile_rates(key, cell, cards[key])
        )
    if result.keys() != cards.keys():
        raise ValueError("Missing Workers AI image pricing")
    return result
