"""Xiaomi MiMo overseas pay-as-you-go prices, isolated from RMB and Token Plan."""

import re
from decimal import Decimal
from xml.etree import ElementTree as xml

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Multiplier, Rate
from ..feeds import ProviderFeed
from ..listings import listing, tokens
from .tables import tier, usd, variant

URL = "https://mimo.mi.com/docs/en-US/price/pay-as-you-go.md"
LANGUAGE = [
    "Inference Type",
    "Model Name",
    "Input (Cache Hit)",
    "Input (Cache Miss)",
    "Output",
]
REALTIME = "Real-time API"
BATCH = "Batch API"


def cell_text(cell: xml.Element) -> str:
    return "".join(cell.itertext()).strip().removeprefix("**").removesuffix("**")


def rows(table: str, header: list[str]) -> list[list[str]]:
    # The Markdown uses XML-compatible table fragments. Only the first
    # column can span rows (the inference type, never a shared price).
    try:
        root = xml.fromstring(table)
    except xml.ParseError as exc:
        raise ValueError("Malformed MiMo table") from exc
    if [cell_text(cell) for cell in root.findall("thead/tr/th")] != header:
        raise ValueError("Unknown MiMo price columns")
    result: list[list[str]] = []
    remaining = 0
    for tr in root.findall("tbody/tr"):
        cells = tr.findall("td")
        row = [cell_text(c) for c in cells]
        if remaining:
            row.insert(0, result[-1][0])
            remaining -= 1
        elif cells:
            remaining = int(cells[0].get("rowspan", "1")) - 1
        if len(row) != len(header) or remaining < 0:
            raise ValueError("Incomplete MiMo price row")
        result.append(row)
    if remaining or not result:
        raise ValueError("Missing MiMo prices")
    return result


def model_id(cell: str) -> str:
    match = re.fullmatch(r"`(mimo-[a-z0-9.-]+)`", cell)
    if not match:
        raise ValueError("Expected a MiMo API ID")
    return match[1]


def web_search(table: str) -> Rate:
    (fee,) = [
        price
        for name, price, _ in rows(table, ["Service Item", "Price", "Description"])
        if name == "Overseas Internet Connectivity Service"
    ]
    if not fee.endswith(" /1000 times"):
        raise ValueError("Unexpected MiMo search unit")
    return Rate(
        modality="web_search",
        direction="request",
        unit="search",
        quantity=1000,
        price=usd(fee.removesuffix(" /1000 times")),
    )


type Charges = tuple[Decimal, Decimal, Decimal]


def chat(key: str, base: Charges, batch: Charges | None, search: Rate) -> Offering:
    hit, miss, output = base
    rates = tokens(miss, output, CacheCost(read=hit))
    multipliers = []
    if batch:
        # Represent a uniform discount the same way as an equivalent
        # directory tariff. Otherwise preserve every published amount.
        factor = batch[1] / miss if miss else None
        if factor is not None and tuple(v * factor for v in base) == batch:
            multipliers.append(Multiplier.text(when=tier("batch"), factor=factor))
        else:
            variant(rates, tier("batch"), batch[1], batch[2], CacheCost(read=batch[0]))
    return listing(
        "xiaomi", "Xiaomi", URL, key, [*rates, search], multipliers=multipliers
    )


def language(table: str, search: Rate) -> list[Offering]:
    prices: dict[str, Charges] = {}
    batch: dict[str, Charges] = {}
    for mode, model, hit, miss, output in rows(table, LANGUAGE):
        key = model_id(model)
        costs = usd(hit), usd(miss), usd(output)
        if mode == REALTIME and key not in prices:
            prices[key] = costs
        elif mode == BATCH and key in prices and key not in batch:
            batch[key] = costs
        else:
            raise ValueError("Unexpected MiMo inference type or model")
    if not batch:
        raise ValueError("Missing MiMo Batch rates")
    return [chat(key, base, batch.get(key), search) for key, base in prices.items()]


def speech(table: str, text: str) -> list[Offering]:
    result: list[Offering] = []
    for label, cost in rows(table, ["Model Name", "Input audio duration"]):
        key = model_id(label)
        if not key.endswith("-asr") or not cost.endswith(" /h"):
            raise ValueError("Unknown MiMo transcription rate")
        rate = Rate(
            modality="audio",
            direction="input",
            unit="hour",
            quantity=1,
            price=usd(cost.removesuffix(" /h")),
        )
        result.append(
            listing(
                "xiaomi",
                "Xiaomi",
                URL,
                key,
                [rate],
                kind="transcription",
                inputs=["audio"],
                outputs=["text"],
            )
        )
    free = re.search(
        r"^Free for a limited time: (.+)$",
        text.partition("**TTS Series**")[2],
        re.MULTILINE,
    )
    if not free:
        raise ValueError("Check MiMo speech promotion")
    for code in free[1].strip().split(", "):
        key = model_id(code)
        if not re.fullmatch(r"mimo-v[0-9.]+-tts(?:-voiceclone|-voicedesign)?", key):
            raise ValueError("Unknown MiMo TTS model")
        # The speech endpoint reports prompt and completion tokens.
        result.append(
            listing(
                "xiaomi",
                "Xiaomi",
                URL,
                key,
                tokens(Decimal(0), Decimal(0)),
                kind="speech",
                inputs=["text"],
                outputs=["audio"],
            )
        )
    return result


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    if (
        "Overseas: dollar / M tokens" not in text
        or "Cache Write: Limited-time Free" not in text
    ):
        raise ValueError("Check MiMo currency, token units and cache terms")
    _, overseas = text.split("### Overseas Pricing of the Model")
    models, plugins = overseas.split("### Pricing for Web Search Plugins")
    language_table, audio_table = re.findall(r"<table>.*?</table>", models, re.DOTALL)
    (plugin_table,) = re.findall(r"<table>.*?</table>", plugins, re.DOTALL)
    return [
        *language(language_table, web_search(plugin_table)),
        *speech(audio_table, models),
    ]


feed = ProviderFeed("xiaomi", "Xiaomi MiMo pricing", URL, parse, pricing_only=True)
