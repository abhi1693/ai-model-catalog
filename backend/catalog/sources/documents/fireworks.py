"""Fireworks Serverless model and router rates, excluding dedicated and LoRA SKUs."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Rate, RateOverride
from ..feeds import ProviderFeed
from ..listings import listing
from .tables import pair, tables, tier, usd, variant

URL = "https://docs.fireworks.ai/serverless/pricing"
MODEL = "accounts/fireworks/models/"
ROUTER = "accounts/fireworks/routers/"
# Serverless Modes and US-only Serverless specify separate router IDs.
MODES = {
    " Flex": "-flex",
    " Fast": "-fast",
    " Ultra-fast": "-ultrafast",
    " (US)": "-us",
}
KIMI_FLEX = ROUTER + "kimi-k3p2-flash-flex"


def identity(link: str, models: dict[str, str]) -> str:
    match = re.fullmatch(
        r"\[([^\]]+)\]\(https://app\.fireworks\.ai/models/fireworks/([a-z0-9-]+)\)",
        link,
    )
    if not match:
        raise ValueError("Expected an exact Fireworks model URL")
    label, slug = match.groups()
    label = label.removesuffix(" (Preview)")
    for mode, suffix in MODES.items():
        if label.endswith(mode):
            if models.get(slug) != label.removesuffix(mode):
                raise ValueError("Fireworks router has no matching base model URL")
            return ROUTER + slug + suffix
    if slug in models:
        raise ValueError("Unknown or duplicate Fireworks model variant")
    models[slug] = label
    return MODEL + slug


def prices(cell: str) -> tuple[Decimal, Decimal, CacheCost]:
    incoming, read, outgoing = (usd(v.strip()) for v in cell.split("/"))
    return incoming, outgoing, CacheCost(read=read)


def flex_cache(text: str, rate: Rate) -> None:
    """The launch date comes from the December 31, 2026 Fireworks changelog."""
    assert rate.cache is not None
    if rate.cache.read != 0:
        if "Kimi K3.2 Flash Flex cached input is free" in text:
            raise ValueError("Fireworks cached price disagrees with the offer")
        return
    (regular,) = re.findall(
        r"Kimi K3\.2 Flash Flex cached input is free \(\\?\$0\.00 per 1M tokens\) "
        r"through January 31, 2027, then returns to (\\?\$[0-9.]+) per 1M tokens\.",
        text,
    )
    rate.overrides.append(
        RateOverride(
            when={
                "all": [{"date": {"gte": "2026-12-31"}}, {"date": {"lt": "2027-02-01"}}]
            },
            cache=rate.cache,
        )
    )
    rate.cache = CacheCost(read=usd(regular))


def serverless(text: str, rows: list[list[str]]) -> list[Offering]:
    models: dict[str, str] = {}
    result = []
    for link, standard, priority, spot in rows:
        key = identity(link, models)
        rates = pair(*prices(standard))
        if key == KIMI_FLEX:
            flex_cache(text, rates[0])
        if priority != "—":
            variant(rates, tier("priority"), *prices(priority))
        if spot != "—":
            charges = prices(spot)
            if key.startswith(MODEL):
                variant(rates, tier("spot"), *charges)
            # The Spot guide lists one models/ ID. US and Flex use explicit
            # routers only. Never discount a Spot ID a second time.
            prefix = MODEL if key == MODEL + "glm-5p3" else ROUTER
            spot_id = prefix + key.rsplit("/", 1)[1] + "-spot"
            result.append(
                listing("fireworks", "Fireworks AI", URL, spot_id, pair(*charges))
            )
        result.append(listing("fireworks", "Fireworks AI", URL, key, rates))
    return result


def decision(text: str, rows: list[list[str]]) -> Offering:
    (row,) = rows
    link, standard, priority = row
    key = identity(link, {})
    incoming, outgoing, cache = prices(standard)
    if (
        key != MODEL + "rune"
        or f'`model: "{key}"`' not in text
        or priority != "—"
        or outgoing != 0
    ):
        raise ValueError("Unrecognized Fireworks decision pricing")
    # Fireworks explicitly prices the decision output at zero.
    return listing(
        "fireworks",
        "Fireworks AI",
        URL,
        key,
        pair(incoming, outgoing, cache),
        kind="decision",
        inputs=["text"],
        outputs=["decision"],
    )


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    section = text.partition("## Text and vision models\n")[2].split("\n## ", 1)[0]
    if "**input / cached input / output** (USD per 1M tokens)" not in section:
        raise ValueError("Expected Fireworks USD prices per million tokens")
    ((_, header, rows),) = tables(section)
    if header != ["Model", "Standard", "Priority", "Spot"]:
        raise ValueError("Unexpected Fireworks pricing columns")
    result = serverless(section, rows)
    (decisions,) = [
        rows
        for heading, columns, rows in tables(text)
        if heading == "Decision models" and columns == ["Model", "Standard", "Priority"]
    ]
    result.append(decision(text, decisions))
    if len({model.upstream_id for model in result}) != len(result):
        raise ValueError("Repeated Fireworks API ID")
    return result


feed = ProviderFeed(
    "fireworks",
    "Fireworks Serverless pricing",
    URL,
    parse,
    document_url=URL + ".md",
    pricing_only=True,
    requires_listing=True,
    allow_directory_prices=False,
)
