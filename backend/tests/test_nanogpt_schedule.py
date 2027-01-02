from datetime import datetime
from decimal import Decimal

import httpx
import pytest

from catalog.services.history import state
from catalog.services.schedule import schedule
from catalog.sources.nanogpt import feed
from catalog.sources.references import Object, record, rows
from catalog.sources.registry import SourceRegistry
from tests.test_estimates import quote
from tests.test_nanogpt import models, text_model
from tests.test_sources import read

WEEK = ["mon", "tue", "wed", "thu", "fri"]


def adjustment(active: bool = True) -> Object:
    return {
        "kind": "recurring_utc_window",
        "label": "off_peak",
        "timezone": "UTC",
        "multiplier": 0.5,
        "discount_percentage": 50,
        "active": active,
        "effective_from": "2026-08-16T16:00:00.000Z",
        "applies_to": ["prompt", "completion", "cache_read"],
        "windows": [
            {"days": WEEK, "start_time": "00:00", "end_time": "01:00"},
            {"days": WEEK, "start_time": "04:00", "end_time": "06:00"},
            {"days": WEEK, "start_time": "10:00", "end_time": "24:00"},
            {"days": ["sat", "sun"], "start_time": "00:00", "end_time": "24:00"},
        ],
    }


def scheduled(active: bool = True) -> Object:
    full = {
        "inputPer1kTokens": 0.000285,
        "outputPer1kTokens": 0.00114,
        "cacheReadInputPer1kTokens": 0.000006,
    }
    current = {k: v / 2 if active else v for k, v in full.items()}
    return {
        **text_model(
            "deepseek/deepseek-v4.1-flash-1214:thinking",
            prompt=current["inputPer1kTokens"] * 1000,
            completion=current["outputPer1kTokens"] * 1000,
            cacheReadInputPer1kTokens=current["cacheReadInputPer1kTokens"],
        ),
        "effective_pricing": {
            "pricing_type": "scheduled",
            "unit": "per_1k_tokens",
            "currency": "USD",
            "list_price": full,
            "effective_price": current,
            "source": "schedule",
            "valid_until": "2027-01-04T01:00Z" if active else "2027-01-04T04:00Z",
        },
        "pricing_adjustments": [adjustment(active)],
    }


def test_nano_price_is_independent_of_fetch_time_and_order() -> None:
    peak = scheduled(False)
    rows(peak["pricing_adjustments"])[0]["windows"] = list(
        reversed(rows(adjustment()["windows"]))
    )
    (before,) = models(scheduled())
    (after,) = models(peak)
    assert before.prices and before.prices.input == Decimal("0.1425")
    assert state(before) == state(after)
    assert after.upstream_id.endswith(":thinking")
    for at, high, until in [
        ("2027-01-04T00:59Z", False, "2027-01-04T01:00Z"),
        ("2027-01-04T01:00Z", True, "2027-01-04T04:00Z"),
        ("2027-01-04T03:59Z", True, "2027-01-04T04:00Z"),
        ("2027-01-04T04:00Z", False, "2027-01-04T06:00Z"),
        ("2027-01-04T05:59Z", False, "2027-01-04T06:00Z"),
        ("2027-01-04T06:00Z", True, "2027-01-04T10:00Z"),
        ("2027-01-04T09:59Z", True, "2027-01-04T10:00Z"),
        ("2027-01-04T10:00Z", False, None),
        ("2027-01-09T01:01Z", False, None),
        ("2027-01-10T08:59Z", False, None),
        ("2027-01-01T06:00Z", True, None),
        ("2026-08-16T15:59Z", True, None),
        ("2026-08-16T16:00Z", False, None),
    ]:
        result = quote(
            before,
            at=at,
            input_tokens=10000,
            cache_read_tokens=10000,
            output_tokens=1000,
        )
        assert result.total == Decimal("0.00405" if high else "0.002025")
        (item,), _ = schedule([before], datetime.fromisoformat(at))
        assert item.prices and item.prices.cache_read == Decimal(
            "0.006" if high else "0.003"
        )
        if until:
            assert item.valid_until == datetime.fromisoformat(until)


def test_nano_uses_published_utc_intervals_and_multiplier() -> None:
    row = scheduled(False)
    change = rows(row["pricing_adjustments"])[0]
    change.update(
        multiplier=0.8,
        discount_percentage=20,
        windows=[{"days": ["mon"], "start_time": "02:10", "end_time": "03:59"}],
    )
    (model,) = models(row)
    for at, cost in [
        ("2027-01-04T02:09Z", "0.000285"),
        ("2027-01-04T02:10Z", "0.000228"),
        ("2027-01-04T03:59Z", "0.000285"),
        ("2027-01-05T02:15Z", "0.000285"),
    ]:
        assert quote(model, at=at, input_tokens=1000).total == Decimal(cost)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("kind", "fixed"),
        ("timezone", "CST"),
        ("applies_to", ["prompt"]),
        ("active", "yes"),
        ("active", False),
        ("discount_percentage", 60),
        ("multiplier", 0),
        ("effective_from", "2027-01-01T00:00:00"),
        ("effective_until", "2027-01-10T00:00Z"),
        ("windows", []),
        ("windows", [{"days": [], "start_time": "10:00", "end_time": "24:00"}]),
        ("windows", [{"days": ["sun"], "start_time": "02:00", "end_time": "01:00"}]),
        ("windows", [{"days": ["sun"], "start_time": "24:00", "end_time": "24:30"}]),
        ("windows", [{"days": ["sun"], "start_time": "10:60", "end_time": "23:00"}]),
        ("windows", [{"days": ["fun"], "start_time": "01:00", "end_time": "02:00"}]),
        (
            "windows",
            [{"days": ["mon"], "start_time": "00:00", "end_time": "01:00"}] * 2,
        ),
    ],
)
def test_reject_ambiguous_or_incomplete_utc_schedule(key: str, value: object) -> None:
    row = scheduled()
    rows(row["pricing_adjustments"])[0][key] = value
    with pytest.raises(ValueError):
        models(row)


def test_bad_scheduled_charges_retain_the_verified_windows() -> None:
    registry = SourceRegistry(providers=(feed,))

    def prices(row: Object) -> httpx.Response:
        return httpx.Response(200, json={"data": [row]})

    original = read(registry, {feed.url: prices(scheduled())})
    assert not original.sources[0].stale
    cases = [scheduled() for _ in range(7)]
    del cases[0]["pricing_adjustments"]
    del cases[1]["effective_pricing"]
    record(cases[2]["pricing"])["completion"] = 0.015
    record(cases[3]["effective_pricing"])["unit"] = "per_million_tokens"
    record(record(cases[4]["effective_pricing"])["list_price"])[
        "cacheWriteInputPer1kTokens"
    ] = 0.001
    record(cases[5]["pricing"])["audio_input"] = 2
    record(record(cases[6]["effective_pricing"])["effective_price"])[
        "inputPer1kTokens"
    ] = 0.1
    for bad in cases:
        fallback = read(registry, {feed.url: prices(bad)})
        assert fallback.sources[0].stale
        assert fallback.sources[0].checked_at == original.sources[0].checked_at
        assert fallback.models == original.models
