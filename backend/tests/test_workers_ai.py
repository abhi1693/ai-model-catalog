"""Prices from Cloudflare's individual Workers AI model cards."""

from decimal import Decimal

import httpx
import pytest

from catalog.schemas.pricing import Tariff
from catalog.services.change_details import rate_changes
from catalog.services.history import state
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import (
    FLUX_DEV,
    KLEIN_4,
    KLEIN_9,
    LUCID,
    PHOENIX,
    SCHNELL,
    WORKERS,
    WORKERS_ALL,
    WORKERS_IMAGES,
    image_card,
    worker_card,
)
from tests.test_documents import parse
from tests.test_estimates import quote

PROVIDER = "cloudflare-workers-ai"
URL = "https://developers.cloudflare.com/workers-ai/llms-full.txt"


def test_exact_workers_prices_have_distinct_publisher_and_billing_units() -> None:
    chat, embedding, speech, audio = parse(PROVIDER, WORKERS)
    assert chat.upstream_id == "@cf/lab/Pro" and chat.price_source == URL
    assert source_origin(URL, PROVIDER) == "official"
    assert source_origin(URL, "cloudflare-ai-gateway") is None
    assert quote(
        chat, input_tokens=1000, cache_read_tokens=500, output_tokens=150
    ).total == Decimal("0.00219")
    assert embedding.model_type == "embedding" and not embedding.prices
    assert quote(embedding, input_tokens=125).total == Decimal("0.000008325")
    assert quote(embedding, output_tokens=50).total is None
    assert quote(speech, input_characters=1500).total == Decimal("0.0225")
    assert quote(audio, audio_input_seconds=90, websocket=False).total == Decimal(
        "0.0078"
    )
    assert quote(audio, audio_input_seconds=90, websocket=True).total == Decimal(
        "0.0138"
    )
    assert quote(audio, audio_input_seconds=90).total is None


def test_workers_does_not_quote_unsupported_image_or_transport_options() -> None:
    extra = (
        worker_card("Text-to-Image", "@cf/third/draw", "$0.007 per tile")
        + worker_card("Text Generation", "@cf/third/unknown", "unlisted").replace(
            "Unit Pricing", "Context Window"
        )
        + worker_card(
            "Text Generation",
            "@cf/lab/pro",
            "$1 per M input tokens, $3 per M output tokens",
        )
        + worker_card(
            "Automatic Speech Recognition",
            "@cf/third/stream",
            "$0.0077 per audio minute (websocket)",
        )
        + worker_card(
            "Automatic Speech Recognition", "@cf/lab/file", "$0.000513 per audio minute"
        )
    )
    *original, second, stream, upload = parse(PROVIDER, WORKERS + extra)
    assert second.upstream_id == "@cf/lab/pro" and len(original) == 4
    assert quote(second, input_tokens=77, cache_read_tokens=1).total is None
    assert quote(stream, audio_input_seconds=60, websocket=False).total is None
    assert quote(stream, audio_input_seconds=60, websocket=True).total == Decimal(
        "0.0077"
    )
    assert quote(upload, audio_input_seconds=30).total == Decimal("0.0002565")


def test_classification_preserves_per_request_and_per_token_billing() -> None:
    classifier = worker_card(
        "Image Classification", "@cf/lab/image", "$0.00000251 per inference request"
    )
    reranker = worker_card(
        "Text Classification", "@cf/lab/text", "$0.00311 per M input tokens"
    )
    *_, image, text = parse(PROVIDER, WORKERS + classifier + reranker)
    assert image.inputs == ["image"] and not image.prices
    assert quote(image, requests=10).total == Decimal("0.0000251")
    assert quote(text, input_tokens=10000).total == Decimal("0.0000311")


def test_workers_rerankers_return_scores_without_offering_text_generation() -> None:
    card = worker_card(
        "Text Classification",
        "@cf/baai/bge-reranker-base-v2",
        "$0.01 per M input tokens",
    )
    *_, row = parse(PROVIDER, WORKERS + card)
    assert row.model_type == "reranking"
    assert row.inputs == ["text"] and row.outputs == ["reranking"]
    assert quote(row, input_tokens=100, output_tokens=1).total is None


