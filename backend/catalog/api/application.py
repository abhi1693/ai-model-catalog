import asyncio
import logging
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime
from time import monotonic
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.types import ASGIApp, Receive, Scope, Send

from ..console import console, correlate, elapsed_ms, log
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
from ..services import discovery, rss
from ..services.catalog_store import current_status, publish, read_catalog
from ..services.change_cache import close_cache
from ..services.estimates import estimate
from ..services.history import History
from ..services.publication import Document, Publication
from ..services.refresh import refresh
from .client_ip import cloudflare_proxies
from .mcp import agent_app
from .monitoring import RequestTelemetry, active
from .origins import BrowserAccess, docs_origin, local_address
from .rate_limit import READINESS_PATH, TOO_MANY, RateLimiter, RateLimitMiddleware
from .telemetry import Telemetry, monitoring, task_reason
from .terms import CONTACT_EMAIL, HOSTED_USE, TERMS_URL

transport: httpx.AsyncBaseTransport | None = None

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


async def collect(service: FastAPI) -> None:
    with correlate("refresh_id"):
        started = monotonic()
        log("refresh.started")
        try:
            current = await refresh_catalog(service)
        except asyncio.CancelledError:
            log("refresh.cancelled", duration_ms=elapsed_ms(started))
            raise
        except Exception as exc:
            log(
                "refresh.failed",
                level=logging.ERROR,
                reason=task_reason(exc),
                duration_ms=elapsed_ms(started),
            )
            if not isinstance(exc, SQLAlchemyError | ValueError | HTTPException):
                raise
        else:
            log(
                "refresh.finished",
                listings=len(current.catalog.models),
                sources=len(current.catalog.sources),
                stale_sources=sum(source.stale for source in current.catalog.sources),
                history_available=service.state.history is not None,
                duration_ms=elapsed_ms(started),
            )


async def refresh_catalog(service: FastAPI) -> Publication:
    telemetry = active(service)
    try:
        with telemetry.task("refresh") if telemetry else nullcontext():
            collected = await refresh(transport)
            if telemetry:
                telemetry.assembled(collected)
            # Warm requests continue reading the committed revision during writes.
            # A reader that sees the new commit must also see its change list.
            async with service.state.publication_lock:
                service.state.listing_changes = await publish(collected)
            del collected
            current = await publication()
    except (SQLAlchemyError, ValueError):
        if telemetry:
            telemetry.ready.set(0)
        raise
    except HTTPException:
        service.state.history = None
        if telemetry:
            telemetry.history.set(0)
        raise
    service.state.history = await record_history(current, telemetry)
    if telemetry:
        telemetry.history.set(int(service.state.history is not None))
    return current


async def record_history(
    current: Publication, telemetry: Telemetry | None
) -> History | None:
    try:
        with telemetry.task("history") if telemetry else nullcontext():
            history = History()
            await history.record(current.catalog, current.started)
            return history
    except (OSError, ValueError, SQLAlchemyError) as exc:
        log(
            "history.failed",
            level=logging.ERROR,
            action="record",
            reason=task_reason(exc),
        )
        return None


async def changes(query: ChangeQuery) -> ChangePage:
    telemetry = active(app)
    history: History | None = getattr(app.state, "history", None)
    if not history:
        raise HTTPException(503, "Change history unavailable")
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
    if telemetry:
        telemetry.history.set(1)
    return page


async def update(service: FastAPI, pending: asyncio.Task[None] | None = None) -> None:
    while True:
        if pending is None:
            await asyncio.sleep(1800)
            pending = asyncio.create_task(collect(service))
        # A failed run must not terminate the scheduler. Cancellation still propagates.
        (result,) = await asyncio.gather(pending, return_exceptions=True)
        pending = None
        if isinstance(result, Exception):
            log("refresh.retry_scheduled", level=logging.WARNING, delay_seconds=1800)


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


async def restore_publication(service: FastAPI) -> bool:
    """Serve a verified PostgreSQL publication while the first refresh runs."""
    try:
        current = await current_publication()
    except HTTPException:
        return False
    history = History()
    try:
        await history.read(ChangeQuery(compact=True, limit=1))
    except (OSError, ValueError, SQLAlchemyError) as exc:
        log(
            "history.failed",
            level=logging.WARNING,
            action="restore",
            reason=task_reason(exc),
        )
        return False
    service.state.history = history
    if telemetry := active(service):
        telemetry.assembled(current.raw)
        telemetry.ready.set(1)
        telemetry.history.set(1)
    log("catalog.restored", listings=len(current.catalog.models))
    return True


@asynccontextmanager
async def serving(service: FastAPI) -> AsyncGenerator[None, None]:
    service.state.history = None
    service.state.revision = None
    service.state.listing_changes = None
    service.state.publication_lock = asyncio.Lock()
    service.state.revision_checks = RevisionChecks()
    service.state.readiness = Readiness()
    restored = await restore_publication(service)
    initial = asyncio.create_task(collect(service))
    service.state.initial_refresh = initial
    if not restored:
        await initial
    mcp = agent_app(publication, changes)
    service.state.mcp = mcp
    task = asyncio.create_task(update(service, initial if restored else None))
    try:
        async with mcp.router.lifespan_context(mcp):
            yield
    finally:
        task.cancel()
        # Cancelling the scheduler propagates to the refresh it is awaiting.
        # Only intervene if the scheduler has not started yet.
        if not initial.done() and not initial.cancelling():
            initial.cancel()
        await asyncio.gather(task, initial, return_exceptions=True)
        del service.state.initial_refresh
        await service.state.revision_checks.close()
        del service.state.revision_checks
        del service.state.readiness
        service.state.publication = None
        del service.state.history
        del service.state.revision
        del service.state.listing_changes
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


