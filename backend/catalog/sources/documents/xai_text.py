"""Grok API token rates. Grok Build plan prices are a separate product."""

import re
from decimal import Decimal
from typing import NamedTuple

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Multiplier, Rate
from ..listings import listing
from .tables import limit, pair, tables, tier, usd, variant

TEXT = [
    "Model",
    "Context",
    "Input / 1M tokens",
    "Cached input / 1M tokens",
    "Output / 1M tokens",
]
LABEL = re.compile(
    r"(grok-[a-z0-9.-]+)( \(Beta\))? \(([<≥]) ([1-9]\d*)k prompt tokens\)"
)
BATCH = re.compile(
    r"^\*\*(\d+)% off standard rates\*\*\n+((?:- grok-[a-z0-9.-]+\n?)+)", re.MULTILINE
)


class Model(NamedTuple):
    key: str
    context: int
    threshold: int
    beta: bool


def beta_rate(text: str, key: str, cell: str) -> Decimal:
    discount = re.search(
        rf"\(`{re.escape(key)}`\): Promotional pricing: (\d+)% off list price during the beta",
        text,
    )
    prices = re.fullmatch(r"(\$[\d.]+) \(list price (\$[\d.]+)\)", cell)
    if (
        not discount
        or not prices
        or usd(prices[1]) != usd(prices[2]) * (100 - int(discount[1])) / 100
    ):
        raise ValueError("Unknown Grok beta price")
    return usd(prices[1])


def bands(
    text: str, rows: list[list[str]]
) -> dict[Model, dict[str, tuple[Decimal, Decimal, CacheCost]]]:
    result: dict[Model, dict[str, tuple[Decimal, Decimal, CacheCost]]] = {}
    for label, window, incoming, cached, outgoing in rows:
        match = LABEL.fullmatch(label)
        context = limit(window.upper())
        if not match or not context or context <= int(match[4]) * 1000:
            raise ValueError("Unexpected Grok model or threshold")
        model = Model(match[1], context, int(match[4]) * 1000, bool(match[2]))
        prices = result.setdefault(model, {})
        if match[3] in prices:
            raise ValueError("Duplicate Grok prompt band")
        first, last, hit = [
            beta_rate(text, model.key, cell) if model.beta else usd(cell)
            for cell in (incoming, outgoing, cached)
        ]
        prices[match[3]] = first, last, CacheCost(read=hit)
    if len({m.key for m in result}) != len(result) or any(
        len(p) != 2 for p in result.values()
    ):
        raise ValueError("Unpaired Grok prompt bands")
    return result


def premium(rows: list[list[str]]) -> Decimal:
    cell = next(
        (
            row[2]
            for row in rows
            if row[:2] == ["Token pricing", "Standard rates"] and len(row) == 3
        ),
        "",
    )
    factor = re.fullmatch(r"\*\*(\d+(?:\.\d+)?)x\*\* standard rates", cell)
    if not factor:
        raise ValueError("Unknown Grok premium")
    return Decimal(factor[1])


class Options(NamedTuple):
    batch: dict[str, Decimal]
    priority: Decimal
    us: dict[str, Decimal]
    search: Decimal

    def rules(self, key: str) -> list[Multiplier]:
        rules = [Multiplier.text(when=tier("priority"), factor=self.priority)]
        if key in self.us:
            rules.append(
                Multiplier.text(when={"region": {"equals": "us"}}, factor=self.us[key])
            )
        if key in self.batch:
            rules.append(Multiplier.text(when=tier("batch"), factor=self.batch[key]))
        return rules


def options(text: str) -> Options:
    discounts: dict[str, Decimal] = {}
    batch = text.partition("## Batch API pricing")[2].partition("\n## ")[0]
    for match in BATCH.finditer(batch):
        for entry in match[2].splitlines():
            key = entry.removeprefix("- ")
            if key in discounts or int(match[1]) > 100:
                raise ValueError("Unknown Grok batch discount")
            discounts[key] = 1 - Decimal(match[1]) / 100
    regional: dict[str, Decimal] = {}
    priority = search = None
    for heading, header, rows in tables(text):
        if heading == "Priority processing pricing" and header == [
            "",
            "Standard",
            "Priority",
        ]:
            priority = premium(rows)
        elif heading == "US regional endpoint pricing" and header == [
            "",
            "Global endpoint",
            "US regional endpoint",
        ]:
            factor = premium(rows)
            supported = next((r[-1] for r in rows if r[0] == "Models"), "")
            regional = dict.fromkeys(
                re.findall(r"`(grok-[a-z0-9.-]+)`", supported), factor
            )
        elif heading == "Tool invocation costs" and header == [
            "Tool",
            "Tool Name",
            "Description",
            "Cost / 1k Calls",
        ]:
            for _, tool, _, cost in rows:
                if tool == "`web_search`":
                    search = usd(cost)
    if not discounts or not regional or priority is None or search is None:
        raise ValueError("Incomplete Grok pricing options")
    return Options(discounts, priority, regional, search)


def text_models(
    text: str, url: str, header: list[str], rows: list[list[str]]
) -> list[Offering]:
    if (
        header != TEXT
        or "all tokens in the request" not in text
        or "All prices are in USD" not in text
    ):
        raise ValueError("Unknown Grok text unit or threshold policy")
    config = options(text)
    result = []
    for model, prices in bands(text, rows).items():
        rates = pair(*prices["<"])
        variant(rates, {"context": {"gte": model.threshold}}, *prices["≥"])
        rates.append(
            Rate(
                modality="web_search",
                direction="request",
                unit="search",
                quantity=1000,
                price=config.search,
            )
        )
        result.append(
            listing(
                "xai",
                "xAI",
                url,
                model.key,
                rates,
                context=model.context,
                status="preview" if model.beta else "active",
                multipliers=config.rules(model.key),
            )
        )
    return result
