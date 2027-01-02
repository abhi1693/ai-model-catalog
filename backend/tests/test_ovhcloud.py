"""The router lists token prices, including zeros for separately billed services."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Catalog
from catalog.schemas.estimates import Workload
from catalog.services.estimates import estimate
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from catalog.sources.selection import Selection
from tests import ovhcloud_fixtures as sample
from tests.test_sources import read

MODELS = "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/models"
CATALOG = "https://www.ovhcloud.com/en/public-cloud/ai-endpoints/catalog/"


def registry() -> SourceRegistry:
    selected = DEFAULT_SOURCES.selected(Selection(providers=frozenset({"ovhcloud"})))
    assert len(selected.providers) == len(selected.supplements) == 1
    return SourceRegistry(
        providers=selected.providers, supplements=selected.supplements
    )


def book(
    catalog: str = sample.CATALOG, prices: str = json.dumps(sample.MODELS)
) -> Catalog:
    return read(
        registry(),
        {
            CATALOG: httpx.Response(200, text=catalog),
            MODELS: httpx.Response(200, text=prices),
        },
    )


def test_ovh_uses_the_public_router_for_tokens_and_published_ids_for_aliases() -> None:
    data = book()
    models = {m.upstream_id: m for m in data.models}
    assert len(models) == 8 and "not-in-inventory" not in models
    assert (
        source_origin(MODELS, "ovhcloud")
        == source_origin(CATALOG, "ovhcloud")
        == "official"
    )
    assert source_origin(MODELS, "qwen") is None
    chat = models["qwen3.6-27b"]
    assert chat.inputs == ["text", "image"] and chat.upstream_id != chat.name
    assert chat.price_source == MODELS and chat.source == CATALOG
    assert chat.prices and chat.prices.cache_read is chat.prices.cache_write is None
    assert chat.retirement == date(2027, 2, 10) and chat.notice_source == CATALOG
    assert chat.status == "deprecated"
    usage = Workload(
        input_tokens=1000, output_tokens=100, at=datetime(2027, 1, 2, tzinfo=UTC)
    )
    assert estimate(chat, usage, data.sources).total == Decimal("0.000789")
    assert estimate(chat, Workload(cache_read_tokens=1), data.sources).total is None
    assert models[sample.GUARD].model_type == "moderation"
    assert sample.GUARD.lower() not in models
    assert models[sample.BGE].model_type == "embedding"
    assert estimate(
        models[sample.BGE], Workload(input_tokens=1000000), data.sources
    ).total == Decimal("0.01")
    assert (
        estimate(models[sample.BGE], Workload(output_tokens=1), data.sources).total
        is None
    )
    assert models[sample.CLEF].model_type == "decision"
    assert estimate(
        models[sample.CLEF], Workload(input_tokens=1000000), data.sources
    ).total == Decimal("0.04")


def test_ovh_does_not_mistake_zero_token_fields_for_free_audio() -> None:
    data = book()
    models = {m.upstream_id: m for m in data.models}
    speech = models[sample.WHISPER]
    assert speech.price_source == CATALOG and speech.model_type == "transcription"
    assert estimate(
        speech, Workload(audio_input_seconds=60), data.sources
    ).total == Decimal("0.0027096")
    assert estimate(speech, Workload(input_tokens=1), data.sources).total is None
    assert estimate(models[sample.IMAGE], Workload(images=1), data.sources).total == 0
    assert (
        estimate(
            models[sample.VOICE], Workload(input_characters=100), data.sources
        ).total
        == 0
    )
    assert (
        estimate(models[sample.FREE], Workload(input_tokens=200), data.sources).total
        == 0
    )


def test_ovh_outages_keep_pricing_and_listing_verification_independent() -> None:
    original = book()
    failed = book(prices='{"data":[]}')
    assert [s.stale for s in failed.sources] == [False, True]
    assert failed.sources[1].checked_at == original.sources[1].checked_at
    models = {m.upstream_id: m for m in failed.models}
    assert (
        estimate(models[sample.BGE], Workload(input_tokens=100), failed.sources).total
        is None
    )
    assert estimate(
        models[sample.WHISPER], Workload(audio_input_seconds=60), failed.sources
    ).total == Decimal("0.0027096")
    broken = book(catalog="not a model catalog")
    assert [s.stale for s in broken.sources] == [True, False]
    assert broken.sources[0].checked_at == failed.sources[0].checked_at
    chat = next(m for m in broken.models if m.upstream_id == "qwen3.6-27b")
    assert chat.retirement == date(2027, 2, 10)
    assert estimate(chat, Workload(input_tokens=100), broken.sources).total is None


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("USD", "EUR"),
        ("0.00000047", "-1"),
        ("0.00000319", "unknown"),
        ('"input_cache_reads": "0"', '"input_cache_reads": "0.01"'),
        ('"image": "0"', '"image": "0.02"'),
        ('"context_length": 8192', '"context_length": -1'),
        ('"max_completion_tokens": 100', '"max_completion_tokens": -1'),
        ('"max_completion_tokens": 100', '"max_completion_tokens": 0'),
        ('"context_length": 8192', '"context_length": 0'),
        ('"id": "whisper-large-v3"', '"id": "bge-m3"'),
        ('"object": "list"', '"object": "other"'),
        ('"id": "bge-m3"', '"id": "clef-flash"'),
    ],
)
def test_ovh_rejects_ambiguous_token_prices(before: str, after: str) -> None:
    with pytest.raises((TypeError, ValueError)):
        registry().supplements[0].parse(
            json.dumps(sample.MODELS).replace(before, after, 1).encode()
        )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("https://oai.", "https://other."),
        ("nvr-tts-de-de.endpoints", "other.endpoints"),
        ("10/02/2027", "2027/02/10"),
        ("price_usd", "price_cad"),
        ("audio_duration_seconds", "audio_duration_minutes"),
        ("Text Generation", "Video Generation"),
        ("million_input_chars", "million_input_tokens"),
    ],
)
def test_ovh_rejects_unverified_inventory_and_currency(before: str, after: str) -> None:
    with pytest.raises((ValueError, TypeError, KeyError)):
        registry().providers[0].parse(sample.CATALOG.replace(before, after, 1).encode())


def test_ovh_never_promotes_an_unavailable_entry_or_opaque_billing_units() -> None:
    parse = registry().providers[0].parse
    with pytest.raises(ValueError):
        parse((sample.CATALOG + sample.CATALOG).encode())
    args = sample.card("new-id", "Embeddings", {"million_input_tokens": 0.03})
    args["available"] = False
    assert parse(sample.page(args).encode()) == []
    args["available"] = "true"
    with pytest.raises((ValueError, TypeError)):
        parse(sample.page(args).encode())
    args["available"] = True
    changes: list[dict[str, object]] = [
        {"aliases": None},
        {"aliases": "new-id"},
        {"model_specs": {"capabilities": {"input_modality": "text"}}},
        {
            "usage_information": {
                "pricing": [{"price_unit": "million_input_tokens", "price_usd": 1}] * 2
            }
        },
    ]
    for change in changes:
        card = dict(args)
        original = card["metadata"]
        assert isinstance(original, dict)
        card["metadata"] = {**original, **change}
        with pytest.raises((TypeError, ValueError)):
            parse(sample.page(card).encode())


def test_disabled_card_cannot_regain_router_pricing() -> None:
    book()
    disabled = sample.card(sample.BGE, "Embeddings", {"million_input_tokens": 0.01})
    disabled["available"] = False
    data = book(sample.page(disabled, sample.VOICE_CARD))
    assert not any(s.stale for s in data.sources)
    assert sample.BGE not in {m.upstream_id for m in data.models}


def test_current_router_price_replaces_only_retained_free_card() -> None:
    prices = json.dumps(
        {"object": "list", "data": [sample.item(sample.FREE, "0.000001", "0.000002")]}
    )
    free = next(m for m in book(prices=prices).models if m.upstream_id == sample.FREE)
    assert free.prices and free.prices.input == 0
    paid = sample.card(
        sample.FREE,
        "Text Generation",
        {"million_input_tokens": 1, "million_output_tokens": 2},
    )
    row = book(sample.page(paid), prices).models[0]
    assert row.upstream_id == sample.FREE
    assert row.price_source == MODELS and row.prices and row.prices.input == 1
    assert not row.retained_prices
