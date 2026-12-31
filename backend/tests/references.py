"""Small public price documents with synthetic provider IDs for offline tests."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

GENAI = "https://raw.githubusercontent.com/pydantic/genai-prices/main/prices/new_data/v3/data.json"
LLM = "https://www.llm-prices.com/current-v1.json"
PORTKEY = "https://configs.portkey.ai/pricing/"


def genai(
    models: Sequence[Mapping[str, object]], provider: str = "openai"
) -> dict[str, object]:
    return {
        "units": {
            "input_tokens": {
                "per": 1000000,
                "price_key": "input_mtok",
                "dimensions": {"family": "tokens", "direction": "input"},
            },
            "output_tokens": {
                "per": 1000000,
                "price_key": "output_mtok",
                "dimensions": {"family": "tokens", "direction": "output"},
            },
            "cache_read_tokens": {
                "per": 1000000,
                "price_key": "cache_read_mtok",
                "dimensions": {
                    "family": "tokens",
                    "direction": "input",
                    "token_type": "cache_read",
                },
            },
        },
        "providers": [{"id": provider, "models": models}],
    }


def portkey(model: str = "reference-only", currency: str = "USD") -> dict[str, object]:
    return {
        "default": {"pricing_config": {"currency": currency}},
        model: {
            "pricing_config": {
                "pay_as_you_go": {
                    "request_token": {"price": 0.000125},
                    "response_token": {"price": 0.0005},
                    "cache_read_input_token": {"price": 0.000025},
                },
                "batch_config": {"request_token": {"price": 0.000001}},
            }
        },
    }


def llm(model: str = "reference-only", day: str = "2025-02-01") -> dict[str, object]:
    return {
        "updated_at": day,
        "prices": [
            {
                "vendor": "openai",
                "id": model,
                "name": "Lab",
                "input": 1.25,
                "output": 6,
                "input_cached": 0.25,
            }
        ],
    }


def reference(url: str) -> dict[str, object] | None:
    if url == GENAI:
        return genai(
            [{"id": "reference-only", "prices": {"input_mtok": 1, "output_mtok": 2}}]
        )
    if url == LLM:
        return llm(day=datetime.now(UTC).date().isoformat())
    if url.startswith(PORTKEY):
        return portkey()
    return None
