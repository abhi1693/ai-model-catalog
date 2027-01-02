from datetime import datetime
from decimal import Decimal

import httpx
import pytest

from catalog.services.schedule import schedule
from catalog.sources import llmgateway
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.llmgateway import (
    BASE,
    CATALOG,
    DEEP,
    GPT,
    LONG,
    OFF,
    PEAK,
    PROVIDER,
    URL,
    WHISPER,
    WINDOWS,
    Row,
    mapped,
    page,
)
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_sources import read


def test_mapped_id_owns_the_full_table_for_this_route_only() -> None:
    azure = mapped("azure/gpt-5.4", prompt="3e-6", completion="11e-6")
    first, second = parse(PROVIDER, page(GPT, azure))
    assert first.price_source == URL and source_origin(URL, PROVIDER) == "official"
    assert source_origin(URL, "llmgateway") is None
    assert source_origin(URL, "openai") is None
    assert (first.upstream_id, second.upstream_id) == (
        "openai/gpt-5.4",
        "azure/gpt-5.4",
    )
    assert quote(second, input_tokens=1000, output_tokens=1000).total == Decimal(
        "0.014"
    )
    assert quote(second, cache_read_tokens=1).total is None
    assert quote(second, service_tier="priority", input_tokens=1000).total is None
    assert quote(
        first, input_tokens=271000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.69275")
    assert quote(
        first,
        input_tokens=271001,
        cache_read_tokens=1000,
        reasoning_tokens=1000,
        service_tier="priority",
        searches=2,
    ).total == Decimal("2.77601")
    assert quote(
        first, input_tokens=1000, service_tier="flex", searches=1
    ).total == Decimal("0.01125")
    assert quote(first, output_tokens=32769).total is None


def test_provider_discount_cache_and_longer_write_retention() -> None:
    model, write = parse(
        PROVIDER,
        page(
            mapped(
                "flexai/gpt-oss-120b",
                prompt="3e-8",
                completion="1.7e-7",
                input_cache_read="4.5e-9",
                discount="0.03",
            ),
            mapped(
                "anthropic/claude-opus",
                base=BASE,
                input_cache_write="3.125e-6",
                input_cache_write_1h="5e-6",
            ),
        ),
    )
    assert model.discount == Decimal("0.03")
    assert quote(
        model, input_tokens=1000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.000198365")
    assert quote(write, cache_write_tokens=1000).total is None
    assert quote(write, cache_write_tokens=1000, cache_ttl="5m").total == Decimal(
        "0.003125"
    )
    assert quote(write, cache_write_tokens=1000, cache_ttl="1h").total == Decimal(
        "0.005"
    )


def test_gateway_peak_prices_do_not_depend_on_sync_time() -> None:
    key = "deepseek/deepseek-v4.1-flash-1214"
    other = mapped(key, base=PEAK, peak=WINDOWS)
    (row,) = parse(PROVIDER, page(DEEP))
    assert parse(PROVIDER, page(other)) == [row]
    for instant, high in (
        ("2027-01-04T00:59Z", False),
        ("2027-01-04T01:00Z", True),
        ("2027-01-04T04:00Z", False),
        ("2027-01-04T06:00Z", True),
        ("2027-01-04T10:00Z", False),
        ("2027-01-09T06:00Z", False),
        ("2027-01-10T06:00Z", False),
    ):
        expected = "0.001506" if high else "0.000753"
        assert quote(
            row,
            at=instant,
            input_tokens=1000,
            cache_read_tokens=1000,
            output_tokens=1000,
        ).total == Decimal(expected)
        (current,), _ = schedule([row], datetime.fromisoformat(instant))
        assert current.prices and current.prices.input == Decimal(
            "0.3" if high else "0.15"
        )


def test_gateway_uses_pinned_context_and_replaces_explicit_cache_by_tier() -> None:
    base = dict(BASE, input_cache_read_explicit="0.125e-6", input_cache_write="3e-6")
    high = dict(LONG, input_cache_read_explicit="0.2e-6", input_cache_write="6e-6")
    entry = mapped(
        "alibaba/qwen",
        base=base,
        features={"context_length": 100000},
        tiers=[
            {"up_to_tokens": 32000, **base},
            {"up_to_tokens": 64000, **high},
            {
                "up_to_tokens": 100000,
                "prompt": "10e-6",
                "completion": "40e-6",
                "input_cache_read": "0",
                "input_cache_write": "0",
                "input_cache_read_explicit": "0",
            },
        ],
    )
    entry["context_length"] = 200000
    (row,) = parse(PROVIDER, page(entry))
    assert row.context == 100000
    assert quote(row, cache_read_tokens=40000).total == Decimal("0.02")
    assert quote(row, cache_read_tokens=40000, explicit_cache=True).total == Decimal(
        "0.008"
    )
    assert quote(row, cache_write_tokens=40000, explicit_cache=True).total == Decimal(
        "0.24"
    )
    assert quote(row, cache_read_tokens=65000).total is None
    assert quote(row, input_tokens=65000).total == Decimal("0.65")
    assert quote(row, input_tokens=100001).total is None


def test_gateway_deactivation_stops_current_and_requested_rates_at_the_exact_minute() -> (
    None
):
    hour = "2027-01-04T03:00:00.000Z"
    day = "2027-01-04T00:00:00.000Z"
    active = mapped("a/x", base=OFF, peak=WINDOWS, features={"deactivated_at": hour})
    stopped = mapped("b/x", base=BASE, features={"deactivated_at": day})
    rows = llmgateway.parse(
        page(active, stopped).encode(), at=datetime.fromisoformat("2027-01-03T12:00Z")
    )
    before = "2027-01-04T02:59Z"
    earlier, until = schedule(rows, datetime.fromisoformat(before))
    assert until == datetime.fromisoformat(hour)
    assert earlier[0].prices and earlier[0].prices.input == Decimal("0.3")
    assert earlier[1].prices is None
    assert quote(rows[0], at=before, input_tokens=1000).total == Decimal("0.0003")
    later, _ = schedule(rows, datetime.fromisoformat(hour))
    for row, after in zip(rows, later, strict=True):
        assert after.prices is None and not after.current_rates
        assert quote(row, at=hour, input_tokens=1000).total is None


def test_gateway_speech_and_other_specialized_billing() -> None:
    rows = parse(
        PROVIDER,
        page(
            WHISPER,
            mapped(
                "openai/gpt-4o-transcribe",
                outputs=("transcription",),
                base=BASE,
                input_audio="6e-6",
            ),
            mapped(
                "google-vertex/multimodal",
                base=BASE,
                input_audio="3e-6",
                input_audio_cache_read="0.3e-6",
            ),
            mapped(
                "bedrock/rank",
                outputs=("rerank",),
                request="0.001",
                request_unit="search_unit",
            ),
            mapped("provider/rank", outputs=("rerank",), prompt="2e-7"),
            mapped("provider/vec", outputs=("embedding",), prompt="1e-8"),
            mapped("provider/decide", outputs=("decision",), prompt="3e-7"),
            mapped("openai/gpt-4o", base=BASE, image="0.00553"),
            mapped("quiver/arrow-2", outputs=("text", "image"), base=BASE),
        ),
    )
    hour, audio, chat, unit, rank, vec, decision, vision, svg = rows
    assert hour.inputs == ["audio"] and hour.model_type == "transcription"
    assert quote(hour, audio_input_seconds=1800).total == Decimal("0.02")
    assert quote(hour, input_tokens=10).total is None
    assert quote(audio, audio_input_tokens=1000, output_tokens=10).total == Decimal(
        "0.00615"
    )
    assert quote(
        chat, audio_input_tokens=1000, audio_cached_tokens=500
    ).total == Decimal("0.00315")
    assert quote(unit, search_units=3).total == Decimal("0.003")
    assert quote(unit, input_tokens=1).total is None
    assert rank.model_type == "reranking" and vec.model_type == "embedding"
    assert quote(rank, input_tokens=1000).total == Decimal("0.0002")
    assert quote(vec, output_tokens=1).total is None
    assert quote(decision, input_tokens=1000).total == Decimal("0.0003")
    assert quote(vision, input_images=2).total == Decimal("0.01106")
    assert svg.outputs == ["text", "image"]
    assert quote(svg, output_tokens=1000).total == Decimal("0.015")


def test_skip_dynamic_routes_and_other_billing_units() -> None:
    dynamic = mapped("llmgateway/auto")
    dynamic["providers"] = [{"providerId": "llmgateway"}]
    result = parse(
        PROVIDER,
        page(
            dynamic,
            mapped("a/video", outputs=("video",), per_second="0.1"),
            mapped("b/image", outputs=("text", "image"), per_image="0.1"),
            mapped("c/asr", outputs=("transcription",), base=BASE),
            WHISPER,
        ),
    )
    assert [m.upstream_id for m in result] == ["groq/whisper"]


def test_disagreeing_nested_prices_or_mapping_ids_never_overwrite_a_good_snapshot() -> (
    None
):
    registry = SourceRegistry(
        providers=tuple(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    )
    good = read(registry, {URL: httpx.Response(200, text=CATALOG)})
    assert not good.sources[0].stale
    for response in (
        httpx.Response(503),
        httpx.Response(200, text=CATALOG.replace("2.5e-6", "0", 1)),
        httpx.Response(200, text=CATALOG.replace("openai/gpt-5.4", "azure/gpt-5.4")),
    ):
        fallback = read(registry, {URL: response})
        assert fallback.sources[0].stale
        assert fallback.sources[0].checked_at == good.sources[0].checked_at
        assert fallback.models == good.models


@pytest.mark.parametrize(
    "changes",
    [
        {"prompt": "-1"},
        {"input_cache_read": "-0.1"},
        {"input_cache_write_1h": "1"},
        {"discount": "1.1"},
        {"discount": "0.25", "tiers": []},
        {"request": "0.1"},
        {"completion": "0"},
        {"peak": WINDOWS, "tiers": []},
        {
            "tiers": [
                {"up_to_tokens": 32, "request": 7, **BASE},
                {"up_to_tokens": None, **LONG},
            ]
        },
        {"tiers": [{"up_to_tokens": 32, **BASE}, {"up_to_tokens": 256, **LONG}]},
        {"surcharge": "0.34"},
        {"tiers": []},
        {"tiers": [{"up_to_tokens": 12, **LONG}, {"up_to_tokens": None, **BASE}]},
        {"tiers": [{"up_to_tokens": 12, **BASE}, {"up_to_tokens": 11, **LONG}]},
        {"tiers": [{"up_to_tokens": None, **BASE}, {"up_to_tokens": None, **LONG}]},
        {"peak": WINDOWS},
        {"features": {"service_tiers": [{"id": "premium", "multiplier": 3}]}},
        {"features": {"reasoning": 1}},
        {"features": {"context_length": True}},
        {"features": {"max_output": 9999999}},
        {"features": {"deactivated_at": "2027-05-02T06:30"}},
    ],
)
def test_malformed_gateway_charges_reject_the_entire_refresh(changes: Row) -> None:
    features = changes.get("features")
    if isinstance(features, dict):
        entry = mapped("a/b", base=BASE, features=features)
    else:
        entry = mapped("a/b", base=BASE | changes)
    with pytest.raises((TypeError, ValueError, KeyError)):
        parse(PROVIDER, page(GPT, entry))


@pytest.mark.parametrize(
    "windows",
    [
        {"hours_utc": []},
        {"hours_utc": ["09-12"]},
        {"hours_utc": [[14, 12]]},
        {"hours_utc": [[0, 4], [3, 7]]},
        {"hours_utc": [[1, 28]]},
        {"off_peak_days_utc": [7]},
        {"off_peak_days_utc": [True]},
        {"holidays": ["unknown"]},
    ],
)
def test_invalid_gateway_windows_do_not_turn_into_permanent_low_prices(
    windows: Row,
) -> None:
    with pytest.raises((ValueError, TypeError)):
        parse(PROVIDER, page(mapped("a/b", base=OFF, peak=WINDOWS | windows)))


def test_duplicate_routes_and_partial_pages_are_rejected() -> None:
    for body in (page(), page(GPT, GPT), CATALOG[:-1] + ',"next":"cursor"}'):
        with pytest.raises(ValueError):
            parse(PROVIDER, body)


def test_gateway_daily_window_runs_until_midnight_without_excluded_days() -> None:
    peak = {"peak": PEAK, "off_peak": OFF, "hours_utc": [[14, 24]]}
    (daily,) = parse(PROVIDER, page(mapped("example/test", base=OFF, peak=peak)))
    assert quote(daily, input_tokens=1000, at="2027-01-02T23:59Z").total == Decimal(
        "0.0003"
    )
    assert quote(daily, input_tokens=1000, at="2027-01-03T00:00Z").total == Decimal(
        "0.00015"
    )


@pytest.mark.parametrize(
    "entry",
    [
        dict(GPT, free=True),
        mapped("a/b", outputs=()),
        mapped("a/b", request="1"),
        mapped("a/b", input_audio_cache_read="1", base=BASE),
        mapped("a/b", outputs=("embedding",), prompt="0.4e-6", web_search="0.005"),
        mapped(
            "a/b",
            outputs=("transcription",),
            input_audio_hour="0.04",
            input_cache_read="0.2e-6",
        ),
        mapped(
            "a/b",
            outputs=("decision",),
            prompt="0.4e-6",
            input_audio="2e-6",
            discount="0.03",
        ),
        mapped("a/b", outputs=("transcription",), input_audio_hour="0"),
    ],
)
def test_reject_incomplete_or_mixed_operation_charges(entry: Row) -> None:
    with pytest.raises((TypeError, ValueError)):
        parse(PROVIDER, page(entry))


def test_pinned_transcription_is_more_specific_than_directory_chat_metadata() -> None:
    from catalog.services.merge import enrich

    (direct,) = parse(PROVIDER, page(WHISPER))
    directory = direct.model_copy(
        update={"source": "https://models.dev/api.json", "model_type": "chat"}
    )
    merged = enrich(direct, directory)
    assert merged.model_type == "transcription"
    assert merged.metadata_source == directory.source
    assert enrich(directory, direct).model_type == "transcription"


def test_provider_rejection_fee_is_separate_from_successful_usage() -> None:
    (grok,) = parse(
        PROVIDER, page(mapped("xai/grok-4", base=BASE, content_filter="0.05"))
    )
    assert quote(grok, input_tokens=1000).total == Decimal("0.0025")
    assert grok.summary and "$0.05" in grok.summary and "rejection" in grok.summary


def test_unlisted_tier_cache_columns_use_the_same_mappings_base_rates() -> None:
    (row,) = parse(
        PROVIDER,
        page(
            mapped(
                "provider/test",
                base=BASE,
                tiers=[
                    {"up_to_tokens": 100, **BASE},
                    {"up_to_tokens": None, "prompt": "3e-6", "completion": "18e-6"},
                ],
            )
        ),
    )
    assert quote(row, input_tokens=1000, cache_read_tokens=1000).total == Decimal(
        "0.00325"
    )


def test_gateway_archive_blocks_stale_directory_prices_until_reopened() -> None:
    from catalog.schemas.catalog import Catalog
    from catalog.sources.listings import listing, tokens

    async def directory(
        _client: httpx.AsyncClient, _providers: frozenset[str]
    ) -> Catalog:
        rates = tokens(Decimal(1), Decimal(3))
        return Catalog(
            sources=[],
            models=[
                listing(PROVIDER, "Gateway", "https://directory.example", key, rates)
                for key in ("tencent/step-5-preview", "other/step-5-preview")
            ],
        )

    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    assert "include_deactivated=true" in feed.url
    registry = SourceRegistry(providers=(feed,), directories=(directory,))
    stop = "2024-01-02T16:00:00.000Z"
    inactive = mapped(
        "tencent/step-5-preview", base=BASE, features={"deactivated_at": stop}
    )
    other = mapped(
        "past/only",
        outputs=("video",),
        features={"deactivated_at": "2024-01-01T00:00:00Z"},
    )

    def sync(*items: Row) -> Catalog:
        return read(
            registry, {feed.url: httpx.Response(200, text=page(WHISPER, *items))}
        )

    catalog = sync(inactive, other)
    rows = {m.upstream_id: m for m in catalog.models}
    assert set(rows) == {
        "groq/whisper",
        "tencent/step-5-preview",
        "other/step-5-preview",
    }
    closed = rows["tencent/step-5-preview"]
    assert closed.status == "retired" and closed.notice_source == feed.url
    assert closed.summary and "16:00 UTC" in closed.summary
    assert (
        not closed.has_rates
        and not closed.tariff
        and not closed.prices
        and not closed.price_source
    )
    assert quote(closed, input_tokens=1000).total is None
    assert quote(rows["other/step-5-preview"], input_tokens=1000).total == Decimal(
        "0.001"
    )
    notice = catalog.removed_notices[PROVIDER, "past/only"]
    assert notice.status == "retired" and str(notice.retirement) == "2024-01-01"
    retained = next(m for m in sync().models if m.upstream_id == closed.upstream_id)
    assert (
        retained.status == "retired"
        and retained.notice_retained
        and not retained.has_rates
    )
    reopened = next(
        m
        for m in sync(mapped(closed.upstream_id, base=BASE)).models
        if m.upstream_id == closed.upstream_id
    )
    assert (
        reopened.status == "active"
        and not reopened.notice_retained
        and reopened.price_source == feed.url
    )


def test_archived_gateway_mappings_must_agree_on_identity_and_cutoff() -> None:
    old = mapped(
        "a/closed", base=BASE, features={"deactivated_at": "2024-01-02T16:00:00Z"}
    )
    for invalid in (
        dict(old, id="b/closed"),
        dict(old, deactivated_at="2024-01-03T16:00:00Z"),
        dict(old, deactivated_at="2024-01-02T16:00:00"),
    ):
        with pytest.raises(ValueError):
            parse(PROVIDER, page(WHISPER, invalid))
