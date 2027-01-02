from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.rate_fixtures import PRIME
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_sources import read

URL = "https://api.pinference.ai/api/v1/models"


def test_prime_keeps_hosted_free_and_gateway_rates_separate() -> None:
    paid, free, gateway, *_ = parse("prime", PRIME)
    assert paid.upstream_id == "PrimeIntellect/INTELLECT-4"
    assert free.upstream_id == paid.upstream_id + "-free"
    assert paid.name == "INTELLECT-4" and paid.capabilities["reasoning"]
    assert paid.context == 1048576 and paid.output_limit == 131072
    assert paid.summary and "hosted" in paid.summary.lower()
    assert quote(paid, output_tokens=131073).total is None
    for model, expected in ((paid, "0.00061"), (free, "0")):
        assert quote(
            model,
            input_tokens=1000,
            output_tokens=1000,
            cache_read_tokens=1000,
            cache_write_tokens=1000,
        ).total == Decimal(expected)
    assert gateway.summary and "gateway" in gateway.summary.lower()
    assert gateway.price_source == paid.price_source == URL
    assert source_origin(URL, "prime") == "official"
    assert source_origin(URL, "ricursiveai") is None
    assert gateway.context is None and gateway.capabilities == {}
    assert quote(gateway, input_tokens=1000, output_tokens=1000).total == Decimal(
        "0.0008"
    )
    assert quote(gateway, cache_read_tokens=1).total is None
    assert quote(gateway, cache_write_tokens=1).total is None
    no_write = PRIME.replace(
        '"cache_write_usd_per_mtok":0.1', '"cache_write_usd_per_mtok":null'
    )
    read_only, *_ = parse("prime", no_write)
    assert quote(read_only, cache_write_tokens=1).total is None
    assert quote(read_only, cache_read_tokens=1000).total == Decimal("0.00001")


def test_prime_preserves_explicit_zero_and_missing_cache_components() -> None:
    write_only = PRIME.replace(
        '"cache_read_usd_per_mtok":0.01', '"cache_read_usd_per_mtok":null'
    )
    paid, free, *_ = parse(
        "prime",
        write_only.replace(
            '"cache_read_usd_per_mtok":0,', '"cache_read_usd_per_mtok":"0",'
        ),
    )
    assert quote(paid, cache_read_tokens=1).total is None
    assert quote(paid, cache_write_tokens=1000).total == Decimal("0.0001")
    assert quote(free, cache_read_tokens=1000).total == 0


def test_prime_specialist_models_bill_only_the_published_units() -> None:
    *_, decision, rerank, embedding, speech = parse("prime", PRIME)
    assert decision.inputs == ["text", "image"] and decision.outputs == ["decision"]
    assert decision.output_limit is None
    assert quote(decision, input_tokens=1000, cache_read_tokens=500).total == Decimal(
        "0.000252"
    )
    assert rerank.model_type == "reranking" and embedding.model_type == "embedding"
    for model, amount in ((rerank, "0.0002"), (embedding, "0.00001")):
        assert quote(model, input_tokens=1000).total == Decimal(amount)
        assert quote(model, output_tokens=1).total is None
    assert speech.model_type == "transcription" and speech.context is None
    assert speech.inputs == ["audio"] and speech.outputs == ["text"]
    assert quote(speech, audio_input_seconds=3600).total == Decimal("0.027")
    assert quote(speech, input_tokens=1).total is None
    assert quote(speech, audio_input_tokens=1).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"object":"list"', '"object":"list","next":"2"'),
        ('"object":"model"', '"object":"unknown"'),
        ('"serving":"hosted"', '"serving":"dedicated"'),
        ('"serving":"gateway"', '"serving":"hosted"'),
        ('"specs":null', '"specs":null,"output_modalities":["transcription"]'),
        ('"specs":null', '"specs":null,"input_modalities":["audio"]'),
        (
            '"specs":{"context_window":1048576',
            '"context_window":8192,"specs":{"context_window":1048576',
        ),
        (
            '"specs":{"context_window":1048576',
            '"max_output_tokens":1024,"specs":{"context_window":1048576',
        ),
        ('"supports_reasoning":true', '"supports_reasoning":"no"'),
        ('"context_window":1048576', '"context_window":true'),
        ('"max_output_tokens":131072', '"max_output_tokens":1048577'),
        ('"output":["text"]', '"output":["image"]'),
        ('"output":["text"]', '"output":["text","image"]'),
        ('"object":"model"', '"object":"model","input_modalities":["audio"]'),
        ('"object":"model"', '"object":"model","output_modalities":["transcription"]'),
        ('"input":["audio"]', '"input":["text"]'),
        ('"input":["text"]', '"input":["image"]'),
        ('"effective_at":null', '"effective_at":"2031-03-01"'),
        ('"input_usd_per_mtok":0.1', '"surcharge":5,"input_usd_per_mtok":0.1'),
        ('"output_usd_per_mtok":0.4', '"output_usd_per_mtok":null'),
        ('"input_usd_per_mtok":7.5', '"input_usd_per_mtok":-1'),
        ('"is_free":true', '"is_free":false'),
        ('"cache_read_usd_per_mtok":0,', '"cache_read_usd_per_mtok":0.1,'),
        (
            '"input_usd_per_mtok":7.5,"output_usd_per_mtok":0',
            '"input_usd_per_mtok":7.5,"output_usd_per_mtok":1',
        ),
        ('"id":"PrimeIntellect/INTELLECT-4-free"', '"id":"PrimeIntellect/INTELLECT-4"'),
    ],
)
def test_reject_ambiguous_prime_billing(old: str, new: str) -> None:
    with pytest.raises((KeyError, TypeError, ValueError)):
        parse("prime", PRIME.replace(old, new, 1))


def test_prime_preserves_last_verification_on_empty_or_failed_catalog() -> None:
    registry = SourceRegistry(
        providers=tuple(f for f in DEFAULT_SOURCES.providers if f.provider == "prime")
    )
    good = read(registry, {URL: httpx.Response(200, text=PRIME)})
    assert not good.sources[0].stale
    for response in (
        httpx.Response(503),
        httpx.Response(200, json={"object": "list", "data": []}),
    ):
        fallback = read(registry, {URL: response})
        assert fallback.sources[0].stale
        assert fallback.sources[0].checked_at == good.sources[0].checked_at
        assert fallback.models == good.models
