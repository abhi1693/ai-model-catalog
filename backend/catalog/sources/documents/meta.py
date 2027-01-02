"""Standard pay-as-you-go rates for Meta Model API, separate from Muse Code."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Rate
from ..feeds import ProviderFeed
from ..listings import listing
from .tables import pair, tables, usd, variant

URL = "https://dev.meta.ai/docs/pricing-rate-limits"
STANDARD = "Standard mode (per 1M tokens)"
SHORT = "Up to 200K input tokens (per 1M tokens)"
LONG = "Over 200K input tokens (per 1M tokens)"


def section(text: str, heading: str) -> str:
    _, group = text.split(f"\n### {heading}\n")
    return group.split("\n### ", 1)[0]


def rows(group: str, *columns: str) -> list[list[str]]:
    ((_, header, data),) = tables(group)
    if header != list(columns) or any(len(row) != len(header) for row in data):
        raise ValueError("Unrecognized Meta price columns")
    return data


def api_id(code: str, family: str) -> str:
    match = re.fullmatch(r"`(muse-[a-z]+-[0-9]+\.[0-9]+)`", code)
    if not match or not match[1].startswith("muse-" + family + "-"):
        raise ValueError("Expected a standard Meta Model API ID")
    return match[1]


def ids(group: str, family: str) -> list[str]:
    (line,) = re.findall(r"^Models?: (.+)$", group, re.MULTILINE)
    codes = re.findall(r"`[^`]+`", line)
    if not codes:
        raise ValueError("Missing Meta Model API IDs")
    return [api_id(code, family) for code in codes]


def charges(data: list[list[str]], index: int) -> tuple[Decimal, Decimal, CacheCost]:
    amounts = {row[0]: usd(row[index]) for row in data}
    if len(data) != 3 or amounts.keys() != {"Input", "Output", "Cached input"}:
        raise ValueError("Incomplete Meta token prices")
    return amounts["Input"], amounts["Output"], CacheCost(read=amounts["Cached input"])


def standard(group: str) -> list[Rate]:
    return pair(*charges(rows(group, "Usage", STANDARD), 1), reasoning=True)


def ember(group: str, search: Rate) -> list[Offering]:
    old, new = "muse-ember-1.0", "muse-ember-1.1"
    if sorted(ids(group, "ember")) != [old, new]:
        raise ValueError("Unknown Ember versions")
    start, long = group.split(f"(`{old}`) has two price tiers")
    _, flat = start.split(f"(`{new}`) rates:")
    if (
        "cached tokens included" not in long
        or "long-context rates in full" not in long.lower()
    ):
        raise ValueError("Unknown Ember prompt threshold policy")
    data = rows(long, "Usage", SHORT, LONG)
    rates = pair(*charges(data, 1), reasoning=True)
    variant(rates, {"context": {"gt": 200_000}}, *charges(data, 2), reasoning=True)
    return [
        listing("meta", "Meta", URL, new, [*standard(flat), search]),
        listing("meta", "Meta", URL, old, [*rates, search]),
    ]


def reasoning(text: str) -> list[Offering]:
    (price,) = re.findall(
        r"\*\*Web search grounding\*\*: \*\*(\$[0-9.]+) per 1,000 search queries\*\*",
        section(text, "Token pricing notes"),
    )
    search = Rate(
        modality="web_search",
        direction="request",
        unit="search",
        quantity=1000,
        price=usd(price),
    )
    result = []
    for family in ("wonder", "spark"):
        group = section(text, "Muse " + family.title())
        for key in ids(group, family):
            result.append(listing("meta", "Meta", URL, key, [*standard(group), search]))
    result.extend(ember(section(text, "Muse Ember"), search))
    return result


def cost(cell: str, unit: str) -> Decimal:
    amount, actual = cell.split(" per ")
    if actual != unit:
        raise ValueError("Unexpected Meta billing unit")
    return usd(amount)


def visuals(text: str) -> list[Offering]:
    result = []
    for code, usage, cell in rows(
        section(text, "Muse Image"), "Model", "Usage", "Price"
    ):
        if usage != "Generated image":
            raise ValueError("Unexpected Meta image charge")
        rate = Rate(
            modality="image",
            direction="output",
            unit="image",
            quantity=1,
            price=cost(cell, "image"),
        )
        result.append(
            listing(
                "meta",
                "Meta",
                URL,
                api_id(code, "image"),
                [rate],
                kind="image",
                inputs=["text", "image"],
                outputs=["image"],
            )
        )
    group = section(text, "Muse Video")
    (key,) = ids(group, "video")
    data = rows(group, "Usage", "Price")
    amounts = {label: cost(value, "second") for label, value in data}
    if len(data) != 2 or amounts.keys() != {"Generated video", "Input video"}:
        raise ValueError("Incomplete Meta video pricing")
    rates = [
        Rate(
            modality="video",
            direction="input",
            unit="second",
            quantity=1,
            price=amounts["Input video"],
        ),
        Rate(
            modality="video",
            direction="output",
            unit="second",
            quantity=1,
            price=amounts["Generated video"],
        ),
    ]
    result.append(
        listing(
            "meta",
            "Meta",
            URL,
            key,
            rates,
            kind="video",
            inputs=["text", "image", "video"],
            outputs=["video"],
        )
    )
    return result


def voice(text: str, limits: str) -> list[Offering]:
    # The voice guides give the API IDs. Realtime Voice is billed by
    # connected time, including silence. Delegated model calls are separate.
    if (
        "`muse-voice-transcribe-1.0`" not in limits
        or "(https://dev.meta.ai/docs/muse-realtime-voice)" not in text
    ):
        raise ValueError("Missing Meta voice references")
    ((audio, charge),) = rows(section(text, "Muse Voice Transcribe"), "Usage", "Price")
    ((session, price),) = rows(section(text, "Muse Realtime Voice"), "Usage", "Price")
    if (audio, session) != ("Audio processed", "Session time"):
        raise ValueError("Unknown Meta voice usage")
    return [
        listing(
            "meta",
            "Meta",
            URL,
            "muse-voice-transcribe-1.0",
            [
                Rate(
                    modality="audio",
                    direction="input",
                    unit="hour",
                    quantity=1,
                    price=cost(charge, "hour"),
                ),
            ],
            name="Muse Voice Transcribe",
            kind="transcription",
            inputs=["audio"],
            outputs=["text"],
            summary="Enter processed audio in whole seconds, rounded down.",
        ),
        listing(
            "meta",
            "Meta",
            URL,
            "muse-realtime-voice-1.0",
            [
                Rate(
                    modality="session",
                    direction="request",
                    unit="minute",
                    quantity=1,
                    price=cost(price, "minute"),
                ),
            ],
            name="Muse Realtime Voice",
            kind="realtime",
            inputs=["audio"],
            outputs=["audio", "text"],
            summary="Enter connected seconds, including silence. Estimate delegated model calls separately.",
        ),
    ]


def parse(body: bytes) -> list[Offering]:
    text, limits = body.decode().split("\n## Rate limits\n")
    _, pricing = text.split("\n## Model pricing\n")
    result = reasoning(pricing) + visuals(pricing) + voice(text, limits)
    if len({m.upstream_id for m in result}) != len(result):
        raise ValueError("Duplicate Meta API ID")
    return result


feed = ProviderFeed(
    "meta",
    "Meta Model API pricing",
    URL,
    parse,
    document_url=URL + ".md",
    pricing_only=True,
)
