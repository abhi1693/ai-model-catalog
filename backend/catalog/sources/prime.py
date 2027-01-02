"""Prime Inference shared hosted and gateway prices by exact API ID."""

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Rate
from .feeds import ProviderFeed
from .listings import MILLION, ListingFields, decimal, listing, tokens
from .references import Object, document, record, rows, text

URL = "https://api.pinference.ai/api/v1/models"
COLUMNS = {
    "input_usd_per_mtok",
    "output_usd_per_mtok",
    "cache_read_usd_per_mtok",
    "cache_write_usd_per_mtok",
}
KINDS = {
    "text": "chat",
    "decisions": "decision",
    "rerank": "reranking",
    "embeddings": "embedding",
    "transcription": "transcription",
}
SERVING = {
    "hosted": "Hosted by Prime Intellect.",
    "gateway": "Prime Gateway routes requests to an external provider.",
}


def charges(row: Object, kind: str) -> list[Rate]:
    price = record(row["pricing"])
    if (
        price.keys() - {"effective_at"} != COLUMNS
        or price.get("effective_at") is not None
    ):
        raise ValueError("Unknown or dated Prime charges")
    incoming = decimal(price["input_usd_per_mtok"])
    outgoing = decimal(price["output_usd_per_mtok"])
    read, write = (
        decimal(value) if value is not None else None
        for value in (
            price["cache_read_usd_per_mtok"],
            price["cache_write_usd_per_mtok"],
        )
    )
    cache = None
    if read is not None or write is not None:
        cache = CacheCost(read=read, write=write)
    free = not any((incoming, outgoing, read, write))
    if row.get("is_free", False) is not free:
        raise ValueError("Inconsistent Prime free model prices")
    if kind in ("chat", "decision"):
        return tokens(incoming, outgoing, cache)
    if outgoing or cache is not None:
        raise ValueError("Unexpected charge for an input-only Prime model")
    # The Models API reuses its input column for a million seconds of
    # transcribed audio. The Transcriptions API meters usage.seconds.
    audio = kind == "transcription"
    return [
        Rate(
            modality="audio" if audio else "text",
            direction="input",
            quantity=MILLION,
            unit="second" if audio else "token",
            price=incoming,
        )
    ]


def limits(specs: Object, audio: bool) -> tuple[int | None, int | None]:
    context = specs["context_window"]
    limit = specs["max_output_tokens"]
    if type(context) is not int or (context != 0 if audio else context <= 0):
        raise ValueError("Invalid Prime context window")
    if limit is not None and (type(limit) is not int or not 0 <= limit <= context):
        raise ValueError("Invalid Prime output limit")
    return context or None, limit or None


def metadata(row: Object) -> tuple[str, ListingFields]:
    if row["specs"] is None:
        # Gateway chat entries can omit specifications. Never classify a
        # dedicated endpoint with missing specs as a text model.
        if row["serving"] != "gateway" or any(
            row.get(k) is not None for k in ("input_modalities", "output_modalities")
        ):
            raise ValueError("Missing Prime model specifications")
        return "chat", {}
    specs = record(row["specs"])
    if any(
        row.get(k, specs[k]) != specs[k]
        for k in ("context_window", "max_output_tokens")
    ):
        raise ValueError("Conflicting Prime token limits")
    modes = record(specs["modalities"])
    inputs, outputs = modes["input"], modes["output"]
    if (
        not isinstance(outputs, list)
        or len(outputs) != 1
        or row.get("output_modalities", outputs) != outputs
        or row.get("input_modalities", inputs) != inputs
    ):
        raise ValueError("Inconsistent Prime modalities")
    kind = KINDS[text(outputs[0])]
    audio = kind == "transcription"
    if not isinstance(inputs, list) or (
        inputs != ["audio"] if audio else "text" not in inputs
    ):
        raise ValueError("Unexpected Prime inputs")
    reasoning = specs["supports_reasoning"]
    if not isinstance(reasoning, bool):
        raise TypeError("Invalid Prime reasoning support")
    context, limit = limits(specs, audio)
    return kind, {
        "inputs": [text(v) for v in inputs],
        "outputs": ["text" if audio or kind == "chat" else kind],
        "context": context,
        "output_limit": limit,
        "capabilities": {"reasoning": reasoning},
    }


def model(row: Object) -> Offering:
    if row["object"] != "model":
        raise ValueError("Expected a Prime model")
    kind, fields = metadata(row)
    fields["summary"] = SERVING[text(row["serving"])]
    name = row.get("display_name")
    return listing(
        "prime",
        "Prime Inference",
        URL,
        text(row["id"]),
        charges(row, kind),
        name=text(name) if name is not None else None,
        kind=kind,
        **fields,
    )


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    if payload.keys() != {"object", "data"} or payload["object"] != "list":
        raise ValueError("Expected a complete Prime model list")
    models = [model(row) for row in rows(payload["data"])]
    if not models or len({m.upstream_id for m in models}) != len(models):
        raise ValueError("Empty or duplicate Prime model list")
    return models


feed = ProviderFeed(
    "prime",
    "Prime Inference pricing",
    URL,
    parse,
    pricing_only=True,
    allow_directory_prices=False,
)
