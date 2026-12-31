"""Vercel AI Gateway pricing. A batch ID is a distinct listing."""

from decimal import Decimal
from typing import Literal, NotRequired, TypedDict

from ..schemas.catalog import Offering
from ..schemas.pricing import (
    CacheCost,
    Condition,
    Direction,
    Modality,
    Rate,
    RateOverride,
    Unit,
)
from .amounts import per_million
from .feeds import ModelList, ProviderFeed, json_models
from .listings import MILLION, decimal, listing

URL = "https://ai-gateway.vercel.sh/v1/models"
KINDS = {"language": "chat", "evaluation": "decision"}


type Amount = str | Decimal | int
type TokenKey = Literal["input", "output", "input_cache_read", "input_cache_write"]


class TokenBand(TypedDict):
    min: NotRequired[int]
    max: NotRequired[int]
    cost: Amount


class TokenPricing(TypedDict, total=False):
    input: Amount
    output: Amount
    input_cache_read: Amount
    input_cache_write: Amount
    input_tiers: list[TokenBand]
    output_tiers: list[TokenBand]
    input_cache_read_tiers: list[TokenBand]
    input_cache_write_tiers: list[TokenBand]


class RegionalPricing(TokenPricing, total=False):
    fast: TokenPricing
    service_tiers: dict[str, TokenPricing]


class VideoTier(TypedDict):
    resolution: str
    with_video_input: NotRequired[dict[str, Amount]]
    no_video_input: NotRequired[dict[str, Amount]]


class TranscriptionOption(TypedDict):
    option: str
    streaming: bool
    cost_per_second: Amount
    rate_kind: str


class Pricing(RegionalPricing, total=False):
    regional: dict[str, RegionalPricing]
    video_duration_pricing: list[dict[str, Amount | bool]]
    image_dimension_quality_pricing: list[dict[str, Amount | bool]]
    image: Amount
    video_token_pricing: dict[str, list[VideoTier]]
    transcription_option_pricing: list[TranscriptionOption]
    transcription_duration_cost_per_second: Amount
    web_search: Amount
    maps_search: Amount
    realtime_session_duration_cost_per_second: Amount
    realtime_client_message_cost: Amount
    speech_output_cost_per_second: Amount
    speech_input_character_cost: Amount
    audio_input_token_cost: Amount
    audio_output_token_cost: Amount
    request: Amount
    varies_by_provider: bool


class Model(TypedDict):
    id: str
    name: str
    type: str
    pricing: NotRequired[Pricing | None]
    modalities: NotRequired[dict[str, list[str]]]
    description: NotRequired[str | None]
    context_window: NotRequired[int | None]
    max_tokens: NotRequired[int | None]
    supported_parameters: NotRequired[list[str]]


def token_row(prices: TokenPricing, when: Condition, rates: list[Rate]) -> None:
    updates: dict[int, dict[str, Amount]] = {0: {}}
    columns: dict[TokenKey, list[TokenBand]] = {
        "input": prices.get("input_tiers", []),
        "output": prices.get("output_tiers", []),
        "input_cache_read": prices.get("input_cache_read_tiers", []),
        "input_cache_write": prices.get("input_cache_write_tiers", []),
    }
    for key, bands in columns.items():
        if key in prices:
            updates[0][key] = prices[key]
        boundary = 0
        for i, row in enumerate(bands):
            low = row.get("min", 0)
            if low != boundary and (i or key not in prices):
                raise ValueError("Non-contiguous price tiers")
            updates.setdefault(low, {})[key] = row["cost"]
            boundary = row.get("max", 0)
    for low, changes in sorted(updates.items()):
        match = when.copy()
        if low:
            match["context"] = {"gt": low - 1}
        for rate in rates:
            cache = None
            if rate.direction == "input":
                cache = CacheCost(
                    read=(
                        per_million(changes["input_cache_read"])
                        if "input_cache_read" in changes
                        else None
                    ),
                    write=(
                        per_million(changes["input_cache_write"])
                        if "input_cache_write" in changes
                        else None
                    ),
                )
            direction = rate.direction
            if direction not in changes and not (
                cache and (cache.read is not None or cache.write is not None)
            ):
                continue
            price = per_million(changes[direction]) if direction in changes else None
            if match:
                rate.overrides.append(
                    RateOverride(
                        when=match,
                        price=price,
                        cache=cache,
                        replace_cache=bool(when and not low),
                    )
                )
            elif price is not None:
                rate.price = price
                rate.cache = cache


def text_prices(p: Pricing) -> list[Rate]:
    if "input" not in p:
        return []
    rates = [
        Rate(
            modality="text",
            direction="input",
            quantity=MILLION,
            price=per_million(p["input"]),
        )
    ]
    if "output" in p:
        rates.append(
            Rate(
                modality="text",
                direction="output",
                quantity=MILLION,
                price=per_million(p["output"]),
            )
        )
    groups: list[tuple[str | None, RegionalPricing]] = [
        (None, p),
        *p.get("regional", {}).items(),
    ]
    for region, group in groups:
        where: Condition = {}
        if region:
            where["region"] = {"equals": region}
        token_row(group, where, rates)
        tiers = dict(group.get("service_tiers", {}))
        if group.get("fast"):
            tiers["fast"] = group["fast"]
        for tier, prices in tiers.items():
            token_row(prices, {**where, "service_tier": {"equals": tier}}, rates)
    return rates