def test_waived_output_has_to_be_explicit_and_specific_to_its_card() -> None:
    offer = worker_card(
        "Text Generation", "@cf/cloudflare/clef", "$0.24 per M input tokens"
    )
    *_, free = parse(
        PROVIDER, WORKERS + offer + "\nClef models do not charge for output tokens."
    )
    assert free.prices and free.prices.output == 0
    assert quote(free, input_tokens=500, output_tokens=160).total == Decimal("0.00012")
    with pytest.raises(ValueError):
        parse(
            PROVIDER,
            WORKERS + offer + "\n---\nAnother model does not charge for output tokens.",
        )


@pytest.mark.parametrize(
    "bad",
    [
        "",
        WORKERS.split("Text-to-Speech")[0],
        WORKERS.replace("$1.40", "1.40"),
        WORKERS.replace("$4.40", "$-4.40"),
        WORKERS.replace("M cached input tokens", "M output tokens"),
        WORKERS.replace("per 1k characters", "per second"),
        WORKERS.replace("per audio minute,", "per hour,"),
        WORKERS.replace("1k characters", "M input tokens"),
        WORKERS.replace(
            "M input tokens, $4.40", "M input tokens, $0.20 per search, $4.40"
        ),
        WORKERS.replace("per M output tokens", "per M output tokens | $1.20"),
        WORKERS.replace("@cf/lab/Pro", "lab/Pro"),
        WORKERS.replace("@cf/lab/Pro", "@cf/../Pro"),
    ],
)
def test_invalid_workers_tables_cannot_publish_partial_or_ambiguous_prices(
    bad: str,
) -> None:
    with pytest.raises(ValueError):
        parse(PROVIDER, bad)


