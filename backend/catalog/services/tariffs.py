"""Small, comparable text projection of the full billing table."""

from decimal import Decimal

from ..schemas.pricing import (
    CacheCost,
    CacheRates,
    Condition,
    ContextRate,
    Multiplier,
    Prices,
    Rate,
    RateOverride,
)
from .conditions import dimensions, matches


def context_threshold(when: Condition) -> int | None:
    """Return the last token count before an unconditional context tier."""
    context = when.get("context")
    if len(when) != 1 or not isinstance(context, dict):
        return None
    bound: object = context.get("gt")
    if isinstance(bound, int):
        return bound
    start: object = context.get("gte")
    return start - 1 if isinstance(start, int) else None


def token_prices(rates: list[Rate]) -> Prices | None:
    """Project comparable text rates. Preserve conditional rules separately for quotes."""
    base: dict[str, Decimal | None] = {}
    tiers: dict[int, dict[str, Decimal | None]] = {}
    for rate in rates:
        if rate.modality != "text" or rate.unit != "token":
            continue
        scale = Decimal(1_000_000) / rate.quantity
        prices: list[Rate | RateOverride] = [rate, *rate.overrides]
        for item in prices:
            target = base
            if not isinstance(item, Rate):
                threshold = context_threshold(item.when)
                if threshold is None or threshold <= 0:
                    continue
                target = tiers.setdefault(threshold, {})
                if item.replace_cache:
                    target.update(cache_read=None, cache_write=None)
                if item.replace_reasoning:
                    target["reasoning"] = None
            if item.price is not None:
                target[rate.direction] = item.price * scale
            if item.reasoning is not None:
                target["reasoning"] = item.reasoning * scale
            if item.cache:
                if item.cache.read is not None:
                    target["cache_read"] = item.cache.read * scale
                if isinstance(item.cache.write, Decimal):
                    target["cache_write"] = item.cache.write * scale
    if not {"input", "output"} <= base.keys():
        return None
    current = base.copy()
    rows = []
    for threshold, override in sorted(tiers.items()):
        current.update(override)
        tier: dict[str, object] = {**current, "above_tokens": threshold}
        rows.append(ContextRate.model_validate(tier))
    summary: dict[str, object] = {**base, "tiers": rows}
    return Prices.model_validate(summary)


def factor_for(rule: Multiplier, rate: Rate, *keys: str) -> Decimal:
    """The most specific named factor wins. Unnamed siblings are unchanged."""
    value: object = rule.factor
    for key in (rate.modality, rate.direction, *keys):
        if not isinstance(value, dict):
            break
        value = value.get(key, 1)
    if isinstance(value, (Decimal, int, str, float)):
        return Decimal(str(value))
    return Decimal(1)


def resolve(
    rate: Rate,
    multipliers: list[Multiplier],
    attrs: dict[str, object],
    applied: list[Condition],
    missing: set[str],
) -> Rate:
    """Apply ordered overrides first, then multiply only the covered components."""

    def active(when: Condition) -> bool:
        result = matches(when, attrs)
        if result is None:
            missing.update(k for k in dimensions(when) if attrs.get(k) is None)
        if result and when not in applied:
            applied.append(when)
        return bool(result)

    price = rate.price
    additions = Decimal(0)
    reasoning = rate.reasoning
    cache = rate.cache
    for change in rate.overrides:
        if not active(change.when):
            continue
        if change.price is not None:
            price = change.price
        if change.add is not None:
            additions += change.add
        if change.replace_reasoning or change.reasoning is not None:
            reasoning = change.reasoning
        if change.replace_cache:
            cache = change.cache
        elif change.cache:
            cache = update_cache(cache or CacheCost(), change.cache)
    price += additions
    for rule in multipliers:
        if isinstance(rule.factor, dict) and rate.modality not in rule.factor:
            continue
        if not active(rule.when):
            continue
        price *= factor_for(rule, rate, "price")
        if reasoning is not None:
            reasoning *= factor_for(rule, rate, "reasoning")
        if cache:
            cache = cache.model_copy(update=scale_cache(cache, rule, rate))
            if cache.explicit:
                cache.explicit = cache.explicit.model_copy(
                    update=scale_cache(cache.explicit, rule, rate, "explicit")
                )
    values: dict[str, object] = {
        "price": price,
        "reasoning": reasoning,
        "cache": cache,
        "overrides": [],
    }
    return rate.model_copy(update=values)


def update_cache(base: CacheCost, change: CacheCost) -> CacheCost:
    """Apply a partial override without dropping a zero charge or a typed cache table."""
    return CacheCost(
        read=base.read if change.read is None else change.read,
        write=base.write if change.write is None else change.write,
        storage=base.storage if change.storage is None else change.storage,
        explicit=base.explicit if change.explicit is None else change.explicit,
    )


def scale_cache(
    cache: CacheRates, rule: Multiplier, rate: Rate, *path: str
) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, val in (
        ("read", cache.read),
        ("storage", cache.storage),
        ("write", cache.write),
    ):
        if isinstance(val, dict):
            result[key] = {
                ttl: amount * factor_for(rule, rate, "cache", *path, key, ttl)
                for ttl, amount in val.items()
            }
        elif val is not None:
            result[key] = val * factor_for(rule, rate, "cache", *path, key)
    return result
