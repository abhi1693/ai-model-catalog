"""Combine only exact provider and upstream IDs. Never join on display names."""

from collections.abc import Sequence
from datetime import UTC, datetime

from ..schemas.catalog import Catalog, Offering, ReplacementInfo, Route, Source
from ..schemas.pricing import Multiplier, Rate, Tariff
from ..schemas.snapshots import (
    Announcements,
    Notice,
    RateSheet,
    ReferenceBook,
    Snapshot,
)
from ..sources.registry import SourceRegistry, source_origin
from .evidence import compare, richer
from .tariffs import token_prices


def supplemental_rules(rate: Rate, tariff: Tariff) -> list[Multiplier]:
    """Keep the branch of each directory rule that prices this charge."""
    result = []
    for rule in tariff.multipliers:
        if not isinstance(rule.factor, dict):
            result.append(rule)
            continue
        value = rule.factor.get(rate.modality)
        if value is None:
            continue
        if isinstance(value, dict):
            if rate.direction not in value:
                continue
            value = {rate.direction: value[rate.direction]}
        result.append(rule.model_copy(update={"factor": {rate.modality: value}}))
    return [*result, *rate.multipliers]


def enrich(
    direct: Offering,
    extra: Offering,
    *,
    allow_directory_prices: bool = True,
    pricing_only: bool = False,
) -> Offering:
    """Direct provider data wins for an exact ID, including explicit negative signals."""
    if (direct.provider, direct.upstream_id) != (extra.provider, extra.upstream_id):
        raise ValueError("Different offerings")
    # Keep each billing component intact. Never overlay directory text rules on
    # an official pair. Additional modalities retain their own evidence.
    direct_rate = (
        direct.prices is not None
        or direct.tariff is not None
        or bool(direct.routes)
        or direct.pricing_status == "variable"
        or (not allow_directory_prices and "text" in direct.outputs)
    )
    if pricing_only and allow_directory_prices and richer(direct, extra):
        direct_rate = False
    primary, alternative = (direct, extra) if direct_rate else (extra, direct)
    evidence = []
    alternative_url = alternative.price_source
    if (
        primary.prices
        and alternative.prices
        and alternative_url != primary.price_source
        and alternative_url is not None
    ):
        evidence.append(compare(primary.prices, alternative.prices, alternative_url))
    tariff = primary.tariff
    # A flat session charge covers the voice exchange. Adding a directory's
    # separate audio rate would charge the same duration twice.
    session_billing = tariff and any(r.modality == "session" for r in tariff.rates)
    if (
        direct_rate
        and extra.tariff
        and not direct.routes
        and not session_billing
        and direct.pricing_status != "variable"
    ):
        owned = {r.modality for r in tariff.rates} if tariff else set()
        additional = [
            r.model_copy(
                update={
                    "source": extra.price_source,
                    "multipliers": supplemental_rules(r, extra.tariff),
                }
            )
            for r in extra.tariff.rates
            if r.modality not in owned and r.modality != "text"
        ]
        if additional:
            tariff = (
                tariff.model_copy(update={"rates": [*tariff.rates, *additional]})
                if tariff
                else Tariff(rates=additional)
            )
    if pricing_only:
        # A rate sheet conveys no lifecycle status, modalities or access rights.
        return extra.model_copy(
            update={
                "retained_prices": primary.retained_prices,
                "prices": primary.prices,
                "price_source": primary.price_source,
                "summary": primary.summary or extra.summary,
                "pricing_status": primary.pricing_status,
                "variable_reason": primary.variable_reason,
                "tariff": tariff,
                "has_rates": bool(primary.prices or tariff),
                "comparisons": evidence,
                "context": direct.context or extra.context,
                "output_limit": direct.output_limit or extra.output_limit,
                "capabilities": extra.capabilities | direct.capabilities,
                "inputs": list(dict.fromkeys([*extra.inputs, *direct.inputs])),
                "outputs": list(dict.fromkeys([*extra.outputs, *direct.outputs])),
            }
        )
    return direct.model_copy(
        update={
            "comparisons": evidence,
            "details": extra.details,
            "tariff": tariff,
            # Use a dedicated operation when the other source only says chat.
            "model_type": (
                direct.model_type
                if extra.model_type == "chat" and direct.model_type
                else extra.model_type or direct.model_type
            ),
            "inputs": direct.inputs or extra.inputs,
            "outputs": direct.outputs or extra.outputs,
            "family": extra.family,
            "metadata_source": extra.source,
            "open_weights": (
                direct.open_weights
                if direct.open_weights is not None
                else extra.open_weights
            ),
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
            or bool(tariff)
            or any(r.tariff for r in direct.routes),
        }
    )


