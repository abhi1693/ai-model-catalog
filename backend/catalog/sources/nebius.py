"""Public Token Factory prices per million tokens, distinct from GPU rentals."""

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Rate
from .documents.tables import pair
from .feeds import ProviderFeed
from .listings import MILLION, decimal, listing
from .references import Object, document, record, rows, text

URL = "https://nebius.com/token-factory/models"
PUBLIC = "https://tokenfactory.nebius.com/endpoints/public/"
UNITS = {"inputPer1M", "cachedInputPer1M", "outputPer1M"}


def rates(model: Object, key: str) -> list[Rate]:
    # The public endpoint and its Base flavor must quote the same exact ID.
    # Fast variants are separate models, even when their titles coincide.
    (base,) = rows(model["flavors"])
    prices = record(model["prices"])
    if (
        model["endpointUrl"] != PUBLIC + key
        or base["name"] != "Base"
        or base["modelId"] != key
        or base["prices"] != prices
        or prices.keys() != UNITS
    ):
        raise ValueError("Ambiguous Nebius public price")
    prompt = decimal(prices["inputPer1M"])
    cached = prices["cachedInputPer1M"]
    output = prices["outputPer1M"]
    if model["modality"] == "embedding":
        if output is not None or cached is not None:
            raise ValueError("Unexpected Nebius embedding charge")
        return [
            Rate(modality="text", direction="input", price=prompt, quantity=MILLION)
        ]
    if model["modality"] not in ("text2text", "image2text"):
        raise ValueError("Unknown Nebius token modality")
    cache = CacheCost(read=decimal(cached)) if cached is not None else None
    reasoning = record(model["capabilities"]).get("reasoning") is True
    return pair(prompt, decimal(output), cache, reasoning=reasoning)


def offering(model: Object) -> Offering:
    key = text(model["id"])
    inputs = model["inputModalities"]
    if not isinstance(inputs, list):
        raise TypeError("Invalid Nebius input modalities")
    embedding = model["modality"] == "embedding"
    outputs = ["embedding" if embedding else "text"]
    if "text" not in inputs or model["outputModalities"] != outputs:
        raise ValueError("Mismatched Nebius token modalities")
    return listing(
        "nebius",
        "Nebius Token Factory",
        URL,
        key,
        rates(model, key),
        name=text(model["name"]),
        kind="embedding" if embedding else "chat",
        inputs=[text(entry) for entry in inputs],
        outputs=outputs,
    )


def parse(body: bytes) -> list[Offering]:
    # Read only the published catalog JSON, without executing page scripts.
    _, data = body.split(b'<script id="__NEXT_DATA__" type="application/json">')
    payload, _ = data.split(b"</script>", 1)
    props = record(record(document(payload)["props"])["pageProps"])
    catalog = record(props["tokenFactoryCatalog"])
    result = []
    for model in rows(catalog["models"]):
        public = record(model["availability"])["public_endpoint"]
        deprecated = model["isDeprecated"]
        if not isinstance(public, bool) or not isinstance(deprecated, bool):
            raise TypeError("Unknown Nebius endpoint availability")
        if public and not deprecated:
            result.append(offering(model))
    return result


feed = ProviderFeed(
    "nebius", "Nebius Token Factory pricing", URL, parse, pricing_only=True
)
