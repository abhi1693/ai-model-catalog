"""Turn the published NanoGPT discount windows into stable UTC pricing rules."""

import re
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal

from ..schemas.pricing import Condition
from ..services.conditions import WEEKDAYS
from .documents.tables import starting_at
from .listings import decimal
from .references import Object, rows, text

CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
type Interval = tuple[str, str]


def discount(rule: Object) -> Decimal:
    factor = decimal(rule["multiplier"])
    parts = rule["applies_to"]
    if (
        rule["kind"] != "recurring_utc_window"
        or rule["label"] != "off_peak"
        or rule["timezone"] != "UTC"
        or rule.get("effective_until") is not None
        or not isinstance(rule["active"], bool)
        or not 0 < factor < 1
        or decimal(rule["discount_percentage"]) != (1 - factor) * 100
        or not isinstance(parts, list)
        or sorted(parts) != ["cache_read", "completion", "prompt"]
    ):
        raise ValueError("Unsupported NanoGPT discount")
    return factor


def off_peak(windows: list[Object]) -> dict[str, list[Interval]]:
    if not windows:
        raise ValueError("Missing NanoGPT discount windows")
    result: dict[str, list[Interval]] = {day: [] for day in WEEKDAYS}
    for window in windows:
        days = window["days"]
        start, end = text(window["start_time"]), text(window["end_time"])
        if (
            window.keys() != {"days", "start_time", "end_time"}
            or not isinstance(days, list)
            or not days
            or not CLOCK.fullmatch(start)
            or not (end == "24:00" or CLOCK.fullmatch(end))
            or start >= end
        ):
            raise ValueError("Invalid NanoGPT UTC window")
        for day in days:
            if day not in result:
                raise ValueError("Unknown NanoGPT weekday")
            result[day].append((start, end))
    return result


def gap(start: str, end: str) -> Condition:
    lower: Condition = {"utc_hours": {"gte": start}}
    if end == "24:00":
        return lower
    return {"all": [lower, {"utc_hours": {"lt": end}}]}


def peak_rules(rule: Object) -> Iterator[Condition]:
    # Only regular list prices apply before the first discount. Ignore the
    # rotating current_window_valid_* fields, which describe one occurrence.
    yield {"not": starting_at(datetime.fromisoformat(text(rule["effective_from"])))}
    groups: dict[tuple[Interval, ...], list[str]] = {}
    for day, windows in off_peak(rows(rule["windows"])).items():
        groups.setdefault(tuple(sorted(windows)), []).append(day)
    for hours, days in groups.items():
        if not hours:
            yield {"utc_days": {"in": days}}
            continue
        intervals = []
        previous = "00:00"
        for start, end in hours:
            if start < previous:
                raise ValueError("Overlapping NanoGPT discount windows")
            if previous < start:
                intervals.append(gap(previous, start))
            previous = end
        if previous < "24:00":
            intervals.append(gap(previous, "24:00"))
        if intervals:
            yield {"utc_days": {"in": days}, "any": intervals}
