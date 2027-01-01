import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import TypedDict

import httpx
import pytest
from fastapi.testclient import TestClient

from catalog.api import application as api
from catalog.schemas.catalog import Catalog
from catalog.schemas.discovery import Page
from catalog.sources.models_dev.parser import (
    ModelData,
    ProtocolData,
    ProviderData,
    block,
)
from catalog.sources.models_dev.pricing import RichCost
from tests import startup
from tests.postgres import corrections, execute
from tests.test_discovery import rpc


class RemoteState(TypedDict):
    version: str
    corrupt: bool


type Remote = tuple[dict[str, ProviderData], list[httpx.Request], RemoteState]


def provider(
    key: str = "alpha", model_type: str = "chat", price: str = "2"
) -> ProviderData:
    cache: dict[str, object] = {"implicit": {"min_tokens": 128}}
    return {
        "id": key,
        "name": key.title(),
        "env": ["EXAMPLE_API_KEY"],
        "doc": "https://example.org/docs",
        "models": {
            "org/model": ModelData(
                id="org/model",
                name="Example",
                description="Example description",
                type=model_type,
                canonical_id="lab/example",
                family="example",
                knowledge="2026-04",
                release_date="2026-08-01",
                last_updated="2026-08-03",
                open_weights=True,
                limit={
                    "context": 200000,
                    "input": 160000,
                    "output": 10000,
                    "request_bytes": 85000,
                    "image": {"max_per_request": 4},
                },
                modalities={
                    "input": ["text", "image/jpeg", "image/png", "application/pdf"],
                    "output": ["text"],
                },
                capabilities={
                    "reasoning": {
                        "supported": True,
                        "toggle": True,
                        "effort": ["low", "high"],
                    },
                    "tools": {"supported": True},
                    "temperature": False,
                    "top_p": True,
                    "batch": True,
                    "service_tier": ["priority"],
                    "cache": cache,
                },
                cost=RichCost(
                    text={
                        "input": {
                            "price": price,
                            "cache": {"read": "0.2", "write": {"5m": "3", "1h": "4"}},
                            "overrides": [
                                {
                                    "when": {"context": {"gt": 100000}},
                                    "price": "3",
                                    "cache": {"read": "0.30"},
                                }
                            ],
                        },
                        "output": {
                            "price": "8",
                            "overrides": [
                                {"when": {"context": {"gt": 100000}}, "price": "12"}
                            ],
                        },
                    },
                    image={"output": {"unit": "image", "price": "0.04"}},
                    web_search={"price": "10"},
                    multipliers=[
                        {"when": {"batch": {"equals": True}}, "factor": {"text": 0.5}}
                    ],
                ),
                api={
                    "responses": ProtocolData(
                        base_url="https://api.example.org/v1",
                        sdk={"aisdk": "@example/sdk"},
                        capabilities={"reasoning": {"effort": ["low"]}},
                    )
                },
                recommended_api="responses",
                experimental={
                    "modes": {
                        "fast": {"service_tier": "priority", "body": {"speed": "fast"}}
                    }
                },
            )
        },
    }


def encoded(data: object) -> bytes:
    return json.dumps(data, separators=(",", ":")).encode()


