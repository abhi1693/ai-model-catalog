"""Morph's direct list prices. Omitting the query selects OpenRouter prices."""

from decimal import Decimal

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Multiplier
from .amounts import per_million
from .documents.tables import tier
from .feeds import ProviderFeed
from .listings import listing, tokens
from .references import Object, document, record, rows, text

URL = "https://www.morphllm.com/api/models/json?prices=list"
# https://docs.morphllm.com/sdk/components/standby
# The list API returns the original -abliterated IDs described in Fast Models.
STANDBY = {
    "morph-kimik31",
    "morph-glm53-744b",
    "morph-glm53flash",
    "morph-dsv41flash",
    "morph-dsv41flash-1214",
    "morph-dsv4flash",
    "morph-dsv41flash-uncensored",
    "morph-dsv41flash-1214-uncensored",
    "morph-kimik3-uncensored",
    "morph-ergo-uncensored",
    "morph-dsv41flash-1214-abliterated",
    "morph-kimik3-abliterated",
    "morph-ergo-abliterated",
}


def indexed(value: object) -> dict[str, Object]:
    items = rows(value)
    by_type = {text(item["type"]): item for item in items}
    if len(items) != len(by_type):
        raise ValueError("Duplicate Morph modality or charge")
    return by_type


def limit(value: object) -> int | None:
    if value is None:
        return None
    measure = record(value)
    count = measure["value"]
    if measure["unit"] != "token" or type(count) is not int or count <= 0:
        raise ValueError("Invalid Morph token limit")
    return count


def charges(modality: Object, allowed: set[str]) -> dict[str, Decimal]:
    amounts: dict[str, Decimal] = {}
    for name, charge in indexed(modality["pricing"]).items():
        if name not in allowed or charge["unit"] != "token":
            raise ValueError("Unexpected Morph token charge")
        if (
            name in {"cached_prompt", "cache_write"}
            and charge.get("implicit") is not True
        ):
            raise ValueError("Expected automatic Morph caching")
        amounts[name] = per_million(charge["cost_usd"])
    return amounts


def model(row: Object) -> Offering:
    key = text(row["id"])
    inputs = indexed(row["input_modalities"])
    outputs = indexed(row["output_modalities"])
    name = text(row["name"]).removeprefix("Morph: ")
    if inputs.keys() == {"audio"} and outputs.keys() == {"transcription"}:
        # Verify the ID here. The list labels per-second charges as tokens,
        # so only the separately checked speech sheet can set direct rates.
        return listing(
            "morph",
            "Morph",
            URL,
            key,
            [],
            name=name,
            kind="transcription",
            inputs=["audio"],
            outputs=["text"],
        )
    if inputs.keys() - {"text", "image", "video"} or any(
        item.get("pricing") for name, item in inputs.items() if name != "text"
    ):
        raise ValueError("Unsupported Morph input pricing")
    incoming = inputs["text"]
    prices = charges(incoming, {"prompt", "cached_prompt", "cache_write"})
    # Writes are implicit. Zero is the surcharge, not the full input rate.
    if prices.get("cache_write"):
        raise ValueError("Unexpected Morph cache write surcharge")
    cache = (
        CacheCost(read=prices["cached_prompt"]) if "cached_prompt" in prices else None
    )
    if outputs.keys() == {"text"}:
        outgoing = outputs["text"]
        completion = charges(outgoing, {"completion"})["completion"]
        kind, output = "chat", "text"
    elif outputs.keys() == {"decisions"} and key in {"reflex", "prism-text"}:
        outgoing = outputs["decisions"]
        if outgoing.get("pricing"):
            raise ValueError("Unexpected Morph decision fee")
        # Both System One endpoints consume input tokens only.
        kind, output, completion = "decision", "decision", Decimal(0)
    else:
        raise ValueError("Unsupported Morph output pricing")
    discounts = []
    if key in STANDBY:
        discounts = [
            Multiplier.text(when=tier("standby"), factor=Decimal("0.5")),
            Multiplier.text(when={"batch": {"equals": True}}, factor=Decimal("0.5")),
        ]
    return listing(
        "morph",
        "Morph",
        URL,
        key,
        tokens(prices["prompt"], completion, cache),
        name=name,
        kind=kind,
        inputs=list(inputs),
        outputs=[output],
        multipliers=discounts,
        context=limit(
            record(incoming.get("supported_inputs", {})).get("max_context_length")
        ),
        output_limit=limit(outgoing.get("max_length")),
    )


def parse(body: bytes) -> list[Offering]:
    result = []
    for row in rows(document(body)["data"]):
        ready = row.get("is_ready", True)
        if row["schema_version"] != "2.4" or not isinstance(ready, bool):
            raise ValueError("Unrecognized Morph model schema")
        if ready:
            result.append(model(row))
    return result


feed = ProviderFeed("morph", "Morph list prices", URL, parse, revision=2)
