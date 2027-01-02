"""Shared, read-only queries for HTTP, web agents and MCP."""

from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from functools import cached_property
from typing import Literal

from ..schemas.catalog import (
    Catalog,
    ModelMetadata,
    Offering,
    ProviderInfo,
    ReplacementInfo,
    Source,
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
from .verification import checked_source, evidence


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
        id=provider, name=rows[0].provider_name, icon_key=rows[0].provider_icon_key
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
                icon_key=m.provider_icon_key,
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
    owners: dict[str | None, set[str]] = defaultdict(set)
    metadata: dict[str, ModelMetadata] = {}
    retained: dict[str, datetime] = {}
    for model in models:
        for price_url, seen in model.retained_prices.items():
            retained[price_url] = min(retained.get(price_url, seen), seen)
        for url in evidence(model):
            owners[url].add(model.provider)
        key = model.canonical_id
        if key is not None and key in catalog.metadata:
            metadata[key] = catalog.metadata[key]
            owners[metadata[key].source_url].add(model.provider)
    info = {
        m.provider: catalog.provider_info[m.provider]
        for m in models
        if m.provider in catalog.provider_info
    }
    return Catalog(
        models=models,
        sources=[
            checked_source(
                s,
                catalog.provider_checks.get(s.name, {}),
                owners[s.url],
                retained.get(s.url),
            )
            for s in catalog.sources
            if s.url in owners
        ],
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


def replacements(
    index: "BrowseIndex", provider: str, upstream_id: str
) -> ReplacementInfo:
    catalog = index.catalog
    if notice := catalog.removed_notices.get((provider, upstream_id)):
        return notice
    m = index.exact(provider, upstream_id)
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
        self.by_id: dict[tuple[str, str], Offering] = {}
        self._orders: dict[tuple[SortColumn, bool], list[int]] = {}
        self.positions: dict[str, list[int]] = defaultdict(list)
        for pos, m in enumerate(catalog.models):
            self.positions[m.provider].append(pos)
            self.groups[m.provider].append(m)
            self.by_id[m.provider, m.upstream_id] = m

    def exact(self, provider: str, upstream_id: str) -> Offering:
        try:
            return self.by_id[provider, upstream_id]
        except KeyError:
            raise ValueError(
                "Unknown provider or upstream_id. Use search_models for exact IDs."
            ) from None

    @cached_property
    def terms(self) -> list[str]:
        return [searchable(m) for m in self.catalog.models]

    @cached_property
    def contexts(self) -> list[int]:
        return [m.context or 0 for m in self.catalog.models]

    @cached_property
    def categories(self) -> dict[tuple[str, str], set[int]]:
        """Index only values present in this view, never user-supplied filters."""
        groups: dict[tuple[str, str], set[int]] = defaultdict(set)
        for pos, m in enumerate(self.catalog.models):
            if m.model_type:
                groups["type", m.model_type].add(pos)
            for value in m.inputs:
                groups["input", value].add(pos)
            for value in m.outputs:
                groups["output", value].add(pos)
            for name, enabled in m.capabilities.items():
                if enabled:
                    groups["capability", name].add(pos)
            for name, enabled in m.parameters.items():
                if enabled:
                    groups["parameter", name].add(pos)
            if m.details:
                for name in m.details.protocols:
                    groups["protocol", name].add(pos)
        return groups

    def ordered(self, column: SortColumn, descending: bool) -> list[int]:
        # Only the six public sort columns and two directions become keys.
        # Search terms, selected providers and pagination never grow this cache.
        key = column, descending
        if key not in self._orders:
            self._orders[key] = ordered(
                self.catalog.models, range(len(self.catalog.models)), column, descending
            )
        return self._orders[key]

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


def ordered(
    models: list[Offering],
    positions: Sequence[int],
    column: SortColumn,
    descending: bool,
) -> list[int]:
    # A stable sort preserves upstream order on ties, with unknown values last.
    known = []
    missing = []
    for pos in positions:
        value = sort_value(models[pos], column)
        if value is None:
            missing.append(pos)
        else:
            known.append((value, pos))
    known.sort(key=lambda pair: pair[0], reverse=descending)
    return [pos for _, pos in known] + missing


def category_matches(index: BrowseIndex, f: BrowseFilters) -> set[int] | None:
    criteria = {
        "input": values(f.input),
        "output": values(f.output),
        "capability": set(f.capability),
        "parameter": set(f.parameter),
    }
    if f.protocol:
        criteria["protocol"] = {f.protocol}
    groups = [
        index.categories.get((key, value), set())
        for key, choices in criteria.items()
        for value in choices
    ]
    # Model types are alternatives. Every other requested feature is required.
    types = values(f.type)
    if types and "all" not in types:
        groups.append(
            set[int]().union(*(index.categories.get(("type", t), set()) for t in types))
        )
    if not groups:
        return None
    groups.sort(key=len)
    return groups[0] if len(groups) == 1 else groups[0].intersection(*groups[1:])


def page_rows(index: BrowseIndex, f: BrowseFilters) -> tuple[list[Offering], int]:
    models = index.catalog.models
    positions: Sequence[int] = (
        index.positions.get(f.provider, []) if f.provider else range(len(models))
    )
    sort = f.sort
    if sort and not (f.provider or f.q or f.deprecated):
        positions = index.ordered(sort, f.descending)
        sort = None
    if f.deprecated:
        positions = [
            i for i in positions if models[i].status in {"deprecated", "retired"}
        ]
    if term := f.q.casefold():
        terms = index.terms
        positions = [i for i in positions if term in terms[i]]
    if (allowed := category_matches(index, f)) is not None:
        positions = [i for i in positions if i in allowed]
    if minimum := f.min_context:
        contexts = index.contexts
        positions = [i for i in positions if contexts[i] >= minimum]
    if canonical := f.canonical_id:
        positions = [i for i in positions if models[i].canonical_id == canonical]
    if status := f.status:
        positions = [i for i in positions if models[i].status == status]
    if (weights := f.open_weights) is not None:
        positions = [i for i in positions if models[i].open_weights == weights]
    if (priced := f.priced) is not None:
        positions = [
            i
            for i in positions
            if (models[i].has_rates or models[i].prices is not None) == priced
        ]
    if sort:
        positions = ordered(models, positions, sort, f.descending)
    page = positions[f.offset : f.offset + f.limit]
    return [models[i] for i in page], len(positions)


def browse(index: BrowseIndex, f: BrowseFilters) -> BrowsePage:
    rows, total = page_rows(index, f)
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
            "total": total,
        }
    )


def search(index: BrowseIndex, filters: SearchFilters) -> Page:
    rows, total = page_rows(index, filters)
    return summaries(rows, total, index.catalog.sources, filters)


def summaries(
    rows: list[Offering], total: int, sources: list[Source], filters: SearchFilters
) -> Page:
    return Page(
        total=total,
        has_more=filters.offset + filters.limit < total,
        sources=sources,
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
                variable_reason=m.variable_reason,
                priced_components=m.priced_components,
                missing_components=m.missing_components,
                input_usd_per_million=str(m.prices.input) if m.prices else None,
                output_usd_per_million=str(m.prices.output) if m.prices else None,
                source=m.price_source or m.source,
            )
            for m in rows
        ],
    )
