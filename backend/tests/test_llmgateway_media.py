from decimal import Decimal

import pytest

from catalog.services.pricing_info import describe_prices
from tests.llmgateway import PROVIDER, URL, WHISPER, Row, mapped, page
from tests.test_documents import parse
from tests.test_estimates import quote


def test_speech_uses_characters_or_separate_input_and_output_tokens() -> None:
    characters, gemini, qwen = parse(
        PROVIDER,
        page(
            mapped("elevenlabs/eleven-v4", outputs=("audio",), input_character="80e-6"),
            mapped(
                "google-vertex/gemini-3.8-flash-tts",
                outputs=("audio",),
                prompt="1e-6",
                completion="18e-6",
                output_audio="18e-6",
                features={"context_length": 8192, "max_output": 16384},
            ),
            mapped(
                "alibaba/qwen-audio-3.1-tts-next",
                outputs=("audio",),
                prompt="0.93e-6",
                completion="1.87e-6",
            ),
        ),
    )
    for item in (characters, gemini, qwen):
        assert item.model_type == "speech" and item.outputs == ["audio"]
        assert item.price_source == URL and item.prices is None
        assert describe_prices(item).pricing_status == "complete"
    assert characters.context is None and characters.input_limit is None
    assert quote(characters, input_characters=2500, requests=2).total == Decimal("0.40")
    assert quote(characters, input_tokens=10).total is None
    assert (
        gemini.input_limit == 8192
        and gemini.context is None
        and gemini.output_limit == 16384
    )
    assert quote(gemini, input_tokens=8192, audio_output_tokens=16384).total == Decimal(
        "0.303104"
    )
    assert quote(gemini, input_tokens=8193).total is None
    assert quote(gemini, audio_output_tokens=16385).total is None
    assert quote(gemini, output_tokens=10).total is None
    assert quote(qwen, input_tokens=1000, audio_output_tokens=1000).total == Decimal(
        "0.0028"
    )


def test_realtime_and_transcription_have_different_time_meters() -> None:
    grok, live, speech = parse(
        PROVIDER,
        page(
            mapped(
                "xai/grok-voice-3-0",
                inputs=(
                    "text",
                    "audio",
                ),
                outputs=(
                    "text",
                    "audio",
                ),
                input_audio_hour="4.80",
                input_text_item="0.004",
            ),
            mapped(
                "alibaba/qwen-audio-4-live",
                inputs=(
                    "text",
                    "audio",
                ),
                outputs=(
                    "text",
                    "audio",
                ),
                input_audio_hour="2.34",
            ),
            WHISPER,
        ),
    )
    assert (
        grok.model_type == "realtime"
        and describe_prices(grok).pricing_status == "complete"
    )
    assert quote(grok, session_seconds=90, client_messages=5).total == Decimal("0.14")
    assert quote(grok, client_messages=2).total is None
    assert quote(grok, audio_input_seconds=90).total is None
    assert quote(live, session_seconds=60).total == Decimal("0.039")
    assert quote(live, session_seconds=60, client_messages=1).total is None
    assert quote(live, session_seconds=60, standby_seconds=2).total is None
    assert quote(speech, session_seconds=10).total is None


def test_realtime_charges_each_modality_and_cache_read_once() -> None:
    realtime, other = parse(
        PROVIDER,
        page(
            mapped(
                "openai/gpt-realtime-2.1",
                inputs=(
                    "text",
                    "image",
                    "audio",
                ),
                outputs=(
                    "text",
                    "audio",
                ),
                prompt="4e-6",
                completion="24e-6",
                image="5e-6",
                image_input_cache_read="0.5e-6",
                input_audio="32e-6",
                output_audio="64e-6",
                input_audio_cache_read="0.4e-6",
                input_cache_read="0.4e-6",
                features={"reasoning": True},
            ),
            mapped(
                "google-ai-studio/gemini-3.8-live",
                inputs=(
                    "text",
                    "audio",
                ),
                outputs=(
                    "text",
                    "audio",
                ),
                prompt="0.75e-6",
                completion="4.5e-6",
                input_audio="3e-6",
                output_audio="12e-6",
            ),
        ),
    )
    assert realtime.context == 1048576 and realtime.output_limit == 32768
    price = quote(
        realtime,
        input_tokens=1000,
        output_tokens=1000,
        cache_read_tokens=1000,
        image_input_tokens=1000,
        image_cached_tokens=1000,
        audio_input_tokens=1000,
        audio_cached_tokens=1000,
        audio_output_tokens=1000,
    )
    assert price.total == Decimal("0.1303") and len(price.lines) == 8
    assert quote(realtime, input_images=1).total is None
    assert quote(
        other, audio_input_tokens=1000, audio_output_tokens=1000
    ).total == Decimal("0.015")
    assert quote(other, audio_cached_tokens=1).total is None


