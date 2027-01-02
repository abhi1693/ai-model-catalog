"""Amazon Runtime charges must stay separate from Mantle and inference profiles."""

from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Catalog
from catalog.services.refresh import refresh
from catalog.sources import bedrock
from catalog.sources.aws import RegionalOffer
from catalog.sources.listings import listing
from catalog.sources.registry import SourceRegistry
from tests.bedrock import pricelist
from tests.test_estimates import quote

REGION = "us-east-1"
ROUTE = "bedrock-runtime/us-east-1"
SONIC = "amazon.nova-2-5-sonic"
TITAN = "amazon.titan-embed-image-v1"
NOVA = "amazon.nova-2-multimodal-embeddings-v1:0"


def add(
    data: RegionalOffer,
    suffix: str,
    amount: str,
    unit: str = "1K tokens",
    sku: str = "",
) -> None:
    key = sku or suffix
    data["products"][key] = {
        "sku": key,
        "attributes": {
            "usagetype": "USE1-" + suffix,
            "regionCode": REGION,
            "servicecode": "AmazonBedrock",
            "model": "Misleading display name",
        },
    }
    data["terms"]["OnDemand"][key] = {
        "offer": {
            "sku": key,
            "effectiveDate": "2026-12-01T00:00:00Z",
            "priceDimensions": {
                "flat": {
                    "beginRange": "0",
                    "endRange": "Inf",
                    "unit": unit,
                    "pricePerUnit": {"USD": amount},
                },
            },
        }
    }


def inventory() -> RegionalOffer:
    data = pricelist()
    for field, price in (
        ("speech-input", "0.003"),
        ("speech-output", "0.012"),
        ("text-input", "0.00033"),
        ("text-output", "0.00275"),
    ):
        add(data, "NovaSonic2.5-" + field + "-tokens", price, "1k tokens")
    add(data, "NovaSonic2.5-speech-input-tokens-custom-model", "999")
    add(data, "TitanEmbeddingsG1-Text-input-tokens", "0.0001")
    add(data, "TitanEmbeddingV2-Text-input-tokens", "0.00002")
    add(data, "TitanEmbeddingV2-Text-input-tokens-batch", "0.00001")
    for name, unit, price, batch in [
        ("TitanEmbeddingsG1-Image-input-tokens", "1K tokens", "0.0008", "0.0004"),
        (
            "TitanEmbeddingsG1-Image-input-image",
            "Images Processed",
            "0.00006",
            "0.00003",
        ),
        ("NovaMultiModalEmbeddings-input-tokens", "1K tokens", "0.000135", "0.0000675"),
        (
            "NovaMultiModalEmbeddings-input-standard-image",
            "Images Processed",
            "0.00006",
            "0.00003",
        ),
        (
            "NovaMultiModalEmbeddings-input-document-image",
            "Images Processed",
            "0.0006",
            "0.00048",
        ),
        ("NovaMultiModalEmbeddings-input-video-second", "seconds", "0.0007", "0.00056"),
        (
            "NovaMultiModalEmbeddings-input-audio-second",
            "seconds",
            "0.00014",
            "0.000112",
        ),
    ]:
        add(data, name, price, unit)
        add(data, name + "-batch", batch, unit)
    return data


def test_runtime_token_image_and_audio_charges_use_their_own_units() -> None:
    models = {r.upstream_id: r for r in bedrock.parse(REGION, inventory())}
    assert set(models) == {
        SONIC,
        TITAN,
        NOVA,
        "amazon.titan-embed-text-v1",
        "amazon.titan-embed-text-v2:0",
        "openai.gpt-oss-120b",
    }
    assert models["openai.gpt-oss-120b"].routes[0].id == "bedrock-mantle/us-east-1"
    (route,) = models[SONIC].routes
    assert route.id == ROUTE and route.region == REGION
    assert route.source == bedrock.BASE + REGION + "/index.json"
    assert (
        len(route.skus) == 4
        and "NovaSonic2.5-speech-input-tokens" in route.skus.values()
    )
    audio = quote(
        models[SONIC],
        route=ROUTE,
        input_tokens=1000,
        output_tokens=1000,
        audio_input_tokens=1000,
        audio_output_tokens=1000,
    )
    assert audio.total == Decimal("0.01808") and all(
        line.source == route.source for line in audio.lines
    )
    assert quote(models[SONIC], region=REGION, audio_input_seconds=4).total is None
    assert (
        quote(models[SONIC], region=REGION, audio_input_tokens=10, batch=True).total
        is None
    )
    assert quote(
        models[TITAN], region=REGION, input_tokens=1000, input_images=2
    ).total == Decimal("0.00092")
    assert quote(
        models[TITAN], route=ROUTE, input_tokens=1000, input_images=2, batch=True
    ).total == Decimal("0.00046")
    v1 = models["amazon.titan-embed-text-v1"]
    assert quote(v1, input_tokens=1000, route=ROUTE).total == Decimal("0.0001")
    assert quote(v1, input_tokens=1000, route=ROUTE, batch=True).total is None
    v2 = models["amazon.titan-embed-text-v2:0"]
    assert quote(v2, input_tokens=1000, route=ROUTE, batch=True).total == Decimal(
        "0.00001"
    )


