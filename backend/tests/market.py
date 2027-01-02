"""Minimal synthetic public feed records for the integrated tests."""

import httpx

from catalog.sources import (
    aimlapi,
    assemblyai_gateway,
    azure,
    bedrock,
    chutes,
    coralbricks,
    deepinfra,
    huggingface,
    inferenceapis,
    litellm,
    llmgateway,
    lyceum,
    morph,
    nanogpt,
    nearai,
    nebius,
    neuralwatt,
    openinfer,
    openrouter_video,
    ovhcloud,
    polly,
    prime,
    sambanova,
    vercel,
)
from catalog.sources.documents import (
    abliteration,
    anthropic,
    assemblyai,
    deepseek,
    fireworks,
    gemini,
    groq,
    meta,
    minimax,
    mistral,
    mistral_prices,
    moonshotai,
    morph_speech,
    openai,
    orchestrator,
    perplexity,
    subq,
    together,
    voyage,
    workers_ai,
    xai,
    xiaomi,
    zai,
)
from catalog.sources.notices import (
    groq as groq_notices,
    lyceum as lyceum_notices,
    together as together_notices,
)
from tests import (
    documents,
    llmgateway as gateway_fixtures,
    lyceum as lyceum_fixtures,
    notice_fixtures,
    ovhcloud_fixtures,
    perplexity_fixtures,
    rate_fixtures,
)
from tests.aimlapi import PRICES as AIML
from tests.azure import page as azure_prices
from tests.bedrock import pricelist
from tests.nearai import page as near_page
from tests.nebius import PRICING as NEBIUS
from tests.polly import polly_prices
from tests.references import reference

