"""Serve the real catalog for Playwright with fixed upstream HTTP responses."""

import asyncio
import hashlib
import json
import os
import signal
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Unpack

import httpx
import uvicorn

from catalog.api import application
from catalog.database import close_database
from catalog.schemas.catalog import Catalog
from catalog.services.catalog_store import publish
from catalog.services.collection import collect
from catalog.services.history import History
from catalog.services.refresh import refresh
from catalog.sources import cerebras, openrouter
from catalog.sources.models_dev import endpoints
from catalog.sources.models_dev.parser import (
    Capabilities,
    ModelData,
    ModelOptions,
    ProtocolData,
    ProviderData,
)
from catalog.sources.notices import anthropic, gemini, openai
from tests.market import market
from tests.notice_fixtures import CLAUDE, GOOGLE
from tests.postgres import migrate, postgres

CHAT = "chat-completions"
GPT_OSS = "openai/gpt-oss-120b"
BATCH: dict[str, object] = {"when": {"batch": {"equals": True}}, "factor": 0.5}
LARGE = {"context": {"gt": 272000}}
OPENAI = ProtocolData(base_url="https://api.openai.com/v1", sdk={})


def model(
    key: str,
    name: str,
    *,
    kind: str = "chat",
    vision: bool = False,
    tools: bool = True,
    output: str = "text",
    api: dict[str, ProtocolData] | None = None,
    recommended_api: str = CHAT,
    capabilities: Capabilities | None = None,
    **fields: Unpack[ModelOptions],
) -> ModelData:
    if capabilities is None:
        capabilities = Capabilities(
            tools={"supported": tools},
            reasoning={"supported": True, "effort": ["low", "high", "max"]},
            structured_output=True,
            temperature=True,
        )
    if api is None:
        api = {CHAT: ProtocolData(base_url="https://example.org/v1", sdk={})}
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
        "capabilities": capabilities,
        "recommended_api": recommended_api,
        "api": api,
        **fields,
    }


def provider(
    key: str,
    name: str,
    *models: ModelData,
    doc: str = "https://example.org/docs",
    env: Sequence[str] = (),
) -> ProviderData:
    return {
        "id": key,
        "name": name,
        "doc": doc,
        "env": list(env),
        "models": {item["id"]: item for item in models},
    }


def directory() -> dict[str, ProviderData]:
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
            CHAT: ProtocolData(
                base_url="https://api.cerebras.ai/v1",
                sdk={"aisdk": "@ai-sdk/cerebras"},
                capabilities={
                    "json_mode": True,
                    "tools": {"choice": ["auto", "none", "required", "tool"]},
                },
            )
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


def index_entry(item: ProviderData) -> dict[str, object]:
    body = json.dumps(item).encode()
    models = item["models"]
    return {
        "id": item["id"],
        "name": item["name"],
        "env": item["env"],
        "doc": item["doc"],
        "types": sorted({row["type"] for row in models.values()}),
        "model_count": len(models),
        "bytes": len(body),
        "hash": hashlib.sha256(body).hexdigest()[:16],
    }


def upstreams(*, previous: bool = False) -> httpx.MockTransport:
    providers = directory()
    entries = {key: index_entry(item) for key, item in providers.items()}
    feeds = {
        endpoints.INDEX + endpoints.INCLUDE: {"version": 1, "providers": entries},
        endpoints.CATALOG + endpoints.INCLUDE: providers,
        endpoints.LABS: {
            GPT_OSS: {
                "id": GPT_OSS,
                "name": "GPT OSS",
                "weights": [
                    {
                        "url": "https://example.org/weights/nvfp4",
                        "label": "Hugging Face (NVFP4)",
                        "quantization": "nvfp4",
                    },
                    {
                        "url": "https://example.org/weights/mxfp8",
                        "label": "Hugging Face (MXFP8)",
                        "quantization": "mxfp8",
                    },
                ],
                "links": [
                    {"url": "https://example.org/card", "type": "model_card"},
                    {"url": "https://example.org/news", "type": "announcement"},
                ],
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
                    "capabilities": {"tools": True, "vision": True, "citations": True},
                    "supported_parameters": {"max_completion_tokens": True},
                },
                {
                    "id": "gpt-oss-120b",
                    "name": "OpenAI GPT OSS",
                    "pricing": {
                        "prompt": "0.0000005" if previous else "0.00000035",
                        "completion": "0.00000075",
                    },
                },
            ]
        },
        # Keep more than a full page of results without storing a downloaded catalog.
        openrouter.URL: {
            "data": [
                {"id": f"test/model-{i}", "name": f"Router {i}"} for i in range(18)
            ]
            + [
                {
                    "id": "lab/scale",
                    "name": "Video upscale",
                    "architecture": {"output_modalities": ["video"]},
                },
                {
                    "id": "lab/partial",
                    "name": "Text with priced media",
                    "architecture": {
                        "input_modalities": ["text", "image"],
                        "output_modalities": ["text"],
                    },
                    "pricing": {"image": "0.02", "web_search": "0.004"},
                },
                {
                    "id": "lab/auto",
                    "name": "Auto route",
                    "architecture": {"output_modalities": ["text"]},
                    "pricing": {"prompt": "-1", "completion": "-1"},
                },
                {"id": "test/model:batch", "name": "Router Batch"},
                {"id": "test/model%3Abatch", "name": "Router Literal Percent"},
            ]
        },
    }

    def respond(request: httpx.Request) -> httpx.Response:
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
        if extra := market(url, previous=previous):
            return extra
        if url not in feeds:
            raise AssertionError(f"Unexpected upstream request to {url}")
        return httpx.Response(200, json=feeds[url])

    return httpx.MockTransport(respond)


async def price_history() -> None:
    """Exercise both cursor sizes using verified, multi-field OpenRouter changes."""
    history = History()
    for step in range(1, 23):
        record = {
            "id": "test/model-0",
            "name": "test/model-0",
            "architecture": {"output_modalities": ["text"]},
            "pricing": {
                "prompt": f"0.{step:06d}",
                "completion": f"0.{2 * step:06d}",
                "input_cache_read": f"0.{step:07d}",
            },
        }
        models = openrouter.feed.parse(json.dumps({"data": [record]}).encode())
        await history.record(Catalog(models=models, sources=[]), datetime.now(UTC))


if __name__ == "__main__":
    with postgres() as url:
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)

        for name in tuple(os.environ):
            if name.startswith("VALKEY_"):
                del os.environ[name]
        # All parallel browsers, server renders and docs examples use one IP.
        os.environ.setdefault("CATALOG_RATE_LIMIT_RPM", "3000")
        os.environ.setdefault("CATALOG_RATE_LIMIT_BURST", "100")
        os.environ.setdefault("CATALOG_RATE_LIMIT_DOWNLOAD_BURST", "5")

        async def seed() -> None:
            initial = await refresh(upstreams(previous=True))
            await publish(initial)
            await History().record(initial, datetime.now(UTC))
            await price_history()
            await collect(manual=True, transport=upstreams())
            await close_database()

        migrate()
        asyncio.run(seed())

        # Uvicorn replays SIGTERM after its graceful shutdown. Let the temporary
        # PostgreSQL context stop the child process before this interpreter exits.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        uvicorn.run(
            application.app,
            host="127.0.0.1",
            port=int(os.getenv("TEST_API_PORT", "8100")),
            access_log=False,
        )
