"""Materialize current standard prices without changing the published rule evidence."""

from datetime import UTC, date, datetime, timedelta

from ..schemas.catalog import Offering
from ..schemas.estimates import Workload
from ..schemas.pricing import Condition, Rate, RateOverride
from .conditions import attributes, dimensions, matches
from .pricing_info import describe_prices
from .tariffs import context_threshold, resolve, token_prices

CLOCK = {"date", "utc_days", "utc_hours", "holiday"}


DEFAULTS = CLOCK | {"service_tier", "batch", "region"}


def boundaries(when: Condition, now: datetime) -> list[datetime]:
    result = []
    for key, child in when.items():
        if key == "utc_hours" and isinstance(child, dict):
            for op, raw in child.items():
                hour, minute = map(int, str(raw).split(":"))
                instant = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                # Conditions compare minute-precision strings. An inclusive end
                # or strict start changes only when the following minute begins.
                if (
                    op in {"lte", "gt", "equals"}
                    and instant + timedelta(minutes=1) > now
                ):
                    result.append(instant + timedelta(minutes=1))
                if op not in {"lte", "gt"} and instant > now:
                    result.append(instant)
        elif key == "not" and isinstance(child, dict):
            result.extend(boundaries(child, now))
        elif key in ("any", "all") and isinstance(child, list):
            for group in child:
                result.extend(boundaries(group, now))
    return result


def midnight_after(now: datetime) -> datetime:
    return datetime.combine(
        now.date() + timedelta(days=1), datetime.min.time(), tzinfo=UTC
    )


def price_window(item: Offering, now: datetime) -> tuple[bool, datetime | None]:
    """The next possible pricing boundary for this model, independent of other models."""
    tariff = item.tariff
    if not tariff:
        return False, None
    timed = [
        when
        for when in [
            *(r.when for r in tariff.multipliers),
            *(r.when for rate in tariff.rates for r in rate.multipliers),
            *(c.when for rate in tariff.rates for c in rate.overrides),
        ]
        if dimensions(when) & CLOCK
    ]
    days: list[date] = []
    if tariff.effective_until is not None:
        days.append(tariff.effective_until)
    if item.price_review is not None:
        days.append(item.price_review.expires)
    if item.retirement is not None and item.retirement > now.date():
        days.append(item.retirement)
    limits = [datetime.combine(day, datetime.min.time(), tzinfo=UTC) for day in days]
    if timed:
        limits.append(midnight_after(now))
        for when in timed:
            limits.extend(boundaries(when, now))
    return bool(timed), min(limits, default=None)


def current_rate(
    rate: Rate,
    model: Offering,
    attrs: dict[str, object],
    applied: list[Condition],
    missing: set[str],
) -> Rate:
    assert model.tariff is not None
    eligible = (
        rate.multipliers
        if rate.source
        else [*model.tariff.multipliers, *rate.multipliers]
    )
    rules = [rule for rule in eligible if dimensions(rule.when) <= DEFAULTS]
    timed = [
        change
        for change in rate.overrides
        if dimensions(change.when) <= DEFAULTS | {"context"}
    ]
    base = rate.model_copy(update={"overrides": timed})
    # A required time window has no fallback price once it closes. Leave
    # workload-specific choices (such as video resolution) for the quote.
    if (
        rate.require_match
        and rate.overrides
        and all(dimensions(change.when) <= CLOCK for change in rate.overrides)
        and not any(matches(change.when, attrs) for change in rate.overrides)
    ):
        missing.add("date")
    current = resolve(base, rules, attrs, applied, missing)
    for change in timed:
        # Publish only the context breaks in the active standard table.
        selectors = {k: v for k, v in change.when.items() if k != "context"}
        if not matches(selectors, attrs):
            continue
        threshold = context_threshold({"context": change.when.get("context")})
        if threshold is not None and threshold > 0:
            tier = resolve(
                base, rules, {**attrs, "context": threshold + 1}, [], missing
            )
            current.overrides.append(
                RateOverride(
                    when={"context": {"gt": threshold}},
                    price=tier.price,
                    cache=tier.cache,
                    # The resolved input tier is a complete table. A missing
                    # charge here must clear the previous tier's price.
                    replace_cache=rate.direction == "input",
                    replace_reasoning=rate.direction == "output",
                    reasoning=tier.reasoning,
                )
            )
    return current


def schedule(models: list[Offering], now: datetime) -> tuple[list[Offering], datetime]:
    now = now.astimezone(UTC)
    attrs = attributes(Workload(), now)
    until = midnight_after(now)
    result = []
    for item in models:
        if item.retirement and now.date() >= item.retirement:
            item = item.model_copy(update={"status": "retired"})
        tariff = item.tariff
        if not tariff:
            result.append(item)
            continue
        if (tariff.effective_from and now.date() < tariff.effective_from) or (
            tariff.effective_until and now.date() >= tariff.effective_until
        ):
            result.append(
                item.model_copy(
                    update={"prices": None, "current_rates": [], "valid_until": None}
                )
            )
            continue
        timed, end = price_window(item, now)
        if end and end > now:
            until = min(until, end)
        if not timed:
            result.append(item.model_copy(update={"valid_until": end}) if end else item)
            continue
        applied: list[Condition] = []
        missing: set[str] = set()
        rates: list[Rate] = [
            current_rate(r, item, attrs, applied, missing) for r in tariff.rates
        ]
        if missing:
            rates.clear()
        result.append(
            item.model_copy(
                update={
                    "prices": token_prices(rates),
                    "valid_until": end if rates else None,
                    "current_rates": rates,
                    "comparison_basis": item.prices if item.comparisons else None,
                    "applied_rules": applied,
                }
            )
        )
    return [describe_prices(m) for m in result], until
