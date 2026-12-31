"""OpenRouter's public listing and billing units, including non-chat products."""

from datetime import date
from decimal import Decimal
from typing import Literal, NotRequired, TypedDict

from ..schemas.catalog import Offering, modalities
from ..schemas.pricing import CacheCost, Rate, RateOverride, Tariff
from ..schemas.snapshots import Notice
from ..services.tariffs import token_prices
from .amounts import per_million
from .feeds import ModelList, ProviderFeed, json_models

URL = "https://openrouter.ai/api/v1/models?output_modalities=all"
TYPES = {
    "text": "chat",
    "embedding": "embedding",
    "decision": "decision",
    "rerank": "reranking",
    "transcription": "transcription",
    "image": "image",
    "video": "video",
    "speech": "speech",
}


class Override(TypedDict, total=False):
    min_prompt_tokens: int
    utc_days: list[str]
    utc_start: int
    utc_end: int
    prompt: str | int
    completion: str | int
    internal_reasoning: str
    audio: str
    audio_output: str
    input_audio_cache: str
    input_cache_write: str
    input_cache_write_1h: str
    input_cache_read: str


class Pricing(Override, total=False):
    overrides: list[Override]
    image: str
    image_output: str
    image_token: str
    request: str
    web_search: str


class Model(TypedDict):
    id: str
    name: str
    description: NotRequired[str | None]
    architecture: NotRequired[dict[str, list[str]] | None]
    supported_parameters: NotRequired[list[str] | None]
    pricing: NotRequired[Pricing | None]
    expiration_date: NotRequired[str | None]
    context_length: NotRequired[int | None]
    top_provider: NotRequired[dict[str, int | None] | None]
    is_open_weight: NotRequired[bool | None]
    reasoning: NotRequired[dict[str, list[str]] | None]


def clock(value: int) -> str:
    hour, minute = divmod(value, 100)
    if not 0 <= hour < 24 or minute >= 60:
        raise ValueError("Invalid UTC boundary")
    return f"{hour:02d}:{minute:02d}"


def condition(row: Override) -> dict[str, object]:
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


def cache(row: Override) -> CacheCost | None:
    writes = {
        ttl: per_million(amount)
        for ttl, amount in (
            ("5m", row.get("input_cache_write")),
            ("1h", row.get("input_cache_write_1h")),
        )
        if amount is not None
    }
    read = per_million(row["input_cache_read"]) if "input_cache_read" in row else None
    return (
        CacheCost(read=read, write=writes or None)
        if writes or read is not None
        else None
    )


def text_rates(
    price: Pricing, outputs: list[str], overrides: list[Override]
) -> list[Rate]:
    """Only project a side when every tier confirms the corresponding amount."""

    def fixed(key: Literal["prompt", "completion"]) -> bool:
        return all(key in row and str(row[key]) != "-1" for row in (price, *overrides))

    rates: list[Rate] = []
    completion = bool({"text", "decision"}.intersection(outputs))
    if not completion and outputs != ["embedding"]:
        return rates
    if fixed("prompt"):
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
                        replace_cache=True,
                    )
                    for row in overrides
                ],
            )
        )
    if completion and fixed("completion"):
        rates.append(
            Rate(
                modality="text",
                direction="output",
                quantity=1_000_000,
                price=per_million(price["completion"]),
                reasoning=(
                    per_million(price["internal_reasoning"])
                    if "internal_reasoning" in price
                    else None
                ),
                overrides=[
                    RateOverride(
                        when=condition(row),
                        price=per_million(row["completion"]),
                        replace_reasoning=True,
                        reasoning=(
                            per_million(row["internal_reasoning"])
                            if "internal_reasoning" in row
                            else None
                        ),
                    )
                    for row in overrides
                ],
            )
        )
    return rates


# These public model pages document the units behind the otherwise ambiguous
# prompt/completion fields. A new model needs its own verified billing basis.
TRANSCRIPTION_SECONDS = {
    "stepfun/stepaudio-3-asr-max",
    *(
        f"mistralai/voxtral-{size}-transcribe-{version}:batch"
        for size in ("mini", "small")
        for version in ("3-0", "3-1")
    ),
}
IMAGE_TOKENS = {
    "google/gemini-3.1-flash-lite-image",
    "google/gemini-nano-banana-2.1",
    "google/gemini-nano-banana-3",
    "google/gemini-3.1-flash-image",
    "google/gemini-3-pro-image",
    "google/gemini-2.5-flash-image",
}
SONGS = {"google/lyria-3-clip-preview", "google/lyria-3-pro-preview", "google/lyria-4"}


