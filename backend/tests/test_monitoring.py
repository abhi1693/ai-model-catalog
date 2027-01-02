"""Observe the real ASGI app through its private telemetry ports."""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)

from catalog import worker
from catalog.api import application as api
from catalog.services.sync import CorrectionsRequired, EmptyCatalog
from tests import startup
from tests.postgres import execute
from tests.test_discovery import rpc
from tests.test_rich import Remote


@pytest.fixture
def scrape(free_tcp_port: int, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("OTEL_METRICS_EXPORTER", "prometheus")
    monkeypatch.setenv("OTEL_EXPORTER_PROMETHEUS_PORT", str(free_tcp_port))
    return f"http://127.0.0.1:{free_tcp_port}/metrics"


def metrics(url: str) -> str:
    response = httpx.get(url, trust_env=False)
    response.raise_for_status()
    return response.text


def test_scrape_is_private_scoped_and_does_not_trigger_refresh(
    remote: Remote, scrape: str
) -> None:
    _, requests, _ = remote
    for _ in range(2):
        with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
            startup.publish(client)
            assert client.get("/metrics").status_code == 404
            assert "/metrics" not in client.get("/openapi.json").json()["paths"]
            assert client.get("/v1/browse?q=private-query").status_code == 200
            assert client.get("/v1/providers/secret-provider.json").status_code == 404
            assert client.get("/unknown-path").status_code == 404
            assert rpc(client, "tools/list")["tools"]
            before = len(requests)
            report = metrics(scrape)
            assert len(requests) == before
            assert "ai_model_catalog_ready 1.0" in report
            assert "ai_model_catalog_history_available 1.0" in report
            assert 'ai_model_catalog_source_stale{source="Models.dev"} 0.0' in report
            assert 'ai_model_catalog_source_stale{source="Cerebras"} 1.0' in report
            assert 'http_route="/v1/providers/{provider}.json"' in report
            assert 'http_route="/v1/browse"' in report
            assert 'http_route="/mcp"' in report
            assert 'http_route="unmatched"' not in report
            assert 'http_request_method="GET"' in report
            assert 'http_response_status_code="404"' in report
            assert 'url_scheme="http"' in report
            assert "http_server_request_duration_seconds_count{" in report
            assert "http_client_request_duration_seconds_count{" in report
            assert 'server_address="models.dev"' in report
            assert any(
                'server_address="api.openinfer.ai"' in line
                and 'http_request_method="POST"' in line
                for line in report.splitlines()
                if line.startswith("http_client_request_duration_seconds_count{")
            )
            assert (
                "PublicPricing" not in report and "x-openinfer-provider" not in report
            )
            assert "/api/graphql" not in report
            assert 'error_type="503"' in report
            assert "http_server_request_duration_seconds_bucket{" in report
            assert 'le="0.005"' in report
            assert "private-query" not in report
            assert "secret-provider" not in report
            assert "unknown-path" not in report
            assert "target_info" not in report
        with pytest.raises(httpx.ConnectError):
            metrics(scrape)


def test_fallback_preserves_the_last_source_check(
    remote: Remote, scrape: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        prefix = 'ai_model_catalog_source_last_success_timestamp_seconds{source="Models.dev"}'
        stamp = next(
            line for line in metrics(scrape).splitlines() if line.startswith(prefix)
        )
        monkeypatch.setattr(
            startup, "transport", httpx.MockTransport(lambda _: httpx.Response(503))
        )
        assert client.portal
        startup.publish(client)
        assert client.get("/v1/browse").status_code == 200
        report = metrics(scrape)
        assert stamp in report
        assert 'ai_model_catalog_source_stale{source="Models.dev"} 1.0' in report
        assert (
            'ai_model_catalog_source_sync_failure{error_type="http_503",fallback="cache",source="Models.dev"} 1.0'
            in report
        )
        assert "ai_model_catalog_ready 1.0" in report


def test_cold_failure_is_not_a_successful_publication(
    remote: Remote, scrape: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(
            startup, "transport", httpx.MockTransport(lambda _: httpx.Response(503))
        )
        with TestClient(api.app) as client:
            with pytest.raises(EmptyCatalog):
                startup.publish(client)
            assert client.get("/v1/browse").status_code == 503
            report = metrics(scrape)
            assert "ai_model_catalog_ready 0.0" in report
            assert 'error_type="empty_catalog",task="refresh"' in report
            assert 'error_type="http_503",fallback="none",source="Cerebras"' in report
            assert (
                'error_type="http_503",fallback="stable_feed",source="Models.dev index"'
                in report
            )
            assert "ai_model_catalog_models 0.0" in report
            assert "ai_model_catalog_history_available 0.0" in report
            assert 'http_response_status_code="503"' in report
            assert (
                'ai_model_catalog_task_duration_seconds_count{outcome="error",task="refresh"} 1.0'
                in report
            )
            assert (
                'ai_model_catalog_task_last_success_timestamp_seconds{task="refresh"}'
                not in report
            )
    with TestClient(api.app) as client:
        startup.publish(client)
        assert "ai_model_catalog_ready 1.0" in metrics(scrape)


def test_scheduler_rebuilds_missing_history_while_api_keeps_serving(
    remote: Remote,
) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.get("/v1/changes").status_code == 200
    execute("DELETE FROM history_revision")
    with TestClient(api.app) as client:
        assert client.get("/v1/changes").status_code == 503
        assert client.portal
        client.portal.call(startup.synchronize, True)
        assert client.get("/v1/changes").status_code == 200
        assert client.get("/v1/browse").status_code == 200


def test_history_write_failure_does_not_mask_successful_publication(
    remote: Remote,
    scrape: str,
) -> None:
    execute("ALTER TABLE baseline RENAME COLUMN state TO unavailable")
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.get("/v1/changes").status_code == 503
        assert client.get("/v1/browse").status_code == 200
        report = metrics(scrape)
        assert "ai_model_catalog_history_available 0.0" in report
        assert "ai_model_catalog_ready 1.0" in report
        assert (
            'ai_model_catalog_task_failure{error_type="database",task="history"} 1.0'
            in report
        )
        assert (
            'ai_model_catalog_task_last_success_timestamp_seconds{task="refresh"}'
            in report
        )
        execute("ALTER TABLE baseline RENAME COLUMN unavailable TO state")
        assert client.portal
        startup.publish(client)
        assert "ai_model_catalog_history_available 1.0" in metrics(scrape)
        assert (
            'ai_model_catalog_task_failure{error_type="database",task="history"} 0.0'
            in metrics(scrape)
        )
        assert (
            'ai_model_catalog_task_last_success_timestamp_seconds{task="history"}'
            in metrics(scrape)
        )


def test_publication_and_history_failures_clear_after_recovery(
    remote: Remote,
    scrape: str,
) -> None:
    with TestClient(api.app) as client:
        startup.publish(client)
        execute("ALTER TABLE corrections RENAME TO unavailable")
        assert client.get("/v1/browse").status_code == 503
        assert "ai_model_catalog_ready 0.0" in metrics(scrape)
        execute("ALTER TABLE unavailable RENAME TO corrections")
        assert client.get("/v1/browse").status_code == 200
        assert "ai_model_catalog_ready 1.0" in metrics(scrape)
        execute("ALTER TABLE events RENAME TO unavailable")
        assert client.get("/v1/changes.rss").status_code == 503
        assert "ai_model_catalog_history_available 0.0" in metrics(scrape)
        execute("ALTER TABLE unavailable RENAME TO events")
        assert client.get("/v1/changes").status_code == 200
        assert "ai_model_catalog_history_available 1.0" in metrics(scrape)


@pytest.mark.parametrize("disabled", [False, True])
def test_no_exporters_by_default_or_with_kill_switch(
    remote: Remote, scrape: str, disabled: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    if disabled:
        monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    else:
        monkeypatch.delenv("OTEL_METRICS_EXPORTER")
    with TestClient(api.app) as client:
        startup.publish(client)
        assert client.get("/v1/providers.json").status_code == 200
        with pytest.raises(httpx.ConnectError):
            metrics(scrape)


@pytest.mark.parametrize("exporters", ["otlp", "prometheus,otlp", "none"])
def test_otlp_sends_only_sanitized_metrics_and_traces(
    remote: Remote, scrape: str, exporters: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    received: dict[str, bytes] = {}

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            received[self.path] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "application/x-protobuf")
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Receiver) as collector:
        endpoint = f"http://127.0.0.1:{collector.server_port}"
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", endpoint)
        monkeypatch.setenv("OTEL_METRICS_EXPORTER", exporters)
        monkeypatch.setenv("OTEL_TRACES_EXPORTER", "otlp")
        monkeypatch.setenv("OTEL_SERVICE_NAME", "test-catalog")
        thread = Thread(target=collector.serve_forever)
        thread.start()
        try:
            with TestClient(api.app) as client:
                startup.publish(client)
                missing = "/v1/providers/private-name.json?trace=private-text"
                trace_id = "a" * 32
                parent_id = "b" * 16
                headers = {
                    "Authorization": "private-header",
                    "traceparent": f"00-{trace_id}-{parent_id}-01",
                    "baggage": "user=private-cookie",
                }
                assert client.get(missing, headers=headers).status_code == 404
                assert client.get("/v1/browse").status_code == 200
                if "prometheus" in exporters:
                    assert "ai_model_catalog_ready" in metrics(scrape)
        finally:
            collector.shutdown()
            thread.join()

    assert ("/v1/metrics" in received) == ("otlp" in exporters)
    for payload in received.values():
        assert b"test-catalog" in payload
        assert b"/v1/providers/{provider}.json" in payload
        assert b"private-" not in payload
    if "otlp" in exporters:
        assert b"ai_model_catalog.ready" in received["/v1/metrics"]
        assert b"http.server.request.duration" in received["/v1/metrics"]
        assert b"http.client.request.duration" in received["/v1/metrics"]
    message = ExportTraceServiceRequest()
    message.ParseFromString(received["/v1/traces"])
    spans = [
        span
        for resource in message.resource_spans
        for scope in resource.scope_spans
        for span in scope.spans
    ]
    incoming = next(s for s in spans if s.name == "GET /v1/providers/{provider}.json")
    assert incoming.trace_id.hex() == trace_id
    assert incoming.parent_span_id.hex() == parent_id
    refresh = next(s for s in spans if s.name == "catalog.refresh")
    assert any(s.name == "GET" and s.parent_span_id == refresh.span_id for s in spans)
    assert all("traceparent" not in request.headers for request in remote[1])


def test_untrusted_methods_and_unhandled_exceptions_are_bounded(
    remote: Remote,
    scrape: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def broken() -> None:
        raise RuntimeError("private-error")

    with TestClient(api.app, raise_server_exceptions=False) as client:
        assert client.request("PRIVATE-METHOD", "/private-path").status_code == 404
        monkeypatch.setattr(api, "current_publication", broken)
        response = client.get("/v1/browse")
        assert response.status_code == 500
        report = metrics(scrape)
        assert 'http_request_method="_OTHER"' in report
        assert 'error_type="RuntimeError"' in report
        assert "private-" not in report.lower()
    output = capsys.readouterr()
    assert "private-" not in (output.out + output.err).lower()
    row = next(
        entry
        for entry in map(json.loads, output.out.splitlines())
        if entry["event"] == "http.request" and entry["route"] == "/v1/browse"
    )
    assert row["error"] == "RuntimeError" and row["level"] == "ERROR"
    assert row["status"] == 500 and row["bytes"] == len(response.content)
    assert row["request_id"] == response.headers["x-request-id"]


def test_upstream_timeout_is_observable_without_recording_the_url(
    remote: Remote, scrape: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private-error", request=request)

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(timeout))
    with TestClient(api.app) as client:
        with pytest.raises(EmptyCatalog):
            startup.publish(client)
        report = metrics(scrape)
        assert 'error_type="httpx.ReadTimeout"' in report
        assert 'error_type="timeout",fallback="none",source="Cerebras"' in report
        assert "private-" not in report
        assert "/providers/" not in report


@pytest.mark.parametrize(
    ("failure", "reason"),
    [(429, "http_429"), (200, "invalid_data"), (None, "network")],
)
def test_source_diagnostics_clear_on_success_without_exposing_content(
    remote: Remote,
    scrape: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: int | None,
    reason: str,
) -> None:
    from tests.browser import upstreams

    def fail(request: httpx.Request) -> httpx.Response:
        if failure is None:
            raise httpx.ConnectError("private-address", request=request)
        return httpx.Response(failure, content=b"private-body")

    monkeypatch.setattr(startup, "transport", upstreams())
    with TestClient(api.app) as client:
        startup.publish(client)
        with monkeypatch.context() as patch:
            patch.setattr(startup, "transport", httpx.MockTransport(fail))
            assert client.portal
            startup.publish(client)
        report = metrics(scrape)
        assert f'error_type="{reason}",fallback="cache",source="Cerebras"' in report
        assert client.portal
        startup.publish(client)
        # OTLP receivers keep the last sample for several minutes. Publish an explicit recovery.
        assert (
            f'ai_model_catalog_source_sync_failure{{error_type="{reason}",fallback="cache",source="Cerebras"}} 0.0'
            in metrics(scrape)
        )
        assert client.portal
        startup.publish(client)
        assert "ai_model_catalog_source_sync_failure{" not in metrics(scrape)
    output = capsys.readouterr()
    assert "private-" not in output.out + output.err + report
    assert any(
        row["event"] == "source.failed"
        and row["source"] == "Cerebras"
        and row["reason"] == reason
        and row["fallback"] == "cache"
        for row in map(json.loads, output.out.splitlines())
    )


@pytest.mark.parametrize("reason", ["database", "RuntimeError"])
def test_scheduler_retries_after_a_failed_run_and_keeps_the_last_publication(
    remote: Remote, scrape: str, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    def crash(_: httpx.Request) -> httpx.Response:
        raise RuntimeError("private-error")

    calls = 0
    sleep = asyncio.sleep

    async def tick(seconds: float) -> None:
        nonlocal calls
        if seconds != worker.POLL_SECONDS:
            await sleep(seconds)
            return
        calls += 1
        if calls == 2:
            raise asyncio.CancelledError

    with TestClient(api.app) as client:
        startup.publish(client)
        with monkeypatch.context() as patch:
            execute(
                "UPDATE sync_schedules SET next_run_at=now() WHERE target='@directory'"
            )
            patch.setattr("asyncio.sleep", tick)
            if reason == "database":
                from catalog.database import close_database

                assert client.portal
                client.portal.call(close_database)
                patch.setenv("DATABASE_URL", "invalid")
            else:
                patch.setattr(startup, "transport", httpx.MockTransport(crash))
            from concurrent.futures import CancelledError

            assert client.portal
            with pytest.raises(CancelledError):
                client.portal.call(startup.run_scheduler)
        assert calls == 2
        assert client.get("/v1/browse").status_code == 200
        report = metrics(scrape)
        assert (
            f'ai_model_catalog_task_failure{{error_type="{reason}",task="refresh"}} 1.0'
            in report
        )
        assert (
            'ai_model_catalog_task_last_completed_timestamp_seconds{task="refresh"}'
            in report
        )
        assert client.portal
        startup.publish(client)
        assert (
            f'ai_model_catalog_task_failure{{error_type="{reason}",task="refresh"}} 0.0'
            in metrics(scrape)
        )


def test_correction_failure_is_distinct_from_missing_snapshots(
    remote: Remote, scrape: str
) -> None:
    execute(
        """INSERT INTO corrections(provider,upstream_id,mode,reviewed,expires,source,reason,tariff)
            VALUES ('alpha','a','replace',current_date,current_date+1,'private-config-file','invalid','{}')"""
    )
    with TestClient(api.app) as client:
        with pytest.raises(CorrectionsRequired):
            startup.publish(client)
        report = metrics(scrape)
        assert 'error_type="corrections",task="refresh"' in report
        assert "private-config-file" not in report


def test_unrelated_schedule_does_not_report_a_false_recovery(
    remote: Remote, scrape: str
) -> None:

    with TestClient(api.app) as client:
        startup.publish(client)
        unavailable = 'ai_model_catalog_source_sync_failure{error_type="http_503",fallback="none",source="Cerebras"} 1.0'
        assert unavailable in metrics(scrape)
        execute("UPDATE sync_schedules SET next_run_at=now() WHERE target='@directory'")
        assert client.portal
        assert client.portal.call(startup.synchronize, True)
        assert unavailable in metrics(scrape)