@pytest.fixture
def remote(
    monkeypatch: pytest.MonkeyPatch,
) -> Remote:
    items = {
        "alpha": provider(),
        "openai-codex": provider("openai-codex", price="0"),
        "special": provider("special", "decision"),
    }
    requests: list[httpx.Request] = []
    state: RemoteState = {"version": "v1", "corrupt": False}

    def handle(req: httpx.Request) -> httpx.Response:
        requests.append(req)
        path = req.url.path
        if req.url.host != "models.dev":
            return httpx.Response(503)
        if path == "/models.json":
            return httpx.Response(
                200,
                json={
                    "lab/example": {
                        "id": "lab/example",
                        "name": "Original",
                        "open_weights": True,
                        "license": "Apache-2.0",
                        "family": "example",
                        "weights": [
                            {"label": "Weights", "url": "https://example.org/weights"}
                        ],
                        "benchmarks": [
                            {
                                "name": "Test",
                                "score": 90,
                                "metric": "accuracy",
                                "source": "https://example.org/report",
                            }
                        ],
                    }
                },
            )
        if path.endswith("/index.json"):
            if req.headers.get("if-none-match") == state["version"]:
                return httpx.Response(304)
            return httpx.Response(
                200,
                headers={"ETag": state["version"]},
                json={
                    "version": 1,
                    "providers": {
                        key: {
                            "id": key,
                            "name": p["name"],
                            "doc": p["doc"],
                            "env": p["env"],
                            "types": [next(iter(p["models"].values()))["type"]],
                            "model_count": len(p["models"]),
                            "bytes": len(encoded(p)),
                            "hash": hashlib.sha256(encoded(p)).hexdigest()[:16],
                        }
                        for key, p in items.items()
                    },
                },
            )
        if path == "/experimental/v2.0/api.json":
            return httpx.Response(200, json=items)
        if "/providers/" in path:
            key = path.split("/")[-1].removesuffix(".json")
            return httpx.Response(
                200, content=b"{}" if state["corrupt"] else encoded(items[key])
            )
        return httpx.Response(503)

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(handle))
    return items, requests, state


@pytest.mark.usefixtures("repeated_downloads")
def test_v2_types_opt_in_and_advanced_filters(remote: Remote) -> None:
    with TestClient(api.app) as c:
        startup.publish(c)
        doc = c.get("/v1/catalog.json")
        assert doc.status_code == 200, doc.text[:100]
        assert {m["provider"] for m in doc.json()["models"]} == {"alpha", "special"}
        assert c.get("/v1/search?status=active").json()["total"] == 2
        models = c.get(
            "/v1/catalog.json?include=openai-codex,unknown&include=openai-codex&type=chat"
        ).json()["models"]
        assert {m["provider"] for m in models} == {"alpha", "openai-codex"}
        plan = next(m for m in models if m["provider"] == "openai-codex")
        assert plan["access"] == "oauth_plan" and plan["prices"] is None
        assert len(c.get("/v1/catalog.json?type=image,decision").json()["models"]) == 1
        assert c.get("/v1/search?type=decision").json()["total"] == 1
        assert c.get("/v1/browse?type=all").json()["total"] == 2
        assert (
            c.get(
                "/v1/browse?type=chat&input=image&min_context=200000&parameter=top_p&protocol=responses&open_weights=true"
            ).json()["total"]
            == 1
        )
        for query in (
            "min_context=200001",
            "parameter=temperature",
            "protocol=messages",
            "output=image",
            "input=audio",
            "type=other",
            "open_weights=false",
        ):
            assert c.get("/v1/browse?" + query).json()["total"] == 0
        card = c.get("/v1/browse").json()
        assert card["types"] == ["chat", "decision"]
        assert not card["models"][0].get("details")
        assert "benchmarks" not in json.dumps(card)


