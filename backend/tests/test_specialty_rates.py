"""A provider's text fields can represent other meters only for documented identities."""

from decimal import Decimal

import pytest

from catalog.schemas.catalog import Offering
from catalog.services.merge import enrich
from catalog.services.pricing_info import describe_prices
from catalog.sources import openrouter
from catalog.sources.documents import mistral
from catalog.sources.listings import listing
from tests.rate_fixtures import VOICE
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_tariff_boundaries import URL


def router(key: str, outputs: list[str], pricing: openrouter.Pricing) -> Offering:
    (row,) = openrouter.parse(
        {
            "data": [
                {
                    "id": key,
                    "name": key,
                    "architecture": {"output_modalities": outputs},
                    "pricing": pricing,
                }
            ]
        }
    )
    return describe_prices(row)


@pytest.mark.parametrize(
    "key",
    [
        "mistralai/voxtral-mini-transcribe-3-0:batch",
        "mistralai/voxtral-small-transcribe-3-1:batch",
        "stepfun/stepaudio-3-asr-max",
    ],
)
def test_transcription_input_is_metered_per_second(key: str) -> None:
    row = router(key, ["transcription"], {"prompt": "0.0000291667", "completion": "0"})
    assert row.pricing_status == "complete"
    assert quote(row, audio_input_seconds=60).total == Decimal("0.001750002")
    assert quote(row, input_tokens=60).total is None


def test_speech_meters_stay_independent_and_are_never_applied_to_unrelated_products() -> (
    None
):
    pricing = openrouter.Pricing(prompt="0.000014", completion="0")
    step = router("stepfun/stepaudio-3-tts", ["speech"], pricing)
    seed = router(
        "bytedance-seed/seed-audio-1-5",
        ["speech"],
        {"prompt": "0", "completion": "0.0025"},
    )
    assert quote(step, input_characters=1000).total == Decimal("0.014")
    assert quote(seed, audio_output_seconds=60).total == Decimal("0.15")
    assert not router("other/stepaudio-3-tts", ["speech"], pricing).has_rates
    assert not router(
        "stepfun/stepaudio-3-tts",
        ["speech"],
        {"prompt": "0.000014", "completion": "0.002"},
    ).has_rates


def test_gemini_batch_bills_image_tokens_not_image_count() -> None:
    price = openrouter.Pricing(
        prompt="0.00000075", completion="0.00000375", image_output="0.000015"
    )
    row = router("google/gemini-nano-banana-3:batch", ["image", "text"], price)
    assert row.model_type == "image" and row.pricing_status == "complete"
    assert quote(row, image_output_tokens=1000, input_tokens=1000).total == Decimal(
        "0.01575"
    )
    assert quote(row, images=1).total is None
    fixed = router("other/draw", ["image"], {"image_output": "0.07"})
    assert quote(fixed, images=1).total == Decimal("0.07")


def test_routed_pricing_is_distinct_from_a_missing_price_or_free_access() -> None:
    row = router(
        "openrouter/auto", ["text", "image"], {"prompt": "-1", "completion": "-1"}
    )
    assert not row.has_rates and row.pricing_status == "variable"
    result = quote(row, input_tokens=50)
    assert result.total is None and any("rout" in w for w in result.warnings)
    assert router("other/auto", ["text"], {}).pricing_status == "unknown"
    assert (
        router(
            "other/auto:free", ["text"], {"prompt": "0", "completion": "0"}
        ).pricing_status
        == "complete"
    )
    crash = describe_prices(mistral.hosted("mistral-crash-dynamics-0-1", "chat"))
    assert crash.model_type == "simulation" and not crash.missing_components


LYRIA = """## Lyria 4 {#lyria-4}
*[`lyria-4`](/docs/models/lyria-4)*
<table><tr><th>Feature</th><th>Free Tier</th><th>Paid Tier, per request in USD</th></tr>
<tr><th>Lyria 4 (Full Song)</th><th>Not available</th><th>$0.10 per song*</th></tr>
</table>
"""


def test_song_generation_uses_request_count_without_free_token_placeholders() -> None:
    (gemini,) = parse("gemini", LYRIA)
    routed = router(
        "google/lyria-4",
        ["text", "audio"],
        {"prompt": "0", "completion": "0", "request": "0.10"},
    )
    for model in (routed, describe_prices(gemini)):
        assert model.pricing_status == "complete" and model.priced_components == [
            "request"
        ]
        assert not model.prices and quote(model, requests=4).total == Decimal("0.40")
        assert quote(model, output_tokens=1).total is None
    assert not parse("gemini", LYRIA.replace("per request", "per hour"))
    assert not parse("gemini", LYRIA.replace("per song", "per second"))


TRANSLATE = """Prices per 1M tokens

### Grouped Pricing Table data
| Model | Use case | Audio input | Text input | Text output | Estimated cost |
| --- | --- | --- | --- | --- | --- |
| gpt-realtime-translate | Live translation | - | - | - | $0.034 / minute |
"""


def test_flat_voice_session_covers_both_directions_without_duplicate_audio_charges() -> (
    None
):
    from catalog.schemas.pricing import Rate

    (grok,) = parse("xai", VOICE)
    (translation,) = parse("openai", TRANSLATE)
    for item in (grok, translation):
        old = listing(
            item.provider,
            item.provider_name,
            URL,
            item.upstream_id,
            [
                Rate(
                    modality="audio",
                    direction="input",
                    unit="minute",
                    price=Decimal(1),
                    quantity=1,
                )
            ],
            kind="realtime",
        )
        result = describe_prices(enrich(item, old, pricing_only=True))
        assert result.pricing_status == "complete" and result.priced_components == [
            "session"
        ]
        assert quote(result, audio_input_seconds=60).total is None
    assert quote(grok, session_seconds=90, client_messages=2).total == Decimal("0.128")
    assert quote(translation, session_seconds=30).total == Decimal("0.017")


def test_no_directory_charge_leaks_onto_a_routed_listing() -> None:
    from catalog.schemas.pricing import Rate

    row = router("openrouter/auto", ["text", "image"], {"prompt": -1, "completion": -1})
    directory = listing(
        "openrouter",
        "OpenRouter",
        URL,
        row.upstream_id,
        [
            Rate(
                modality="image",
                direction="input",
                unit="image",
                quantity=1,
                price=Decimal("0.03"),
            )
        ],
    )
    result = describe_prices(enrich(row, directory, allow_directory_prices=False))
    assert not result.has_rates and result.pricing_status == "variable"
    assert quote(result, input_images=2).subtotal == 0


def test_no_session_price_inferred_from_unrelated_or_contradictory_voice_tables() -> (
    None
):
    assert not parse("xai", VOICE.replace("Voice Pricing", "Other Pricing"))
    with pytest.raises(ValueError, match="voice session"):
        parse("xai", VOICE.replace("4.80", "5.80"))
    assert not parse("gemini", LYRIA.split("<table>")[0])
