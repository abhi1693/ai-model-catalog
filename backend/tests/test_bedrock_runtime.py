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


PRO = "amazon.nova-pro-v1:0"
MICRO = "amazon.nova-micro-v1:0"
LITE = "amazon.nova-lite-v1:0"
LITE2 = "amazon.nova-2-lite-v1:0"


def nova_text(region: str = REGION) -> RegionalOffer:
    data = pricelist(region)
    for stem, suffix, incoming, outgoing in [
        ("NovaLite", "", "0.00006", "0.00024"),
        ("NovaLite", "-batch", "0.00003", "0.00012"),
        ("NovaMicro", "", "0.000035", "0.00014"),
        ("NovaPro", "", "0.0008", "0.0032"),
        ("NovaPro", "-priority", "0.0014", "0.0056"),
        ("NovaPro", "-latency-optimized", "0.001", "0.004"),
        ("NovaPro", "-custom-model", "99", "999"),
        ("Nova2.0Lite", "", "0.00033", "0.00275"),
        ("Nova2.0Lite", "-cross-region-global", "0.0003", "0.0025"),
        ("Nova2.0Lite", "-flex-cross-region-global", "0.00015", "0.00125"),
        ("Nova2.0Lite", "-cross-region-global-batch", "0.00014", "0.00121"),
    ]:
        add(data, stem + "-input-tokens" + suffix, incoming)
        add(data, stem + "-output-tokens" + suffix, outgoing)
    add(data, "NovaPro-cache-read-input-token-count", "0.0002")
    add(data, "NovaPro-cache-read-input-token-count-priority", "0.00035")
    add(data, "NovaPro-cache-write-input-token-count-priority", "0")
    add(data, "NovaLite-cache-read-input-token-count", "0.000015")
    add(
        data, "Nova2.0Lite-cache-read-input-token-count-cross-region-global", "0.000075"
    )
    prefix = {
        REGION: "USE1",
        "us-west-2": "USW2",
        "eu-west-1": "EU",
        "ap-south-1": "APS3",
    }[region]
    for product in data["products"].values():
        attrs = product["attributes"]
        attrs["regionCode"] = region
        attrs["usagetype"] = attrs["usagetype"].replace("USE1-", prefix + "-")
    return data


def test_nova_preserves_each_service_tier_including_missing_and_free_cache_writes() -> (
    None
):
    rows = {m.upstream_id: m for m in bedrock.parse(REGION, nova_text())}
    m = rows[PRO]
    (route,) = m.routes
    assert route.id == ROUTE
    assert route.skus["priority/input-tokens"] == "NovaPro-input-tokens-priority"
    assert quote(
        m, route=ROUTE, input_tokens=1000, cache_read_tokens=1000
    ).total == Decimal("0.001")
    assert quote(m, route=ROUTE, cache_write_tokens=1000, cache_ttl="5m").total is None
    assert quote(
        m,
        region=REGION,
        input_tokens=1000,
        output_tokens=1000,
        cache_read_tokens=2000,
        cache_write_tokens=1000,
        cache_ttl="5m",
        service_tier="priority",
    ).total == Decimal("0.0077")
    assert (
        quote(
            m,
            route=ROUTE,
            cache_write_tokens=10,
            cache_ttl="1h",
            service_tier="priority",
        ).total
        is None
    )
    assert (
        quote(m, route=ROUTE, input_tokens=1, service_tier="latency-optimized").total
        is None
    )
    assert quote(
        rows["us." + PRO],
        route=ROUTE,
        input_tokens=1000,
        service_tier="latency-optimized",
    ).total == Decimal("0.001")
    assert quote(
        rows[LITE], route=ROUTE, input_tokens=1000, batch=True
    ).total == Decimal("0.00003")
    assert (
        quote(rows[LITE], route=ROUTE, cache_read_tokens=1000, batch=True).total is None
    )


