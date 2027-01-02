"""Published tier boundaries, exact charge units, and isolated Grok API options."""

from decimal import Decimal

import pytest

from catalog.sources.documents import xai
from tests.rate_fixtures import GROK, GROK_TEXT, VOICE
from tests.test_documents import parse
from tests.test_estimates import quote


def test_inclusive_grok_threshold_applies_to_the_whole_prompt_and_output() -> None:
    a, beta, _, _ = parse("xai", GROK)
    assert a.upstream_id == "grok-a" and a.context == 500000
    assert a.prices and a.prices.tiers[0].above_tokens == 199999
    assert a.price_source == xai.URL
    assert quote(
        a, input_tokens=198999, cache_read_tokens=1000, output_tokens=2000
    ).total == Decimal("0.410498")
    assert quote(
        a, input_tokens=199000, cache_read_tokens=1000, output_tokens=2000
    ).total == Decimal("0.821")
    assert quote(a, input_tokens=500000, output_tokens=1).total is None
    assert beta.upstream_id == "grok-b" and beta.context == 1000000
    assert beta.status == "preview"
    assert quote(beta, input_tokens=255999).total == Decimal("0.255999")
    assert quote(beta, input_tokens=256000).total == Decimal("0.512")
    assert quote(beta, input_tokens=1000, region="us").total is None
    assert quote(beta, input_tokens=1000, batch=True).total is None


@pytest.mark.parametrize(
    ("options", "factor"),
    [
        ({"batch": True}, "0.8"),
        ({"service_tier": "priority"}, "2"),
        ({"region": "us"}, "1.1"),
    ],
)
def test_grok_modifiers_apply_only_to_tokens_for_supported_options(
    options: dict[str, object], factor: str
) -> None:
    a, _, _, _ = parse("xai", GROK)
    result = quote(
        a,
        input_tokens=199000,
        cache_read_tokens=1000,
        output_tokens=2000,
        searches=2,
        **options,
    )
    assert result.total == Decimal("0.821") * Decimal(factor) + Decimal("0.01")
    assert {c.source for c in result.lines} == {xai.URL}


def test_grok_refuses_unsupported_combinations() -> None:
    a, _, _, _ = parse("xai", GROK)
    assert (
        quote(a, input_tokens=1000, service_tier="priority", batch=True).total is None
    )
    assert quote(a, input_tokens=1000, service_tier="fast").total is None
    assert quote(a, input_tokens=1000, region="eu").total is None
    assert quote(a, input_tokens=1000, cache_write_tokens=1000).total is None


def test_grok_rest_and_streaming_transcription_use_hourly_rates() -> None:
    _, _, voice, transcribe = parse("xai", GROK)
    assert quote(voice, session_seconds=90, client_messages=2).total == Decimal("0.128")
    assert transcribe.upstream_id == "grok-voice-transcribe-2.0"
    assert quote(transcribe, audio_input_seconds=90).total == Decimal("0.0025")
    assert quote(transcribe, audio_input_seconds=90, streaming=True).total == Decimal(
        "0.005"
    )
    assert quote(transcribe, output_tokens=1000).total is None
    with pytest.raises(ValueError):
        parse("xai", GROK.replace("/ hr (REST)", "/ min (REST)"))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Input / 1M", "Input / 1K"),
        ("all tokens in the request", "excess tokens only"),
        ("grok-a (≥", "grok-a (<"),
        ("grok-a (≥ 200k", "grok-a (≥ 201k"),
        (
            "grok-a (≥ 200k prompt tokens) | 500k",
            "grok-a (≥ 200k prompt tokens) | 200k",
        ),
        ("500k | $2", "none | $2"),
        ("grok-a (<", "Grok A (<"),
        ("$0.50 | $6", "- | $6"),
        ("$1 (list price $2)", "$1 (list price $3)"),
        ("50% off list", "55% off list"),
        ("**2x** standard rates", "unknown"),
        ("**20% off standard rates**", "**200% off standard rates**"),
        ("**1.1x**", "**$1.1**"),
        ("Browse the web | $5", "Browse the web | $5 per day"),
    ],
)
def test_changed_grok_units_and_unpaired_prices_reject_snapshot(
    before: str, after: str
) -> None:
    with pytest.raises(ValueError):
        parse("xai", GROK.replace(before, after, 1))


@pytest.mark.parametrize("old_duplicate", [False, True])
def test_scoped_sync_replaces_previous_feed_label_by_verified_url(
    old_duplicate: bool,
) -> None:
    from datetime import timedelta

    from catalog.schemas.catalog import Catalog, Source
    from catalog.services.partial import combine
    from catalog.sources.registry import SourceRegistry
    from catalog.sources.selection import Selection
    from tests.test_changes import START

    a, beta, _, _ = parse("xai", GROK)
    first = Source(name="old label", url=xai.URL, stale=False, checked_at=START)
    checked = START + timedelta(hours=1)
    current = Source(name=xai.feed.name, url=xai.URL, stale=False, checked_at=checked)
    prior = Catalog(
        sources=[first, current] if old_duplicate else [first], models=[a, beta]
    )
    if not old_duplicate:
        prior.provider_checks[first.name] = {"xai": (START, False)}
    fresh = Catalog(sources=[current], models=[a, beta])
    registry = SourceRegistry(providers=(xai.feed,))
    changed = combine(
        prior, fresh, Selection(providers=frozenset({"xai"})), registry, []
    )
    assert changed.sources == [current] and not changed.provider_checks
    assert prior.sources[0].name == "old label"
    if not old_duplicate:
        one = combine(
            prior, fresh, Selection(models=frozenset({("xai", "grok-a")})), registry, []
        )
        assert [s.name for s in one.sources] == [current.name]
        assert one.sources[0].checked_at == START
        assert one.provider_checks == {current.name: {"xai": (START, False)}}


@pytest.mark.anyio
async def test_broken_grok_table_retains_last_successful_text_and_voice_rates() -> None:
    import httpx

    page = GROK

    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == xai.URL
        return httpx.Response(200, text=page)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        receipt, valid = await xai.feed.fetch(client)
        assert valid and len(valid.models) == 4 and not receipt.stale
        for before, after in [
            ("Standard | Priority", "Standard | Unknown"),
            ("20% off standard rates", "special discount"),
            ("| Models |", "| All |"),
            ("### Text API Pricing", "### Unknown Pricing"),
            ("| Model | Context", "| Model | Currency"),
            ("| Model | Context", "unrecognized header"),
            ("### Voice Pricing", "### Missing Voice"),
        ]:
            page = GROK.replace(before, after, 1)
            failed, retained = await xai.feed.fetch(client)
            assert failed.stale and failed.checked_at == receipt.checked_at
            assert retained and retained.model_dump(mode="json") == valid.model_dump(
                mode="json"
            )
            assert quote(
                retained.models[0], input_tokens=1000, batch=True
            ).total == Decimal("0.0016")


@pytest.mark.parametrize("part", [VOICE, GROK_TEXT])
def test_single_table_cannot_replace_the_whole_grok_snapshot(part: str) -> None:
    with pytest.raises(ValueError, match="Incomplete Grok"):
        parse("xai", part)
