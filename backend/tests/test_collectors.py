from decimal import Decimal

import pytest

from catalog.sources.cerebras import parse as cerebras
from catalog.sources.models_dev.stable import parse as models_dev
from catalog.sources.registry import DEFAULT_SOURCES


def test_direct_price_units_and_false_vs_unknown():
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
    models = cerebras(data)
    assert len(models) == 1
    model = models[0]
    assert model.provider == "cerebras" and model.upstream_id == "inkling-2-small"
    assert model.prices.input == Decimal("0.19")
    assert model.prices.output == Decimal("1.50")
    assert model.status == "preview"
    assert model.inputs == ["text", "image"]
    assert model.context == 262144 and model.output_limit == 40960
    assert model.capabilities == {"tools": True, "vision": True, "streaming": False}
    assert model.parameters == {"seed": True, "repetition_penalty": False}


@pytest.mark.parametrize("rate", ["NaN", "-1", True, "Infinity"])
def test_invalid_rates_reject_snapshot(rate):
    with pytest.raises(ValueError):
        cerebras(
            {
                "data": [
                    {
                        "id": "bad",
                        "name": "Bad",
                        "pricing": {"prompt": rate, "completion": "1"},
                    }
                ]
            }
        )


def test_deprecated_and_missing_prices():
    records = models_dev(
        {
            "openai": {
                "name": "OpenAI",
                "models": {
                    "alpha": {
                        "id": "alpha",
                        "name": "Alpha",
                        "status": "deprecated",
                        "temperature": False,
                        "limit": {"context": 0},
                    },
                    "beta": {
                        "id": "beta",
                        "name": "Beta",
                        "tool_call": True,
                        "modalities": {"input": ["text"], "output": ["text"]},
                        "cost": {"input": 0, "output": 2},
                    },
                },
            }
        }
    )
    assert len(records) == 2
    old, new = records
    assert old.status == "deprecated" and old.prices is None and old.context is None
    assert old.parameters == {"temperature": False}
    assert new.capabilities["tools"]
    assert new.prices.input == 0 and new.prices.output == 2


def test_gateway_aliases_and_thresholds_are_exact():
    cost = {
        "input": 3,
        "output": 7,
        "tiers": [
            {"tier": {"type": "context", "size": 272000}, "input": 4, "output": 9}
        ],
    }
    models = {
        key: {
            "name": key,
            "models": {
                "test": {
                    "id": "test",
                    "name": "Example",
                    "cost": cost,
                    "modalities": {"output": ["text"]},
                }
            },
        }
        for key in ("google", "togetherai", "fireworks-ai")
    }
    result = models_dev(models)
    assert [m.provider for m in result] == ["gemini", "together", "fireworks"]
    assert result[0].prices.tiers[0].above_tokens == 272000
    assert result[0].prices.tiers[0].output == 9
    del cost["tiers"][0]["output"]
    assert models_dev(models)[0].prices is None


def test_mismatched_identity_is_rejected():
    with pytest.raises(ValueError):
        models_dev(
            {
                "openai": {
                    "name": "OpenAI",
                    "models": {"alpha": {"id": "beta", "name": "Beta"}},
                }
            }
        )


def test_models_dev_includes_new_providers_but_direct_feeds_own_their_rows():
    dataset = {
        key: {
            "name": key,
            "id": key,
            "models": {
                "same": {
                    "id": "same",
                    "name": "Same name",
                    "cost": {"input": i, "output": 2},
                    "modalities": {"output": ["text"]},
                }
            },
        }
        for i, key in enumerate(("new-provider", "openai", "cerebras", "openrouter"))
    }
    rows = models_dev(dataset, excluded=DEFAULT_SOURCES.provider_ids)
    assert {m.provider: m.prices.input for m in rows} == {
        "new-provider": 0,
        "openai": 1,
    }
    dataset["new-provider"]["id"] = "openai"
    with pytest.raises(ValueError, match="Provider ID mismatch"):
        models_dev(dataset)


@pytest.mark.parametrize("provider", ["../escape", "bad/name", "has space", ".."])
def test_provider_must_be_a_single_public_path_segment(provider):
    with pytest.raises(ValueError):
        models_dev(
            {provider: {"name": "Example", "models": {"a": {"id": "a", "name": "A"}}}}
        )
