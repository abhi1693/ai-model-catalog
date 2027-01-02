"""Process-local OpenTelemetry instruments. Never install global SDK providers."""

import os
from collections.abc import Generator, Iterable, Iterator
from contextlib import ExitStack, contextmanager
from time import monotonic, time
from typing import Literal

from fastapi import HTTPException
from opentelemetry.metrics import CallbackOptions, Meter, Observation
from opentelemetry.semconv.attributes.error_attributes import ERROR_TYPE
from opentelemetry.trace import NoOpTracer, StatusCode, Tracer
from sqlalchemy.exc import SQLAlchemyError

from .schemas.catalog import Catalog, Source
from .services.http_telemetry import HttpTelemetry
from .services.sync import CorrectionsRequired, EmptyCatalog
from .sources.diagnostics import Failure, capture_failures, reason

SCOPE = "ai-model-catalog"
type Task = Literal["refresh", "history"]


def task_reason(exc: Exception) -> str:
    if isinstance(exc, EmptyCatalog):
        return "empty_catalog"
    if isinstance(exc, CorrectionsRequired):
        return "corrections"
    if isinstance(exc, HTTPException):
        if isinstance(exc.__cause__, SQLAlchemyError):
            return "database"
        return "corrections" if exc.__cause__ else "empty_catalog"
    if isinstance(exc, SQLAlchemyError):
        return "database"
    if isinstance(exc, (ValueError, OSError)):
        return reason(exc)
    return type(exc).__name__


def failure_states[T](previous: dict[T, int], active: Iterable[T]) -> dict[T, int]:
    # OTLP does not mark vanished series stale. Send zero for one run after
    # recovery, then retire the labels instead of accumulating old failures.
    states = {key: 0 for key, failed in previous.items() if failed}
    states.update(dict.fromkeys(active, 1))
    return states


class Telemetry:
    def __init__(self, meter: Meter, tracer: Tracer) -> None:
        self.tracer = tracer
        self.sources: tuple[Source, ...] = ()
        self.ready = meter.create_gauge(
            "ai_model_catalog.ready",
            description="Last attempt to serve a nonempty catalog succeeded.",
        )
        self.history = meter.create_gauge(
            "ai_model_catalog.history.available",
            description="Last change history read or write succeeded.",
        )
        self.models = meter.create_gauge(
            "ai_model_catalog.models",
            description="Offerings in the last assembled catalog, including plans.",
        )
        self.source_errors: dict[Failure, int] = {}
        self.task_errors: dict[Task, dict[str, int]] = {}
        meter.create_observable_gauge(
            "ai_model_catalog.source.sync.failure",
            [self._sync_failures],
            description="Source failures during the latest sync and fallback selected.",
        )
        meter.create_observable_gauge(
            "ai_model_catalog.task.failure",
            [self._task_failures],
            description="Failed scheduled tasks pending a successful retry.",
        )
        self.last_completed = meter.create_gauge(
            "ai_model_catalog.task.last_completed_timestamp",
            unit="s",
            description="Unix time of the last completed attempt, including failures.",
        )
        self.last_success = meter.create_gauge(
            "ai_model_catalog.task.last_success_timestamp",
            unit="s",
            description="Unix time of the last successful run, including cached publications.",
        )
        self.duration = meter.create_histogram(
            "ai_model_catalog.task.duration",
            unit="s",
            description="Time to publish the catalog or record history.",
            explicit_bucket_boundaries_advisory=(1, 5, 10, 30, 60, 120, 300),
        )
        self.http = HttpTelemetry(meter, tracer)
        meter.create_observable_gauge(
            "ai_model_catalog.source.stale",
            [self._stale],
            description="Last check failed for this registered source.",
        )
        meter.create_observable_gauge(
            "ai_model_catalog.source.last_success_timestamp",
            [self._checked],
            unit="s",
            description="Unix time of the last verified snapshot, or zero if none exists.",
        )

    def _stale(self, _: CallbackOptions) -> Iterator[Observation]:
        for source in self.sources:
            yield Observation(int(source.stale), {"source": source.name})

    def _checked(self, _: CallbackOptions) -> Iterator[Observation]:
        for source in self.sources:
            stamp = source.checked_at.timestamp() if source.checked_at else 0
            yield Observation(stamp, {"source": source.name})

    def assembled(self, catalog: Catalog) -> None:
        self.sources = tuple(catalog.sources)
        self.models.set(len(catalog.models))

    def _sync_failures(self, _: CallbackOptions) -> Iterator[Observation]:
        for (source, error, fallback), failed in self.source_errors.items():
            yield Observation(
                failed, {"source": source, ERROR_TYPE: error, "fallback": fallback}
            )

    def _task_failures(self, _: CallbackOptions) -> Iterator[Observation]:
        for task, states in self.task_errors.copy().items():
            for error, failed in states.items():
                yield Observation(failed, {"task": task, ERROR_TYPE: error})

    def attempted(self, task: Task, errors: list[str]) -> None:
        self.task_errors[task] = failure_states(self.task_errors.get(task, {}), errors)
        self.last_completed.set(time(), {"task": task})

    @contextmanager
    def task(self, task: Task) -> Generator[None, None, None]:
        started = monotonic()
        with (
            self.tracer.start_as_current_span(
                f"catalog.{task}", record_exception=False, set_status_on_exception=False
            ) as span,
            capture_failures(self.http.send) as failures,
        ):
            outcome = "cancelled"
            errors: list[str] = []
            try:
                yield
            except Exception as exc:
                error = task_reason(exc)
                errors.append(error)
                span.set_attribute(ERROR_TYPE, error)
                span.set_status(StatusCode.ERROR)
                outcome = "error"
                raise
            else:
                self.last_success.set(time(), {"task": task})
                outcome = "partial" if failures else "success"
            finally:
                if task == "refresh" and (failures or outcome == "success"):
                    # A provider-specific run cannot recover a different feed.
                    # Keep its last diagnostic until it is rechecked.
                    stale = {source.name for source in self.sources if source.stale}
                    retried = {failure.source for failure in failures}
                    pending = [
                        failure
                        for failure, active in self.source_errors.items()
                        if active and failure.source in stale - retried
                    ]
                    self.source_errors = failure_states(
                        self.source_errors, [*pending, *failures]
                    )
                if outcome != "cancelled":
                    self.attempted(task, errors)
                span.set_attribute("outcome", outcome)
                self.duration.record(
                    monotonic() - started, {"task": task, "outcome": outcome}
                )


