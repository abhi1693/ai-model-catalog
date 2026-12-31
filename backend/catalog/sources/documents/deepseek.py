"""DeepSeek's public model/version matrix and weekday windows in UTC."""

import re

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Condition, Rate
from ..feeds import ProviderFeed
from ..listings import listing
from .tables import limit, pair, tables, usd, variant

URL = "https://api-docs.deepseek.com/quick_start/pricing.md"


def peak_hours(text: str) -> Condition:
    match = re.search(
        r"Peak hours are (\d\d:\d\d - \d\d:\d\d(?: and \d\d:\d\d - \d\d:\d\d)*) UTC, Monday through Friday, excluding Chinese public holidays\.",
        text,
    )
    if not match:
        raise ValueError("Unrecognized peak schedule")
    windows = []
    for interval in match[1].split(" and "):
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


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    when = peak_hours(text)
    result = []
    for _, header, rows in tables(text):
        if header[:3] != ["MODEL"] * 3:
            continue
        for i, label in enumerate(header[3:], start=3):
            key = re.sub(r"\([0-9]+\)$", "", label)
            if not re.fullmatch(r"[a-z0-9.-]+", key):
                raise ValueError("Invalid DeepSeek ID")
            info = {r[0]: r[i] for r in rows if r[0] == r[1]}
            costs = {
                (r[1], r[2]): usd(r[i]) for r in rows if r[0].startswith("PRICING")
            }
            rates: list[Rate] = []
            for period in ("OFF-PEAK", "PEAK"):
                incoming = costs["1M INPUT TOKENS / (CACHE MISS)", period]
                outgoing = costs["1M OUTPUT TOKENS", period]
                cache = CacheCost(read=costs["1M INPUT TOKENS / (CACHE HIT)", period])
                if period == "OFF-PEAK":
                    rates = pair(incoming, outgoing, cache, reasoning=True)
                else:
                    variant(rates, when, incoming, outgoing, cache, reasoning=True)
            result.append(
                listing(
                    "deepseek",
                    "DeepSeek",
                    URL,
                    key,
                    rates,
                    name=info.get("MODEL VERSION"),
                    context=limit(info.get("CONTEXT LENGTH", "")),
                    output_limit=limit(info.get("MAX OUTPUT", "")),
                )
            )
    return result


feed = ProviderFeed("deepseek", "DeepSeek pricing", URL, parse, pricing_only=True)
