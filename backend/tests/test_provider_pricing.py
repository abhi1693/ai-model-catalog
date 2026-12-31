import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from catalog.schemas.catalog import Catalog, Offering
from catalog.sources import deepinfra, vercel as gateway
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry
from tests.test_estimates import quote


def parsed(provider: str, data: object) -> list[Offering]:
    feeds = {feed.provider: feed for feed in DEFAULT_SOURCES.providers}
    assert provider in feeds
    return feeds[provider].parse(json.dumps(data).encode())


def di(key: str, **price: object) -> dict[str, object]:
    return {
        "model_name": key,
        "type": "text-generation",
        "max_tokens": 8192,
        "tags": ["tools", "priority"],
        "pricing": {
            "type": "tokens",
            "cents_per_input_token": "0.0002",
            "cents_per_output_token": "0.001",
            **price,
        },
    }


def test_deepinfra_handles_discounts_flex_explicit_cache_and_no_private_rows() -> None:
    rows = parsed(
        "deepinfra",
        [
            di(
                "org/id",
                discount="0.05",
                rate_per_input_token_cached="0.1",
                rate_per_service_tier_priority="1.5",
                rate_per_service_tier_flex="0.8",
                rate_per_explicit_cache_write_token={"5m": "1.25", "1h": 2},
            ),
            {**di("private"), "private": True},
            {**di("old"), "deprecated": 1800000000, "replaced_by": "new"},
            {
                "model_name": "stt",
                "type": "automatic-speech-recognition",
                "pricing": {"type": "input_length", "cents_per_input_sec": "0.001"},
            },
        ],
    )
    assert [m.upstream_id for m in rows] == ["org/id", "stt"]
    prices = rows[0].prices
    assert prices is not None
    assert prices.input == Decimal("1.90")
    assert quote(rows[0], input_tokens=1000, service_tier="priority").total == Decimal(
        "0.00285"
    )
    assert quote(
        rows[0],
        cache_write_tokens=1000,
        explicit_cache=True,
        cache_ttl="1h",
        service_tier="flex",
    ).total == Decimal("0.00304")
    assert quote(rows[1], audio_input_seconds=10).total == Decimal("0.0001")
    with pytest.raises(ValueError):
        parsed("deepinfra", [di("bad", discount=2)])


def test_deepinfra_context_tier_and_unstructured_fee_are_distinct() -> None:
    rows = parsed(
        "deepinfra",
        [
            di(
                "known",
                full="$2 in $10 out $0.20 cached <= 32K, $4 in $20 out $0.40 cached",
                rate_per_input_token_cached="0.1",
            ),
            di("unknown", full="custom pricing"),
        ],
    )
    prices = rows[0].prices
    assert prices is not None
    assert prices.tiers[0].above_tokens == 32000
    assert prices.tiers[0].cache_read == Decimal("0.4")
    assert rows[1].prices is None


def vercel(key: str, kind: str, pricing: object) -> dict[str, object]:
    return {
        "id": key,
        "name": key,
        "type": kind,
        "pricing": pricing,
        "modalities": {"input": ["text"], "output": ["text"]},
    }


def test_vercel_normalizes_token_tiers_regions_and_media() -> None:
    rows = parsed(
        "vercel",
        {
            "data": [
                vercel(
                    "org/x",
                    "language",
                    {
                        "input": "0.000001",
                        "output": "0.000005",
                        "input_tiers": [
                            {"min": 0, "max": 200001, "cost": "0.000001"},
                            {"min": 200001, "cost": "0.000002"},
                        ],
                        "output_tiers": [
                            {"min": 0, "max": 200001, "cost": "0.000005"},
                            {"min": 200001, "cost": "0.000008"},
                        ],
                        "service_tiers": {
                            "flex": {"input": "0.0000005", "output": "0.0000025"}
                        },
                        "regional": {
                            "us": {"input": "0.0000011", "output": "0.0000055"}
                        },
                        "web_search": "10",
                    },
                ),
                vercel(
                    "org/video",
                    "video",
                    {
                        "video_duration_pricing": [
                            {"resolution": "720p", "cost_per_second": "0.1"},
                            {"resolution": "1080p", "cost_per_second": "0.2"},
                        ]
                    },
                ),
                vercel(
                    "org/img",
                    "image",
                    {
                        "image_dimension_quality_pricing": [
                            {"size": "100x100", "quality": "high", "cost": "0.08"}
                        ]
                    },
                ),
                vercel(
                    "org/y-batch",
                    "language",
                    {"input": "0.000001", "output": "0", "varies_by_provider": True},
                ),
            ]
        },
    )
    prices = rows[0].prices
    assert prices is not None
    assert prices.tiers[0].above_tokens == 200000
    assert quote(rows[0], input_tokens=200001, searches=1).total == Decimal("0.410002")
    assert quote(rows[0], input_tokens=200000, region="us").total == Decimal("0.22")
    assert quote(rows[0], output_tokens=1000, service_tier="flex").total == Decimal(
        "0.0025"
    )
    assert (
        quote(rows[0], output_tokens=1000, service_tier="flex", region="us").total
        is None
    )
    assert quote(rows[1], resolution="720p", video_seconds=5).total == Decimal("0.5")
    assert quote(rows[1], resolution="absent", video_seconds=5).total is None
    assert quote(
        rows[2], resolution="100x100", quality="high", images=2
    ).total == Decimal("0.16")
    assert (
        rows[3].upstream_id.endswith("-batch")
        and quote(rows[3], input_tokens=5).total is None
    )


