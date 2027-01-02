"""Unit-specific LLM Gateway charges for speech, voice sessions, OCR and images."""

from decimal import Decimal

from ..schemas.pricing import CacheCost, Modality, Rate
from .listings import MILLION, decimal
from .references import Object

COLUMNS = {
    "input_character",
    "ocr_page",
    "input_audio",
    "output_audio",
    "input_audio_cache_read",
    "input_audio_hour",
    "input_text_item",
    "image_input_cache_read",
    "image_output",
}


def media_kind(outputs: list[object], price: Object) -> str | None:
    if outputs == ["ocr"]:
        return "extraction"
    if outputs == ["text", "audio"]:
        return "realtime"
    if outputs == ["audio"] and not decimal(price["request"]):
        return "speech"
    if (
        outputs == ["image"]
        and "image_output" in price
        and "image_output_tokens_by_resolution" not in price
    ):
        return "image"
    return None


def token_input(modality: Modality, amount: Decimal, cached: Decimal | None) -> Rate:
    return Rate(
        modality=modality,
        direction="input",
        quantity=MILLION,
        price=amount * MILLION,
        cache=CacheCost(read=cached * MILLION) if cached else None,
    )


def token_output(modality: Modality, amount: Decimal) -> Rate:
    return Rate(
        modality=modality, direction="output", quantity=MILLION, price=amount * MILLION
    )


def text_input(fees: dict[str, Decimal]) -> Rate:
    return token_input("text", fees.pop("prompt"), fees.pop("input_cache_read", None))


def image_input(fees: dict[str, Decimal]) -> Rate:
    return token_input(
        "image", fees.pop("image"), fees.pop("image_input_cache_read", None)
    )


def speech(fees: dict[str, Decimal]) -> list[Rate]:
    if "input_character" in fees:
        return [
            Rate(
                modality="text",
                direction="input",
                unit="character",
                quantity=MILLION,
                price=fees.pop("input_character") * MILLION,
            )
        ]
    # Audio is the only output. Some deployments repeat its price in
    # output_audio, others publish only the completion column.
    amount = fees.pop("completion")
    if fees.pop("output_audio", amount) != amount:
        raise ValueError("Conflicting gateway speech charges")
    return [text_input(fees), token_output("audio", amount)]


def realtime(fees: dict[str, Decimal], reasoning: bool) -> list[Rate]:
    if "input_audio_hour" in fees:
        # On a live connection the hour measures session time, including
        # silence. The transcription endpoint uses recorded duration instead.
        rates = [
            Rate(
                modality="session",
                direction="request",
                unit="hour",
                quantity=1,
                price=fees.pop("input_audio_hour"),
            )
        ]
        if "input_text_item" in fees:
            rates.append(
                Rate(
                    modality="session",
                    direction="request",
                    unit="message",
                    quantity=1,
                    price=fees.pop("input_text_item"),
                )
            )
        return rates
    output = token_output("text", fees.pop("completion"))
    if reasoning:
        output.reasoning = output.price
    rates = [
        text_input(fees),
        output,
        token_input(
            "audio", fees.pop("input_audio"), fees.pop("input_audio_cache_read", None)
        ),
        token_output("audio", fees.pop("output_audio")),
    ]
    if "image" in fees:
        rates.append(image_input(fees))
    return rates


def media_rates(kind: str, price: Object, reasoning: bool) -> list[Rate]:
    # Unused mapping columns are zero placeholders. Consume every actual
    # charge once, rejecting a quote if the operation has any other fees.
    fees = {k: n for k, v in price.items() if (n := decimal(v))}
    try:
        if kind == "speech":
            rates = speech(fees)
        elif kind == "realtime":
            rates = realtime(fees, reasoning)
        elif kind == "image":
            rates = [
                text_input(fees),
                image_input(fees),
                token_output("image", fees.pop("image_output")),
            ]
        else:
            rates = [
                Rate(
                    modality="document",
                    direction="input",
                    unit="page",
                    quantity=1000,
                    price=fees.pop("ocr_page") * 1000,
                )
            ]
    except KeyError as exc:
        raise ValueError("Incomplete gateway media prices") from exc
    if fees:
        raise ValueError("Unverified gateway media charges")
    return rates