def metered_audio(key: str, price: Pricing, outputs: list[str]) -> Rate | None:
    if outputs not in (["speech"], ["transcription"]) or set(price) != {
        "prompt",
        "completion",
    }:
        return None
    prompt = Decimal(str(price["prompt"]))
    completion = Decimal(str(price["completion"]))
    if (
        outputs == ["transcription"]
        and key in TRANSCRIPTION_SECONDS
        and prompt > 0
        and not completion
    ):
        return Rate(
            modality="audio", direction="input", unit="second", quantity=1, price=prompt
        )
    if outputs == ["speech"]:
        if key == "stepfun/stepaudio-3-tts" and prompt > 0 and not completion:
            return Rate(
                modality="text",
                direction="input",
                unit="character",
                quantity=1_000_000,
                price=per_million(prompt),
            )
        if key == "bytedance-seed/seed-audio-1-5" and completion > 0 and not prompt:
            return Rate(
                modality="audio",
                direction="output",
                unit="second",
                quantity=1,
                price=completion,
            )
    return None


def router_tariff(model_id: str, price: Pricing, outputs: list[str]) -> Tariff | None:
    overrides = price.get("overrides", [])
    if any(set(row) - Override.__annotations__.keys() for row in overrides):
        # An unknown selector could change which rate applies.
        return None
    if charge := metered_audio(model_id, price, outputs):
        return Tariff(rates=[charge])
    song = model_id in SONGS and "audio" in outputs and "request" in price
    rates = [] if song else text_rates(price, outputs, overrides)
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
    key: Literal["audio", "audio_output"]
    for key in ("audio", "audio_output"):
        if key in price:
            rates.append(
                Rate(
                    modality="audio",
                    direction="input" if key == "audio" else "output",
                    quantity=1_000_000,
                    price=per_million(price[key]),
                    cache=(
                        CacheCost(read=per_million(price["input_audio_cache"]))
                        if key == "audio" and "input_audio_cache" in price
                        else None
                    ),
                    overrides=[
                        RateOverride(
                            when=condition(row),
                            price=per_million(row[key]),
                            replace_cache=key == "audio",
                            cache=(
                                CacheCost(read=per_million(row["input_audio_cache"]))
                                if "input_audio_cache" in row
                                else None
                            ),
                        )
                        for row in overrides
                        if key in row
                    ],
                )
            )
    image_key: Literal["image", "image_output", "image_token"]
    for image_key in ("image", "image_output", "image_token"):
        if image_key in price:
            token_unit = image_key == "image_token" or (
                image_key == "image_output"
                and model_id.removesuffix(":batch") in IMAGE_TOKENS
            )
            rates.append(
                Rate(
                    modality="image",
                    direction="output" if image_key == "image_output" else "input",
                    unit="token" if token_unit else "image",
                    quantity=1_000_000 if token_unit else 1,
                    price=(
                        per_million(price[image_key])
                        if token_unit
                        else Decimal(price[image_key])
                    ),
                )
            )
    return Tariff(rates=rates) if rates else None


def parse(data: ModelList[Model]) -> list[Offering]:
    results = []
    for row in data["data"]:
        arch = row.get("architecture") or {}
        inputs = arch.get("input_modalities", [])
        outputs = modalities(arch.get("output_modalities", []))
        params = {k: True for k in row.get("supported_parameters") or []}
        caps: dict[str, bool] = {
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
        pricing = row.get("pricing") or Pricing()
        key = row["id"]
        tariff = router_tariff(key, pricing, outputs)
        kind = TYPES.get(outputs[0]) if len(outputs) == 1 else None
        if key.removesuffix(":batch") in IMAGE_TOKENS and "image" in outputs:
            kind = "image"
        elif key in SONGS and "audio" in outputs:
            kind = "audio"
        routed = (
            tariff is None
            and str(pricing.get("prompt")) == str(pricing.get("completion")) == "-1"
        )
        retirement = row.get("expiration_date")
        model = Offering(
            provider="openrouter",
            provider_name="OpenRouter",
            upstream_id=row["id"],
            name=row["name"],
            summary=(row.get("description") or "").strip()[:1000] or None,
            model_type=kind,
            pricing_status="variable" if routed else "unknown",
            inputs=inputs,
            outputs=outputs,
            capabilities=caps,
            parameters=params,
            context=row.get("context_length") or None,
            output_limit=(row.get("top_provider") or {}).get("max_completion_tokens")
            or None,
            open_weights=row.get("is_open_weight"),
            reasoning_efforts=(row.get("reasoning") or {}).get("supported_efforts")
            or [],
            tariff=tariff,
            prices=token_prices(tariff.rates) if tariff else None,
            price_source=URL if tariff else None,
            source=URL,
            status="deprecated" if retirement else "active",
            notice_source=URL if retirement else None,
        )
        if "expiration_date" in row:
            model.retirement = (
                date.fromisoformat(retirement) if retirement is not None else None
            )
        results.append(model)
    return results


def notices(_body: bytes, models: list[Offering]) -> dict[str, Notice | None]:
    # Only an explicit null on a re-listed model withdraws a previous date.
    return {
        item.upstream_id: (
            Notice(retirement=item.retirement) if item.retirement else None
        )
        for item in models
        if "retirement" in item.model_fields_set
    }


feed = ProviderFeed(
    provider="openrouter",
    name="OpenRouter",
    url=URL,
    text_model_type="chat",
    parse=json_models(parse),
    allow_directory_prices=False,
    notices=notices,
    revision=3,
)
