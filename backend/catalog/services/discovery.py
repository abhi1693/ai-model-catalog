"""Shared, read-only queries for HTTP, web agents and MCP."""

from collections import Counter, defaultdict
from decimal import Decimal
from functools import cached_property
from typing import Literal

from ..schemas.catalog import (
    Catalog,
    ModelMetadata,
    Offering,
    ProviderInfo,
    ReplacementInfo,
    Status,
)
from ..schemas.discovery import (
    BrowseFilters,
    BrowsePage,
    Overview,
    Page,
    Provider,
    SearchFilters,
    SortColumn,
    Summary,
)
from ..schemas.pricing import BaseRate, Rate


def protocols(models: list[Offering]) -> list[str]:
    names: set[str] = set()
    for model in models:
        details = model.details
        if details is not None:
            names.update(details.protocols)
    return sorted(names)


def overview(catalog: Catalog, provider: str, rows: list[Offering]) -> Overview | None:
    if not rows:
        return None
    info = catalog.provider_info.get(provider) or ProviderInfo(
        id=provider, name=rows[0].provider_name
    )
    return Overview(
        **info.model_dump(),
        count=len(rows),
        priced=sum(m.has_rates or m.prices is not None for m in rows),
        deprecated=sum(m.status in {"deprecated", "retired"} for m in rows),
        types=dict(Counter(m.model_type for m in rows if m.model_type)),
        protocols=protocols(rows),
    )


def providers(catalog: Catalog) -> list[Provider]:
    groups: dict[str, Provider] = {}
    for m in catalog.models:
        if m.provider not in groups:
            info = catalog.provider_info.get(m.provider)
            groups[m.provider] = Provider(
                id=m.provider,
                name=m.provider_name,
                count=0,
                source_id=(
                    info.source_id if info and info.source_id != m.provider else None
                ),
            )
        groups[m.provider].count += 1
    return sorted(groups.values(), key=lambda p: p.name.casefold())


def model_types(models: list[Offering]) -> list[str]:
    available: set[str] = set()
    for model in models:
        kind = model.model_type
        if kind:
            available.add(kind)
    return sorted(available)


def select(catalog: Catalog, models: list[Offering]) -> Catalog:
    urls = {
        u
        for m in models
        for u in (m.source, m.price_source, m.notice_source, m.metadata_source)
    }
    urls.update(item.source for m in models for item in m.comparisons)
    urls.update(route.source for m in models for route in m.routes)
    urls.update(
        rate.source
        for m in models
        if m.tariff
        for rate in m.tariff.rates
        if rate.source
    )
    metadata: dict[str, ModelMetadata] = {}
    for model in models:
        key = model.canonical_id
        if key is not None and key in catalog.metadata:
            metadata[key] = catalog.metadata[key]
    urls.update(item._source_url for item in metadata.values() if item._source_url)
    info = {
        m.provider: catalog.provider_info[m.provider]
        for m in models
        if m.provider in catalog.provider_info
    }
    return Catalog(
        models=models,
        sources=[s for s in catalog.sources if s.url in urls],
        metadata=metadata,
        provider_info=info,
    )


def values(items: list[str] | None) -> set[str]:
    return {
        key for raw in items or [] for bit in raw.split(",") if (key := bit.strip())
    }


def visible(
    catalog: Catalog, include: list[str] | None = None, types: list[str] | None = None
) -> Catalog:
    extra = values(include)
    kinds = values(types)

    def allowed(kind: str | None) -> bool:
        return not kinds or "all" in kinds or kind in kinds

    rows = [
        m
        for m in catalog.models
        if (m.access == "api" or m.provider in extra) and allowed(m.model_type)
    ]
    ids = {m.provider for m in rows}
    return catalog.model_copy(
        update={
            "models": rows,
            "provider_info": {
                k: v for k, v in catalog.provider_info.items() if k in ids
            },
            "metadata": {
                k: v for k, v in catalog.metadata.items() if allowed(v.type or "chat")
            },
        }
    )


