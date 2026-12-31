"""Three-valued matching. A missing selector must not count as false under negation."""

import operator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from ..schemas.estimates import Workload
from ..schemas.pricing import Condition

# State Council notice content_WS6aed74dcc6d00ca5f9a0e22e.
# The provider publishes UTC windows. Never extrapolate a lunar holiday to another year.
CN_BREAKS = {
    2027: (
        (101, 103),
        (205, 213),
        (403, 405),
        (501, 505),
        (609, 609),
        (915, 915),
        (1001, 1007),
    ),
}
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
OPS = {
    "equals": operator.eq,
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
    "min_items": operator.ge,
}


def attributes(work: Workload, instant: datetime) -> dict[str, Any]:
    now = instant.astimezone(UTC)
    day = now.month * 100 + now.day
    holidays = CN_BREAKS.get(now.year)
    # The New Year notice also establishes whether the break starts on its eve.
    if day == 1231 and now.year + 1 in CN_BREAKS:
        holidays = CN_BREAKS[now.year + 1]
    holiday = (
        None
        if holidays is None
        else "CN"
        if any(lo <= day <= hi for lo, hi in holidays)
        else ""
    )
    known = (
        work.input_tokens
        + work.cache_read_tokens
        + work.cache_write_tokens
        + work.audio_input_tokens
        + work.audio_cached_tokens
        + work.video_input_tokens
        + work.image_input_tokens
        + work.image_cached_tokens
    )
    return {
        **work.model_dump(),
        "date": now.date().isoformat(),
        "utc_hours": now.strftime("%H:%M"),
        "utc_days": WEEKDAYS[now.weekday()],
        "holiday": holiday,
        "duration": work.video_seconds,
        "context": work.context_tokens if work.context_tokens is not None else known,
        "known_tokens": known,
    }


def dimensions(when: Condition) -> set[str]:
    names = set()
    for key, test in when.items():
        if key in {"any", "all"} and isinstance(test, list):
            for child in test:
                names.update(dimensions(child))
        elif key == "not" and isinstance(test, dict):
            names.update(dimensions(test))
        else:
            names.add(key)
    return names


def _compare(key: str, test: Any, attrs: dict[str, Any]) -> bool | None:
    if key == "not":
        result = matches(test, attrs)
        return None if result is None else not result
    if key in {"any", "all"}:
        decisive = key == "any"
        states = {matches(x, attrs) for x in test}
        if decisive in states:
            return decisive
        return None if None in states else not decisive
    val = attrs.get(key)
    if val is None:
        return None
    op, operand = next(iter(test.items()))
    if op == "in":
        return val in operand
    if isinstance(val, (float, int)) and not isinstance(val, bool):
        # Decimal values nested in upstream JSON serialize to strings on disk.
        try:
            val, operand = Decimal(str(val)), Decimal(str(operand))
        except ArithmeticError:
            return None
    try:
        return bool(OPS[op](val, operand))
    except (TypeError, ArithmeticError):
        return None


def matches(when: Condition, attrs: dict[str, Any]) -> bool | None:
    states = {_compare(key, test, attrs) for key, test in when.items()}
    if False in states:
        return False
    return None if None in states else True


def matched_dimensions(when: Condition, attrs: dict[str, Any]) -> set[str]:
    """Only the successful branches of a disjunction provide price evidence."""
    result = set()
    for key, test in when.items():
        if key in {"all", "any"} and isinstance(test, list):
            for branch in test:
                if matches(branch, attrs):
                    result.update(matched_dimensions(branch, attrs))
        elif key == "not" and isinstance(test, dict):
            result.update(dimensions(test))
        else:
            result.add(key)
    return result
