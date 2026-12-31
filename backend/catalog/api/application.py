import asyncio
import logging
import os
import sqlite3
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, nullcontext, suppress
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from starlette.types import Receive, Scope, Send

from ..schemas.catalog import Catalog, ModelMetadata
from ..schemas.changes import ChangeFilters, ChangePage, ChangeQuery
from ..schemas.discovery import (
    BrowseFilters,
    BrowsePage,
    Page,
    Provider,
    ReplacementInfo,
    SearchFilters,
)
from ..schemas.errors import Error
from ..schemas.estimates import Estimate, EstimateRequest
from ..schemas.publication import Manifest, Shard
from ..services import discovery, rss
from ..services.estimates import estimate
from ..services.history import History
from ..services.publication import Document, Publication
from ..services.refresh import refresh
from .mcp import agent_app
from .monitoring import RequestTelemetry, active
from .origins import BrowserAccess, docs_origin, local_address
from .telemetry import Telemetry, monitoring, task_reason

DATA = Path("data")
OVERRIDES = Path(__file__).resolve().parents[2] / "overrides" / "prices.json"
transport: httpx.AsyncBaseTransport | None = None


async def collect(service: FastAPI) -> None:
    telemetry = active(service)
    try:
        with telemetry.task("refresh") if telemetry else nullcontext():
            service.state.catalog = await refresh(DATA, transport)
            if telemetry:
                telemetry.assembled(service.state.catalog)
            current = await asyncio.to_thread(publication)
    except HTTPException as exc:
        service.state.history = None
        logging.getLogger(__name__).warning("Catalog unavailable (%s)", exc.detail)
    else:
        service.state.history = await record_history(current, telemetry)
    if telemetry:
        telemetry.history.set(int(service.state.history is not None))


async def record_history(
    current: Publication, telemetry: Telemetry | None
) -> History | None:
    try:
        with telemetry.task("history") if telemetry else nullcontext():
            history = History(DATA)
            await asyncio.to_thread(history.record, current.catalog, current.started)
            return history
    except (OSError, ValueError, sqlite3.Error) as exc:
        logging.getLogger(__name__).warning(
            "Change history unavailable (%s)", type(exc).__name__
        )
        return None


def changes(query: ChangeQuery) -> ChangePage:
    telemetry = active(app)
    history: History | None = getattr(app.state, "history", None)
    if not history:
        raise HTTPException(503, "Change history unavailable")
    try:
        page = history.read(query)
    except (sqlite3.Error, ValueError, OSError) as exc:
        if telemetry:
            telemetry.history.set(0)
        raise HTTPException(503, "Change history unavailable") from exc
    if telemetry:
        telemetry.history.set(1)
    return page


async def update(service: FastAPI) -> None:
    while True:
        await asyncio.sleep(1800)
        # A failed run must not terminate the scheduler. Cancellation still propagates.
        (result,) = await asyncio.gather(collect(service), return_exceptions=True)
        if isinstance(result, Exception):
            logging.getLogger(__name__).error(
                "Scheduled catalog update failed (%s)", task_reason(result)
            )


@asynccontextmanager
async def lifespan(service: FastAPI) -> AsyncGenerator[None, None]:
    with monitoring() as telemetry:
        service.state.telemetry = telemetry
        try:
            async with serving(service):
                yield
        finally:
            del service.state.telemetry


@asynccontextmanager
async def serving(service: FastAPI) -> AsyncGenerator[None, None]:
    await collect(service)
    mcp = agent_app(publication, changes)
    service.state.mcp = mcp
    task = asyncio.create_task(update(service))
    try:
        async with mcp.router.lifespan_context(mcp):
            yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        service.state.publication = None
        del service.state.history
        del service.state.catalog
        del service.state.mcp


app = FastAPI(title="AI Model Catalog", lifespan=lifespan)
app.add_middleware(BrowserAccess)
app.add_middleware(RequestTelemetry)


type Responses = dict[int | str, dict[str, object]]

UNAVAILABLE: Responses = {503: {"model": Error}}
LOOKUP_ERRORS: Responses = {**UNAVAILABLE, 404: {"model": Error}}


_publication_lock = Lock()


def publication() -> Publication:
    telemetry = active(app)
    try:
        current = current_publication()
    except HTTPException:
        if telemetry:
            telemetry.ready.set(0)
        raise
    if telemetry:
        telemetry.ready.set(1)
    return current


def current_publication() -> Publication:
    catalog: Catalog | None = getattr(app.state, "catalog", None)
    if not catalog or not catalog.models:
        raise HTTPException(503, "Catalog unavailable")
    try:
        with _publication_lock:
            now = datetime.now(UTC)
            rules = OVERRIDES.read_bytes()
            existing: Publication | None = getattr(app.state, "publication", None)
            if (
                existing is not None
                and existing.raw is catalog
                and existing.rules == rules
                and existing.started <= now < existing.until
            ):
                return existing
            current = Publication(catalog, rules, now)
            app.state.publication = current
            return current
    except (OSError, ValueError) as error:
        raise HTTPException(503, "Price corrections require review") from error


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
def get_index(request: Request, include: ListQuery = None) -> Response:
    """Poll with If-None-Match. Fetch only files whose SHA-256 changed, then check bytes and digest."""
    return conditional(request, publication().manifest(include))


@app.head("/v1/shards/{provider}.json", include_in_schema=False)
@app.get(
    "/v1/shards/{provider}.json",
    operation_id="getShard",
    response_model=Shard,
    responses=SHARD_RESPONSES,
)
def get_shard(request: Request, provider: str) -> Response:
    """Exact provider payload, independent of source poll times. Supports conditional GET and HEAD."""
    try:
        _, document = publication().shard(provider)
    except KeyError as error:
        raise HTTPException(404, "Unknown provider") from error
    return conditional(request, document)