def test_ocr_pages_and_image_tokens_never_use_text_completion_prices() -> None:
    ocr, image = parse(
        PROVIDER,
        page(
            mapped(
                "mistral/mistral-ocr-latest",
                inputs=(
                    "text",
                    "image",
                ),
                outputs=("ocr",),
                ocr_page="0.004",
                features={"context_length": 0},
            ),
            mapped(
                "openai/gpt-image-2",
                inputs=(
                    "text",
                    "image",
                ),
                outputs=("image",),
                prompt="5e-6",
                image="8e-6",
                image_output="30e-6",
                input_cache_read="1.25e-6",
                image_input_cache_read="2e-6",
                features={"deactivated_at": "2099-02-10T00:00:00.000Z"},
            ),
        ),
    )
    assert (
        ocr.model_type == "extraction"
        and ocr.context is None
        and ocr.outputs == ["text"]
    )
    assert quote(ocr, pages=12, requests=2).total == Decimal("0.096")
    assert quote(ocr, input_images=2).total is None
    assert image.model_type == "image" and image.prices is None
    assert quote(
        image,
        input_tokens=1000,
        image_input_tokens=1000,
        image_output_tokens=1000,
        cache_read_tokens=1000,
        image_cached_tokens=1000,
        at="2099-02-09T23:59:59Z",
    ).total == Decimal("0.04625")
    assert quote(image, images=1, at="2027-01-02T00:00Z").total is None
    assert quote(image, image_output_tokens=1, at="2099-02-10T00:00Z").total is None


@pytest.mark.parametrize(
    "entry",
    [
        mapped("a/voice", outputs=("audio",), input_character="0"),
        mapped("a/voice", outputs=("audio",), input_character="15e-6", prompt="1e-6"),
        mapped(
            "a/voice",
            outputs=("audio",),
            prompt="1e-6",
            completion="0.01",
            output_audio="0.02",
        ),
        mapped(
            "a/voice",
            outputs=("audio",),
            prompt="1e-6",
            completion="12e-6",
            features={"max_output": 0},
        ),
        mapped(
            "a/voice",
            outputs=("audio",),
            prompt="1e-6",
            completion="12e-6",
            features={"context_length": 0},
        ),
        mapped("a/voice", outputs=("audio",), completion="12e-6"),
        mapped("a/voice", outputs=("audio",), input_character="1e-6", surcharge="0.5"),
        mapped("a/ocr", outputs=("ocr",), ocr_page="0.004", completion="1"),
        mapped(
            "a/ocr",
            outputs=("ocr",),
            ocr_page="0.004",
            features={"service_tiers": [{"id": "priority", "multiplier": 2}]},
        ),
        mapped(
            "a/live",
            outputs=("text", "audio"),
            input_audio_hour="1",
            input_audio="0.03",
        ),
        mapped(
            "a/live",
            outputs=("text", "audio"),
            prompt="1",
            completion="1",
            input_audio="0.03",
        ),
        mapped(
            "a/live",
            inputs=(
                "text",
                "audio",
            ),
            outputs=(
                "text",
                "audio",
            ),
            input_audio="2",
            image_input_cache_read="0.1",
            prompt="1",
            output_audio="2",
            completion="1",
        ),
        mapped(
            "a/image",
            inputs=(
                "text",
                "image",
            ),
            outputs=("image",),
            image="1",
            image_output="2",
            prompt="3",
            completion="9",
        ),
    ],
)
def test_unverified_or_mixed_media_prices_fail_before_publication(entry: Row) -> None:
    with pytest.raises((TypeError, ValueError)):
        parse(PROVIDER, page(WHISPER, entry))


def test_unrelated_music_and_resolution_prices_do_not_look_like_speech_or_token_prices() -> (
    None
):
    (speech,) = parse(
        PROVIDER,
        page(
            WHISPER,
            mapped("a/track", outputs=("audio",), request="0.08"),
            mapped(
                "b/images",
                outputs=("image",),
                image="1",
                image_output="2",
                image_output_tokens_by_resolution={"1K": 1000},
            ),
        ),
    )
    assert speech.model_type == "transcription"


def test_invalid_gateway_modalities_cannot_change_the_rate_unit() -> None:
    row = mapped("a/voice", outputs=("audio",), input_character="0.01")
    row["architecture"] = {"input_modalities": "text", "output_modalities": ["audio"]}
    with pytest.raises(TypeError, match="modalities"):
        parse(PROVIDER, page(row))