def test_nova_global_meters_never_reprice_geographic_or_in_region_inference() -> None:
    rows = {m.upstream_id: m for m in bedrock.parse(REGION, nova_text())}
    assert LITE2 not in rows
    local, worldwide = rows["us." + LITE2], rows["global." + LITE2]
    assert quote(local, route=ROUTE, input_tokens=1000).total == Decimal("0.00033")
    assert quote(local, route=ROUTE, cache_read_tokens=1000).total is None
    assert quote(
        worldwide, route=ROUTE, input_tokens=1000, cache_read_tokens=1000
    ).total == Decimal("0.000375")
    assert quote(
        worldwide,
        route=ROUTE,
        input_tokens=1000,
        reasoning_tokens=1000,
        service_tier="flex",
    ).total == Decimal("0.0014")
    assert quote(
        worldwide, route=ROUTE, output_tokens=1000, batch=True
    ).total == Decimal("0.00121")
    assert (
        quote(
            worldwide, route=ROUTE, batch=True, service_tier="flex", input_tokens=1
        ).total
        is None
    )
    assert quote(worldwide, region="eu-west-1", input_tokens=1).total is None


@pytest.mark.parametrize(
    ("region", "ids"),
    [
        (
            REGION,
            {PRO, MICRO, LITE, "us." + PRO, "us." + MICRO, "us." + LITE, "us." + LITE2},
        ),
        ("us-west-2", {LITE, "us." + PRO, "us." + MICRO, "us." + LITE, "us." + LITE2}),
        ("eu-west-1", {"eu." + PRO, "eu." + MICRO, "eu." + LITE, "eu." + LITE2}),
        ("ap-south-1", {"apac." + PRO, "apac." + LITE}),
    ],
)
def test_nova_profiles_use_only_documented_ids_and_calling_regions(
    region: str, ids: set[str]
) -> None:
    rows = {m.upstream_id: m for m in bedrock.parse(region, nova_text(region))}
    assert set(rows) == ids | {"global." + LITE2, "openai.gpt-oss-120b"}
    if region == "us-west-2":
        assert (
            quote(rows[LITE], region=region, input_tokens=1, batch=True).total is None
        )
        assert quote(
            rows["us." + LITE], region=region, input_tokens=1000, batch=True
        ).total == Decimal("0.00003")


@pytest.mark.parametrize(
    "key",
    [
        "NovaMicro-output-tokens",
        "NovaPro-input-tokens-priority",
        "Nova2.0Lite-output-tokens-cross-region-global",
    ],
)
def test_nova_rejects_partial_token_pairs(key: str) -> None:
    data = nova_text()
    del data["products"][key]
    with pytest.raises(ValueError):
        bedrock.parse(REGION, data)


def test_nova_cannot_publish_a_tier_without_its_own_standard_pair() -> None:
    data = nova_text()
    del data["products"]["Nova2.0Lite-input-tokens-cross-region-global"]
    del data["products"]["Nova2.0Lite-output-tokens-cross-region-global"]
    with pytest.raises(ValueError, match="Incomplete Bedrock Runtime token prices"):
        bedrock.parse(REGION, data)
    del data["products"]["Nova2.0Lite-cache-read-input-token-count-cross-region-global"]
    with pytest.raises(ValueError, match="Missing Bedrock Runtime standard"):
        bedrock.parse(REGION, data)


def add_pair(
    data: RegionalOffer, stem: str, suffix: str = "", region: str = REGION
) -> None:
    for field, value in (("input", "0.00062"), ("output", "0.00185")):
        name = f"{stem}-{field}-tokens{suffix}"
        add(data, name, value)
        attrs = data["products"][name]["attributes"]
        attrs["regionCode"] = region
        prefix = {REGION: "USE1", "eu-west-1": "EU", "ap-south-1": "APS3"}[region]
        attrs["usagetype"] = prefix + "-" + name