@app.get("/v1/paths.json", operation_id="getPaths", responses=UNAVAILABLE)
def paths() -> dict[str, list[str]]:
    """Exact upstream IDs grouped by provider, for sitemap generation and local autocomplete."""
    return {
        provider: [m.upstream_id for m in rows]
        for provider, rows in publication().view().groups.items()
    }


@app.get("/v1/catalog.json", operation_id="getCatalog", responses=UNAVAILABLE)
def get_catalog(include: ListQuery = None, model_types: TypeQuery = None) -> Catalog:
    """Full snapshot. Repeat type or use comma-separated values. OAuth plans require explicit include IDs."""
    catalog = publication().view(include).catalog
    return discovery.visible(catalog, include, model_types) if model_types else catalog


@app.get("/v1/models.json", operation_id="getMetadata", responses=UNAVAILABLE)
def metadata(model_types: TypeQuery = None) -> dict[str, ModelMetadata]:
    """Provider-independent lab data, indexed by exact canonical ID."""
    return get_catalog(model_types=model_types).metadata


@app.get(
    "/v1/providers/{provider}.json",
    operation_id="getProvider",
    responses=LOOKUP_ERRORS,
)
def get_provider(provider: str, model_types: TypeQuery = None) -> Catalog:
    view = publication().view([provider])
    catalog = view.catalog
    models = view.groups.get(provider, [])
    kinds = discovery.values(model_types)
    if kinds and "all" not in kinds:
        models = [m for m in models if m.model_type in kinds]
    if not models:
        raise HTTPException(404, "Unknown provider")
    return discovery.select(catalog, models)


@app.get("/v1/deprecations.json", operation_id="getDeprecations", responses=UNAVAILABLE)
def deprecations() -> Catalog:
    catalog = get_catalog()
    return Catalog(
        sources=catalog.sources,
        models=[m for m in catalog.models if m.status in {"deprecated", "retired"}],
    )


@app.get("/v1/providers.json", operation_id="getProviders", responses=UNAVAILABLE)
def list_providers(
    include: ListQuery = None, model_types: TypeQuery = None
) -> list[Provider]:
    return (
        discovery.providers(get_catalog(include, model_types))
        if model_types
        else publication().view(include).providers
    )


@app.get("/v1/browse", operation_id="browseCatalog", responses=UNAVAILABLE)
def browse_catalog(
    filters: Annotated[BrowseFilters, Query()],
) -> BrowsePage:
    """Page through complete listings with capability, type, modality, parameter, protocol and context filters."""
    return discovery.browse(publication().view(filters.include), filters)


@app.get("/v1/search", operation_id="searchModels", responses=UNAVAILABLE)
def search_models(
    filters: Annotated[SearchFilters, Query()],
) -> Page:
    """Filter by type, modalities, parameters, protocol, context and all requested capabilities. Check base_rates for media units and get_model for full pricing rules."""
    return discovery.search(publication().view(filters.include), filters)


@app.get(
    "/v1/model",
    operation_id="getModel",
    responses=LOOKUP_ERRORS,
)
def model(provider: str, upstream_id: str) -> Catalog:
    """Read one provider listing by exact upstream ID, including IDs with slashes."""
    view = publication().view([provider])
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
def get_changes_rss(
    request: Request, filters: Annotated[ChangeFilters, Query()]
) -> Response:
    """Subscribe to the 50 most recent model updates as RSS 2.0. Filters apply before selecting updates. Item dates record observation times."""
    page = changes(ChangeQuery(**filters.model_dump(), limit=50, compact=True))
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
def list_changes(filters: Annotated[ChangeQuery, Query()]) -> ChangePage:
    """Read one update per model per refresh. Search names and IDs with q. Filter by kind to find updates containing that change. Use compact=true for field summaries. Use provider and upstream_id together for one model's first observation and last price change. Poll after the latest ID or page backward with before."""
    return changes(filters)


@app.get("/v1/estimate", operation_id="estimateCost", responses=LOOKUP_ERRORS)
def estimate_cost(workload: Annotated[EstimateRequest, Query()]) -> Estimate:
    """Estimate one exact listing in USD. Supply disjoint usage counts per request. A null total means that the subtotal is incomplete. No inference is performed."""
    selection = model(workload.provider, workload.upstream_id)
    return estimate(selection.models[0], workload, selection.sources)


@app.get("/v1/compare", operation_id="compareModels", responses=LOOKUP_ERRORS)
def compare_models(
    ids: Annotated[list[str], Query(min_length=2, max_length=5)],
) -> Catalog:
    """Compare two to five exact provider/upstream_id values. Repeat ids for each model."""
    try:
        return discovery.compare(publication().catalog, ids)
    except ValueError as error:
        raise HTTPException(
            404, "Unknown model. Search for exact provider and upstream IDs."
        ) from error


@app.get("/v1/replacements", operation_id="findReplacements", responses=LOOKUP_ERRORS)
def find_replacements(provider: str, upstream_id: str) -> ReplacementInfo:
    """Check an exact offering's retirement date, documented replacements and source notice."""
    try:
        return discovery.replacements(get_catalog([provider]), provider, upstream_id)
    except ValueError as error:
        raise HTTPException(404, "No matching provider and upstream ID") from error


@app.get("/v1/schema.json", operation_id="getSchema")
def catalog_schema() -> dict[str, object]:
    return Catalog.model_json_schema(mode="serialization")


async def mcp_transport(scope: Scope, receive: Receive, send: Send) -> None:
    await app.state.mcp(scope, receive, send)


app.mount("/", mcp_transport)
