"""Public Chutes language-model prices in USD per million tokens."""

from decimal import Decimal, localcontext

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost
from .feeds import ProviderFeed
from .listings import decimal, listing, tokens
from .references import Object, document, record, rows, text

URL = "https://llm.chutes.ai/v1/models"


def usd(value: object) -> Decimal:
    price = decimal(value)
    # Calculated cache rates can contain a binary float tail. Only snap to
    # a shorter decimal within one part in 10^15 of the published charge.
    with localcontext(prec=12):
        short = price.normalize()
    return short if abs(short - price) <= price * Decimal("1e-15") else price


def prices(row: Object) -> tuple[Decimal, Decimal, CacheCost | None]:
    # The compatibility fields repeat the USD amounts. Never fall back to
    # the parallel TAO rates or infer a charge from a discount percentage.
    raw = record(row["price"])
    fees = record(row["pricing"])
    columns = {"input": "prompt", "output": "completion"}
    if "input_cache_read" in raw:
        columns["input_cache_read"] = "input_cache_read"
    if (
        raw.keys() != columns.keys()
        or fees.keys() != set(columns.values())
        or decimal(row.get("discount_to_user", 0))
    ):
        raise ValueError("Unsupported Chutes price components")
    rates = {key: usd(record(raw[key])["usd"]) for key in columns}
    if any(rates[k] != usd(fees[v]) for k, v in columns.items()):
        raise ValueError("Conflicting Chutes token prices")
    cache = (
        CacheCost(read=rates["input_cache_read"])
        if "input_cache_read" in rates
        else None
    )
    return rates["input"], rates["output"], cache


def model(row: Object) -> Offering:
    inputs = row["input_modalities"]
    if (
        row["object"] != "model"
        or not isinstance(inputs, list)
        or "text" not in inputs
        or row["output_modalities"] != ["text"]
    ):
        raise ValueError("Expected a Chutes language model")
    context, limit = row["context_length"], row["max_output_length"]
    if type(context) is not int or type(limit) is not int or not 0 < limit <= context:
        raise ValueError("Invalid Chutes token limits")
    return listing(
        "chutes",
        "Chutes",
        URL,
        text(row["id"]),
        tokens(*prices(row)),
        inputs=[text(v) for v in inputs],
        context=context,
        output_limit=limit,
    )


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    if payload.keys() != {"object", "data"} or payload["object"] != "list":
        raise ValueError("Expected a complete Chutes model list")
    models = [model(row) for row in rows(payload["data"])]
    if not models or len({m.upstream_id for m in models}) != len(models):
        raise ValueError("Empty or duplicate Chutes model list")
    return models


feed = ProviderFeed(
    "chutes",
    "Chutes pricing",
    URL,
    parse,
    pricing_only=True,
    allow_directory_prices=False,
)
