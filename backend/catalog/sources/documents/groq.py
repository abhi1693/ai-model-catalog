"""Public Groq price column, with audio billed by duration."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import Rate
from ..feeds import ProviderFeed
from ..listings import listing, tokens
from .tables import limit, tables, usd

URL = "https://console.groq.com/docs/models.md"


def parse(body: bytes) -> list[Offering]:
    result = []
    for _, header, rows in tables(body.decode()):
        if header[:3] != ["MODEL ID", "SPEED (T/SEC)", "PRICE PER 1M TOKENS"]:
            continue
        for row in rows:
            ref = re.search(r"\]\(/docs/model/([\w./-]+)\)\1$", row[0])
            if not ref:
                continue
            cost = row[2]
            if price := re.fullmatch(r"(\$[.\d]+) input\s*(\$[.\d]+) output", cost):
                result.append(
                    listing(
                        "groq",
                        "Groq",
                        URL,
                        ref[1],
                        tokens(usd(price[1]), usd(price[2])),
                        context=limit(row[4]),
                        output_limit=limit(row[5]),
                    )
                )
            elif audio := re.fullmatch(r"(\$[.\d]+) per hour", cost):
                rate = Rate(
                    modality="audio",
                    direction="input",
                    unit="hour",
                    quantity=1,
                    price=usd(audio[1]),
                    minimum=Decimal(10),
                )
                result.append(
                    listing(
                        "groq",
                        "Groq",
                        URL,
                        ref[1],
                        [rate],
                        kind="transcription",
                        inputs=["audio"],
                        outputs=["text"],
                    )
                )
    return result


feed = ProviderFeed("groq", "Groq pricing", URL, parse, pricing_only=True)
