"""Prices from Cloudflare's individual Workers AI model cards."""

from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import WORKERS, worker_card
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
