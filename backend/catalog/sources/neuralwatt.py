"""Energy is metered per request. The public token figures are comparison prices."""

from ..schemas.catalog import Offering
from ..schemas.pricing import ListedPrices
from .feeds import ProviderFeed
from .listings import decimal, listing
from .references import Object, document, record, rows, text

PROVIDER = "neuralwatt"
URL = "https://api.neuralwatt.com/v1/models"


def reference(meta: Object) -> ListedPrices | None:
    prices = record(meta["pricing"])
    lane = meta["priority_tier"]
    if (
        lane not in ("standard", "flex", "speed")
        or prices["service_tier"] != ("flex" if lane == "flex" else "standard")
        or prices["currency"] != "USD"
        or not isinstance(prices["pricing_tbd"], bool)
        or prices["cached_output_per_million"] is not None
    ):
        raise ValueError("Unknown Neuralwatt billing terms")
    if prices["pricing_tbd"]:
        return None
    # Flex aliases quote already discounted amounts. The speed lane uses
    # standard comparison prices, but its bill is not capped at those amounts.
    cached = prices["cached_input_per_million"]
    return ListedPrices(
        basis="energy_reference" if lane == "speed" else "energy_cap",
        input=decimal(prices["input_per_million"]),
        output=decimal(prices["output_per_million"]),
        cache_read=decimal(cached) if cached is not None else None,
    )


def model(item: Object) -> Offering:
    meta = record(item["metadata"])
    if (
        item["object"] != "model"
        or item["owned_by"] != PROVIDER
        or not isinstance(meta["deprecated"], bool)
    ):
        raise ValueError("Expected a Neuralwatt model")
    architecture = record(item["architecture"])
    inputs = architecture["input_modalities"]
    outputs = architecture["output_modalities"]
    if (
        not isinstance(inputs, list)
        or "text" not in inputs
        or outputs not in (["text"], ["decisions"])
    ):
        raise ValueError("Unsupported Neuralwatt modalities")
    decision = outputs == ["decisions"]
    limits = record(meta["limits"])
    context, limit = limits["max_context_length"], limits["max_output_tokens"]
    if type(context) is not int or context <= 0 or context != item["max_model_len"]:
        raise ValueError("Inconsistent Neuralwatt context")
    if limit is not None and (type(limit) is not int or not 0 <= limit <= context):
        raise ValueError("Invalid Neuralwatt output limit")
    row = listing(
        PROVIDER,
        "Neuralwatt",
        URL,
        text(item["id"]),
        [],
        name=text(meta["display_name"]),
        kind="decision" if decision else "chat",
        status="deprecated" if meta["deprecated"] else "active",
        inputs=[text(value) for value in inputs],
        outputs=["decision" if decision else "text"],
        context=context,
        output_limit=limit or None,
    )
    row.pricing_status = "variable"
    row.variable_reason = "provider_reported"
    row.listed_prices = reference(meta)
    row.price_source = URL
    return row


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    if (
        payload.keys() != {"object", "data", "scope"}
        or payload["object"] != "list"
        or payload["scope"] != "public"
    ):
        raise ValueError("Expected a complete Neuralwatt model list")
    models = [model(row) for row in rows(payload["data"])]
    if not models or len({m.upstream_id for m in models}) != len(models):
        raise ValueError("Empty or duplicate Neuralwatt model list")
    return models


feed = ProviderFeed(
    PROVIDER, "Neuralwatt model prices", URL, parse, allow_directory_prices=False
)
