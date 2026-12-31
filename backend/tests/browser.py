"""Serve the real catalog for Playwright with fixed upstream HTTP responses."""

import asyncio
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn

from catalog.api import application
from catalog.schemas.catalog import Catalog
from catalog.services.history import History
from catalog.sources import cerebras, openrouter
from catalog.sources.models_dev import endpoints
from catalog.sources.notices import anthropic, gemini, openai
from tests.market import market
from tests.notice_fixtures import CLAUDE, GOOGLE

CHAT = "chat-completions"
GPT_OSS = "openai/gpt-oss-120b"
BATCH = {"when": {"batch": {"equals": True}}, "factor": 0.5}
LARGE = {"context": {"gt": 272000}}
OPENAI = {"base_url": "https://api.openai.com/v1", "sdk": {}}


def model(key, name, *, kind="chat", vision=False, tools=True, output="text", **fields):
    return {
        "id": key,
        "name": name,
        "description": f"Test offering for {name}",
        "type": kind,
        "modalities": {
            "input": ["text", "image"] if vision else ["text"],
            "output": [output],
        },
        "limit": {"context": 131072, "output": 4096},
        "capabilities": {
            "tools": {"supported": tools},
            "reasoning": {"supported": True, "effort": ["low", "high", "max"]},
            "structured_output": True,
            "temperature": True,
        },
        "recommended_api": CHAT,
        "api": {CHAT: {"base_url": "https://example.org/v1", "sdk": {}}},
        **fields,
    }


def provider(key, name, *models, doc="https://example.org/docs", env=()):
    return {
        "id": key,
        "name": name,
        "doc": doc,
        "env": list(env),
        "models": {item["id"]: item for item in models},
    }


def directory():
    sol = model(
        "gpt-6.2-sol",
        "GPT-6.2 Sol",
        vision=True,
        api={CHAT: OPENAI, "responses": OPENAI},
        cost={
            "text": {
                "input": {
                    "price": 2,
                    "cache": {"read": "0.10", "write": {"30m": "2.5", "12h": 4}},
                    "overrides": [{"when": LARGE, "price": 4}],
                },
                "output": {"price": 10, "overrides": [{"when": LARGE, "price": 15}]},
            },
            "multipliers": [
                BATCH,
                {
                    "when": {"not": {"region": {"equals": "global"}}},
                    "factor": {"text": "1.10"},
                },
                {
                    "when": {"service_tier": {"equals": "flex"}},
                    "factor": {
                        "text": {
                            "input": {"price": "0.5", "cache": {"read": "0.5"}},
                            "output": "0.5",
                        }
                    },
                },
                {"when": {"service_tier": {"equals": "ultrafast"}}, "factor": 2},
            ],
        },
        experimental={
            "modes": {
                "fast": {
                    "service_tier": "priority",
                    "body": {"reasoning": {"mode": "pro"}},
                }
            }
        },
    )
    sol["capabilities"]["reasoning"]["effort"] = [
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    ]
    image = model(
        "gpt-image-2",
        "gpt-image-2",
        kind="image",
        vision=True,
        output="image",
        recommended_api="images",
        api={"images": OPENAI},
        cost={
            "text": {"input": {"price": 5}},
            "image": {
                "input": {"price": 8, "cache": {"read": 2}},
                "output": {"price": 30},
            },
            "multipliers": [BATCH],
        },
    )
    speech = model(
        "gpt-4o-mini-tts",
        "GPT-4o Mini TTS",
        kind="speech",
        output="audio",
        cost={"text": {"input": {"price": "0.60"}}, "audio": {"output": {"price": 12}}},
    )
    oss = model(
        "gpt-oss-120b",
        "OpenAI GPT OSS",
        canonical_id=GPT_OSS,
        cost={"text": {"input": {"price": "0.35"}, "output": {"price": "0.75"}}},
        api={
            CHAT: {
                "base_url": "https://api.cerebras.ai/v1",
                "sdk": {"aisdk": "@ai-sdk/cerebras"},
                "capabilities": {
                    "json_mode": True,
                    "tools": {"choice": ["auto", "none", "required", "tool"]},
                },
            }
        },
    )
    providers = [
        provider(
            "cerebras",
            "Cerebras",
            oss,
            doc="https://inference-docs.cerebras.ai",
            env=["CEREBRAS_API_KEY"],
        ),
        provider(
            "openai",
            "OpenAI",
            sol,
            image,
            speech,
            model(
                "gpt-6.3-astra-healthcare",
                "GPT-6.3 Astra Healthcare",
                canonical_id="openai/gpt-6.3-astra-healthcare",
            ),
            model(
                "gpt-daybreak-red-latest",
                "Daybreak Red",
                status="deprecated",
                canonical_id="openai/gpt-5.6-cyber",
            ),
            model("gpt-4o", "GPT-4o"),
            model("gpt-6-luna", "GPT-6 Luna"),
        ),
        provider("openai-codex", "OpenAI Codex", model("plan", "Codex")),
        provider(
            "cohere",
            "Cohere",
            model("command-a-plus", "Command A Plus", vision=True),
            model("command-a-vision", "Command A Vision", vision=True, tools=False),
            model("command-a-reasoning", "Command A Reasoning"),
        ),
        provider(
            "fireworks-ai",
            "Fireworks AI",
            model(
                "accounts/fireworks/models/glm-5p3",
                "GLM 5.3",
                canonical_id="zhipuai/glm-5.3",
                cost={
                    "text": {
                        "input": {"price": "1.40", "cache": {"read": "0.26"}},
                        "output": {"price": "4.40"},
                    }
                },
            ),
        ),
        provider(
            "google",
            "Google",
            model("gemini", "Gemini"),
            model(
                "gemini-2.5-flash-lite",
                "Gemini 2.5 Flash-Lite",
                vision=True,
                capabilities={
                    "tools": {"supported": True},
                    "reasoning": {"supported": True},
                    "structured_output": True,
                    "batch": True,
                    "cache": True,
                    "temperature": True,
                    "top_k": True,
                    "top_p": True,
                },
            ),
        ),
        provider("typesafe", "TypeSafe", model("typed", "Typed")),
    ]
    return {item["id"]: item for item in providers}


