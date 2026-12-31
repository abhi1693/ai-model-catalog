"""Grok Voice separates metered session time from client text inputs."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import Rate
from ..feeds import ProviderFeed
from ..listings import listing
from .tables import tables

URL = "https://docs.grok.com/developers/pricing.md"
CHARGES = re.compile(
    r"\$([0-9.]+) / min \(\$([0-9.]+) / hr\)<br />\$([0-9.]+) / text input"
)


def parse(body: bytes) -> list[Offering]:
    result = []
    for heading, header, rows in tables(body.decode()):
        if heading != "Voice Pricing" or header != ["Mode", "Cost"]:
            continue
        for mode, cost in rows:
            key = re.fullmatch(r"Speech to Speech \(([a-z0-9.-]+)\)", mode)
            if not key:
                continue
            match = CHARGES.fullmatch(cost)
            if not match or Decimal(match[1]) * 60 != Decimal(match[2]):
                raise ValueError("Unexpected voice session price")
            charges = [
                Rate(
                    modality="session",
                    direction="request",
                    unit="minute",
                    quantity=1,
                    price=Decimal(match[1]),
                ),
                Rate(
                    modality="session",
                    direction="request",
                    unit="message",
                    quantity=1,
                    price=Decimal(match[3]),
                ),
            ]
            result.append(
                listing(
                    "xai",
                    "xAI",
                    URL,
                    key[1],
                    charges,
                    kind="realtime",
                    inputs=["audio", "text"],
                    outputs=["audio"],
                )
            )
    return result


feed = ProviderFeed("xai", "xAI voice pricing", URL, parse, pricing_only=True)
