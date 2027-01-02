"""AI/ML API quotes use the exact endpoint's complete published price table."""

from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Offering
from catalog.services.merge import enrich
from catalog.services.pricing_info import describe_prices
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.aimlapi import (
    CHAT,
    EMBED,
    FIXED,
    GPT,
    KIMI,
    PRICES,
    REPORTED,
    VECTOR,
    body,
    charge,
    reported,
    row,
)
from tests.test_documents import parse
from tests.test_estimates import quote

PROVIDER = "aimlapi"
URL = "https://api.aimlapi.com/v1/models?include=pricing,modalities"


def test_chat_and_embedding_endpoints_keep_their_own_prices() -> None:
    gpt, kimi, vector = parse(PROVIDER, FIXED)
    assert [m.upstream_id for m in (gpt, kimi, vector)] == [GPT, KIMI, VECTOR]
    assert (
        source_origin(URL, PROVIDER) == "official"
        and source_origin(URL, "openai") is None
    )
    assert gpt.context == 128000 and gpt.output_limit == 16384
    assert gpt.price_source == URL and gpt.inputs == ["image", "text"]
    assert gpt.summary and "Chat Completions" in gpt.summary
    assert quote(
        gpt, input_tokens=1000, output_tokens=1000, cache_read_tokens=1000
    ).total == Decimal("0.01375")
    assert quote(
        gpt, batch=True, input_tokens=1000, output_tokens=1000, cache_read_tokens=1000
    ).total == Decimal("0.0075")
    assert quote(gpt, input_images=1).total is None
    assert quote(
        kimi,
        input_tokens=1000,
        cache_read_tokens=1000,
        output_tokens=1000,
        reasoning_tokens=1000,
    ).total == Decimal("0.002756")
    assert quote(kimi, batch=True, input_tokens=1).total is None
    assert vector.model_type == "embedding" and vector.outputs == ["embedding"]
    assert quote(vector, input_tokens=1000).total == Decimal("0.00002")
    assert quote(vector, batch=True, input_tokens=1000).total == Decimal("0.00001")
    assert quote(vector, output_tokens=1).total is None


def test_units_scale_exactly_and_batch_omissions_never_inherit_standard_charges() -> (
    None
):
    sample = row(
        "other/test",
        charge("provided", 0.00003125, per=1000),
        charge("generated", 2),
        charge("generated", 1, phase="reasoning"),
        charge("cached", 0),
        batch=[charge("provided", 0), charge("generated", 1)],
    )
    (m,) = parse(PROVIDER, body(sample))
    assert quote(m, input_tokens=4000).total == Decimal("0.000125")
    assert quote(m, cache_read_tokens=4000).total == 0
    assert quote(m, input_tokens=4000, batch=True).total == 0
    assert quote(m, cache_read_tokens=4000, batch=True).total is None
    assert quote(m, reasoning_tokens=4000, batch=True).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"kind": "fixed"', '"kind": "variable"'),
        ('"kind": "fixed"', '"kind": "variants"'),
        ('"thresholds": []', '"thresholds": [{"from": 0}]'),
        ('"origin": "provided"', '"origin": "cache_write_1h"'),
        ('"content": "text"', '"content": "structured"'),
        ('"type": "' + CHAT + '"', '"type": "anthropic/messages"'),
    ],
)
def test_unsupported_tables_never_supply_a_partial_token_pair(
    old: str, new: str
) -> None:
    sample = body(row("other/test", charge("provided", 2), charge("generated", 7)))
    assert not parse(PROVIDER, sample.replace(old, new, 1))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"list"', '"page"'),
        ('"USD"', '"EUR"'),
        ('"price": 2.5', '"price": null'),
        ('"per": 1000000', '"per": 0'),
        ('"per": 1000000', '"per": true'),
        ('"kind": "fixed"', '"kind": "legacy"'),
        ('"origin": "provided"', '"origin": "other"'),
        ('"author": "user"', '"author": "model"'),
        ('"phase": "inference"', '"phase": "reasoning"'),
        ('"name": "token"', '"name": "minute"'),
        ('"variable": false', '"variable": true'),
        ('"contextLength": 128000', '"contextLength": true'),
        ('"input": ["image", "text"]', '"input": "text"'),
    ],
)
def test_invalid_charges_or_limits_block_refresh(old: str, new: str) -> None:
    sample = body(row(GPT, charge("provided", 2.5), charge("generated", 10)))
    with pytest.raises((KeyError, ValueError, TypeError)):
        parse(PROVIDER, sample.replace(old, new, 1))