def _exporters(signal: str) -> set[str]:
    configured = os.getenv(f"OTEL_{signal}_EXPORTER", "")
    return {name.strip().lower() for name in configured.split(",")}


@contextmanager
def monitoring() -> Generator[Telemetry | None, None, None]:
    metrics = _exporters("METRICS")
    traces = "otlp" in _exporters("TRACES")
    if os.getenv("OTEL_SDK_DISABLED", "").lower() == "true" or not (
        traces or metrics & {"otlp", "prometheus"}
    ):
        yield None
        return

    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import (
        MetricReader,
        PeriodicExportingMetricReader,
    )
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from prometheus_client import CollectorRegistry, start_http_server

    resource = Resource.create(
        {"service.name": os.getenv("OTEL_SERVICE_NAME") or SCOPE}
    )
    readers: list[MetricReader] = []
    registry = CollectorRegistry()
    if "prometheus" in metrics:
        from opentelemetry.exporter.prometheus import PrometheusMetricReader

        readers.append(
            PrometheusMetricReader(
                registry=registry, disable_target_info=True, scope_info_enabled=False
            )
        )
    if "otlp" in metrics:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
            OTLPMetricExporter,
        )

        readers.append(PeriodicExportingMetricReader(OTLPMetricExporter()))

    with ExitStack() as stack:
        provider = MeterProvider(
            metric_readers=readers, resource=resource, shutdown_on_exit=False
        )
        stack.callback(provider.shutdown)
        tracer: Tracer = NoOpTracer()
        if traces:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )

            tracing = TracerProvider(resource=resource, shutdown_on_exit=False)
            stack.callback(tracing.shutdown)
            tracing.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
            tracer = tracing.get_tracer(SCOPE)
        telemetry = Telemetry(provider.get_meter(SCOPE), tracer)
        if "prometheus" in metrics:
            server, _ = start_http_server(
                int(os.getenv("OTEL_EXPORTER_PROMETHEUS_PORT", "9464")),
                addr=os.getenv("OTEL_EXPORTER_PROMETHEUS_HOST", "127.0.0.1"),
                registry=registry,
            )
            stack.callback(server.server_close)
            stack.callback(server.shutdown)
        yield telemetry