@pytest.mark.anyio
async def test_incomplete_workers_feed_retains_previous_prices_and_check_time() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    bodies = iter([WORKERS, WORKERS + WORKERS, WORKERS.replace("per 1k", "per 100")])

    def response(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL
        return httpx.Response(200, text=next(bodies))

    async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
        fresh, records = await feed.fetch(client)
        assert records and len(records.models) == 4 and not fresh.stale
        for _ in range(2):
            stale, retained = await feed.fetch(client)
            assert stale.stale and stale.checked_at == fresh.checked_at
            assert retained == records


def test_workers_image_minimum_and_increment_are_per_request() -> None:
    *_, small, large = parse(PROVIDER, WORKERS + WORKERS_IMAGES)
    assert [small.upstream_id, large.upstream_id] == [KLEIN_4, KLEIN_9]
    assert small.model_type == "image" and small.price_source == URL
    assert quote(small, megapixels=0.25, requests=2).total == Decimal("0.002292")
    assert quote(small, megapixels=2.5, input_megapixels=0.5).total == Decimal(
        "0.002983"
    )
    assert quote(large, megapixels=0.5).total == Decimal("0.015")
    assert quote(large, megapixels=1).total == Decimal("0.015")
    assert quote(large, input_megapixels=3).total is None
    result = quote(large, megapixels=2.5, input_megapixels=0.5, requests=2)
    assert result.total == Decimal("0.038")
    assert {line.component: (line.units, line.price) for line in result.lines} == {
        "first_megapixel": (Decimal(2), Decimal("0.015")),
        "additional_megapixels": (Decimal(3), Decimal("0.002")),
        "input_megapixels": (Decimal(1), Decimal("0.002")),
    }
    assert all(line.source == URL for line in result.lines)


def test_workers_table_never_revives_a_model_missing_from_the_inventory() -> None:
    models = parse(PROVIDER, WORKERS + WORKERS_IMAGES.replace(image_card(KLEIN_9), ""))
    assert len(models) == 5 and models[-1].upstream_id == KLEIN_4


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("$0.015", "$-0.015"),
        ("| " + KLEIN_9, "| @cf/lab/renamed"),
        ("| " + KLEIN_9, "| " + KLEIN_4),
        ("Price in Tokens", "Price in Credits"),
        ("1 MP minimum", "2 MP minimum"),
        ("1 MP minimum", "11 MP minimum"),
        (image_card(KLEIN_4), image_card(KLEIN_4) * 2),
        ("per subsequent MP", "per step"),
        ("input images are billed proportionally", "input images are rounded"),
    ],
)
def test_workers_rejects_changed_image_units_or_minimums(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse(PROVIDER, WORKERS + WORKERS_IMAGES.replace(old, new))


def test_first_and_additional_image_prices_have_distinct_history() -> None:
    cards = WORKERS + WORKERS_IMAGES
    old = parse(PROVIDER, cards)[-1]
    new = parse(PROVIDER, cards.replace("$0.002 per subsequent", "$0 per subsequent"))[
        -1
    ]
    assert quote(new, megapixels=5).total == Decimal("0.015")
    (change,) = rate_changes(state(old), state(new), "price")
    assert (change.label, change.before, change.after, change.unit) == (
        "Image output",
        "$0.002",
        "$0.00",
        "per additional megapixel",
    )


@pytest.mark.parametrize(
    "field",
    [
        {"direction": "input"},
        {"unit": "token"},
        {"minimum": 2},
        {"quantity": 10},
        {"included_daily": 1},
        {"overrides": [{"when": {"batch": {"equals": True}}, "price": 1}]},
    ],
)
def test_incremental_image_pricing_rejects_unsupported_charges(
    field: dict[str, object],
) -> None:
    rate = {
        "direction": "output",
        "modality": "image",
        "unit": "megapixel",
        "quantity": 1,
        "price": "0.015",
        "additional_unit_price": "0.002",
        "minimum": 1,
    }
    with pytest.raises(ValueError, match="additional unit"):
        Tariff.model_validate({"rates": [{**rate, **field}]})


def test_billed_tiles_and_steps_are_distinct_from_tile_steps() -> None:
    models = {item.upstream_id: item for item in parse(PROVIDER, WORKERS_ALL)}
    assert len(models) == 10
    for key, price in (
        (SCHNELL, "0.0006336"),
        (LUCID, "0.028512"),
        (PHOENIX, "0.02376"),
    ):
        item = models[key]
        assert item.price_source == URL and item.inputs == ["text"]
        result = quote(item, output_tiles=4, diffusion_steps=4)
        assert result.total == Decimal(price)
        assert [line.units for line in result.lines] == [4, 4]
        assert (
            quote(item, output_tiles=4, diffusion_steps=4, input_tiles=1).total is None
        )
    item = models[FLUX_DEV]
    assert item.inputs == ["text", "image"]
    result = quote(item, output_tiles=4, input_tiles=2, diffusion_steps=10, requests=3)
    assert result.total == Decimal("0.0618")
    assert {line.component: line.units for line in result.lines} == {
        "output_tile_steps": Decimal(120),
        "input_tile_steps": Decimal(60),
    }
    assert all(
        line.unit == "tile_512_step" and line.source == URL for line in result.lines
    )
    assert quote(item, output_tiles=4, diffusion_steps=10).total == Decimal("0.0164")


@pytest.mark.parametrize("key", [SCHNELL, FLUX_DEV])
def test_missing_image_usage_does_not_assume_a_step_count_or_output_size(
    key: str,
) -> None:
    models = {item.upstream_id: item for item in parse(PROVIDER, WORKERS_ALL)}
    item = models[key]
    for values in (
        {"output_tiles": 1},
        {"input_tiles": 4, "diffusion_steps": 2},
        {"diffusion_steps": 3},
    ):
        result = quote(item, **values)
        assert result.total is None and any(
            "output tiles" in w and "steps" in w for w in result.warnings
        )
    assert quote(item, output_tiles=1, diffusion_steps=2, megapixels=3).total is None
    assert quote(models[KLEIN_9], megapixels=1, diffusion_steps=2).total is None
    with pytest.raises(ValueError):
        quote(item, output_tiles=0.25, diffusion_steps=2)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("per 512x512 tile", "per 1024x1024 tile"),
        ("per input 512x512 tile, per step", "per input 512x512 tile"),
        ("$0.007 per 512 by 512 tile", "$0.008 per 512 by 512 tile"),
        ("$0.007 per 512 by 512 tile", "$0 per 512 by 512 tile"),
        ("$0.00583 per 512 by 512 tile", "$0.006 per 512 by 512 tile"),
        ("$0.000132 per step |", "$0.001 per step |"),
        ("$0.005830", "$-0.001"),
        ("$0.00021", "N/A"),
    ],
)
def test_unknown_tile_units_or_conflicting_card_retain_previous_table(
    old: str, new: str
) -> None:
    with pytest.raises(ValueError):
        parse(PROVIDER, WORKERS_ALL.replace(old, new, 1))


