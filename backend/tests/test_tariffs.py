from decimal import Decimal

import pytest

from catalog.schemas.catalog import Offering
from catalog.sources import openrouter


def listing(pricing: openrouter.Pricing, output: str = "text") -> Offering:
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


def test_router_retains_extended_cache_storage_and_search() -> None:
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
    assert item.tariff is not None
    assert item.prices is not None
    rates = item.tariff.rates
    cache = rates[0].cache
    assert cache is not None
    assert cache.write == {"5m": Decimal("3.75"), "1h": Decimal(6)}
    assert item.prices.cache_write is None
    assert item.prices.cache_read == Decimal("0.30")
    assert (rates[-1].unit, rates[-1].quantity, rates[-1].price) == (
        "search",
        1000,
        Decimal(10),
    )


def test_router_distinguishes_units_and_variable_rates() -> None:
    rerank = listing({"prompt": "0", "completion": "0", "request": "0.001"}, "rerank")
    assert rerank.prices is None
    assert rerank.tariff is not None
    assert rerank.tariff.rates[0].unit == "search_unit"
    assert rerank.tariff.rates[0].price == Decimal("0.001")
    image = listing({"prompt": "0", "completion": "0", "image_output": "0.04"}, "image")
    assert image.tariff is not None
    assert image.tariff.rates[0].price == Decimal("0.04")
    assert image.tariff.rates[0].unit == "image"
    assert listing({"prompt": "-1", "completion": "-1"}).tariff is None
    assert listing({"prompt": "0", "completion": "0"}, "video").tariff is None
    free = listing({"prompt": "0", "completion": "0"})
    assert free.prices is not None and free.prices.input == Decimal(0)


def test_router_overnight_and_context_overrides_are_preserved() -> None:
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
    assert time.prices is not None
    assert time.tariff is not None
    assert time.prices.output == Decimal(2)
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
    assert tier.prices is not None
    assert tier.prices.tiers[0].above_tokens == 200000
    assert tier.prices.tiers[0].output == Decimal(3)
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


def test_non_text_placeholder_limits_are_unknown() -> None:
    limits: dict[str, int | None] = {"max_completion_tokens": 0}
    item = openrouter.parse(
        {
            "data": [
                openrouter.Model(
                    id="video",
                    name="Video",
                    architecture={"output_modalities": ["video"]},
                    context_length=0,
                    top_provider=limits,
                )
            ]
        }
    )[0]
    assert item.context is None and item.output_limit is None


def test_text_projection_respects_charge_quantity_and_full_cache_replacement() -> None:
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
    assert pair is not None
    assert (
        pair.input == Decimal(5)
        and pair.output == Decimal(25)
        and pair.reasoning == Decimal(10)
    )
    assert pair.cache_read == Decimal(1) and pair.cache_write == Decimal("6.25")
    assert (
        pair.tiers[0].input == Decimal(10)
        and pair.tiers[0].cache_read is None
        and pair.tiers[0].cache_write is None
    )


def test_basic_providers_and_fallback_publish_one_complete_tariff() -> None:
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
    assert direct.tariff is not None
    assert len(direct.tariff.rates) == 2 and direct.tariff.currency == "USD"
    assert quote(direct, input_tokens=1000).total == Decimal("0.0001")
    (backup,) = stable.parse(
        {
            "other": stable.Provider(
                name="Other",
                models={
                    "item": stable.Model(
                        id="item",
                        name="Item",
                        modalities={"input": ["text", "audio"], "output": ["text"]},
                        cost={"input": 2, "output": 5, "input_audio": 3},
                    )
                },
            )
        }
    )
    assert backup.tariff is not None
    assert len(backup.tariff.rates) == 3 and backup.has_rates
    assert quote(backup, audio_input_tokens=2000).total == Decimal("0.006")


def test_stable_audio_rates_respect_context_boundaries() -> None:
    from catalog.sources.models_dev import stable
    from tests.test_estimates import quote

    card: dict[str, stable.Provider] = {
        "other": stable.Provider(
            name="Other",
            models={
                "item": stable.Model(
                    id="item",
                    name="Item",
                    modalities={"output": ["text", "audio"]},
                    cost={
                        "input": 2,
                        "output": 5,
                        "input_audio": 3,
                        "output_audio": 4,
                        "tiers": [
                            {
                                "input": 2,
                                "output": 5,
                                "input_audio": 6,
                                "output_audio": 7,
                                "tier": {"size": 100, "type": "context"},
                            }
                        ],
                    },
                )
            },
        )
    }
    (row,) = stable.parse(card)
    assert row.prices is not None
    assert "input_audio" not in row.prices.model_dump(exclude_none=True)
    assert quote(row, audio_input_tokens=100, audio_output_tokens=100).total == Decimal(
        "0.0007"
    )
    assert quote(row, audio_input_tokens=101, audio_output_tokens=100).total == Decimal(
        "0.001306"
    )


