from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest

from catalog.services.schedule import schedule
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.rate_fixtures import subq_page
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_sources import read

URL = "https://subq.ai/pricing"


def test_discount_ends_at_the_exact_utc_minute_for_all_three_models() -> None:
    models = parse("subq", subq_page())
    assert [m.upstream_id for m in models] == [
        "subq-savant-1.4",
        "subq-savant-1.5",
        "subq-snap-1.3",
    ]
    assert all(m.price_source == URL for m in models)
    assert source_origin(URL, "subq") == "official"
    before = datetime(2027, 1, 4, 0, 59, 59, tzinfo=UTC)
    end = datetime(2027, 1, 4, 1, tzinfo=UTC)
    active, expires = schedule(models, before)
    assert expires == end and all(m.valid_until == end for m in active)
    assert [m.prices.input for m in active if m.prices] == [
        Decimal("0.05"),
        Decimal("0.05"),
        Decimal("0.02"),
    ]
    for at, savant, snap in [
        (before, "0.305", "0.06"),
        (end, "0.61", "0.12"),
    ]:
        first, second, decision = models
        for row in (first, second):
            assert quote(
                row,
                input_tokens=1_000_000,
                output_tokens=900_000,
                reasoning_tokens=100_000,
                cache_read_tokens=1_000_000,
                at=at,
            ).total == Decimal(savant)
        assert decision.model_type == "decision" and decision.prices
        assert decision.prices.output == 0
        assert quote(
            decision,
            input_tokens=1_000_000,
            image_input_tokens=1_000_000,
            output_tokens=137,
            at=at,
        ).total == Decimal(snap)
        assert quote(decision, cache_read_tokens=1, at=at).total is None
    standard, _ = schedule(models, end)
    assert [m.prices.input for m in standard if m.prices] == [
        Decimal("0.1"),
        Decimal("0.1"),
        Decimal("0.04"),
    ]


def test_updated_deadline_and_regular_sheet_use_published_amounts() -> None:
    models = parse("subq", subq_page("2027-01-07T10:30:00+05:30"))
    assert quote(models[0], input_tokens=1000, at="2027-01-07T04:59Z").total == Decimal(
        "0.00005"
    )
    assert quote(models[0], input_tokens=1000, at="2027-01-07T05:00Z").total == Decimal(
        "0.0001"
    )
    plain = parse("subq", subq_page(None).replace("$0.10", "$0.12"))
    assert quote(plain[0], input_tokens=1000).total == Decimal("0.00012")
    assert plain[0].tariff and not plain[0].tariff.multipliers


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Prices in USD", "Prices in EUR"),
        ("Pay as you go", "Monthly"),
        ("Per 1M tokens", "Per 1K tokens"),
        ("50% off", "30% off"),
        ("Was ", "From "),
        ("</dl>", "<dt>Context premium</dt><dd>$4</dd></dl>"),
        ("$0.50", "$0.50 per 1K"),
        ("$0.005", "$0.05"),
        ("$0.50", "$0.55"),
        ("2027-01-04T01:00:00Z", "2027-01-05T01:00:00Z"),
        ("Cached input tokens", "Input tokens"),
        ("Image input tokens", "Video tokens"),
        ("Free", "Unavailable"),
        ("Savant", "Snap"),
    ],
)
def test_reject_inconsistent_units_promotions_and_models(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse("subq", subq_page().replace(old, new, 1))


def test_subq_keeps_both_prices_and_original_timestamp_on_failure() -> None:
    registry = SourceRegistry(
        providers=tuple(f for f in DEFAULT_SOURCES.providers if f.provider == "subq")
    )
    original = read(registry, {URL: httpx.Response(200, text=subq_page())})
    assert len(original.models) == 3
    for error in (
        httpx.Response(502),
        httpx.Response(200, text=subq_page("2027-01-04T01:00:42Z")),
    ):
        previous = read(registry, {URL: error})
        assert previous.sources[0].stale and previous.models == original.models
        assert previous.sources[0].checked_at == original.sources[0].checked_at
