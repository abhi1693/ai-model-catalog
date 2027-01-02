"""MiniMax international token variants and audio units."""

from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import MINIMAX
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://platform.minimax.io/docs/pricing/overview.md"


def test_minimax_us_rates_are_a_separate_exact_table_and_leave_search_alone() -> None:
    models = {m.upstream_id: m for m in parse("minimax", MINIMAX)}
    assert source_origin(URL, "minimax") == "official"
    assert source_origin(URL, "minimax-cn") is None
    m = models["MiniMax-M4"]
    assert m.price_source == URL
    usage = {
        "input_tokens": 1000,
        "output_tokens": 500,
        "cache_read_tokens": 1000,
        "searches": 2,
    }
    assert quote(m, **usage).total == Decimal("0.0224")
    assert quote(m, region="us", **usage).total == Decimal("0.0236")
    assert quote(m, region="eu", **usage).total is None
    assert quote(m, service_tier="priority", **usage).total is None
    assert quote(models["MiniMax-M3.1-Flash"], region="us", **usage).total is None


def test_minimax_legacy_discount_and_priority_apply_once_across_the_boundary() -> None:
    m = next(
        row for row in parse("minimax", MINIMAX) if row.upstream_id == "MiniMax-M3"
    )
    assert m.prices and m.prices.tiers[0].above_tokens == 512000
    assert quote(m, input_tokens=511000, cache_read_tokens=1000).total == Decimal(
        "0.15336"
    )
    assert quote(m, input_tokens=512001, output_tokens=1000).total == Decimal(
        "0.3096006"
    )
    assert quote(
        m,
        input_tokens=511000,
        cache_read_tokens=1001,
        searches=1,
        service_tier="priority",
    ).total == Decimal("0.47008018")


@pytest.mark.parametrize(
    ("at", "cost"),
    [
        ("2027-01-05T00:59Z", "0.000153"),
        ("2027-01-05T01:00Z", "0.000306"),
        ("2027-01-05T04:00Z", "0.000153"),
        ("2027-01-05T09:59Z", "0.000306"),
        ("2027-01-05T10:00Z", "0.000153"),
        ("2027-01-09T02:00Z", "0.000153"),
        ("2027-01-01T02:00Z", "0.000153"),
    ],
)
def test_minimax_keeps_its_own_deepseek_channel_and_peak_hours(
    at: str, cost: str
) -> None:
    m = next(
        row for row in parse("minimax", MINIMAX) if row.upstream_id == "DeepSeek-Flash"
    )
    assert m.provider == "minimax"
    assert quote(m, input_tokens=1000, cache_read_tokens=1000, at=at).total == Decimal(
        cost
    )


def test_minimax_preserves_per_hour_transcription_and_per_character_speech() -> None:
    models = {m.upstream_id: m for m in parse("minimax", MINIMAX)}
    assert quote(models["asr-1.0"], audio_input_seconds=90).total == Decimal("0.0095")
    for key in ("speech-2.8-hd", "speech-2.6-hd", "speech-02-hd"):
        speech = models[key]
        assert quote(speech, input_characters=750).total == Decimal("0.075")
        assert quote(speech, input_tokens=750).total is None
    assert "speech-02-hd / speech-2.6-hd" not in models


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("US Hosting", "Reserved hosting"),
        ("MiniMax-M4** US", "MiniMax-M5** US"),
        ("MiniMax-M3.1-Flash", "MiniMax-M4"),
        ("MiniMax-M3.1-Flash", "MiniMax-M3"),
        ("MiniMax-M3.1-Flash", "unknown!"),
        ("asr-1.0", "speech-2.8-hd"),
        (
            "$0.01 / request |",
            "$0.01 / request |\n| web_search | Search | $0.02 / request |",
        ),
        ("M tokens", "K tokens"),
        ("M characters", "K characters"),
        (" / hour", " / minute"),
        (
            "Async Text to Speech | speech-2.8-hd | $100",
            "Async Text to Speech | speech-2.8-hd | $103",
        ),
        ("512k", "256k"),
        ("≤ 512k", "> 512k"),
        ("| Speech to Text | asr-1.0 | $0.38 / hour |", ""),
        ("$3.60", "$3.61"),
        ("$0.075", "unlisted"),
        ("01:00–04:00", "02:00–01:00"),
        ("Monday through Friday", "Monday through Sunday"),
        ("Off-peak)", "Discount)"),
        ("$0.01 / request", "$0.01 / day"),
    ],
)
def test_minimax_invalid_revisions_are_not_guessed(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse("minimax", MINIMAX.replace(old, new, 1))


@pytest.mark.anyio
async def test_an_unavailable_minimax_document_keeps_its_prices_and_timestamp() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "minimax")
    replies = iter(
        [
            httpx.Response(200, text=MINIMAX),
            httpx.Response(503),
            httpx.Response(200, text=MINIMAX.split("### Text to Speech")[0]),
        ]
    )

    def load(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL
        return next(replies)

    async with httpx.AsyncClient(transport=httpx.MockTransport(load)) as client:
        fresh, data = await feed.fetch(client)
        assert data and not fresh.stale
        for _ in range(2):
            stale, kept = await feed.fetch(client)
            assert stale.stale and stale.checked_at == fresh.checked_at
            assert kept and kept.model_dump(mode="json") == data.model_dump(mode="json")
            saved = next(m for m in kept.models if m.upstream_id == "MiniMax-M3")
            assert quote(
                saved, input_tokens=512001, service_tier="priority"
            ).total == Decimal("0.4608009")
