"""Only canonical Inference APIs model IDs own a tariff."""

from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import INFERENCE_APIS
from tests.test_documents import parse
from tests.test_estimates import quote

PROVIDER = "inferenceapis"
URL = "https://api.inferenceapis.com/v1/models"


def test_only_canonical_models_have_prices_and_reasoning_counts_as_completion() -> None:
    gpt, vision, *_ = parse(PROVIDER, INFERENCE_APIS)
    assert gpt.upstream_id == "openai/gpt-oss-120b"
    assert gpt.price_source == URL and gpt.context == 131072
    assert gpt.capabilities["tools"] and gpt.inputs == ["text"]
    assert source_origin(URL, PROVIDER) == "official"
    assert source_origin(URL, "openai") is None
    assert quote(
        gpt,
        input_tokens=1000,
        cache_read_tokens=400,
        output_tokens=250,
        reasoning_tokens=250,
    ).total == Decimal("0.00017")
    assert quote(gpt, cache_write_tokens=1).total is None
    assert quote(gpt, input_tokens=100, batch=True).total is None
    assert vision.inputs == ["text", "image"] and "tools" not in vision.capabilities
    assert quote(vision, cache_read_tokens=1).total is None
    assert quote(vision, input_images=1).total is None
    free, *_ = parse(PROVIDER, INFERENCE_APIS.replace("0.025", "0"))
    assert quote(free, cache_read_tokens=1000).total == 0


def test_embedding_rerank_speech_and_transcription_preserve_billing_units() -> None:
    _, _, embed, rank, speech, stt = parse(PROVIDER, INFERENCE_APIS)
    assert embed.model_type == "embedding" and embed.context == 8192
    assert quote(embed, input_tokens=1000).total == Decimal("0.00002")
    assert quote(embed, output_tokens=1).total is None
    assert rank.model_type == "reranking"
    assert quote(rank, input_tokens=5000).total == Decimal("0.00035")
    assert speech.model_type == "speech" and speech.outputs == ["audio"]
    assert quote(speech, input_characters=1000).total == Decimal("0.0048")
    assert quote(speech, input_tokens=1000).total is None
    assert stt.model_type == "transcription" and stt.inputs == ["audio"]
    assert stt.capabilities["diarization"]
    assert quote(stt, audio_input_seconds=90).total == Decimal("0.0015")
    assert quote(stt, audio_input_tokens=1).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"list"', '"page"'),
        ('"object":"list"', '"object":"list","has_more":true'),
        ('"inferenceapis"', '"another"'),
        ('"model"', '"endpoint"'),
        ('"canonical":"openai/gpt-oss-120b"', '"canonical":"missing"'),
        ('"aliases":[]', '"aliases":"other"'),
        ('"id":"Qwen/Qwen3-VL"', '"id":"gpt-oss-120b"'),
        ('"aliases":["gpt-oss-120b"]', '"aliases":["orphan"]'),
        ('"type":"chat"', '"type":"chat","pricing":{}'),
        ('"type":"tts"', '"type":"video"'),
        ('"price":4.8', '"price":4.8,"output":0'),
        ('"price":0.07', '"price":null'),
        ('"input":0.05', '"input":-1'),
        ('"output":0.22,', ""),
        ('"unit":"USD per 1M tokens"', '"unit":"USD per 1K tokens"'),
        ('"USD per audio minute"', '"USD per audio second"'),
        ('"USD per 1M characters"', '"EUR per 1M characters"'),
        ('"cached_input":0.025', '"cache_write":0.025'),
        ('"tools":true', '"tools":"false"'),
        ('"context_length":8192', '"context_length":true'),
    ],
)
def test_reject_partial_or_misidentified_rates(old: str, new: str) -> None:
    with pytest.raises((ValueError, TypeError, KeyError)):
        parse(PROVIDER, INFERENCE_APIS.replace(old, new, 1))


@pytest.mark.anyio
async def test_malformed_or_failed_list_keeps_last_public_prices_and_time() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    results = iter(
        [
            httpx.Response(200, text=INFERENCE_APIS),
            httpx.Response(
                200,
                text=INFERENCE_APIS.replace(
                    "USD per audio minute", "USD per audio hour"
                ),
            ),
            httpx.Response(200, json={"object": "list", "data": []}),
            httpx.Response(503),
        ]
    )

    def handle(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL and request.method == "GET"
        assert "authorization" not in request.headers
        return next(results)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        source, snapshot = await feed.fetch(client)
        assert snapshot and not source.stale and len(snapshot.models) == 6
        for _ in range(3):
            failed, kept = await feed.fetch(client)
            assert failed.stale and failed.checked_at == source.checked_at
            assert kept and kept.model_dump(mode="json") == snapshot.model_dump(
                mode="json"
            )
