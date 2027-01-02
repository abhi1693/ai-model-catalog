import asyncio
import logging
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from time import monotonic
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.types import ASGIApp, Receive, Scope, Send

from ..console import console, log
from ..database import close_database
from ..schemas.catalog import Catalog, ModelMetadata, ReplacementInfo
from ..schemas.changes import ChangeFilters, ChangePage, ChangeQuery
from ..schemas.discovery import (
    BrowseFilters,
    BrowsePage,
    Page,
    Provider,
    SearchFilters,
)
from ..schemas.errors import Error
from ..schemas.estimates import Estimate, EstimateRequest
from ..schemas.pricing import Correction
from ..schemas.publication import Manifest, Shard
from ..services import rss
from ..services.catalog_store import current_status
from ..services.change_cache import close_cache
from ..services.estimates import estimate
from ..services.history import History
from ..services.publication import Document
from ..services.reader import Reader
from ..services.shared_publication import prepare
from ..telemetry import monitoring, task_reason
from .client_ip import cloudflare_proxies
from .mcp import agent_app
from .monitoring import RequestTelemetry, active
from .origins import BrowserAccess, dev_site_port, docs_origin, local_address
from .rate_limit import READINESS_PATH, TOO_MANY, RateLimiter, RateLimitMiddleware
from .terms import CONTACT_EMAIL, HOSTED_USE, TERMS_URL

type StatusTask = asyncio.Task[tuple[UUID, list[Correction]]]