def test_unsupported_batch_prices_cannot_publish_a_standard_only_table() -> None:
    i, o = charge("provided", 1), charge("generated", 2)
    other = charge("cached", 0)
    other["content"] = "image"
    sample = row(GPT, i, o, batch=[i, o, other])
    assert not parse(PROVIDER, body(sample))


def test_missing_duplicate_or_incompatible_per_endpoint_charges_fail() -> None:
    incoming = charge("provided", 1)
    outgoing = charge("generated", 3)
    for item in (
        row(GPT, incoming),
        row(GPT, incoming, outgoing, outgoing),
        row(GPT, incoming, outgoing, batch=[outgoing]),
        row(GPT, incoming, outgoing, batch=[]),
        row(VECTOR, incoming, outgoing, endpoint=EMBED),
    ):
        with pytest.raises((ValueError, KeyError)):
            parse(PROVIDER, body(item))


@pytest.mark.anyio
async def test_bad_payload_preserves_prices_and_verification_time() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    item = row(GPT, charge("provided", 1), charge("generated", 2))
    replies = iter(
        [
            httpx.Response(200, text=PRICES),
            httpx.Response(200, text=body(item, item)),
            httpx.Response(200, text=PRICES.replace('"USD"', '"EUR"')),
            httpx.Response(200, text=body()),
            httpx.Response(503),
        ]
    )

    def handle(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL and request.method == "GET"
        assert "authorization" not in request.headers
        return next(replies)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        fresh, saved = await feed.fetch(client)
        assert saved and not fresh.stale
        for _ in range(4):
            failed, current = await feed.fetch(client)
            assert failed.stale and failed.checked_at == fresh.checked_at
            assert current and current.model_dump(mode="json") == saved.model_dump(
                mode="json"
            )


def test_provider_reported_usage_blocks_fallback_and_directory_quotes() -> None:
    (m,) = parse(PROVIDER, body(reported()))
    assert m.upstream_id == REPORTED and m.price_source == URL
    (directory,) = parse(
        PROVIDER, body(row(REPORTED, charge("provided", 1), charge("generated", 2)))
    )
    directory.price_source = directory.source = "https://models.dev/api.json"
    combined = describe_prices(enrich(m, directory))
    assert (
        combined.pricing_status == "variable"
        and combined.variable_reason == "provider_reported"
    )
    assert not combined.has_rates and combined.prices is None and not combined.tariff
    assert combined.price_source == URL
    result = quote(combined, input_tokens=1000)
    assert result.total is None and not result.lines
    assert any(
        "provider reports the final charge" in warning for warning in result.warnings
    )
    assert Offering.model_validate_json(combined.model_dump_json()) == combined


def test_preexisting_fixed_and_router_listings_load_without_an_explicit_reason() -> (
    None
):
    (old,) = parse(
        PROVIDER, body(row(GPT, charge("provided", 1), charge("generated", 2)))
    )
    legacy = old.model_dump(mode="json")
    assert "variable_reason" not in legacy
    assert describe_prices(Offering.model_validate(legacy)).variable_reason is None
    legacy.update(
        pricing_status="variable",
        prices=None,
        tariff=None,
        price_source=None,
        has_rates=False,
    )
    router = describe_prices(Offering.model_validate(legacy))
    assert router.variable_reason == "routing"
    assert "router" in quote(router, input_tokens=1000).warnings[0]


def test_reject_ambiguous_provider_reported_policy() -> None:
    with pytest.raises(ValueError, match="billing policy"):
        parse(PROVIDER, body(reported()).replace("listed-token-estimate", "fixed"))
