"""Bedrock Runtime SKUs for each calling region, separate from Mantle."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..schemas.catalog import Offering, Route
from ..schemas.pricing import Direction, Modality, Rate, RateOverride, Tariff, Unit
from . import bedrock_tokens
from .aws import RegionalOffer, on_demand
from .bedrock_profiles import profiles
from .documents.tables import tier
from .listings import MILLION, listing

PREFIXES = {
    "us-east-1": "USE1",
    "us-west-2": "USW2",
    "eu-west-1": "EU",
    "eu-central-1": "EUC1",
    "ap-south-1": "APS3",
    "ap-southeast-1": "APS1",
}
SCALES = {
    "token": {"1K tokens": 1000, "1k tokens": 1000, "1M tokens": 1},
    "image": {"Images Processed": 1},
    "second": {"seconds": 1},
}


@dataclass(frozen=True)
class Meter:
    suffix: str
    modality: Modality
    direction: Direction = "input"
    unit: Unit = "token"
    resolution: str | None = None


TEXT = Meter("input-tokens", "text")
SONIC = (
    Meter("text-input-tokens", "text"),
    Meter("text-output-tokens", "text", "output"),
    Meter("speech-input-tokens", "audio"),
    Meter("speech-output-tokens", "audio", "output"),
)
MULTIMODAL = (
    TEXT,
    Meter("input-standard-image", "image", unit="image", resolution="STANDARD_IMAGE"),
    Meter("input-document-image", "image", unit="image", resolution="DOCUMENT_IMAGE"),
    Meter("input-audio-second", "audio", unit="second"),
    Meter("input-video-second", "video", unit="second"),
)
# Exact usage type prefixes and Runtime IDs from the Bedrock model cards.
MODELS: dict[str, tuple[str, tuple[Meter, ...]]] = {
    "TitanEmbeddingsG1-Text": ("amazon.titan-embed-text-v1", (TEXT,)),
    "TitanEmbeddingV2-Text": ("amazon.titan-embed-text-v2:0", (TEXT,)),
    "TitanEmbeddingsG1-Image": (
        "amazon.titan-embed-image-v1",
        (TEXT, Meter("input-image", "image", unit="image")),
    ),
    "NovaSonic2.0": ("amazon.nova-2-sonic-v1:0", SONIC),
    "NovaSonic2.5": ("amazon.nova-2-5-sonic", SONIC),
    "NovaMultiModalEmbeddings": (
        "amazon.nova-2-multimodal-embeddings-v1:0",
        MULTIMODAL,
    ),
}


def products(region: str, data: RegionalOffer) -> dict[str, str]:
    known = {
        f"{stem}-{meter.suffix}{suffix}"
        for stem, (_, group) in MODELS.items()
        for meter in group
        for suffix in ("", "-batch")
    }
    known.update(
        usage for profile in profiles(region) for _, _, usage in profile.meters()
    )
    found: dict[str, str] = {}
    for sku, product in data["products"].items():
        attrs = product["attributes"]
        area, _, name = attrs["usagetype"].partition("-")
        if name not in known:
            continue
        if (
            area != PREFIXES.get(region)
            or attrs["regionCode"] != region
            or attrs["servicecode"] != "AmazonBedrock"
            or product["sku"] != sku
            or name in found
        ):
            raise ValueError("Mismatched or duplicate Bedrock Runtime SKU")
        found[name] = sku
    return found


def rates(
    meters: tuple[Meter, ...], prices: dict[str, dict[str, Decimal]]
) -> list[Rate]:
    result: dict[tuple[Modality, Direction], Rate] = {}
    for meter in meters:
        base = prices["standard"][meter.suffix]
        rate = result.setdefault(
            (meter.modality, meter.direction),
            Rate(
                modality=meter.modality,
                direction=meter.direction,
                unit=meter.unit,
                quantity=MILLION if meter.unit == "token" else 1,
                price=base,
                require_match=bool(meter.resolution),
            ),
        )
        for service, amounts in prices.items():
            if meter.resolution:
                # Document images have a different batch discount, so select
                # the exact combination of detail level and processing mode.
                when = {
                    "input_resolution": {"equals": meter.resolution},
                    "batch": {"equals": service == "batch"},
                }
            elif service == "standard":
                continue
            else:
                when = tier(service)
            rate.overrides.append(RateOverride(when=when, price=amounts[meter.suffix]))
    return list(result.values())


def routes(region: str, url: str, data: RegionalOffer) -> list[Offering]:
    found = products(region, data)
    result = list(bedrock_tokens.routes(region, url, data, found))
    for stem, (key, meters) in MODELS.items():
        prices: dict[str, dict[str, Decimal]] = {}
        skus = {}
        dates: list[date] = []
        for service, suffix in (("standard", ""), ("batch", "-batch")):
            for meter in meters:
                sku = found.get(f"{stem}-{meter.suffix}{suffix}")
                if sku:
                    amount, effective = on_demand(data, sku, SCALES[meter.unit])
                    prices.setdefault(service, {})[meter.suffix] = amount
                    skus[f"{service}/{meter.suffix}"] = sku
                    dates.append(effective)
        if not prices:
            continue
        if "standard" not in prices or any(
            len(t) != len(meters) for t in prices.values()
        ):
            raise ValueError("Incomplete Bedrock Runtime rates")
        route = Route(
            id="bedrock-runtime/" + region,
            region=region,
            skus=skus,
            source=url,
            tariff=Tariff(rates=rates(meters, prices), effective_from=max(dates)),
        )
        result.append(
            listing(
                "amazon-bedrock",
                "Amazon Bedrock",
                url,
                key,
                [],
                routes=[route],
                kind="realtime" if meters == SONIC else "embedding",
            )
        )
    return result
