"""A published price change must identify a difference in what the user pays."""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlmodel.ext.asyncio.session import AsyncSession

from catalog.database import Event, database
from catalog.schemas.catalog import Route
from catalog.schemas.changes import ChangeQuery
from catalog.schemas.pricing import (
    CacheCost,
    CacheRates,
    ContextRate,
    Multiplier,
    RateOverride,
)
from catalog.services.change_details import rate_changes
from catalog.services.history import History, changes, state
from catalog.sources.documents import xai
from catalog.sources.listings import listing, tokens
from catalog.sources.models_dev.endpoints import CATALOG
from tests.rate_fixtures import GROK
from tests.test_changes import START, URL, book, sample
from tests.test_documents import parse


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["embedding", "reranking"])
async def test_input_only_operations_keep_their_rate_when_a_zero_output_column_disappears(
    kind: str,
) -> None:
    rates = tokens(Decimal("0.0666"), Decimal(0))
    old = listing("lab", "Lab", CATALOG, "a", rates, kind=kind, outputs=[kind])
    new = listing("lab", "Lab", URL, "a", rates[:1], kind=kind, outputs=[kind])
    new.source = CATALOG
    assert changes(state(new), state(old)) == ["evidence"]
    if kind == "embedding":
        archived = state(old)
        archived.outputs = ["embeddings"]
        assert changes(archived, state(new)) == ["evidence"]
    store = History()
    await store.record(book(old), START)
    await store.record(book(new), START + timedelta(hours=1))
    query = ChangeQuery(provider="lab", upstream_id="a")
    page = await store.read(query)
    (switch,) = page.items
    assert page.last_price_change is None and switch.kinds == ["evidence"]
    assert [d.label for d in switch.details] == ["Price source"]
    assert switch.before and switch.before.prices and switch.before.prices.output == 0
    assert switch.after and switch.after.prices is None

    dearer = listing(
        "lab",
        "Lab",
        URL,
        "a",
        tokens(Decimal("0.10"), Decimal(0))[:1],
        kind=kind,
        outputs=[kind],
    )
    (amount,) = rate_changes(state(old), state(dearer), "price")
    assert (amount.label, amount.before, amount.after) == ("Input", "$0.0666", "$0.10")


@pytest.mark.parametrize(
    ("outputs", "cost"), [(["text"], "0"), ([], "0"), (["embedding"], "0.01")]
)
def test_real_output_charges_remain_distinct_from_an_unknown_rate(
    outputs: list[str], cost: str
) -> None:
    rates = tokens(Decimal(1), Decimal(cost))
    old = state(listing("lab", "Lab", CATALOG, "a", rates, outputs=outputs))
    new = state(listing("lab", "Lab", URL, "a", rates[:1], outputs=outputs))
    (change,) = rate_changes(old, new, "price")
    assert change.label == "Output" and change.after is None
    assert change.before == ("$0.00" if cost == "0" else "$0.01")


@pytest.mark.anyio
async def test_unchanged_grok_bill_keeps_only_source_switch_for_new_and_saved_events() -> (
    None
):
    row, *_ = parse("xai", GROK)
    row.source = CATALOG
    direct = state(row).model_copy(deep=True)
    assert row.tariff
    row.price_source = CATALOG
    row.tariff.rates[0].overrides[0].replace_cache = False
    row.tariff.multipliers[0].factor = {"text": 2}
    row.tariff.multipliers.reverse()
    previous = state(row)
    assert changes(previous, direct) == ["evidence"]
    store = History()
    await store.record(book(row), START)
    row.price_source = xai.URL
    row.tariff = direct.tariff
    checked = START + timedelta(hours=1)
    await store.record(book(row), checked)
    normalized = state(row).model_copy(deep=True)
    assert row.tariff
    row.tariff.multipliers.reverse()
    row.tariff.rates.reverse()
    await store.record(book(row), START + timedelta(hours=2))
    assert changes(normalized, state(row)) == []
    # Older servers persisted reorders as price changes. Keep the cursor but
    # suppress the row and do not advance the most recent real price change.
    async with AsyncSession(await database()) as db, db.begin():
        db.add(
            Event(
                provider=row.provider,
                model=row.upstream_id,
                observed=START + timedelta(hours=3),
                kinds=["price"],
                previous=normalized.model_dump(mode="json"),
                current=state(row).model_dump(mode="json"),
            )
        )
    page = await store.read(
        ChangeQuery(
            provider=row.provider, upstream_id=row.upstream_id, limit=1, compact=True
        )
    )
    assert not page.has_more and page.last_price_change is None
    (switch,) = page.items
    assert switch.kinds == ["evidence"] and switch.observed_at == checked
    (source,) = switch.details
    assert (source.label, source.before_origin, source.after_origin) == (
        "Price source",
        "third_party",
        "official",
    )
    assert not (await store.read(ChangeQuery(kind="price"))).items
    assert (
        await store.read(ChangeQuery(kind="price", include_price_sources=True))
    ).items[0].id == switch.id
    row.tariff.multipliers[0].factor = {"text": "0.7"}
    await store.record(book(row), START + timedelta(hours=4))
    page = await store.read(
        ChangeQuery(provider=row.provider, upstream_id=row.upstream_id, kind="price")
    )
    assert page.last_price_change == START + timedelta(hours=4)
    (real,) = page.items
    (rate,) = real.details
    assert (rate.label, rate.before, rate.after) == ("Batch · Text", "0.8×", "0.7×")


