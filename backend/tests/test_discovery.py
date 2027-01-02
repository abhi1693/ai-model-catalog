from collections.abc import Iterator, Mapping

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import types

from catalog.api import application as api
from catalog.api.origins import local_address
from catalog.schemas.catalog import Catalog, ReplacementInfo
from catalog.schemas.discovery import Page
from tests import startup


@pytest.fixture
def client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.cerebras.ai":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "org/model",
                            "name": "Example",
                            "preview": True,
                            "pricing": {
                                "prompt": "0.00000019",
                                "completion": "0.0000015",
                            },
                            "capabilities": {"tools": True, "vision": False},
                            "supported_parameters": {"seed": True},
                        },
                        {"id": "other", "name": "Example Two", "deprecated": True},
                    ]
                },
            )
        return httpx.Response(503)

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(handle))
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as test_client:
        startup.publish(test_client)
        yield test_client


def test_search_and_provider_lookup(client: TestClient) -> None:
    response = client.get("/v1/search", params={"q": "Example", "limit": 1})
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 2 and page["has_more"] and len(page["results"]) == 1
    assert page["results"][0]["upstream_id"] == "org/model"
    assert client.get("/v1/search?capability=vision").json()["total"] == 0
    assert (
        client.get("/v1/search?provider=cerebras&capability=tools").json()["total"] == 1
    )
    assert client.get("/v1/search?limit=500").status_code == 422
    assert (
        client.get("/v1/search?status=deprecated").json()["results"][0]["upstream_id"]
        == "other"
    )
    model = client.get("/v1/model?provider=cerebras&upstream_id=org%2Fmodel").json()
    assert model["models"][0]["parameters"]["seed"]
    assert [s["name"] for s in model["sources"]] == ["Cerebras"]
    assert (
        client.get("/v1/model?provider=openai&upstream_id=org%2Fmodel").status_code
        == 404
    )
    assert client.get("/v1/providers.json").json()[0]["count"] == 2
    assert "models" in client.get("/v1/schema.json").json()["properties"]