def test_rich_rates_protocol_metadata_and_canonical_facts(remote: Remote) -> None:
    with TestClient(api.app) as c:
        startup.publish(c)
        data = c.get("/v1/model?provider=alpha&upstream_id=org%2Fmodel").json()
        m = data["models"][0]
        assert m["canonical_id"] == "lab/example" and m["model_type"] == "chat"
        assert m["inputs"] == ["text", "image", "pdf"] and m["input_limit"] == 160000
        assert m["parameters"]["top_p"] and not m["parameters"]["temperature"]
        assert m["capabilities"]["tools"] and m["capabilities"]["batch"]
        assert m["reasoning_efforts"] == ["low", "high"]
        assert Decimal(m["prices"]["tiers"][0]["input"]) == 3 and Decimal(
            m["prices"]["tiers"][0]["cache_read"]
        ) == Decimal("0.30")
        assert m["prices"]["cache_write"] is None
        detail = m["details"]
        assert m["tariff"]["rates"][0]["cache"]["write"] == {"5m": "3", "1h": "4"}
        assert any(
            r["unit"] == "image" and r["quantity"] == 1 and r["price"] == "0.04"
            for r in m["tariff"]["rates"]
        )
        assert any(
            r["unit"] == "search" and r["quantity"] == 1000
            for r in m["tariff"]["rates"]
        )
        assert detail["protocols"]["responses"]["sdk"]["aisdk"] == "@example/sdk"
        assert detail["recommended_api"] == "responses" and detail["service_tiers"] == [
            "priority"
        ]
        assert detail["modes"]["fast"]["service_tier"] == "priority"
        assert m["tariff"]["multipliers"][0]["factor"]["text"] == "0.5"
        assert detail["input_formats"] == [
            "text",
            "image/jpeg",
            "image/png",
            "application/pdf",
        ]
        assert data["metadata"]["lab/example"]["license"] == "Apache-2.0"
        lab = c.get("/v1/models.json").json()["lab/example"]
        assert (
            lab["benchmarks"][0]["score"] == 90
            and lab["weights"][0]["label"] == "Weights"
        )
        assert "prices" not in lab


def test_polling_only_downloads_changed_shards_and_rejects_corruption(
    remote: Remote,
) -> None:
    items, requests, state = remote

    def read() -> Catalog:
        with TestClient(api.app) as client:
            startup.publish(client)
            response = client.get("/v1/model?provider=alpha&upstream_id=org%2Fmodel")
            return Catalog.model_validate_json(response.content)

    initial = read().models[0].prices
    assert initial is not None and initial.input == Decimal(2)
    requests.clear()
    read()
    assert any(r.headers.get("if-none-match") == "v1" for r in requests)
    assert not any(r.url.path.endswith("/api.json") for r in requests)
    requests.clear()
    items["alpha"] = provider(price="3")
    state["version"] = "v2"
    updated = read()
    prices = updated.models[0].prices
    assert prices is not None and prices.input == Decimal(3)
    assert [r.url.path for r in requests if "/providers/" in r.url.path] == [
        "/experimental/v2.0/providers/alpha.json"
    ]
    items["alpha"] = provider(price="99")
    state["version"] = "v3"
    state["corrupt"] = True
    cached = read()
    cached_prices = cached.models[0].prices
    assert cached_prices is not None and cached_prices.input == Decimal(3)
    source = next(s for s in cached.sources if s.name == "Models.dev")
    assert source.stale and source.checked_at == next(
        s.checked_at for s in updated.sources if s.name == "Models.dev"
    )


def test_direct_prices_win_without_losing_verified_metadata() -> None:
    from catalog.services.merge import enrich
    from catalog.sources.cerebras import parse as cerebras

    source = block("cerebras", provider("cerebras", price="99")).models[0]
    direct = cerebras(
        {
            "data": [
                {
                    "id": "org/model",
                    "name": "Official",
                    "pricing": {"prompt": "0.00000019", "completion": "0.0000015"},
                    "supported_parameters": {"top_p": False, "seed": True},
                }
            ]
        }
    )[0]
    result = enrich(direct, source)
    assert result.prices is not None
    assert result.prices.input == Decimal("0.19")
    assert (
        result.price_source == direct.source and result.metadata_source == source.source
    )
    assert result.tariff is not None
    assert [r.price for r in result.tariff.rates if r.modality == "text"] == [
        Decimal("0.19"),
        Decimal("1.50"),
    ]
    assert all(
        r.source == source.source for r in result.tariff.rates if r.modality != "text"
    )
    assert result.parameters["seed"] and not result.parameters["top_p"]
    assert result.details is not None
    assert (
        result.canonical_id == "lab/example" and result.details.protocols["responses"]
    )
    assert source.prices is not None
    assert source.prices.input == Decimal(99)


