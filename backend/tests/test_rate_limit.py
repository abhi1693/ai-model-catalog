"""Exercise the public request path before catalog, history and MCP processing."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, text
from sqlmodel import col
from uvicorn import Config

from catalog.api import app
from catalog.api.application import lifespan
from catalog.api.client_ip import request_client
from catalog.database import CatalogRevision, database
from catalog.services.catalog_store import publish, read_catalog
from tests import startup
from tests.test_console import events
from tests.test_discovery import rpc
from tests.test_rich import Remote

BASE = "http://127.0.0.1:8100"
ORIGIN = {"origin": "http://127.0.0.1:3000"}


def test_readiness_is_independent_of_api_budgets(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_BURST", "1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_RPM", "1")
    with TestClient(app, base_url=BASE) as client:
        startup.publish(client)
        assert client.get("/readyz").status_code == 200
        assert client.get("/v1/providers.json").status_code == 200
        assert client.get("/v1/providers.json").status_code == 429
        for probe in (client.get, client.head):
            response = probe("/readyz")
            assert response.status_code == 200
            assert response.content == b""
            assert response.headers["cache-control"] == "no-store"
            assert "retry-after" not in response.headers
        assert client.post("/readyz").status_code == 429
        assert client.get("/readyz/other").status_code == 429
        assert client.get("/v1/providers.json").status_code == 429
    assert "/readyz" not in app.openapi()["paths"]


def test_readiness_requires_a_servable_catalog() -> None:
    with TestClient(app, base_url=BASE) as client:
        assert client.get("/v1/providers.json").status_code == 503
        response = client.get("/readyz")
        assert response.status_code == 503
        assert response.content == b""


@pytest.mark.anyio
async def test_readiness_samples_publication_once_per_second_and_recovers(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = 100.0
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=BASE
    ) as client:
        assert (await client.get("/readyz")).status_code == 503
        async with lifespan(app):
            await startup.synchronize()
            monkeypatch.setattr("catalog.api.application.monotonic", lambda: clock)
            assert (await client.get("/readyz")).status_code == 200
            _, original, _ = await read_catalog(None)
            assert original
            async with (await database()).begin() as db:
                await db.execute(
                    delete(CatalogRevision).where(col(CatalogRevision.id) == 1)
                )
            assert (await client.head("/readyz")).status_code == 200
            clock += 1
            assert (await client.get("/readyz")).status_code == 503
            await publish(original)
            assert (await client.get("/readyz")).status_code == 503
            clock += 1
            assert (await client.get("/readyz")).status_code == 200


def test_shared_budget_rejects_work_before_validation_and_mcp(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", "6")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "3")
    with TestClient(app, base_url=BASE) as client:
        startup.publish(client)
        preflight = {**ORIGIN, "access-control-request-method": "GET"}
        assert client.options("/v1/search", headers=preflight).is_success
        assert client.get("/v1/browse", headers={"origin": "null"}).status_code == 403
        assert client.get("/v1/search?limit=500").status_code == 422
        assert rpc(client, "tools/list")["tools"]
        assert client.head("/v1/index.json").is_success

        response = client.get(
            "/v1/model?provider=alpha&upstream_id=org/model",
            headers={**ORIGIN, "x-forwarded-for": "198.51.100.7"},
        )
        assert response.status_code == 429
        assert response.json() == {"detail": "Too many requests"}
        assert response.headers["retry-after"] == "10"
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["access-control-allow-origin"] == ORIGIN["origin"]
        assert (
            "retry-after" in response.headers["access-control-expose-headers"].lower()
        )
        assert response.headers["x-request-id"]
        assert client.post("/mcp", content=b"invalid").status_code == 429
        assert client.get("/v1/changes.rss").status_code == 429
        assert client.get("/v1/schema.json").status_code == 429
        assert client.get("/openapi.json").status_code == 429
        assert client.get("/v1/search?limit=500").status_code == 429
        assert client.head("/v1/index.json").status_code == 429
        assert client.options("/v1/search", headers=preflight).is_success
        assert client.post("/mcp", headers={"origin": "null"}).status_code == 403


def test_each_operation_declares_the_actual_rate_limit_error() -> None:
    for operation in app.openapi()["paths"].values():
        limited = operation["get"]["responses"]["429"]
        assert limited["content"]["application/json"]["schema"]["$ref"] == (
            "#/components/schemas/Error"
        )
        assert limited["content"]["application/json"]["example"] == {
            "detail": "Too many requests"
        }
        assert limited["headers"]["Retry-After"]["schema"]["minimum"] == 1


async def lookup(host: str, path: str = "/v1/browse") -> int:
    transport = httpx.ASGITransport(app=app, client=(host, 12345))
    async with httpx.AsyncClient(transport=transport, base_url=BASE) as client:
        return (await client.get(path)).status_code


@pytest.mark.anyio
async def test_peer_addresses_are_normalized_and_rejections_spare_other_clients(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", "1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_BURST", "4")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_RPM", "1")
    async with lifespan(app):
        await startup.synchronize()
        assert await lookup("192.0.2.1") == 200
        assert await lookup("::ffff:192.0.2.1") == 429
        assert await lookup("2001:db8:1:2::1") == 200
        assert await lookup("2001:db8:1:2:abcd::2") == 429
        assert await lookup("2001:db8:1:3::1") == 200
        assert await lookup("unknown") == 200
        assert await lookup("192.0.2.2") == 429


@pytest.mark.anyio
async def test_direct_and_reverse_proxy_requests_share_the_same_ip_budget_without_cf(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", "1")
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "192.0.2.20")
    server = Config("catalog.api:app", log_config=None)
    server.load()
    async with lifespan(app):
        await startup.synchronize()
        assert await lookup("203.0.113.1") == 200
        for peer in ("192.0.2.20", "203.0.113.2"):
            transport = httpx.ASGITransport(app=server.loaded_app, client=(peer, 443))
            async with httpx.AsyncClient(transport=transport, base_url=BASE) as client:
                headers = {
                    "X-Forwarded-For": "203.0.113.1",
                    "CF-Connecting-IP": "198.51.100.1",
                    "CF-IPCountry": "US",
                }
                first = await client.get("/v1/browse", headers=headers)
                assert first.status_code == (429 if peer == "192.0.2.20" else 200)
                headers["CF-Connecting-IP"] = "198.51.100.2"
                headers["X-Forwarded-For"] = "203.0.113.3"
                second = await client.get("/v1/browse", headers=headers)
                assert second.status_code == (200 if peer == "192.0.2.20" else 429)


@pytest.mark.anyio
async def test_cloudflare_headers_require_a_configured_peer(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_CF_TRUSTED_PROXIES", "192.0.2.4, 2001:db8:c::/64")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", "1")

    async def request(peer: str, ip: str, v6: str = "") -> int:
        transport = httpx.ASGITransport(app=app, client=(peer, 12345))
        headers = {"CF-Connecting-IP": ip, "X-Forwarded-For": "198.51.100.9"}
        if v6:
            headers["CF-Connecting-IPv6"] = v6
        async with httpx.AsyncClient(transport=transport, base_url=BASE) as client:
            return (await client.get("/v1/browse", headers=headers)).status_code

    async with lifespan(app):
        await startup.synchronize()
        assert await request("192.0.2.5", "203.0.113.1") == 200
        assert await request("192.0.2.5", "203.0.113.2") == 429
        assert await request("192.0.2.4", "203.0.113.1") == 200
        assert await request("192.0.2.4", "203.0.113.2") == 200
        assert await request("2001:db8:c::1", "203.0.113.1", "2001:db8:d::2") == 429
        assert await lookup("203.0.113.1") == 429
        assert await request("::ffff:192.0.2.4", "2001:db8:5::1") == 200
        assert await request("192.0.2.4", "240.0.0.1", "2001:db8:5::2") == 429
        assert await request("192.0.2.4", "240.0.0.1", "2001:db8:6::1") == 200
        assert await request("192.0.2.4", "203.0.113.4, 203.0.113.8") == 200
        assert await request("192.0.2.4", "not-an-ip") == 429
        assert await request("192.0.2.4", "2001:db8:7::1%eth0") == 429
        assert await lookup("192.0.2.4") == 429
        assert await lookup("198.51.100.9") == 200


@pytest.mark.parametrize("value", ["*", "localhost", "0.0.0.0/0", "::/0"])
def test_invalid_cloudflare_trust_cannot_enable_spoofing(
    remote: Remote, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("CATALOG_CF_TRUSTED_PROXIES", value)
    with pytest.raises(ValueError, match="CATALOG_CF_TRUSTED_PROXIES"), TestClient(app):
        pass


@pytest.mark.anyio
async def test_concurrent_clients_cannot_exceed_the_service_burst(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_BURST", "4")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_RPM", "1")
    async with lifespan(app):
        await startup.synchronize()
        results = await asyncio.gather(*(lookup(f"192.0.2.{i}") for i in range(12)))
        assert results.count(200) == 4
        assert results.count(429) == 8


def test_downloads_have_a_stricter_limit_even_with_filters(remote: Remote) -> None:
    with TestClient(app) as client:
        startup.publish(client)
        assert client.get("/v1/catalog.json").status_code == 200
        assert client.get("/v1/catalog.json?type=chat").status_code == 200
        limited = client.get("/v1/catalog.json?include=openai-codex")
        assert limited.status_code == 429
        assert limited.headers["retry-after"] == "10"
        assert client.get("/v1/index.json").status_code == 200
        assert client.get("/v1/shards/alpha.json").status_code == 200


@pytest.mark.parametrize("value", ["0", "-2", "bad", "60001"])
def test_invalid_limits_do_not_silently_remove_protection(
    remote: Remote, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", value)
    with pytest.raises(ValueError, match="CATALOG_RATE_LIMIT_RPM"), TestClient(app):
        pass


def test_refill_and_rejected_attempts_do_not_extend_the_wait(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    import psycopg

    def advance(milliseconds: int) -> None:
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            db.execute(
                "UPDATE rate_limits SET expires_at = expires_at - %s * interval '1 millisecond'",
                (milliseconds,),
            )

    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", "12")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "1")
    with TestClient(app) as client:
        startup.publish(client)
        assert client.get("/v1/browse").is_success
        advance(3750)
        assert client.get("/v1/changes").headers["retry-after"] == "2"
        advance(600)
        assert client.get("/v1/changes").headers["retry-after"] == "1"
        advance(650)
        assert client.get("/v1/changes").status_code == 200
        assert client.get("/v1/changes").headers["retry-after"] == "5"


@pytest.mark.anyio
async def test_valkey_shares_atomic_limits_across_workers(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    from uuid import uuid4

    from valkey.asyncio import Valkey

    from catalog.api import rate_limit

    url = os.getenv("CATALOG_TEST_VALKEY_URL")
    if not url:
        pytest.skip("Set CATALOG_TEST_VALKEY_URL for the Valkey integration test")
    prefix = f"catalog:{{test-{uuid4().hex}}}:"
    monkeypatch.setattr(rate_limit, "PREFIX", prefix)
    monkeypatch.setenv("VALKEY_URL", url)
    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", "6")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "3")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_BURST", "4")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_RPM", "6")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_DOWNLOAD_BURST", "1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_DOWNLOAD_RPM", "6")
    async with lifespan(app):
        await startup.synchronize()

        # Each request comes through a fresh worker.
        async def another_worker(ip: str, *, download: bool = False) -> int:
            identity = request_client({"app": app, "client": (ip, 12345)})
            rejection = await rate_limit.RateLimiter().check(identity.key, download)
            return rejection.retry_after if rejection else 0

        peer = "192.0.2.4"
        assert await another_worker(peer, download=True) == 0
        assert await another_worker("192.0.2.5", download=True) == 10
        results = await asyncio.gather(*(another_worker(peer) for _ in range(8)))
        assert results.count(0) == 2
        assert results.count(10) == 6
        assert await another_worker("192.0.2.5") == 0
        assert await another_worker("192.0.2.6") == 10

        async with Valkey.from_url(url) as cache:
            keys = [key async for key in cache.scan_iter(match=prefix + "*")]
            assert len(keys) == 5
            for key in keys:
                assert peer.encode() not in key
                assert 0 < await cache.pttl(key) <= 40_000

            # A global denial must not spend a client download token.
            await cache.pexpire(prefix + "all", 35_000)
            await cache.pexpire(prefix + "download:all", 5_000)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, client=("192.0.2.8", 12345)),
                base_url=BASE,
            ) as client:
                for _ in range(3):
                    denied = await client.get("/v1/catalog.json")
                    assert denied.status_code == 429
                    assert denied.headers["retry-after"] == "5"


@pytest.mark.anyio
async def test_churning_client_addresses_does_not_reset_the_global_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from catalog.api import rate_limit

    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_BURST", "4")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_RPM", "60")
    limiter = rate_limit.RateLimiter()
    for key in ("first", "second", "third", "fourth"):
        assert await limiter.check(key, False) is None
    rejected = await limiter.check("fifth", False)
    assert rejected and rejected.budget == "global" and rejected.retry_after == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    "failure",
    [b"-ERR private-error\r\n", b"*2\r\n:0\r\n:0\r\n"],
    ids=["outage", "invalid-reply"],
)
async def test_valkey_failure_backs_off_without_dropping_shared_protection(
    remote: Remote,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: bytes,
) -> None:
    from catalog.api import rate_limit

    clock = 100_000
    calls = 0

    async def respond(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        nonlocal calls
        while line := await reader.readline():
            fields = []
            for _ in range(int(line[1:])):
                size = int((await reader.readline())[1:])
                fields.append((await reader.readexactly(size + 2))[:-2])
            reply = b"+OK\r\n"
            if fields[0].upper().startswith(b"EVAL"):
                calls += 1
                reply = failure if calls == 1 else b"*2\r\n:2500\r\n:0\r\n"
            elif fields[0].upper() == b"GET":
                reply = b"$-1\r\n"
            writer.write(reply)
            await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(respond, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setenv("VALKEY_URL", f"valkey://127.0.0.1:{port}/0")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "2")
    monkeypatch.setattr(rate_limit, "now_ms", lambda: clock)
    async with server, lifespan(app):
        await startup.synchronize()
        assert await lookup("192.0.2.7") == 200
        assert await lookup("192.0.2.7") == 200
        assert await lookup("192.0.2.7") == 429
        assert calls == 1
        clock += 6000
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=BASE
        ) as client:
            limited = await client.get("/v1/browse")
            assert limited.status_code == 429
            assert limited.headers["retry-after"] == "3"
    records = events(capsys)
    names = [record["event"] for record in records]
    assert names.count("rate_limit.postgresql") == 1
    assert "rate_limit.recovered" in names
    assert any(
        row.get("source") == "valkey"
        and row.get("reason") == "rate_limit.exceeded"
        and row.get("retry_after") == 3
        for row in records
    )
    assert "192.0.2.7" not in str(records)


@pytest.mark.anyio
@pytest.mark.parametrize("outage", [False, True])
async def test_database_shares_limits_across_restarts_and_parallel_workers(
    monkeypatch: pytest.MonkeyPatch,
    outage: bool,
) -> None:
    from catalog.api import rate_limit
    from catalog.services.change_cache import close_cache

    if outage:
        monkeypatch.setenv("VALKEY_URL", "valkey://127.0.0.1:1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", "6")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "3")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_RPM", "6")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_BURST", "4")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_DOWNLOAD_BURST", "1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_DOWNLOAD_RPM", "6")

    async def check(client: str, download: bool = False) -> int:
        denied = await rate_limit.RateLimiter().check(client, download)
        if denied:
            assert denied.source == "postgresql"
            return denied.retry_after
        return 0

    try:
        assert await check("A", True) == 0
        assert await check("B", True) == 10
        results = await asyncio.gather(*(check("A") for _ in range(10)))
        assert results.count(0) == 2
        assert results.count(10) == 8
        assert await check("B") == 0
        assert await check("C") == 10
        async with (await database()).begin() as db:
            assert await db.scalar(text("SELECT count(*) FROM rate_limits")) == 5
            await db.execute(text("UPDATE rate_limits SET expires_at = now()"))
        assert await check("C") == 0
        async with (await database()).connect() as db:
            assert await db.scalar(text("SELECT count(*) FROM rate_limits")) == 2
    finally:
        await close_cache()