def test_nova_embeddings_select_document_or_standard_images_and_exact_batch_rates() -> (
    None
):
    m = next(
        row for row in bedrock.parse(REGION, inventory()) if row.upstream_id == NOVA
    )
    assert quote(m, route=ROUTE, input_images=1).total is None
    assert quote(m, route=ROUTE, input_images=1, input_resolution="other").total is None
    assert quote(
        m, route=ROUTE, input_images=1, input_resolution="STANDARD_IMAGE"
    ).total == Decimal("0.00006")
    assert quote(
        m, route=ROUTE, input_images=1, input_resolution="DOCUMENT_IMAGE"
    ).total == Decimal("0.0006")
    assert quote(
        m, route=ROUTE, input_images=1, input_resolution="STANDARD_IMAGE", batch=True
    ).total == Decimal("0.00003")
    assert quote(
        m, route=ROUTE, input_images=1, input_resolution="DOCUMENT_IMAGE", batch=True
    ).total == Decimal("0.00048")
    assert quote(
        m,
        route=ROUTE,
        input_tokens=1000,
        audio_input_seconds=2,
        video_input_seconds=3,
        batch=True,
    ).total == Decimal("0.0019715")


def test_reject_conflicting_or_incomplete_runtime_skus() -> None:
    data = inventory()
    field = "NovaSonic2.5-text-input-tokens"
    add(data, field, "0.1", sku="another")
    with pytest.raises(ValueError):
        bedrock.parse(REGION, data)
    for attr in ["regionCode", "servicecode", "usagetype"]:
        data = inventory()
        a = data["products"][field]["attributes"]
        a[attr] = "USW2-" + field if attr == "usagetype" else "other"
        with pytest.raises(ValueError):
            bedrock.parse(REGION, data)
    for key in [
        field,
        "TitanEmbeddingsG1-Image-input-image-batch",
        "NovaMultiModalEmbeddings-input-document-image",
    ]:
        data = inventory()
        del data["products"][key]
        with pytest.raises(ValueError):
            bedrock.parse(REGION, data)


@pytest.mark.anyio
async def test_runtime_only_joins_matching_listings_and_retains_verified_prices_on_failure() -> (
    None
):
    async def directory(_: httpx.AsyncClient, __: frozenset[str]) -> Catalog:
        return Catalog(
            models=[
                listing(
                    "amazon-bedrock",
                    "Amazon Bedrock",
                    "https://example.org",
                    k,
                    [],
                    kind="embedding",
                )
                for k in [TITAN, "us." + TITAN, TITAN + ":0"]
            ],
            sources=[],
        )

    feed = bedrock.feeds[0]
    sources = SourceRegistry(regions=(feed,), directories=(directory,))
    broken = inventory()
    broken["terms"]["OnDemand"]["TitanEmbeddingsG1-Image-input-image"]["offer"][
        "priceDimensions"
    ]["flat"]["unit"] = "seconds"
    responses = iter(
        [
            httpx.Response(200, json=inventory()),
            httpx.Response(200, json=broken),
            httpx.Response(503),
        ]
    )

    def read(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == feed.url and "authorization" not in request.headers
        return next(responses)

    checked = None
    for index in range(3):
        result = await refresh(httpx.MockTransport(read), sources=sources)
        (source,) = result.sources
        if not index:
            checked = source.checked_at
        assert checked and source.checked_at == checked and source.stale == (index > 0)
        match, geo, other = result.models
        assert match.has_rates and not geo.routes and not other.routes
        assert quote(match, region=REGION, input_images=1).total == Decimal("0.00006")