def test_provider_overview_is_independent_of_search_and_reports_only_public_setup_names(
    remote: Remote,
) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        page = client.get("/v1/browse?provider=alpha&q=no-such-model").json()
        assert page["total"] == 0
        summary = page["overview"]
        assert summary["name"] == "Alpha" and summary["id"] == "alpha"
        assert summary["doc"] == "https://example.org/docs" and summary["env"] == [
            "EXAMPLE_API_KEY"
        ]
        assert (
            summary["count"] == 1
            and summary["priced"] == 1
            and summary["deprecated"] == 0
        )
        assert summary["protocols"] == ["responses"] and summary["types"] == {"chat": 1}


def test_provider_directory_retains_source_alias_and_details(remote: Remote) -> None:
    providers, _, _ = remote
    providers["google"] = provider("google")
    with TestClient(api.app) as client:
        startup.publish(client)
        rows = client.get("/v1/providers.json").json()
        result = next(p for p in rows if p["id"] == "gemini")
        assert result["source_id"] == "google"
        assert (
            client.get("/v1/browse?provider=gemini").json()["overview"]["source_id"]
            == "google"
        )


def test_provider_index_hashes_are_exact_and_shards_support_conditional_get_and_head(
    remote: Remote,
) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        index = client.get("/v1/index.json")
        assert index.status_code == 200
        assert set(index.json()["providers"]) == {"alpha", "special"}
        entry = index.json()["providers"]["alpha"]
        assert entry["model_count"] == 1 and entry["types"] == ["chat"]
        assert entry["path"] == "/v1/shards/alpha.json"
        assert (
            "openai-codex"
            in client.get("/v1/index.json?include=openai-codex").json()["providers"]
        )
        shard = client.get(entry["path"])
        assert shard.json()["models"][0]["upstream_id"] == "org/model"
        assert len(shard.content) == entry["bytes"]
        assert hashlib.sha256(shard.content).hexdigest() == entry["sha256"]
        for original in (shard, index):
            url = str(original.url)
            etag = original.headers["etag"]
            head = client.head(url)
            assert head.status_code == 200 and not head.content
            assert head.headers["etag"] == etag and int(
                head.headers["content-length"]
            ) == len(original.content)
            for method in (client.get, client.head):
                cached = method(url, headers={"If-None-Match": f'"other", W/{etag}'})
                assert cached.status_code == 304 and not cached.content
                assert cached.headers["etag"] == etag
                assert (
                    method(url, headers={"If-None-Match": '"different"'}).status_code
                    == 200
                )
        assert client.get("/v1/shards/unknown.json").status_code == 404
        assert client.get("/v1/providers/alpha.json?type=image").status_code == 404


def test_shard_revisions_ignore_clock_changes_but_follow_price_corrections(
    remote: Remote,
) -> None:

    with TestClient(api.app) as client:
        startup.publish(client)
        initial = client.get("/v1/index.json").json()["providers"]
    with TestClient(api.app) as client:
        assert client.get("/v1/index.json").json()["providers"] == initial
        corrections(
            {
                "provider": "alpha",
                "upstream_id": "org/model",
                "source": "https://example.org/rates",
                "reason": "Published rate adjustment",
                "mode": "replace",
                "reviewed": "2025-01-01",
                "expires": "2099-01-01",
                "tariff": {
                    "rates": [
                        {
                            "modality": "text",
                            "direction": "input",
                            "quantity": 1000000,
                            "price": "0.80",
                        },
                        {
                            "modality": "text",
                            "direction": "output",
                            "quantity": 1000000,
                            "price": "2",
                        },
                    ]
                },
            }
        )
        changed = client.get("/v1/index.json").json()["providers"]
        assert changed["special"] == initial["special"]
        assert changed["alpha"]["sha256"] != initial["alpha"]["sha256"]
        listing = client.get("/v1/shards/alpha.json").json()["models"][0]
        assert (
            listing["prices"]["input"] == "0.80"
            and len(listing["tariff"]["rates"]) == 2
            and not listing["tariff"]["multipliers"]
        )
        execute("UPDATE corrections SET source='invalid'")
        assert client.get("/v1/index.json").status_code == 503