def fill_tariffs(
    catalog: Catalog,
    registry: SourceRegistry,
    direct: Sequence[tuple[Source, Snapshot | None]],
    supplements: Sequence[tuple[Source, RateSheet | None]],
) -> None:
    # A provider can publish prices under a document shared by multiple exact
    # API aliases. The verified inventory supplies the only allowed mapping.
    aliases = {
        feed.provider: (source.url, snapshot.price_keys if snapshot else {})
        for feed, (source, snapshot) in zip(registry.providers, direct, strict=True)
        if feed.price_keys
    }
    retained_aliases = {
        (item.provider, item.upstream_id): item.retained_prices[source.url]
        for source, snapshot in direct
        if snapshot and snapshot.price_keys
        for item in snapshot.retained
        if item.upstream_id in snapshot.price_keys
        and source.url in item.retained_prices
    }
    for feed, (source, sheet) in zip(registry.supplements, supplements, strict=True):
        catalog.sources.append(source)
        if not sheet:
            continue
        inventory, keys = aliases.get(feed.provider, (None, None))
        for row in catalog.models:
            if (
                row.provider != feed.provider
                or row.access != "api"
                or row.pricing_status == "variable"
                or row.routes
            ):
                continue
            key = row.upstream_id if keys is None else keys.get(row.upstream_id)
            if key is None or key not in sheet.tariffs:
                continue
            # Current inventory prices (including zero) take precedence.
            # A fresh sheet can replace a retained inventory price.
            alias_seen = retained_aliases.get((row.provider, row.upstream_id))
            replaces_retained = (
                inventory in row.retained_prices
                and not alias_seen
                and not source.stale
                and key not in sheet.last_seen
            )
            if (row.has_rates or row.tariff or row.prices) and not (
                feed.prefer_over_directory
                and source_origin(row.source, row.provider) == "official"
                and (
                    replaces_retained
                    or source_origin(row.price_source, row.provider) == "third_party"
                )
            ):
                continue
            # The price depends on both the inventory's alias and the rate
            # sheet. A stale inventory must invalidate the estimate too.
            if inventory and row.source != inventory:
                row.metadata_source, row.source = row.source, inventory
            row.tariff = sheet.tariffs[key]
            row.price_source = source.url
            if replaces_retained:
                row.retained_prices = {}
            elif alias_seen:
                row.retained_prices = {
                    row.source: alias_seen,
                    source.url: min(alias_seen, sheet.last_seen.get(key, alias_seen)),
                }
            elif key in sheet.last_seen:
                row.retained_prices = {source.url: sheet.last_seen[key]}
            row.prices = token_prices(row.tariff.rates)
            row.has_rates = True


