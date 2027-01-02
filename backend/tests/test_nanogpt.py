"""Exercise the detailed public NanoGPT price list through the registry and quotes."""

from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Catalog, Offering, Source
from catalog.schemas.pricing import CacheCost
from catalog.services.merge import enrich
from catalog.services.pricing_info import describe_prices
from catalog.sources.listings import listing, tokens
from catalog.sources.nanogpt import feed
from catalog.sources.registry import SourceRegistry
from tests.test_estimates import quote
from tests.test_provider_pricing import parsed
from tests.test_sources import read


def text_model(key: str, **pricing: object) -> dict[str, object]:
    return {
        "id": key,
        "name": "Public model",
        "pricing": {
            "currency": "USD",
            "unit": "per_million_tokens",
            **pricing,
        },
    }


def models(*rows: dict[str, object]) -> list[Offering]:
    return parsed("nano-gpt", {"data": rows})


@pytest.mark.parametrize(
    ("model", "boundary", "at", "above", "long_input", "long_total"),
    [
        (
            text_model(
                "google/gemini-3.1-pro-preview",
                prompt=2,
                completion=12,
                highContextThresholdTokens=200000,
                inputPer1kTokensAbove200k=0.004,
                outputPer1kTokensAbove200k=0.018,
            ),
            200000,
            "0.412",
            "0.818004",
            250000,
            "1.018",
        ),
        (
            text_model(
                "openai/gpt-5.4",
                prompt=2.5,
                completion=15,
                highContextThresholdTokens=272000,
                inputPer1kTokensAbove200k=0.005,
                outputPer1kTokensAbove200k=0.0225,
            ),
            272000,
            "0.695",
            "1.382505",
            300000,
            "1.5225",
        ),
    ],
)
def test_prompt_threshold_reprices_entire_request(
    model: dict[str, object],
    boundary: int,
    at: str,
    above: str,
    long_input: int,
    long_total: str,
) -> None:
    (item,) = models(model)
    assert item.prices and item.prices.tiers[0].above_tokens == boundary
    for size, expected in [
        (boundary, at),
        (boundary + 1, above),
        (long_input, long_total),
    ]:
        result = quote(item, input_tokens=size, output_tokens=1000)
        assert result.total == Decimal(expected)
        assert {line.source for line in result.lines} == {
            "https://api.nano-gpt.com/api/v1/models?detailed=true"
        }


