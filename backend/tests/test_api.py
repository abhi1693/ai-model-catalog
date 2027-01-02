import asyncio
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from catalog.api import app
from tests import startup
from tests.market import MARKET_LISTINGS, market
from tests.postgres import corrections
from tests.test_rich import Remote


def test_cold_catalog_is_unavailable_not_empty() -> None:
    response = TestClient(app).get("/v1/catalog.json")
    assert response.status_code == 503
    assert response.json()["detail"]


@pytest.mark.anyio
async def test_restart_serves_committed_history_while_upstreams_are_blocked(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    from catalog.api import application as api

    started = asyncio.Event()
    stopped = asyncio.Event()
    blocked = asyncio.Event()
    cancellations: list[int] = []

    async def slow_source(request: httpx.Request) -> httpx.Response:
        started.set()
        try:
            await blocked.wait()
        finally:
            task = asyncio.current_task()
            assert task
            cancellations.append(task.cancelling())
            stopped.set()
        return httpx.Response(503)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        async with api.lifespan(app):
            await startup.synchronize()
            original = await client.get("/v1/browse")
            history = await client.get("/v1/changes?compact=true")
            assert original.status_code == history.status_code == 200
        from tests.postgres import execute

        await asyncio.to_thread(
            execute,
            "UPDATE sync_schedules SET next_run_at=now() WHERE target='@directory'",
        )
        monkeypatch.setattr(startup, "transport", httpx.MockTransport(slow_source))
        job = asyncio.create_task(startup.synchronize(automatic=True))
        async with asyncio.timeout(5), api.lifespan(app):
            await started.wait()
            assert (await client.get("/readyz")).status_code == 200
            assert (
                await client.get("/v1/changes?compact=true")
            ).json() == history.json()
            assert (await client.get("/v1/browse")).json() == original.json()
            assert not stopped.is_set()
        assert not stopped.is_set()
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
        assert stopped.is_set()
        assert set(cancellations) == {1}


def test_browser_reads_never_start_an_upstream_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    requests = []

    def collect(request: httpx.Request) -> httpx.Response:
        requests.append(request.url)
        if request.url.host == "api.cerebras.ai":
            return httpx.Response(
                200, json={"data": [{"id": "small", "name": "Small"}]}
            )
        return httpx.Response(503)

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(collect))
    with TestClient(app, base_url="http://localhost:8100") as client:
        startup.publish(client)
        after_startup = requests.copy()
        assert after_startup
        for path in (
            "/v1/browse",
            "/v1/browse?q=small",
            "/v1/browse",
            "/v1/index.json",
        ):
            response = client.get(path, headers={"Origin": "http://localhost:3000"})
            assert response.status_code == 200
        assert requests == after_startup