def test_same_model_id_keeps_mantle_and_runtime_as_separate_routes() -> None:
    key = "deepseek.v3.2"
    data = pricelist(model=key)
    add_pair(data, key)
    add(data, key + "-input-tokens-priority", "0.001085")
    add(data, key + "-output-tokens-priority", "0.0032375")
    add(data, key + "-cache-read-input-token-count", "0.00001")
    (m,) = bedrock.parse(REGION, data)
    assert m.upstream_id == key
    mantle, runtime = m.routes
    assert mantle.id == "bedrock-mantle/us-east-1"
    assert runtime.id == ROUTE
    assert len(runtime.skus) == 4
    assert quote(m, region=REGION, input_tokens=1000).total is None
    assert quote(m, route=mantle.id, input_tokens=1000).total == Decimal("0.00015")
    assert quote(
        m, route=ROUTE, input_tokens=1000, output_tokens=1000
    ).total == Decimal("0.00247")
    assert quote(
        m, route=ROUTE, input_tokens=1000, output_tokens=1000, service_tier="priority"
    ).total == Decimal("0.0043225")
    assert quote(m, route=ROUTE, cache_read_tokens=1).total is None
    assert quote(m, route=ROUTE, service_tier="flex", input_tokens=1).total is None


@pytest.mark.parametrize(
    "stem,key",
    [
        ("gpt-oss-120b", "openai.gpt-oss-120b-1:0"),
        ("Kimi-K2-Thinking", "moonshot.kimi-k2-thinking"),
        ("Qwen3Coder-30B-A3B", "qwen.qwen3-coder-30b-a3b-v1:0"),
        ("Gemma-3-4B-IT", "google.gemma-3-4b-it"),
        ("Nemotron-Nano-12B-V2-VL-BF16", "nvidia.nemotron-nano-12b-v2"),
        ("Ministral-3-14b-Instruct", "mistral.ministral-3-14b-instruct"),
    ],
)
def test_runtime_ids_are_exact_even_when_mantle_uses_an_alias(
    stem: str, key: str
) -> None:
    data = pricelist()
    add_pair(data, stem)
    add_pair(data, stem, "-custom-model")
    add(data, stem + "-input-tokens-batch", "0.00007")
    add(data, stem + "-output-tokens-batch", "0.0003")
    mantle, runtime = bedrock.parse(REGION, data)
    assert mantle.upstream_id == "openai.gpt-oss-120b" and len(mantle.routes) == 1
    assert runtime.upstream_id == key
    assert quote(
        runtime, route=ROUTE, batch=True, input_tokens=1000, output_tokens=1000
    ).total == Decimal("0.00037")
    del data["products"][stem + "-input-tokens-batch"]
    with pytest.raises(ValueError, match="Incomplete"):
        bedrock.parse(REGION, data)


@pytest.mark.parametrize("region", [REGION, "eu-west-1", "ap-south-1"])
def test_runtime_meters_require_model_and_service_support_in_region(
    region: str,
) -> None:
    data = pricelist(region)
    for stem in (
        "deepseek.v3.2",
        "qwen.qwen3-coder-next",
        "minimax.minimax-m2.5",
        "DeepSeek-V3.1",
    ):
        for suffix in ("", "-flex", "-batch"):
            add_pair(data, stem, suffix, region)
    rows = {m.upstream_id: m for m in bedrock.parse(region, data)}
    assert ("deepseek.v3.2" in rows) == (region != "eu-west-1")
    assert ("deepseek.v3-v1:0" in rows) == (region != "eu-west-1")
    qwen = rows["qwen.qwen3-coder-next"]
    assert quote(qwen, region=region, input_tokens=1, service_tier="flex").total is None
    assert (
        quote(qwen, region=region, input_tokens=1, batch=True).total is not None
    ) == (region == REGION)
    m = rows["minimax.minimax-m2.5"]
    assert quote(m, region=region, input_tokens=1, batch=True).total is None
    assert quote(
        m, region=region, input_tokens=1000, service_tier="flex"
    ).total == Decimal("0.00062")
    if region != "eu-west-1":
        result = quote(
            rows["deepseek.v3-v1:0"], region=region, input_tokens=1, batch=True
        )
        assert (result.total is not None) == (region == "ap-south-1")