def test_reordered_route_rates_and_nested_multipliers_have_no_price_change() -> None:
    row = sample()
    assert row.tariff
    row.tariff.rates[0].multipliers = [
        Multiplier(when={"batch": {"equals": True}}, factor=Decimal("0.8")),
        Multiplier(
            when={"region": {"equals": "us"}}, factor={"text": {"input": "1.1"}}
        ),
    ]
    row.routes = [
        Route(id="east", source=URL, tariff=row.tariff),
        Route(id="west", source=URL),
    ]
    before = state(row)
    after = before.model_copy(deep=True)
    after.routes.reverse()
    table = after.routes[-1].tariff
    assert table
    table.rates[0].multipliers.reverse()
    table.rates.reverse()
    assert changes(before, after) == []
    assert rate_changes(before, after, "price") == []
    after.routes[-1].source = xai.URL
    assert changes(before, after) == ["evidence"]


def test_explain_billing_terms_and_distinguish_zero_from_unpublished() -> None:
    original = state(sample())
    latest = original.model_copy(deep=True)
    assert latest.tariff
    latest.tariff.notes = ["Regional rates apply."]
    latest.tariff.effective_from = START.date()
    latest.tariff.effective_until = START.date() + timedelta(days=14)
    rate = latest.tariff.rates[0]
    rate.minimum = Decimal("100.50")
    rate.included_daily = 0
    rate.included_monthly = 5000
    diff = {
        d.label: (d.before, d.after) for d in rate_changes(original, latest, "price")
    }
    assert diff == {
        "Effective from": (None, "2027-01-05"),
        "Effective until": (None, "2027-01-19"),
        "Notes": (None, "Regional rates apply."),
        "Input · Minimum charge": (None, "100.5 tokens"),
        "Input · Included daily": (None, "0 tokens"),
        "Input · Included monthly": (None, "5,000 tokens"),
    }
    assert changes(original, latest) == ["price"]
    removed = {d.label: d.before for d in rate_changes(latest, original, "price")}
    assert removed == {name: new for name, (_, new) in diff.items()}


def test_policy_change_cannot_hide_an_actual_cache_or_reasoning_removal() -> None:
    before = state(sample("1"))
    assert before.tariff
    incoming, outgoing = before.tariff.rates
    incoming.cache = CacheCost(
        read=Decimal("0.1"),
        write={"5m": Decimal(0)},
        explicit=CacheRates(read=Decimal("0.05")),
    )
    incoming.overrides = [
        RateOverride(
            when={"batch": {"equals": True}}, cache=CacheCost(read=Decimal("0.05"))
        )
    ]
    outgoing.reasoning = outgoing.price
    outgoing.overrides = [
        RateOverride(when={"batch": {"equals": True}}, price=Decimal(2))
    ]
    after = before.model_copy(deep=True)
    assert after.tariff
    after.tariff.rates[0].overrides[0].replace_cache = True
    after.tariff.rates[1].overrides[0].replace_reasoning = True
    assert changes(before, after) == ["price"]
    actual = {
        d.label: (d.before, d.after) for d in rate_changes(before, after, "price")
    }
    assert actual == {
        "Batch · Cache write · 5m": ("$0.00", None),
        "Batch · Explicit cache read": ("$0.05", None),
        "Batch · Reasoning": ("$3.00", None),
    }


def test_overlapping_overrides_keep_their_billing_precedence() -> None:
    before = state(sample())
    assert before.tariff
    before.tariff.rates[0].overrides = [
        RateOverride(when={"context": {"gt": 100}}, price=Decimal(1)),
        RateOverride(when={"context": {"gt": 200}}, price=Decimal(2)),
    ]
    after = before.model_copy(deep=True)
    assert after.tariff
    after.tariff.rates[0].overrides.reverse()
    assert changes(before, after) == ["price"]
    (order,) = rate_changes(before, after, "price")
    assert order.label == "Input · Rule order"
    assert (order.before, order.after) == (
        "Context > 100 then Context > 200",
        "Context > 200 then Context > 100",
    )


def test_scheduled_and_summary_only_rates_include_tiers_and_reasoning() -> None:
    before = state(sample())
    after = before.model_copy(deep=True)
    assert after.prices
    after.prices.reasoning = Decimal("0.38")
    after.prices.tiers = [
        ContextRate(above_tokens=1000, input=Decimal(1), output=Decimal(2))
    ]
    for kind in ("schedule", "price"):
        if kind == "price":
            before.tariff = after.tariff = None
        assert changes(before, after) == [kind]
        assert {d.label: d.after for d in rate_changes(before, after, kind)} == {
            "Reasoning": "$0.38",
            "Context > 1,000 · Input": "$1.00",
            "Context > 1,000 · Output": "$2.00",
        }