class RevisionChecks:
    """Share a statement only between readers that arrived before it started."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._pending: StatusTask | None = None
        self._tasks: set[StatusTask] = set()

    async def read(self) -> tuple[UUID, list[Correction]]:
        pending = self._pending
        if pending is None:
            pending = asyncio.create_task(self._query())
            self._pending = pending
            self._tasks.add(pending)
            pending.add_done_callback(self._finished)
        # One disconnected client must not cancel a whole batch.
        return await asyncio.shield(pending)

    async def _query(self) -> tuple[UUID, list[Correction]]:
        async with self._lock:
            # Later readers need their own snapshot, even while this one runs.
            self._pending = None
            return await current_status()

    def _finished(self, task: StatusTask) -> None:
        self._tasks.discard(task)
        if not task.cancelled():
            task.exception()  # The last waiter may already have disconnected.

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)


async def changes(query: ChangeQuery) -> ChangePage:
    telemetry = active(app)
    if not hasattr(app.state, "history"):
        raise HTTPException(503, "Change history unavailable")
    # A peer or CLI job can initialize or repair the shared history while
    # this worker is serving. Never pin a previous read or write failure.
    history: History = app.state.history or History()
    try:
        page = await history.read(query)
    except (SQLAlchemyError, ValueError, OSError) as exc:
        log(
            "history.failed",
            level=logging.ERROR,
            action="read",
            reason=task_reason(exc),
        )
        if telemetry:
            telemetry.history.set(0)
        raise HTTPException(503, "Change history unavailable") from exc
    app.state.history = history
    if telemetry:
        telemetry.history.set(1)
    return page


@asynccontextmanager
async def lifespan(service: FastAPI) -> AsyncGenerator[None, None]:
    service.state.cloudflare_proxies = cloudflare_proxies()
    service.state.rate_limiter = RateLimiter()
    with console("backend"), monitoring() as telemetry:
        log("service.starting", telemetry=telemetry is not None)
        service.state.telemetry = telemetry
        try:
            async with serving(service):
                log(
                    "service.ready" if service.state.revision else "service.degraded",
                    level=logging.INFO if service.state.revision else logging.WARNING,
                    history_available=service.state.history is not None,
                )
                yield
        finally:
            await close_database()
            await close_cache()
            del service.state.cloudflare_proxies
            del service.state.rate_limiter
            del service.state.telemetry
            log("service.stopped")


async def restore_publication(service: FastAPI) -> None:
    """Inspect shared data only. Startup never contacts a provider or writes history."""
    try:
        current = await current_publication()
    except HTTPException as exc:
        reason = task_reason(exc)
        log(
            "catalog.unavailable",
            level=logging.WARNING if reason == "empty_catalog" else logging.ERROR,
            reason=reason,
        )
        return
    try:
        await changes(ChangeQuery(compact=True, limit=1))
    except HTTPException:
        # The worker repairs missing history independently of API availability.
        pass
    if telemetry := active(service):
        telemetry.ready.set(1)
    log("catalog.restored", listings=current.window.listing_count)


@asynccontextmanager
async def serving(service: FastAPI) -> AsyncGenerator[None, None]:
    service.state.history = None
    service.state.revision = None
    service.state.reader = None
    service.state.publication_lock = asyncio.Lock()
    service.state.revision_checks = RevisionChecks()
    service.state.readiness = Readiness()
    await restore_publication(service)
    mcp = agent_app(publication, changes)
    service.state.mcp = mcp
    try:
        async with mcp.router.lifespan_context(mcp):
            yield
    finally:
        await service.state.revision_checks.close()
        del service.state.revision_checks
        del service.state.readiness
        del service.state.reader
        del service.state.history
        del service.state.revision
        del service.state.publication_lock
        del service.state.mcp


class CatalogAPI(FastAPI):
    def build_middleware_stack(self) -> ASGIApp:
        # Observe the final response, including 500s generated by ServerErrorMiddleware.
        return RequestTelemetry(BrowserAccess(super().build_middleware_stack()))


type Responses = dict[int | str, dict[str, object]]

RATE_LIMITED: Responses = {
    429: {
        "model": Error,
        "description": "Too many requests. Wait for Retry-After before retrying.",
        "headers": {
            "Retry-After": {
                "description": "Seconds to wait before retrying.",
                "schema": {"type": "integer", "minimum": 1},
            }
        },
        "content": {"application/json": {"example": TOO_MANY.model_dump()}},
    }
}
UNAVAILABLE: Responses = {503: {"model": Error}}
LOOKUP_ERRORS: Responses = {**UNAVAILABLE, 404: {"model": Error}}


app = CatalogAPI(
    title="AI Model Catalog",
    description=HOSTED_USE,
    terms_of_service=TERMS_URL,
    contact={"name": "WardnAI", "email": CONTACT_EMAIL},
    lifespan=lifespan,
    responses=RATE_LIMITED,
)
app.add_middleware(RateLimitMiddleware)


async def publication() -> Reader:
    telemetry = active(app)
    try:
        current = await current_publication()
    except HTTPException as exc:
        log("catalog.unavailable", level=logging.ERROR, reason=task_reason(exc))
        if telemetry:
            telemetry.ready.set(0)
        raise
    if telemetry:
        telemetry.ready.set(1)
    return current


def verified(revision: UUID, rules: list[Correction]) -> Reader | None:
    current: Reader | None = getattr(app.state, "reader", None)
    return current if current and current.window.matches(revision, rules) else None


async def current_publication() -> Reader:
    if not hasattr(app.state, "publication_lock"):
        raise HTTPException(503, "Catalog unavailable")
    try:
        observed = await app.state.revision_checks.read()
        if current := verified(*observed):
            return current
        async with app.state.publication_lock:
            if current := verified(*observed):
                return current
            window, _ = await prepare()
            current = Reader(window)
            if telemetry := active(app):
                telemetry.sources = tuple(
                    (await current.browse(BrowseFilters(limit=1))).sources
                )
                telemetry.models.set(window.listing_count)
            app.state.reader = current
            app.state.revision = window.revision
            return current
    except LookupError:
        raise HTTPException(503, "Catalog unavailable") from None
    except SQLAlchemyError as error:
        raise HTTPException(503, "Catalog unavailable") from error
    except ValueError as error:
        raise HTTPException(503, "Price corrections require review") from error


class Readiness:
    """Share probe results so an unmetered endpoint cannot flood PostgreSQL."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._expires = 0.0
        self._status = 503

    async def status(self) -> int:
        async with self._lock:
            if monotonic() >= self._expires:
                try:
                    current = await publication()
                except HTTPException:
                    self._status = 503
                else:
                    self._status = 200 if current.window.listing_count else 503
                self._expires = monotonic() + 1
            return self._status


@app.api_route(READINESS_PATH, methods=["GET", "HEAD"], include_in_schema=False)
async def readiness() -> Response:
    probe: Readiness | None = getattr(app.state, "readiness", None)
    return Response(
        status_code=await probe.status() if probe else 503,
        headers={"Cache-Control": "no-store"},
    )


