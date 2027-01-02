"""A provider's text fields can represent other meters only for documented identities."""

from dataclasses import replace
from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Offering
from catalog.schemas.pricing import RateOverride
from catalog.services.change_details import rate_changes
from catalog.services.change_rates import amounts
from catalog.services.history import state
from catalog.services.merge import enrich
from catalog.services.pricing_info import describe_prices
from catalog.sources import openrouter
from catalog.sources.documents import gemini, mistral
from catalog.sources.listings import listing
from catalog.sources.registry import SourceRegistry
from tests.rate_fixtures import GROK, LYRIA_SHARED
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_sources import read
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


def test_shared_lyria_table_prices_by_linked_model_instead_of_row_order() -> None:
    models = {m.upstream_id: describe_prices(m) for m in parse("gemini", LYRIA_SHARED)}
    totals = {"lyria-3-clip-preview": "0.12", "lyria-3-pro-preview": "0.24"}
    assert models.keys() == totals.keys()
    for key, total in totals.items():
        model = models[key]
        assert model.price_source == gemini.URL
        assert model.pricing_status == "complete" and model.priced_components == [
            "request"
        ]
        result = quote(model, requests=3)
        assert result.total == Decimal(total) and not result.warnings
        (charge,) = result.lines
        assert charge.source == gemini.URL and charge.unit == "song"
        assert charge.units == 3 and charge.component == "requests"
        assert amounts(model.tariff) == {
            ("Song generation", "per song"): f"${charge.price}"
        }


def test_billing_unit_change_keeps_the_price_on_both_sides() -> None:
    (model,) = parse("gemini", LYRIA)
    after = state(model)
    before = after.model_copy(deep=True)
    assert before.tariff
    before.tariff.rates[0].unit = "request"
    (detail,) = rate_changes(before, after, "price")
    assert detail.label == "Billing unit" and detail.unit is None
    assert detail.before == "$0.10 per request"
    assert detail.after == "$0.10 per song"
    before.tariff.rates[0].price = Decimal("0.15")
    removed, added = rate_changes(before, after, "price")
    assert (removed.before, removed.after, removed.unit) == (
        "$0.15",
        None,
        "per request",
    )
    assert (added.before, added.after, added.unit) == (None, "$0.10", "per song")


def test_unit_change_preserves_the_required_condition_and_its_actual_rate() -> None:
    (model,) = parse("gemini", LYRIA)
    after = state(model)
    assert after.tariff
    rate = after.tariff.rates[0]
    rate.require_match = True
    rate.overrides = [
        RateOverride(when={"batch": {"equals": True}}, price=Decimal("0.05"))
    ]
    before = after.model_copy(deep=True)
    assert before.tariff
    before.tariff.rates[0].unit = "request"
    removed, added = rate_changes(before, after, "price")
    assert "Batch" in removed.label and "Batch" in added.label
    assert removed.before == added.after == "$0.05"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("/docs/models/lyria-3-clip-preview", "/docs/models/lyria-3-pro-preview"),
        ("$0.04 per song", "$0.04 per second"),
        ("Other feature", "Lyria 3 Clip Preview (30s)"),
        ("Lyria 3 Clip Preview (30s)", "Unpriced variant"),
    ],
)
def test_unverified_lyria_row_does_not_affect_the_other_model(
    old: str, new: str
) -> None:
    text = LYRIA_SHARED.replace(old, new).replace("$0.08", "$0.095")
    (pro,) = parse("gemini", text)
    assert pro.upstream_id == "lyria-3-pro-preview"
    assert quote(pro, requests=2).total == Decimal("0.19")


def test_gemini_reparses_the_shared_table_before_reusing_its_etag() -> None:
    old = SourceRegistry(providers=(replace(gemini.feed, revision=2),))
    current = SourceRegistry(providers=(gemini.feed,))
    headers = {"etag": '"pricing"'}
    read(old, {gemini.URL: httpx.Response(200, text=LYRIA, headers=headers)})
    updated = httpx.Response(200, text=LYRIA + LYRIA_SHARED, headers=headers)
    catalog = read(current, {gemini.URL: updated})
    assert "If-None-Match" not in updated.request.headers
    assert {m.upstream_id for m in catalog.models} == {
        "lyria-4",
        "lyria-3-clip-preview",
        "lyria-3-pro-preview",
    }
    same = httpx.Response(304)
    cached = read(current, {gemini.URL: same})
    assert same.request.headers["If-None-Match"] == '"pricing"'
    assert cached.models == catalog.models
    failed = read(current, {gemini.URL: httpx.Response(503)})
    assert failed.models == catalog.models and failed.sources[0].stale
    assert failed.sources[0].checked_at == cached.sources[0].checked_at


