"""Check actual console output with a real app lifespan and no telemetry exporter."""

import asyncio
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import TypedDict

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from catalog.api import application as api
from tests import startup
from tests.test_rich import Remote


class Entry(TypedDict, total=False):
    event: str
    level: str
    refresh_id: str
    request_id: str
    duration_ms: float
    stale_sources: int
    listings: int
    events: int
    revision: str
    source: str
    reason: str
    route: str
    method: str
    status: int
    bytes: int
    mode: str
    error: str
    country: str
    budget: str
    retry_after: int


def events(capsys: pytest.CaptureFixture[str]) -> list[Entry]:
    output = capsys.readouterr()
    assert "private-" not in output.out + output.err
    records = [json.loads(line) for line in output.out.splitlines()]
    assert records
    for record in records:
        assert datetime.fromisoformat(record["timestamp"]).utcoffset() is not None
        assert record["service"] == "backend"
        assert record["level"] in {"DEBUG", "INFO", "WARNING", "ERROR"}
    return records


def test_country_from_trusted_cloudflare_requests_never_changes_the_limit(
    remote: Remote, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CATALOG_CF_TRUSTED_PROXIES", "192.0.2.1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "1")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", "1")
    visitor = {"CF-Connecting-IP": "198.51.100.15"}
    with TestClient(api.app, client=("192.0.2.1", 1234)) as client:
        startup.publish(client)
        for country in ("IN", "GB", "XX", "T1", "private-country", "IN,US"):
            client.get("/v1/browse", headers={**visitor, "CF-IPCountry": country})
        client.options(
            "/v1/browse",
            headers={**visitor, "CF-IPCountry": "FR", "Origin": "null"},
        )
    with TestClient(api.app, client=("192.0.2.2", 1234)) as client:
        client.get("/v1/browse", headers={**visitor, "CF-IPCountry": "DE"})
    rows = [row for row in events(capsys) if row["event"] == "http.request"]
    assert [(row["status"], row.get("country")) for row in rows] == [
        (200, "IN"),
        (429, "GB"),
        (429, "XX"),
        (429, "T1"),
        (429, None),
        (429, None),
        (403, "FR"),
        (200, None),
    ]
    assert "198.51.100.15" not in json.dumps(rows)
    assert all(row.get("reason") == "rate_limit.exceeded" for row in rows[1:6])
    assert all("budget" not in row for row in (rows[0], rows[6], rows[7]))


def test_rate_limit_console_reports_the_wait_and_budget_once_per_rejection(
    remote: Remote, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CATALOG_RATE_LIMIT_BURST", "3")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_RPM", "1")
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        assert client.get("/v1/catalog.json").is_success
        assert client.get("/v1/catalog.json").is_success
        download = client.get("/v1/catalog.json?include=private-selection")
        assert client.get("/v1/index.json").is_success
        read = client.post("/mcp", content="private-body")
        shard = client.get("/v1/shards/private-provider.json")
        missing = client.get("/private-path")
    denied = [
        row for row in events(capsys) if row.get("reason") == "rate_limit.exceeded"
    ]
    assert [row["route"] for row in denied] == [
        "/v1/catalog.json",
        "/mcp",
        "/v1/shards/{provider}.json",
        "unmatched",
    ]
    for event, response, budget in zip(
        denied,
        [download, read, shard, missing],
        ["download", "client", "client", "client"],
        strict=True,
    ):
        assert event["request_id"] == response.headers["x-request-id"]
        assert event["status"] == response.status_code == 429
        assert event["level"] == "WARNING"
        assert event["budget"] == budget
        assert event["source"] == "postgresql"
        assert event["retry_after"] == int(response.headers["retry-after"])
        assert "country" not in event


def test_startup_refresh_and_shutdown_are_correlated(
    remote: Remote, capsys: pytest.CaptureFixture[str]
) -> None:
    access = logging.getLogger("uvicorn.access")
    original = access.disabled
    for _ in range(2):
        with TestClient(api.app) as client:
            startup.publish(client)
            assert access.disabled
            assert client.portal
            startup.publish(client)
        assert access.disabled == original
        records = events(capsys)
        names = [row["event"] for row in records]
        assert names[0] == "service.starting" and names[-1] == "service.stopped"
        assert (
            names.count("service.ready") + names.count("service.degraded")
            == names.count("database.ready")
            == 1
        )
        assert names.count("database.closed") == 1
        ids = [
            row["refresh_id"] for row in records if row["event"] == "refresh.started"
        ]
        assert len(ids) == len(set(ids)) == 2
        for refresh_id in ids:
            run = [row for row in records if row.get("refresh_id") == refresh_id]
            summary = {row["event"]: row for row in run}
            assert run[-1]["event"] == "refresh.finished"
            assert run[-1]["duration_ms"] > 0
            assert run[-1]["stale_sources"] > 0
            assert (
                summary["catalog.published"]["revision"]
                == summary["catalog.loaded"]["revision"]
            )
            assert summary["catalog.published"]["listings"] > 0
            assert summary["history.recorded"]["events"] == 0
            assert any(
                row["event"] == "source.checked" and row["source"] == "Models.dev"
                for row in run
            )
            assert any(
                row["event"] == "source.failed" and row["reason"] == "http_503"
                for row in run
            )
        assert not any(row["level"] == "DEBUG" for row in records)


