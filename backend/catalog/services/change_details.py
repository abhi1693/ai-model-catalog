"""Short, unit-aware descriptions shared by the change log and the RSS reader."""

from collections.abc import Iterator, Mapping, Sequence
from datetime import date
from decimal import Decimal, localcontext
from urllib.parse import urlsplit

from ..schemas.catalog import Route
from ..schemas.changes import ChangeDetail, ChangeState, ChangeValue, Kind
from ..schemas.pricing import (
    CacheRates,
    ComparisonField,
    Condition,
    Multiplier,
    PriceEvidence,
    Rate,
    RateOverride,
    Tariff,
)


def money(number: Decimal) -> str:
    whole, _, fraction = format(number, "f").partition(".")
    return "$" + whole + "." + fraction.rstrip("0").ljust(2, "0")


def unit_label(rate: Rate) -> str:
    unit = rate.unit.replace("megapixel_second", "megapixel-second").replace("_", " ")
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
                if isinstance(operand, list):
                    value = ", ".join(map(str, operand))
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


def factors(result: Amounts, rule: Multiplier, scope: str = "") -> None:
    def store(value: object, label: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                store(child, (label + " " + key.replace("_", " ")).strip())
        elif isinstance(value, (Decimal, str, int, float)):
            factor = format(Decimal(str(value)).normalize(), "f")
            name = (label or "Base rates").capitalize()
            result[qualifier(rule.when) + " · " + name, None] = factor + "×"

    store(rule.factor, scope if not isinstance(rule.factor, dict) else "")


def amounts(table: Tariff | None) -> Amounts:
    result: Amounts = {}
    if not table:
        return result
    for rate in table.rates:
        unit = unit_label(rate)
        prefix = (
            ""
            if rate.modality in ("text", "request")
            else rate.modality.replace("_", " ") + " "
        )
        charge = (
            "Song generation"
            if rate.unit == "song"
            else (prefix + rate.direction).capitalize()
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
            factors(result, rule, charge)
    for rule in table.multipliers:
        factors(result, rule)
    return result


def changed_values(previous: Amounts, current: Amounts) -> list[ChangeValue]:
    return [
        ChangeValue(
            label=key[0],
            unit=key[1],
            before=previous.get(key),
            after=current.get(key),
        )
        for key in dict.fromkeys([*previous, *current])
        if previous.get(key) != current.get(key)
    ]


def route_values(route: Route | None, *, include_terms: bool) -> Amounts:
    if route is None:
        return {}
    values = amounts(route.tariff)
    if not include_terms:
        return values
    for name, limit in (
        ("Context window", route.context),
        ("Max output", route.output_limit),
    ):
        if limit is not None:
            values[name, None] = f"{limit:,}"
    values["Source", None] = route.source
    if route.region:
        values["Region", None] = route.region
    for key, sku in sorted(route.skus.items()):
        values[key + " SKU", None] = sku
    if route.tariff:
        for label, day in (
            ("Effective from", route.tariff.effective_from),
            ("Effective until", route.tariff.effective_until),
        ):
            if day:
                values[label, None] = day.isoformat()
        if route.tariff.notes:
            values["Notes", None] = " ".join(route.tariff.notes)
    return values


def route_change(
    kind: Kind, route: str, before: Route | None, after: Route | None
) -> ChangeDetail:
    if before is None:
        action = "Added"
    else:
        action = "Removed" if after is None else "Updated"
    # An arriving or departing route has a single tariff to show. Compare
    # limits and other terms only across two observations of the same route.
    return ChangeDetail(
        kind=kind,
        label=route + " route",
        after=action,
        route_changes=changed_values(
            route_values(before, include_terms=action == "Updated"),
            route_values(after, include_terms=action == "Updated"),
        ),
    )


def unit_change(before: Tariff | None, after: Tariff | None) -> ChangeDetail | None:
    """Pair a single unchanged fee across units without comparing unlike quantities."""
    if not before or not after or len(before.rates) != 1 or len(after.rates) != 1:
        return None
    old, new = before.rates[0], after.rates[0]
    if old.require_match or old.unit == new.unit:
        return None
    if old.model_copy(update={"unit": new.unit}) != new:
        return None
    return ChangeDetail(
        kind="price",
        label="Billing unit",
        before=f"{money(old.price)} {unit_label(old)}",
        after=f"{money(new.price)} {unit_label(new)}",
    )


def sole_priced_route(state: ChangeState) -> Route | None:
    if state.tariff or state.prices or len(state.routes) != 1:
        return None
    route = state.routes[0]
    return route if route.tariff else None


def price_source(state: ChangeState) -> str | None:
    route = sole_priced_route(state)
    return route.source if route else state.price_source


def price_sources(
    before: ChangeState, after: ChangeState
) -> Iterator[tuple[str, str | None, str | None]]:
    """Compare only charges present in both observations, including scoped feeds."""
    left, right = price_source(before), price_source(after)
    if left != right:
        yield "Price source", left, right
    old_routes = {route.id: route for route in before.routes}
    for route in after.routes:
        previous = old_routes.get(route.id)
        if (
            previous
            and previous.source != route.source
            and (previous.source, route.source) != (left, right)
        ):
            yield f"{route.id} route price source", previous.source, route.source
    if not before.tariff or not after.tariff:
        return
    prior = {
        (r.modality, r.direction, r.unit): r.source or left for r in before.tariff.rates
    }
    for rate in after.tariff.rates:
        key = rate.modality, rate.direction, rate.unit
        previous_url, current_url = prior.get(key), rate.source or right
        if (
            key in prior
            and previous_url != current_url
            and (previous_url, current_url) != (left, right)
        ):
            name = (rate.modality + " " + rate.direction).replace("_", " ").capitalize()
            yield name + " price source", previous_url, current_url


def pricing_move(before: ChangeState, after: ChangeState) -> ChangeDetail | None:
    # Only pair a standalone default with a single route. Existing alternatives
    # and regional SKUs have their own billing scopes even when amounts match.
    default, routed = (after, before) if before.routes else (before, after)
    route = sole_priced_route(routed)
    if default.routes or not default.tariff or not route or route.region or route.skus:
        return None
    previous = amounts(before.tariff or route.tariff)
    current = amounts(after.tariff or route.tariff)
    changes = changed_values(previous, current)
    destination = (
        f"from {route.id} route to default" if before.routes else f"to {route.id} route"
    )
    return ChangeDetail(
        kind="price",
        label=f"Pricing moved {destination}",
        after="Rates changed" if changes else "Rates unchanged",
        route_changes=changes or changed_values({}, current),
    )


def reasoning_basis(table: Tariff | None) -> str | None:
    if table:
        for rate in table.rates:
            if (rate.modality, rate.direction, rate.unit) == (
                "text",
                "output",
                "token",
            ):
                if rate.reasoning == rate.price:
                    return "Billed at the output rate"
                if rate.reasoning is None:
                    return "Unknown"
    return None


def rate_changes(
    before: ChangeState, after: ChangeState, kind: Kind
) -> list[ChangeDetail]:
    def prices(state: ChangeState) -> Amounts:
        values = amounts(state.tariff)
        if state.prices and (not state.tariff or kind == "schedule"):
            for label, amount in (
                ("Input", state.prices.input),
                ("Output", state.prices.output),
                ("Cache read", state.prices.cache_read),
                ("Cache write", state.prices.cache_write),
            ):
                if amount is not None:
                    values[label, "per 1M tokens"] = money(amount)
        return values

    if kind == "price" and (move := pricing_move(before, after)):
        return [move]

    results = [
        ChangeDetail(kind=kind, **value.model_dump())
        for value in changed_values(prices(before), prices(after))
    ]
    # A newly confirmed output-rate charge has no separate numeric delta.
    previous, current = reasoning_basis(before.tariff), reasoning_basis(after.tariff)
    if previous and current and previous != current:
        results.append(
            ChangeDetail(
                kind=kind, label="Reasoning tokens", before=previous, after=current
            )
        )
    if (
        kind == "price"
        and len(results) == 2
        and (change := unit_change(before.tariff, after.tariff))
    ):
        results = [change]
    routes = {r.id: r for r in before.routes}
    latest = {r.id: r for r in after.routes}
    for route in sorted(routes.keys() | latest.keys()):
        if routes.get(route) != latest.get(route):
            results.append(
                route_change(kind, route, routes.get(route), latest.get(route))
            )
    if not results:
        results.append(ChangeDetail(kind=kind, label="Pricing rules", after="Updated"))
    return results


def source_host(url: str | None) -> str | None:
    if url is None:
        return None
    return urlsplit(url).hostname


type Conflict = dict[ComparisonField, Decimal | None]


def disagreement(previous: Conflict | None, current: Conflict | None) -> str | None:
    """Only report new, changed or resolved disagreements."""
    if not current:
        if not previous:
            return None
        return "Disagreement resolved" if current is not None else "Removed"
    # A recorded verdict can lack amounts. Adding them is not a new conflict.
    if (
        previous
        and previous.keys() == current.keys()
        and all(
            previous[key] is None or value is None or previous[key] == value
            for key, value in current.items()
        )
    ):
        return None
    labels = [
        key.replace("_", " ") + (f" {money(value)}" if value is not None else "")
        for key, value in current.items()
    ]
    unit = " per 1M tokens" if any(v is not None for v in current.values()) else ""
    return "Different " + ", ".join(labels) + unit


def comparison_index(state: ChangeState) -> dict[str, Conflict]:
    """Ignore binary conversion noise in archived comparison amounts."""
    result: dict[str, Conflict] = {}
    with localcontext(prec=15) as context:
        for row in state.comparisons:
            fields: Conflict = {}
            for key in row.differences:
                value: Decimal | None = (
                    getattr(row, key) if isinstance(row, PriceEvidence) else None
                )
                if value is None:
                    fields[key] = None
                    continue
                amount = context.plus(value)
                base: Decimal | None = getattr(state.prices, key, None)
                # A scheduled rate can match a reference despite a different base.
                if base is None or value == base or amount != context.plus(base):
                    fields[key] = amount
            result[row.source] = fields
    return result


def comparison_changes(
    before: ChangeState, after: ChangeState
) -> Iterator[tuple[str, str]]:
    previous = comparison_index(before)
    current = comparison_index(after)
    for url in sorted(previous.keys() | current.keys()):
        message = disagreement(previous.get(url), current.get(url))
        if message:
            yield url, message


def describe(
    kinds: Sequence[Kind],
    before: ChangeState | None,
    after: ChangeState,
    sources: Mapping[str, str],
    provider: str,
) -> list[ChangeDetail]:
    from ..sources.registry import source_origin

    if not before:
        initial = [
            ChangeDetail(kind="listed", label="Status", after=after.status.capitalize())
        ]
        if after.retirement:
            initial.append(
                ChangeDetail(
                    kind="listed",
                    label="Retirement",
                    after=after.retirement.isoformat(),
                )
            )
        return initial
    result = []
    for kind in kinds:

        def add(
            label: str,
            previous: str | date | None,
            current: str | date | None,
            category: Kind = kind,
        ) -> None:
            if previous == current:
                return
            result.append(
                ChangeDetail(
                    kind=category,
                    label=label,
                    before=str(previous) if previous is not None else None,
                    after=str(current) if current is not None else None,
                )
            )

        if kind in {"price", "schedule"}:
            prices = rate_changes(before, after, kind)
            for price in prices:
                for row in price.route_changes:
                    if row.label == "Source":
                        row.before_origin = source_origin(row.before, provider)
                        row.after_origin = source_origin(row.after, provider)
            result.extend(prices)
        elif kind == "limits":
            for name, old, new in (
                ("Context window", before.context, after.context),
                ("Max input", before.input_limit, after.input_limit),
                ("Max output", before.output_limit, after.output_limit),
            ):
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
            for name, left, right in (
                *price_sources(before, after),
                ("Listing source", before.source, after.source),
                ("Notice source", before.notice_source, after.notice_source),
            ):
                if left == right:
                    continue
                a, b = source_host(left), source_host(right)
                result.append(
                    ChangeDetail(
                        kind=kind,
                        label=name,
                        before=a if a != b else left,
                        after=b if a != b else right,
                        before_origin=source_origin(left, provider),
                        after_origin=source_origin(right, provider),
                    )
                )
            for url, message in comparison_changes(before, after):
                host = (source_host(url) or url).removeprefix("www.")
                feed_label = sources.get(url, host) + " comparison"
                result.append(ChangeDetail(kind=kind, label=feed_label, after=message))
    return result
