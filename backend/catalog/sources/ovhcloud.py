"""OVHcloud AI Endpoints publishes a model catalog and a separate router API."""

import json
import re
from datetime import datetime
from decimal import Decimal

from ..schemas.catalog import Offering
from ..schemas.pricing import Rate, Tariff
from ..schemas.snapshots import Notice
from .amounts import per_million
from .feeds import ProviderFeed, RateFeed
from .listings import MILLION, decimal, listing, tokens
from .references import Object, document, record, rows, text, unique

CATALOG = "https://www.ovhcloud.com/en/public-cloud/ai-endpoints/catalog/"
ROUTER = "https://oai.endpoints.kepler.ai.cloud.ovh.net"
MODELS = ROUTER + "/v1/models"
KINDS = {
    "Text Generation": "chat",
    "Safety & Moderation": "moderation",
    "Decision": "decision",
    "Embeddings": "embedding",
    "Speech To Text": "transcription",
    "Text To Speech": "speech",
    "Image Generation": "image",
}
OUTPUTS = {
    "speech": "audio",
    "image": "image",
    "embedding": "embedding",
    "decision": "decision",
}
INPUT = "million_input_tokens"
OUTPUT = "million_output_tokens"


def cards(body: bytes) -> list[Object]:
    """Decode the public catalog's model array, never execute page scripts."""
    chunks = re.findall(
        r'self\.__next_f\.push\(\[1,(".*?")\]\)</script>', body.decode()
    )
    payload = "".join(json.loads(part) for part in chunks)
    _, start = payload.split('"models":')
    decoder = json.JSONDecoder(parse_float=Decimal, object_pairs_hook=unique)
    data, _ = decoder.raw_decode(start.lstrip())
    return rows(data)


def identity(card: Object) -> tuple[str, str]:
    # The OpenAPI URL identifies the router model. Neither the card's title
    # nor its URL slug necessarily matches the API spelling.
    url = text(card["router_openapi_url"])
    if card["category_v2"] == "Text To Speech":
        key = text(card["id"])
        if url != f"https://{key}.endpoints.kepler.ai.cloud.ovh.net/doc/openapi.json":
            raise ValueError("Unexpected OVHcloud voice endpoint")
        return key, key
    match = re.fullmatch(
        re.escape(ROUTER) + r"/doc/([a-zA-Z0-9._-]+)/openapi\.json", url
    )
    if not match:
        raise ValueError("Unexpected OVHcloud router endpoint")
    key = match[1]
    aliases = record(card["metadata"]).get("aliases", [])
    if not isinstance(aliases, list):
        raise TypeError("Expected OVHcloud model aliases")
    # Preserve existing lowercase URLs only for explicitly published aliases.
    return (key.lower() if key.lower() in aliases else key), key


def price_keys(body: bytes) -> dict[str, str]:
    return dict(identity(card) for card in cards(body))


def catalog_rates(kind: str, usage: Object) -> list[Rate]:
    prices = rows(usage["pricing"])
    usd = {text(p["price_unit"]): decimal(p["price_usd"]) for p in prices}
    if len(usd) != len(prices):
        raise ValueError("Repeated OVHcloud billing unit")
    if kind == "transcription" and usd.keys() == {"audio_duration_seconds"}:
        return [
            Rate(
                modality="audio",
                direction="input",
                unit="second",
                quantity=1,
                price=usd["audio_duration_seconds"],
            )
        ]
    if kind == "speech" and usd.keys() == {"million_input_chars"}:
        return [
            Rate(
                modality="text",
                direction="input",
                unit="character",
                quantity=MILLION,
                price=usd["million_input_chars"],
            )
        ]
    if kind == "image" and usd.keys() == {"per_image"}:
        return [
            Rate(
                modality="image",
                direction="output",
                unit="image",
                quantity=1,
                price=usd["per_image"],
            )
        ]
    expected = {INPUT, OUTPUT} if kind == "chat" else {INPUT}
    if kind in {"speech", "transcription", "image"} or usd.keys() != expected:
        raise ValueError("Unexpected OVHcloud price units")
    # The API zero-fills charges outside its token table. Only a separately
    # published free rate with both units can establish a free chat pair.
    if kind == "chat" and not any(usd.values()):
        return tokens(usd[INPUT], usd[OUTPUT])
    return []


def parse(body: bytes) -> list[Offering]:
    result = []
    for card in cards(body):
        key, model_id = identity(card)
        meta = record(card["metadata"])
        kind = KINDS[text(card["category_v2"])]
        caps = record(record(meta["model_specs"])["capabilities"])
        inputs = caps["input_modality"]
        if not isinstance(inputs, list):
            raise TypeError("Missing OVHcloud input modalities")
        if not isinstance(card["available"], bool):
            raise TypeError("Invalid OVHcloud availability")
        row = listing(
            "ovhcloud",
            "OVHcloud",
            CATALOG,
            key,
            catalog_rates(kind, record(meta["usage_information"])),
            name=model_id,
            kind=kind,
            inputs=["audio" if value == "sound" else text(value) for value in inputs],
            outputs=[OUTPUTS.get(kind, "text")],
        )
        end = text(record(meta["publishing_information"])["model_eol_date"])
        if end != "None":
            row.retirement = datetime.strptime(end, "%d/%m/%Y").date()
        elif not card["available"]:
            continue
        result.append(row)
    return result


def notices(_body: bytes, models: list[Offering]) -> dict[str, Notice | None]:
    return {
        item.upstream_id: (
            Notice(retirement=item.retirement) if item.retirement else None
        )
        for item in models
    }


def token_rates(row: Object) -> list[Rate]:
    price = record(row["pricing"])
    if row["object"] != "model" or any(
        type(size) is not int or size < 0
        for size in (row["context_length"], row["max_completion_tokens"])
    ):
        raise ValueError("Invalid OVHcloud model")
    if price["currency_unit"] != "USD" or any(
        decimal(price[c])
        for c in ("request", "image", "input_cache_reads", "input_cache_writes")
    ):
        raise ValueError("Unsupported OVHcloud pricing")
    incoming = per_million(price["prompt"])
    outgoing = per_million(price["completion"])
    if not (incoming or outgoing):
        return []
    if not row["context_length"]:
        raise ValueError("Unexpected charge for a non-token model")
    rates = tokens(incoming, outgoing)
    if row["max_completion_tokens"] == 0:
        if outgoing:
            raise ValueError("Unexpected output charge for an input-only model")
        if row["id"] != "clef-flash":
            return rates[:1]
    return rates


def token_sheet(body: bytes) -> dict[str, Tariff]:
    payload = document(body)
    if payload["object"] != "list":
        raise ValueError("Expected OVHcloud router models")
    result: dict[str, Tariff] = {}
    models = rows(payload["data"])
    if len({text(row["id"]) for row in models}) != len(models):
        raise ValueError("Repeated OVHcloud model")
    for row in models:
        if rates := token_rates(row):
            result[text(row["id"])] = Tariff(rates=rates)
    return result


feed = ProviderFeed(
    "ovhcloud",
    "OVHcloud AI Endpoints",
    CATALOG,
    parse,
    price_keys=price_keys,
    notices=notices,
)
pricing = RateFeed(
    "ovhcloud", "OVHcloud token prices", MODELS, token_sheet, prefer_over_directory=True
)
