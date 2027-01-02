"""Compact synthetic records for the two OVHcloud publications."""

import json

ROUTER = "https://oai.endpoints.kepler.ai.cloud.ovh.net"
QWEN = "Qwen3.6-27B"
WHISPER = "whisper-large-v3"
BGE = "bge-m3"
GUARD = "Qwen3Guard-Gen-8B"
FREE = "Olala-v1.0-translate"
CLEF = "clef-flash"
VOICE = "nvr-tts-de-de"
IMAGE = "stable-diffusion-xl-base-v10"


def card(
    key: str,
    kind: str,
    prices: dict[str, float],
    *,
    aliases: tuple[str, ...] = (),
    end: str = "None",
    inputs: tuple[str, ...] = ("text",),
) -> dict[str, object]:
    return {
        "available": end == "None",
        "category_v2": kind,
        "id": key,
        "name": "Same display name",
        "router_openapi_url": f"{ROUTER}/doc/{key}/openapi.json",
        "metadata": {
            "aliases": aliases,
            "model_specs": {"capabilities": {"input_modality": inputs}},
            "publishing_information": {"model_eol_date": end},
            "usage_information": {
                "pricing": [
                    {"price_unit": name, "price_usd": price, "price": 99}
                    for name, price in prices.items()
                ]
            },
        },
    }


def page(*cards: dict[str, object]) -> str:
    payload = json.dumps({"models": cards}, separators=(",", ":"))
    middle = len(payload) // 2
    return "".join(
        "<script>self.__next_f.push("
        + json.dumps([1, part], separators=(",", ":"))
        + ")</script>"
        for part in [payload[:middle], payload[middle:]]
    )


VOICE_CARD = card(VOICE, "Text To Speech", {"million_input_chars": 0})
VOICE_CARD["router_openapi_url"] = (
    "https://nvr-tts-de-de.endpoints.kepler.ai.cloud.ovh.net/doc/openapi.json"
)

CATALOG = page(
    card(
        QWEN,
        "Text Generation",
        {"million_input_tokens": 0.47, "million_output_tokens": 3.19},
        aliases=("Qwen/Qwen3.6-27B", "qwen3.6-27b"),
        end="10/02/2027",
        inputs=("text", "image"),
    ),
    card(BGE, "Embeddings", {"million_input_tokens": 0.01}),
    card(
        GUARD,
        "Safety & Moderation",
        {"million_input_tokens": 0.12},
        aliases=("Qwen/Qwen3Guard-Gen-8B",),
    ),
    card(CLEF, "Decision", {"million_input_tokens": 0.04}),
    card(
        FREE, "Text Generation", {"million_input_tokens": 0, "million_output_tokens": 0}
    ),
    card(
        WHISPER,
        "Speech To Text",
        {"audio_duration_seconds": 0.00004516},
        inputs=("sound",),
    ),
    VOICE_CARD,
    card(IMAGE, "Image Generation", {"per_image": 0}),
)


def item(
    key: str, incoming: str, outgoing: str, *, context: int = 8192, limit: int = 100
) -> dict[str, object]:
    return {
        "id": key,
        "object": "model",
        "context_length": context,
        "max_completion_tokens": limit,
        "pricing": {
            "currency_unit": "USD",
            "prompt": incoming,
            "completion": outgoing,
            "input_cache_reads": "0",
            "input_cache_writes": "0",
            "request": "0",
            "image": "0",
        },
    }


MODELS = {
    "object": "list",
    "data": [
        item(QWEN, "0.00000047", "0.00000319"),
        item(GUARD, "0.00000012", "0"),
        item(BGE, "0.00000001", "0", limit=0),
        item(CLEF, "0.00000004", "0", limit=0),
        item(WHISPER, "0", "0", context=0, limit=0),
        item(FREE, "0", "0"),
        item("not-in-inventory", "0.000002", "0.00003"),
    ],
}
