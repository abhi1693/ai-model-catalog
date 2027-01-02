"""Comparable billing fields for both default and routed price history."""

from decimal import Decimal
from itertools import combinations

from ..schemas.pricing import (
    CacheCost,
    CacheRates,
    Condition,
    ContextRate,
    ListedPrices,
    Multiplier,
    Prices,
    Rate,
    RateOverride,
    Tariff,
)
from .conditions import matches
from .tariffs import update_cache


def money(number: Decimal) -> str:
    whole, _, fraction = format(number, "f").partition(".")
    return "$" + whole + "." + fraction.rstrip("0").ljust(2, "0")


def unit_label(rate: Rate) -> str:
    unit = {
        "megapixel_second": "megapixel-second",
        "tile_512": "512 × 512 tile",
        "tile_512_step": "512 × 512 tile per step",
        "step": "diffusion step",
    }.get(rate.unit, rate.unit.replace("_", " "))
    if rate.quantity == 1:
        return "per " + unit
    size = "1M" if rate.quantity == 1000000 else f"{rate.quantity:,}"
    return f"per {size} {unit}" + ("es" if rate.unit == "search" else "s")


type Amounts = dict[tuple[str, str | None], str]

OPERATORS = {
    "gt": "> ",
    "gte": "≥ ",
    "lt": "< ",
    "lte": "≤ ",
    "min_items": "≥ ",
    "equals": "",
    "in": "",
}


def qualifier(when: Condition) -> str:
    labels = []
    for key, test in sorted(when.items()):
        name = "WebSocket" if key == "websocket" else key.replace("_", " ").capitalize()
        if isinstance(test, list):
            labels.append(
                "("
                + (" or " if key == "any" else " and ").join(qualifier(r) for r in test)
                + ")"
            )
        elif key == "not" and isinstance(test, dict):
            labels.append("Except " + qualifier(test))
        elif isinstance(test, dict):
            op, operand = next(iter(test.items()))
            if isinstance(operand, bool):
                labels.append(name if operand else "No " + name.lower())
            else:
                if isinstance(operand, list):
                    value = ", ".join(sorted(map(str, operand)))
                else:
                    value = f"{operand:,}" if isinstance(operand, int) else str(operand)
                labels.append(name + " " + OPERATORS[op] + value)
    return " · ".join(labels)


def cache_amounts(result: Amounts, cache: CacheRates, prefix: str, unit: str) -> None:
    if cache.read is not None:
        result[prefix + "cache read", unit] = money(cache.read)
    if isinstance(cache.write, dict):
        for ttl, number in cache.write.items():
            result[prefix + "cache write · " + ttl, unit] = money(number)
    elif cache.write is not None:
        result[prefix + "cache write", unit] = money(cache.write)
    if cache.storage is not None:
        result[prefix + "storage", unit.replace("token", "token-hour")] = money(
            cache.storage
        )


