"""Structured console output. Only pass public labels, counts, timings and IDs."""

import json
import logging
import os
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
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
_HEADERS = {"timestamp", "level", "service", "event"}


@dataclass(frozen=True)
class LogOptions:
    level: str | None = None
    fields: str | None = None
    omit: str | None = None

    @property
    def threshold(self) -> str:
        level = (self.level or os.getenv("CATALOG_LOG_LEVEL", "")).upper()
        return level if level in LOG_LEVELS else "INFO"


_options: ContextVar[LogOptions | None] = ContextVar(
    "catalog_log_options", default=None
)


@contextmanager
def command_logs(
    level: str | None, fields: str | None, omit: str | None
) -> Iterator[str]:
    """Scope overrides to one command, including the jobs forked by its RQ worker."""
    options = LogOptions(level, fields, omit)
    token = _options.set(options)
    try:
        yield options.threshold
    finally:
        _options.reset(token)


def field_names(value: str) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(name.strip() for name in value.split(",") if name.strip())
    )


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
        options = _options.get() or LogOptions()
        self.threshold = options.threshold
        self.fields = field_names(options.fields or os.getenv("CATALOG_LOG_FIELDS", ""))
        self.omit = frozenset(
            field_names(options.omit or os.getenv("CATALOG_LOG_OMIT_FIELDS", ""))
        )

    def has_fields(self, record: logging.LogRecord) -> bool:
        available = _HEADERS.union(getattr(record, "fields", {}))
        return any(
            key in available and key not in self.omit
            for key in self.fields or available
        )

    def format(self, record: logging.LogRecord) -> str:
        # Select exclusively from public event fields. A LogRecord also carries
        # internal details such as source paths and exception information.
        fields: dict[str, Field] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "service": self.service,
            "event": record.getMessage(),
            **getattr(record, "fields", {}),
        }
        if self.fields or self.omit:
            fields = {
                key: fields[key]
                for key in self.fields or fields
                if key in fields and key not in self.omit
            }
        if self.plain:
            return " ".join(plain_field(key, value) for key, value in fields.items())
        return json.dumps(fields, separators=(",", ":"))


def plain_field(key: str, value: Field) -> str:
    if key in _HEADERS:
        return plain_value(value) if key == "event" else str(value)
    return f"{key}={plain_value(value)}"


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
) -> Iterator[None]:
    records: Queue[logging.LogRecord] = Queue(maxsize=4096)
    handler = ConsoleQueue(records)
    output = logging.StreamHandler(
        sys.stderr if service in {"cli", "scheduler", "worker"} else sys.stdout
    )
    formatter = ConsoleFormatter(service)
    if formatter.fields or formatter.omit:
        output.addFilter(formatter.has_fields)
    output.setFormatter(formatter)
    listener = QueueListener(records, output)
    access = logging.getLogger("uvicorn.access")
    httpx = logging.getLogger("httpx")
    previous = _logger.level, _logger.propagate, access.disabled, httpx.level
    # The framework defaults include raw paths and query parameters.
    access.disabled = True
    httpx.setLevel(max(httpx.getEffectiveLevel(), logging.WARNING))
    _logger.setLevel(formatter.threshold)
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