def test_meter_changes_keep_each_duration_price_and_condition_visible() -> None:
    *_, transcribe = parse("xai", GROK)
    latest = state(transcribe)
    before = latest.model_copy(deep=True)
    assert before.tariff
    old = before.tariff.rates[0]
    old.price = Decimal("0.0016667")
    old.unit = "minute"
    old.overrides = [
        RateOverride(when={"websocket": {"equals": True}}, price=Decimal("0.0033333"))
    ]
    details = rate_changes(before, latest, "price")
    assert [(d.label, d.before, d.after, d.unit) for d in details] == [
        ("Audio input", "$0.0016667 per minute", "$0.10 per hour", None),
        (
            "Audio input",
            "WebSocket · $0.0033333 per minute",
            "Streaming · $0.20 per hour",
            None,
        ),
    ]
    old.overrides[0].when = {"batch": {"equals": True}}
    base, removed, added = rate_changes(before, latest, "price")
    assert base.before == "$0.0016667 per minute"
    assert removed.label == "Batch · Audio input" and removed.after is None
    assert added.label == "Streaming · Audio input" and added.before is None


def test_repeated_discounts_are_multiplicative_even_with_the_same_condition() -> None:
    before = state(sample("1"))
    assert before.tariff
    adjustment = Multiplier.text(
        when={"batch": {"equals": True}}, factor=Decimal("0.8")
    )
    before.tariff.multipliers = [adjustment, adjustment]
    after = before.model_copy(deep=True)
    assert after.tariff
    after.tariff.multipliers.pop()
    (changed,) = rate_changes(before, after, "price")
    assert (changed.label, changed.before, changed.after) == (
        "Batch · Text",
        "0.64×",
        "0.8×",
    )


def test_rate_level_multipliers_keep_distinct_input_and_output_charges() -> None:
    before = state(sample("1"))
    assert before.tariff
    adjustment = Multiplier.text(
        when={"batch": {"equals": True}}, factor=Decimal("0.8")
    )
    for rate in before.tariff.rates:
        rate.multipliers = [adjustment]
    after = before.model_copy(deep=True)
    assert after.tariff
    after.tariff.rates[0].multipliers = []
    (changed,) = rate_changes(before, after, "price")
    assert (changed.label, changed.before, changed.after) == (
        "Batch · Input",
        "0.8×",
        None,
    )


def test_reasoning_at_the_output_rate_is_a_real_change_within_a_tier() -> None:
    old = state(sample())
    assert old.tariff
    old.tariff.rates[1].overrides = [
        RateOverride(when={"batch": {"equals": True}}, price=Decimal("1.5"))
    ]
    new = old.model_copy(deep=True)
    assert new.tariff
    new.tariff.rates[1].overrides[0].reasoning = Decimal("1.50")
    assert changes(old, new) == ["price"]
    (changed,) = rate_changes(old, new, "price")
    assert (changed.label, changed.before, changed.after) == (
        "Batch · Reasoning tokens",
        "Unknown",
        "Billed at the output rate",
    )
    (withdrawn,) = rate_changes(new, old, "price")
    assert withdrawn.after == "Unknown"


def test_redundant_condition_reordering_does_not_price_the_same_options_twice() -> None:
    before = state(sample())
    assert before.tariff
    before.tariff.rates[1].overrides = [
        RateOverride(
            when={"service_tier": {"in": ["fast", "priority"]}}, price=Decimal("1.5")
        ),
        RateOverride(when={"service_tier": {"equals": "flex"}}, price=Decimal("0.5")),
    ]
    after = before.model_copy(deep=True)
    assert after.tariff
    after.tariff.rates[1].overrides[0].when = {
        "service_tier": {"in": ["priority", "fast"]}
    }
    assert not changes(before, after)
    after.tariff.rates[1].overrides.reverse()
    assert not changes(before, after)


def test_duration_minimum_is_in_seconds_even_when_the_charge_is_per_hour() -> None:
    *_, transcribe = parse("xai", GROK)
    old = state(transcribe)
    assert old.tariff
    old.tariff.rates[0].minimum = Decimal(1)
    new = old.model_copy(deep=True)
    assert new.tariff
    new.tariff.rates[0].minimum = Decimal(10)
    (changed,) = rate_changes(old, new, "price")
    assert (changed.label, changed.before, changed.after) == (
        "Audio input · Minimum charge",
        "1 second",
        "10 seconds",
    )


def test_nested_conditions_and_declared_reasoning_differences_remain_visible() -> None:
    old = state(sample())
    assert old.tariff
    output = old.tariff.rates[1]
    output.reasoning = Decimal(1)
    output.overrides = [
        RateOverride(when={"not": {"batch": {"equals": True}}}, price=Decimal(2)),
        RateOverride(when={"not": {"region": {"equals": "us"}}}, price=Decimal(4)),
    ]
    new = old.model_copy(deep=True)
    assert new.tariff
    new.tariff.rates[1].overrides.reverse()
    new.tariff.rates[1].reasoning = Decimal("1.1")
    details = {d.label: d.after for d in rate_changes(old, new, "price")}
    assert details == {
        "Reasoning": "$1.10",
        "Output · Rule order": "Except Region us then Except Batch",
    }