def test_huggingface_requires_exact_live_route_and_never_combines_rates() -> None:
    row = parsed(
        "huggingface",
        {
            "data": [
                {
                    "id": "org/m",
                    "architecture": {
                        "input_modalities": ["text"],
                        "output_modalities": ["text"],
                    },
                    "providers": [
                        {
                            "provider": "a",
                            "status": "live",
                            "context_length": 8192,
                            "pricing": {"input": 1, "output": 2},
                        },
                        {
                            "provider": "b",
                            "status": "live",
                            "pricing": {"input": 2, "output": 1},
                        },
                        {
                            "provider": "old",
                            "status": "offline",
                            "pricing": {"input": 0, "output": 0},
                        },
                    ],
                }
            ]
        },
    )[0]
    assert row.prices is None
    assert [r.id for r in row.routes] == ["a", "b"]
    assert quote(row, input_tokens=1000).total is None
    assert quote(row, input_tokens=1000, route="old").total is None
    assert quote(
        row, input_tokens=1000, output_tokens=2000, route="b"
    ).total == Decimal("0.004")
    assert quote(row, input_tokens=9000, route="a").total is None


def test_cache_tiers_allow_first_override_and_respect_explicit_bounds() -> None:
    p: gateway.Pricing = {
        "input": "0.000001",
        "output": "0.000002",
        "input_cache_read": "0.0000002",
        "input_cache_read_tiers": [{"min": 200001, "cost": "0.0000004"}],
    }
    item = parsed("vercel", {"data": [vercel("org/m", "language", p)]})[0]
    assert item.prices is not None
    assert item.prices.cache_read == Decimal("0.2")
    assert item.prices.tiers[0].cache_read == Decimal("0.4")
    p["input_cache_read_tiers"].insert(
        0, {"min": 0, "max": 199000, "cost": "0.0000002"}
    )
    with pytest.raises(ValueError):
        parsed("vercel", {"data": [vercel("org/m", "language", p)]})


def test_fixed_image_unit_is_not_a_variable_resolution_quote() -> None:
    bria: deepinfra.Model = {
        "model_name": "Bria/remove_background_guided",
        "type": "text-to-image",
        "description": "Remove a background with a prompt.",
        "pricing": {
            "type": "image_units",
            "cents_per_image_unit": "3.0",
            "default_width": 0,
            "default_height": 0,
            "default_iterations": 0,
            "usage_from_cost": False,
        },
    }
    fixed, sized = parsed(
        "deepinfra",
        [
            bria,
            {
                **bria,
                "model_name": "var/sized",
                "pricing": {**bria["pricing"], "default_width": 1024},
            },
        ],
    )
    assert fixed.outputs == ["image"]
    assert fixed.summary == bria["description"]
    assert quote(fixed, images=3).total == Decimal("0.09")
    assert quote(sized, images=3).total is None


def test_vercel_video_uses_provider_billed_tokens_and_requires_both_selectors() -> None:
    (model,) = parsed(
        "vercel",
        {
            "data": [
                vercel(
                    "b/video",
                    "video",
                    {
                        "video_token_pricing": {
                            "tiers": [
                                {
                                    "resolution": "720p",
                                    "no_video_input": {"cost_per_million_tokens": "7"},
                                    "with_video_input": {
                                        "cost_per_million_tokens": "4.3"
                                    },
                                }
                            ]
                        },
                    },
                )
            ]
        },
    )
    assert quote(
        model, video_tokens=5000, resolution="720p", input_video=True
    ).total == Decimal("0.0215")
    assert quote(
        model, video_tokens=5000, resolution="720p", input_video=False
    ).total == Decimal("0.035")
    assert quote(model, video_tokens=5000, resolution="720p").total is None
    assert (
        quote(model, video_tokens=5000, resolution="2k", input_video=False).total
        is None
    )


def test_vercel_session_time_and_messages_are_separate_charges() -> None:
    (model,) = parsed(
        "vercel",
        {
            "data": [
                vercel(
                    "v/live",
                    "realtime",
                    {
                        "realtime_session_duration_cost_per_second": "0.001334",
                        "realtime_client_message_cost": "0.004",
                    },
                )
            ]
        },
    )
    quote_result = quote(model, session_seconds=20, client_messages=3, requests=2)
    assert quote_result.total == Decimal("0.07736")
    assert [line.unit for line in quote_result.lines] == ["second", "message"]
    assert quote(model, client_messages=3).total is None


