"""Stateless public catalog tools. No provider credentials or live inference."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import AwareDatetime, Field, PositiveInt, TypeAdapter
from starlette.applications import Starlette

from ..schemas.catalog import Catalog, ReplacementInfo, Status
from ..schemas.changes import ChangePage, ChangeQuery, Cursor, Kind
from ..schemas.discovery import (
    Offset,
    Page,
    PageSize,
    Provider,
    SearchFilters,
    SortColumn,
)
from ..schemas.estimates import Estimate, Workload
from ..services.discovery import (
    replacements,
    search,
    select,
)
from ..services.estimates import estimate
from ..services.publication import Publication
from .terms import HOSTED_USE, TERMS_URL

MCP_TERMS = f"{HOSTED_USE} See {TERMS_URL}"
READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


def agent_app(
    read: Callable[[], Awaitable[Publication]],
    history: Callable[[ChangeQuery], Awaitable[ChangePage]],
) -> Starlette:
    server: MCPServer[None] = MCPServer(
        "io.github.abhi1693/ai-model-catalog",
        title="AI Model Catalog",
        version="1.0.0",
        instructions=(
            f"{MCP_TERMS}\n"
            "Check source freshness. Use USD per million tokens for text prices. "
            "Check unit and quantity for media and search charges. Missing rates "
            "are unknown. Public listings do not grant access."
        ),
    )

    def catalog_tool[**P, T](
        fn: Callable[P, Awaitable[T]],
    ) -> Callable[P, Awaitable[T]]:
        # Some clients display tools/list without the initialization instructions.
        server.add_tool(
            fn,
            description=f"{fn.__doc__ or fn.__name__}\n\n{MCP_TERMS}",
            annotations=READ_ONLY,
        )
        return fn

    @catalog_tool
    async def search_models(
        query: str = "",
        provider: str | None = None,
        capability: list[str] | None = None,
        status: Status | None = None,
        limit: PageSize = 5,
        offset: Offset = 0,
        type: list[str] | None = None,
        input: list[str] | None = None,
        output: list[str] | None = None,
        parameter: list[str] | None = None,
        protocol: str | None = None,
        min_context: PositiveInt | None = None,
        open_weights: bool | None = None,
        priced: bool | None = None,
        include: list[str] | None = None,
        canonical_id: str | None = None,
        deprecated: bool = False,
        sort: SortColumn | None = None,
        descending: bool = False,
    ) -> Page:
        """Find IDs and base prices by name, type, modalities and required capabilities or parameters. Explicitly include subscription provider IDs to see plans. Use get_model for full pricing rules."""
        filters = SearchFilters(
            q=query,
            provider=provider,
            capability=capability or [],
            status=status,
            limit=limit,
            offset=offset,
            type=type or [],
            input=input or [],
            output=output or [],
            parameter=parameter or [],
            protocol=protocol,
            min_context=min_context,
            open_weights=open_weights,
            priced=priced,
            include=include or [],
            canonical_id=canonical_id,
            deprecated=deprecated,
            sort=sort,
            descending=descending,
        )
        return search((await read()).view(include), filters)

    @catalog_tool
    async def get_model(provider: str, upstream_id: str) -> Catalog:
        """Inspect one exact provider offering with supported inputs, parameters, lifecycle, all recorded rates and source timestamps."""
        view = (await read()).view([provider])
        return select(view.catalog, [view.exact(provider, upstream_id)])

    @catalog_tool
    async def find_replacements(provider: str, upstream_id: str) -> ReplacementInfo:
        """Check the shutdown date and replacements for an exact ID, including removed listings. Empty replacements mean no verified recommendation."""
        return replacements((await read()).view([provider]), provider, upstream_id)

    @catalog_tool
    async def compare_models(
        ids: Annotated[list[str], Field(min_length=2, max_length=5)],
    ) -> Catalog:
        """Compare two to five provider/upstream_id strings, including multi-part IDs, with full token tiers, limits and source evidence."""
        return (await read()).compare(ids)

    @catalog_tool
    async def estimate_cost(
        provider: str, upstream_id: str, workload: Workload
    ) -> Estimate:
        """Estimate USD for disjoint usage quantities. A null total means missing evidence or inputs. No inference is performed."""
        view = (await read()).view([provider])
        item = view.exact(provider, upstream_id)
        return estimate(item, workload, select(view.catalog, [item]).sources)

    @catalog_tool
    async def list_changes(
        q: str | None = None,
        compact: bool = False,
        provider: str | None = None,
        upstream_id: str | None = None,
        kind: Kind | None = None,
        since: AwareDatetime | None = None,
        before: Cursor | None = None,
        after: Cursor | None = None,
        limit: PageSize = 20,
    ) -> ChangePage:
        """Inspect verified local observations by exact ID, change kind or UTC instant. Poll using after, or page back with before."""
        return await history(
            ChangeQuery(
                q=q,
                compact=compact,
                provider=provider,
                upstream_id=upstream_id,
                kind=kind,
                since=since,
                before=before,
                after=after,
                limit=limit,
            )
        )

    @server.resource("catalog://providers", mime_type="application/json")
    async def provider_index() -> str:
        """Provider IDs and listing counts."""
        return (
            TypeAdapter(list[Provider])
            .dump_json((await read()).view().providers)
            .decode()
        )

    @server.prompt()
    async def evaluate_model(provider: str, upstream_id: str) -> str:
        """Review price tiers, suitability and announced retirements."""
        return f"Use get_model for {provider}/{upstream_id}. Report limits, tier boundaries, supported capabilities, missing facts, replacement IDs and source dates. Cite the evidence."

    security = TransportSecuritySettings(
        # BrowserAccess checks Host and Origin together, including LAN addresses.
        validate_host=False,
        validate_origin=False,
    )
    return server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=security,
        max_request_body_size=65536,
    )
