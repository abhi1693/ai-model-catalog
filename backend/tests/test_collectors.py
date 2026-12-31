import json
from decimal import Decimal

import pytest

from catalog.sources.cerebras import feed as cerebras
from catalog.sources.models_dev.stable import Cost, Model, Provider, parse as models_dev
from catalog.sources.registry import DEFAULT_SOURCES


def test_direct_price_units_and_false_vs_unknown() -> None:
    data = {
        "data": [
            {
                "id": "inkling-2-small",
                "name": "Inkling 2 Small",
                "preview": True,
                "deprecated": False,
                "pricing": {"prompt": "0.00000019", "completion": "0.0000015"},
                "architecture": {"modality": "text+vision"},
                "capabilities": {"tools": True, "vision": True, "streaming": False},
                "supported_parameters": {"seed": True, "repetition_penalty": False},
                "limits": {
                    "max_context_length": 262144,
                    "max_completion_tokens": 40960,
                },
            }
        ]
    }
    models = cerebras.parse(json.dumps(data).encode())
    assert len(models) == 1
    model = models[0]
    assert model.provider == "cerebras" and model.upstream_id == "inkling-2-small"
    assert model.prices is not None
    assert model.prices.input == Decimal("0.19")
    assert model.prices.output == Decimal("1.50")
    assert model.status == "preview"
    assert model.inputs == ["text", "image"]
    assert model.context == 262144 and model.output_limit == 40960
    assert model.capabilities == {"tools": True, "vision": True, "streaming": False}
    assert model.parameters == {"seed": True, "repetition_penalty": False}


@pytest.mark.parametrize("rate", ["NaN", "-1", True, "Infinity"])
def test_invalid_rates_reject_snapshot(rate: str | bool) -> None:
    with pytest.raises(ValueError):
        cerebras.parse(
            json.dumps(
                {
                    "data": [
                        {
                            "id": "bad",
                            "name": "Bad",
                            "pricing": {"prompt": rate, "completion": "1"},
                        }
                    ]
                }
            ).encode()
        )


def test_deprecated_and_missing_prices() -> None:
    records = models_dev(
        {
            "openai": Provider(
                name="OpenAI",
                models={
                    "alpha": Model(
                        id="alpha",
                        name="Alpha",
                        status="deprecated",
                        temperature=False,
                        limit={"context": 0},
                    ),
                    "beta": Model(
                        id="beta",
                        name="Beta",
                        tool_call=True,
                        modalities={"input": ["text"], "output": ["text"]},
                        cost={"input": 0, "output": 2},
                    ),
                },
            )
        }
    )
    assert len(records) == 2
    old, new = records
    assert old.status == "deprecated" and old.prices is None and old.context is None
    assert old.parameters == {"temperature": False}
    assert new.status == "active"
    assert new.capabilities["tools"]
    assert new.prices is not None
    assert new.prices.input == Decimal(0) and new.prices.output == Decimal(2)


def test_gateway_aliases_and_thresholds_are_exact() -> None:
    cost: Cost = {
        "input": 3,
        "output": 7,
        "tiers": [
            {"tier": {"type": "context", "size": 272000}, "input": 4, "output": 9}
        ],
    }
    models: dict[str, Provider] = {
        key: Provider(
            name=key,
            models={
                "test": Model(
                    id="test",
                    name="Example",
                    cost=cost,
                    modalities={"output": ["text"]},
                )
            },
        )
        for key in ("google", "togetherai", "fireworks-ai")
    }
    result = models_dev(models)
    assert [m.provider for m in result] == ["gemini", "together", "fireworks"]
    prices = result[0].prices
    assert prices is not None
    assert prices.tiers[0].above_tokens == 272000
    assert prices.tiers[0].output == Decimal(9)
    del cost["tiers"][0]["output"]
    assert models_dev(models)[0].prices is None


def test_mismatched_identity_is_rejected() -> None:
    with pytest.raises(ValueError):
        models_dev(
            {
                "openai": Provider(
                    name="OpenAI",
                    models={"alpha": Model(id="beta", name="Beta")},
                )
            }
        )


def test_models_dev_includes_new_providers_but_direct_feeds_own_their_rows() -> None:
    dataset: dict[str, Provider] = {
        key: Provider(
            name=key,
            id=key,
            models={
                "same": Model(
                    id="same",
                    name="Same name",
                    cost={"input": i, "output": 2},
                    modalities={"output": ["text"]},
                )
            },
        )
        for i, key in enumerate(("new-provider", "openai", "cerebras", "openrouter"))
    }
    rows = models_dev(dataset, excluded=DEFAULT_SOURCES.provider_ids)
    assert len(rows) == 2
    assert {m.provider: m.prices.input for m in rows if m.prices is not None} == {
        "new-provider": 0,
        "openai": 1,
    }
    dataset["new-provider"]["id"] = "openai"
    with pytest.raises(ValueError, match="Provider ID mismatch"):
        models_dev(dataset)


@pytest.mark.parametrize("provider", ["../escape", "bad/name", "has space", ".."])
def test_provider_must_be_a_single_public_path_segment(provider: str) -> None:
    with pytest.raises(ValueError):
        models_dev(
            {provider: Provider(name="Example", models={"a": Model(id="a", name="A")})}
        )
