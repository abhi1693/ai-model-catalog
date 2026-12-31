"""Independent base text prices only. LiteLLM does not establish availability.

Data copyright (c) 2023 Berri AI, MIT license:
https://github.com/BerriAI/litellm/blob/main/LICENSE
"""

import json
from decimal import Decimal

from pydantic import TypeAdapter

from ..schemas.pricing import Rates
from ..schemas.snapshots import ReferencePrice
from .amounts import per_million
from .feeds import ComparisonFeed

URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
# Explicit LiteLLM namespaces. Do not strip a hosting lab, version, region or tier.
PROVIDERS = {
    "openai": "openai",
    "anthropic": "anthropic",
    "deepseek": "deepseek",
    "gemini": "gemini",
    "groq": "groq",
    "together_ai": "together",
    "cerebras": "cerebras",
    "deepinfra": "deepinfra",
    "vercel_ai_gateway": "vercel",
    "openrouter": "openrouter",
    "mistral": "mistral",
    "xai": "xai",
    "fireworks_ai": "fireworks",
    "perplexity": "perplexity",
    "cohere": "cohere",
}
DIRECTORY = TypeAdapter(dict[str, dict[str, object]])


def parse(body: bytes) -> list[ReferencePrice]:
    models: dict[tuple[str, str], Rates] = {}
    ambiguous = set()
    rows = DIRECTORY.validate_python(json.loads(body, parse_float=Decimal))
    for key, data in rows.items():
        namespace = data.get("litellm_provider")
        if (
            not isinstance(namespace, str)
            or namespace not in PROVIDERS
            or data.get("mode") not in ("chat", "completion")
        ):
            continue
        if key.startswith(namespace + "/"):
            model_id = key.removeprefix(namespace + "/")
        elif "/" not in key and namespace in {
            "anthropic",
            "openai",
            "deepseek",
            "gemini",
            "cohere",
        }:
            model_id = key
        else:
            continue
        if (
            not model_id
            or model_id.strip() != model_id
            or any(p in {"", ".", ".."} for p in model_id.split("/"))
        ):
            continue
        if any(data.get(f"{k}_cost_per_token") is None for k in ("input", "output")):
            continue
        rates = Rates(
            input=per_million(data["input_cost_per_token"]),
            output=per_million(data["output_cost_per_token"]),
            cache_read=(
                per_million(data["cache_read_input_token_cost"])
                if data.get("cache_read_input_token_cost") is not None
                else None
            ),
        )
        identity = (PROVIDERS[namespace], model_id)
        if models.setdefault(identity, rates) != rates:
            ambiguous.add(identity)
    return [
        ReferencePrice(provider=provider, upstream_id=key, rates=rates)
        for (provider, key), rates in models.items()
        if (provider, key) not in ambiguous
    ]


feed = ComparisonFeed("LiteLLM", URL, parse)
