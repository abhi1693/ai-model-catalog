"""AI/ML API lists both scheduled charges and provisional billing as variable."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from catalog.services.schedule import price_window
from tests.aimlapi import body, charge, row
from tests.test_documents import parse
from tests.test_estimates import quote

START = "2026-12-31T05:00:00+01:00"
BREAKS = [
    f"2027-{month:02}-{day:02}"
    for month, first, last in [
        (1, 1, 3),
        (2, 5, 13),
        (4, 3, 5),
        (5, 1, 5),
        (6, 9, 9),
        (9, 15, 15),
        (10, 1, 7),
    ]
    for day in range(first, last + 1)
]
CALENDAR = {
    "id": "deepseek-cn-public-holidays",
    "version": "2026-2027-v1",
    "timezone": "Asia/Shanghai",
    "validFrom": "2026-01-01",
    "validUntil": "2028-01-01",
    "dates": ["2026-01-01", *BREAKS],
}
PEAK = {
    "weekdays": ["MON", "TUE", "WED", "THU", "FRI"],
    "windows": [
        {"start": "01:00", "end": "04:00"},
        {"start": "06:00", "end": "10:00"},
    ],
}


def timed(*, promotion: bool = False) -> str:
    base = [
        charge("provided", 0.66),
        charge("generated", 1.98),
        charge("generated", 1.98, phase="reasoning"),
        charge("cached", 0.022),
    ]
    other = [
        charge("provided", 1.32),
        charge("generated", 3.96),
        charge("generated", 3.5, phase="reasoning"),
        charge("cached", 0.044),
    ]
    sample = row("zhipu/glm-5.4" if promotion else "deepseek/deepseek-v4-pro", *base)
    rules: list[dict[str, object]] = [
        {
            "id": "yeta-list-price" if promotion else "weekday-peak",
            "priority": 1 if promotion else 50,
            "when": {"effectiveFrom": START} if promotion else PEAK,
            "units": other,
            "thresholds": [],
        }
    ]
    if not promotion:
        rules.append(
            {
                "id": "chinese-public-holiday",
                "priority": 100,
                "when": {"calendar": CALENDAR},
                "units": base,
                "thresholds": [],
            }
        )
    prices = sample["pricing"]
    assert isinstance(prices, dict)
    prices.update(
        kind="variable",
        variable=True,
        schedule={
            "id": "yeta-glm-5-4-discount" if promotion else "deepseek-pro",
            "fingerprint": "example",
            "timezone": "UTC",
            "defaultUnits": base,
            "defaultThresholds": [],
            "rules": rules,
        },
    )
    return body(sample)


def test_peak_uses_whole_table_except_on_holidays_and_weekends() -> None:
    (m,) = parse("aimlapi", timed())
    assert m.tariff and m.tariff.effective_until == date(2028, 1, 1)
    assert price_window(m, datetime(2027, 1, 4, 3, 59, tzinfo=UTC)) == (
        True,
        datetime(2027, 1, 4, 4, tzinfo=UTC),
    )
    for instant, peak in [
        ("2027-01-04T00:59Z", False),
        ("2027-01-04T01:00Z", True),
        ("2027-01-04T04:00Z", False),
        ("2027-01-04T06:00Z", True),
        ("2027-01-04T10:00Z", False),
        ("2027-01-09T01:00Z", False),
        ("2027-02-09T01:00Z", False),
    ]:
        result = quote(
            m,
            at=instant,
            input_tokens=1000,
            cache_read_tokens=1000,
            output_tokens=1000,
            reasoning_tokens=1000,
        )
        assert result.total == Decimal("0.008824" if peak else "0.004642")
        assert all(line.source == m.price_source for line in result.lines)
    for when in ("2026-10-09T01:00Z", "2028-01-03T00:00Z"):
        assert quote(m, at=when, input_tokens=1).total is None
    assert quote(m, batch=True, input_tokens=1).total is None


def test_promotion_stops_at_the_exact_offset_instant() -> None:
    (m,) = parse("aimlapi", timed(promotion=True))
    for instant, amount in [
        ("2026-12-31T03:59:59Z", "0.00066"),
        ("2026-12-31T04:00:00Z", "0.00132"),
        ("2027-01-02T01:00:00Z", "0.00132"),
    ]:
        assert quote(m, at=instant, input_tokens=1000).total == Decimal(amount)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"UTC"', '"Asia/Shanghai"'),
        ('"USD"', '"EUR"'),
        ('"variable": true', '"variable": false'),
        ('"defaultThresholds": []', '"defaultThresholds": [{}]'),
        ('"thresholds": []', '"thresholds": [{}]'),
        ('"priority": 100', '"priority": 50'),
        ('"weekday-peak"', '"chinese-public-holiday"'),
        ('"Asia/Shanghai"', '"UTC"'),
        ('"validUntil": "2028-01-01"', '"validUntil": "2027-10-01"'),
        ('"2027-02-05"', '"2027-02-04"'),
        ('"FRI"', '"SAT"'),
        ('"10:00"', '"17:00"'),
        ('"10:00"', '"05:00"'),
        ('"windows": [', '"windows": [{"start": "02:00", "end": "02:30"},'),
        ('"price": 0.66', '"price": 0.6'),
        ('"price": 1.32', '"price": -1'),
        ('"origin": "cached",', '"origin": "cache_write",'),
        ('"schedule": {', '"batch": {}, "schedule": {'),
    ],
)
def test_changed_calendar_or_unusable_table_blocks_refresh(old: str, new: str) -> None:
    sample = timed()
    assert old in sample
    with pytest.raises(ValueError):
        parse("aimlapi", sample.replace(old, new, 1))


@pytest.mark.parametrize("start", ["2027-01-04T04:15", "2027-01-04T04:15:30Z"])
def test_unsupported_promotion_precision_blocks_refresh(start: str) -> None:
    with pytest.raises(ValueError):
        parse("aimlapi", timed(promotion=True).replace(START, start))


def test_unrecognized_schedule_is_not_a_fixed_price() -> None:
    assert not parse("aimlapi", timed().replace('"deepseek-pro"', '"other"'))


def test_new_promotion_constraints_cannot_silently_extend_the_discount() -> None:
    with pytest.raises(ValueError):
        parse("aimlapi", timed(promotion=True).replace("yeta-list-price", "special"))


def test_unsupported_units_in_a_peak_table_cannot_leave_only_the_base_price() -> None:
    sample = timed().replace('"content": "text"', '"content": "image"')
    with pytest.raises(ValueError, match="scheduled units"):
        parse("aimlapi", sample)