async def publication() -> Publication:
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


def verified(revision: UUID, rules: list[Correction]) -> Publication | None:
    current: Publication | None = getattr(app.state, "publication", None)
    if (
        current is not None
        and app.state.revision == revision
        and current.rules == rules
        and current.started <= datetime.now(UTC) < current.until
    ):
        return current
    return None


async def current_publication() -> Publication:
    if not hasattr(app.state, "publication_lock"):
        raise HTTPException(503, "Catalog unavailable")
    try:
        observed = await app.state.revision_checks.read()
        if current := verified(*observed):
            return current
        async with app.state.publication_lock:
            # A peer may have rebuilt exactly the revision this request checked.
            # Reuse it without serializing another transaction for every waiter.
            if current := verified(*observed):
                return current
            existing: Publication | None = getattr(app.state, "publication", None)
            started = monotonic()
            revision, catalog, rules = await read_catalog(
                app.state.revision,
                existing.raw if existing else None,
                app.state.listing_changes,
            )
            if catalog is None:
                assert existing is not None
                catalog = existing.raw
            current = await asyncio.to_thread(
                Publication, catalog, rules, datetime.now(UTC)
            )
            app.state.publication = current
            app.state.revision = revision
            log(
                "catalog.loaded",
                revision=str(revision),
                listings=len(current.catalog.models),
                corrections=len(rules),
                duration_ms=elapsed_ms(started),
            )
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
                    self._status = 200 if current.catalog.models else 503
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
    return conditional(request, await asyncio.to_thread(current.manifest, include))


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
        _, document = await asyncio.to_thread(current.shard, provider)
    except KeyError as error:
        raise HTTPException(404, "Unknown provider") from error
    return conditional(request, document)


@app.get("/v1/paths.json", operation_id="getPaths", responses=UNAVAILABLE)
async def paths() -> dict[str, list[str]]:
    """Exact upstream IDs grouped by provider, for sitemap generation and local autocomplete."""
    return {
        provider: [m.upstream_id for m in rows]
        for provider, rows in (await publication()).view().groups.items()
    }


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
    return (await publication()).selected(None, model_types).metadata


@app.get(
    "/v1/providers/{provider}.json",
    operation_id="getProvider",
    responses=LOOKUP_ERRORS,
)
async def get_provider(provider: str, model_types: TypeQuery = None) -> Catalog:
    view = (await publication()).view([provider])
    catalog = view.catalog
    models = view.groups.get(provider, [])
    kinds = discovery.values(model_types)
    if kinds and "all" not in kinds:
        models = [m for m in models if m.model_type in kinds]
    if not models:
        raise HTTPException(404, "Unknown provider")
    return discovery.select(catalog, models)


@app.get("/v1/deprecations.json", operation_id="getDeprecations", responses=UNAVAILABLE)
async def deprecations() -> Catalog:
    catalog = (await publication()).view().catalog
    return Catalog(
        sources=catalog.sources,
        models=[m for m in catalog.models if m.status in {"deprecated", "retired"}],
    )


@app.get("/v1/providers.json", operation_id="getProviders", responses=UNAVAILABLE)
async def list_providers(
    include: ListQuery = None, model_types: TypeQuery = None
) -> list[Provider]:
    return (
        discovery.providers((await publication()).selected(include, model_types))
        if model_types
        else (await publication()).view(include).providers
    )


@app.get("/v1/browse", operation_id="browseCatalog", responses=UNAVAILABLE)
async def browse_catalog(
    filters: Annotated[BrowseFilters, Query()],
) -> BrowsePage:
    """Page through complete listings with capability, type, modality, parameter, protocol and context filters."""
    return discovery.browse((await publication()).view(filters.include), filters)


@app.get("/v1/search", operation_id="searchModels", responses=UNAVAILABLE)
async def search_models(
    filters: Annotated[SearchFilters, Query()],
) -> Page:
    """Filter by type, modalities, parameters, protocol, context and all requested capabilities. Check base_rates for media units and get_model for full pricing rules."""
    return discovery.search((await publication()).view(filters.include), filters)


@app.get(
    "/v1/model",
    operation_id="getModel",
    responses=LOOKUP_ERRORS,
)
async def model(provider: str, upstream_id: str) -> Catalog:
    """Read one provider listing by exact upstream ID, including IDs with slashes."""
    view = (await publication()).view([provider])
    catalog = view.catalog
    try:
        item = view.by_id[provider, upstream_id]
    except KeyError as error:
        raise HTTPException(404, "No matching provider and upstream ID") from error
    return discovery.select(catalog, [item])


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
    site = docs_origin(os.getenv("CATALOG_SITE_URL", "")) or f"{local}:3000"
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
        return (await publication()).compare(ids)
    except ValueError as error:
        raise HTTPException(
            404, "Unknown model. Search for exact provider and upstream IDs."
        ) from error


@app.get("/v1/replacements", operation_id="findReplacements", responses=LOOKUP_ERRORS)
async def find_replacements(provider: str, upstream_id: str) -> ReplacementInfo:
    """Look up an exact ID’s retirement date and replacements, including documented removals."""
    try:
        return discovery.replacements(
            (await publication()).view([provider]), provider, upstream_id
        )
    except ValueError as error:
        raise HTTPException(404, "No matching provider and upstream ID") from error


@app.get("/v1/schema.json", operation_id="getSchema")
async def catalog_schema() -> dict[str, object]:
    return Catalog.model_json_schema(mode="serialization")


async def mcp_transport(scope: Scope, receive: Receive, send: Send) -> None:
    await app.state.mcp(scope, receive, send)


app.mount("/", mcp_transport)
