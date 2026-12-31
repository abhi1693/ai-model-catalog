"""Together serverless API model strings. Do not join region tables by display name."""

from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost
from ..feeds import ProviderFeed
from ..listings import listing, tokens
from .tables import limit, optional, tables, usd

URL = "https://docs.together.ai/docs/serverless/models.md"


def parse(body: bytes) -> list[Offering]:
    models: dict[str, Offering] = {}
    for section, header, rows in tables(body.decode()):
        if (
            section not in {"Chat models", "Vision models"}
            or "API model string" not in header
        ):
            continue
        for row in rows:
            data = dict(zip(header, row, strict=True))
            key = data["API model string"]
            first = data["Input pricing (per 1M tokens)"]
            last = data["Output pricing (per 1M tokens)"]
            incoming, outgoing = (
                (Decimal(0), Decimal(0))
                if first == last == "Free"
                else (usd(first), usd(last))
            )
            cache = optional(data.get("Cached input pricing (per 1M tokens)", "-"))
            vision = section == "Vision models"
            if key in models:
                prices = models[key].prices
                if (
                    not vision
                    or not prices
                    or (prices.input, prices.output) != (incoming, outgoing)
                ):
                    raise ValueError("Ambiguous Together charge")
                models[key].inputs = ["text", "image"]
                continue
            capabilities = {
                feature: data[col] == "Yes"
                for feature, col in [
                    ("tools", "Function calling"),
                    ("structured_output", "Structured outputs"),
                ]
                if data.get(col) in {"Yes", "No"}
            }
            models[key] = listing(
                "together",
                "Together AI",
                URL,
                key,
                tokens(incoming, outgoing, CacheCost(read=cache)),
                name=data["Model name"],
                inputs=["text", "image"] if vision else ["text"],
                context=limit(data["Context length"]),
                capabilities=capabilities,
            )
    return list(models.values())


feed = ProviderFeed("together", "Together pricing", URL, parse, pricing_only=True)
