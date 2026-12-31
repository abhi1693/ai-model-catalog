"""Check standard text amounts against Simon Willison's current JSON API."""

from collections.abc import Iterator
from datetime import date

from ..schemas.pricing import Rates
from ..schemas.snapshots import ReferencePrice
from .feeds import ComparisonFeed
from .references import document, pair, references, rows, text

URL = "https://www.llm-prices.com/current-v1.json"
VENDORS = {
    "anthropic": "anthropic",
    "openai": "openai",
    "google": "gemini",
    "mistral": "mistral",
    "xai": "xai",
    "typesafe": "typesafe",
    "deepseek": "deepseek",
    "moonshot-ai": "moonshotai",
    "minimax": "minimax",
}


def entries(body: bytes) -> Iterator[tuple[str, object, Rates]]:
    for row in rows(document(body)["prices"]):
        vendor = row["vendor"]
        if not isinstance(vendor, str) or vendor not in VENDORS:
            continue
        # The name can disqualify a variant, never identify another model.
        name = text(row["name"]).lower()
        if any(
            marker in name for marker in (">", "<", "≥", "image tokens", "text tokens")
        ):
            continue
        yield (
            VENDORS[vendor],
            row["id"],
            pair(row["input"], row["output"], row.get("input_cached")),
        )


def published_on(body: bytes) -> date:
    return date.fromisoformat(text(document(body)["updated_at"]))


def parse(body: bytes) -> list[ReferencePrice]:
    return references(entries(body))


feed = ComparisonFeed("llm-prices", URL, parse, published_on=published_on)
