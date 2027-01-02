"""Regional Amazon Polly on-demand speech synthesis by API Engine."""

import re

from ..schemas.catalog import Offering, Route
from ..schemas.pricing import Rate, Tariff
from .aws import RegionalOffer, on_demand
from .feeds import ProviderFeed, json_models
from .listings import MILLION, listing

URL = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonPolly/current/index.json"
# Exact AWS usage dimensions. The separate "ai-SynthesizeSpeechGenerative"
# records are not the billable character meter.
ENGINES = {
    "SynthesizeSpeech-Characters": "Standard",
    "SynthesizeSpeechNeural-Characters": "Neural",
    "SynthesizeSpeechLongForm-Characters": "Long-Form",
    "SynthesizeSpeechGenerative-Characters": "Generative",
}


def speech_route(data: RegionalOffer, sku: str, region: str) -> Route:
    price, effective = on_demand(data, sku, {"Characters": MILLION})
    rate = Rate(
        modality="text",
        direction="input",
        unit="character",
        quantity=MILLION,
        price=price,
    )
    return Route(
        id=region,
        region=region,
        skus={"input_characters": sku},
        source=URL,
        tariff=Tariff(rates=[rate], effective_from=effective),
    )


def models(data: RegionalOffer) -> list[Offering]:
    if data["offerCode"] != "AmazonPolly":
        raise ValueError("Wrong AWS offer")
    engines: dict[str, dict[str, Route]] = {name: {} for name in ENGINES.values()}
    for sku, product in data["products"].items():
        attrs = product["attributes"]
        prefix, _, usage = attrs["usagetype"].partition("-")
        if usage == "ai-SynthesizeSpeechGenerative-Characters":
            continue
        name = attrs["engine"]
        region = attrs["regionCode"]
        if (
            product["sku"] != sku
            or attrs["servicecode"] != "AmazonPolly"
            or not re.fullmatch("[A-Z0-9]+", prefix)
            or name != ENGINES.get(usage)
            or not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-[1-9]\d*", region)
            or region in engines[name]
        ):
            raise ValueError("Invalid or duplicate Polly engine meter")
        engines[name][region] = speech_route(data, sku, region)

    result = []
    for name, regions in engines.items():
        if not regions:
            raise ValueError("Missing Polly engine prices")
        item = listing(
            "amazon-polly",
            "Amazon Polly",
            URL,
            name.lower(),
            [],
            name="Polly " + name,
            kind="speech",
            inputs=["text"],
            outputs=["audio"],
            routes=[regions[key] for key in sorted(regions)],
        )
        # Every route uses the same price list. No region is a global default.
        item.price_source = URL
        item.has_rates = True
        result.append(item)
    return result


parse = json_models(models)
feed = ProviderFeed("amazon-polly", "Amazon Polly pricing", URL, parse)