def rpc(
    client: TestClient, method: str, params: Mapping[str, object] | None = None
) -> dict[str, object]:
    response = client.post(
        "/mcp",
        headers={"Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
    )
    assert response.status_code == 200, response.text[:300]
    return types.JSONRPCResponse.model_validate_json(response.content).result


def test_each_mcp_tool_discloses_hosted_terms_without_initialization(
    client: TestClient,
) -> None:
    tools = types.ListToolsResult.model_validate(rpc(client, "tools/list")).tools
    info = client.get("/openapi.json").json()["info"]
    expected = f"{info['description']} See {info['termsOfService']}"
    assert "free" in expected and "paid agreement" in expected
    assert "desk.abhimanyu@gmail.com" in expected
    assert "permanent ban" in expected
    assert tools
    for tool in tools:
        assert tool.description, tool.name
        guidance, _, notice = tool.description.partition("\n\n")
        assert guidance.strip(), tool.name
        assert notice == expected, tool.name


def test_agent_calls(client: TestClient) -> None:
    tools = types.ListToolsResult.model_validate(rpc(client, "tools/list")).tools
    assert {t.name for t in tools} == {
        "search_models",
        "get_model",
        "find_replacements",
        "compare_models",
        "estimate_cost",
        "list_changes",
    }
    assert all(
        t.annotations is not None and t.annotations.read_only_hint for t in tools
    )

    def call(name: str, **arguments: object) -> types.CallToolResult:
        response = rpc(client, "tools/call", {"name": name, "arguments": arguments})
        return types.CallToolResult.model_validate(response)

    search = call("search_models", query="example", limit=1)
    found = Page.model_validate(search.structured_content)
    assert found.total == 2 and found.has_more
    result = call("get_model", provider="cerebras", upstream_id="org/model")
    prices = Catalog.model_validate(result.structured_content).models[0].prices
    assert prices is not None and prices.input
    assert call("get_model", provider="other", upstream_id="org/model").is_error
    assert call("search_models", limit=500).is_error
    info = call("find_replacements", provider="cerebras", upstream_id="other")
    assert ReplacementInfo.model_validate(info.structured_content).replacements == []
    comparison = call("compare_models", ids=["cerebras/org/model", "cerebras/other"])
    assert len(Catalog.model_validate(comparison.structured_content).models) == 2
    assert rpc(client, "resources/list")["resources"]
    assert rpc(client, "prompts/list")["prompts"]
    assert (
        client.post(
            "/mcp",
            headers={
                "Origin": "https://unrelated.example",
                "Accept": "application/json, text/event-stream",
            },
            json={},
        ).status_code
        == 403
    )


def test_identity_matches_discovery_and_read_only_tools(client: TestClient) -> None:
    result = rpc(
        client,
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    )
    initialized = types.InitializeResult.model_validate(result)
    server = initialized.server_info
    assert server.name == "io.github.abhi1693/ai-model-catalog"
    assert server.version == "1.0.0"
    assert initialized.instructions
    assert "https://models.wardnai.dev/legal/terms" in initialized.instructions
    assert "commercial" in initialized.instructions.lower()


def test_api_clients_can_find_the_hosted_terms_and_contact(client: TestClient) -> None:
    info = client.get("/openapi.json").json()["info"]
    assert info["termsOfService"] == "https://models.wardnai.dev/legal/terms"
    assert info["contact"]["name"] == "WardnAI"
    assert info["contact"]["email"] == "desk.abhimanyu@gmail.com"
    assert "commercial" in info["description"].lower()


def test_comparison_and_replacement_lookups_share_agent_results(
    client: TestClient,
) -> None:
    ids = ["cerebras/org/model", "cerebras/other"]
    response = client.get("/v1/compare", params={"ids": ids})
    assert response.status_code == 200
    offer = response.json()
    assert [m["upstream_id"] for m in offer["models"]] == ["org/model", "other"]
    assert offer["models"][0]["prices"]["input"] == "0.19000000"
    assert offer["models"][1]["prices"] is None
    compare = rpc(
        client, "tools/call", {"name": "compare_models", "arguments": {"ids": ids}}
    )["structuredContent"]
    assert compare == offer
    for invalid in (ids[:1], ids * 3):
        assert client.get("/v1/compare", params={"ids": invalid}).status_code == 422
    assert (
        client.get("/v1/compare", params={"ids": ids + ["no/such"]}).status_code == 404
    )
    key = {"provider": "cerebras", "upstream_id": "other"}
    info = client.get("/v1/replacements", params=key).json()
    assert info["status"] == "deprecated" and info["replacements"] == []
    assert info["sources"][0]["name"] == "Cerebras"
    assert (
        info
        == rpc(client, "tools/call", {"name": "find_replacements", "arguments": key})[
            "structuredContent"
        ]
    )
    assert (
        client.get("/v1/replacements?provider=unknown&upstream_id=other").status_code
        == 404
    )


def test_browse_is_bounded_and_filters_before_pagination(client: TestClient) -> None:
    page = client.get("/v1/browse?limit=1").json()
    assert page["total"] == 2
    assert len(page["models"]) == 1
    assert page["models"][0]["upstream_id"] == "org/model"
    assert page["providers"] == [{"id": "cerebras", "name": "Cerebras", "count": 2}]
    assert "tools" in page["capabilities"] and "vision" not in page["capabilities"]
    assert set(page["statuses"]) == {"preview", "deprecated"}
    assert (
        client.get("/v1/browse?limit=1&offset=1").json()["models"][0]["upstream_id"]
        == "other"
    )
    assert client.get("/v1/browse?limit=51").status_code == 422
    assert client.get("/v1/browse?sort=not-a-column").status_code == 422
    assert (
        client.get("/v1/browse?capability=vision&capability=tools").json()["total"] == 0
    )
    assert (
        client.get("/v1/browse?capability=tools&provider=cerebras").json()["total"] == 1
    )
    assert client.get("/v1/browse?q=org%2Fmodel&provider=other").json()["total"] == 0
    assert client.get("/v1/browse?status=preview").json()["total"] == 1
    assert (
        client.get("/v1/browse?deprecated=true").json()["models"][0]["upstream_id"]
        == "other"
    )
    for descending in ("true", "false"):
        rows = client.get(f"/v1/browse?sort=Input&descending={descending}").json()[
            "models"
        ]
        assert rows[0]["upstream_id"] == "org/model" and rows[1]["prices"] is None
    assert (
        client.get("/v1/browse?sort=Model&descending=true").json()["models"][0][
            "upstream_id"
        ]
        == "other"
    )


def test_mcp_matches_the_requested_browser_origin_without_fixed_ports(
    client: TestClient,
) -> None:
    def call(authority: str, origin: str, **headers: str) -> int:
        return client.post(
            "/mcp",
            headers={
                "accept": "application/json, text/event-stream",
                "host": authority,
                "origin": origin,
                **headers,
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        ).status_code

    assert call("localhost:49152", "http://localhost:49152") == 200
    assert call("127.0.0.1:8100", "http://localhost:3000") == 403
    for host in ("localhost", "127.0.0.1", "172.19.4.5"):
        assert call(f"{host}:8100", f"http://{host}:3000") == 200
        assert (
            call(
                host + ":8100",
                "http://192.168.42.16:3000",
                **{"x-forwarded-host": "192.168.42.16:3000"},
            )
            == 403
        )
    assert call("unrelated.example", "http://unrelated.example") != 200
    for host in (
        "10.foo.example",
        "192.168.1.1.evil",
        "203.0.113.1",
        "169.254.1.1",
        "192.168.1.1:65536",
    ):
        assert call(host, f"http://{host}") == 403


def test_native_mcp_still_validates_the_host_and_browser_origin(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_SITE_URL", "https://catalog.example.org/")
    monkeypatch.setenv("CATALOG_API", "https://api.example.org/")
    headers = {"Accept": "application/json, text/event-stream"}
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    for host, origin, expected in [
        ("api.example.org", None, 200),
        ("unrelated.example", None, 403),
        ("api.example.org", "https://catalog.example.org", 200),
        ("api.example.org", "https://unrelated.example", 403),
        ("unrelated.example", "https://catalog.example.org", 403),
    ]:
        request_headers = {**headers, "host": host}
        if origin is not None:
            request_headers["origin"] = origin
        response = client.post("/mcp", headers=request_headers, json=payload)
        assert response.status_code == expected


@pytest.mark.parametrize("port", [3000, 3100, 8100])
def test_lan_origins_match_the_api_transport(client: TestClient, port: int) -> None:
    path = "https://192.168.42.16:8100/v1/search"
    origin = f"https://192.168.42.16:{port}"
    valid = client.get(path, headers={"origin": origin})
    assert valid.status_code == 200
    assert valid.headers["access-control-allow-origin"] == origin
    for denied in (
        origin.replace("https:", "http:"),
        origin + "/",
        origin + "?",
        origin + "#",
        origin + "@unrelated.example",
        origin.replace("192.168.", "other@192.168."),
    ):
        response = client.get(path, headers={"origin": denied})
        assert response.status_code == 403
        assert "access-control-allow-origin" not in response.headers


def test_docs_can_read_catalog_data_without_granting_mcp_access(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = "/v1/search"
    local = {"host": "192.168.42.16:8100", "origin": "http://192.168.42.16:3100"}
    assert client.get(path, headers=local).status_code == 200
    assert (
        client.get(path, headers={**local, "host": "192.168.42.17:8100"}).status_code
        == 403
    )
    assert client.post("/mcp", headers=local).status_code == 403
    monkeypatch.setenv("CATALOG_SITE_URL", "https://models.wardnai.dev")
    monkeypatch.setenv("CATALOG_API", "https://models-api.wardnai.dev")
    monkeypatch.setenv("CATALOG_DOCS_URL", "https://docs.wardnai.dev/models/")
    docs = {"host": "models-api.wardnai.dev", "origin": "https://docs.wardnai.dev"}
    result = client.get(path, headers=docs)
    assert result.status_code == 200
    assert result.headers["access-control-allow-origin"] == docs["origin"]
    assert client.options(
        path, headers={**docs, "access-control-request-method": "GET"}
    ).is_success
    assert not client.options(
        path, headers={**docs, "access-control-request-method": "POST"}
    ).is_success
    assert client.post(path, headers=docs).status_code == 403
    assert client.post("/mcp", headers=docs).status_code == 403
    for denied in [
        local,
        {**docs, "origin": "https://docs.wardnai.dev.evil.test"},
        {**docs, "origin": "https://docs.wardnai.dev:8443"},
    ]:
        assert client.get(path, headers=denied).status_code == 403
    monkeypatch.setenv("CATALOG_DOCS_URL", "https://docs.wardnai.dev:443/collections")
    assert client.get(path, headers=docs).status_code == 200
    monkeypatch.setenv("CATALOG_DOCS_URL", "https://test@docs.wardnai.dev/")
    assert client.get(path, headers=docs).status_code == 403
    monkeypatch.setenv("CATALOG_DOCS_URL", "https://docs.wardnai.dev:bad/")
    assert client.get(path, headers=docs).status_code == 403


def test_browser_cors_uses_the_requested_host_and_exposes_revalidation_headers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = "/v1/index.json"
    site = "http://192.168.42.16:3000"
    headers = {"host": "192.168.42.16:8100", "origin": site}
    valid = client.get(path, headers=headers)
    assert valid.status_code == 200
    assert valid.headers["access-control-allow-origin"] == site
    assert "etag" in valid.headers["access-control-expose-headers"].lower()
    assert "origin" in valid.headers["vary"].lower()
    preflight = client.options(
        path,
        headers={
            **headers,
            "access-control-request-method": "GET",
            "access-control-request-headers": "if-none-match",
        },
    )
    assert preflight.is_success
    assert preflight.headers["access-control-allow-origin"] == site
    for source in (
        "null",
        "http://192.168.42.17:3000",
        "http://192.168.42.16:3001",
        "https://other.test",
    ):
        denied = client.get(path, headers={**headers, "origin": source})
        assert "access-control-allow-origin" not in denied.headers
    monkeypatch.setenv("CATALOG_SITE_URL", "https://catalog.example.org/")
    allowed = client.get(path, headers={"origin": "https://catalog.example.org"})
    assert (
        allowed.headers["access-control-allow-origin"] == "https://catalog.example.org"
    )
    assert (
        "access-control-allow-origin" not in client.get(path, headers=headers).headers
    )


@pytest.mark.parametrize(
    "host",
    [
        "10.0.0.0",
        "10.255.255.255",
        "172.16.0.0",
        "172.31.255.255",
        "192.168.0.0",
        "192.168.255.255",
    ],
)
def test_allow_exact_lan_network_boundaries(host: str) -> None:
    assert local_address(host + ":3000") == host


@pytest.mark.parametrize(
    "host",
    [
        "0.0.0.0",
        "11.0.0.0",
        "172.15.255.255",
        "172.32.0.0",
        "192.169.0.0",
        "169.254.1.1",
        "100.64.0.1",
    ],
)
def test_reject_addresses_outside_the_lan_ranges(host: str) -> None:
    assert local_address(host + ":3000") is None


def test_removed_offerings_keep_their_exact_replacement_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from catalog.sources.documents import mistral
    from catalog.sources.notices import groq, together
    from tests.notice_fixtures import GROQ, MISTRAL, TOGETHER

    documents = {
        groq.feed.document_url: GROQ,
        together.feed.document_url: TOGETHER,
        mistral.URL: MISTRAL,
    }

    def handle(request: httpx.Request) -> httpx.Response:
        content = documents.get(str(request.url))
        return httpx.Response(200, text=content) if content else httpx.Response(503)

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(handle))
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        records: list[tuple[str, str, str, list[str], str]] = [
            ("groq", "org/old", "2025-08-16", ["org/new", "alt/model"], groq.URL),
            ("mistral", "gone", "2025-06-01", [], mistral.URL),
            ("together", "Lab/Old", "2025-09-15", [], together.URL),
            ("together", "Lab/Next", "2099-09-10", ["Lab/Current"], together.URL),
        ]
        for provider, key, retired, alternatives, source in records:
            params = {"provider": provider, "upstream_id": key}
            lookup = client.get("/v1/replacements", params=params)
            assert lookup.status_code == 200, lookup.text
            body = lookup.json()
            assert body["retirement"] == retired
            assert body["status"] == ("deprecated" if key == "Lab/Next" else "retired")
            assert body["replacements"] == alternatives
            assert body["notice_source"] == source
            assert [s["url"] for s in body["sources"]] == [source]
            assert (
                rpc(
                    client,
                    "tools/call",
                    {"name": "find_replacements", "arguments": params},
                )["structuredContent"]
                == body
            )
            assert client.get("/v1/model", params=params).status_code == 404
            assert (
                client.get(
                    "/v1/search", params={"provider": provider, "q": key}
                ).json()["total"]
                == 0
            )
        for provider, key in (("groq", "org/OLD"), ("together", "org/old")):
            assert (
                client.get(
                    "/v1/replacements",
                    params={"provider": provider, "upstream_id": key},
                ).status_code
                == 404
            )
        assert "removed_notices" not in client.get("/v1/catalog.json").json()
        assert (
            "removed_notices" not in client.get("/v1/schema.json").json()["properties"]
        )


def test_compose_site_port_controls_browser_access_and_feed_links(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_DEV_SITE_PORT", "3200")
    host = "192.168.42.16:8100"
    site = "http://192.168.42.16:3200"
    path = "/v1/changes.rss"
    feed = client.get(path, headers={"host": host, "origin": site})
    assert feed.status_code == 200
    assert site in feed.text
    old = {"host": host, "origin": "http://192.168.42.16:3000"}
    assert client.get(path, headers=old).status_code == 403
