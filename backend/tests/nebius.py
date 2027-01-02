"""Small public Token Factory catalog, with the same title for two distinct IDs."""

import json

from catalog.sources.references import Object


def card(key: str, prompt: float, output: float | None, cached: float | None) -> Object:
    prices = {
        "inputPer1M": prompt,
        "cachedInputPer1M": cached,
        "outputPer1M": output,
    }
    return {
        "id": key,
        "name": "Shared title",
        "endpointUrl": "https://tokenfactory.nebius.com/endpoints/public/" + key,
        "availability": {"public_endpoint": True, "dedicated_endpoint": True},
        "modality": "image2text" if output is not None else "embedding",
        "inputModalities": ["text", "image"] if output is not None else ["text"],
        "outputModalities": ["text"] if output is not None else ["embedding"],
        "capabilities": {"reasoning": output is not None},
        "isDeprecated": False,
        "dedicatedMinPricePerMinute": 99,
        "prices": prices,
        "flavors": [{"modelId": key, "name": "Base", "prices": prices.copy()}],
    }


FLASH = "deepseek-ai/DeepSeek-V4.1-Flash-1214"
FAST = FLASH + "-fast"
EMBED = "Qwen/Qwen3-Embedding-8B"


def catalog(*models: Object) -> str:
    props = {"tokenFactoryCatalog": {"models": models}}
    return (
        '<script type="application/json">{"models":[]}</script>'
        '<script id="__NEXT_DATA__" type="application/json">'
        + json.dumps({"props": {"pageProps": props}})
        + "</script>"
    )


PRICING = catalog(
    card(FLASH, 0.30, 1.20, 0.006),
    card(FAST, 0.60, 2.40, 0.012),
    card(EMBED, 0.01, None, None),
)
