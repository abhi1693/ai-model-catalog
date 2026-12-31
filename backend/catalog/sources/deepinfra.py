"""DeepInfra quotes cents per unit and relative cache/tier factors."""

import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import NotRequired, Required, TypedDict

from ..schemas.catalog import Offering
from ..schemas.pricing import (
    CacheCost,
    CacheRates,
    Direction,
    Multiplier,
    Rate,
    RateOverride,
)
from ..schemas.snapshots import Notice
from .feeds import ProviderFeed, json_models
from .listings import MILLION, decimal, listing, tokens

URL = "https://api.deepinfra.com/models/list"
KINDS = {
    "text-generation": "chat",
    "automatic-speech-recognition": "transcription",
    "embeddings": "embedding",
    "reranker": "reranking",
    "text-to-image": "image",
    "text-to-video": "video",
    "text-to-speech": "speech",
    "text-to-music": "audio",
    "zero-shot-image-classification": "decision",
}
TIER = re.compile(r"\$([\d.]+) in \$([\d.]+) out \$([\d.]+) cached(?: (<=|>) (\d+)K)?")


type Amount = int | Decimal | str


class VideoTable(TypedDict):
    columns: list[str]
    rows: list[list[str]]


class Pricing(TypedDict, total=False):
    type: Required[str]
    default_width: int
    default_height: int
    default_iterations: int
    usage_from_cost: bool
    short: str
    full: str
    table: VideoTable
    discount: Amount | None
    discount_ends_at: str | int | None
    explicit_cache_granularity_tokens: int | None
    rate_per_input_token_cached: Amount
    rate_per_input_token_cache_write: Amount
    rate_per_explicit_cache_write_token: dict[str, Amount]
    rate_per_service_tier_priority: Amount
    rate_per_service_tier_flex: Amount
    cents_per_input_token: Amount
    cents_per_output_token: Amount
    cents_per_image_unit: Amount
    cents_per_image_token: Amount
    cents_per_input_chars: Amount
    cents_per_input_sec: Amount
    cents_per_output_sec: Amount


class Model(TypedDict):
    model_name: str
    type: str
    pricing: Pricing
    tags: NotRequired[list[str]]
    private: NotRequired[bool]
    deprecated: NotRequired[int | None]
    replaced_by: NotRequired[str | None]
    max_tokens: NotRequired[int | None]
    description: NotRequired[str | None]


def tiered(rates: list[Rate], text: str, factor: Decimal) -> bool:
    boundary = 0
    for index, part in enumerate(text.split(", ")):
        match = TIER.fullmatch(part)
        if not match:
            return False
        incoming, outgoing, read, op, limit = match.groups()
        amounts = [decimal(x) * factor for x in (incoming, outgoing, read)]
        if index == 0:
            cache = rates[0].cache
            if (
                [r.price for r in rates] != amounts[:2]
                or cache is None
                or amounts[2] != cache.read
            ):
                return False
        else:
            if not boundary:
                return False
            for i, rate in enumerate(rates):
                rate.overrides.append(
                    RateOverride(
                        when={"context": {"gt": boundary}},
                        price=amounts[i],
                        cache=None if i else CacheCost(read=amounts[2]),
                    )
                )
        if op == "<=" and int(limit) * 1000 > boundary:
            boundary = int(limit) * 1000
        elif not op or op == ">" and int(limit) * 1000 == boundary:
            boundary = 0
        else:
            return False
    return boundary == 0


def video_directions(charges: list[str], description: str) -> list[Direction]:
    if charges == ["$ per generated second", "$ per input video second"]:
        return ["output", "input"]
    if charges == ["$ cost per second"] and "second of input video" in description:
        return ["input"]
    if charges == ["$ cost per second"] and (
        "second of output video" in description or "second for" in description
    ):
        return ["output"]
    return []


def video_rates(p: Pricing, factor: Decimal) -> list[Rate]:
    """An output resolution may determine the cost of an input second."""
    table = p["table"]
    header, *charges = table["columns"]
    description = p.get("full") or ""
    selector = (
        "input_resolution"
        if header in {"input short side", "input resolution"}
        else "resolution"
    )
    directions = video_directions(charges, description)
    rates = []
    for index in range(len(directions)):
        variants: dict[str, Decimal] = {}
        for row in table["rows"]:
            size = row[0]
            if not size or size in variants or len(row) != len(charges) + 1:
                raise ValueError("Malformed video rate table")
            # If the short and structured prices disagree on resolution, omit
            # that variant. Never correct a possible typo in a provider ID or size.
            if header == "resolution" and size not in description:
                continue
            match = re.fullmatch(r"\$([0-9]+(?:\.[0-9]+)?)", row[index + 1])
            if not match:
                raise ValueError("Unknown video price")
            variants[size] = decimal(match[1]) * factor
        if variants:
            rates.append(
                Rate(
                    modality="video",
                    direction=directions[index],
                    unit="second",
                    quantity=1,
                    price=min(variants.values()),
                    require_match=True,
                    overrides=[
                        RateOverride(when={selector: {"equals": size}}, price=amount)
                        for size, amount in variants.items()
                    ],
                )
            )
    return rates


def notices(body: bytes, _models: list[Offering]) -> dict[str, Notice | None]:
    return {
        row["model_name"]: (
            Notice(replacements=[row["replaced_by"]] if row.get("replaced_by") else [])
            if row["deprecated"]
            else None
        )
        for row in json.loads(body)
        if row.get("deprecated") is not None and not row.get("private")
    }


