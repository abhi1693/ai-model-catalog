"""Minimal synthetic public feed records for the integrated tests."""

import httpx

from catalog.sources import (
    bedrock,
    deepinfra,
    huggingface,
    litellm,
    nanogpt,
    openrouter_video,
    vercel,
)
from catalog.sources.documents import (
    anthropic,
    deepseek,
    gemini,
    groq,
    minimax,
    mistral,
    mistral_prices,
    openai,
    orchestrator,
    perplexity,
    together,
    voyage,
    workers_ai,
    xai,
    xiaomi,
    zai,
)
from catalog.sources.notices import groq as groq_notices, together as together_notices
from tests import documents, notice_fixtures, perplexity_fixtures, rate_fixtures
from tests.bedrock import pricelist
from tests.references import reference


def market(url: str, *, previous: bool = False) -> httpx.Response | None:
    if prices := reference(url):
        return httpx.Response(200, json=prices)
    for region in bedrock.REGIONS:
        if url == bedrock.BASE + region + "/index.json":
            return httpx.Response(200, json=pricelist(region))
    docs = {
        anthropic.URL: documents.CLAUDE,
        deepseek.URL: documents.DEEPSEEK,
        gemini.URL: documents.GEMINI
        + documents.DATED
        + documents.multimodal()
        + "\n"
        + rate_fixtures.LYRIA_SHARED,
        groq.URL: documents.GROQ,
        minimax.URL: rate_fixtures.MINIMAX,
        mistral.URL: notice_fixtures.MISTRAL,
        mistral_prices.URL: rate_fixtures.PRICES,
        orchestrator.URL: perplexity_fixtures.ORCHESTRATOR,
        perplexity.feed.url: perplexity_fixtures.AGENT,
        voyage.URL: rate_fixtures.VOYAGE,
        workers_ai.URL: rate_fixtures.WORKERS_ALL,
        xiaomi.URL: rate_fixtures.XIAOMI,
        xai.URL: rate_fixtures.GROK,
        zai.URL: rate_fixtures.ZAI,
        groq_notices.URL + ".md": notice_fixtures.GROQ,
        together_notices.URL + ".md": notice_fixtures.TOGETHER,
        # Long prompts lose both cache write durations on the standard tier.
        openai.URL: documents.OPENAI
        + documents.promotion("gpt-6.2-astra").replace(
            "$0.20 | $2.50 | $5 |", "$0.20 | - | - |", 1
        ),
        together.URL: documents.TOGETHER,
    }
    if url in docs:
        return httpx.Response(200, text=docs[url])
    records = {
        nanogpt.URL: {
            "data": [
                {
                    "id": "sample/rapid",
                    "name": "Rapid",
                    "pricing": {
                        "currency": "USD",
                        "unit": "per_million_tokens",
                        "prompt": 2,
                        "completion": 12,
                        "highContextThresholdTokens": 200000,
                        "inputPer1kTokensAbove200k": 0.004,
                        "outputPer1kTokensAbove200k": 0.018,
                    },
                }
            ]
        },
        openrouter_video.URL: rate_fixtures.SKUS,
        litellm.URL: {
            "example-a": {
                "litellm_provider": "openai",
                "mode": "chat",
                "input_cost_per_token": 0.000002,
                "output_cost_per_token": 0.000005,
            }
        },
        deepinfra.URL: [
            {
                "model_name": "Bria/remove_background_guided",
                "type": "text-to-image",
                "description": "Remove a background with a prompt.",
                "pricing": {"type": "image_units", "cents_per_image_unit": 3},
            },
            {
                "model_name": "sample/variable",
                "type": "text-to-image",
                "pricing": {
                    "type": "image_units",
                    "default_width": 512,
                    "cents_per_image_unit": 8,
                },
            },
            {
                "model_name": "sample/rapid",
                "type": "text-generation",
                "pricing": {
                    "type": "tokens",
                    "cents_per_input_token": 0.0001,
                    "cents_per_output_token": 0.0004,
                    "rate_per_service_tier_priority": 1.5,
                },
            },
        ],
        vercel.URL: {
            "data": [
                {
                    "id": "sample/voice",
                    "name": "Sample Voice",
                    "type": "transcription",
                    "pricing": {
                        "transcription_duration_cost_per_second": "0.0004",
                        "transcription_option_pricing": [
                            {
                                "option": "diarize",
                                "streaming": True,
                                "rate_kind": "add_on",
                                "cost_per_second": "0.0001",
                            }
                        ],
                    },
                },
                {
                    "id": "sample/live",
                    "name": "Sample Live",
                    "type": "realtime",
                    "pricing": {
                        "realtime_session_duration_cost_per_second": "0.001334",
                        "realtime_client_message_cost": "0.004",
                    },
                },
                {
                    "id": "sample/tokens",
                    "name": "Sample Tokens",
                    "type": "video",
                    "pricing": {
                        "video_token_pricing": {
                            "tiers": [
                                {
                                    "resolution": "720p",
                                    "no_video_input": {"cost_per_million_tokens": "7"},
                                    "with_video_input": {
                                        "cost_per_million_tokens": "4.3"
                                    },
                                }
                            ]
                        },
                    },
                },
                {
                    "id": "sample/video",
                    "name": "Sample video",
                    "type": "video",
                    "pricing": {
                        "video_duration_pricing": [
                            {
                                "resolution": f"{n}p",
                                "audio": audio,
                                "cost_per_second": "0.001" if audio else "0.0005",
                            }
                            for n in [240, 360, 480, 720, 1080, 1440, 2160]
                            for audio in [False, True]
                        ]
                    },
                },
                {
                    "id": "sample/render",
                    "name": "Render",
                    "type": "video",
                    "pricing": {
                        "video_duration_pricing": [
                            {"resolution": "720p", "cost_per_second": "0.15"},
                            {"resolution": "1080p", "cost_per_second": "0.3"},
                        ]
                    },
                },
            ]
        },
        huggingface.URL: {
            "data": [
                {
                    "id": "sample/rapid",
                    "architecture": {
                        "input_modalities": ["text"],
                        "output_modalities": ["text"],
                    },
                    "providers": [
                        {
                            "provider": "cloud",
                            "status": "live",
                            "pricing": {"input": 2 if previous else 1, "output": 4},
                        },
                        {
                            "provider": "nano",
                            "status": "live",
                            "pricing": {
                                "input": (
                                    0.000000000123456 if previous else 0.000000000246912
                                ),
                                "output": 4,
                            },
                        },
                    ],
                }
            ]
        },
    }
    if url in records:
        return httpx.Response(200, json=records[url])
    return None