# The exact identities the synthetic feeds below must contribute to a refresh.
_MARKET_IDS = {
    "llmgateway-providers": [
        "openai/gpt-5.4",
        "deepseek/deepseek-v4.1-flash-1214",
        "groq/whisper",
        "elevenlabs/eleven-v4",
        "mistral/mistral-ocr-latest",
    ],
    "prime": [
        "PrimeIntellect/INTELLECT-4",
        "PrimeIntellect/INTELLECT-4-free",
        "ricursiveai/ripple-65b-preview",
        "cloudflare/clef",
        "qwen/qwen3-reranker-8b",
        "qwen/qwen3-embedding-8b",
        "qwen/qwen3-asr-1.7b",
    ],
    "assemblyai-llm-gateway": ["claude-haiku-5-5"],
    "assemblyai": [
        "assemblyai-tts-1",
        "assemblyai-tts-1-1",
        "assemblyai-stt-3-7",
        "universal-2",
        "assemblyai-stt-3-7-realtime-agent",
        "assemblyai-stt-3-7-realtime",
        "universal-3-6-pro",
    ],
    "neuralwatt": ["qwen-3.8-27b-flex", "deepseek-v4.1-flash-speed", "bison-1"],
    "subq": ["subq-savant-1.4", "subq-savant-1.5", "subq-snap-1.3"],
    "chutes": [
        "deepseek-ai/DeepSeek-V4.1-Flash-1214-TEE",
        "deepseek-ai/DeepSeek-V4.1-Flash-1214",
    ],
    "abliteration-ai": [
        "arlen-1",
        "abliterated-model-large-flash-v2",
        "abliterated-model-large",
    ],
    "openinfer": ["@oi/GLM-5.3-Flash", "z-image"],
    "aimlapi": [
        "openai/gpt-4o",
        "moonshotai/kimi-k3.2-flash",
        "openai/text-embedding-3-small",
        "tencent/hy4.1-flash",
    ],
    "amazon-polly": ["standard", "neural", "long-form", "generative"],
    "coralbricks": [
        "deepseek-v4.1-flash-fast",
        "deepseek-v4.1-flash-value",
        "clef-2",
        "qwen3-tts",
        "qwen3-asr-1.7b-value",
    ],
    "inferenceapis": [
        "openai/gpt-oss-120b",
        "Qwen/Qwen3-VL",
        "BAAI/bge-m3",
        "Qwen/Qwen3-Reranker-8B",
        "hexgrad/Kokoro-82M",
        "openai/whisper-large-v3",
    ],
    "lyceum": [
        "deepseek/deepseek-v4.1-flash",
        "deepseek/deepseek-v4.1-flash-1214",
        "deepseek/deepseek-v4-flash-0731",
        "qwen/qwen3-embedding-8b",
        "cloudflare/clef",
        "lyceum/router",
        "qwen/qwen3.8-27b-instant",
    ],
    "sambanova": ["GLM-5.3", "gemma-4-31B-it"],
    "nearai": ["openai/gpt-5.4", "typesafe/jev-1.13"],
    "nebius": [
        "deepseek-ai/DeepSeek-V4.1-Flash-1214",
        "deepseek-ai/DeepSeek-V4.1-Flash-1214-fast",
        "Qwen/Qwen3-Embedding-8B",
    ],
    "ovhcloud": [
        "qwen3.6-27b",
        "Qwen3Guard-Gen-8B",
        "bge-m3",
        "clef-flash",
        "Olala-v1.0-translate",
        "whisper-large-v3",
        "nvr-tts-de-de",
        "stable-diffusion-xl-base-v10",
    ],
    "meta": [
        "muse-wonder-1.0",
        "muse-spark-1.1",
        "muse-spark-1.2",
        "muse-spark-1.3",
        "muse-ember-1.0",
        "muse-ember-1.1",
        "muse-image-1.0",
        "muse-image-2.0",
        "muse-video-2.0",
        "muse-voice-transcribe-1.0",
        "muse-realtime-voice-1.0",
    ],
    "moonshotai": ["kimi-k3.2-flash", "kimi-k3.1-pro", "kimi-k3"],
    "morph": ["morph-glm53-744b", "morph-v3-fast", "reflex", "morph-transcribe"],
    "openai": ["example-a", "gpt-6.2-astra"],
    "deepinfra": [
        "Bria/remove_background_guided",
        "sample/variable",
        "sample/rapid",
    ],
    "huggingface": ["sample/rapid"],
    "nano-gpt": ["sample/rapid"],
    "vercel": [
        "sample/voice",
        "sample/live",
        "sample/tokens",
        "sample/video",
        "sample/render",
    ],
    "anthropic": ["claude-haiku-5-5"],
    "deepseek": ["sample-flash"],
    "gemini": [
        "gemini-4-carbon",
        "gemini-example",
        "gemini-2.5-flash-lite",
        "lyria-3-clip-preview",
        "lyria-3-pro-preview",
    ],
    "groq": ["lab/t", "voice"],
    "mistral": [
        "current",
        "current-latest",
        "mistral-ocr-test",
        "mistral-medium-3-5",
        "older-latest",
        "voxtral-mini-transcribe-3",
        "voxtral-mini-tts-3",
        "voxtral-mini-2602",
        "voxtral-mini-tts-2603",
    ],
    "together": ["lab/Case-Sensitive"],
    "cloudflare-workers-ai": [
        "@cf/black-forest-labs/flux-1-schnell",
        "@cf/black-forest-labs/flux-2-dev",
        "@cf/leonardo/lucid-origin",
        "@cf/leonardo/phoenix-1.0",
        "@cf/black-forest-labs/flux-2-klein-4b",
        "@cf/black-forest-labs/flux-2-klein-9b",
        "@cf/lab/Pro",
        "@cf/lab/embed",
        "@cf/lab/speak",
        "@cf/lab/hear",
    ],
    "xai": ["grok-a", "grok-b", "grok-voice-3.0", "grok-voice-transcribe-2.0"],
    "minimax": [
        "DeepSeek-Flash",
        "MiniMax-M3",
        "MiniMax-M3.1-Flash",
        "MiniMax-M4",
        "asr-1.0",
        "speech-02-hd",
        "speech-2.6-hd",
        "speech-2.8-hd",
    ],
    "perplexity-agent": [
        "anthropic/claude-opus-4-5",
        "anthropic/claude-sonnet-4-5",
        "google/gemini-3.7-flash",
        "google/gemini-3.8-flash",
        "google/gemini-4-argon",
        "guardian-1-decider",
        "openai/gpt-5.4-nano",
        "openai/gpt-6.3-astra",
        "perplexity/sonar",
        "pplx-decider-v1.3",
        "pplx-embed-context-v1-4b",
        "pplx-embed-v1-0.6b",
        "pplx-embed-v2-context-0.6b",
        "xai/grok-4.6",
    ],
    "perplexity-orchestrator": [
        "amazon/ergo-1.0",
        "anthropic/claude-haiku-5-5",
        "anthropic/claude-opus-4-5",
        "anthropic/claude-sonnet-4-5",
        "bytedance/seedance-2-6",
        "bytedance/seedream-5",
        "google/gemini-3.8-flash",
        "google/gemini-4-argon",
        "google/nano-banana-3",
        "openai/gpt-5.4-nano",
        "openai/gpt-6-luna",
        "openai/gpt-6.3-astra",
        "openai/gpt-image-2",
        "perplexity/deepseek-v4.1-flash",
        "perplexity/deepseek-v4.1-flash-1214",
    ],
    "voyage": [
        "rerank-2.5-lite",
        "rerank-3",
        "voyage-01",
        "voyage-2",
        "voyage-3-lite",
        "voyage-4",
        "voyage-finance-2",
        "voyage-law-2",
        "voyage-multimodal-3.5",
    ],
    "xiaomi": [
        "mimo-v2.5-asr",
        "mimo-v2.5-tts",
        "mimo-v2.5-tts-voiceclone",
        "mimo-v2.6-pro",
        "mimo-v2.6-pro-ultraspeed",
    ],
    "zai": ["glm-4.7-flash", "glm-5.4", "glm-image", "glm-ocr"],
}
MARKET_LISTINGS = frozenset(
    (provider, key) for provider, keys in _MARKET_IDS.items() for key in keys
)