def test_song_generation_uses_request_count_without_free_token_placeholders() -> None:
    (direct,) = parse("gemini", LYRIA)
    routed = router(
        "google/lyria-4",
        ["text", "audio"],
        {"prompt": "0", "completion": "0", "request": "0.10"},
    )
    for model in (routed, describe_prices(direct)):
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

    _, _, grok, _ = parse("xai", GROK)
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
    with pytest.raises(ValueError, match="Incomplete Grok"):
        parse("xai", GROK.replace("Voice Pricing", "Other Pricing"))
    with pytest.raises(ValueError, match="voice session"):
        parse("xai", GROK.replace("4.80", "5.80"))
    assert not parse("gemini", LYRIA.split("<table>")[0])


OPENAI_TRANSCRIPTION = f"""{TRANSLATE}| gpt-transcribe | Transcription | - | - | - | $0.0045 / minute |
| gpt-live-transcribe | Live transcription | - | - | - | $0.017 / minute |
| gpt-realtime-whisper | Live transcription | - | - | - | $0.017 / minute |
| Whisper | Transcription | - | - | - | $0.006 / minute |
| another-model | Transcription | - | - | - | $0.50 / minute |
| gpt-4o-transcribe | Transcription | $6.00 | $2.50 | $10.00 | $0.006 / minute |
| partial | Transcription | - | $3.00 | - | $0.70 / minute |
"""


def test_openai_counts_only_verified_duration_billing_as_transcription() -> None:
    from catalog.sources.documents import openai

    models = {x.upstream_id: x for x in parse("openai", OPENAI_TRANSCRIPTION)}
    assert not {"another-model", "Whisper", "partial"}.intersection(models)
    for key, total in [
        ("gpt-transcribe", "0.00675"),
        ("gpt-live-transcribe", "0.0255"),
        ("gpt-realtime-whisper", "0.0255"),
        ("whisper-1", "0.009"),
    ]:
        item = describe_prices(models[key])
        assert item.model_type == "transcription"
        assert item.pricing_status == "complete" and not item.prices
        assert "audio" in item.inputs and "text" in item.outputs
        result = quote(item, audio_input_seconds=90)
        assert result.total == Decimal(total)
        assert result.lines[0].source == openai.URL
        assert quote(item, audio_input_tokens=1000).total is None
    token = models["gpt-4o-transcribe"]
    assert quote(token, audio_input_seconds=60).total is None
    assert quote(token, audio_input_tokens=1000, output_tokens=1000).total == Decimal(
        "0.016"
    )


@pytest.mark.parametrize(
    "replacement",
    [
        "$0.05 / hour",
        "-",
        "$-2 / minute",
        "USD 0.1",
    ],
)
def test_openai_preserves_a_verified_duration_on_invalid_units_or_amounts(
    replacement: str,
) -> None:
    from catalog.sources.documents import openai

    registry = SourceRegistry(providers=(openai.feed,))
    good = read(registry, {openai.URL: httpx.Response(200, text=OPENAI_TRANSCRIPTION)})
    wrong = OPENAI_TRANSCRIPTION.replace("$0.0045 / minute", replacement)
    stale = read(registry, {openai.URL: httpx.Response(200, text=wrong)})
    assert stale.sources[0].stale
    assert stale.sources[0].checked_at == good.sources[0].checked_at
    assert stale.models == good.models


def test_openai_duplicate_duration_and_token_rate_cannot_overwrite_each_other() -> None:
    for row in (
        "| gpt-transcribe | Transcription | - | - | - | $0.001 / minute |",
        "| gpt-transcribe | Transcription | $3 | $4 | $5 | $0.001 / minute |",
    ):
        with pytest.raises(ValueError, match="Duplicate OpenAI transcription"):
            parse("openai", OPENAI_TRANSCRIPTION + row + "\n")