def exact(catalog: Catalog, provider: str, upstream_id: str) -> Offering:
    for m in catalog.models:
        if m.provider == provider and m.upstream_id == upstream_id:
            return m
    raise ValueError(
        "Unknown provider or upstream_id. Use search_models for exact IDs."
    )


def replacements(catalog: Catalog, provider: str, upstream_id: str) -> ReplacementInfo:
    if notice := catalog.removed_notices.get((provider, upstream_id)):
        return notice
    m = exact(catalog, provider, upstream_id)
    return ReplacementInfo(
        provider=m.provider,
        upstream_id=m.upstream_id,
        status=m.status,
        retirement=m.retirement,
        replacements=m.replacements,
        notice_source=m.notice_source,
        notice_retained=m.notice_retained,
        notice_last_seen=m.notice_last_seen,
        sources=select(catalog, [m]).sources,
    )


def compare(catalog: Catalog, ids: list[str]) -> Catalog:
    selected = []
    for key in ids:
        provider, _, model = key.partition("/")
        selected.append(exact(catalog, provider, model))
    return select(catalog, selected)


def searchable(m: Offering) -> str:
    return " ".join(
        (
            m.name,
            m.upstream_id,
            m.provider,
            m.provider_name,
            m.canonical_id or "",
            m.provider + "/" + m.upstream_id,
        )
    ).casefold()


def token_amount(
    model: Offering, direction: Literal["input", "output"]
) -> Decimal | None:
    if model.prices:
        return model.prices.input if direction == "input" else model.prices.output
    if not model.tariff:
        return None
    return min(
        (
            rate.price
            for rate in display_rates(model)
            if rate.direction == direction
            and rate.unit == "token"
            and rate.quantity == 1_000_000
        ),
        default=None,
    )


def display_rates(model: Offering) -> list[Rate]:
    if model.current_rates is not None:
        return model.current_rates
    return model.tariff.rates if model.tariff else []


def base_rates(model: Offering) -> list[BaseRate]:
    return list[BaseRate](display_rates(model)) if not model.prices else []


def preview(model: Offering) -> Offering:
    # Only the visible rows need this projection. Pydantic serializes the BaseRate
    # fields and keeps cache policies, overrides and SDK details out of the list.
    return model.model_copy(
        update={
            "details": None,
            "tariff": None,
            "routes": [],
            "comparisons": [],
            "comparison_basis": None,
            "current_rates": None,
            "applied_rules": [],
            "base_rates": base_rates(model),
        }
    )


def sort_value(model: Offering, column: SortColumn) -> str | Decimal | int | None:
    match column:
        case "Input":
            return token_amount(model, "input")
        case "Output":
            return token_amount(model, "output")
        case "Context":
            return model.context
        case "Status":
            return model.status
        case "Provider":
            return model.provider_name.casefold()
        case "Model":
            return model.name.casefold()


class BrowseIndex:
    """Precompute facets and exact identities once per visible snapshot."""

    def __init__(self, catalog: Catalog, plans: list[str]) -> None:
        self.catalog = catalog
        self.plans = plans
        self.providers = providers(catalog)
        self.groups: dict[str, list[Offering]] = defaultdict(list)
        self.by_id = {}
        for m in catalog.models:
            self.groups[m.provider].append(m)
            self.by_id[m.provider, m.upstream_id] = m

    @cached_property
    def terms(self) -> dict[tuple[str, str], str]:
        return {key: searchable(m) for key, m in self.by_id.items()}

    @cached_property
    def deprecated(self) -> list[Offering]:
        return [m for m in self.catalog.models if m.status in {"deprecated", "retired"}]

    @cached_property
    def directory(self) -> BrowsePage:
        return self.facets(self.catalog.models)

    @cached_property
    def notices(self) -> BrowsePage:
        return self.facets(self.deprecated)

    def facets(self, models: list[Offering]) -> BrowsePage:
        catalog = self.catalog
        statuses: list[Status] = []
        for model in models:
            if model.status not in statuses:
                statuses.append(model.status)
        statuses.sort()
        return BrowsePage(
            models=[],
            related=[],
            total=0,
            available_plans=self.plans,
            types=model_types(models),
            inputs=sorted({v for m in models for v in m.inputs}),
            outputs=sorted({v for m in models for v in m.outputs}),
            parameters=sorted(
                {k for m in models for k, v in m.parameters.items() if v}
            ),
            protocols=protocols(models),
            sources=catalog.sources,
            providers=self.providers,
            capabilities=sorted(
                {
                    name
                    for m in models
                    for name, enabled in m.capabilities.items()
                    if enabled
                }
            ),
            statuses=statuses,
        )


