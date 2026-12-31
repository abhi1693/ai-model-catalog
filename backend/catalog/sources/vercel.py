"""Vercel AI Gateway pricing. A batch ID is a distinct listing."""

from typing import Any

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Condition, Rate, RateOverride
from .amounts import per_million
from .feeds import ProviderFeed, json_models
from .listings import MILLION, decimal, listing

URL = "https://ai-gateway.vercel.sh/v1/models"
KINDS = {"language": "chat", "evaluation": "decision"}
TOKEN_KEYS = ("input", "output", "input_cache_read", "input_cache_write")


def token_row(prices: dict[str, Any], when: Condition, rates: list[Rate]) -> None:
    updates: dict[int, dict[str, Any]] = {0: {}}
    for key in TOKEN_KEYS:
        if key in prices:
            updates[0][key] = prices[key]
        boundary = 0
        for i, row in enumerate(prices.get(key + "_tiers", [])):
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
                    read=per_million(changes["input_cache_read"])
                    if "input_cache_read" in changes
                    else None,
                    write=per_million(changes["input_cache_write"])
                    if "input_cache_write" in changes
                    else None,
                )
            key = rate.direction
            if key not in changes and not (
                cache and (cache.read is not None or cache.write is not None)
            ):
                continue
            price = per_million(changes[key]) if key in changes else None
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


def text_prices(p: dict[str, Any]) -> list[Rate]:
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
    for region, group in [(None, p), *p.get("regional", {}).items()]:
        where: Condition = {"region": {"equals": region}} if region else {}
        token_row(group, where, rates)
        tiers = dict(group.get("service_tiers", {}))
        if group.get("fast"):
            tiers["fast"] = group["fast"]
        for tier, prices in tiers.items():
            token_row(prices, {**where, "service_tier": {"equals": tier}}, rates)
    return rates


def media(p: dict[str, Any], *, video: bool) -> Rate | None:
    table = p.get(
        "video_duration_pricing" if video else "image_dimension_quality_pricing", []
    )
    base = None if video else p.get("image")
    changes = []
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
        price=decimal(base)
        if base is not None
        else min(r.price for r in changes if r.price is not None),
        overrides=changes,
        require_match=base is None,
    )


def video_tokens(table: dict[str, Any]) -> Rate:
    changes = []
    for tier in table["tiers"]:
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


def transcription(p: dict[str, Any]) -> Rate:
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


def parse(data: dict[str, Any]) -> list[Offering]:
    models = []
    for item in data["data"]:
        p = item.get("pricing") or {}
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
        for key, modality, direction, unit, qty in (
            ("web_search", "web_search", "request", "search", 1000),
            ("maps_search", "maps_search", "request", "search", 1000),
            (
                "realtime_session_duration_cost_per_second",
                "session",
                "request",
                "second",
                1,
            ),
            ("realtime_client_message_cost", "session", "request", "message", 1),
            ("speech_output_cost_per_second", "audio", "output", "second", 1),
            ("speech_input_character_cost", "text", "input", "character", MILLION),
            ("audio_input_token_cost", "audio", "input", "token", MILLION),
            ("audio_output_token_cost", "audio", "output", "token", MILLION),
            ("request", "request", "request", "request", 1),
        ):
            if key in p:
                amount = decimal(p[key]) * (MILLION if qty == MILLION else 1)
                rates.append(
                    Rate.model_validate(
                        {
                            "modality": modality,
                            "direction": direction,
                            "unit": unit,
                            "quantity": qty,
                            "price": amount,
                        }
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