def market(url: str, *, previous: bool = False) -> httpx.Response | None:
    if prices := reference(url):
        return httpx.Response(200, json=prices)
    for region in bedrock.REGIONS:
        if url == bedrock.BASE + region + "/index.json":
            return httpx.Response(200, json=pricelist(region))
    docs = {
        abliteration.URL: rate_fixtures.ABLITERATION,
        assemblyai_gateway.URL: rate_fixtures.ASSEMBLYAI_GATEWAY,
        assemblyai.URL + ".md": rate_fixtures.ASSEMBLYAI,
        openinfer.ENDPOINT: rate_fixtures.OPENINFER,
        ovhcloud.CATALOG: ovhcloud_fixtures.CATALOG,
        chutes.URL: rate_fixtures.CHUTES,
        coralbricks.URL: rate_fixtures.CORALBRICKS,
        inferenceapis.URL: rate_fixtures.INFERENCE_APIS,
        aimlapi.URL: AIML,
        llmgateway.URL: gateway_fixtures.CATALOG,
        lyceum.URL: lyceum_fixtures.PRICES,
        lyceum_notices.URL + ".md": lyceum_fixtures.RETIREMENTS,
        prime.URL: rate_fixtures.PRIME,
        neuralwatt.URL: rate_fixtures.NEURALWATT,
        subq.URL: rate_fixtures.subq_page(),
        sambanova.URL: rate_fixtures.SAMBANOVA,
        nebius.URL: NEBIUS,
        meta.URL + ".md": rate_fixtures.META,
        moonshotai.DOCUMENT: rate_fixtures.KIMI,
        morph.URL: rate_fixtures.MORPH,
        morph_speech.URL: rate_fixtures.MORPH_SPEECH,
        anthropic.URL: documents.CLAUDE,
        deepseek.URL: documents.DEEPSEEK,
        fireworks.URL + ".md": rate_fixtures.FIREWORKS,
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
        nearai.URL: near_page(),
        azure.URL: azure_prices(),
        polly.URL: polly_prices(),
        ovhcloud.MODELS: ovhcloud_fixtures.MODELS,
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