def factors(
    result: dict[str, Decimal], rule: Multiplier, rate: Rate | None = None
) -> None:
    """Discounts on one component multiply, regardless of declaration order."""
    condition = qualifier(rule.when)

    def store(value: object, label: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                store(child, (label + " " + key.replace("_", " ")).strip())
        elif isinstance(value, (Decimal, str, int, float)):
            name = condition + " · " + (label or "Base rates").capitalize()
            result[name] = result.get(name, Decimal(1)) * Decimal(str(value))

    factor: object = rule.factor
    scope = ""
    if rate:
        _, scope = charge_name(rate)
        for key in (rate.modality, rate.direction):
            if isinstance(factor, dict):
                factor = factor.get(key)
    store(factor, scope)


def charge_name(rate: Rate) -> tuple[str, str]:
    prefix = (
        ""
        if rate.modality in ("text", "request")
        else rate.modality.replace("_", " ") + " "
    )
    name = (
        "Song generation"
        if rate.unit == "song"
        else (prefix + rate.direction).capitalize()
    )
    return prefix, name


def billing_terms(result: Amounts, rate: Rate, charge: str) -> None:
    for name, count in (
        ("Minimum charge", rate.minimum),
        ("Included daily", rate.included_daily),
        ("Included monthly", rate.included_monthly),
    ):
        if count is None:
            continue
        # As in the estimator, duration inputs and minimums are seconds.
        unit = (
            "second" if rate.unit in {"hour", "minute"} else rate.unit.replace("_", " ")
        )
        if count != 1:
            unit += "es" if unit == "search" else "s"
        amount = format(count, ",f") if isinstance(count, Decimal) else f"{count:,}"
        if "." in amount:
            amount = amount.rstrip("0").rstrip(".")
        result[charge + " · " + name, None] = f"{amount} {unit}"


def amounts(table: Tariff | None) -> Amounts:
    result: Amounts = {}
    if not table:
        return result
    for label, day in (
        ("Effective from", table.effective_from),
        ("Effective until", table.effective_until),
    ):
        if day:
            result[label, None] = day.isoformat()
    if table.notes:
        result["Notes", None] = " ".join(table.notes)
    adjustments: dict[str, Decimal] = {}
    for rate in table.rates:
        unit = unit_label(rate)
        prefix, charge = charge_name(rate)
        billing_terms(result, rate, charge)
        if rate.additional_unit_price is not None:
            unit = "per first megapixel"
            result[charge, "per additional megapixel"] = money(
                rate.additional_unit_price
            )
        components: list[Rate | RateOverride] = [rate, *rate.overrides]
        for item in components:
            if isinstance(item, Rate):
                if item.require_match:
                    continue
                scope = ""
            else:
                scope = qualifier(item.when) + " · "
                if item.add is not None:
                    result[scope + charge + " add-on", unit] = money(item.add)
            if item.price is not None:
                result[scope + charge, unit] = money(item.price)
            if item.reasoning != item.price and item.reasoning is not None:
                label = (prefix + "reasoning").capitalize()
                result[scope + label, unit] = money(item.reasoning)
            if item.cache:
                values: Amounts = {}
                cache_amounts(values, item.cache, prefix, unit)
                if item.cache.explicit:
                    cache_amounts(
                        values, item.cache.explicit, prefix + "explicit ", unit
                    )
                for (name, measure), amount in values.items():
                    result[scope + name[0].upper() + name[1:], measure] = amount
        for rule in rate.multipliers:
            factors(adjustments, rule, rate)
    for rule in table.multipliers:
        factors(adjustments, rule)
    for name, factor in adjustments.items():
        result[name, None] = format(factor.normalize(), "f") + "×"
    return result


def listed_values(prices: ListedPrices) -> Amounts:
    basis = (
        "Energy with token cap"
        if prices.basis == "energy_cap"
        else "Energy without token cap"
    )
    result: Amounts = {("Billing", None): basis}
    for label, value in (
        ("Listed input", prices.input),
        ("Listed output", prices.output),
        ("Listed cache read", prices.cache_read),
    ):
        if value is not None:
            result[label, "per 1M tokens"] = money(value)
    return result


def summary_values(prices: Prices) -> Amounts:
    """Public prices can be the only record of a scheduled rate or a legacy tier."""
    result: Amounts = {}
    for band in (prices, *prices.tiers):
        prefix = (
            f"Context > {band.above_tokens:,} · "
            if isinstance(band, ContextRate)
            else ""
        )
        for name, amount in (
            ("Input", band.input),
            ("Output", band.output),
            ("Cache read", band.cache_read),
            ("Cache write", band.cache_write),
            ("Reasoning", band.reasoning),
        ):
            if amount is not None:
                result[prefix + name, "per 1M tokens"] = money(amount)
    return result


def inherited_values(rate: Rate, override: RateOverride, values: Amounts) -> None:
    """Include the standard charges that a partial override continues to use."""
    prefix, _ = charge_name(rate)
    scope = qualifier(override.when) + " · "
    unit = unit_label(rate)
    if not override.replace_cache and rate.cache:
        cache = update_cache(rate.cache, override.cache or CacheCost())
        inherited: Amounts = {}
        cache_amounts(inherited, cache, prefix, unit)
        if cache.explicit:
            cache_amounts(inherited, cache.explicit, prefix + "explicit ", unit)
        for (name, measure), amount in inherited.items():
            values.setdefault((scope + name[0].upper() + name[1:], measure), amount)
    if (
        not override.replace_reasoning
        and override.reasoning is None
        and rate.reasoning is not None
    ):
        values[scope + (prefix + "reasoning").capitalize(), unit] = money(
            rate.reasoning
        )


def overlap(left: Condition, right: Condition) -> bool:
    """Distinct choices of the same selector cannot compete for precedence."""
    for key in left.keys() & right.keys():
        a, b = left[key], right[key]
        if key == "not" or not isinstance(a, dict) or not isinstance(b, dict):
            continue
        choices = a.get("in", [a.get("equals")])
        if "equals" not in a and "in" not in a:
            continue
        if all(matches({key: b}, {key: v}) is False for v in choices):
            return False
    return True


def order_changed(
    before: dict[str, RateOverride], after: dict[str, RateOverride]
) -> bool:
    if before.keys() != after.keys() or list(before) == list(after):
        return False
    new_position = {name: i for i, name in enumerate(after)}
    return any(
        new_position[a] > new_position[b] and overlap(before[a].when, before[b].when)
        for a, b in combinations(before, 2)
    )


def reasoning_basis(item: Rate | RateOverride) -> str | None:
    if item.reasoning is None:
        return "Unknown"
    if item.reasoning == item.price:
        return "Billed at the output rate"
    return None


def policy_values(
    before: Tariff | None, after: Tariff | None, left: Amounts, right: Amounts
) -> None:
    """Compare the effects of matching overrides, including cleared inherited prices."""
    if not before or not after:
        return
    previous = {(r.modality, r.direction, r.unit): r for r in before.rates}
    for new in after.rates:
        key = (new.modality, new.direction, new.unit)
        old = previous.get(key)
        if not old or old == new:
            continue
        _, charge = charge_name(new)
        prior = {qualifier(o.when): o for o in old.overrides}
        current = {qualifier(o.when): o for o in new.overrides}
        if order_changed(prior, current):
            left[charge + " · Rule order", None] = " then ".join(prior)
            right[charge + " · Rule order", None] = " then ".join(current)
        if key == ("text", "output", "token"):
            basis_values(old, new, left, right, "")
        for name, rule in current.items():
            match = prior.get(name)
            if not match:
                continue
            if (
                key == ("text", "output", "token")
                and match.replace_reasoning == rule.replace_reasoning
                and old.reasoning is None
                and new.reasoning is None
            ):
                basis_values(match, rule, left, right, name + " · ")
            if (
                match.replace_cache != rule.replace_cache
                or match.replace_reasoning != rule.replace_reasoning
            ):
                inherited_values(old, match, left)
                inherited_values(new, rule, right)


def basis_values(
    old: Rate | RateOverride,
    new: Rate | RateOverride,
    left: Amounts,
    right: Amounts,
    scope: str,
) -> None:
    previous, current = reasoning_basis(old), reasoning_basis(new)
    if previous and current and previous != current:
        left[scope + "Reasoning tokens", None] = previous
        right[scope + "Reasoning tokens", None] = current
