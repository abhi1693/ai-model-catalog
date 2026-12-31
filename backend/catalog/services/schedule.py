"""Materialize current standard prices without changing the published rule evidence."""

from datetime import UTC, datetime, timedelta

from ..schemas.catalog import Offering
from ..schemas.estimates import Workload
from ..schemas.pricing import Condition, Rate, RateOverride
from .conditions import attributes, dimensions
from .tariffs import resolve, token_prices

CLOCK = {"date", "utc_days", "utc_hours", "holiday"}


DEFAULTS = CLOCK | {"service_tier", "batch", "region"}


def boundaries(when: Condition, now: datetime) -> list[datetime]:
    result = []
    for key, child in when.items():
        if key == "utc_hours" and isinstance(child, dict):
            for raw in child.values():
                hour, minute = map(int, str(raw).split(":"))
                instant = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if instant > now:
                    result.append(instant)
        elif key == "not" and isinstance(child, dict):
            result.extend(boundaries(child, now))
        elif key in ("any", "all") and isinstance(child, list):
            for group in child:
                result.extend(boundaries(group, now))
    return result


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
    current = resolve(base, rules, attrs, applied, missing)
    for change in timed:
        bound = change.when.get("context")
        if len(change.when) == 1 and isinstance(bound, dict):
            threshold = bound.get("gt", bound.get("gte", 0) - 1)
            if isinstance(threshold, int) and threshold > 0:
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
                        reasoning=tier.reasoning,
                    )
                )
    return current


def schedule(models: list[Offering], now: datetime) -> tuple[list[Offering], datetime]:
    attrs = attributes(Workload(), now)
    until = datetime.combine(
        now.date() + timedelta(days=1), datetime.min.time(), tzinfo=UTC
    )
    result = []
    for item in models:
        tariff = item.tariff
        if not tariff:
            result.append(item)
            continue
        timed = [
            when
            for when in [
                *(r.when for r in tariff.multipliers),
                *(r.when for rate in tariff.rates for r in rate.multipliers),
                *(c.when for rate in tariff.rates for c in rate.overrides),
            ]
            if dimensions(when) & CLOCK
        ]
        if (tariff.effective_from and now.date() < tariff.effective_from) or (
            tariff.effective_until and now.date() >= tariff.effective_until
        ):
            result.append(
                item.model_copy(
                    update={"prices": None, "current_rates": [], "has_rates": False}
                )
            )
            continue
        if not timed:
            result.append(item)
            continue
        for when in timed:
            until = min([until, *boundaries(when, now)])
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
                    "current_rates": rates,
                    "comparison_basis": item.prices if item.comparisons else None,
                    "applied_rules": applied,
                    "has_rates": bool(rates),
                }
            )
        )
    return result, until