def test_lightweight_paths_and_available_plans_match_browse_scope(
    remote: Remote,
) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.get("/v1/paths.json").json() == {
            "alpha": ["org/model"],
            "special": ["org/model"],
        }
        for query, count in [
            ("", 2),
            ("?include=openai-codex", 3),
            ("?include=unknown", 2),
        ]:
            page = client.get("/v1/browse" + query).json()
            assert page["total"] == count
            assert page["available_plans"] == ["openai-codex"]
        assert (
            client.get(
                "/v1/browse?provider=alpha&capability=tools&q=Lab/Example"
            ).json()["total"]
            == 1
        )
        assert client.get("/v1/browse?provider=unknown").json()["total"] == 0
        assert (
            client.get("/v1/browse?provider=alpha&deprecated=true").json()["total"] == 0
        )
        assert client.get("/v1/browse?provider=alpha").json()["total"] == 1


def voice_provider() -> ProviderData:
    speech = provider("voice", "speech")
    model = speech["models"]["org/model"]
    model["cost"] = RichCost(
        text={"input": {"price": "0.60"}},
        audio={"output": {"price": "12"}},
    )
    model["modalities"] = {"input": ["text"], "output": ["audio"]}
    return speech


def test_browse_keeps_lightweight_base_rates_for_media_and_sorts_same_unit(
    remote: Remote,
) -> None:
    items, _, _ = remote
    items["voice"] = voice_provider()
    with TestClient(api.app) as client:
        startup.publish(client)
        data = client.get("/v1/browse?sort=Input").json()
        voice = data["models"][0]
        assert voice["provider"] == "voice" and voice["prices"] is None
        assert not voice.get("details")
        assert voice["base_rates"] == [
            {
                "modality": "text",
                "direction": "input",
                "price": "0.60",
                "unit": "token",
                "quantity": 1_000_000,
            },
            {
                "modality": "audio",
                "direction": "output",
                "price": "12",
                "unit": "token",
                "quantity": 1_000_000,
            },
        ]
        assert (
            client.get("/v1/browse?sort=Output&descending=true").json()["models"][0][
                "provider"
            ]
            == "voice"
        )
        assert not data["models"][1].get("base_rates")


def test_agent_search_uses_the_same_filters_and_media_rates_as_the_catalog(
    remote: Remote,
) -> None:
    items, _, _ = remote
    items["voice"] = voice_provider()
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        filters: dict[str, str | int | bool | list[str]] = {
            "input": ["text"],
            "output": ["audio"],
            "parameter": ["top_p"],
            "protocol": "responses",
            "min_context": 200000,
            "open_weights": True,
            "priced": True,
        }
        results = client.get("/v1/search", params=filters).json()
        assert results["total"] == 1 and not results["has_more"]
        row = results["results"][0]
        assert row["model_type"] == "speech" and row["access"] == "api"
        assert row["input_usd_per_million"] is None
        assert row["has_rates"]
        assert [
            (r["modality"], r["direction"], r["price"], r["quantity"])
            for r in row["base_rates"]
        ] == [
            ("text", "input", "0.60", 1000000),
            ("audio", "output", "12", 1000000),
        ]
        assert client.get("/v1/search?min_context=0").status_code == 422
        assert client.get("/v1/search?parameter=temperature").json()["total"] == 0
        assert call_mcp(client, "search_models", **filters) == results
        assert (
            call_mcp(client, "search_models", query="example", output=["video"])[
                "total"
            ]
            == 0
        )