def test_public_snapshots_and_provider_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    def handle(request: httpx.Request) -> httpx.Response:
        if extra := market(str(request.url)):
            return extra
        if request.url.host == "openrouter.ai":
            return httpx.Response(
                200, json={"data": [{"id": "shared", "name": "Routed"}]}
            )
        if request.url.host == "platform.claude.com":
            return httpx.Response(
                200,
                text="""## Model status
| claude-old | Retired | May 6, 2025 | August 1, 2025 |
## Deprecation history
| August 1, 2025 | `claude-old` | `claude-next` |
""",
            )
        if request.url.host == "aistudio.google.com":
            return httpx.Response(
                200,
                text="""<table><thead><tr><th>Model</th><th>Release date</th><th>Shutdown date</th><th>Recommended replacement</th></tr></thead>
<tbody><tr><td>`other`</td><td></td><td>June 1, 2028</td><td>`next`</td></tr></tbody></table>""",
            )
        if request.url.host == "developers.openai.com":
            return httpx.Response(
                200,
                text="## Upcoming deprecations\n| **Jan 14, 2027** | `other` | Deprecated | `next` | Oct 14, 2026 |",
            )
        if request.url.host == "api.cerebras.ai":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "shared",
                            "name": "Shared",
                            "pricing": {
                                "prompt": "0.00000019",
                                "completion": "0.0000015",
                            },
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "openai": {
                    "name": "OpenAI",
                    "models": {
                        "shared": {
                            "id": "shared",
                            "name": "OpenAI Shared",
                            "status": "deprecated",
                        }
                    },
                }
            },
        )

    monkeypatch.setattr(
        startup, "transport", httpx.MockTransport(handle), raising=False
    )
    with TestClient(app) as client:
        startup.publish(client)
        response = client.get("/v1/catalog.json")
        assert response.status_code == 200
        payload = response.json()
        assert payload["schema_version"] == 1
        expected = MARKET_LISTINGS | {
            ("openai", "shared"),
            ("cerebras", "shared"),
            ("openrouter", "shared"),
        }
        assert sorted(
            (m["provider"], m["upstream_id"]) for m in payload["models"]
        ) == sorted(expected)
        assert all(not source["stale"] for source in payload["sources"])
        origins = {s["name"]: s["origin"] for s in payload["sources"]}
        assert origins["Models.dev"] == "third_party"
        assert origins["NanoGPT pricing"] == "official"
        assert origins["Anthropic notices"] == "official"
        assert origins["LiteLLM"] == "third_party"
        official = {
            (s["provider"], s["url"])
            for s in payload["sources"]
            if s["origin"] == "official"
        }
        for row in payload["models"]:
            if row["provider"] in {
                "abliteration-ai",
                "aimlapi",
                "amazon-polly",
                "assemblyai",
                "assemblyai-llm-gateway",
                "chutes",
                "coralbricks",
                "inferenceapis",
                "llmgateway-providers",
                "lyceum",
                "meta",
                "minimax",
                "moonshotai",
                "morph",
                "nearai",
                "neuralwatt",
                "openinfer",
                "ovhcloud",
                "perplexity-agent",
                "perplexity-orchestrator",
                "prime",
                "sambanova",
                "subq",
                "voyage",
                "xiaomi",
                "zai",
            }:
                assert (row["provider"], row["price_source"]) in official
        flex = next(
            m
            for m in payload["models"]
            if m["provider"] == "neuralwatt" and m["upstream_id"] == "qwen-3.8-27b-flex"
        )
        assert flex["listed_prices"]["input"] == "0.2925"
        reference = client.get(
            "/v1/search?provider=neuralwatt&q=qwen-3.8-27b-flex"
        ).json()["results"]
        assert len(reference) == 1 and reference[0]["pricing_status"] == "variable"
        assert (
            reference[0]["input_usd_per_million"] is None
            and not reference[0]["has_rates"]
        )
        reported = client.get("/v1/search?provider=aimlapi&q=hy4.1-flash").json()[
            "results"
        ]
        assert (
            len(reported) == 1 and reported[0]["variable_reason"] == "provider_reported"
        )
        assert (
            not reported[0]["has_rates"]
            and reported[0]["input_usd_per_million"] is None
        )
        for path in ["/v1/index.json", "/v1/browse"]:
            sources = client.get(path).json()["sources"]
            assert {s["name"]: s["origin"] for s in sources} == origins
        estimate = client.get(
            "/v1/estimate?provider=nano-gpt&upstream_id=sample/rapid"
            "&input_tokens=250000&output_tokens=1000"
        )
        assert estimate.status_code == 200
        assert Decimal(estimate.json()["total"]) == Decimal("1.018")
        checked = {s["url"]: s for s in estimate.json()["sources"]}
        primary = checked[estimate.json()["lines"][0]["source"]]
        assert primary["origin"] == "official"
        assert primary["provider"] == "nano-gpt"
        assert primary["checked_at"] and not primary["stale"]
        url = "/v1/browse?status=active&limit=50"
        active = client.get(url).json()
        assert "active" in active["statuses"] and "listed" not in active["statuses"]
        rows = active["models"]
        for offset in range(50, active["total"], 50):
            rows.extend(client.get(f"{url}&offset={offset}").json()["models"])
        assert len(rows) == active["total"]
        assert {m["status"] for m in rows} == {"active"}
        assert {"cerebras", "openrouter", "vercel"} <= {m["provider"] for m in rows}
        assert sorted((m["provider"], m["upstream_id"]) for m in rows) == sorted(
            (m["provider"], m["upstream_id"])
            for m in payload["models"]
            if m["status"] == "active"
        )
        assert client.get("/v1/browse?status=listed").status_code == 422
        assert client.get("/v1/search?status=listed").status_code == 422
        models = client.get("/v1/providers/cerebras.json").json()["models"]
        assert len(models) == 1
        assert Decimal(models[0]["prices"]["input"]) == Decimal("0.19")
        assert client.get("/v1/providers/missing.json").status_code == 404
        deprecated = client.get("/v1/deprecations.json").json()["models"]
        assert {m["provider"] for m in deprecated} == {
            "abliteration-ai",
            "lyceum",
            "ovhcloud",
            "openai",
            "mistral",
            "voyage",
            "perplexity-agent",
            "perplexity-orchestrator",
        }
        assert {m["upstream_id"] for m in deprecated if m["provider"] == "mistral"} == {
            "mistral-medium-3-5",
            "older-latest",
            "voxtral-mini-2602",
            "voxtral-mini-tts-2603",
        }

    monkeypatch.setattr(
        startup,
        "transport",
        httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})),
    )
    with TestClient(app) as client:
        startup.publish(client)
        fallback = client.get("/v1/catalog.json").json()
        assert fallback["models"] == payload["models"]
        assert all(source["stale"] for source in fallback["sources"])
        assert {s["name"]: s["origin"] for s in fallback["sources"]} == origins
        assert [s["checked_at"] for s in fallback["sources"]] == [
            s["checked_at"] for s in payload["sources"]
        ]