ListQuery = Annotated[list[str] | None, Query()]
TypeQuery = Annotated[list[str] | None, Query(alias="type")]

MANIFEST_RESPONSES: Responses = {
    **UNAVAILABLE,
    304: {"description": "Unchanged manifest"},
}
SHARD_RESPONSES: Responses = {
    **LOOKUP_ERRORS,
    304: {"description": "Unchanged provider"},
}


def conditional(
    request: Request, document: Document, media_type: str = "application/json"
) -> Response:
    etag = f'"{document.digest}"'
    headers = {"ETag": etag, "Cache-Control": "public, max-age=0, must-revalidate"}
    tags = request.headers.get("if-none-match", "").split(",")
    if any(tag.strip().removeprefix("W/") in {"*", etag} for tag in tags):
        return Response(status_code=304, headers=headers)
    headers["Content-Length"] = str(len(document.body))
    return Response(
        content=b"" if request.method == "HEAD" else document.body,
        media_type=media_type,
        headers=headers,
    )


@app.head("/v1/index.json", include_in_schema=False)
@app.get(
    "/v1/index.json",
    operation_id="getIndex",
    response_model=Manifest,
    responses=MANIFEST_RESPONSES,
)
async def get_index(request: Request, include: ListQuery = None) -> Response:
    """Poll with If-None-Match. Fetch only files whose SHA-256 changed, then check bytes and digest."""
    current = await publication()
    return conditional(request, await current.manifest(include))


@app.head("/v1/shards/{provider}.json", include_in_schema=False)
@app.get(
    "/v1/shards/{provider}.json",
    operation_id="getShard",
    response_model=Shard,
    responses=SHARD_RESPONSES,
)
async def get_shard(request: Request, provider: str) -> Response:
    """Exact provider payload, independent of source poll times. Supports conditional GET and HEAD."""
    try:
        current = await publication()
        document = await current.document("shard/" + provider)
    except KeyError as error:
        raise HTTPException(404, "Unknown provider") from error
    return conditional(request, document)


@app.get("/v1/paths.json", operation_id="getPaths", responses=UNAVAILABLE)
async def paths() -> dict[str, list[str]]:
    """Exact upstream IDs grouped by provider, for sitemap generation and local autocomplete."""
    return await (await publication()).paths()


@app.get(
    "/v1/catalog.json",
    operation_id="getCatalog",
    response_model=Catalog,
    responses=UNAVAILABLE,
)
async def get_catalog(
    include: ListQuery = None, model_types: TypeQuery = None
) -> Response:
    """Full snapshot. Repeat type or use comma-separated values. OAuth plans require explicit include IDs."""
    body = await (await publication()).export(include, model_types)
    return Response(content=body, media_type="application/json")


@app.get("/v1/models.json", operation_id="getMetadata", responses=UNAVAILABLE)
async def metadata(model_types: TypeQuery = None) -> dict[str, ModelMetadata]:
    """Provider-independent lab data, indexed by exact canonical ID."""
    return await (await publication()).metadata(model_types)


@app.get(
    "/v1/providers/{provider}.json",
    operation_id="getProvider",
    responses=LOOKUP_ERRORS,
)
async def get_provider(provider: str, model_types: TypeQuery = None) -> Catalog:
    result = await (await publication()).selected(provider=provider, types=model_types)
    if not result.models:
        raise HTTPException(404, "Unknown provider")
    return result


@app.get("/v1/deprecations.json", operation_id="getDeprecations", responses=UNAVAILABLE)
async def deprecations() -> Catalog:
    return await (await publication()).selected(deprecated=True)


@app.get("/v1/providers.json", operation_id="getProviders", responses=UNAVAILABLE)
async def list_providers(
    include: ListQuery = None, model_types: TypeQuery = None
) -> list[Provider]:
    return await (await publication()).providers(include, model_types)


@app.get("/v1/browse", operation_id="browseCatalog", responses=UNAVAILABLE)
async def browse_catalog(
    filters: Annotated[BrowseFilters, Query()],
) -> BrowsePage:
    """Page through complete listings with capability, type, modality, parameter, protocol and context filters."""
    return await (await publication()).browse(filters)


