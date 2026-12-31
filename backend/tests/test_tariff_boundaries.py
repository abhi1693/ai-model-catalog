"""Guard billing decisions at the boundary between source data and a quote."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from catalog.schemas.catalog import Source
from catalog.schemas.estimates import Workload
from catalog.schemas.pricing import (
    CacheCost,
    Multiplier,
    PriceReview,
    Rate,
    RateOverride,
    Tariff,
)
from catalog.services.conditions import matches
from catalog.services.discovery import base_rates
from catalog.services.estimates import estimate
from catalog.services.evidence import compare, richer
from catalog.services.merge import enrich
from catalog.services.schedule import schedule
from catalog.services.tariffs import token_prices
from catalog.sources.listings import decimal, listing, tokens
from tests.test_estimates import quote

URL = "https://host.example/rates"
BATCH = {"batch": {"equals": True}}
AT = datetime(2027, 1, 28, tzinfo=UTC)


def offering(cache=None, **fields):
    return listing(
        "alpha",
        "Alpha",
        URL,
        "org/model",
        tokens(Decimal(1), Decimal(2), cache),
        **fields,
    )


@pytest.mark.parametrize(
    "condition, reason",
    [
        ({}, "Empty condition"),
        ({"all": []}, "non-empty condition group"),
        ({"any": [{}]}, "Expected condition"),
        ({"not": 1}, "Expected condition"),
        ({"context": {"gt": 1, "lt": 5}}, "single comparison"),
        ({"region": {"contains": "eu"}}, "Invalid comparison"),
        ({"date": {"gte": "20270101"}}, "ISO date"),
        ({"utc_days": {"in": ["mon", "saturn"]}}, "UTC weekdays"),
    ],
)
def test_invalid_discount_selectors_never_enter_a_tariff(condition, reason):
    with pytest.raises(ValueError, match=reason):
        Multiplier(when=condition, factor=Decimal("0.5"))


def test_incompatible_selectors_do_not_match_even_under_negation():
    for key, value, limit in [("duration", 10, "short"), ("region", "eu", 3)]:
        test = Multiplier(when={"not": {key: {"gt": limit}}}, factor=2)
        assert matches(test.when, {key: value}) is None


def test_duplicate_charges_and_empty_validity_windows_are_rejected():
    rates = offering().tariff.rates
    with pytest.raises(ValueError, match="Duplicate charge"):
        Tariff(rates=[*rates, rates[0]])
    with pytest.raises(ValueError, match="Invalid tariff interval"):
        Tariff(rates=rates, effective_from=AT.date(), effective_until=AT.date())
    with pytest.raises(ValueError, match="Invalid nonnegative decimal"):
        decimal("NaN")
    with pytest.raises(ValueError, match="Invalid model ID"):
        listing("alpha", "Alpha", URL, "org/../other", rates)


def test_effective_dates_are_half_open_for_display_and_estimates():
    model = offering()
    model.tariff.effective_from = AT.date()
    model.tariff.effective_until = date(2027, 1, 29)
    for day in [27, 28, 29]:
        at = AT.replace(day=day)
        (entry,), _ = schedule([model], at)
        result = quote(model, at=at, input_tokens=1)
        if day == 28:
            assert entry.prices.input == 1
            assert result.total == Decimal("0.000001")
        else:
            assert not entry.has_rates and entry.prices is None
            assert base_rates(entry) == []
            assert result.total is None and "outside" in result.warnings[0]
    assert model.has_rates and model.prices.input == 1


def test_unknown_holiday_calendar_withholds_current_rate():
    model = offering(
        multipliers=[Multiplier(when={"holiday": {"equals": "CN"}}, factor=2)]
    )
    (entry,), _ = schedule([model], AT.replace(year=2034))
    assert not entry.has_rates and not base_rates(entry)
    assert entry.tariff == model.tariff


def test_incomplete_quotes_explain_block_plan_and_review_limits():
    model = offering(CacheCost(write=1), cache_block_tokens=128)
    assert (
        "blocks of 128"
        in quote(model, explicit_cache=True, cache_write_tokens=127).warnings[0]
    )
    assert quote(model).warnings == ["No priced quantities supplied."]
    assert (
        "No billable"
        in quote(offering(access="oauth_plan"), input_tokens=1).warnings[0]
    )
    model.price_review = PriceReview(
        reviewed=AT.date(), expires=date(2027, 1, 29), reason="Price correction"
    )
    assert quote(model, input_tokens=1).total == Decimal("0.000001")
    assert (
        "correction" in quote(model, at=AT.replace(day=29), input_tokens=1).warnings[0]
    )
    stale = Source(name="Alpha", url=URL, checked_at=AT, stale=True)
    result = estimate(model, Workload(at=AT, input_tokens=1), [stale])
    assert result.total is None and result.subtotal == Decimal("0.000001")
    assert result.warnings == ["Pricing or listing source is stale."]


def test_only_shared_cache_rates_are_compared_and_direct_rates_are_preserved():
    official = offering(CacheCost(read=0))
    alternate = offering(CacheCost(read=1))
    bare = offering()
    assert compare(official.prices, alternate.prices, URL).differences == ["cache_read"]
    assert compare(official.prices, bare.prices, URL).differences == []
    assert not richer(official, bare)
    assert not richer(official, listing("alpha", "Alpha", URL, "org/model", []))


def test_supplemental_media_inherits_global_discount_without_discounting_direct_text():
    official = offering()
    directory = offering(multipliers=[Multiplier(when=BATCH, factor=Decimal("0.5"))])
    directory.source = "https://directory.example/"
    directory.tariff.rates.append(
        Rate(modality="image", direction="output", unit="image", quantity=1, price=4)
    )
    item = enrich(official, directory)
    result = quote(item, batch=True, images=1, input_tokens=1000)
    assert result.total == Decimal("2.001")


def test_reasoning_multiplier_is_independent_of_the_output_price():
    rule = Multiplier(when=BATCH, factor={"text": {"output": {"reasoning": "0.5"}}})
    model = offering(multipliers=[rule])
    model.tariff.rates[1].reasoning = Decimal(6)
    model.tariff.rates[0].overrides = [
        RateOverride(when={"context": {"gte": 1}}, price=3)
    ]
    assert token_prices(model.tariff.rates).tiers == []
    assert quote(
        model, batch=True, output_tokens=1000, reasoning_tokens=1000
    ).total == Decimal("0.005")


def test_duration_discount_does_not_apply_to_a_flat_cache_write_price() -> None:
    factors: dict[str, object] = {
        "text": {"input": {"cache": {"write": {"5m": "0.5"}}}}
    }
    model = offering(
        CacheCost(write=Decimal(4)),
        multipliers=[Multiplier(when=BATCH, factor=factors)],
    )
    assert quote(model, batch=True, cache_write_tokens=1000).total == Decimal("0.004")


def test_incomplete_predicates_do_not_enable_or_invert_a_discount():
    for invalid in ({"region": None}, {"region": {}}, {"region": {"in": "us"}}):
        assert matches(invalid, {"region": "us"}) is None
        assert matches({"not": invalid}, {"region": "us"}) is None
