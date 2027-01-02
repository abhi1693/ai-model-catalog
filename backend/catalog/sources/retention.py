"""Bound temporary omissions by the last confirmation of each price."""

import os
from datetime import UTC, datetime, timedelta

from ..schemas.catalog import Offering
from ..schemas.snapshots import RateSheet, Snapshot


def now() -> datetime:
    return datetime.now(UTC)


def cutoff() -> datetime:
    hours = int(os.getenv("CATALOG_PRICE_GRACE_HOURS", "24"))
    return now() - timedelta(hours=max(0, hours))


def eligible(old: Offering, current: Offering | None, allow_fallback: bool) -> bool:
    if old.access != "api" or old.status in {"retired", "missing"} or not old.has_rates:
        return False
    if current is None:
        return True
    # Never undo an explicit offline route, a new tariff (including zero),
    # a switch to variable pricing or a change of billing context.
    return (
        allow_fallback
        and not old.routes
        and not current.routes
        and current.prices is None
        and current.tariff is None
        and current.pricing_status != "variable"
        and current.access == old.access
        and current.status == old.status
        and current.model_type == old.model_type
        and current.inputs == old.inputs
        and current.outputs == old.outputs
    )


def retain(
    current: Snapshot, previous: Snapshot, allow_fallback: bool, excluded: set[str]
) -> None:
    reported = {m.upstream_id: m for m in current.models}
    threshold = cutoff()
    for old in [*previous.models, *previous.retained]:
        key = old.upstream_id
        if key in excluded:
            continue
        source = old.price_source or old.source
        seen = old.retained_prices.get(source, previous.checked_at)
        notice = current.notices.get(key)
        if seen <= threshold or (
            notice and (notice.withdrawn_at or notice.status == "retired")
        ):
            continue
        if key not in reported and key in previous.price_keys and not notice:
            # A separate sheet still needs its exact, time-bounded API alias.
            current.price_keys[key] = previous.price_keys[key]
        elif not eligible(old, reported.get(key), allow_fallback):
            continue
        current.retained.append(
            old.model_copy(update={"retained_prices": {source: seen}})
        )


def restore(snapshot: Snapshot) -> None:
    # Keep the original response separate in storage. A 304 can outlive the
    # grace period, at which point a currently listed unpriced ID must remain.
    if not snapshot.retained:
        return
    threshold = cutoff()
    reported = {m.upstream_id: m for m in snapshot.models}
    # Only restored listings carry stale inventory aliases into the merge.
    retained = snapshot.retained
    snapshot.retained = []
    for old in retained:
        if not any(t > threshold for t in old.retained_prices.values()):
            if old.upstream_id not in reported:
                snapshot.price_keys.pop(old.upstream_id, None)
            continue
        current = reported.get(old.upstream_id)
        if current is None:
            snapshot.models.append(old)
            snapshot.retained.append(old)
        else:
            current.prices = old.prices
            current.tariff = old.tariff
            current.price_source = old.price_source
            current.retained_prices = old.retained_prices
            current.has_rates = True


async def retain_sheet(
    current: RateSheet, previous: RateSheet | None, _body: bytes
) -> None:
    if not previous:
        return
    threshold = cutoff()
    for key in previous.tariffs.keys() - current.tariffs.keys():
        seen = previous.last_seen.get(key, previous.checked_at)
        if seen > threshold:
            current.tariffs[key] = previous.tariffs[key]
            current.last_seen[key] = seen