def assemble(
    registry: SourceRegistry,
    direct: Sequence[tuple[Source, Snapshot | None]],
    directories: Sequence[Catalog],
    notices: Sequence[tuple[Source, Announcements | None]],
    comparisons: Sequence[tuple[Source, ReferenceBook | None]],
    regions: Sequence[tuple[Source, Snapshot | None]],
    supplements: Sequence[tuple[Source, RateSheet | None]] = (),
) -> Catalog:
    """Earlier directories own a duplicate listing. Direct feeds take priority."""
    catalog = Catalog(sources=[source for source, _ in direct], models=[])
    extras: dict[tuple[str, str], Offering] = {}
    for directory in directories:
        catalog.sources.extend(directory.sources)
        catalog.provider_checks.update(directory.provider_checks)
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
            identity = (item.provider, item.upstream_id)
            if feed.requires_listing:
                # An invoicing SKU does not establish deployment availability.
                known = extras.get(identity)
                if known is None or known.access != "api":
                    continue
            extra = extras.pop(identity, None)
            if extra and feed.inventory_only:
                # The source verifies IDs and operation types. Keep all other
                # directory metadata and rates with their original attribution.
                item = extra.model_copy(
                    update={"model_type": item.model_type or extra.model_type}
                )
            elif extra:
                item = enrich(
                    item,
                    extra,
                    allow_directory_prices=feed.allow_directory_prices,
                    pricing_only=feed.pricing_only,
                )
            catalog.models.append(item)
    catalog.models.extend(extras.values())

    # Pricing SKUs supply routes only for already established API identities.
    regional: dict[tuple[str, str], list[Route]] = {}
    retained: dict[tuple[str, str], dict[str, datetime]] = {}
    for source, snapshot in regions:
        catalog.sources.append(source)
        if snapshot:
            for item in snapshot.models:
                if item.retained_prices:
                    retained.setdefault((item.provider, item.upstream_id), {}).update(
                        item.retained_prices
                    )
                regional.setdefault((item.provider, item.upstream_id), []).extend(
                    item.routes
                )
    for index, model in enumerate(catalog.models):
        routes = regional.get((model.provider, model.upstream_id))
        if routes and model.access == "api":
            catalog.models[index] = model.model_copy(
                update={
                    "routes": [*model.routes, *routes],
                    "has_rates": True,
                    "retained_prices": model.retained_prices
                    | retained.get((model.provider, model.upstream_id), {}),
                }
            )

    fill_tariffs(catalog, registry, direct, supplements)

    apply_references(catalog, comparisons)

    # Keep page boundaries stable even when upstream JSON object order changes.
    priority = {key: index for index, key in enumerate(registry.provider_order)}
    catalog.models.sort(
        key=lambda m: (priority.get(m.provider, len(priority)), m.provider)
    )
    announcements: dict[str, tuple[Source, dict[str, Notice]]] = {}
    for feed, (source, snapshot) in zip(registry.providers, direct, strict=True):
        if snapshot is not None and snapshot.notices:
            announcements[feed.provider] = source, snapshot.notices
    for notice_feed, (source, bulletin) in zip(registry.notices, notices, strict=True):
        if bulletin:
            announcements[notice_feed.provider] = (source, bulletin.notices)
    catalog.sources.extend(source for source, _ in notices)
    apply_notices(catalog, announcements)
    return catalog


def withdraw(model: Offering, instant: datetime) -> None:
    """Prevent an old directory price from reviving a closed provider route."""
    end = instant.astimezone(UTC)
    model.summary = (
        f"The provider disabled this route on {end:%b} {end.day}, "
        f"{end:%Y at %H:%M} UTC."
    )
    model.retained_prices = {}
    model.prices = None
    model.price_source = None
    model.tariff = None
    model.routes = []
    model.has_rates = False
    model.comparisons = []


def apply_notices(
    catalog: Catalog, announcements: dict[str, tuple[Source, dict[str, Notice]]]
) -> None:
    listed = {(m.provider, m.upstream_id): m for m in catalog.models}
    for provider, (source, notices) in announcements.items():
        for key, notice in notices.items():
            model = listed.get((provider, key))
            if model is None:
                catalog.removed_notices[provider, key] = ReplacementInfo(
                    provider=provider,
                    upstream_id=key,
                    status=notice.status,
                    retirement=notice.retirement,
                    replacements=notice.replacements,
                    notice_source=source.url,
                    notice_retained=notice.retained,
                    notice_last_seen=notice.last_seen,
                    sources=[source],
                )
                continue
            if notice.withdrawn_at:
                withdraw(model, notice.withdrawn_at)
            model.retirement = notice.retirement
            model.replacements = notice.replacements
            model.notice_source = source.url
            model.notice_retained = notice.retained
            model.notice_last_seen = notice.last_seen
            model.status = notice.status


def apply_references(
    catalog: Catalog, comparisons: Sequence[tuple[Source, ReferenceBook | None]]
) -> None:
    # Index once for all reference feeds. A price book can corroborate an
    # existing tariff, but cannot create a listing, supply charges or select a route.
    offered = {
        (m.provider, m.upstream_id): i
        for i, m in enumerate(catalog.models)
        if m.prices and m.access == "api"
    }
    for source, book in comparisons:
        catalog.sources.append(source)
        if not book:
            continue
        for reference in book.entries:
            position = offered.get((reference.provider, reference.upstream_id))
            if position is None:
                continue
            model = catalog.models[position]
            assert model.prices is not None
            check = compare(model.prices, reference.rates, source.url)
            catalog.models[position] = model.model_copy(
                update={"comparisons": [*model.comparisons, check]}
            )
