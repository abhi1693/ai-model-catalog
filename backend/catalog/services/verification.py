"""Match shared feed verification to the providers behind a result."""

from datetime import datetime

from ..schemas.catalog import Offering, ProviderChecks, Source


def evidence(model: Offering, *, comparisons: bool = True) -> set[str | None]:
    urls = {
        model.source,
        model.metadata_source,
        model.price_source,
        model.notice_source,
        *(route.source for route in model.routes),
        *(
            rate.source
            for rate in (model.tariff.rates if model.tariff else [])
            if rate.source
        ),
    }
    if comparisons:
        urls.update(other.source for other in model.comparisons)
    return urls


def checked_source(
    source: Source,
    checks: ProviderChecks,
    owners: set[str] | None = None,
    retained: datetime | None = None,
) -> Source:
    """Report the oldest contributing success, retaining unknowns and failures."""
    if not checks and retained is None:
        return source
    receipts = (
        [checks.get(owner, (source.checked_at, source.stale)) for owner in owners]
        if owners
        else list(checks.values())
    )
    if retained is not None:
        receipts.append((retained, True))
    dates = [date for date, _ in receipts if date is not None]
    return source.model_copy(
        update={
            "checked_at": min(dates) if len(dates) == len(receipts) else None,
            "stale": any(stale for _, stale in receipts),
        }
    )
