"""The HTTP processes serve committed data while worker processes own acquisition."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlmodel.ext.asyncio.session import AsyncSession

from catalog.api import application as api
from catalog.database import HistoryRevision, SyncSchedule, database
from catalog.services.sync import next_check, scheduled, view
from tests.test_rich import Remote


@pytest.mark.anyio
async def test_even_cold_api_replicas_never_run_provider_jobs(remote: Remote) -> None:
    _, requests, _ = remote
    for _ in range(2):
        async with api.lifespan(api.app):
            assert not requests
            assert (await api.readiness()).status_code == 503
            assert not hasattr(api.app.state, "initial_refresh")
    assert not requests
    assert all(row["last_run_at"] is None for row in await view(set()))


@pytest.mark.anyio
async def test_scheduler_skips_busy_and_future_jobs_and_repairs_history(
    remote: Remote,
) -> None:
    from catalog.worker import dispatch
    from tests import startup

    _, requests, _ = remote
    async with scheduled(manual=True):
        await dispatch(None, transport=startup.transport)
    assert not requests
    await asyncio.gather(
        dispatch(None, transport=startup.transport),
        dispatch(None, transport=startup.transport),
    )
    assert sum(r.url.host == "api.cerebras.ai" for r in requests) == 1
    requests.clear()
    await dispatch(None, transport=startup.transport)
    assert not requests
    # Simulate a crash between committing a new catalog and recording its history.
    async with AsyncSession(await database()) as db, db.begin():
        previous = await db.get(HistoryRevision, 1)
        assert previous
        previous.revision = uuid4()
    pending = await next_check()
    assert pending and pending <= datetime.now(UTC)
    await dispatch(None, transport=startup.transport)
    next_run = await next_check()
    assert next_run and next_run > datetime.now(UTC)
    assert not requests
    async with AsyncSession(await database()) as db, db.begin():
        repaired = await db.get(HistoryRevision, 1)
        assert repaired
        await db.delete(repaired)
    await dispatch(None, transport=startup.transport)
    assert not requests
    async with (
        api.lifespan(api.app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app), base_url="http://localhost"
        ) as client,
    ):
        assert (await client.get("/readyz")).status_code == 200
        assert (await client.get("/v1/changes")).status_code == 200
    assert not requests


async def schedule_cerebras(seconds: int) -> None:
    async with AsyncSession(await database()) as db, db.begin():
        row = await db.get(SyncSchedule, "cerebras")
        assert row
        row.next_run_at = datetime.now(UTC) + timedelta(seconds=seconds)


@pytest.mark.anyio
async def test_broker_outage_runs_only_due_work_through_postgres(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    from catalog.worker import broker, dispatch
    from tests import startup

    _, requests, _ = remote
    await dispatch(None, transport=startup.transport)
    requests.clear()
    await schedule_cerebras(0)
    monkeypatch.setenv("VALKEY_URL", "valkey://127.0.0.1:1/0")
    with broker() as queue:
        assert queue
        await dispatch(queue, transport=startup.transport)
        await dispatch(queue, transport=startup.transport)
    assert sum(r.url.host == "api.cerebras.ai" for r in requests) == 1
    assert {r.url.host for r in requests} <= {"api.cerebras.ai", "models.dev"}
    [row] = await view({"cerebras"})
    deadline = row["next_run_at"]
    assert deadline and datetime.fromisoformat(deadline) > datetime.now(
        UTC
    ) + timedelta(seconds=10)


def test_worker_process_rechecks_deadlines_and_stores_only_safe_errors(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    from catalog.worker import sync_due
    from tests import startup

    async def upstream(
        _self: httpx.AsyncHTTPTransport, request: httpx.Request
    ) -> httpx.Response:
        assert startup.transport is not None
        return await startup.transport.handle_async_request(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", upstream)
    _, requests, _ = remote
    sync_due()
    assert sum(r.url.host == "api.cerebras.ai" for r in requests) == 1
    requests.clear()
    sync_due()
    assert not requests

    monkeypatch.setenv("DATABASE_URL", "bad-private-connection")
    with pytest.raises(RuntimeError, match="^Catalog sync failed: database$"):
        sync_due()


def test_worker_cli_and_broker_configuration(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys

    from redis.sentinel import MasterNotFoundError

    from catalog.__main__ import cli
    from catalog.worker import broker

    monkeypatch.setattr(sys, "argv", ["catalog", "worker"])
    assert cli() == 1
    assert (
        json.loads(capsys.readouterr().err)["detail"]
        == "RQ unavailable (ValueError). Check Valkey configuration."
    )
    with broker() as queue:
        assert queue is None
    monkeypatch.setenv("VALKEY_URL", "invalid://private")
    with pytest.raises(ValueError, match="Invalid VALKEY_URL"), broker():
        pytest.fail("Invalid scheme accepted")
    monkeypatch.setenv("VALKEY_SENTINELS", "127.0.0.1:1,127.0.0.1:2")
    with pytest.raises(ValueError, match="VALKEY_SENTINEL_MASTER"), broker():
        pytest.fail("Missing master accepted")
    monkeypatch.setenv("VALKEY_SENTINEL_MASTER", "catalog")
    with broker(consumer=True) as primary:
        assert primary is not None and primary.connection is not None
        with pytest.raises(MasterNotFoundError):
            primary.connection.ping()
    monkeypatch.setenv("VALKEY_SENTINEL_PASSWORD", "secret")
    assert cli() == 1
    assert (
        json.loads(capsys.readouterr().err)["detail"]
        == "RQ unavailable (MasterNotFoundError). Check Valkey configuration."
    )


@pytest.mark.anyio
async def test_rq_schedulers_share_one_immediate_or_delayed_job(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    from catalog import worker
    from tests import startup

    url = os.getenv("CATALOG_TEST_VALKEY_URL")
    if not url:
        pytest.skip("Set CATALOG_TEST_VALKEY_URL for the Valkey integration test")
    monkeypatch.setenv("VALKEY_URL", url)
    monkeypatch.setattr(worker, "QUEUE_NAME", "catalog-test-" + uuid4().hex)
    _, requests, _ = remote
    with worker.broker() as first, worker.broker() as second:
        assert first and second
        try:
            await asyncio.gather(worker.dispatch(first), worker.dispatch(second))
            await worker.dispatch(second)
            assert first.count == 1
            job = first.jobs[0]
            assert job.func is worker.sync_due
            assert not job.args and not job.kwargs
            assert not requests
            job.delete()
            await startup.synchronize()
            requests.clear()
            await worker.dispatch(second)
            assert not first.count and not first.scheduled_job_registry.count
            await schedule_cerebras(20)
            due = await next_check()
            assert due is not None
            await worker.dispatch(first)
            await worker.dispatch(second)
            assert not first.count
            scheduled_jobs = first.scheduled_job_registry
            [identifier] = scheduled_jobs.get_job_ids()
            assert (
                due
                <= scheduled_jobs.get_scheduled_time(identifier)
                < due + timedelta(seconds=1)
            )
            assert not requests
        finally:
            for key in first.scheduled_job_registry.get_job_ids():
                first.scheduled_job_registry.remove(key, delete_job=True)
            first.delete(delete_jobs=True)