def call_mcp(client: TestClient, name: str, **arguments: object) -> dict[str, object]:
    result = rpc(client, "tools/call", {"name": name, "arguments": arguments})
    assert not result.get("isError"), result
    content = result["structuredContent"]
    assert isinstance(content, dict)
    return content


def test_agents_can_explicitly_inspect_plan_models_without_treating_them_as_free(
    remote: Remote,
) -> None:
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        who = {"provider": "openai-codex", "upstream_id": "org/model"}
        assert call_mcp(client, "search_models", provider="openai-codex")["total"] == 0
        results = call_mcp(
            client,
            "search_models",
            include=["openai-codex"],
            type=["chat"],
            priced=False,
        )
        assert results["total"] == 1
        plan = Page.model_validate(results).results[0]
        assert plan.provider == "openai-codex" and plan.access == "oauth_plan"
        assert not plan.has_rates and not plan.base_rates
        assert (
            call_mcp(client, "get_model", **who)
            == client.get("/v1/model", params=who).json()
        )
        assert (
            call_mcp(client, "find_replacements", **who)
            == client.get("/v1/replacements", params=who).json()
        )
        ids = ["alpha/org/model", "openai-codex/org/model"]
        assert (
            call_mcp(client, "compare_models", ids=ids)
            == client.get("/v1/compare", params={"ids": ids}).json()
        )


def test_fill_missing_preserves_media_rates_and_plan_access(remote: Remote) -> None:
    items, _, _ = remote
    items["special"]["models"]["org/model"]["cost"] = RichCost(
        image={"output": {"unit": "image", "price": "0.04"}}
    )
    rule = {
        "upstream_id": "org/model",
        "source": "https://example.org/rates",
        "reason": "Temporary public token rates",
        "mode": "fill_missing",
        "reviewed": "2025-01-01",
        "expires": "2099-01-01",
        "tariff": {
            "rates": [
                {
                    "modality": "text",
                    "direction": "input",
                    "quantity": 1000000,
                    "price": "0.80",
                },
                {
                    "modality": "text",
                    "direction": "output",
                    "quantity": 1000000,
                    "price": "1.0",
                },
            ]
        },
    }
    corrections(
        {**rule, "provider": "special"},
        {**rule, "provider": "openai-codex", "mode": "replace"},
    )
    with TestClient(api.app) as client:
        startup.publish(client)
        listing = client.get("/v1/providers/special.json").json()["models"][0]
        assert listing["prices"] is None
        assert listing["tariff"]["rates"][0]["price"] == "0.04"
        plan = client.get("/v1/providers/openai-codex.json").json()["models"][0]
        assert plan["prices"] is None and not plan["has_rates"]


@pytest.mark.parametrize(
    "phase, expected", [("alpha", "preview"), ("deprecated", "deprecated")]
)
def test_provider_status_follows_the_detailed_feed(phase: str, expected: str) -> None:
    data = provider()
    data["models"]["org/model"]["status"] = phase
    (model,) = block("alpha", data).models
    assert model.status == expected
    assert model.details is not None
    assert model.details.phase == phase


def test_empty_sdk_and_explicitly_unsupported_capabilities() -> None:
    data = provider()
    raw = data["models"]["org/model"]
    raw["api"]["responses"] = ProtocolData(base_url="https://api.example.org", sdk={})
    (unknown,) = block("alpha", data).models
    assert unknown.details is not None
    protocol = unknown.details.protocols["responses"]
    assert protocol.sdk == {} and protocol.path is None
    assert "structured_outputs" not in unknown.capabilities

    raw["capabilities"]["structured_output"] = False
    (unsupported,) = block("alpha", data).models
    assert unsupported.capabilities["structured_outputs"] is False


