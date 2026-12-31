"""Short, unit-aware descriptions shared by the change log and the RSS reader."""

from decimal import Decimal
from urllib.parse import urlsplit

from ..schemas.changes import ChangeDetail, ChangeState, Kind
from ..schemas.pricing import (
    CacheRates,
    Condition,
    Multiplier,
    Rate,
    RateOverride,
    Tariff,
)


def money(number: Decimal) -> str:
    whole, _, fraction = format(number, "f").partition(".")
    return "$" + whole + "." + fraction.rstrip("0").ljust(2, "0")


def unit_label(rate: Rate) -> str:
    if rate.quantity == 1:
        return "per " + rate.unit
    size = "1M" if rate.quantity == 1000000 else f"{rate.quantity:,}"
    return f"per {size} {rate.unit}" + ("es" if rate.unit == "search" else "s")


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
        name = key.replace("_", " ").capitalize()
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
                value = (
                    ", ".join(map(str, operand))
                    if isinstance(operand, list)
                    else f"{operand:,}"
                    if isinstance(operand, int)
                    else str(operand)
                )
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


def factors(result: Amounts, rule: Multiplier, scope: str = "") -> None:
    def store(value: object, label: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                store(child, (label + " " + key.replace("_", " ")).strip())
        else:
            factor = format(Decimal(str(value)).normalize(), "f")
            result[
                qualifier(rule.when) + " · " + (label or "Base rates").capitalize(),
                None,
            ] = factor + "×"

    store(rule.factor, scope if not isinstance(rule.factor, dict) else "")


def amounts(table: Tariff | None) -> Amounts:
    result: Amounts = {}
    if not table:
        return result
    for rate in table.rates:
        unit = unit_label(rate)
        prefix = (
            "" if rate.modality == "text" else rate.modality.replace("_", " ") + " "
        )
        charge = (prefix + rate.direction).capitalize()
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
            if item.reasoning is not None and item.reasoning != item.price:
                result[scope + (prefix + "reasoning").capitalize(), unit] = money(
                    item.reasoning
                )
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
            factors(result, rule, charge)
    for rule in table.multipliers:
        factors(result, rule)
    return result


def rate_changes(
    before: ChangeState, after: ChangeState, kind: Kind
) -> list[ChangeDetail]:
    def prices(state: ChangeState) -> Amounts:
        values = amounts(state.tariff)
        if state.prices and (not state.tariff or kind == "schedule"):
            for field in ("input", "output", "cache_read", "cache_write"):
                amount = getattr(state.prices, field)
                if amount is not None:
                    values[field.replace("_", " ").capitalize(), "per 1M tokens"] = (
                        money(amount)
                    )
        return values

    previous = prices(before)
    current = prices(after)
    results = []
    for key in dict.fromkeys([*previous, *current]):
        if previous.get(key) != current.get(key):
            results.append(
                ChangeDetail(
                    kind=kind,
                    label=key[0],
                    unit=key[1],
                    before=previous.get(key),
                    after=current.get(key),
                )
            )
    routes = {r.id: r for r in before.routes}
    latest = {r.id: r for r in after.routes}
    for route in sorted(routes.keys() | latest.keys()):
        if routes.get(route) != latest.get(route):
            results.append(
                ChangeDetail(
                    kind=kind,
                    label=route + " route",
                    after="Added"
                    if route not in routes
                    else "Removed"
                    if route not in latest
                    else "Updated",
                )
            )
    if not results:
        results.append(ChangeDetail(kind=kind, label="Pricing rules", after="Updated"))
    return results


def describe(
    kinds: list[Kind], before: ChangeState | None, after: ChangeState
) -> list[ChangeDetail]:
    if not before:
        return [
            ChangeDetail(
                kind="listed", label="New model", after=after.status.capitalize()
            )
        ]
    result = []
    for kind in kinds:

        def add(
            label: str, previous: object, current: object, kind: Kind = kind
        ) -> None:
            if previous == current:
                return
            result.append(
                ChangeDetail(
                    kind=kind,
                    label=label,
                    before=str(previous) if previous is not None else None,
                    after=str(current) if current is not None else None,
                )
            )

        if kind in {"price", "schedule"}:
            result.extend(rate_changes(before, after, kind))
        elif kind == "limits":
            for key, name in [
                ("context", "Context window"),
                ("input_limit", "Max input"),
                ("output_limit", "Max output"),
            ]:
                old, new = getattr(before, key), getattr(after, key)
                add(name, f"{old:,}" if old else None, f"{new:,}" if new else None)
        elif kind == "lifecycle":
            add("Status", before.status.capitalize(), after.status.capitalize())
            add("Retirement", before.retirement, after.retirement)
            add(
                "Replacement",
                ", ".join(before.replacements) or None,
                ", ".join(after.replacements) or None,
            )
        elif kind == "capabilities":
            states = {True: "Supported", False: "Unsupported", None: "Unknown"}
            for key in sorted(before.capabilities.keys() | after.capabilities.keys()):
                add(
                    key.replace("_", " ").capitalize(),
                    states[before.capabilities.get(key)],
                    states[after.capabilities.get(key)],
                )
            add(
                "Inputs",
                ", ".join(before.inputs) or None,
                ", ".join(after.inputs) or None,
            )
            add(
                "Outputs",
                ", ".join(before.outputs) or None,
                ", ".join(after.outputs) or None,
            )
        elif kind == "evidence":
            for key, name in [
                ("price_source", "Price source"),
                ("source", "Listing source"),
                ("notice_source", "Notice source"),
            ]:
                left, right = getattr(before, key), getattr(after, key)
                a = urlsplit(left).hostname if left else None
                b = urlsplit(right).hostname if right else None
                add(name, a if a != b else left, b if a != b else right)
            refs = {c.source: c for c in before.comparisons}
            other = {c.source: c for c in after.comparisons}
            for url in sorted(refs.keys() | other.keys()):
                if refs.get(url) != other.get(url):
                    result.append(
                        ChangeDetail(
                            kind=kind,
                            label=(urlsplit(url).hostname or url) + " comparison",
                            after="Removed"
                            if url not in other
                            else "Different "
                            + ", ".join(other[url].differences).replace("_", " ")
                            if other[url].differences
                            else "Base prices match",
                        )
                    )
    return result
