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
from ..listings import MILLION, listing, tokens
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
# These model pages confirm per-minute billing. The same column also
# contains cost estimates for token-billed products, which are not rates.
# https://developers.openai.com/api/docs/models/{id}
MINUTE_TRANSCRIPTION = {
    ("gpt-live-transcribe", "Live transcription"): "gpt-live-transcribe",
    ("gpt-realtime-whisper", "Live transcription"): "gpt-realtime-whisper",
    ("gpt-transcribe", "Transcription"): "gpt-transcribe",
    ("Whisper", "Transcription"): "whisper-1",
}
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


def per_minute(cell: str) -> Decimal:
    if not cell.endswith(" / minute"):
        raise ValueError("Unknown session duration unit")
    return usd(cell.removesuffix(" / minute"))


def live_rates(cells: list[str]) -> list[Rate]:
    modalities: tuple[Modality, ...] = ("session", "video_session", "standby")
    rates = []
    for mode, cell in zip(modalities, cells, strict=True):
        if cell == "-":
            continue
        rates.append(
            Rate(
                modality=mode,
                direction="request",
                unit="minute",
                quantity=1,
                price=per_minute(cell),
            )
        )
    return rates


def speech_rates(key: str, cells: list[str]) -> tuple[str, str, list[Rate]] | None:
    task, audio, first, last, duration = cells
    if "-" not in (audio, first, last):
        return (
            key,
            "transcription",
            [
                Rate(
                    modality="audio",
                    direction="input",
                    quantity=MILLION,
                    price=usd(audio),
                ),
                *tokens(usd(first), usd(last)),
            ],
        )
    if not audio == first == last == "-":
        return None
    if task == "Live translation":
        return key, "realtime", live_rates([duration, "-", "-"])
    model_id = MINUTE_TRANSCRIPTION.get((key, task))
    if not model_id:
        return None
    return (
        model_id,
        "transcription",
        [
            Rate(
                modality="audio",
                direction="input",
                unit="minute",
                quantity=1,
                price=per_minute(duration),
            )
        ],
    )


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
                if speech := speech_rates(key, cells):
                    model_id, kind, charges = speech
                    if model_id in models:
                        raise ValueError("Duplicate OpenAI transcription price")
                    models[model_id] = charges
                    kinds[model_id] = kind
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
        if kinds[key] == "transcription" and not outputs:
            outputs = ["text"]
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
