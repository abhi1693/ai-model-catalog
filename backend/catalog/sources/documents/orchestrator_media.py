"""Pricing tables for Perplexity Orchestrator image and video generation."""

import re
from decimal import Decimal

from ...schemas.pricing import CacheCost, Rate, RateOverride
from ..listings import MILLION
from .perplexity_rates import NUMBER, identity
from .tables import tables, usd

OUTPUT = ["Model", "Output", "Price"]
TOKENS = ["Model", "Usage tier", r"Input (\$/1M)", r"Output (\$/1M)"]
READ = r"Cache read (\$/1M)"
REASONING = r"Reasoning (\$/1M)"


def code(label: str, kind: str) -> str:
    root = "https://docs.perplexity.ai/docs/orchestrator/"
    suffix = f"]({root}{kind}-generation)"
    if not label.startswith("[") or not label.endswith(suffix):
        raise ValueError("Unexpected Orchestrator model link")
    return identity(label[1 : -len(suffix)])


def amount(cell: str) -> Decimal:
    if not re.fullmatch(NUMBER, cell):
        raise ValueError("Invalid image token price")
    return Decimal(cell)


def images(text: str) -> dict[str, list[Rate]]:
    result: dict[str, list[Rate]] = {}
    (_, standard, openai), (_, reasoning, google), (_, output, flat) = tables(text)
    if (
        standard != [*TOKENS, READ]
        or reasoning != [*TOKENS, REASONING, READ]
        or output != OUTPUT
    ):
        raise ValueError("Unknown Orchestrator image units")
    for namespace, rows, header in (
        ("openai", openai, standard),
        ("google", google, reasoning),
    ):
        for row in rows:
            label, access, incoming, outgoing, *other, read = row
            key = code(label, "image")
            if (
                len(row) != len(header)
                or not key.startswith(namespace + "/")
                or key in result
                or not re.fullmatch(r"Tier \d+", access)
            ):
                raise ValueError("Invalid Orchestrator image row")
            result[key] = [
                Rate(
                    modality="text",
                    direction="input",
                    quantity=MILLION,
                    price=amount(incoming),
                    cache=CacheCost(read=amount(read)),
                ),
                Rate(
                    modality="image",
                    direction="output",
                    quantity=MILLION,
                    price=amount(outgoing),
                    reasoning=amount(other[0]) if other else None,
                ),
            ]
    for label, size, cost in flat:
        key = code(label, "image")
        if (
            key in result
            or not key.startswith("bytedance/")
            or size != "Image, `2k`"
            or not cost.endswith(" per image")
        ):
            raise ValueError("Unknown Orchestrator flat image charge")
        result[key] = [
            Rate(
                modality="image",
                direction="output",
                unit="image",
                quantity=1,
                price=usd(cost.removesuffix(" per image")),
            )
        ]
    return result


def video_rate(prices: dict[str, Decimal]) -> Rate:
    # https://docs.perplexity.ai/docs/orchestrator/video-generation
    if prices.keys() != {"720p", "1080p"}:
        raise ValueError("Incomplete video resolution table")
    return Rate(
        modality="video",
        direction="output",
        unit="second",
        quantity=1,
        price=prices["720p"],
        require_match=True,
        overrides=[
            RateOverride(
                when={
                    "resolution": {"equals": resolution},
                    "duration": {"in": [4, 6, 8, 12, 30]},
                },
                price=prices[resolution],
            )
            for resolution in ("720p", "1080p")
        ],
    )


def videos(text: str) -> dict[str, Rate]:
    ((_, header, rows),) = tables(text)
    if header != OUTPUT:
        raise ValueError("Unknown Orchestrator video units")
    models: dict[str, dict[str, Decimal]] = {}
    for label, output, cost in rows:
        key = code(label, "video")
        prices = models.setdefault(key, {})
        resolution = output.removeprefix("Video, ")
        if (
            not key.startswith("bytedance/seedance-")
            or not output.startswith("Video, ")
            or resolution in prices
            or not cost.endswith(" per second")
        ):
            raise ValueError("Invalid Orchestrator video row")
        prices[resolution] = usd(cost.removesuffix(" per second"))
    return {key: video_rate(prices) for key, prices in models.items()}
