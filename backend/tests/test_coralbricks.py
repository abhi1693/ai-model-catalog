from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import CORALBRICKS
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://www.coralbricks.ai/api/public/models"


def test_list_prices_exclude_router_comparisons_and_deprecated_aliases() -> None:
    fast, value, decision, speech, transcription = parse("coralbricks", CORALBRICKS)
    assert fast.upstream_id == "deepseek-v4.1-flash-fast"
    assert fast.price_source == URL and source_origin(URL, "coralbricks") == "official"
    assert fast.prices and fast.prices.cache_write is None
    assert quote(
        fast, input_tokens=1000, cache_read_tokens=2000, output_tokens=500
    ).total == Decimal("0.000679")
    assert quote(fast, cache_write_tokens=1).total is None
    assert quote(
        value, input_tokens=1000, cache_read_tokens=2000, output_tokens=500
    ).total == Decimal("0.00008775")
    assert decision.model_type == "decision" and decision.outputs == ["decision"]
    assert quote(decision, input_tokens=1000, output_tokens=10).total == Decimal(
        "0.00006"
    )
    assert speech.model_type == "speech" and speech.outputs == ["audio"]
    assert quote(speech, input_characters=2000).total == Decimal("0.025714284")
    assert quote(speech, input_tokens=1).total is None
    assert transcription.model_type == "transcription" and transcription.inputs == [
        "audio"
    ]
    assert quote(transcription, audio_input_seconds=60).total == Decimal("0.0001125")
    assert quote(transcription, audio_input_tokens=60).total is None


def test_flex_uses_explicit_value_tariff_without_crossing_model_variants() -> None:
    fast, value, decision, *_ = parse("coralbricks", CORALBRICKS)
    for item in (fast, value):
        assert quote(
            item,
            input_tokens=1000,
            cache_read_tokens=2000,
            output_tokens=500,
            service_tier="flex",
        ).total == Decimal("0.000047385")
    assert quote(decision, input_tokens=1000, service_tier="flex").total is None
    alternate = CORALBRICKS.replace("flash-fast", "flash-abliterated-fast")
    variant, *_ = parse("coralbricks", alternate)
    assert quote(variant, input_tokens=1000, service_tier="flex").total is None
    private = CORALBRICKS.replace('"tokenApi":true', '"tokenApi":false', 1)
    assert [m.upstream_id for m in parse("coralbricks", private)] == [
        "deepseek-v4.1-flash-value",
        "clef-2",
        "qwen3-tts",
        "qwen3-asr-1.7b-value",
    ]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"source":"dynamodb"', '"source":"dynamodb","next":"2"'),
        ('"tokenApi":true', '"tokenApi":1'),
        ('"inputPerM":0.22', '"currency":"EUR","inputPerM":0.22'),
        ('"inputPerM":0.22', '"minimumPerM":1,"inputPerM":0.22'),
        ('"inputPerM":0.22', '"inputPerM":-1'),
        ('"cacheWritePerM":0', '"cacheWritePerM":1'),
        ('"cacheReadPerM":0.0045,', ""),
        ('"type":"chat"', '"type":"chat","unit":"per_1k_tokens"'),
        ('"type":"chat"', '"type":"unknown"'),
        ('"per_1m_chars"', '"per_1m_sec"'),
        ('"per_1m_sec"', '"per_1m_min"'),
        ('"inputPerM":1.875,"outputPerM":0', '"inputPerM":1.875,"outputPerM":2'),
        ('"discountBps":4600', '"discountBps":4601'),
        ('"cacheReadPerM":0.000891', '"cacheReadPerM":0'),
        ('"deepseek-ai/DeepSeek-V4.1-Flash"', '"different-model"'),
        ('"deepseek-v4.1-flash-value"', '"deepseek-v4.1-flash-fast"'),
    ],
)
def test_reject_ambiguous_or_incomplete_public_rates(old: str, new: str) -> None:
    with pytest.raises((ValueError, TypeError, KeyError)):
        parse("coralbricks", CORALBRICKS.replace(old, new, 1))


@pytest.mark.anyio
async def test_last_verified_rates_survive_missing_units_and_outages() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "coralbricks")
    responses = iter(
        [
            httpx.Response(200, text=CORALBRICKS),
            httpx.Response(200, text=CORALBRICKS.replace('"unit":"per_1m_sec",', "")),
            httpx.Response(503),
        ]
    )

    def get(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL and "authorization" not in request.headers
        return next(responses)

    async with httpx.AsyncClient(transport=httpx.MockTransport(get)) as client:
        fresh, saved = await feed.fetch(client)
        assert saved and not fresh.stale
        for _ in range(2):
            stale, kept = await feed.fetch(client)
            assert stale.stale and stale.checked_at == fresh.checked_at
            assert kept and kept.models == saved.models
