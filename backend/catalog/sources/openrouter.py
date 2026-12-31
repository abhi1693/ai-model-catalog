"""OpenRouter's public listing and billing units, including non-chat products."""

from decimal import Decimal
from typing import Any

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Rate, RateOverride, Tariff
from ..services.tariffs import token_prices
from .amounts import per_million
from .feeds import ProviderFeed, json_models

URL = "https://openrouter.ai/api/v1/models?output_modalities=all"
TYPES = {
    "text": "chat",
    "embeddings": "embedding",
    "decisions": "decision",
    "rerank": "reranking",
    "transcription": "transcription",
    "image": "image",
    "video": "video",
    "speech": "speech",
}


def clock(value: int) -> str:
    hour, minute = divmod(value, 100)
    if not 0 <= hour < 24 or minute >= 60:
        raise ValueError("Invalid UTC boundary")
    return f"{hour:02d}:{minute:02d}"


def condition(row: dict[str, Any]) -> dict[str, object]:
    when: dict[str, object] = {}
    if "min_prompt_tokens" in row:
        when["context"] = {"gt": row["min_prompt_tokens"] - 1}
    if "utc_days" in row:
        when["utc_days"] = {"in": [day[:3].lower() for day in row["utc_days"]]}
    if "utc_start" in row or "utc_end" in row:
        start, end = clock(row["utc_start"]), clock(row["utc_end"])
        when["all" if start < end else "any"] = [
            {"utc_hours": {"gte": start}},
            {"utc_hours": {"lt": end}},
        ]
    return when


def cache(row: dict[str, Any]) -> CacheCost | None:
    writes = {
        ttl: per_million(row[key])
        for ttl, key in [("5m", "input_cache_write"), ("1h", "input_cache_write_1h")]
        if key in row
    }
    read = per_million(row["input_cache_read"]) if "input_cache_read" in row else None
    return (
        CacheCost(read=read, write=writes or None)
        if writes or read is not None
        else None
    )


def router_tariff(price: dict[str, Any], outputs: list[str]) -> Tariff | None:
    if not all(k in price and str(price[k]) != "-1" for k in ("prompt", "completion")):
        return None
    rates: list[Rate] = []
    overrides = price.get("overrides", [])
    text_fields = {
        "prompt",
        "completion",
        "input_cache_read",
        "input_cache_write",
        "input_cache_write_1h",
        "internal_reasoning",
    }
    for row in overrides:
        if row.keys() & text_fields != price.keys() & text_fields:
            return None
        if (
            row.keys()
            - text_fields
            - {
                "min_prompt_tokens",
                "utc_start",
                "utc_end",
                "utc_days",
                "audio",
                "input_audio_cache",
            }
        ):
            return None
    if "text" in outputs or outputs in (["embeddings"], ["decisions"]):
        rates.append(
            Rate(
                modality="text",
                direction="input",
                quantity=1_000_000,
                price=per_million(price["prompt"]),
                cache=cache(price),
                overrides=[
                    RateOverride(
                        when=condition(row),
                        price=per_million(row["prompt"]),
                        cache=cache(row),
                    )
                    for row in overrides
                ],
            )
        )
        if "text" in outputs:
            rates.append(
                Rate(
                    modality="text",
                    direction="output",
                    quantity=1_000_000,
                    price=per_million(price["completion"]),
                    reasoning=per_million(price["internal_reasoning"])
                    if "internal_reasoning" in price
                    else None,
                    overrides=[
                        RateOverride(
                            when=condition(row),
                            price=per_million(row["completion"]),
                            reasoning=per_million(row["internal_reasoning"])
                            if "internal_reasoning" in row
                            else None,
                        )
                        for row in overrides
                    ],
                )
            )
    if "request" in price:
        rerank = outputs == ["rerank"]
        rates.append(
            Rate(
                modality="rerank" if rerank else "request",
                direction="request",
                unit="search_unit" if rerank else "request",
                quantity=1,
                price=Decimal(price["request"]),
            )
        )
    if "web_search" in price:
        rates.append(
            Rate(
                modality="web_search",
                direction="request",
                unit="search",
                quantity=1000,
                price=Decimal(price["web_search"]) * 1000,
            )
        )
    for key in ("audio", "audio_output"):
        if key in price:
            rates.append(
                Rate(
                    modality="audio",
                    direction="input" if key == "audio" else "output",
                    quantity=1_000_000,
                    price=per_million(price[key]),
                    cache=CacheCost(read=per_million(price["input_audio_cache"]))
                    if key == "audio" and "input_audio_cache" in price
                    else None,
                    overrides=[
                        RateOverride(
                            when=condition(row),
                            price=per_million(row[key]),
                            cache=CacheCost(read=per_million(row["input_audio_cache"]))
                            if "input_audio_cache" in row
                            else None,
                        )
                        for row in overrides
                        if key in row
                    ],
                )
            )
    for key in ("image", "image_output", "image_token"):
        if key in price:
            rates.append(
                Rate(
                    modality="image",
                    direction="output" if key == "image_output" else "input",
                    unit="token" if key == "image_token" else "image",
                    quantity=1_000_000 if key == "image_token" else 1,
                    price=per_million(price[key])
                    if key == "image_token"
                    else Decimal(price[key]),
                )
            )
    return Tariff(rates=rates) if rates else None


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
        tariff = router_tariff(row.get("pricing") or {}, outputs)
        retirement = row.get("expiration_date")
        results.append(
            Offering(
                provider="openrouter",
                provider_name="OpenRouter",
                upstream_id=row["id"],
                name=row["name"],
                summary=(row.get("description") or "").strip()[:1000] or None,
                model_type=TYPES.get(outputs[0]) if len(outputs) == 1 else None,
                inputs=inputs,
                outputs=outputs,
                capabilities=caps,
                parameters=params,
                context=row.get("context_length") or None,
                output_limit=(row.get("top_provider") or {}).get(
                    "max_completion_tokens"
                )
                or None,
                open_weights=row.get("is_open_weight"),
                reasoning_efforts=(row.get("reasoning") or {}).get("supported_efforts")
                or [],
                tariff=tariff,
                prices=token_prices(tariff.rates) if tariff else None,
                price_source=URL if tariff else None,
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
