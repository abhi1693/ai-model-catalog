"""Checked rate sheets must match the provider, billing key and unit of an existing offering."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from catalog.schemas.catalog import Catalog
from catalog.services.publication import Publication
from catalog.sources import openrouter
from catalog.sources.documents import mistral
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry
from tests.notice_fixtures import MISTRAL
from tests.rate_fixtures import PRICES, SKUS
from tests.test_estimates import quote
from tests.test_sources import read

CLOUD = "https://docs.mistral.ai/inference/pricing.md"
VIDEOS = "https://openrouter.ai/api/v1/videos/models"
AT = datetime(2027, 1, 3, tzinfo=UTC)
VECTORS = """
## Embedding models
- [Vectors](/models/vectors.md) (`demo-embed`): Vectors
"""
MODEL_INDEX = MISTRAL + VECTORS


def load(tmp_path: Path, prices: str = PRICES, videos: object = SKUS) -> Catalog:
    registry = SourceRegistry(
        providers=(mistral.feed, openrouter.feed),
        supplements=DEFAULT_SOURCES.supplements,
    )
    catalog = read(
        tmp_path,
        registry,
        {
            mistral.URL: httpx.Response(200, text=MODEL_INDEX),
            openrouter.URL: httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": key,
                            "name": key,
                            "architecture": {"output_modalities": ["video"]},
                            "pricing": {"prompt": "0", "completion": "0"},
                        }
                        for key in ("lab/edit", "lab/scale", "lab/other", "current")
                    ]
                },
            ),
            CLOUD: httpx.Response(200, text=prices),
            VIDEOS: httpx.Response(200, json=videos),
        },
    )
    return Publication(catalog, b"[]", AT).catalog


def test_mistral_bills_only_official_identifiers_linked_to_priced_documents(
    tmp_path: Path,
) -> None:
    book = load(tmp_path)
    models = {r.upstream_id: r for r in book.models if r.provider == "mistral"}
    assert "not-listed" not in models
    for key in ("current", "current-latest"):
        model = models[key]
        assert model.price_source == CLOUD and model.pricing_status == "complete"
        assert quote(
            model, input_tokens=1000, output_tokens=1000, cache_read_tokens=1000
        ).total == Decimal("0.00287")
    assert not next(
        m
        for m in book.models
        if m.provider == "openrouter" and m.upstream_id == "current"
    ).has_rates
    ocr = models["mistral-ocr-test"]
    assert ocr.pricing_status == "complete" and ocr.priced_components == [
        "document_input"
    ]
    assert quote(ocr, pages=12, requests=2).total == Decimal("0.096")
    assert quote(ocr, input_tokens=12).total is None
    assert quote(
        models["voxtral-mini-transcribe-3"], audio_input_seconds=30
    ).total == Decimal("0.002")
    assert quote(models["voxtral-mini-tts-3"], input_characters=1000).total == Decimal(
        "0.013"
    )
    assert quote(models["demo-embed"], input_tokens=1000).total == Decimal("0.0001")


def test_video_models_use_metered_skus_with_a_per_generation_minimum(
    tmp_path: Path,
) -> None:
    models = {r.upstream_id: r for r in load(tmp_path).models}
    assert "lab/unlisted" not in models
    assert not models["lab/other"].has_rates
    edit = models["lab/edit"]
    assert edit.pricing_status == "complete" and edit.price_source == VIDEOS
    assert quote(edit, video_seconds=1, requests=3).total == Decimal("1.68")
    assert quote(edit, video_seconds=4).total == Decimal("1.12")
    upscale = models["lab/scale"]
    assert quote(upscale, video_megapixel_seconds=10, mode="creative").total == Decimal(
        "0.5"
    )
    assert quote(upscale, video_megapixel_seconds=10, mode="precise").total == Decimal(
        "0.35"
    )
    assert quote(upscale, video_megapixel_seconds=10).total is None
    assert quote(upscale, video_megapixel_seconds=10, mode="other").total is None


def test_sheets_fail_independently_and_keep_verified_prices(tmp_path: Path) -> None:
    prior = load(tmp_path)
    refreshed = load(tmp_path, prices="No USD prices", videos={"data": []})
    assert [s.stale for s in refreshed.sources] == [False, False, True, True]
    assert [s.checked_at for s in refreshed.sources[-2:]] == [
        s.checked_at for s in prior.sources[-2:]
    ]
    assert {m.upstream_id: m.tariff for m in refreshed.models} == {
        m.upstream_id: m.tariff for m in prior.models
    }


def test_unverified_units_and_ambiguous_rates_are_rejected() -> None:
    from catalog.sources import openrouter_video
    from catalog.sources.documents import mistral_prices

    for changed in [
        PRICES.replace("/1000 Pages", "/M Tokens in French"),
        PRICES.replace("3.4€) /M Tokens", "3.4€) /Min"),
        PRICES.replace("/1000 Pages | -", "/1000 Pages | $1 /M Tokens"),
        PRICES + PRICES,
    ]:
        with pytest.raises(ValueError):
            mistral_prices.parse(changed.encode())
    assert not mistral_prices.parse(PRICES.replace("/models/", "/manual/").encode())
    paid = mistral_prices.parse(
        PRICES.replace("## OCR Models", "## Fine-tuning").encode()
    )
    assert "/models/doc.md" not in paid and "/models/current.md" in paid
    assert not openrouter_video.parse(
        b'{"data":[{"id":"a","pricing_skus":{"cents_per_second_output":"0","minimum_cents_per_generation":"32"}}]}'
    )
    with pytest.raises(ValueError, match="Duplicate OpenRouter"):
        openrouter_video.parse(json.dumps({"data": SKUS["data"] * 2}).encode())


def test_separate_audio_input_and_text_output_on_the_same_sheet(tmp_path: Path) -> None:
    book = load(
        tmp_path, prices=PRICES.replace("/Min | - | -", "/Min | - | $1 /M Tokens")
    )
    model = next(
        row for row in book.models if row.upstream_id == "voxtral-mini-transcribe-3"
    )
    assert quote(model, audio_input_seconds=90, output_tokens=200).total == Decimal(
        "0.0062"
    )


def test_video_rate_changes_have_a_readable_billing_unit(tmp_path: Path) -> None:
    from catalog.services.change_details import unit_label

    book = load(tmp_path)
    tariff = next(row.tariff for row in book.models if row.upstream_id == "lab/scale")
    assert tariff and unit_label(tariff.rates[0]) == "per megapixel-second"


def test_rate_sheet_cannot_hide_a_stale_alias_lookup(tmp_path: Path) -> None:
    from catalog.schemas.estimates import Workload
    from catalog.services.discovery import select
    from catalog.services.estimates import estimate
    from catalog.sources.documents import mistral_prices
    from tests.test_public_indexes import directory

    registry = SourceRegistry(
        providers=(mistral.feed,),
        directories=(directory,),
        supplements=(mistral_prices.feed,),
    )

    def refresh_index(response: httpx.Response) -> Catalog:
        return read(
            tmp_path,
            registry,
            {mistral.URL: response, CLOUD: httpx.Response(200, text=PRICES)},
        )

    fresh = refresh_index(httpx.Response(200, text=MODEL_INDEX))
    cached = refresh_index(httpx.Response(503))
    for book in [fresh, cached]:
        item = next(m for m in book.models if m.upstream_id == "mistral-ocr-test")
        selected = select(book, [item])
        result = estimate(item, Workload(pages=5), selected.sources)
        assert result.subtotal == Decimal("0.02")
        if book is fresh:
            assert result.total == result.subtotal and not result.warnings
        else:
            assert result.total is None and any(
                "stale" in message for message in result.warnings
            )
        assert item.inputs == ["text", "image"]
        assert item.price_source == CLOUD
        assert (
            item.source == mistral.URL and item.metadata_source == "https://example.net"
        )
        assert {source.url for source in selected.sources} == {mistral.URL, CLOUD}
