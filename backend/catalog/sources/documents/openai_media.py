"""OpenAI multimodal tables. Estimated example costs are not rate cards."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import (
    CacheCost,
    Condition,
    Direction,
    Modality,
    Rate,
    RateOverride,
    Unit,
)
from ..listings import MILLION, listing
from .tables import optional, tables, usd

GROUP = re.compile(
    r"^### (?:Grouped )?Pricing Table data\s*\n((?:\|[^\n]+\n?)+)", re.MULTILINE
)
LIVE = ["Model", "Active audio", "Active audio and video", "Standby"]
TRANSCRIPTION = [
    "Model",
    "Use case",
    "Audio input",
    "Text input",
    "Text output",
    "Estimated cost",
]
MULTIMODAL = ["Model", "Modality", "Input", "Output"]
EMBEDDING = [
    "Category",
    "Model",
    "Input",
    "Output",
    "Cached input",
    "30m write",
    "12h write",
]
MODES: dict[str, Modality] = {"Audio": "audio", "Text": "text", "Image": "image"}


def live_rates(cells: list[str]) -> list[Rate]:
    modalities: tuple[Modality, ...] = ("session", "video_session", "standby")
    rates = []
    for mode, cell in zip(modalities, cells, strict=True):
        if cell == "-":
            continue
        if not cell.endswith(" / minute"):
            raise ValueError("Unknown session duration unit")
        rates.append(
            Rate(
                modality=mode,
                direction="request",
                unit="minute",
                quantity=1,
                price=usd(cell.removesuffix(" / minute")),
            )
        )
    return rates


def component(
    rates: list[Rate],
    modality: Modality,
    direction: Direction,
    amount: Decimal,
    read: Decimal | None,
    *,
    batch: bool,
    restricted: bool,
    unit: Unit = "token",
) -> None:
    cache = CacheCost(read=read) if read is not None else None
    condition: Condition = {}
    if batch:
        condition = {"batch": {"equals": True}}
        rate = next(
            (
                r
                for r in rates
                if r.direction == direction
                and r.modality == modality
                and r.unit == unit
            ),
            None,
        )
        if rate is None:
            raise ValueError("Missing matching standard modality price")
        rate.overrides.append(
            RateOverride(
                when=condition,
                price=amount,
                cache=None if restricted else cache,
                replace_cache=True,
            )
        )
    else:
        rate = Rate(
            modality=modality,
            direction=direction,
            unit=unit,
            quantity=MILLION,
            price=amount,
            cache=None if restricted else cache,
        )
        rates.append(rate)
    if restricted and cache:
        rate.overrides.append(
            RateOverride(
                when={**condition, "protocol": {"equals": "responses"}}, cache=cache
            )
        )


def media(text: str, url: str, text_models: dict[str, list[Rate]]) -> list[Offering]:
    models: dict[str, list[Rate]] = {}
    kinds: dict[str, str] = {}
    for match in GROUP.finditer(text):
        previous = text[: match.start()].rstrip().splitlines()
        section = previous[-1].strip() if previous else ""
        _, header, rows = next(tables(match[1]))
        for key, *cells in rows:
            if header == LIVE and "GPT-Live bills sessions per second" in text:
                models[key] = live_rates(cells)
                kinds[key] = "realtime"
            elif header == TRANSCRIPTION:
                task, audio, first, last, duration = cells
                # This product bills by elapsed minutes. Estimated examples
                # beside token charges must never become additional rates.
                if task == "Live translation" and audio == first == last == "-":
                    models[key] = live_rates([duration, "-", "-"])
                    kinds[key] = "realtime"
                    continue
                if "-" in {audio, first, last}:
                    continue
                models[key] = [
                    Rate(
                        modality="audio",
                        direction="input",
                        quantity=MILLION,
                        price=usd(audio),
                    ),
                    Rate(
                        modality="text",
                        direction="input",
                        quantity=MILLION,
                        price=usd(first),
                    ),
                    Rate(
                        modality="text",
                        direction="output",
                        quantity=MILLION,
                        price=usd(last),
                    ),
                ]
                kinds[key] = "transcription"
            elif header == EMBEDDING and key == "Embedding" and section == "Standard":
                key, first, *_ = cells
                models[key] = [
                    Rate(
                        modality="text",
                        direction="input",
                        quantity=MILLION,
                        price=usd(first),
                    )
                ]
                kinds[key] = "embedding"
            elif header[:4] == MULTIMODAL and header[-1] in {
                "Estimated cost",
                "Cached input",
            }:
                name, first, last, hit = cells
                modality = MODES[name]
                if header[-1] == "Cached input" and section not in {
                    "Standard",
                    "Batch",
                    "GPT-Realtime",
                }:
                    raise ValueError("Unknown grouped pricing tier")
                rates = models.setdefault(key, [])
                if section == "GPT-Realtime":
                    kinds[key] = "realtime"
                elif section in {"Standard", "Batch"}:
                    kinds[key] = "image"
                else:
                    kinds[key] = "speech"
                image_model = key == "gpt-image-2" or key.startswith("gpt-image-2.5-")
                restricted = image_model and (
                    "only apply to images generated with the Responses API" in text
                )
                if first != "-":
                    suffix = " / 1M characters"
                    component(
                        rates,
                        modality,
                        "input",
                        usd(first.removesuffix(suffix)),
                        optional(hit) if header[-1] == "Cached input" else None,
                        batch=section == "Batch",
                        restricted=restricted,
                        unit="character" if first.endswith(suffix) else "token",
                    )
                if last != "-":
                    component(
                        rates,
                        modality,
                        "output",
                        usd(last),
                        None,
                        batch=section == "Batch",
                        restricted=False,
                    )
    result = []
    for key, rates in models.items():
        if not re.fullmatch(r"[a-z0-9._-]+", key) or key in text_models:
            raise ValueError("Invalid or overlapping multimodal ID")
        inputs: list[str] = sorted(
            {r.modality for r in rates if r.direction == "input"}
        )
        outputs: list[str] = sorted(
            {r.modality for r in rates if r.direction == "output"}
        )
        result.append(
            listing(
                "openai",
                "OpenAI",
                url,
                key,
                rates,
                kind=kinds[key],
                inputs=inputs,
                outputs=outputs,
            )
        )
    return result
