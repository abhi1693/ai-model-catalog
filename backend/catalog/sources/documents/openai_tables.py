"""Normalize OpenAI's grouped tables without inferring tiers or model aliases."""

import re
from collections.abc import Iterator

from .tables import tables

GROUP = re.compile(
    r"^### (?:Grouped )?Pricing Table data\s*\n((?:\|[^\n]+\n?)+)", re.MULTILINE
)
CATEGORY = [
    "Category",
    "Model",
    "Input",
    "Output",
    "Cached input",
    "30m write",
    "12h write",
]
INPUT_ONLY = {"Embedding", "Moderation"}
COLUMNS = ["input", "output", "cached input", "30m write", "12h write"]
LONG = [
    "Model",
    *(f"{size} context {field}" for size in ("Short", "Long") for field in COLUMNS),
]


def grouped(text: str) -> Iterator[tuple[str, list[str], list[list[str]]]]:
    for match in GROUP.finditer(text):
        previous = text[: match.start()].rstrip().splitlines()
        section = previous[-1].strip() if previous else ""
        table = next(tables(match[1]), None)
        if not table:
            raise ValueError("Empty grouped pricing table")
        _, header, rows = table
        yield section, header, rows


def context_rows(rows: list[list[str]], width: int) -> Iterator[list[str]]:
    """Join explicit short/long pairs by category and API ID, never by position."""
    prices: dict[tuple[str, str], dict[str, list[str]]] = {}
    for category, label, *cells in rows:
        if len(cells) + 2 != width:
            raise ValueError("Invalid specialized price row")
        if category in INPUT_ONLY:
            continue
        match = re.fullmatch(r"([a-z0-9._-]+)(?: \((short|long) context\))?", label)
        if not match:
            raise ValueError("Invalid specialized model ID")
        category = re.sub(r'^<a id="[^"]+"></a>', "", category)
        rates = prices.setdefault((category, match[1]), {})
        context = match[2] or "flat"
        if context in rates:
            raise ValueError("Duplicate specialized model price")
        # Fast has no cache-write columns. Never inherit the Standard writes.
        rates[context] = cells + ["-"] * (len(COLUMNS) - len(cells))
    for (_, key), rates in prices.items():
        if rates.keys() == {"flat"}:
            yield [key, *rates["flat"], *(["-"] * len(COLUMNS))]
        elif rates.keys() == {"short", "long"}:
            yield [key, *rates["short"], *rates["long"]]
        else:
            raise ValueError("Unmatched specialized context price")


def specialized(text: str) -> Iterator[tuple[str, list[str], list[list[str]]]]:
    _, marker, section = text.partition("Specialized models")
    if marker and "Prices per 1M tokens." not in section.partition("###")[0]:
        raise ValueError("Unknown specialized token unit")
    standard: set[str] = set()
    headers = {"Standard": CATEGORY, "Fast": CATEGORY[:5]}
    for speed, header, rows in grouped(text):
        if "Category" not in header:
            continue
        if header != headers.get(speed):
            raise ValueError("Unknown specialized pricing tier")
        normalized = list(context_rows(rows, len(header)))
        keys = {row[0] for row in normalized}
        if speed == "Standard":
            standard.update(keys)
        elif not keys <= standard or any(row[0] in INPUT_ONLY for row in rows):
            raise ValueError("Missing specialized standard price")
        yield f"{speed} pricing data", LONG, normalized
