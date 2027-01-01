"""Bound HTTP telemetry and access logs to known route templates, including on errors."""

import asyncio
import logging
from contextlib import nullcontext
from time import monotonic

from fastapi import FastAPI
from opentelemetry.semconv.attributes.http_attributes import (
    HTTP_RESPONSE_STATUS_CODE,
    HTTP_ROUTE,
    HttpRequestMethodValues,
)
from opentelemetry.semconv.attributes.network_attributes import NETWORK_PROTOCOL_VERSION
from opentelemetry.semconv.attributes.url_attributes import URL_SCHEME
from opentelemetry.trace import SpanKind
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from starlette.datastructures import Headers, MutableHeaders
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..console import correlate, elapsed_ms, log
from ..services.http_telemetry import Attributes
from ..telemetry import Telemetry
from .client_ip import request_client

TRACE_CONTEXT = TraceContextTextMapPropagator()
METHODS = {method.value for method in HttpRequestMethodValues}


def active(service: FastAPI) -> Telemetry | None:
    telemetry: Telemetry | None = getattr(service.state, "telemetry", None)
    return telemetry


def route_template(scope: Scope) -> str | None:
    # The MCP sub-application has no FastAPI route. Leave unmatched paths unset.
    if scope["path"].rstrip("/") == "/mcp":
        return "/mcp"
    if "catalog.rate_limit" in scope:
        # Admission precedes the router. Only log registered templates, never
        # the raw provider, model or an arbitrary path supplied by a caller.
        for route in scope["app"].routes:
            if isinstance(route, Route) and route.path_regex.fullmatch(scope["path"]):
                return route.path
    return getattr(scope.get("route"), "path", None)


def access_level(status: int, error: str | None) -> int:
    if error == "cancelled":
        return logging.DEBUG
    if error or status >= 500:
        return logging.ERROR
    return logging.WARNING if status >= 400 else logging.INFO


class RequestTelemetry:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = monotonic()
        attributes: Attributes = {}
        status = size = 0
        error = None
        method = scope["method"]
        country = request_client(scope).country
        telemetry = active(scope["app"])
        if telemetry:
            attributes[URL_SCHEME] = "https" if scope["scheme"] == "https" else "http"
            attributes[NETWORK_PROTOCOL_VERSION] = scope["http_version"]
            # Extract just the W3C parent ID, without baggage or vendor state.
            parent = TRACE_CONTEXT.extract(
                {"traceparent": Headers(scope=scope).get("traceparent", "")}
            )
            span = telemetry.http.request(method, SpanKind.SERVER, attributes, parent)

        async def observe(message: Message) -> None:
            nonlocal status, size
            if message["type"] == "http.response.start":
                status = message["status"]
                attributes[HTTP_RESPONSE_STATUS_CODE] = status
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            elif message["type"] == "http.response.body":
                size += len(message.get("body", b""))
            await send(message)

        with (
            correlate("request_id") as request_id,
            span if telemetry else nullcontext(),
        ):
            try:
                await self.app(scope, receive, observe)
            except asyncio.CancelledError:
                error = "cancelled"
                raise
            except Exception as exc:
                error = type(exc).__name__
                raise
            finally:
                route = route_template(scope)
                if route:
                    attributes[HTTP_ROUTE] = route
                log(
                    "http.request",
                    level=access_level(status, error),
                    method=method if method in METHODS else "_OTHER",
                    route=route or "unmatched",
                    status=status or None,
                    bytes=size,
                    duration_ms=elapsed_ms(started),
                    **scope.get("catalog.rate_limit", {}),
                    **({"country": country} if country else {}),
                    **({"error": error} if error is not None else {}),
                )
