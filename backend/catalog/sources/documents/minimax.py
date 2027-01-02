"""MiniMax international pay-as-you-go prices, separate from plans and China."""

import re
from decimal import Decimal
from typing import NamedTuple

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Multiplier, Rate
from ..feeds import ProviderFeed
from ..listings import MILLION, listing, tokens
from .tables import china_weekday_peak, tables, usd, variant

URL = "https://platform.minimax.io/docs/pricing/overview.md"
TOKEN_HEADER = [
    "Model",
    "Input $ / M tokens",
    "Output $ / M tokens",
    "Prompt caching Read $ / M tokens",
]


class Prices(NamedTuple):
    incoming: Decimal
    outgoing: Decimal
    read: Decimal

    def charges(self) -> tuple[Decimal, Decimal, CacheCost]:
        return self.incoming, self.outgoing, CacheCost(read=self.read)


def prices(cells: list[str]) -> Prices:
    # The first amount in a discounted cell is struck through.
    incoming, outgoing, read = [usd(re.sub(r"^~~\$[\d.]+~~ ", "", v)) for v in cells]
    return Prices(incoming, outgoing, read)


def regional(rows: list[list[str]]) -> dict[str, list[Rate]]:
    models: dict[str, list[Rate]] = {}
    us = {}
    for label, *cells in rows:
        key, _, more = label.partition(" ")
        if key == "MiniMax-M3" or not re.fullmatch(r"MiniMax-[A-Za-z0-9.-]+", key):
            raise ValueError("Invalid MiniMax model code")
        if not more and key not in models:
            models[key] = tokens(*prices(cells).charges())
        elif more == "US Hosting (by partners)" and key not in us:
            us[key] = prices(cells)
        else:
            raise ValueError("Unexpected MiniMax hosting option")
    for key, price in us.items():
        if key not in models:
            raise ValueError("Missing MiniMax base price for US hosting")
        variant(models[key], {"region": {"equals": "us"}}, *price.charges())
    return models


def scheduled(text: str, rows: list[list[str]]) -> list[Rate]:
    peak = re.search(
        r"Peak is (\d\d:\d\d–\d\d:\d\d(?: and \d\d:\d\d–\d\d:\d\d)*) UTC Monday through Friday \(excluding Chinese public holidays\)",
        text,
    )
    bands = {label: prices(cells) for label, *cells in rows}
    if (
        not peak
        or len(rows) != 2
        or set(bands) != {"DeepSeek-Flash (Peak)", "DeepSeek-Flash (Off-peak)"}
    ):
        raise ValueError("Unsupported MiniMax peak schedule")
    when = china_weekday_peak(peak[1].replace("–", " - "))
    rates = tokens(*bands["DeepSeek-Flash (Off-peak)"].charges())
    variant(rates, when, *bands["DeepSeek-Flash (Peak)"].charges())
    return rates


def legacy(rows: list[list[str]]) -> dict[str, Prices]:
    result = {}
    for label, *cells in rows:
        m = re.fullmatch(
            r"MiniMax-M3 ([≤>]) 512k input tokens\*?(?: Permanent \d+% off)?", label
        )
        if not m:
            raise ValueError("Unknown MiniMax prompt band")
        result[m[1]] = prices(cells)
    if len(rows) != 2 or set(result) != {"≤", ">"}:
        raise ValueError("Incomplete MiniMax prompt rates")
    return result


def priority(standard: dict[str, Prices], faster: dict[str, Prices]) -> Multiplier:
    # A factor can combine with the long-prompt override only when the
    # published rates confirm it for every charge in both prompt bands.
    factor = Decimal("1.5")
    for band, normal in standard.items():
        if tuple(v * factor for v in normal) != faster[band]:
            raise ValueError("MiniMax Priority charges no longer scale together")
    return Multiplier.text(when={"service_tier": {"equals": "priority"}}, factor=factor)


def audio(rows: list[list[str]]) -> list[Offering]:
    models: dict[str, Offering] = {}
    for operation, labels, cell in rows:
        cost, _, unit = cell.partition(" / ")
        speech = operation in {"Synchronous Text to Speech", "Async Text to Speech"}
        if speech and unit == "M characters":
            rate = Rate(
                modality="text",
                direction="input",
                unit="character",
                quantity=MILLION,
                price=usd(cost),
            )
        elif operation == "Speech to Text" and unit == "hour":
            rate = Rate(
                modality="audio",
                direction="input",
                unit="hour",
                quantity=1,
                price=usd(cost),
            )
        else:
            raise ValueError("Unknown MiniMax audio billing unit")
        for key in labels.split(" / "):
            if not re.fullmatch(
                r"speech-[a-z0-9.-]+" if speech else r"asr-[0-9.]+", key
            ):
                raise ValueError("Invalid MiniMax speech ID")
            model = listing(
                "minimax",
                "MiniMax",
                URL,
                key,
                [rate],
                kind="speech" if speech else "transcription",
                inputs=["text" if speech else "audio"],
                outputs=["audio" if speech else "text"],
            )
            if models.setdefault(key, model) != model:
                raise ValueError("Conflicting MiniMax audio rates")
    return list(models.values())


def parse(body: bytes) -> list[Offering]:
    text = re.sub(r"^(?:> ?)+", "", body.decode(), flags=re.MULTILINE)
    text = re.sub(r"\\([$_*])", r"\1", text.replace("**", "")).replace("[tab] ", "### ")
    groups = {}
    audio_rows = []
    search = None
    for title, header, rows in tables(text):
        if title in {"Official Models", "Third-Party Models", "Standard", "Priority*"}:
            if header != TOKEN_HEADER or title in groups:
                raise ValueError("Unexpected MiniMax token columns")
            groups[title] = rows
        elif header == ["API", "Model", "Price"]:
            audio_rows.extend(rows)
        elif header == ["Server Tool", "Description", "Price"]:
            for tool, _, price in rows:
                if tool == "web_search":
                    if search is not None or not price.endswith(" / request"):
                        raise ValueError("Unexpected MiniMax search price")
                    search = usd(price.removesuffix(" / request"))
    if search is None or len(groups) != 4:
        raise ValueError("Incomplete MiniMax price list")
    models = regional(groups["Official Models"])
    models["DeepSeek-Flash"] = scheduled(text, groups["Third-Party Models"])
    normal = legacy(groups["Standard"])
    m3 = tokens(*normal["≤"].charges())
    variant(m3, {"context": {"gt": 512000}}, *normal[">"].charges())
    models["MiniMax-M3"] = m3
    faster = priority(normal, legacy(groups["Priority*"]))
    result = audio(audio_rows)
    if {m.model_type for m in result} != {"speech", "transcription"}:
        raise ValueError("Missing MiniMax audio prices")
    for key, rates in models.items():
        rates.append(
            Rate(
                modality="web_search",
                direction="request",
                unit="search",
                quantity=1000,
                price=search * 1000,
            )
        )
        result.append(
            listing(
                "minimax",
                "MiniMax",
                URL,
                key,
                rates,
                multipliers=[faster] if key == "MiniMax-M3" else [],
            )
        )
    return result


feed = ProviderFeed("minimax", "MiniMax pricing", URL, parse, pricing_only=True)
