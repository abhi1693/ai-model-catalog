from datetime import datetime
from decimal import Decimal

import httpx
import pytest

from catalog.services.merge import enrich
from catalog.services.schedule import schedule
from catalog.sources.listings import listing, tokens
from catalog.sources.models_dev.endpoints import CATALOG
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.nearai import nano, page
from tests.test_estimates import quote
from tests.test_provider_pricing import parsed

URL = "https://cloud-api.near.ai/v1/model/list?limit=1000"


def test_native_tiers_apply_to_the_entire_prompt_and_only_published_combinations() -> (
    None
):
    model, decision = parsed("nearai", page())
    assert model.upstream_id == "openai/gpt-5.4" and model.price_source == URL
    assert model.context == 1050000 and model.inputs == ["text", "image"]
    assert source_origin(URL, "nearai") == "official"
    assert source_origin(URL, "openai") is None
    assert model.prices and model.prices.input == Decimal("2.5")
    (long,) = model.prices.tiers
    assert long.above_tokens == 272000 and long.output == Decimal("22.50")
    assert quote(
        model, input_tokens=271000, cache_read_tokens=1000, output_tokens=100
    ).total == Decimal("0.67925")
    assert quote(
        model, input_tokens=271001, cache_read_tokens=1000, reasoning_tokens=100
    ).total == Decimal("1.357755")
    assert quote(model, cache_read_tokens=1000, service_tier="flex").total == Decimal(
        "0.00013"
    )
    assert quote(
        model, input_tokens=273000, output_tokens=1000, service_tier="flex"
    ).total == Decimal("0.69375")
    assert quote(model, input_tokens=1000, service_tier="priority").total == Decimal(
        "0.005"
    )
    assert quote(model, input_tokens=273000, service_tier="priority").total is None
    assert quote(model, cache_write_tokens=1000).total is None
    assert decision.model_type == "decision"
    assert quote(
        decision, input_tokens=1000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.000042")
    other = listing(
        "nearai", "NEAR", CATALOG, model.upstream_id, tokens(Decimal(1), Decimal(15))
    )
    merged = enrich(model, other, pricing_only=True)
    assert merged.source == CATALOG and merged.price_source == URL
    assert merged.comparisons[0].differences == ["input"]


def test_cache_creation_is_not_inherited_across_tiers() -> None:
    data = page()
    tiers = data["models"][0]["textPricing"]["tiers"]
    assert isinstance(tiers, dict)
    tiers["default"]["short"]["cacheWrite"] = "3.125"
    model, _ = parsed("nearai", data)
    assert quote(model, cache_write_tokens=1000).total == Decimal("0.003125")
    assert quote(model, cache_write_tokens=1000, input_tokens=272000).total is None
    assert quote(model, cache_write_tokens=1000, service_tier="flex").total is None


def test_future_rates_replace_cache_prices_at_the_utc_instant() -> None:
    data = page()
    data["models"][1]["upcomingPricing"] = {
        "effectiveAt": "2027-02-01T00:30:00+01:00",
        "pricing": {
            "inputCostPerToken": nano(100),
            "outputCostPerToken": nano(0),
            "costPerImage": nano(0),
        },
    }
    _, model = parsed("nearai", data)
    assert quote(
        model, input_tokens=1000, cache_read_tokens=10, at="2027-01-31T23:29Z"
    ).total == Decimal("0.000042")
    assert quote(model, input_tokens=1000, at="2027-01-31T23:30Z").total == Decimal(
        "0.0001"
    )
    assert quote(model, cache_read_tokens=10, at="2027-02-01T00:00Z").total is None


def test_specialized_models_keep_distinct_units_and_exact_ids() -> None:
    data = page()
    row = data["models"][1]
    row.pop("cacheReadCostPerToken")
    architecture = row["metadata"]["architecture"]
    assert isinstance(architecture, dict)
    row["modelId"] = "black-forest-labs/FLUX.2-klein-4B"
    architecture["outputModalities"] = ["image"]
    row["costPerImage"] = nano(12000000)
    row["metadata"]["maxOutputLength"] = 1
    _, image = parsed("nearai", data)
    assert image.output_limit is None
    assert quote(image, images=2).total == Decimal("0.024")
    assert quote(image, input_tokens=100).total is None
    row["costPerImage"] = nano(0)
    for key, output, kind in [
        ("Qwen/Qwen3-Embedding-0.6B", "embedding", "embedding"),
        ("Qwen/Qwen3-Reranker-0.6B", "text", "reranking"),
        ("openai/privacy-filter", "text", "extraction"),
    ]:
        row["modelId"] = key
        architecture["outputModalities"] = [output]
        _, item = parsed("nearai", data)
        assert item.model_type == kind
        if kind == "reranking":
            assert item.outputs == ["reranking"]
        assert quote(item, input_tokens=1000).total == Decimal("0.000042")
        assert quote(item, output_tokens=100).total is None
    architecture["inputModalities"] = ["audio"]
    assert len(parsed("nearai", data)) == 1


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("currency", "EUR"),
        ("unit", "token"),
        ("version", True),
        ("longContextThreshold", 0),
        ("tiers", {}),
        ("surcharge", "0.1"),
    ],
)
def test_unknown_text_profiles_cannot_be_flattened(key: str, value: object) -> None:
    data = page()
    data["models"][0]["textPricing"][key] = value
    with pytest.raises((ValueError, KeyError)):
        parsed("nearai", data)


