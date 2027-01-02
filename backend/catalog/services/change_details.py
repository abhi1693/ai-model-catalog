"""Short, unit-aware descriptions shared by the change log and the RSS reader."""

from collections.abc import Iterator, Mapping, Sequence
from datetime import date
from decimal import Decimal, localcontext
from urllib.parse import urlsplit

from ..schemas.catalog import Route, modalities
from ..schemas.changes import ChangeDetail, ChangeState, ChangeValue, Kind
from ..schemas.pricing import (
    ComparisonField,
    PriceEvidence,
    Tariff,
)
from .change_rates import (
    Amounts,
    amounts,
    listed_values,
    money,
    policy_values,
    summary_values,
    unit_label,
)


def duration_pair(removed: ChangeValue, added: ChangeValue) -> ChangeValue:
    """Keep old and new time units together without calculating a percentage."""
    label = removed.label
    previous = f"{removed.before} {removed.unit}"
    current = f"{added.after} {added.unit}"
    if label != added.label:
        # Keep both selectors visible if the feed also renamed the audio mode.
        old_mode, _, label = label.partition(" · ")
        new_mode = added.label.partition(" · ")[0]
        previous = old_mode + " · " + previous
        current = new_mode + " · " + current
    return ChangeValue(label=label, before=previous, after=current)


def changed_values(previous: Amounts, current: Amounts) -> list[ChangeValue]:
    changes = [
        ChangeValue(
            label=key[0],
            unit=key[1],
            before=previous.get(key),
            after=current.get(key),
        )
        for key in dict.fromkeys([*previous, *current])
        if previous.get(key) != current.get(key)
    ]
    # Pair only unambiguous meter changes. Keep each mode and unit explicit.
    durations = {"per second", "per minute", "per hour"}
    groups: dict[str, list[int]] = {}
    for index, row in enumerate(changes):
        if row.unit in durations and (row.before is None or row.after is None):
            label = (
                "Streaming · Audio input"
                if row.label == "WebSocket · Audio input"
                else row.label
            )
            groups.setdefault(label, []).append(index)
    paired = set()
    for indexes in groups.values():
        if len(indexes) != 2:
            continue
        i, j = indexes
        if (
            changes[i].after is None
            and changes[j].before is None
            and changes[i].unit != changes[j].unit
        ):
            changes[i] = duration_pair(changes[i], changes[j])
            paired.add(j)
    return [d for i, d in enumerate(changes) if i not in paired]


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
    left = route_values(before, include_terms=action == "Updated")
    right = route_values(after, include_terms=action == "Updated")
    if before and after:
        policy_values(before.tariff, after.tariff, left, right)
    return ChangeDetail(
        kind=kind,
        label=route + " route",
        after=action,
        route_changes=changed_values(left, right),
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


def rate_changes(
    before: ChangeState, after: ChangeState, kind: Kind
) -> list[ChangeDetail]:
    def prices(state: ChangeState) -> Amounts:
        if state.listed_prices:
            return listed_values(state.listed_prices)
        if state.prices and (not state.tariff or kind == "schedule"):
            return summary_values(state.prices)
        return amounts(state.tariff)

    if kind == "price" and (move := pricing_move(before, after)):
        return [move]

    left, right = prices(before), prices(after)
    # These operations return vectors or scores, never generated text. Some
    # feeds pad their input tariff with a zero output column. Compare only
    # billable quantities without altering either published observation.
    output = ("Output", "per 1M tokens")
    modes = modalities(before.outputs)
    if (
        modes in (["embedding"], ["reranking"])
        and modes == modalities(after.outputs)
        and {left.get(output), right.get(output)} == {None, money(Decimal(0))}
    ):
        left.pop(output, None)
        right.pop(output, None)
    policy_values(before.tariff, after.tariff, left, right)
    results = [
        ChangeDetail(kind=kind, **value.model_dump())
        for value in changed_values(left, right)
    ]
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
            detail = route_change(kind, route, routes.get(route), latest.get(route))
            # An attribution change by itself belongs to evidence.
            if detail.after != "Updated" or any(
                row.label != "Source" for row in detail.route_changes
            ):
                results.append(detail)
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
