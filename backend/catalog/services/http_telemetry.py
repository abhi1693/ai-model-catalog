"""OpenTelemetry HTTP conventions without request paths, headers or payloads."""

import os
from collections.abc import Generator
from contextlib import contextmanager
from time import monotonic

import httpx
from opentelemetry.context import Context
from opentelemetry.metrics import Meter
from opentelemetry.semconv.attributes.error_attributes import ERROR_TYPE
from opentelemetry.semconv.attributes.http_attributes import (
    HTTP_REQUEST_METHOD,
    HTTP_RESPONSE_STATUS_CODE,
    HTTP_ROUTE,
    HttpRequestMethodValues,
)
from opentelemetry.semconv.attributes.server_attributes import SERVER_ADDRESS
from opentelemetry.semconv.metrics.http_metrics import (
    HTTP_CLIENT_REQUEST_DURATION,
    HTTP_SERVER_REQUEST_DURATION,
)
from opentelemetry.trace import SpanKind, StatusCode, Tracer

# Recommended OpenTelemetry HTTP duration boundaries in seconds.
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1, 2.5, 5, 7.5, 10)

type Attributes = dict[str, str | int]


class HttpTelemetry:
    def __init__(self, meter: Meter, tracer: Tracer) -> None:
        self.tracer = tracer
        configured = os.getenv("OTEL_INSTRUMENTATION_HTTP_KNOWN_METHODS")
        self.methods = (
            {method.strip() for method in configured.split(",")}
            if configured
            else {method.value for method in HttpRequestMethodValues}
        )
        self.server = meter.create_histogram(
            HTTP_SERVER_REQUEST_DURATION,
            unit="s",
            description="Duration of HTTP server requests.",
            explicit_bucket_boundaries_advisory=BUCKETS,
        )
        self.client = meter.create_histogram(
            HTTP_CLIENT_REQUEST_DURATION,
            unit="s",
            description="Duration of HTTP client requests.",
            explicit_bucket_boundaries_advisory=BUCKETS,
        )

    @contextmanager
    def request(
        self,
        method: str,
        kind: SpanKind,
        attributes: Attributes,
        parent: Context | None = None,
    ) -> Generator[None, None, None]:
        server = kind == SpanKind.SERVER
        known = method in self.methods
        name = method if known else "HTTP"
        attributes[HTTP_REQUEST_METHOD] = method if known else "_OTHER"
        started = monotonic()
        with self.tracer.start_as_current_span(
            name,
            kind=kind,
            context=parent,
            attributes=attributes,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                yield
            except Exception as exc:
                cls = type(exc)
                module = "" if cls.__module__ == "builtins" else f"{cls.__module__}."
                attributes[ERROR_TYPE] = module + cls.__qualname__
                raise
            finally:
                if HTTP_ROUTE in attributes:
                    span.update_name(f"{name} {attributes[HTTP_ROUTE]}")
                status = int(attributes.get(HTTP_RESPONSE_STATUS_CODE, 0))
                if status >= (500 if server else 400):
                    attributes.setdefault(ERROR_TYPE, str(status))
                if ERROR_TYPE in attributes:
                    span.set_status(StatusCode.ERROR)
                span.set_attributes(attributes)
                histogram = self.server if server else self.client
                histogram.record(monotonic() - started, attributes)

    async def get(
        self, client: httpx.AsyncClient, url: str, headers: dict[str, str] | None
    ) -> httpx.Response:
        # Only fixed public sources receive requests. Never propagate a trace to them.
        attributes: Attributes = {SERVER_ADDRESS: httpx.URL(url).host}
        with self.request("GET", SpanKind.CLIENT, attributes):
            response = await client.get(url, headers=headers)
            attributes[HTTP_RESPONSE_STATUS_CODE] = response.status_code
            return response
