from decimal import Decimal

import pytest

from catalog.sources import openrouter


def listing(pricing, output="text"):
    return openrouter.parse(
        {
            "data": [
                {
                    "id": "org/model",
                    "name": "Example",
                    "architecture": {"output_modalities": [output]},
                    "pricing": pricing,
                }
            ]
        }
    )[0]


def test_router_retains_extended_cache_storage_and_search():
    item = listing(
        {
            "prompt": "0.000003",
            "completion": "0.000015",
            "input_cache_write": "0.00000375",
            "input_cache_write_1h": "0.000006",
            "input_cache_read": "0.0000003",
            "web_search": "0.01",
        }
    )
    rates = item.tariff.rates
    assert rates[0].cache.write == {"5m": Decimal("3.75"), "1h": 6}
    assert item.prices.cache_write is None
    assert item.prices.cache_read == Decimal("0.30")
    assert (rates[-1].unit, rates[-1].quantity, rates[-1].price) == ("search", 1000, 10)


def test_router_distinguishes_units_and_variable_rates():
    rerank = listing({"prompt": "0", "completion": "0", "request": "0.001"}, "rerank")
    assert rerank.prices is None
    assert rerank.tariff.rates[0].unit == "search_unit"
    assert rerank.tariff.rates[0].price == Decimal("0.001")
    image = listing({"prompt": "0", "completion": "0", "image_output": "0.04"}, "image")
    assert image.tariff.rates[0].price == Decimal("0.04")
    assert image.tariff.rates[0].unit == "image"
    assert listing({"prompt": "-1", "completion": "-1"}).tariff is None
    assert listing({"prompt": "0", "completion": "0"}, "video").tariff is None
    assert listing({"prompt": "0", "completion": "0"}).prices.input == 0


def test_router_overnight_and_context_overrides_are_preserved():
    time = listing(
        {
            "prompt": "0.000001",
            "completion": "0.000002",
            "overrides": [
                {
                    "utc_start": 1500,
                    "utc_end": 100,
                    "prompt": "0.0000005",
                    "completion": "0.000001",
                }
            ],
        }
    )
    assert time.prices.output == 2
    assert time.tariff.rates[0].overrides[0].when == {
        "any": [{"utc_hours": {"gte": "15:00"}}, {"utc_hours": {"lt": "01:00"}}]
    }
    tier = listing(
        {
            "prompt": "0.000001",
            "completion": "0.000002",
            "overrides": [
                {
                    "min_prompt_tokens": 200001,
                    "prompt": "0.000002",
                    "completion": "0.000003",
                }
            ],
        }
    )
    assert tier.prices.tiers[0].above_tokens == 200000
    assert tier.prices.tiers[0].output == 3
    assert not listing(
        {
            "prompt": "0.000001",
            "completion": "0.000002",
            "overrides": [{"min_prompt_tokens": 200001, "prompt": "0.000002"}],
        }
    ).prices
    with pytest.raises(ValueError):
        listing(
            {
                "prompt": "0.000001",
                "completion": "0.000002",
                "overrides": [
                    {
                        "utc_start": 1461,
                        "utc_end": 100,
                        "prompt": "0.000002",
                        "completion": "0.000002",
                    }
                ],
            }
        )


def test_non_text_placeholder_limits_are_unknown():
    item = openrouter.parse(
        {
            "data": [
                {
                    "id": "video",
                    "name": "Video",
                    "architecture": {"output_modalities": ["video"]},
                    "context_length": 0,
                    "top_provider": {"max_completion_tokens": 0},
                }
            ]
        }
    )[0]
    assert item.context is None and item.output_limit is None


def test_text_projection_respects_charge_quantity_and_full_cache_replacement():
    from catalog.schemas.pricing import Rate
    from catalog.services.tariffs import token_prices

    rates = [
        Rate.model_validate(r)
        for r in [
            {
                "modality": "text",
                "direction": "input",
                "quantity": 1000,
                "price": ".005",
                "cache": {"read": ".001", "write": ".00625"},
                "overrides": [
                    {
                        "when": {"context": {"gt": 10}},
                        "price": ".01",
                        "replace_cache": True,
                    }
                ],
            },
            {
                "modality": "text",
                "direction": "output",
                "quantity": 1000,
                "price": ".025",
                "reasoning": "0.01",
            },
        ]
    ]
    pair = token_prices(rates)
    assert pair.input == 5 and pair.output == 25 and pair.reasoning == 10
    assert pair.cache_read == 1 and pair.cache_write == Decimal("6.25")
    assert (
        pair.tiers[0].input == 10
        and pair.tiers[0].cache_read is None
        and pair.tiers[0].cache_write is None
    )


def test_basic_providers_and_directory_fallback_publish_a_single_complete_tariff():
    from catalog.sources.cerebras import parse
    from catalog.sources.models_dev import stable
    from tests.test_estimates import quote

    (direct,) = parse(
        {
            "data": [
                {
                    "id": "simple",
                    "name": "Simple",
                    "pricing": {"prompt": "0.0000001", "completion": "0.000001"},
                }
            ]
        }
    )
    assert len(direct.tariff.rates) == 2 and direct.tariff.currency == "USD"
    assert quote(direct, input_tokens=1000).total == Decimal("0.0001")
    (backup,) = stable.parse(
        {
            "other": {
                "name": "Other",
                "models": {
                    "item": {
                        "id": "item",
                        "name": "Item",
                        "modalities": {"input": ["text", "audio"], "output": ["text"]},
                        "cost": {"input": 2, "output": 5, "input_audio": 3},
                    }
                },
            }
        }
    )
    assert len(backup.tariff.rates) == 3 and backup.has_rates
    assert quote(backup, audio_input_tokens=2000).total == Decimal("0.006")


def test_stable_fallback_keeps_audio_in_the_tariff_and_obeys_context_boundaries():
    from catalog.sources.models_dev import stable
    from tests.test_estimates import quote

    cost = {"input": 2, "output": 5, "input_audio": 3, "output_audio": 4}
    card = {
        "other": {
            "name": "Other",
            "models": {
                "item": {
                    "id": "item",
                    "name": "Item",
                    "modalities": {"output": ["text", "audio"]},
                    "cost": {
                        **cost,
                        "tiers": [
                            {
                                **cost,
                                "input_audio": 6,
                                "output_audio": 7,
                                "tier": {"size": 100, "type": "context"},
                            }
                        ],
                    },
                }
            },
        }
    }
    (row,) = stable.parse(card)
    assert "input_audio" not in row.prices.model_dump(exclude_none=True)
    assert quote(row, audio_input_tokens=100, audio_output_tokens=100).total == Decimal(
        "0.0007"
    )
    assert quote(row, audio_input_tokens=101, audio_output_tokens=100).total == Decimal(
        "0.001306"
    )


def test_stable_fallback_rejects_duplicate_or_reversed_context_thresholds():
    from catalog.sources.models_dev import stable

    for sizes in [(123, 123), (200, 100), (0, 100)]:
        row = {"input": 1, "output": 3}
        cost = {
            **row,
            "tiers": [
                {**row, "tier": {"size": size, "type": "context"}} for size in sizes
            ],
        }
        item = {
            "id": "item",
            "name": "Item",
            "modalities": {"output": ["text"]},
            "cost": cost,
        }
        (listing,) = stable.parse(
            {"other": {"name": "Other", "models": {"item": item}}}
        )
        assert (
            listing.prices is None and listing.tariff is None and not listing.has_rates
        )