def test_documented_price_correction_is_scoped_and_auditable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    rule = {
        "provider": "cerebras",
        "upstream_id": "shared",
        "source": "https://example.org/pricing",
        "mode": "fill_missing",
        "reviewed": "2026-01-10",
        "expires": "2099-01-01",
        "reason": "Missing public token rates",
        "tariff": {
            "rates": [
                {
                    "modality": "text",
                    "direction": "input",
                    "quantity": 1000000,
                    "price": "0.19",
                },
                {
                    "modality": "text",
                    "direction": "output",
                    "quantity": 1000000,
                    "price": "1.50",
                },
            ]
        },
    }
    corrections(rule)
    listing: dict[str, object] = {"id": "shared", "name": "Shared"}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.cerebras.ai":
            return httpx.Response(200, json={"data": [listing]})
        return httpx.Response(
            200, json={"openai": {"name": "OpenAI", "models": {"shared": listing}}}
        )

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(handle))
    with TestClient(app) as client:
        startup.publish(client)
        model = client.get("/v1/providers/cerebras.json").json()["models"][0]
        assert model["prices"] is not None
        assert (
            model["prices"]["input"] == "0.19" and model["prices"]["output"] == "1.50"
        )
        assert model["price_source"] == rule["source"]
        assert model["price_review"]["expires"] == "2099-01-01"
        assert (
            client.get("/v1/providers/openai.json").json()["models"][0]["prices"]
            is None
        )

    listing["pricing"] = {"prompt": "0.000001", "completion": "0.000002"}
    with TestClient(app) as client:
        startup.publish(client)
        model = client.get("/v1/providers/cerebras.json").json()["models"][0]
        assert Decimal(model["prices"]["output"]) == 2
        assert model["price_review"] is None

    corrections({**rule, "mode": "replace", "expires": "2026-01-11"})
    with TestClient(app) as client:
        startup.publish(client)
        model = client.get("/v1/providers/cerebras.json").json()["models"][0]
        assert Decimal(model["prices"]["output"]) == 2
        assert model["price_review"] is None


def test_openrouter_expiration_and_variable_token_pricing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host != "openrouter.ai":
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "org/model",
                        "name": "Example",
                        "expiration_date": "2099-01-02",
                        "context_length": 200000,
                        "top_provider": {"max_completion_tokens": 2048},
                        "architecture": {
                            "input_modalities": ["text", "image"],
                            "output_modalities": ["text"],
                        },
                        "supported_parameters": ["seed", "tools", "top_p"],
                        "pricing": {
                            "prompt": "0.000001",
                            "completion": "0.000005",
                            "input_cache_read": "0.0000001",
                        },
                    },
                    {
                        "id": "openrouter/auto",
                        "name": "Auto",
                        "pricing": {"prompt": "-1", "completion": "-1"},
                    },
                ]
            },
        )

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(handle))
    with TestClient(app) as client:
        startup.publish(client)
        response = client.get("/v1/providers/openrouter.json")
        assert response.status_code == 200
        first, auto = response.json()["models"]
        assert first["upstream_id"] == "org/model"
        assert first["parameters"]["seed"] and first["capabilities"]["tools"]
        assert Decimal(first["prices"]["cache_read"]) == Decimal("0.1")
        assert first["context"] == 200000 and first["output_limit"] == 2048
        assert auto["prices"] is None
        expired = client.get("/v1/deprecations.json").json()["models"]
        assert [m["retirement"] for m in expired] == ["2099-01-02"]


def test_deprecation_notice_only_attaches_to_exact_offering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "developers.openai.com":
            return httpx.Response(
                200,
                text="""## Upcoming deprecations
| Shutdown date | Affected model | Status | Recommended replacement | Notice date |
| --- | --- | --- | --- | --- |
| **Feb 10, 2027** | <a id="notice"></a>`old`, `old-snapshot` | Deprecated | `new` or `new-fast` | Nov 10, 2026 |
## Feature and endpoint deprecations
| **Jan 14, 2027** | `unrelated` | Deprecated | `other` | Oct 10, 2026 |
""",
            )
        if request.url.host == "models.dev":
            rows = {
                key: {"id": key, "name": key}
                for key in ("old", "old-snapshot", "old-mini", "unrelated")
            }
            return httpx.Response(
                200,
                json={
                    key: {"name": key, "models": rows}
                    for key in ("openai", "anthropic")
                },
            )
        return httpx.Response(503)

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(handle))
    with TestClient(app) as client:
        startup.publish(client)
        results = client.get("/v1/deprecations.json").json()["models"]
        assert [i["upstream_id"] for i in results] == ["old", "old-snapshot"]
        for item in results:
            assert item["provider"] == "openai"
            assert item["replacements"] == ["new", "new-fast"]
            assert item["retirement"] == "2027-02-10"
            assert (
                item["notice_source"]
                == "https://developers.openai.com/api/docs/deprecations"
            )
