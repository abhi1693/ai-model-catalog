"""Bound HTTP telemetry to known route templates, including on errors."""

from fastapi import FastAPI
from opentelemetry.semconv.attributes.http_attributes import (
    HTTP_RESPONSE_STATUS_CODE,
    HTTP_ROUTE,
)
from opentelemetry.semconv.attributes.network_attributes import NETWORK_PROTOCOL_VERSION
from opentelemetry.semconv.attributes.url_attributes import URL_SCHEME
from opentelemetry.trace import SpanKind
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..services.http_telemetry import Attributes
from .telemetry import Telemetry

TRACE_CONTEXT = TraceContextTextMapPropagator()


def active(service: FastAPI) -> Telemetry | None:
    telemetry: Telemetry | None = getattr(service.state, "telemetry", None)
    return telemetry


def route_template(scope: Scope) -> str | None:
    # The MCP sub-application has no FastAPI route. Leave unmatched paths unset.
    if scope["path"].rstrip("/") == "/mcp":
        return "/mcp"
    return getattr(scope.get("route"), "path", None)


class RequestTelemetry:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or (telemetry := active(scope["app"])) is None:
            await self.app(scope, receive, send)
            return

        attributes: Attributes = {
            URL_SCHEME: "https" if scope["scheme"] == "https" else "http",
            NETWORK_PROTOCOL_VERSION: scope["http_version"],
        }
        # Extract just the W3C parent ID, without baggage or vendor state.
        parent = TRACE_CONTEXT.extract(
            {"traceparent": Headers(scope=scope).get("traceparent", "")}
        )

        async def observe(message: Message) -> None:
            if message["type"] == "http.response.start":
                attributes[HTTP_RESPONSE_STATUS_CODE] = message["status"]
            await send(message)

        with telemetry.http.request(
            scope["method"], SpanKind.SERVER, attributes, parent
        ):
            try:
                await self.app(scope, receive, observe)
            finally:
                if route := route_template(scope):
                    attributes[HTTP_ROUTE] = route
