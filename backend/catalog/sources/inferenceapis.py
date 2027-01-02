"""Inference APIs publishes prices on canonical rows and lists aliases separately."""

from dataclasses import dataclass

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Modality, Rate, Unit
from .documents.tables import pair
from .feeds import ProviderFeed
from .listings import MILLION, decimal, listing
from .references import Object, document, record, rows, text

URL = "https://api.inferenceapis.com/v1/models"
PROVIDER = "inferenceapis"
NAME = "Inference APIs"
TOKEN = "USD per 1M tokens"


@dataclass(frozen=True)
class Billing:
    kind: str
    published_unit: str
    output: str
    modality: Modality = "text"
    unit: Unit = "token"
    quantity: int = MILLION


TYPES = {
    "chat": Billing("chat", TOKEN, "text"),
    "embedding": Billing("embedding", TOKEN, "embedding"),
    "rerank": Billing("reranking", TOKEN, "reranking"),
    "tts": Billing("speech", "USD per 1M characters", "audio", unit="character"),
    "stt": Billing(
        "transcription", "USD per audio minute", "text", "audio", "minute", 1
    ),
}


def charges(billing: Billing, prices: Object, reasoning: bool) -> list[Rate]:
    if prices["unit"] != billing.published_unit:
        raise ValueError("Unexpected Inference APIs billing unit")
    if billing.kind == "chat":
        required = {"unit", "input", "output"}
        if prices.keys() not in (required, required | {"cached_input"}):
            raise ValueError("Unexpected Inference APIs chat prices")
        cache = None
        if "cached_input" in prices:
            cache = CacheCost(read=decimal(prices["cached_input"]))
        # https://inferenceapis.com/docs/faq/ counts reasoning as completion.
        return pair(
            decimal(prices["input"]),
            decimal(prices["output"]),
            cache,
            reasoning=reasoning,
        )
    if prices.keys() != {"unit", "price"}:
        raise ValueError("Expected one Inference APIs input price")
    return [
        Rate(
            modality=billing.modality,
            direction="input",
            unit=billing.unit,
            quantity=billing.quantity,
            price=decimal(prices["price"]),
        )
    ]


def model(row: Object, key: str, kind: str) -> Offering:
    capabilities: dict[str, bool] = {}
    for flag, enabled in record(row.get("capabilities", {})).items():
        if not isinstance(enabled, bool):
            raise TypeError("Invalid Inference APIs capability")
        capabilities[flag] = enabled
    context = row.get("context_length")
    if context is not None and type(context) is not int:
        raise ValueError("Invalid Inference APIs context length")
    billing = TYPES[kind]
    rates = charges(
        billing, record(row["pricing"]), capabilities.get("reasoning", False)
    )
    inputs: list[str] = [billing.modality]
    if kind == "chat" and capabilities.get("vision"):
        inputs.append("image")
    return listing(
        PROVIDER,
        NAME,
        URL,
        key,
        rates,
        kind=billing.kind,
        inputs=inputs,
        outputs=[billing.output],
        context=context,
        capabilities=capabilities,
    )


def parse(body: bytes) -> list[Offering]:
    data = document(body)
    if data.keys() - {"object", "data", "docs"} or data["object"] != "list":
        raise ValueError("Expected a complete Inference APIs list")
    result = []
    ids: set[str] = set()
    aliases: set[tuple[str, str, str]] = set()
    expected: set[tuple[str, str, str]] = set()
    for row in rows(data["data"]):
        key, canonical, kind = (
            text(row["id"]),
            text(row["canonical"]),
            text(row["type"]),
        )
        if row["owned_by"] != PROVIDER or row["object"] != "model" or key in ids:
            raise ValueError("Invalid or repeated Inference APIs model")
        ids.add(key)
        if key != canonical:
            if "pricing" in row:
                raise ValueError("Unexpected price on an Inference APIs alias")
            aliases.add((key, canonical, kind))
            continue
        names = row["aliases"]
        if not isinstance(names, list):
            raise TypeError("Expected an Inference APIs alias list")
        expected.update((text(name), key, kind) for name in names)
        result.append(model(row, key, kind))
    if aliases != expected:
        raise ValueError("Incomplete Inference APIs alias map")
    return result


feed = ProviderFeed(PROVIDER, NAME, URL, parse)
