from decimal import Decimal

import httpx
import pytest

from catalog.services.evidence import compare
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.rate_fixtures import CHUTES
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_sources import read

URL = "https://llm.chutes.ai/v1/models"


def test_chutes_bills_exact_deployment_ids_and_actual_context_limits() -> None:
    tee, standard = parse("chutes", CHUTES)
    assert standard.upstream_id == "deepseek-ai/DeepSeek-V4.1-Flash-1214"
    assert tee.upstream_id == standard.upstream_id + "-TEE"
    assert tee.price_source == standard.price_source == URL
    assert source_origin(URL, "chutes") == "official"
    assert source_origin(URL, "deepseek") is None
    assert tee.inputs == ["text", "image"] and tee.outputs == ["text"]
    assert tee.context == 131072 and tee.output_limit == 65536
    assert quote(tee, input_tokens=131072, output_tokens=1).total is None
    assert quote(tee, input_tokens=10, output_tokens=65537).total is None
    assert quote(
        tee, input_tokens=1000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.0040065")
    assert quote(
        standard, input_tokens=1000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.001005")


def test_only_binary_rounding_noise_is_removed_from_cache_prices() -> None:
    full = "0.006500000000000006"
    tee, _ = parse("chutes", CHUTES)
    reference, _ = parse("chutes", CHUTES.replace(full, "0.0065"))
    assert (
        tee.prices
        and reference.prices
        and not compare(tee.prices, reference.prices, URL).differences
    )
    for price in (
        "0",
        "0.000000000000000001",
        "0.00650000000001234",
        "0.25997999999999993",
    ):
        model, _ = parse("chutes", CHUTES.replace(full, price))
        expected = "0.25998" if price == "0.25997999999999993" else price
        assert model.prices and model.prices.cache_read == Decimal(expected)
        assert compare(model.prices, reference.prices, URL).differences == [
            "cache_read"
        ]
    no_read = CHUTES.replace(',"input_cache_read":{"usd":0.005}', "").replace(
        ',"input_cache_read":0.005', ""
    )
    _, missing = parse("chutes", no_read)
    assert missing.prices and missing.prices.cache_read is None
    assert quote(missing, cache_read_tokens=1).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"object":"list"', '"object":"page"'),
        ('"object":"model"', '"object":"image"'),
        ('"object":"list"', '"object":"list","has_more":true'),
        ('"usd":0.65', '"eur":0.65'),
        ('"usd":0.65', '"usd":0.64'),
        ('"completion":3.35', '"completion":3.5'),
        ('"prompt":0.65', '"prompt":-1'),
        ('"input_cache_read":0.006500000000000006', '"input_cache_read":0.007'),
        ('"pricing":{"prompt"', '"pricing":{"request":5,"prompt"'),
        ('"price":{"input"', '"price":{"service_fee":1,"input"'),
        ('"discount_to_user":0', '"discount_to_user":0.1'),
        ('"context_length":131072', '"context_length":true'),
        ('"max_output_length":65536', '"max_output_length":131073'),
        ('"input_modalities":["text","image"]', '"input_modalities":["image"]'),
        ('"output_modalities":["text"]', '"output_modalities":["speech"]'),
        (
            '"id":"deepseek-ai/DeepSeek-V4.1-Flash-1214-TEE"',
            '"id":"deepseek-ai/DeepSeek-V4.1-Flash-1214"',
        ),
    ],
)
def test_reject_conflicting_chutes_prices_and_partial_responses(
    old: str, new: str
) -> None:
    with pytest.raises((KeyError, TypeError, ValueError)):
        parse("chutes", CHUTES.replace(old, new, 1))


def test_chutes_keeps_the_last_verified_snapshot_when_unavailable() -> None:
    registry = SourceRegistry(
        providers=tuple(f for f in DEFAULT_SOURCES.providers if f.provider == "chutes")
    )
    good = read(registry, {URL: httpx.Response(200, text=CHUTES)})
    assert not good.sources[0].stale
    for response in (
        httpx.Response(503),
        httpx.Response(200, text=CHUTES.replace('"usd":0.65', '"usd":0.75')),
    ):
        fallback = read(registry, {URL: response})
        assert fallback.sources[0].stale
        assert fallback.sources[0].checked_at == good.sources[0].checked_at
        assert fallback.models == good.models
