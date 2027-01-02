"""Exercise incomplete, conflicting and conditional prices at provider boundaries."""

import json
from datetime import datetime
from decimal import Decimal

import pytest

from catalog.sources import aws, bedrock, litellm
from catalog.sources.deepinfra import VideoTable
from catalog.sources.models_dev.source import parse_labs
from catalog.sources.models_dev.stable import Cost, token_rates
from tests.bedrock import pricelist
from tests.test_estimates import quote
from tests.test_provider_pricing import di, parsed, vercel


def test_bedrock_checks_the_offer_tier_and_sku_before_combining_prices() -> None:
    data = pricelist()
    wrong_offer = pricelist()
    wrong_offer["offerCode"] = "AmazonS3"
    with pytest.raises(ValueError, match="Wrong AWS offer"):
        bedrock.parse("us-east-1", wrong_offer)
    product = data["products"]["SKU0"]
    attrs = product["attributes"]
    attrs["service_tier"] = "flex"
    with pytest.raises(ValueError, match="Mismatched AWS service tier"):
        bedrock.parse("us-east-1", data)
    attrs["service_tier"] = "standard"
    data["products"]["extra"] = aws.Product(sku="extra", attributes=attrs)
    with pytest.raises(ValueError, match="Duplicate AWS charge"):
        bedrock.parse("us-east-1", data)
    data["products"]["extra"]["attributes"] = {
        **attrs,
        "usagetype": attrs["usagetype"].replace("input-tokens", "output-images"),
    }
    (model,) = bedrock.parse("us-east-1", data)
    assert "extra" not in model.routes[0].skus.values()


def test_comparison_ignores_alias_conflicts_wrong_namespaces_and_gaps() -> None:
    price = {
        "litellm_provider": "openai",
        "mode": "chat",
        "input_cost_per_token": "0.000001",
        "output_cost_per_token": "0.000002",
    }
    incomplete: dict[str, str | None] = {**price, "output_cost_per_token": None}
    rows = {
        "chat": price,
        "openai/chat": {**price, "input_cost_per_token": "0.000009"},
        "anthropic/other": price,
        "openai/./invalid": price,
        "openai/incomplete": incomplete,
        "openai/valid": price,
    }
    (reference,) = litellm.parse(json.dumps(rows).encode())
    assert reference.upstream_id == "valid"
    assert reference.rates.input == Decimal(1)

    class ExtendedCost(Cost):
        additional_cost: int

    assert not token_rates(ExtendedCost(input=1, output=2, additional_cost=4))
    assert not token_rates({"input": 1, "output": 2, "context_over_200k": {"input": 2}})


def test_malformed_directories_are_rejected_before_matching_models() -> None:
    with pytest.raises(ValueError):
        litellm.parse(b'{"openai/chat": null}')
    with pytest.raises(ValueError):
        parse_labs(b'{"lab/missing-id": {"name": "Example"}}')
    with pytest.raises(ValueError, match="Lab ID mismatch"):
        parse_labs(b'{"lab/wrong": {"id": "lab/actual", "name": "Example"}}')


def test_deepinfra_declines_inconsistent_tier_descriptions() -> None:
    low = "$2 in $10 out $0.20 cached"
    high = "$4 in $20 out $0.40 cached"
    for line in (high, f"{low}, {high}", f"{low} <= 32K, {high} > 64K"):
        (row,) = parsed(
            "deepinfra", [di("model", full=line, rate_per_input_token_cached="0.1")]
        )
        assert row.tariff is None
        assert quote(row, input_tokens=1).total is None


def test_deepinfra_discount_expiry_matches_across_timestamp_formats() -> None:
    end = "2027-01-28T12:15:00+04:00"
    for stamp in (end, int(datetime.fromisoformat(end).timestamp())):
        (row,) = parsed(
            "deepinfra", [di("model", discount="0.25", discount_ends_at=stamp)]
        )
        assert quote(
            row, input_tokens=1000, at="2027-01-28T08:14:59Z"
        ).total == Decimal("0.0015")
        assert quote(
            row, input_tokens=1000, at="2027-01-28T08:15:00Z"
        ).total == Decimal("0.002")


def deepinfra(service: str, kind: str, **prices: object) -> dict[str, object]:
    return {"model_name": service, "type": service, "pricing": {"type": kind, **prices}}


def test_deepinfra_keeps_embedding_speech_and_video_units_independent() -> None:
    embed, speech, video, classifier = parsed(
        "deepinfra",
        [
            deepinfra(
                "embeddings",
                "input_tokens",
                cents_per_input_token="0.0002",
                cents_per_image_token="0.0005",
            ),
            deepinfra(
                "text-to-speech",
                "input_character_length",
                cents_per_input_chars="0.002",
            ),
            deepinfra("text-to-video", "output_length", cents_per_output_sec="12"),
            deepinfra(
                "zero-shot-image-classification",
                "image_units",
                cents_per_image_unit="4",
            ),
        ],
    )
    assert quote(embed, input_tokens=1000, image_input_tokens=500).total == Decimal(
        "0.0045"
    )
    assert quote(speech, input_characters=2000).total == Decimal("0.04")
    assert quote(video, video_seconds=2.5).total == Decimal("0.30")
    assert not classifier.tariff


