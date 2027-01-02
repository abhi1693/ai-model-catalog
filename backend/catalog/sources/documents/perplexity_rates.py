"""Perplexity publishes separate rate cards for Agent and Orchestrator."""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Rate
from ...schemas.snapshots import Notice
from .tables import pair, variant

NUMBER = r"[0-9]+(?:\.[0-9]+)?"
MODEL = r"[a-z0-9.-]+/[a-z0-9.-]+"
DATE = r"[A-Z][a-z]+ \d{1,2}, \d{4}"


def identity(code: str) -> str:
    match = re.fullmatch(rf"`({MODEL})`", code)
    if not match:
        raise ValueError("Expected a namespaced Perplexity model ID")
    return match[1]


class Band(NamedTuple):
    base: Decimal
    extended: Decimal
    above: int | None = None


def band(cell: str) -> Band:
    if re.fullmatch(NUMBER, cell):
        return Band(Decimal(cell), Decimal(cell))
    match = re.fullmatch(
        rf"({NUMBER}) \(([≤<])([1-9]\d*)k\) ({NUMBER}) \(([>≥])\3k\)",
        cell.replace(r"\<", "<"),
    )
    if not match or (match[2], match[5]) not in {("≤", ">"), ("<", "≥")}:
        raise ValueError("Invalid Perplexity context ranges")
    # The catalog stores the last integer in the cheaper band.
    return Band(
        Decimal(match[1]),
        Decimal(match[4]),
        int(match[3]) * 1000 - int(match[2] == "<"),
    )


def read_rate(cell: str, incoming: Band) -> Band:
    if discount := re.fullmatch(r"(\d{1,2})% off input", cell):
        factor = 1 - Decimal(discount[1]) / 100
        return Band(incoming.base * factor, incoming.extended * factor, incoming.above)
    return band(cell)


def token_rates(
    incoming: Band, outgoing: Band, read: Band, write: Band, *, reasoning: bool
) -> list[Rate]:
    cutoffs = {
        b.above for b in (incoming, outgoing, read, write) if b.above is not None
    }
    rates = pair(
        incoming.base,
        outgoing.base,
        CacheCost(read=read.base, write=write.base),
        reasoning=reasoning,
    )
    if cutoffs:
        (threshold,) = cutoffs
        variant(
            rates,
            {"context": {"gt": threshold}},
            incoming.extended,
            outgoing.extended,
            CacheCost(read=read.extended, write=write.extended),
            reasoning=reasoning,
        )
    return rates


def day(label: str) -> date:
    return datetime.strptime(label, "%B %d, %Y").date()


def expire_promotions(text: str, models: list[Offering]) -> None:
    by_key = {m.upstream_id: m for m in models}
    for line in text.splitlines():
        if "rates apply through" not in line:
            continue
        match = re.search(rf"rates apply through ({DATE})\.", line)
        keys = re.findall(rf"`({MODEL})`", line)
        if not match or not keys:
            raise ValueError("Invalid Perplexity promotion")
        for key in keys:
            item = by_key.get(key)
            if not item or not item.tariff:
                raise ValueError("Missing model for Perplexity promotion")
            item.tariff.effective_until = day(match[1]) + timedelta(days=1)


def sunsets(text: str) -> dict[str, Notice | None]:
    result: dict[str, Notice | None] = {}
    for first, second, until in re.findall(
        rf"`({MODEL})` and `({MODEL})` are deprecated\. They sunset on ({DATE}),", text
    ):
        for key in (first, second):
            result[key] = Notice(retirement=day(until))
    return result
