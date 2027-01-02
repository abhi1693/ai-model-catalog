"""Read only the structured, public facts in provider Markdown tables."""

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

from ...schemas.pricing import CacheCost, Condition, Rate, RateOverride
from ..listings import decimal, tokens


def tables(text: str) -> Iterator[tuple[str, list[str], list[list[str]]]]:
    heading = ""
    header: list[str] = []
    rows: list[list[str]] = []
    for line in [*text.splitlines(), ""]:
        if line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line[1:-1].split("|")]
            if not header:
                header = cells
            elif not all(re.fullmatch(r":?-+:?", c) for c in cells):
                rows.append(cells)
        else:
            if header and rows:
                yield heading, header, rows
            header = []
            rows = []
            if line.startswith("#"):
                heading = line.lstrip("# ").strip()


def usd(cell: str) -> Decimal:
    value = re.fullmatch(
        r"\\?\$([0-9]+(?:\.[0-9]+)?)(?: USD)?(?: / MTok)?(?:<sup>\d+</sup>)?", cell
    )
    if not value:
        raise ValueError("Expected an exact USD price")
    return decimal(value[1])


def optional(cell: str) -> Decimal | None:
    return None if cell in {"", "-", "—", "N/A"} else usd(cell)


def limit(cell: str) -> int | None:
    number = re.fullmatch(r"(?:MAXIMUM: )?([0-9,]+)([KM]?)", cell)
    return (
        int(number[1].replace(",", "")) * {"K": 1000, "M": 1_000_000, "": 1}[number[2]]
        if number
        else None
    )


def variant(
    rates: list[Rate],
    when: Condition,
    incoming: Decimal,
    outgoing: Decimal,
    cache: CacheCost | None,
    *,
    reasoning: bool = False,
) -> None:
    """A tier replaces the entire pair, including missing cache entries."""
    rates[0].overrides.append(
        RateOverride(when=when, price=incoming, cache=cache, replace_cache=True)
    )
    rates[1].overrides.append(
        RateOverride(
            when=when, price=outgoing, reasoning=outgoing if reasoning else None
        )
    )


def pair(
    incoming: Decimal,
    outgoing: Decimal,
    cache: CacheCost | None,
    *,
    reasoning: bool = False,
) -> list[Rate]:
    rates = tokens(incoming, outgoing, cache)
    if reasoning:
        rates[1].reasoning = outgoing
    return rates


def tier(name: str) -> Condition:
    if name == "standard":
        return {}
    if name == "batch":
        return {"batch": {"equals": True}}
    return {"service_tier": {"equals": name}}


def china_weekday_peak(intervals: str) -> Condition:
    """UTC weekday windows excluding Chinese public holidays."""
    windows = []
    for interval in intervals.split(" and "):
        start, end = interval.split(" - ")
        if start >= end:
            raise ValueError("Invalid peak interval")
        windows.append(
            {"all": [{"utc_hours": {"gte": start}}, {"utc_hours": {"lt": end}}]}
        )
    return {
        "utc_days": {"in": ["mon", "tue", "wed", "thu", "fri"]},
        "not": {"holiday": {"equals": "CN"}},
        "any": windows,
    }


def starting_at(instant: datetime) -> Condition:
    """Inclusive start expressed at the minute precision of UTC conditions."""
    if instant.tzinfo is None:
        raise ValueError("Expected an offset and a whole-minute price change")
    start = instant.astimezone(UTC)
    if start.second or start.microsecond:
        raise ValueError("Expected a whole-minute price change")
    date = start.date().isoformat()
    return {
        "any": [
            {"date": {"gt": date}},
            {"date": {"equals": date}, "utc_hours": {"gte": start.strftime("%H:%M")}},
        ]
    }