def test_deepinfra_validates_video_columns_resolutions_and_currency() -> None:
    table: VideoTable = {
        "columns": ["resolution", "$ cost per second"],
        "rows": [["720p", "$0.5"]],
    }
    model = deepinfra("text-to-video", "output_length", table=table)
    (row,) = parsed("deepinfra", [model])
    assert not row.tariff
    model = deepinfra(
        "text-to-video",
        "output_length",
        table=table,
        full="$0.5 per second of output video at 720p",
    )
    table["rows"] *= 2
    with pytest.raises(ValueError, match="Malformed video rate table"):
        parsed("deepinfra", [model])
    table["rows"] = [["720p", "0.5"]]
    with pytest.raises(ValueError, match="Unknown video price"):
        parsed("deepinfra", [model])


def test_router_audio_cache_matches_weekdays_and_preserves_output_units() -> None:
    rates = {
        "prompt": "0.000001",
        "completion": "0.000002",
        "audio": "0.000010",
        "input_audio_cache": "0.000003",
    }
    (row,) = parsed(
        "openrouter",
        {
            "data": [
                {
                    "id": "org/model",
                    "name": "Audio",
                    "architecture": {"output_modalities": ["text"]},
                    "pricing": {
                        **rates,
                        "audio_output": "0.000012",
                        "overrides": [
                            {
                                **rates,
                                "utc_days": ["Thursday"],
                                "audio": "0.000005",
                                "input_audio_cache": "0.000001",
                            }
                        ],
                    },
                }
            ]
        },
    )
    usage = {
        "audio_input_tokens": 1000,
        "audio_cached_tokens": 1000,
        "audio_output_tokens": 1000,
    }
    assert quote(row, at="2027-01-28T10:00Z", **usage).total == Decimal("0.018")
    assert quote(row, at="2027-01-29T10:00Z", **usage).total == Decimal("0.025")


def test_vercel_prices_thresholds_and_rejects_unknown_media_qualifiers() -> None:
    text, video, image, unknown, restricted = parsed(
        "vercel",
        {
            "data": [
                vercel(
                    "chat",
                    "language",
                    {
                        "input": "0.000001",
                        "output": "0.000002",
                        "fast": {"input": "0.000003", "output": "0.000004"},
                    },
                ),
                vercel(
                    "clip",
                    "video",
                    {
                        "video_duration_pricing": [
                            {"cost_per_second": "1"},
                            {"duration_over_seconds": 3, "cost_per_second": "2"},
                        ]
                    },
                ),
                vercel(
                    "art",
                    "image",
                    {
                        "image_dimension_quality_pricing": [
                            {"max_pixels": 1000000, "cost": "0.1"},
                            {"max_pixels": 2000000, "cost": "0.2"},
                        ]
                    },
                ),
                vercel(
                    "unknown",
                    "image",
                    {
                        "image_dimension_quality_pricing": [
                            {"custom_variant": "x", "cost": "0.3"}
                        ]
                    },
                ),
                vercel(
                    "restricted",
                    "video",
                    {
                        "video_token_pricing": {
                            "tiers": [
                                {
                                    "resolution": "HD",
                                    "with_video_input": {
                                        "cost_per_million_tokens": "9"
                                    },
                                }
                            ]
                        }
                    },
                ),
            ]
        },
    )
    assert quote(text, service_tier="fast", input_tokens=1000).total == Decimal("0.003")
    assert quote(video, video_seconds=3).total == Decimal(3)
    assert quote(video, video_seconds=4).total == Decimal(8)
    assert quote(image, images=1, megapixels=1).total == Decimal("0.1")
    assert quote(image, images=1, megapixels=1.25).total == Decimal("0.2")
    assert not unknown.tariff
    assert (
        quote(restricted, resolution="HD", input_video=False, video_tokens=1000).total
        is None
    )


@pytest.mark.parametrize(
    "option,kind", [("new_feature", "base_rate"), ("keyterm", "unknown")]
)
def test_vercel_does_not_guess_transcription_surcharges(option: str, kind: str) -> None:
    model = vercel(
        "asr",
        "transcription",
        {
            "transcription_duration_cost_per_second": "0.01",
            "transcription_option_pricing": [
                {
                    "option": option,
                    "rate_kind": kind,
                    "streaming": True,
                    "cost_per_second": "0.02",
                }
            ],
        },
    )
    with pytest.raises(ValueError, match="Unknown transcription"):
        parsed("vercel", {"data": [model]})


def test_openrouter_rejects_unknown_dimensions_even_with_base_rates() -> None:
    rates = {"prompt": "0.000001", "completion": "0.000002"}
    row = {
        "id": "org/stream",
        "name": "Stream",
        "architecture": {"output_modalities": ["text"]},
        "pricing": {**rates, "overrides": [{**rates, "streaming": True}]},
    }
    (model,) = parsed("openrouter", {"data": [row]})
    assert model.tariff is None
    assert quote(model, input_tokens=1).total is None