def test_vercel_transcription_options_replace_or_add_to_base_rates() -> None:
    options = [
        {
            "cost_per_second": "0.0001",
            "option": "diarize",
            "rate_kind": "add_on",
            "streaming": True,
        },
        {
            "cost_per_second": "0.0002",
            "option": "keyterm",
            "rate_kind": "add_on",
            "streaming": True,
        },
        {
            "cost_per_second": "0.0005",
            "option": "multilingual",
            "rate_kind": "base_rate",
            "streaming": True,
        },
    ]
    full, partial = parsed(
        "vercel",
        {
            "data": [
                vercel(
                    "org/nova",
                    "transcription",
                    {
                        "transcription_duration_cost_per_second": "0.0004",
                        "transcription_option_pricing": options,
                    },
                ),
                vercel(
                    "org/flux",
                    "transcription",
                    {"transcription_option_pricing": options[:1]},
                ),
            ]
        },
    )
    assert quote(full, audio_input_seconds=60).total == Decimal("0.024")
    assert quote(
        full,
        audio_input_seconds=60,
        streaming=True,
        multilingual=True,
        diarize=True,
        keyterm=True,
    ).total == Decimal("0.048")
    assert quote(full, audio_input_seconds=60, diarize=True).total is None
    assert (
        quote(partial, audio_input_seconds=60, streaming=True, diarize=True).total
        is None
    )


def test_deepinfra_uses_billed_video_direction_and_checks_resolutions() -> None:
    def video(
        key: str, summary: str, columns: list[str], rows: list[list[str]]
    ) -> dict[str, object]:
        return {
            "model_name": key,
            "type": "text-to-video",
            "pricing": {
                "type": "output_length",
                "full": summary,
                "table": {"columns": columns, "rows": rows},
            },
        }

    cols = ["resolution", "$ cost per second"]
    render, edit, both, sized = parsed(
        "deepinfra",
        [
            video(
                "render",
                "$0.10 / second for 720P, $0.20 / second for 1080P",
                cols,
                [["780P", "$0.10"], ["1080P", "$0.20"]],
            ),
            video(
                "edit",
                "$0.10 / second of input video at 720p output",
                ["output resolution", cols[1]],
                [["720p", "$0.10"]],
            ),
            video(
                "both",
                "$0.14 / second for 720P of generated video. Input videos billed separately",
                ["resolution", "$ per generated second", "$ per input video second"],
                [["720P", "$0.14", "$0.084"]],
            ),
            video(
                "sized",
                "$0.12 / second of input video up to 720p (short side)",
                ["input short side", cols[1]],
                [["up to 720", "$0.12"]],
            ),
        ],
    )
    assert quote(render, video_seconds=10, resolution="1080P").total == Decimal(2)
    assert quote(render, video_seconds=10, resolution="780P").total is None
    assert quote(render, video_seconds=10).total is None
    assert quote(edit, video_input_seconds=3, resolution="720p").total == Decimal(
        "0.30"
    )
    assert quote(edit, video_seconds=3, resolution="720p").total is None
    assert quote(
        both, video_input_seconds=5, video_seconds=10, resolution="720P"
    ).total == Decimal("1.82")
    assert quote(
        sized, video_input_seconds=10, input_resolution="up to 720"
    ).total == Decimal("1.20")


def test_deepinfra_notices_mark_exact_directory_id_from_the_same_snapshot(
    tmp_path: Path,
) -> None:
    import asyncio

    from catalog.services.refresh import refresh
    from catalog.sources.deepinfra import feed
    from catalog.sources.listings import listing

    async def directory(
        _client: httpx.AsyncClient, _path: Path, _direct: frozenset[str]
    ) -> Catalog:
        return Catalog(
            models=[
                listing("deepinfra", "DeepInfra", "https://example.com", "old", [])
            ],
            sources=[],
        )

    count = 0

    def fetch(_request: httpx.Request) -> httpx.Response:
        nonlocal count
        count += 1
        return (
            httpx.Response(
                200,
                json=[
                    di("new"),
                    {**di("old"), "deprecated": 1700000000, "replaced_by": "new"},
                    {**di("unused"), "deprecated": 1},
                ],
            )
            if count == 1
            else httpx.Response(500)
        )

    for i in range(2):
        catalog = asyncio.run(
            refresh(
                tmp_path,
                httpx.MockTransport(fetch),
                sources=SourceRegistry(providers=(feed,), directories=(directory,)),
            )
        )
        assert count == i + 1
        assert catalog.sources[0].stale == bool(i)
        new, old = catalog.models
        assert old.status == "deprecated" and old.replacements == ["new"]
        assert not old.retirement and old.notice_source == feed.url
        assert new.status == "active"


def test_price_floor_in_preview_retains_its_variant_requirement() -> None:
    from catalog.services.discovery import preview

    (row,) = parsed(
        "vercel",
        {
            "data": [
                vercel(
                    "video",
                    "video",
                    {
                        "video_duration_pricing": [
                            {"resolution": "4k", "cost_per_second": "1.5"},
                            {"resolution": "720p", "cost_per_second": "0.3"},
                        ]
                    },
                )
            ]
        },
    )
    result = preview(row).model_dump(mode="json")
    assert result["base_rates"][0]["require_match"] is True
    assert "overrides" not in result["base_rates"][0]