def test_stable_fallback_rejects_duplicate_or_reversed_context_thresholds() -> None:
    from catalog.sources.models_dev import stable

    for sizes in [(123, 123), (200, 100), (0, 100)]:
        cost: stable.Cost = {
            "input": 1,
            "output": 3,
            "tiers": [
                {"input": 1, "output": 3, "tier": {"size": size, "type": "context"}}
                for size in sizes
            ],
        }
        item: stable.Model = {
            "id": "item",
            "name": "Item",
            "modalities": {"output": ["text"]},
            "cost": cost,
        }
        (entry,) = stable.parse({"other": {"name": "Other", "models": {"item": item}}})
        assert entry.prices is None and entry.tariff is None and not entry.has_rates


@pytest.mark.parametrize(
    ("prompt", "completion", "long_prompt", "long_completion", "small", "large"),
    [
        ("0.000002", "0.000012", "0.000004", "0.000018", "0.044", "0.836004"),
        ("0.000001", "0.000006", "0.000002", "0.000009", "0.022", "0.418002"),
    ],
)
def test_router_only_prices_verified_context_charges(
    prompt: str,
    completion: str,
    long_prompt: str,
    long_completion: str,
    small: str,
    large: str,
) -> None:
    from tests.test_estimates import quote

    model = listing(
        {
            "prompt": prompt,
            "completion": completion,
            "input_cache_read": "0.0000002",
            "input_cache_write": "0.000000375",
            "internal_reasoning": completion,
            "overrides": [
                {
                    "min_prompt_tokens": 200000,
                    "prompt": long_prompt,
                    "completion": long_completion,
                    "input_cache_read": "0.0000004",
                }
            ],
        }
    )
    assert quote(model, input_tokens=10000, output_tokens=2000).total == Decimal(small)
    assert quote(model, input_tokens=200001, output_tokens=2000).total == Decimal(large)
    assert model.prices and model.prices.reasoning == model.prices.output
    (tier,) = model.prices.tiers
    assert tier.above_tokens == 199999 and tier.reasoning is None
    assert tier.cache_read == Decimal("0.4")
    assert quote(model, cache_read_tokens=200000).total == Decimal("0.08")
    for usage in (
        {"reasoning_tokens": 1},
        {"cache_write_tokens": 1, "cache_ttl": "5m"},
    ):
        assert quote(model, context_tokens=199999, **usage).total is not None
        result = quote(model, context_tokens=200000, input_tokens=1, **usage)
        assert result.total is None and result.warnings and result.subtotal > 0


@pytest.mark.parametrize("output", ["decision", "decisions"])
def test_decision_models_charge_for_completion_tokens(output: str) -> None:
    from tests.test_estimates import quote

    model = listing({"prompt": "0.0000001", "completion": "0.000001"}, output)
    assert model.prices and model.prices.output == Decimal(1)
    assert quote(model, input_tokens=10000, output_tokens=1000).total == Decimal(
        "0.002"
    )


def test_incomplete_override_keeps_verified_charges_without_guessing_the_missing_side() -> (
    None
):
    from catalog.services.pricing_info import describe_prices
    from tests.test_estimates import quote

    row = describe_prices(
        listing(
            {
                "prompt": "0.000001",
                "completion": "0.000002",
                "overrides": [{"min_prompt_tokens": 200001, "prompt": "0.000003"}],
                "image": "0.04",
                "web_search": "0.01",
            }
        )
    )
    assert row.prices is None
    assert row.priced_components == ["image_input", "text_input", "web_search"]
    assert row.pricing_status == "partial" and row.missing_components == ["text_output"]
    assert quote(row, input_tokens=10, input_images=1).total == Decimal("0.04001")
    partial = quote(row, input_tokens=200001, output_tokens=1000)
    assert partial.total is None and partial.subtotal == Decimal("0.600003")
    assert partial.warnings


def test_non_token_charges_survive_missing_or_variable_token_amounts() -> None:
    from tests.test_estimates import quote

    rows: list[openrouter.Pricing] = [
        openrouter.Pricing(image_output="0.07"),
        openrouter.Pricing(prompt="-1", completion="-1", image_output="0.07"),
    ]
    for data in rows:
        row = listing(data, "image")
        assert row.prices is None
        assert quote(row, images=2).total == Decimal("0.14")
    assert quote(
        listing({"prompt": "0.000001"}, "embedding"), input_tokens=250
    ).total == Decimal("0.00025")


def test_new_openrouter_selectors_never_turn_into_unconditional_charges() -> None:
    raw = b'{"data":[{"id":"test","name":"test","architecture":{"output_modalities":["text"]},"pricing":{"prompt":"1","completion":"2","overrides":[{"unsupported_rule":"unknown","prompt":"0","completion":"0"}]}}]}'
    (row,) = openrouter.feed.parse(raw)
    assert row.prices is None and row.tariff is None


def test_one_variable_token_price_does_not_hide_the_other_side() -> None:
    from tests.test_estimates import quote

    output = listing({"prompt": "-1", "completion": "0.000002"})
    assert quote(output, output_tokens=1000).total == Decimal("0.002")
    assert quote(output, input_tokens=1).total is None
    incoming = listing({"prompt": "0.000001", "completion": -1})
    assert quote(incoming, input_tokens=1000).total == Decimal("0.001")
    assert quote(incoming, output_tokens=1).total is None
