"""Combine only exact provider and upstream IDs. Never join on display names."""

from ..schemas.catalog import Catalog, Offering, Source
from ..schemas.snapshots import Announcements, Snapshot
from ..sources.registry import SourceRegistry


def enrich(
    direct: Offering, extra: Offering, *, allow_directory_prices: bool = True
) -> Offering:
    """Direct provider data wins for an exact ID, including explicit negative signals."""
    if (direct.provider, direct.upstream_id) != (extra.provider, extra.upstream_id):
        raise ValueError("Different offerings")
    details = extra.details
    # Never let a directory's conditional table change a direct provider tariff.
    direct_rate = direct.prices is not None or not allow_directory_prices
    if details and direct_rate:
        details = details.model_copy(
            update={
                "rates": [r for r in details.rates if r.modality != "text"],
                "multipliers": [],
            }
        )
    return direct.model_copy(
        update={
            "details": details,
            "model_type": extra.model_type,
            "family": extra.family,
            "metadata_source": extra.source,
            "open_weights": direct.open_weights
            if direct.open_weights is not None
            else extra.open_weights,
            "canonical_id": direct.canonical_id or extra.canonical_id,
            "input_limit": extra.input_limit,
            "context": direct.context or extra.context,
            "output_limit": direct.output_limit or extra.output_limit,
            "capabilities": extra.capabilities | direct.capabilities,
            "parameters": extra.parameters | direct.parameters,
            "reasoning_efforts": direct.reasoning_efforts or extra.reasoning_efforts,
            "prices": direct.prices if direct_rate else extra.prices,
            "price_source": direct.price_source if direct_rate else extra.price_source,
            "has_rates": direct.prices is not None
            or (not direct_rate and extra.prices is not None)
            or bool(details and details.rates),
        }
    )


def assemble(
    registry: SourceRegistry,
    direct: list[tuple[Source, Snapshot | None]],
    directories: list[Catalog],
    notices: list[tuple[Source, Announcements | None]],
) -> Catalog:
    """Earlier directories own a duplicate listing. Direct feeds take priority."""
    catalog = Catalog(sources=[source for source, _ in direct], models=[])
    extras: dict[tuple[str, str], Offering] = {}
    for directory in directories:
        catalog.sources.extend(directory.sources)
        for key, info in directory.provider_info.items():
            catalog.provider_info.setdefault(key, info)
        for key, metadata in directory.metadata.items():
            catalog.metadata.setdefault(key, metadata)
        for item in directory.models:
            extras.setdefault((item.provider, item.upstream_id), item)

    for feed, (_, snapshot) in zip(registry.providers, direct, strict=True):
        if not snapshot:
            continue
        for item in snapshot.models:
            extra = extras.pop((item.provider, item.upstream_id), None)
            if extra:
                item = enrich(
                    item, extra, allow_directory_prices=feed.allow_directory_prices
                )
            catalog.models.append(item)
    catalog.models.extend(extras.values())

    # Keep page boundaries stable even when upstream JSON object order changes.
    priority = {key: index for index, key in enumerate(registry.provider_order)}
    catalog.models.sort(
        key=lambda m: (priority.get(m.provider, len(priority)), m.provider)
    )
    announcements = {
        feed.provider: result
        for feed, result in zip(registry.notices, notices, strict=True)
    }
    catalog.sources.extend(source for source, _ in notices)
    for model in catalog.models:
        if model.provider not in announcements:
            continue
        source, feed_notices = announcements[model.provider]
        if feed_notices and (notice := feed_notices.notices.get(model.upstream_id)):
            model.retirement = notice.retirement
            model.replacements = notice.replacements
            model.notice_source = source.url
            model.status = notice.status
    return catalog