def test_image_history_identifies_whether_a_tile_price_is_per_step() -> None:
    before = {item.upstream_id: item for item in parse(PROVIDER, WORKERS_ALL)}
    raw = WORKERS_ALL.replace("$0.00041", "$0.00042").replace("$0.0000528", "$0.000055")
    after = {item.upstream_id: item for item in parse(PROVIDER, raw)}
    for key, unit in (
        (FLUX_DEV, "per 512 × 512 tile per step"),
        (SCHNELL, "per 512 × 512 tile"),
    ):
        (change,) = rate_changes(state(before[key]), state(after[key]), "price")
        assert change.label == "Image output" and change.unit == unit


@pytest.mark.parametrize(
    "units",
    [["tile_512"], ["step"], ["tile_512_step", "step"], ["tile_512_step", "tile_512"]],
)
def test_partial_or_mixed_tile_rules_are_invalid(units: list[str]) -> None:
    with pytest.raises(ValueError, match="tile"):
        Tariff.model_validate(
            {
                "rates": [
                    {
                        "modality": "image",
                        "direction": "output",
                        "unit": unit,
                        "price": 1,
                        "quantity": 1,
                    }
                    for unit in units
                ]
            }
        )


def test_tile_schemas_require_single_image_units() -> None:
    with pytest.raises(ValueError, match="one image tile"):
        Tariff.model_validate(
            {
                "rates": [
                    {
                        "modality": "video",
                        "direction": "output",
                        "unit": "tile_512_step",
                        "price": 1,
                        "quantity": 1,
                    }
                ]
            }
        )


def test_image_quote_matches_the_mcp_tool_and_keeps_the_public_rate_units(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient

    from catalog.api import app
    from tests import startup
    from tests.test_discovery import rpc

    def handle(request: httpx.Request) -> httpx.Response:
        if str(request.url) == URL:
            return httpx.Response(200, text=WORKERS_ALL)
        return httpx.Response(503)

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(handle))
    with TestClient(app, base_url="http://localhost:8100") as client:
        startup.publish(client)
        models = client.get("/v1/browse", params={"provider": PROVIDER}).json()[
            "models"
        ]
        rows = {
            row["upstream_id"]: row["base_rates"]
            for row in models
            if row["model_type"] == "image"
        }
        assert [r["unit"] for r in rows[SCHNELL]] == ["tile_512", "step"]
        assert rows[KLEIN_9][1]["additional_unit_price"] == "0.002"
        model = {"provider": PROVIDER, "upstream_id": FLUX_DEV}
        usage: dict[str, int | str] = {
            "output_tiles": 4,
            "input_tiles": 2,
            "diffusion_steps": 4,
            "requests": 3,
            "at": "2027-01-02T12:00:00Z",
        }
        response = client.get("/v1/estimate", params={**model, **usage})
        assert response.status_code == 200
        assert Decimal(response.json()["total"]) == Decimal("0.02472")
        tool = rpc(
            client,
            "tools/call",
            {"name": "estimate_cost", "arguments": {**model, "workload": usage}},
        )
        assert tool["structuredContent"] == response.json()
        assert (
            client.get(
                "/v1/estimate", params={**model, "output_tiles": 1.5}
            ).status_code
            == 422
        )


def test_image_pricing_only_requires_notes_for_models_still_listed() -> None:
    only_tiles = (
        WORKERS_ALL.replace(image_card(KLEIN_4), "")
        .replace(image_card(KLEIN_9), "")
        .split("For `@cf/black-forest-labs/")[0]
    )
    assert len(parse(PROVIDER, only_tiles)) == 8
    one_size = WORKERS_ALL.replace(image_card(KLEIN_4), "").replace(
        f"`{KLEIN_4}` and ", ""
    )
    remaining = {model.upstream_id for model in parse(PROVIDER, one_size)}
    assert KLEIN_9 in remaining and KLEIN_4 not in remaining