def test_only_accept_protocols_and_ids_that_belong_to_the_listing() -> None:
    data = provider()
    with pytest.raises(ValueError, match="Provider ID mismatch"):
        block("other", data)
    model = data["models"].pop("org/model")
    with pytest.raises(ValueError, match="Empty provider"):
        block("alpha", data)
    data["models"]["org/Model"] = model
    with pytest.raises(ValueError, match="Model ID mismatch"):
        block("alpha", data)
    model["id"] = "org/Model"
    model["recommended_api"] = "unknown"
    with pytest.raises(ValueError, match="Unknown recommended API"):
        block("alpha", data)


@pytest.mark.parametrize("identifier", ["org//model", "./model", "org/../model"])
def test_provider_rejects_ambiguous_model_paths(identifier: str) -> None:
    data = provider()
    model = data["models"].pop("org/model")
    model["id"] = identifier
    data["models"][identifier] = model
    with pytest.raises(ValueError, match="Invalid model ID"):
        block("alpha", data)


def test_catalog_uses_postgres_without_runtime_files(
    remote: Remote, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    import psycopg

    monkeypatch.chdir(tmp_path)
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.get("/v1/browse").is_success
        assert client.get("/v1/changes").is_success
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        tables = {
            row[0]
            for row in db.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname=current_schema()"
            )
        }
        assert {"baseline", "events", "snapshots", "corrections"} <= tables
        assert list(db.execute("SELECT name FROM snapshots"))
        assert list(db.execute("SELECT model FROM baseline"))
    assert not list(tmp_path.iterdir())


def test_api_follows_committed_postgres_revision(remote: Remote) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        params = {"provider": "alpha", "upstream_id": "org/model"}
        original = client.get("/v1/model", params=params).json()["models"][0]["name"]
        execute("""UPDATE listings SET name='Changed in PostgreSQL'
                   WHERE provider='alpha' AND upstream_id='org/model';
                   UPDATE catalog_revision SET revision=gen_random_uuid()""")
        updated = client.get("/v1/model", params=params).json()["models"][0]
        assert updated["name"] == "Changed in PostgreSQL" != original
        execute("DELETE FROM catalog_revision")
        assert client.get("/v1/browse").status_code == 503


@pytest.mark.anyio
async def test_publication_rolls_back_a_failed_replacement_and_removes_missing_ids() -> (
    None
):
    from sqlalchemy.exc import IntegrityError

    from catalog.services.catalog_store import publish, read_catalog
    from tests.test_changes import book, sample

    original = book(sample(), sample(key="gone"))
    await publish(original)
    revision, _, _ = await read_catalog(None)
    execute(
        "ALTER TABLE listings ADD CONSTRAINT no_bad_id CHECK (upstream_id != 'bad')"
    )
    with pytest.raises(IntegrityError):
        await publish(book(sample("1"), sample(key="bad")))
    unchanged, catalog, _ = await read_catalog(None)
    assert unchanged == revision and catalog == original
    latest = book(sample("1"))
    await publish(latest)
    current, catalog, _ = await read_catalog(revision)
    assert current != revision and catalog == latest


def test_provider_icon_edit_updates_the_directory_browse_and_shards(
    remote: Remote,
) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        before = client.get("/v1/index.json").json()["providers"]["alpha"]
        execute("UPDATE providers SET icon_key='fireworks-ai' WHERE id='alpha'")
        listing = client.get("/v1/browse?provider=alpha").json()
        assert listing["overview"]["icon_key"] == "fireworks-ai"
        assert listing["models"][0]["provider_icon_key"] == "fireworks-ai"
        assert (
            next(p for p in listing["providers"] if p["id"] == "alpha")["icon_key"]
            == "fireworks-ai"
        )
        shard = client.get(before["path"])
        assert shard.json()["provider"]["icon_key"] == "fireworks-ai"
        assert hashlib.sha256(shard.content).hexdigest() != before["sha256"]
        execute("UPDATE providers SET icon_key=NULL WHERE id='alpha'")
        assert client.get("/v1/index.json").json()["providers"]["alpha"] == before