def test_access_logs_use_route_templates_and_generated_ids(
    remote: Remote, capsys: pytest.CaptureFixture[str]
) -> None:
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        headers = {
            "Origin": "http://127.0.0.1:3000",
            "Authorization": "Bearer private-token",
            "X-Request-ID": "private-spoof",
        }
        first = client.get("/v1/browse?q=private-query", headers=headers)
        assert first.status_code == 200
        assert "x-request-id" in first.headers["access-control-expose-headers"].lower()
        item = client.get("/v1/providers/private-name.json")
        unknown = client.request(
            "PRIVATE-VERB", "/private-path", content="private-content"
        )
        forbidden = client.get(
            "/v1/browse", headers={"Origin": "https://private-origin"}
        )
        manifest = client.get("/v1/index.json")
        unchanged = client.get(
            "/v1/index.json", headers={"If-None-Match": manifest.headers["etag"]}
        )
        assert unchanged.status_code == 304
        with ThreadPoolExecutor(max_workers=4) as pool:
            parallel = list(pool.map(client.get, ["/v1/browse"] * 10))
    responses = [first, item, unknown, forbidden, manifest, unchanged, *parallel]
    logs = [row for row in events(capsys) if row["event"] == "http.request"]
    by_id = {row["request_id"]: row for row in logs}
    assert len(logs) == len(by_id) == len(responses)
    for response in responses:
        identifier = response.headers["x-request-id"]
        assert re.fullmatch("[0-9a-f]{32}", identifier)
        row = by_id[identifier]
        assert row["status"] == response.status_code
        assert row["bytes"] == len(response.content)
        assert row["duration_ms"] >= 0
        assert "refresh_id" not in row
        assert "error" not in row
    assert logs[0]["route"] == "/v1/browse"
    assert logs[1]["route"] == "/v1/providers/{provider}.json"
    assert logs[2]["route"] == "unmatched" and logs[2]["method"] == "_OTHER"
    assert logs[3]["level"] == "WARNING"
    assert logs[5]["level"] == "INFO"