@pytest.mark.anyio
async def test_incomplete_or_invalid_public_pages_preserve_previous_verification() -> (
    None
):
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "nearai")
    replies: list[object] = [page()]
    for key, value in [
        ("amount", -1),
        ("scale", 6),
        ("currency", "EUR"),
        ("amount", True),
        ("amount", 12),
    ]:
        data = page()
        data["models"][0]["inputCostPerToken"][key] = value
        replies.append(data)
    duplicate = page()
    duplicate["models"][1]["modelId"] = "openai/gpt-5.4"
    replies.extend(
        [
            duplicate,
            dict(page(), total=3),
            dict(page(), offset=1),
            dict(page(), limit=1),
        ]
    )

    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL and "authorization" not in request.headers
        return (
            httpx.Response(200, json=replies.pop(0)) if replies else httpx.Response(503)
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        fresh, saved = await feed.fetch(client)
        assert saved and not fresh.stale
        for _ in range(len(replies) + 1):
            stale, kept = await feed.fetch(client)
            assert stale.stale and stale.checked_at == fresh.checked_at
            assert kept and kept.models == saved.models


def test_publication_replaces_expired_context_and_service_tiers() -> None:
    data = page()
    row = data["models"][0]
    new = page()["models"][0]["textPricing"]
    new["longContextThreshold"] = 150000
    tiers = new["tiers"]
    assert isinstance(tiers, dict)
    del tiers["flex"]
    row["upcomingPricing"] = {
        "effectiveAt": "2027-02-01T00:30:00Z",
        "pricing": {
            "inputCostPerToken": nano(2500),
            "outputCostPerToken": nano(15000),
            "cacheReadCostPerToken": nano(250),
            "costPerImage": nano(0),
            "textPricing": new,
        },
    }
    model, _ = parsed("nearai", data)
    for instant, threshold in [
        ("2027-02-01T00:29Z", 272000),
        ("2027-02-01T00:30Z", 150000),
    ]:
        (current,), _ = schedule([model], datetime.fromisoformat(instant))
        assert current.prices
        assert [r.above_tokens for r in current.prices.tiers] == [threshold]
    assert quote(model, input_tokens=200000, at="2027-02-01T00:30Z").total == Decimal(1)
    assert (
        quote(
            model, input_tokens=200000, service_tier="flex", at="2027-02-01T00:30Z"
        ).total
        is None
    )


def test_unrecognized_charges_do_not_silently_drop_from_estimates() -> None:
    data = page()
    tiers = data["models"][0]["textPricing"]["tiers"]
    assert isinstance(tiers, dict)
    for field in (tiers["default"]["long"], tiers["priority"]):
        field["newSurcharge"] = "10"
        with pytest.raises(ValueError):
            parsed("nearai", data)
        del field["newSurcharge"]
    row = data["models"][1]
    row["costPerImage"] = nano(1)
    with pytest.raises(ValueError):
        parsed("nearai", data)
    row["costPerImage"] = nano(0)
    row["metadata"]["architecture"] = {
        "inputModalities": "text",
        "outputModalities": ["text"],
    }
    with pytest.raises(TypeError):
        parsed("nearai", data)
    row["metadata"]["architecture"] = {
        "inputModalities": ["text"],
        "outputModalities": ["text"],
    }
    row["metadata"]["supportedFeatures"] = "no reasoning"
    with pytest.raises(TypeError):
        parsed("nearai", data)
