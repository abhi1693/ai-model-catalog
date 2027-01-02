"""Dispatch due PostgreSQL schedules to RQ. Never start these loops in ASGI."""

import asyncio
import logging
import os
import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, redirect_stdout
from datetime import UTC, datetime, timedelta

import httpx
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry
from redis.sentinel import Sentinel
from rq import Queue, Worker
from rq.exceptions import DuplicateJobError
from sqlalchemy.exc import SQLAlchemyError

from .console import console, log
from .database import close_database
from .services.change_cache import close_cache, endpoints
from .services.collection import collect
from .services.sync import next_check
from .telemetry import Telemetry, monitoring, task_reason

POLL_SECONDS = 30
QUEUE_NAME = "ai-model-catalog"


@contextmanager
def broker(*, consumer: bool = False) -> Iterator[Queue | None]:
    """RQ needs redis-py's blocking, binary protocol on the configured Valkey primary."""
    nodes = os.getenv("VALKEY_SENTINELS")
    url = os.getenv("VALKEY_URL")
    timeout = None if consumer else 2
    with ExitStack() as resources:
        connection: Redis
        if nodes:
            master = os.getenv("VALKEY_SENTINEL_MASTER")
            if not master:
                raise ValueError("Missing VALKEY_SENTINEL_MASTER")
            sentinel = Sentinel(
                endpoints(nodes),
                sentinel_kwargs={
                    "username": os.getenv("VALKEY_SENTINEL_USERNAME"),
                    "password": os.getenv("VALKEY_SENTINEL_PASSWORD"),
                    "socket_timeout": 2,
                    "socket_connect_timeout": 2,
                },
                username=os.getenv("VALKEY_USERNAME"),
                password=os.getenv("VALKEY_PASSWORD"),
                socket_connect_timeout=2,
                socket_timeout=timeout,
                protocol=2,
                retry=Retry(NoBackoff(), 0),
            )
            resources.callback(sentinel.close)
            connection = sentinel.master_for(master)
        elif url:
            scheme, _, address = url.partition("://")
            if scheme not in {"valkey", "valkeys", "unix"}:
                raise ValueError("Invalid VALKEY_URL")
            connection = Redis.from_url(
                scheme.replace("valkey", "redis") + "://" + address,
                socket_connect_timeout=2,
                socket_timeout=timeout,
                protocol=2,
                retry=Retry(NoBackoff(), 0),
            )
        else:
            yield None
            return
        resources.callback(connection.close)
        yield Queue(QUEUE_NAME, connection=connection, serializer="json")


async def run_job(telemetry: Telemetry | None) -> None:
    try:
        await collect(telemetry=telemetry)
    finally:
        await close_cache()
        await close_database()


def sync_due() -> None:
    """The work horse opens its own loop and connections after the fork."""
    # The fork inherits RQ's configured level, but starts a fresh console listener.
    worker_log = logging.getLogger("rq.worker")
    level = logging.getLevelName(worker_log.level) if worker_log.level else None
    with console("worker", level=level), monitoring() as telemetry:
        try:
            asyncio.run(run_job(telemetry))
        except (
            SQLAlchemyError,
            RedisError,
            ValueError,
            LookupError,
            OSError,
            RuntimeError,
            httpx.HTTPError,
        ) as exc:
            # RQ stores failures in Valkey. Keep upstream data and DSNs out of them.
            raise RuntimeError("Catalog sync failed: " + task_reason(exc)) from None


def enqueue(queue: Queue, when: datetime) -> None:
    # One wake-up per catalog. Only the worker resolves the selected targets.
    # A short TTL allows recovery from abandoned queues or lost broker state.
    job = queue.create_job(
        sync_due,
        job_id=queue.name + "-due",
        timeout=1800,
        ttl=4 * POLL_SECONDS,
        result_ttl=0,
        failure_ttl=POLL_SECONDS,
    )
    if when <= datetime.now(UTC):
        queue.enqueue_job(job, unique=True)
    else:
        # RQ stores whole seconds. Do not wake before a fractional deadline.
        deadline = when.replace(microsecond=0) + timedelta(
            seconds=bool(when.microsecond)
        )
        queue.schedule_job(job, deadline, unique=True)


async def dispatch(
    queue: Queue | None,
    *,
    telemetry: Telemetry | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    if queue is not None:
        when = await next_check()
        if when is None or when > datetime.now(UTC) + timedelta(seconds=POLL_SECONDS):
            return
        try:
            await asyncio.to_thread(enqueue, queue, when)
        except DuplicateJobError:
            return
        except RedisError as exc:
            log(
                "scheduler.unavailable",
                level=logging.WARNING,
                error=type(exc).__name__,
                fallback="postgresql",
            )
        else:
            log("scheduler.dispatched", due=when.isoformat(), queue=queue.name)
            return
    # Even an ambiguous enqueue timeout is safe. Both paths check due times
    # again after acquiring the same PostgreSQL transaction lock.
    await collect(telemetry=telemetry, transport=transport)


async def schedule(
    queue: Queue | None,
    *,
    telemetry: Telemetry | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    while True:
        try:
            await dispatch(queue, telemetry=telemetry, transport=transport)
        except (
            SQLAlchemyError,
            RedisError,
            ValueError,
            LookupError,
            OSError,
            RuntimeError,
            httpx.HTTPError,
        ) as exc:
            log(
                "scheduler.retry",
                level=logging.ERROR,
                reason=task_reason(exc),
                delay_seconds=POLL_SECONDS,
            )
        await asyncio.sleep(POLL_SECONDS)


async def run_scheduler() -> None:
    with broker() as queue, monitoring() as telemetry:
        log("scheduler.started", mode="rq" if queue is not None else "postgresql")
        try:
            await schedule(queue, telemetry=telemetry)
        finally:
            await close_cache()
            await close_database()


def run_worker(level: str) -> None:
    with broker(consumer=True) as queue:
        if queue is None:
            raise ValueError(
                "Set VALKEY_URL or VALKEY_SENTINELS for RQ, or run scheduler alone with PostgreSQL"
            )
        worker = Worker(
            [queue],
            connection=queue.connection,
            serializer="json",
            worker_ttl=60,
            maintenance_interval=POLL_SECONDS,
            log_job_description=False,
        )
        # RQ normally writes its progress messages to stdout.
        with redirect_stdout(sys.stderr):
            worker.work(with_scheduler=True, logging_level=level)