def index_entry(item):
    body = json.dumps(item).encode()
    models = item["models"]
    return {
        **{key: item[key] for key in ("id", "name", "env", "doc")},
        "types": sorted({model["type"] for model in models.values()}),
        "model_count": len(models),
        "bytes": len(body),
        "hash": hashlib.sha256(body).hexdigest()[:16],
    }


def upstreams(*, previous=False):
    providers = directory()
    entries = {key: index_entry(item) for key, item in providers.items()}
    feeds = {
        endpoints.INDEX + endpoints.INCLUDE: {"version": 1, "providers": entries},
        endpoints.CATALOG + endpoints.INCLUDE: providers,
        endpoints.LABS: {
            GPT_OSS: {
                "id": GPT_OSS,
                "name": "GPT OSS",
                "benchmarks": [
                    {
                        "name": "Example",
                        "score": 75,
                        "source": "https://example.org/report",
                    }
                ],
            }
        },
        cerebras.URL: {
            "data": [
                {
                    "id": "inkling-2-small",
                    "name": "Inkling 2 Small",
                    "preview": True,
                    "pricing": {"prompt": "0.00000019", "completion": "0.00000150"},
                    "limits": {
                        "max_context_length": 64000,
                        "max_completion_tokens": 4096,
                    },
                    "capabilities": {"tools": True, "vision": True},
                    "supported_parameters": {"max_completion_tokens": True},
                },
                {
                    "id": "gpt-oss-120b",
                    "name": "OpenAI GPT OSS",
                    "pricing": {"prompt": "0.00000035", "completion": "0.00000075"},
                },
            ]
        },
        # Keep more than a full page of results without storing a downloaded catalog.
        openrouter.URL: {
            "data": [
                {"id": f"test/model-{i}", "name": f"Router {i}"} for i in range(18)
            ]
            + [
                {"id": "test/model:batch", "name": "Router Batch"},
                {"id": "test/model%3Abatch", "name": "Router Literal Percent"},
            ]
        },
    }

    if previous:
        feeds[cerebras.URL]["data"][1]["pricing"]["prompt"] = "0.0000005"

    def respond(request):
        url = str(request.url)
        if url == anthropic.feed.document_url:
            return httpx.Response(200, text=CLAUDE)
        if url == gemini.feed.document_url:
            return httpx.Response(200, text=GOOGLE)
        if url == openai.feed.document_url:
            return httpx.Response(
                200,
                text="""## Upcoming deprecations
| Feb 10, 2027 | `gpt-image-2` | Deprecated | `gpt-image-2.6-sunburst` or `gpt-image-2.6-flare` | |
| Jan 6, 2027 | `gpt-4o` | Deprecated | `gpt-6-luna` | |
""",
            )
        if extra := market(url):
            return extra
        if url not in feeds:
            raise AssertionError(f"Unexpected upstream request to {url}")
        return httpx.Response(200, json=feeds[url])

    return httpx.MockTransport(respond)


def price_history(directory: Path) -> None:
    """Exercise both cursor sizes using verified, multi-field OpenRouter changes."""
    history = History(directory)
    for step in range(1, 23):
        record = {
            "id": "test/model-0",
            "name": "Router 0",
            "architecture": {"output_modalities": ["text"]},
            "pricing": {
                "prompt": f"0.{step:06d}",
                "completion": f"0.{2 * step:06d}",
                "input_cache_read": f"0.{step:07d}",
            },
        }
        models = openrouter.feed.parse(json.dumps({"data": [record]}).encode())
        history.record(Catalog(models=models, sources=[]), datetime.now(UTC))


if __name__ == "__main__":
    with TemporaryDirectory() as snapshots:
        application.DATA = Path(snapshots)
        application.transport = upstreams(previous=True)
        asyncio.run(application.collect(application.app))
        price_history(application.DATA)
        application.transport = upstreams()
        uvicorn.run(
            application.app,
            host="127.0.0.1",
            port=int(os.getenv("TEST_API_PORT", "8100")),
            access_log=False,
        )