def test_plain_request_without_an_exception_omits_error(
    remote: Remote, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CATALOG_LOG_FORMAT", "plain")
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.get("/v1/changes").status_code == 200
    (line,) = [
        line
        for line in capsys.readouterr().out.splitlines()
        if " http.request " in line
    ]
    assert "status=200" in line and "error=" not in line


def test_database_failure_is_visible_at_error_level_without_details(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_LOG_LEVEL", "error")
    monkeypatch.setenv("DATABASE_URL", "private-unconfigured")
    with TestClient(api.app) as client:
        response = client.get("/v1/browse")
        assert response.status_code == 503
    records = events(capsys)
    assert {row["level"] for row in records} == {"ERROR"}
    assert any(
        row["event"] == "catalog.unavailable" and row["reason"] == "database"
        for row in records
    )
    assert any(
        row["event"] == "http.request"
        and row["request_id"] == response.headers["x-request-id"]
        for row in records
    )


def test_plain_lines_keep_fields_and_escape_control_characters(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from catalog.console import console, correlate, log

    monkeypatch.setenv("CATALOG_LOG_FORMAT", "PLAIN")
    monkeypatch.setenv("CATALOG_LOG_LEVEL", "debug")
    with console("backend"), correlate("refresh_id") as identifier:
        log("source.started", level=logging.DEBUG, source='Provider "One"\nTwo')
        log("refresh.finished", listings=4, history_available=True, duration_ms=1.25)
    first, last = capsys.readouterr().out.splitlines()
    assert f" DEBUG backend source.started refresh_id={identifier} " in first
    assert first.endswith(r'source="Provider \"One\"\nTwo"')
    assert f" INFO backend refresh.finished refresh_id={identifier}" in last
    assert "listings=4 history_available=true duration_ms=1.25" in last


def test_unknown_settings_are_never_echoed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from catalog.console import console, log

    monkeypatch.setenv("CATALOG_LOG_FORMAT", "private-format")
    monkeypatch.setenv("CATALOG_LOG_LEVEL", "private-level")
    with console("backend"):
        log("skipped", level=logging.DEBUG)
        log("service.starting")
    assert [row["event"] for row in events(capsys)] == ["service.starting"]


def test_slow_output_reports_lost_events_on_the_next_available_line() -> None:
    from queue import Queue

    from catalog.console import ConsoleFormatter, ConsoleQueue

    records: Queue[logging.LogRecord] = Queue(maxsize=1)
    handler = ConsoleQueue(records)

    def submit(message: str) -> None:
        handler.handle(logging.makeLogRecord({"msg": message, "levelname": "INFO"}))

    submit("first")
    submit("second")
    submit("third")
    assert records.get_nowait().msg == "first"
    submit("fourth")
    formatter = ConsoleFormatter("backend")
    assert json.loads(formatter.format(records.get_nowait()))["dropped"] == 2
    submit("fifth")
    assert "dropped" not in json.loads(formatter.format(records.get_nowait()))


@pytest.mark.usefixtures("repeated_downloads")
def test_debug_export_reports_reuse_without_exposing_filters(
    remote: Remote, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_LOG_LEVEL", "DEBUG")
    with TestClient(api.app) as client:
        startup.publish(client)
        responses = [
            client.get("/v1/catalog.json"),
            client.get("/v1/catalog.json"),
            client.get("/v1/catalog.json?type=private-filter"),
        ]
        assert client.portal
        startup.publish(client)
    rows = events(capsys)
    reads = [row["mode"] for row in rows if row["event"] == "catalog.read"]
    assert reads == ["full", "incremental"]
    exports = [row for row in rows if row["event"] == "catalog.export"]
    assert [row["mode"] for row in exports] == ["shared", "shared", "filtered"]
    for row, response in zip(exports, responses, strict=True):
        assert response.status_code == 200
        assert row["request_id"] == response.headers["x-request-id"]
        assert row["level"] == "DEBUG"
        assert row["bytes"] == len(response.content)


@pytest.mark.anyio
async def test_cancellation_propagates_without_logging_a_server_failure(
    remote: Remote, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_LOG_LEVEL", "DEBUG")

    async def disconnect(_: Message) -> None:
        raise asyncio.CancelledError

    async def interrupt(scope: Scope, receive: Receive, send: Send) -> None:
        await api.app(scope, receive, disconnect)

    async def cancel_refresh(request: httpx.Request) -> httpx.Response:
        raise asyncio.CancelledError

    async with api.lifespan(api.app):
        await startup.synchronize()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=interrupt)
        ) as client:
            with pytest.raises(asyncio.CancelledError):
                await client.get("http://127.0.0.1/v1/browse")
        monkeypatch.setattr(startup, "transport", httpx.MockTransport(cancel_refresh))
        with pytest.raises(asyncio.CancelledError):
            await startup.synchronize()
    rows = events(capsys)
    access = next(row for row in rows if row["event"] == "http.request")
    assert access["level"] == "DEBUG" and access["error"] == "cancelled"
    assert any(row["event"] == "refresh.cancelled" for row in rows)
    assert not any(row["level"] == "ERROR" for row in rows)


def test_request_id_can_be_hidden_without_breaking_request_correlation(
    remote: Remote, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CATALOG_LOG_OMIT_FIELDS", "request_id, refresh_id")
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        startup.publish(client)
        response = client.get("/v1/browse?q=private-query")
        assert re.fullmatch(r"[a-f0-9]{32}", response.headers["x-request-id"])
    rows = events(capsys)
    assert all("request_id" not in row and "refresh_id" not in row for row in rows)
    assert any(
        row["event"] == "http.request" and row.get("status") == 200 for row in rows
    )


def test_selected_fields_preserve_order_drop_empty_events_and_do_not_expose_record_attributes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from catalog.console import console, correlate, log

    monkeypatch.setenv("CATALOG_LOG_FIELDS", "status, pathname,request_id,status,route")
    monkeypatch.setenv("CATALOG_LOG_OMIT_FIELDS", "request_id")
    with console("backend"), correlate("request_id"):
        log("empty")
        log("http.request", route="/v1/browse", status=200)
    assert capsys.readouterr().out == '{"status":200,"route":"/v1/browse"}\n'

    monkeypatch.setenv("CATALOG_LOG_FORMAT", "plain")
    monkeypatch.setenv("CATALOG_LOG_FIELDS", "level,event,request_id,route")
    with console("backend"), correlate("request_id"):
        log("http.request", route="/v1/browse", status=200)
    assert capsys.readouterr().out == "INFO http.request route=/v1/browse\n"
