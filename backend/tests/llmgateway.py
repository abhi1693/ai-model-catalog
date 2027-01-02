"""Synthetic provider-pinned responses. The upstream deployment is not the API ID."""

import json
from collections.abc import Mapping

URL = "https://api.llmgateway.io/v1/models?mapped=true&include_deactivated=true"
PROVIDER = "llmgateway-providers"

type Row = dict[str, object]


def mapped(
    key: str,
    *,
    base: Mapping[str, object] | None = None,
    inputs: tuple[str, ...] = ("text",),
    outputs: tuple[str, ...] = ("text",),
    features: Row | None = None,
    **charges: object,
) -> Row:
    price = {
        "prompt": "0",
        "completion": "0",
        "image": "0",
        "request": "0",
        "input_cache_read": "0",
        "input_cache_write": "0",
        "input_cache_write_1h": "0",
        **(base or {}),
        **charges,
    }
    spec = {
        "providerId": key.split("/")[0],
        "externalId": "deployment-1",
        "pricing": price,
        "reasoning": False,
        "context_length": 1048576,
        "max_output": 32768,
        **(features or {}),
    }
    return {
        "id": key,
        "name": "Example",
        "free": False,
        "architecture": {"input_modalities": inputs, "output_modalities": outputs},
        "providers": [spec],
        "pricing": {**price, "internal_reasoning": "0"},
    }


def page(*entries: Row) -> str:
    return json.dumps({"data": entries})


BASE = {"prompt": "2.5e-6", "completion": "15e-6", "input_cache_read": "0.25e-6"}
LONG = {"prompt": "5e-6", "completion": "22.5e-6", "input_cache_read": "0.5e-6"}
GPT = mapped(
    "openai/gpt-5.4",
    base=BASE,
    web_search="0.01",
    tiers=[
        {"name": "Standard", "up_to_tokens": 272000, **BASE},
        {"name": "Long", "up_to_tokens": None, **LONG},
    ],
    features={
        "reasoning": True,
        "service_tiers": [
            {"id": "priority", "multiplier": 2},
            {"id": "flex", "multiplier": 0.5},
        ],
    },
)
OFF = {"prompt": "0.15e-6", "completion": "0.6e-6", "input_cache_read": "0.003e-6"}
PEAK = {"prompt": "0.3e-6", "completion": "1.2e-6", "input_cache_read": "0.006e-6"}
WINDOWS = {
    "peak": PEAK,
    "off_peak": OFF,
    "hours_utc": [[1, 4], [6, 10]],
    "off_peak_days_utc": [0, 6],
}
DEEP = mapped("deepseek/deepseek-v4.1-flash-1214", base=OFF, peak=WINDOWS)
WHISPER = mapped("groq/whisper", outputs=("transcription",), input_audio_hour="0.04")
VOICE = mapped("elevenlabs/eleven-v4", outputs=("audio",), input_character="80e-6")
OCR = mapped(
    "mistral/mistral-ocr-latest",
    outputs=("ocr",),
    ocr_page="0.004",
    features={"context_length": 0},
)
CATALOG = page(GPT, DEEP, WHISPER, VOICE, OCR)