def tariff(p: Pricing) -> tuple[list[Rate], list[Multiplier]]:
    discount = decimal(p.get("discount") or 0)
    if discount > 1:
        raise ValueError("Invalid discount")
    rules = []
    ends = p.get("discount_ends_at")
    factor = 1 - discount
    if ends and discount:
        end = (
            datetime.fromtimestamp(ends, UTC)
            if isinstance(ends, int)
            else datetime.fromisoformat(ends).astimezone(UTC)
        )
        day = end.date().isoformat()
        rules.append(
            Multiplier(
                when={
                    "any": [
                        {"date": {"lt": day}},
                        {
                            "date": {"equals": day},
                            "utc_hours": {"lt": end.strftime("%H:%M")},
                        },
                    ]
                },
                factor=factor,
            )
        )
        factor = Decimal(1)

    def dollars(amount: Amount, qty: int = 1) -> Decimal:
        return decimal(amount) * factor * qty / 100

    match p["type"]:
        case "tokens":
            base = dollars(p["cents_per_input_token"], MILLION)
            read = p.get("rate_per_input_token_cached")
            write = p.get("rate_per_input_token_cache_write")
            explicit = p.get("rate_per_explicit_cache_write_token")
            cache = CacheCost(
                read=base * decimal(read) if read is not None else None,
                write=base * decimal(write) if write is not None else None,
                explicit=(
                    CacheRates(
                        write={ttl: base * decimal(r) for ttl, r in explicit.items()}
                    )
                    if explicit
                    else None
                ),
            )
            rates = tokens(base, dollars(p["cents_per_output_token"], MILLION), cache)
            if p.get("full") and not tiered(rates, p["full"], factor):
                return [], []
            for tier, value in (
                ("priority", p.get("rate_per_service_tier_priority")),
                ("flex", p.get("rate_per_service_tier_flex")),
            ):
                if value is not None:
                    rules.append(
                        Multiplier.text(
                            when={"service_tier": {"equals": tier}},
                            factor=decimal(value),
                        )
                    )
            return rates, rules
        case "image_units" if not any(
            (
                p.get("default_width"),
                p.get("default_height"),
                p.get("default_iterations"),
                p.get("usage_from_cost"),
                p.get("full"),
                p.get("short"),
                p.get("table"),
            )
        ):
            return [
                Rate(
                    modality="image",
                    direction="output",
                    unit="image",
                    quantity=1,
                    price=dollars(p["cents_per_image_unit"]),
                )
            ], rules
        case "input_tokens":
            rates = [
                Rate(
                    modality="text",
                    direction="input",
                    quantity=MILLION,
                    price=dollars(p["cents_per_input_token"], MILLION),
                )
            ]
            if p.get("cents_per_image_token") is not None:
                rates.append(
                    Rate(
                        modality="image",
                        direction="input",
                        quantity=MILLION,
                        price=dollars(p["cents_per_image_token"], MILLION),
                    )
                )
            return rates, rules
        case "input_character_length":
            return [
                Rate(
                    modality="text",
                    direction="input",
                    unit="character",
                    quantity=MILLION,
                    price=dollars(p["cents_per_input_chars"], MILLION),
                )
            ], rules
        case "input_length":
            return [
                Rate(
                    modality="audio",
                    direction="input",
                    unit="second",
                    quantity=1,
                    price=dollars(p["cents_per_input_sec"]),
                )
            ], rules
        case "output_length" if p.get("table"):
            return video_rates(p, factor), rules
        case "output_length" if not p.get("full") and not p.get("table"):
            return [
                Rate(
                    modality="video",
                    direction="output",
                    unit="second",
                    quantity=1,
                    price=dollars(p["cents_per_output_sec"]),
                )
            ], rules
    return [], []


def parse(data: list[Model]) -> list[Offering]:
    models = []
    for item in data:
        if item.get("private") or item.get("deprecated") or item.get("replaced_by"):
            continue
        price = item["pricing"]
        discount = price.get("discount")
        rates, rules = tariff(price)
        tags = item.get("tags", [])
        kind = KINDS.get(item["type"], item["type"])
        if price["type"] == "image_units" and kind != "image":
            rates.clear()
        modalities: dict[str, tuple[list[str], list[str]]] = {
            "chat": (["text", "image"] if "multimodal" in tags else ["text"], ["text"]),
            "image": (
                (
                    ["text", "image"]
                    if item["model_name"] == "Bria/remove_background_guided"
                    else []
                ),
                ["image"],
            ),
            "speech": (["text"], ["audio"]),
            "transcription": (["audio"], ["text"]),
            "video": ([], ["video"]),
            "audio": ([], ["audio"]),
            "embedding": ([], ["embedding"]),
        }
        inputs, outputs = modalities.get(kind, ([], []))
        models.append(
            listing(
                "deepinfra",
                "DeepInfra",
                URL,
                item["model_name"],
                rates,
                kind=kind,
                multipliers=rules,
                context=item.get("max_tokens") or None,
                capabilities={
                    k: True
                    for k, tag in [
                        ("tools", "tools"),
                        ("vision", "multimodal"),
                        ("structured_outputs", "structured-output"),
                        ("reasoning", "reasoning"),
                    ]
                    if tag in tags
                },
                inputs=inputs,
                outputs=outputs,
                summary=(item.get("description") or "").strip()[:1000] or None,
                discount=decimal(discount) if discount is not None else None,
                cache_block_tokens=price.get("explicit_cache_granularity_tokens"),
            )
        )
    return models


feed = ProviderFeed(
    provider="deepinfra",
    name="DeepInfra",
    url=URL,
    parse=json_models(parse),
    notices=notices,
)
