"""OpenAI token tables. The context threshold applies to the entire request."""

import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import chain
from zoneinfo import ZoneInfo

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Condition, Multiplier, Rate
from ..feeds import ProviderFeed
from ..listings import listing
from .openai_media import media
from .openai_tables import LONG, specialized
from .tables import optional, pair, tables, tier, usd, variant

URL = "https://developers.openai.com/api/docs/pricing.md"
SIMPLE = ["Model", "Input", "Output", "Cached input"]
TIERS = {
    "Standard pricing data": "standard",
    "Fast pricing data": "fast",
    "Ultrafast pricing data": "ultrafast",
    "Batch": "batch",
    "Flex": "flex",
}


def service_tier(name: str) -> Condition:
    # https://developers.openai.com/api/docs/guides/fast-mode
    if name == "fast":
        return {"service_tier": {"in": ["fast", "priority"]}}
    return tier(name)


def charges(cells: list[str]) -> tuple[Decimal, Decimal, CacheCost]:
    writes = {
        ttl: usd(cell)
        for ttl, cell in zip(("30m", "12h"), cells[3:], strict=False)
        if cell != "-"
    }
    return (
        usd(cells[0]),
        usd(cells[1]),
        CacheCost(read=optional(cells[2]), write=writes or None),
    )


# Eligibility is a reviewed allowlist of API IDs. A new display name on the
# rate card cannot silently enable an offer for a different model.
BACKGROUND = {
    "gpt-6.3-astra",
    "gpt-6.2-astra",
    "gpt-6.2-sol",
    "gpt-6.1-terra",
    "gpt-6-luna",
}
ULTRAFAST_PROMO = {"gpt-6.2-astra", "gpt-6.2-sol"}


def windows(text: str) -> list[Multiplier]:
    # https://developers.openai.com/api/docs/guides/background.md
    line = re.search(
        r"For GPT-6\.3 Astra, GPT-6\.2 Astra, GPT-6\.2 Sol, GPT-6\.1 Terra, and GPT-6 Luna, model token rates for \[eligible background requests].*",
        text.replace("‑", "-"),
    )
    if not line:
        return []
    result = []
    for discount, hours in re.findall(
        r"(?<![\d.])([1-9]?[0-9]|100)% below Standard for the ([1-9][0-9]{0,2})-hour completion window",
        line[0],
    ):
        result.append(
            Multiplier.text(
                when={
                    "completion_window": {"equals": hours + "h"},
                    "service_tier": {"equals": "standard"},
                    "batch": {"equals": False},
                    "streaming": {"equals": False},
                },
                factor=1 - Decimal(discount) / 100,
            )
        )
    return result


def promotion(text: str) -> Multiplier | None:
    if "Promotional Ultrafast pricing for GPT-6.2 Astra and Sol" not in text:
        return None
    match = re.search(
        r"Promotional Ultrafast pricing for GPT-6\.2 Astra and Sol ends ([A-Za-z]+ \d+, \d{4}) \(Pacific time\)\. Starting ([A-Za-z]+ \d+), Ultrafast costs (\d+(?:\.\d+)?)× the Standard rate",
        text,
    )
    if not match:
        raise ValueError("Unknown Ultrafast promotion")
    start = datetime.strptime(match[1], "%B %d, %Y") + timedelta(days=1)
    if f"{start:%B} {start.day}" != match[2]:
        raise ValueError("Non-contiguous Ultrafast promotion")
    start = start.replace(tzinfo=ZoneInfo("America/Los_Angeles")).astimezone(UTC)
    date = start.date().isoformat()
    switch: Condition = {
        "any": [
            {"date": {"gt": date}},
            {"date": {"equals": date}, "utc_hours": {"gte": start.strftime("%H:%M")}},
        ]
    }
    return Multiplier.text(
        when={"service_tier": {"equals": "ultrafast"}, **switch},
        factor=Decimal(match[3]),
    )


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    if "per 1M tokens" not in text:
        raise ValueError("Unknown OpenAI unit")
    boundary = re.search(r"up to ([0-9,]+) input tokens, including cached input", text)
    models: dict[str, list[Rate]] = {}
    rules: dict[str, list[Multiplier]] = {}
    background = windows(text)
    promo = promotion(text)
    seen: set[tuple[str, str]] = set()
    for heading, header, rows in chain(tables(text), specialized(text)):
        if heading not in TIERS or header not in (LONG, SIMPLE):
            continue
        for label, *cells in rows:
            when = service_tier(TIERS[heading])
            key = re.sub(r" \(<[0-9]+K context length\)$", "", label)
            if (
                not re.fullmatch(r"[a-z0-9._-]+", key)
                or (key, heading) in seen
                or len(cells) + 1 != len(header)
            ):
                raise ValueError("Unexpected OpenAI model row")
            seen.add((key, heading))
            if when and key not in models:
                continue
            if not when:
                rules[key] = background.copy() if key in BACKGROUND else []
            if promo and key in ULTRAFAST_PROMO and TIERS[heading] == "ultrafast":
                rules[key].append(promo)
                when["not"] = {"any": promo.when["any"]}
            base = charges(cells[:5])
            if when:
                variant(models[key], when, *base, reasoning=True)
            else:
                models[key] = pair(*base, reasoning=True)
            if header == LONG and any(c != "-" for c in cells[5:]):
                if not boundary:
                    raise ValueError("Missing context threshold")
                threshold = int(boundary[1].replace(",", ""))
                variant(
                    models[key],
                    {**when, "context": {"gt": threshold}},
                    *charges(cells[5:]),
                    reasoning=True,
                )
    return [
        listing("openai", "OpenAI", URL, key, rates, multipliers=rules[key])
        for key, rates in models.items()
    ] + media(text, URL, models)


feed = ProviderFeed(
    "openai", "OpenAI pricing", URL, parse, pricing_only=True, revision=4
)
