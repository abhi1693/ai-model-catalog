"""Cross-check Morph's billed audio tokens against its minute and hour prices."""

import re

from ...schemas.pricing import Rate, Tariff
from ..feeds import RateFeed
from ..listings import MILLION
from .tables import tables, usd

URL = "https://docs.morphllm.com/models/speech-to-text.md"
HEADER = ["Model", "Per 1M input tokens", "Per audio hour", "Per audio minute"]


def parse(body: bytes) -> dict[str, Tariff]:
    section = body.decode().partition("## Usage and billing\n")[2].partition("\n## ")[0]
    if (
        "12.5 tokens per second of audio, rounded up" not in section
        or "metered every 80 ms with no minimum" not in section
        or "Output tokens are free." not in section
    ):
        raise ValueError("Unrecognized Morph audio metering")
    (prices,) = (rows for _, header, rows in tables(section) if header == HEADER)
    result: dict[str, Tariff] = {}
    for code, tokens, hour, minute in prices:
        if not re.fullmatch(r"`morph-transcribe(?:-live)?`", code):
            raise ValueError("Unknown Morph transcription ID")
        key = code[1:-1]
        amount, hourly, per_minute = usd(tokens), usd(hour), usd(minute)
        if (
            key in result
            or amount * 750 != per_minute * MILLION
            or per_minute * 60 != hourly
        ):
            raise ValueError("Inconsistent Morph speech prices")
        result[key] = Tariff(
            rates=[
                Rate(
                    modality="audio", direction="input", price=amount, quantity=MILLION
                )
            ]
        )
    if len(result) != 2:
        raise ValueError("Incomplete Morph speech sheet")
    return result


feed = RateFeed("morph", "Morph speech pricing", URL, parse, prefer_over_directory=True)
