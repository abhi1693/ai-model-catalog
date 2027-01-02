"""Structured console output. Only pass public labels, counts, timings and IDs."""

import json
import logging
import os
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import QueueListener
from queue import Full, Queue
from time import monotonic
from typing import Literal
from uuid import uuid4

type Field = str | int | float | bool | None
_logger = logging.getLogger("catalog")
_context: ContextVar[dict[str, str] | None] = ContextVar(
    "catalog_log_context", default=None
)
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def log_level(override: str | None = None) -> str:
    level = (override or os.getenv("CATALOG_LOG_LEVEL", "")).upper()
    return level if level in LOG_LEVELS else "INFO"


def elapsed_ms(started: float) -> float:
    return round((monotonic() - started) * 1000, 2)


@contextmanager
def correlate(key: Literal["request_id", "refresh_id"]) -> Iterator[str]:
    identifier = uuid4().hex
    token = _context.set({key: identifier})
    try:
        yield identifier
    finally:
        _context.reset(token)


def log(event: str, *, level: int = logging.INFO, **fields: Field) -> None:
    if _logger.isEnabledFor(level):
        _logger.log(
            level, event, extra={"fields": {**(_context.get() or {}), **fields}}
        )


def plain_value(value: Field) -> str:
    if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_./:{}-]+", value):
        return value
    return json.dumps(value)


class ConsoleFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service
        self.plain = os.getenv("CATALOG_LOG_FORMAT", "").lower() == "plain"

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, UTC).isoformat(
            timespec="milliseconds"
        )
        fields: dict[str, Field] = getattr(record, "fields", {})
        if self.plain:
            return " ".join(
                [
                    timestamp,
                    record.levelname,
                    self.service,
                    plain_value(record.getMessage()),
                    *(f"{key}={plain_value(value)}" for key, value in fields.items()),
                ]
            )
        return json.dumps(
            {
                "timestamp": timestamp,
                "level": record.levelname,
                "service": self.service,
                "event": record.getMessage(),
                **fields,
            },
            separators=(",", ":"),
        )


class ConsoleQueue(logging.Handler):
    """Keep formatting and slow stream writes off the request loop."""

    def __init__(self, records: Queue[logging.LogRecord]) -> None:
        super().__init__()
        self.records = records
        self.dropped = 0

    def emit(self, record: logging.LogRecord) -> None:
        if self.dropped:
            record.__dict__.setdefault("fields", {})["dropped"] = self.dropped
        try:
            self.records.put_nowait(record)
        except Full:
            self.dropped += 1
        else:
            self.dropped = 0


@contextmanager
def console(
    service: Literal["backend", "migrate", "cli", "scheduler", "worker"],
    *,
    level: str | None = None,
) -> Iterator[None]:
    records: Queue[logging.LogRecord] = Queue(maxsize=4096)
    handler = ConsoleQueue(records)
    output = logging.StreamHandler(
        sys.stderr if service in {"cli", "scheduler", "worker"} else sys.stdout
    )
    output.setFormatter(ConsoleFormatter(service))
    listener = QueueListener(records, output)
    access = logging.getLogger("uvicorn.access")
    httpx = logging.getLogger("httpx")
    previous = _logger.level, _logger.propagate, access.disabled, httpx.level
    # The framework defaults include raw paths and query parameters.
    access.disabled = True
    httpx.setLevel(max(httpx.getEffectiveLevel(), logging.WARNING))
    _logger.setLevel(log_level(level))
    _logger.propagate = False
    _logger.addHandler(handler)
    listener.start()
    try:
        yield
    finally:
        _logger.removeHandler(handler)
        previous_level, _logger.propagate, access.disabled, client_level = previous
        _logger.setLevel(previous_level)
        httpx.setLevel(client_level)
        # QueueListener.stop() needs room for a sentinel even under overload.
        records.join()
        listener.stop()