@app.get("/v1/search", operation_id="searchModels", responses=UNAVAILABLE)
async def search_models(
    filters: Annotated[SearchFilters, Query()],
) -> Page:
    """Filter by type, modalities, parameters, protocol, context and all requested capabilities. Check base_rates for media units and get_model for full pricing rules."""
    return await (await publication()).search(filters)


@app.get(
    "/v1/model",
    operation_id="getModel",
    responses=LOOKUP_ERRORS,
)
async def model(provider: str, upstream_id: str) -> Catalog:
    """Read one provider listing by exact upstream ID, including IDs with slashes."""
    try:
        return await (await publication()).model(provider, upstream_id)
    except ValueError as error:
        raise HTTPException(404, "No matching provider and upstream ID") from error


RSS = "application/rss+xml"
RSS_RESPONSES: Responses = UNAVAILABLE.copy()
RSS_RESPONSES[200] = {"content": {RSS: {"schema": {"type": "string"}}}}
RSS_RESPONSES[304] = {"description": "Unchanged feed"}


@app.head("/v1/changes.rss", include_in_schema=False)
@app.get(
    "/v1/changes.rss",
    operation_id="getChangesRss",
    response_class=Response,
    responses=RSS_RESPONSES,
)
async def get_changes_rss(
    request: Request, filters: Annotated[ChangeFilters, Query()]
) -> Response:
    """Subscribe to the 50 most recent model updates as RSS 2.0. Filters apply before selecting updates. Item dates record observation times."""
    page = await changes(ChangeQuery(**filters.model_dump(), limit=50, compact=True))
    # Use configured public origins in production. Only mirror validated local
    # addresses in Compose, even when a request arrived without an Origin.
    host = local_address(request.headers.get("host", "").lower()) or "localhost"
    local = f"{request.url.scheme}://{host}"
    site = (
        docs_origin(os.getenv("CATALOG_SITE_URL", "")) or f"{local}:{dev_site_port()}"
    )
    api = docs_origin(os.getenv("CATALOG_API", "")) or f"{local}:8100"
    return conditional(
        request,
        rss.feed(page, filters, site, api, request.url.path),
        RSS,
    )


@app.get("/v1/changes", operation_id="listChanges", responses=UNAVAILABLE)
async def list_changes(filters: Annotated[ChangeQuery, Query()]) -> ChangePage:
    """Read one update per model per refresh. Search names and IDs with q. Filter by kind to find updates containing that change. Use compact=true for field summaries. Use provider and upstream_id together for one model's first observation and last price change. Poll after the latest ID or page backward with before."""
    return await changes(filters)


@app.get("/v1/estimate", operation_id="estimateCost", responses=LOOKUP_ERRORS)
async def estimate_cost(workload: Annotated[EstimateRequest, Query()]) -> Estimate:
    """Estimate one exact listing in USD. Supply disjoint usage counts per request. A null total means that the subtotal is incomplete. No inference is performed."""
    selection = await model(workload.provider, workload.upstream_id)
    return estimate(selection.models[0], workload, selection.sources)


@app.get("/v1/compare", operation_id="compareModels", responses=LOOKUP_ERRORS)
async def compare_models(
    ids: Annotated[list[str], Query(min_length=2, max_length=5)],
) -> Catalog:
    """Compare two to five exact provider/upstream_id values. Repeat ids for each model."""
    try:
        return await (await publication()).compare(ids)
    except ValueError as error:
        raise HTTPException(
            404, "Unknown model. Search for exact provider and upstream IDs."
        ) from error


@app.get("/v1/replacements", operation_id="findReplacements", responses=LOOKUP_ERRORS)
async def find_replacements(provider: str, upstream_id: str) -> ReplacementInfo:
    """Look up an exact ID’s retirement date and replacements, including documented removals."""
    try:
        return await (await publication()).replacements(provider, upstream_id)
    except ValueError as error:
        raise HTTPException(404, "No matching provider and upstream ID") from error


@app.get("/v1/schema.json", operation_id="getSchema")
async def catalog_schema() -> dict[str, object]:
    return Catalog.model_json_schema(mode="serialization")


async def mcp_transport(scope: Scope, receive: Receive, send: Send) -> None:
    await app.state.mcp(scope, receive, send)


app.mount("/", mcp_transport)