def media(p: Pricing, *, video: bool) -> Rate | None:
    table = (
        p.get("video_duration_pricing", [])
        if video
        else p.get("image_dimension_quality_pricing", [])
    )
    base = None if video else p.get("image")
    changes: list[RateOverride] = []
    for row in table:
        when: Condition = {}
        for key, value in row.items():
            if key in ("cost", "cost_per_second"):
                continue
            if key == "duration_over_seconds":
                when["duration"] = {"gt": value}
            elif key == "max_pixels":
                when["megapixels"] = {"lte": decimal(value) / MILLION}
            elif key in {
                "resolution",
                "size",
                "mode",
                "operation",
                "quality",
                "audio",
                "voice_control",
                "style",
            }:
                name = {
                    "size": "resolution",
                    "audio": "generate_audio",
                    "operation": "mode",
                }.get(key, key)
                when[name] = {"equals": value}
            else:
                return None
        price = decimal(row["cost_per_second" if video else "cost"])
        if when:
            changes.append(RateOverride(when=when, price=price))
        else:
            base = price
    if base is None and not changes:
        return None
    if changes and all("megapixels" in r.when for r in changes):
        changes.reverse()
    return Rate(
        modality="video" if video else "image",
        direction="output",
        unit="second" if video else "image",
        quantity=1,
        price=(
            decimal(base)
            if base is not None
            else min(r.price for r in changes if isinstance(r.price, Decimal))
        ),
        overrides=changes,
        require_match=base is None,
    )


def video_tokens(table: dict[str, list[VideoTier]]) -> Rate:
    changes = []
    for tier in table["tiers"]:
        key: Literal["no_video_input", "with_video_input"]
        for key, included in (("no_video_input", False), ("with_video_input", True)):
            if key not in tier:
                continue
            changes.append(
                RateOverride(
                    when={
                        "resolution": {"equals": tier["resolution"]},
                        "input_video": {"equals": included},
                    },
                    price=decimal(tier[key]["cost_per_million_tokens"]),
                )
            )
    return Rate(
        modality="video",
        direction="request",
        quantity=MILLION,
        price=min(r.price for r in changes if r.price is not None),
        overrides=changes,
        require_match=True,
    )


def transcription(p: Pricing) -> Rate:
    changes = []
    for item in p.get("transcription_option_pricing", []):
        option = item["option"]
        if option not in {
            "multilingual",
            "diarize",
            "keyterm",
            "redact",
            "detect_entities",
        }:
            raise ValueError("Unknown transcription option")
        when: Condition = {
            option: {"equals": True},
            "streaming": {"equals": item["streaming"]},
        }
        price = decimal(item["cost_per_second"])
        if item["rate_kind"] == "base_rate":
            changes.append(RateOverride(when=when, price=price))
        elif item["rate_kind"] == "add_on":
            changes.append(RateOverride(when=when, add=price))
        else:
            raise ValueError("Unknown transcription rate type")
    return Rate(
        modality="audio",
        direction="input",
        unit="second",
        quantity=1,
        price=decimal(p["transcription_duration_cost_per_second"]),
        overrides=changes,
    )


type ChargeKey = Literal[
    "web_search",
    "maps_search",
    "realtime_session_duration_cost_per_second",
    "realtime_client_message_cost",
    "speech_output_cost_per_second",
    "speech_input_character_cost",
    "audio_input_token_cost",
    "audio_output_token_cost",
    "request",
]
CHARGES: dict[ChargeKey, tuple[Modality, Direction, Unit, int]] = {
    "web_search": ("web_search", "request", "search", 1000),
    "maps_search": ("maps_search", "request", "search", 1000),
    "realtime_session_duration_cost_per_second": ("session", "request", "second", 1),
    "realtime_client_message_cost": ("session", "request", "message", 1),
    "speech_output_cost_per_second": ("audio", "output", "second", 1),
    "speech_input_character_cost": ("text", "input", "character", MILLION),
    "audio_input_token_cost": ("audio", "input", "token", MILLION),
    "audio_output_token_cost": ("audio", "output", "token", MILLION),
    "request": ("request", "request", "request", 1),
}


def parse(data: ModelList[Model]) -> list[Offering]:
    models = []
    for item in data["data"]:
        p = item.get("pricing") or Pricing()
        kind = KINDS.get(item["type"], item["type"])
        rates = (
            text_prices(p)
            if kind in {"chat", "embedding", "decision", "extraction", "realtime"}
            else []
        )
        for video in (True, False):
            if r := media(p, video=video):
                rates.append(r)
        if p.get("video_token_pricing"):
            rates.append(video_tokens(p["video_token_pricing"]))
        if "transcription_duration_cost_per_second" in p:
            rates.append(transcription(p))
        for key, (modality, direction, unit, qty) in CHARGES.items():
            if key in p:
                amount = decimal(p[key]) * (MILLION if qty == MILLION else 1)
                rates.append(
                    Rate(
                        modality=modality,
                        direction=direction,
                        unit=unit,
                        quantity=qty,
                        price=amount,
                    )
                )
        modes = item.get("modalities") or {}
        notes = []
        if p.get("varies_by_provider"):
            notes.append("Prices vary by the selected gateway provider.")
        models.append(
            listing(
                "vercel",
                "Vercel AI Gateway",
                URL,
                item["id"],
                rates,
                name=item["name"],
                summary=(item.get("description") or "").strip()[:1000] or None,
                kind=kind,
                inputs=modes.get("input", []),
                outputs=modes.get("output", []),
                notes=notes,
                parameters={k: True for k in item.get("supported_parameters", [])},
                context=item.get("context_window") or None,
                output_limit=item.get("max_tokens") or None,
            )
        )
    return models


feed = ProviderFeed(
    provider="vercel", name="Vercel AI Gateway", url=URL, parse=json_models(parse)
)
