"""OpenRouter prices can vary by request or provider. Keep unsupported tariffs unknown."""

from decimal import Decimal
from typing import Any

from ..schemas.catalog import Offering
from ..schemas.pricing import ContextRate, Prices
from .amounts import per_million
from .feeds import ProviderFeed, json_models

URL = "https://openrouter.ai/api/v1/models"


def router_prices(price: dict[str, Any]) -> Prices | None:
    if not all(k in price for k in ("prompt", "completion")):
        return None
    if price["prompt"] == "-1" or price["completion"] == "-1" or price.get("request"):
        return None
    fields = {
        "prompt": "input",
        "completion": "output",
        "input_cache_read": "cache_read",
        "input_cache_write": "cache_write",
        "internal_reasoning": "reasoning",
    }

    def amounts(row: dict[str, Any]) -> dict[str, Decimal]:
        return {
            dest: per_million(row[src]) for src, dest in fields.items() if src in row
        }

    base = amounts(price)
    tiers = []
    for override in price.get("overrides", []):
        if (
            "min_prompt_tokens" not in override
            or amounts(override).keys() != base.keys()
        ):
            return None
        tiers.append(
            ContextRate(
                above_tokens=override["min_prompt_tokens"] - 1, **amounts(override)
            )
        )
    return Prices(tiers=tiers, **base)


def parse(data: dict[str, Any]) -> list[Offering]:
    results = []
    for row in data["data"]:
        arch = row.get("architecture") or {}
        inputs = arch.get("input_modalities", [])
        outputs = arch.get("output_modalities", [])
        params = {k: True for k in row.get("supported_parameters") or []}
        caps = {
            k: True
            for k in (
                "tools",
                "structured_outputs",
                "reasoning",
                "parallel_tool_calls",
                "tool_choice",
            )
            if k in params
        }
        if inputs:
            caps["vision"] = "image" in inputs
        rates = router_prices(row.get("pricing", {})) if outputs == ["text"] else None
        retirement = row.get("expiration_date")
        results.append(
            Offering(
                provider="openrouter",
                provider_name="OpenRouter",
                upstream_id=row["id"],
                name=row["name"],
                inputs=inputs,
                outputs=outputs,
                capabilities=caps,
                parameters=params,
                context=row.get("context_length"),
                output_limit=(row.get("top_provider") or {}).get(
                    "max_completion_tokens"
                ),
                open_weights=row.get("is_open_weight"),
                reasoning_efforts=(row.get("reasoning") or {}).get("supported_efforts")
                or [],
                prices=rates,
                price_source=URL if rates else None,
                source=URL,
                status="deprecated" if retirement else "listed",
                retirement=retirement,
                notice_source=URL if retirement else None,
            )
        )
    return results


feed = ProviderFeed(
    provider="openrouter",
    name="OpenRouter",
    url=URL,
    text_model_type="chat",
    parse=json_models(parse),
    allow_directory_prices=False,
)
