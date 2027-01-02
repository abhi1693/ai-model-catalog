"""Splice only the checked identities into the last complete publication."""

from collections import defaultdict

from ..schemas.catalog import Catalog, Offering, Source
from ..schemas.snapshots import ReferenceBook
from ..sources.registry import SourceRegistry
from ..sources.selection import Selection
from .merge import apply_references
from .sync import OperatorError, Run


def evidence(row: Offering) -> set[str | None]:
    return {
        row.source,
        row.metadata_source,
        row.price_source,
        row.notice_source,
        *(route.source for route in row.routes),
        *(comparison.source for comparison in row.comparisons),
        *(
            rate.source
            for rate in (row.tariff.rates if row.tariff else [])
            if rate.source
        ),
    }


def combine(
    prior: Catalog,
    fresh: Catalog,
    scope: Selection,
    registry: SourceRegistry,
    books: list[tuple[Source, ReferenceBook | None]],
    report: Run | None = None,
) -> Catalog:
    selected = {
        (m.provider, m.upstream_id): m
        for m in fresh.models
        if scope.listing(m.provider, m.upstream_id)
    }
    seen = {provider for provider, _ in selected}
    failed = {s.url for s in fresh.sources if s.stale and not s.checked_at}
    unavailable = {
        m.provider
        for m in prior.models
        if scope.listing(m.provider, m.upstream_id) and failed.intersection(evidence(m))
    }
    for checks in fresh.provider_checks.values():
        unavailable.update(owner for owner, (_, stale) in checks.items() if stale)
    unavailable.update((scope.providers & registry.owners) - seen)
    missing = scope.providers - seen - registry.owners
    if scope.independent:
        unavailable.update(missing)
        if report:
            report.failed.update(unavailable)
        for key in list(selected):
            if key[0] in unavailable:
                del selected[key]
        seen.difference_update(unavailable)
    elif unavailable:
        raise OperatorError("Could not verify selected sources")
    elif missing or not scope.models.issubset(selected):
        raise OperatorError("Unknown provider or exact model ID")
    # Leave unrelated models, including other models in the same provider
    # document, exactly as published. Retain their order on a partial run.
    kept: list[Offering] = []
    untouched: dict[str | None, set[str]] = defaultdict(set)
    for model in prior.models:
        key = model.provider, model.upstream_id
        if key in selected:
            kept.append(selected.pop(key))
        elif not scope.entire(model.provider) or model.provider not in seen:
            for url in evidence(model):
                untouched[url].add(model.provider)
            kept.append(model)
    kept.extend(selected.values())
    priority = {key: index for index, key in enumerate(registry.provider_order)}
    kept.sort(key=lambda m: (priority.get(m.provider, len(priority)), m.provider))
    removed = {
        key: info
        for key, info in prior.removed_notices.items()
        if not scope.listing(*key) or key[0] not in seen
    }
    removed.update(
        {
            key: info
            for key, info in fresh.removed_notices.items()
            if scope.listing(*key) and key[0] not in unavailable
        }
    )
    profiles = prior.provider_info.copy()
    for provider, info in fresh.provider_info.items():
        if provider not in unavailable and (
            scope.entire(provider) or provider not in profiles
        ):
            profiles[provider] = info
    updated = Catalog(
        models=kept,
        sources=[],
        provider_info=profiles,
        metadata=(
            fresh.metadata if scope.directory and fresh.metadata else prior.metadata
        ),
        removed_notices=removed,
    )
    if scope.references:
        urls = {source.url for source, book in books if book is not None}
        for index, model in enumerate(updated.models):
            kept_comparisons = [c for c in model.comparisons if c.source not in urls]
            if len(kept_comparisons) != len(model.comparisons):
                updated.models[index] = model.model_copy(
                    update={"comparisons": kept_comparisons}
                )
        apply_references(updated, books)
    update_sources(prior, updated, fresh, untouched, registry, scope)
    return updated


def update_sources(
    prior: Catalog,
    updated: Catalog,
    fresh: Catalog,
    untouched: dict[str | None, set[str]],
    registry: SourceRegistry,
    scope: Selection,
) -> None:
    sources = {s.name: s for s in prior.sources}
    references = {feed.name for feed in registry.comparisons}
    owners: dict[str | None, set[str]] = defaultdict(set)
    for model in updated.models:
        for url in evidence(model):
            owners[url].add(model.provider)
    updated.provider_checks.update(prior.provider_checks)
    for source in [*fresh.sources, *updated.sources]:
        name = source.name
        original = sources.get(name)
        if name in references and not scope.references:
            continue
        unverified = source.stale and not source.checked_at
        if original and unverified:
            source = original.model_copy(update={"stale": True})
        # A source can cover several providers and many listings. Advancing
        # one receipt must not certify its unselected siblings. Retain the
        # minimum until the last provider has been checked independently.
        if (
            original
            and name not in references
            and (unchanged := untouched.get(source.url))
        ):
            existing = prior.provider_checks.get(name, {})
            receipts = {}
            for owner in owners[source.url]:
                previous = existing.get(owner, (original.checked_at, original.stale))
                if owner in fresh.provider_checks.get(name, {}) or (
                    unverified and (scope.entire(owner) or owner in scope.owners)
                ):
                    receipts[owner] = (previous[0], True)
                elif owner in unchanged:
                    receipts[owner] = previous
                else:
                    receipts[owner] = (source.checked_at, source.stale)
            updated.provider_checks[name] = receipts
            dates = [date for date, _ in receipts.values() if date]
            sources[name] = original.model_copy(
                update={
                    "checked_at": (
                        min(dates) if dates and len(dates) == len(receipts) else None
                    ),
                    "stale": any(stale for _, stale in receipts.values()),
                }
            )
        else:
            updated.provider_checks.pop(name, None)
            sources[name] = source
    updated.sources = list(sources.values())
