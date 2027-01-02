"""Representative fields from NEAR AI Cloud's native public price list."""

from typing import TypedDict


class Model(TypedDict, total=False):
    modelId: str
    inputCostPerToken: dict[str, object]
    outputCostPerToken: dict[str, object]
    costPerImage: dict[str, object]
    cacheReadCostPerToken: dict[str, object]
    metadata: dict[str, object]
    textPricing: dict[str, object]
    upcomingPricing: dict[str, object]


class Page(TypedDict):
    models: list[Model]
    limit: int
    offset: int
    total: int


def nano(amount: int) -> dict[str, object]:
    return {"amount": amount, "scale": 9, "currency": "USD"}


def page() -> Page:
    return {
        "offset": 0,
        "total": 2,
        "limit": 1000,
        "models": [
            {
                "modelId": "openai/gpt-5.4",
                "inputCostPerToken": nano(2500),
                "outputCostPerToken": nano(15000),
                "cacheReadCostPerToken": nano(250),
                "costPerImage": nano(0),
                "metadata": {
                    "modelDisplayName": "GPT-5.4",
                    "contextLength": 1050000,
                    "architecture": {
                        "inputModalities": ["text", "image"],
                        "outputModalities": ["text"],
                    },
                    "aliases": ["gpt-5.4"],
                    "supportedFeatures": ["reasoning"],
                },
                "textPricing": {
                    "version": 1,
                    "currency": "USD",
                    "unit": "million_tokens",
                    "longContextThreshold": 272000,
                    "tiers": {
                        "default": {
                            "short": {
                                "uncachedInput": "2.50",
                                "cachedInput": "0.25",
                                "output": "15.00",
                            },
                            "long": {
                                "uncachedInput": "5.00",
                                "cachedInput": "0.50",
                                "output": "22.50",
                            },
                        },
                        "flex": {
                            "short": {
                                "uncachedInput": "1.25",
                                "cachedInput": "0.13",
                                "output": "7.50",
                            },
                            "long": {
                                "uncachedInput": "2.50",
                                "cachedInput": "0.25",
                                "output": "11.25",
                            },
                        },
                        "priority": {
                            "short": {
                                "uncachedInput": "5.00",
                                "cachedInput": "0.50",
                                "output": "30.00",
                            },
                        },
                    },
                },
            },
            {
                "modelId": "typesafe/jev-1.13",
                "inputCostPerToken": nano(42),
                "outputCostPerToken": nano(0),
                "cacheReadCostPerToken": nano(0),
                "costPerImage": nano(0),
                "metadata": {
                    "modelDisplayName": "Jev",
                    "contextLength": 32000,
                    "architecture": {
                        "inputModalities": ["text"],
                        "outputModalities": ["decisions"],
                    },
                },
            },
        ],
    }
