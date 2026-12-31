"""Pydantic genai-prices v3. Only exact IDs and the standard text base tier."""

from collections.abc import Iterator
from datetime import UTC, date, datetime

from ..schemas.pricing import Rates
from ..schemas.snapshots import ReferencePrice
from .feeds import ComparisonFeed
from .references import Object, document, pair, record, references, rows, text

URL = "https://raw.githubusercontent.com/pydantic/genai-prices/main/prices/new_data/v3/data.json"
PROVIDERS = {
    "anthropic",
    "arcee",
    "baseten",
    "cerebras",
    "cohere",
    "deepseek",
    "doubleword",
    "fireworks",
    "groq",
    "minimax",
    "mistral",
    "moonshotai",
    "openai",
    "openrouter",
    "perplexity",
    "together",
    "typesafe",
    "zai",
}
ALIASES = {"google": "gemini", "x-ai": "xai"}


def validate_units(units: Object) -> None:
    for field in ("input", "output", "cache_read"):
        unit = record(units[field + "_tokens"])
        dimensions = {"family": "tokens", "direction": field}
        if field == "cache_read":
            dimensions.update(direction="input", token_type="cache_read")
        if (
            unit.get("per") != 1_000_000
            or unit.get("price_key") != field + "_mtok"
            or unit.get("dimensions") != dimensions
        ):
            raise ValueError("Unexpected genai-prices token unit")


def standard(value: object, today: date) -> Object | None:
    if isinstance(value, dict):
        return record(value)
    selected: Object | None = None
    latest = date.min
    for block in rows(value):
        constraint = record(block.get("constraint", {}))
        if not constraint:
            start = date.min
        elif set(constraint) == {"start_date"}:
            start = date.fromisoformat(text(constraint["start_date"]))
        else:
            return None
        # A cached 304 cannot activate a future price. Avoid time-dependent
        # evidence until the document itself only describes elapsed changes.
        if start > today or (selected is not None and start <= latest):
            return None
        latest = start
        selected = record(block["prices"])
    return selected


def base(value: object) -> object:
    if not isinstance(value, dict):
        return value
    if set(value) != {"base", "tiers"} or not rows(value["tiers"]):
        raise ValueError("Ambiguous genai-prices base")
    return value["base"]


def entries(data: Object) -> Iterator[tuple[str, object, Rates]]:
    today = datetime.now(UTC).date()
    for source in rows(data["providers"]):
        key = source["id"]
        if not isinstance(key, str) or (key not in PROVIDERS and key not in ALIASES):
            continue
        provider = ALIASES.get(key) or key
        for model in rows(source["models"]):
            prices = standard(model["prices"], today)
            if not prices or not {"input_mtok", "output_mtok"} <= prices.keys():
                continue
            yield (
                provider,
                model["id"],
                pair(
                    base(prices["input_mtok"]),
                    base(prices["output_mtok"]),
                    base(prices.get("cache_read_mtok")),
                ),
            )


def parse(body: bytes) -> list[ReferencePrice]:
    data = document(body)
    validate_units(record(data["units"]))
    return references(entries(data))


feed = ComparisonFeed("genai-prices", URL, parse)