def filtered(index: BrowseIndex, f: BrowseFilters) -> list[Offering]:
    catalog = index.catalog
    scoped = index.groups.get(f.provider, []) if f.provider else catalog.models
    if f.deprecated:
        models = (
            [m for m in index.deprecated if m.provider == f.provider]
            if f.provider
            else index.deprecated
        )
    else:
        models = scoped
    sort, descending = f.sort, f.descending
    types = values(f.type)
    inputs = values(f.input)
    outputs = values(f.output)
    term = f.q.casefold()
    if (
        term
        or f.status
        or f.capability
        or types
        or inputs
        or outputs
        or f.parameter
        or f.protocol
        or f.min_context
        or f.open_weights is not None
        or f.priced is not None
        or f.canonical_id
    ):
        matches = [
            m
            for m in models
            if (not term or term in index.terms[m.provider, m.upstream_id])
            and (not f.status or m.status == f.status)
            and (not f.capability or all(m.capabilities.get(c) for c in f.capability))
            and (not types or "all" in types or m.model_type in types)
            and (not inputs or inputs.issubset(m.inputs))
            and (not outputs or outputs.issubset(m.outputs))
            and (not f.parameter or all(m.parameters.get(k) for k in f.parameter))
            and (not f.protocol or (m.details and f.protocol in m.details.protocols))
            and (not f.min_context or (m.context or 0) >= f.min_context)
            and (f.open_weights is None or m.open_weights == f.open_weights)
            and (f.priced is None or (m.has_rates or m.prices is not None) == f.priced)
            and (not f.canonical_id or m.canonical_id == f.canonical_id)
        ]
    else:
        matches = models
    if sort:
        # Unknown rates and limits belong at the end in either direction.
        known = []
        missing = []
        for m in matches:
            value = sort_value(m, sort)
            if value is None:
                missing.append(m)
            else:
                known.append((value, m))
        known.sort(key=lambda pair: pair[0], reverse=descending)
        matches = [m for _, m in known] + missing
    return matches


def browse(index: BrowseIndex, f: BrowseFilters) -> BrowsePage:
    matches = filtered(index, f)
    rows = matches[f.offset : f.offset + f.limit]
    targets = dict.fromkeys((m.provider, key) for m in rows for key in m.replacements)
    related = (
        [index.by_id[key] for key in targets if key in index.by_id] if targets else []
    )
    base = index.notices if f.deprecated else index.directory
    return base.model_copy(
        update={
            "models": [preview(m) for m in rows],
            "related": [preview(m) for m in related],
            "overview": (
                overview(index.catalog, f.provider, index.groups.get(f.provider, []))
                if f.provider
                else None
            ),
            "total": len(matches),
        }
    )


def search(index: BrowseIndex, filters: SearchFilters) -> Page:
    matches = filtered(index, filters)
    end = filters.offset + filters.limit
    return Page(
        total=len(matches),
        has_more=end < len(matches),
        sources=index.catalog.sources,
        results=[
            Summary(
                provider=m.provider,
                upstream_id=m.upstream_id,
                name=m.name,
                status=m.status,
                retirement=m.retirement,
                context=m.context,
                model_type=m.model_type,
                access=m.access,
                has_rates=m.has_rates or m.prices is not None,
                base_rates=base_rates(m),
                valid_until=m.valid_until,
                pricing_status=m.pricing_status,
                priced_components=m.priced_components,
                missing_components=m.missing_components,
                input_usd_per_million=str(m.prices.input) if m.prices else None,
                output_usd_per_million=str(m.prices.output) if m.prices else None,
                source=m.price_source or m.source,
            )
            for m in matches[filters.offset : end]
        ],
    )
