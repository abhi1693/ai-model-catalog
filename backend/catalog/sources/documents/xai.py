"""Grok API prices for text, transcription and voice sessions."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import Rate, RateOverride
from ..feeds import ProviderFeed
from ..listings import listing
from .tables import tables, usd
from .xai_text import text_models

URL = "https://docs.grok.com/developers/pricing.md"
CHARGES = re.compile(
    r"\$([0-9.]+) / min \(\$([0-9.]+) / hr\)<br />\$([0-9.]+) / text input"
)


def transcription(cost: str) -> Offering:
    # https://docs.grok.com/developers/model-capabilities/audio/speech-to-text
    match = re.fullmatch(
        r"(\$[\d.]+) / hr \(REST\), (\$[\d.]+) / hr \(Streaming\)", cost
    )
    if not match:
        raise ValueError("Unknown Grok transcription price")
    rate = Rate(
        modality="audio",
        direction="input",
        unit="hour",
        quantity=1,
        price=usd(match[1]),
        overrides=[
            RateOverride(when={"streaming": {"equals": True}}, price=usd(match[2]))
        ],
    )
    return listing(
        "xai",
        "xAI",
        URL,
        "grok-voice-transcribe-2.0",
        [rate],
        kind="transcription",
        inputs=["audio"],
        outputs=["text"],
    )


def parse(body: bytes) -> list[Offering]:
    result = []
    text = body.decode()
    for heading, header, rows in tables(text):
        if heading == "Text API Pricing":
            result.extend(text_models(text, URL, header, rows))
            continue
        if heading != "Voice Pricing" or header != ["Mode", "Cost"]:
            continue
        for mode, cost in rows:
            if mode == "Speech to Text":
                result.append(transcription(cost))
                continue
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
    if not {"chat", "realtime", "transcription"} <= {m.model_type for m in result}:
        raise ValueError("Incomplete Grok pricing document")
    return result


feed = ProviderFeed("xai", "xAI pricing", URL, parse, pricing_only=True, revision=2)