def test_exact_id_and_cached_input_cross_both_context_thresholds() -> None:
    (item,) = models(
        text_model(
            "lab/Foo:thinking",
            prompt=0.05,
            completion=0.4,
            cacheReadInputPer1kTokens=0.00001,
            firstContextThresholdTokens=32000,
            inputPer1kTokensAboveFirstThreshold=0.0001,
            outputPer1kTokensAboveFirstThreshold=0.0004,
            cacheReadInputPer1kTokensAboveFirstThreshold=0.00002,
            highContextThresholdTokens=256000,
            inputPer1kTokensAbove200k=0.00025,
            outputPer1kTokensAbove200k=0.002,
        )
    )
    assert item.upstream_id == "lab/Foo:thinking"
    assert item.prices
    assert [tier.above_tokens for tier in item.prices.tiers] == [32000, 256000]
    assert item.prices.cache_read == Decimal("0.01")
    assert quote(
        item, input_tokens=32000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.00362")
    assert quote(item, input_tokens=256000, output_tokens=1000).total == Decimal(
        "0.026"
    )
    assert quote(item, input_tokens=256001, output_tokens=1000).total == Decimal(
        "0.06600025"
    )
    assert item.prices.tiers[-1].cache_read is None
    assert quote(item, input_tokens=256000, cache_read_tokens=1).total is None


def test_cache_write_ttl_uses_the_selected_tier() -> None:
    (item,) = models(
        text_model(
            "lab/long",
            prompt=1,
            completion=5,
            cacheWriteInputPer1kTokens=0.00125,
            cacheWriteInputPer1kTokens1h=0.002,
            highContextThresholdTokens=200000,
            inputPer1kTokensAbove200k=0.002,
            outputPer1kTokensAbove200k=0.01,
            cacheWriteInputPer1kTokensAbove200k=0.0025,
            cacheWriteInputPer1kTokens1hAbove200k=0.004,
        )
    )
    assert quote(item, cache_write_tokens=1000, cache_ttl="5m").total == Decimal(
        "0.00125"
    )
    assert quote(item, cache_write_tokens=1000, cache_ttl="1h").total == Decimal(
        "0.002"
    )
    assert quote(item, cache_write_tokens=300000, cache_ttl="1h").total == Decimal(
        "1.2"
    )
    assert quote(item, cache_write_tokens=1000, cache_ttl="12h").total is None


def test_zero_price_and_unknown_read_are_distinct() -> None:
    items = models(
        text_model("free", prompt=0, completion=0, cacheReadInputPer1kTokens=0),
        text_model("paid", prompt=1, completion=2, cacheWriteInputPer1kTokens=0.001),
    )
    free, paid = items
    assert (
        quote(free, input_tokens=10, cache_read_tokens=10, output_tokens=10).total == 0
    )
    assert quote(paid, cache_read_tokens=10).total is None
    assert quote(paid, cache_write_tokens=1000).total == Decimal("0.001")


@pytest.mark.parametrize(
    "fields",
    [
        {
            "highContextThresholdTokens": 0,
            "inputPer1kTokensAbove200k": 1,
            "outputPer1kTokensAbove200k": 2,
        },
        {"video_request": []},
        {"cacheReadInputPer1kTokens": -1},
        {"cacheWriteInputPer1kTokens1h": "NaN"},
        {"inputPer1kTokensAbove200k": 0.0001},
        {"firstContextThresholdTokens": 1},
        {
            "firstContextThresholdTokens": 4,
            "inputPer1kTokensAboveFirstThreshold": 1,
            "outputPer1kTokensAboveFirstThreshold": 1,
            "highContextThresholdTokens": 2,
            "inputPer1kTokensAbove200k": 1,
            "outputPer1kTokensAbove200k": 1,
        },
    ],
)
def test_invalid_optional_prices_cannot_be_silently_ignored(
    fields: dict[str, object],
) -> None:
    with pytest.raises(ValueError):
        models(text_model("bad", prompt=1, completion=2, **fields))


def test_official_variable_and_request_charges_replace_directory_placeholders() -> None:

    results = []
    for item in models(
        text_model("auto-model", prompt=0, completion=0),
        text_model("fastgpt", note="per_request", request=0.015, cached_request=0),
        text_model("by-mode", note="varies_by_modality"),
        text_model(
            "summary",
            note="capped_input",
            prompt=30,
            completion=0,
            max_billable_prompt_tokens=10000,
        ),
    ):
        directory = listing(
            "nano-gpt",
            "NanoGPT",
            "https://models.dev/api.json",
            item.upstream_id,
            tokens(Decimal(0), Decimal(0)),
        )
        merged = describe_prices(
            enrich(
                item,
                directory,
                pricing_only=feed.pricing_only,
                allow_directory_prices=feed.allow_directory_prices,
            )
        )
        assert merged.prices is None
        assert merged.price_source == feed.url
        results.append(merged)
    router, fixed, by_mode, capped = results
    assert router.pricing_status == "variable"
    assert quote(router, input_tokens=500).total is None
    assert quote(fixed, requests=3).total == Decimal("0.045")
    for unsupported in (by_mode, capped):
        assert not unsupported.has_rates
        assert quote(unsupported, input_tokens=20000).total is None


def test_audio_image_and_video_keep_their_billing_units() -> None:
    audio, image, video = models(
        text_model("speech-in", prompt=1, completion=4, audio_input=3),
        text_model("picture", prompt=2, completion=12, image_output=120),
        text_model(
            "watch",
            prompt=0.044,
            completion=0.158,
            cacheReadInputPer1kTokens=0.000022,
            video_request={
                "prompt": 0.1,
                "completion": 0.4,
                "cached_prompt": 0.05,
            },
        ),
    )
    assert quote(audio, input_tokens=1000, audio_input_tokens=1000).total == Decimal(
        "0.004"
    )
    assert quote(image, image_output_tokens=1000).total == Decimal("0.12")
    assert quote(
        video, input_tokens=10000, output_tokens=2000, requests=1000
    ).total == Decimal("0.756")
    assert quote(
        video,
        input_tokens=1000,
        video_input_tokens=1000,
        cache_read_tokens=1000,
        output_tokens=1000,
    ).total == Decimal("0.00065")
    assert quote(
        video, input_video=True, input_tokens=1000, output_tokens=1000
    ).total == Decimal("0.0005")


def test_invalid_or_duplicate_response_keeps_last_checked_prices() -> None:

    registry = SourceRegistry(providers=(feed,))
    good = text_model("lab/current", prompt=1, completion=2)
    original = read(registry, {feed.url: httpx.Response(200, json={"data": [good]})})
    source = original.sources[0]
    assert source.checked_at and not source.stale
    for failure in [
        httpx.Response(503),
        httpx.Response(200, json={"data": []}),
        httpx.Response(200, json={"data": [good, good]}),
        httpx.Response(200, json={"data": [text_model("bad", prompt=1)]}),
        httpx.Response(
            200,
            json={"data": [text_model("bad", prompt=1, completion=2, currency="EUR")]},
        ),
        httpx.Response(
            200,
            json={
                "data": [text_model("bad", prompt=1, completion=2, unit="per_token")]
            },
        ),
        httpx.Response(
            200,
            json={
                "data": [text_model("bad", prompt=1, completion=2, note="new_scheme")]
            },
        ),
    ]:
        fallback = read(registry, {feed.url: failure})
        assert fallback.models == original.models
        assert fallback.sources[0].stale
        assert fallback.sources[0].checked_at == source.checked_at


def test_published_prices_use_provider_precision_and_keep_directory_identity() -> None:

    marked = "google/gemma-4-26b-a4b-it:thinking"
    plain = "google/gemma-4-26b-a4b-it"
    url = "https://models.dev/experimental/v2.0/api.json"

    async def directory(_client: httpx.AsyncClient, _direct: frozenset[str]) -> Catalog:
        return Catalog(
            sources=[Source(name="Models.dev", url=url, checked_at=None, stale=False)],
            models=[
                listing(
                    "nano-gpt",
                    "NanoGPT",
                    url,
                    key,
                    tokens(
                        Decimal("0.062"),
                        Decimal("0.224"),
                        CacheCost(read=Decimal("0.031")),
                    ),
                    name="Directory",
                    status="preview",
                )
                for key in (marked, plain, "lab/untouched")
            ],
        )

    row = text_model(
        marked,
        prompt=0.044,
        completion=0.15800000000000003,
        cacheReadInputPer1kTokens=0.000022,
    )
    equal = text_model(
        plain, prompt=0.062, completion=0.224, cacheReadInputPer1kTokens=0.000031
    )
    source = SourceRegistry(providers=(feed,), directories=(directory,))
    catalog = read(source, {feed.url: httpx.Response(200, json={"data": [row, equal]})})
    thinking, standard, other = catalog.models
    assert (
        thinking.source == url
        and thinking.name == "Directory"
        and thinking.status == "preview"
    )
    assert thinking.price_source == standard.price_source == feed.url
    assert thinking.comparisons[0].differences == ["input", "output", "cache_read"]
    assert standard.comparisons[0].differences == []
    assert quote(
        thinking, input_tokens=10000, output_tokens=2000, requests=1000
    ).total == Decimal("0.756")
    assert other.price_source == url and not other.comparisons


def test_float_noise_is_not_a_price_change() -> None:
    key = "z-ai/glm-4.7-flash"
    (direct,) = models(
        text_model(
            key,
            prompt=0.060500000000000005,
            completion=0.39999999999999997,
            cacheReadInputPer1kTokens=0.00006050000000000001,
        )
    )
    advertised = Decimal("0.0605")
    directory = listing(
        "nano-gpt",
        "NanoGPT",
        "https://models.dev/api.json",
        key,
        tokens(advertised, Decimal("0.40"), CacheCost(read=advertised)),
    )
    model = enrich(direct, directory, pricing_only=True, allow_directory_prices=False)
    assert model.comparisons[0].differences == []
    assert model.prices and model.prices.model_dump(mode="json")["input"] == "0.0605"
    assert model.prices.model_dump(mode="json")["output"] == "0.4"
    assert model.prices.model_dump(mode="json")["cache_read"] == "0.0605"
    (changed,) = models(text_model(key, prompt=0.0605000000001, completion=0.4))
    assert enrich(changed, directory).comparisons[0].differences == ["input"]


def test_historical_tier_prices_preserve_separate_charges_and_real_disagreements() -> (
    None
):
    from catalog.schemas.changes import ComparisonSummary
    from catalog.schemas.pricing import PriceEvidence, Rate
    from catalog.services.history import observed_state, state

    item, unpriced = models(
        text_model(
            "video",
            prompt=1,
            completion=2,
            cacheWriteInputPer1kTokens=0.001,
            highContextThresholdTokens=200000,
            inputPer1kTokensAbove200k=0.004,
            outputPer1kTokensAbove200k=0.008,
            cacheWriteInputPer1kTokensAbove200k=0.005,
            cacheWriteInputPer1kTokens1hAbove200k=0.008,
        ),
        text_model("auto-model", prompt=0, completion=0),
    )
    assert observed_state(state(unpriced).model_dump(mode="json")).tariff is None
    assert item.tariff
    rate = item.tariff.rates[0]
    assert rate.cache
    rate.cache.write = Decimal("1.0000000000000001")
    tier = rate.overrides[0]
    assert tier.cache
    tier.cache.write = {"5m": Decimal("5.000000000000001"), "1h": Decimal(8)}
    tier.price = Decimal("4.000000000000001")
    rate.price = Decimal("1.0000000000000001")
    extra = Rate(
        modality="image",
        direction="input",
        unit="image",
        quantity=1,
        price=Decimal("1.0000000000000001"),
        source="https://other.example",
    )
    item.tariff.rates.append(extra)
    row = state(item)
    confirmed = ComparisonSummary(
        source="https://third.example", compared=["output"], differences=[]
    )
    row.comparisons = [
        PriceEvidence(
            source=extra.source or "",
            input=Decimal(1),
            output=Decimal(3),
            differences=["input", "output"],
        ),
        confirmed,
    ]
    clean = observed_state(row.model_dump(mode="json"))
    assert clean.prices and clean.prices.input == clean.prices.cache_write == 1
    assert clean.prices.tiers[0].input == 4
    assert clean.tariff and clean.tariff.rates[-1] == extra
    writes = clean.tariff.rates[0].overrides[0].cache
    assert writes and writes.write == {"5m": Decimal(5), "1h": Decimal(8)}
    assert clean.comparisons[0].differences == ["output"]
    assert clean.comparisons[1] == confirmed
