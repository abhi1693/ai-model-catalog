"""Rules for AI/ML API token tables with explicit, deterministic switch times."""

from dataclasses import dataclass
from datetime import date, datetime

from ..schemas.pricing import Condition
from ..services.conditions import CN_BREAKS
from .documents.tables import china_weekday_peak, starting_at
from .references import Object, record, rows, text

PEAK_TABLES = {"deepseek-flash", "deepseek-pro", "tencent-deepseek-flash"}
PROMOTION = "yeta-glm-5-4-discount"


@dataclass(frozen=True)
class Change:
    when: Condition
    units: list[Object]
    start: date | None = None
    end: date | None = None


def calendar_window(calendar: Object) -> tuple[date, date]:
    # Every year used for quotes must have both published and verified dates.
    start = date(min(CN_BREAKS), 1, 1)
    end = date(max(CN_BREAKS) + 1, 1, 1)
    days = calendar["dates"]
    if (
        calendar["id"] != "deepseek-cn-public-holidays"
        or calendar["timezone"] != "Asia/Shanghai"
        or date.fromisoformat(text(calendar["validFrom"])) > start
        or date.fromisoformat(text(calendar["validUntil"])) < end
        or not isinstance(days, list)
    ):
        raise ValueError("Unverified AI/ML API holiday calendar")
    expected = {
        day
        for day in map(date.fromordinal, range(start.toordinal(), end.toordinal()))
        if any(
            first <= day.month * 100 + day.day <= last
            for first, last in CN_BREAKS[day.year]
        )
    }
    published = {date.fromisoformat(text(d)) for d in days}
    if expected != {d for d in published if start <= d < end}:
        raise ValueError("AI/ML API holiday dates changed")
    return start, end


def peak_window(condition: Object) -> Condition:
    if condition.keys() != {"weekdays", "windows"} or condition["weekdays"] != [
        "MON",
        "TUE",
        "WED",
        "THU",
        "FRI",
    ]:
        raise ValueError("Unknown AI/ML API weekday rule")
    intervals = []
    previous = "00:00"
    for window in rows(condition["windows"]):
        start, end = text(window["start"]), text(window["end"])
        # Beyond 16:00 UTC Shanghai is on the following calendar day.
        if window.keys() != {"start", "end"} or not previous <= start < end <= "16:00":
            raise ValueError("Invalid AI/ML API peak hours")
        intervals.append(f"{start} - {end}")
        previous = end
    return china_weekday_peak(" and ".join(intervals))


def peak_change(rules: list[Object], units: object) -> Change:
    parts = {text(rule["id"]): rule for rule in rules}
    if len(rules) != 2 or parts.keys() != {"chinese-public-holiday", "weekday-peak"}:
        raise ValueError("Unexpected AI/ML API peak rules")
    holiday, peak = parts["chinese-public-holiday"], parts["weekday-peak"]
    exception = record(holiday["when"])
    high, low = holiday["priority"], peak["priority"]
    if (
        type(high) is not int
        or type(low) is not int
        or high <= low
        or holiday["units"] != units
        or exception.keys() != {"calendar"}
    ):
        raise ValueError("Ambiguous AI/ML API holiday override")
    start, end = calendar_window(record(exception["calendar"]))
    return Change(peak_window(record(peak["when"])), rows(peak["units"]), start, end)


def scheduled_change(pricing: Object) -> Change | None:
    schedule = record(pricing["schedule"])
    key = text(schedule["id"])
    if key not in PEAK_TABLES and key != PROMOTION:
        return None
    rules = rows(schedule["rules"])
    if (
        pricing["currency"] != "USD"
        or pricing["variable"] is not True
        or pricing["thresholds"]
        or pricing["dimensions"]
        or pricing["variants"]
        or "batch" in pricing
        or schedule["timezone"] != "UTC"
        or schedule["defaultUnits"] != pricing["units"]
        or schedule["defaultThresholds"]
        or any(r["thresholds"] for r in rules)
    ):
        raise ValueError("Unsupported AI/ML API scheduled prices")
    if key in PEAK_TABLES:
        return peak_change(rules, pricing["units"])
    (rule,) = rules
    when = record(rule["when"])
    if rule["id"] != "yeta-list-price" or when.keys() != {"effectiveFrom"}:
        raise ValueError("Unexpected AI/ML API promotion")
    instant = datetime.fromisoformat(text(when["effectiveFrom"]))
    return Change(starting_at(instant), rows(rule["units"]))
