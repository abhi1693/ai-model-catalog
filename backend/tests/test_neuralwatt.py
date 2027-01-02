import json
from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Offering
from catalog.services.change_details import rate_changes
from catalog.services.history import changes, state
from catalog.services.merge import enrich
from catalog.services.pricing_info import describe_prices
from catalog.sources.listings import listing, tokens
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.rate_fixtures import NEURALWATT
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_sources import read

PROVIDER = "neuralwatt"
URL = "https://api.neuralwatt.com/v1/models"


def test_energy_reference_is_separate_from_a_fixed_quote_and_flex_is_already_discounted() -> (
    None
):
    flex, speed, decision = parse(PROVIDER, NEURALWATT)
    assert source_origin(URL, PROVIDER) == "official"
    assert flex.upstream_id == "qwen-3.8-27b-flex" and flex.listed_prices
    assert flex.listed_prices.basis == "energy_cap"
    assert flex.listed_prices.input == Decimal("0.2925")
    assert flex.listed_prices.output == Decimal("2.08")
    assert flex.listed_prices.cache_read == Decimal("0.1625")
    assert flex.context == 262128 and flex.output_limit == 131072
    assert speed.listed_prices and speed.listed_prices.basis == "energy_reference"
    assert speed.listed_prices.cache_read is None
    assert decision.listed_prices and decision.listed_prices.output == 0
    assert decision.output_limit is None and decision.model_type == "decision"
    for item in (flex, speed, decision):
        fallback = listing(
            PROVIDER,
            "Neuralwatt",
            "https://models.dev/api.json",
            item.upstream_id,
            tokens(Decimal(1), Decimal(2)),
        )
        combined = describe_prices(enrich(item, fallback))
        assert combined.listed_prices == item.listed_prices
        assert (
            combined.pricing_status == "variable"
            and combined.variable_reason == "provider_reported"
        )
        assert combined.price_source == URL
        assert not combined.prices and not combined.tariff and not combined.has_rates
        estimate = quote(combined, input_tokens=100_000)
        assert estimate.total is None and not estimate.lines
        assert "energy" in estimate.warnings[0].lower()
        assert Offering.model_validate_json(combined.model_dump_json()) == combined


def test_unpublished_reference_and_missing_cache_price_do_not_become_zero() -> None:
    flex, _, _ = parse(
        PROVIDER,
        NEURALWATT.replace('"pricing_tbd":false', '"pricing_tbd":true', 1).replace(
            '"deprecated":false', '"deprecated":true', 1
        ),
    )
    assert flex.status == "deprecated"
    assert flex.listed_prices is None and not flex.has_rates
    assert "listed_prices" not in flex.model_dump()
    assert quote(flex, input_tokens=1).total is None


def test_reference_changes_say_which_listed_value_changed() -> None:
    old = state(parse(PROVIDER, NEURALWATT)[0])
    new = state(parse(PROVIDER, NEURALWATT.replace("0.2925", "0.281"))[0])
    assert changes(old, new) == ["price"]
    (detail,) = rate_changes(old, new, "price")
    assert (detail.label, detail.before, detail.after, detail.unit) == (
        "Listed input",
        "$0.2925",
        "$0.281",
        "per 1M tokens",
    )
    same = state(parse(PROVIDER, NEURALWATT.replace("0.2925", "0.29250"))[0])
    assert not changes(old, same)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"object":"list"', '"object":"page"'),
        ('"scope":"public"', '"scope":"account"'),
        ('"object":"model"', '"object":"error"'),
        ('"owned_by":"neuralwatt"', '"owned_by":"other"'),
        ('"priority_tier":"speed"', '"priority_tier":"fast"'),
        ('"service_tier":"flex"', '"service_tier":"standard"'),
        ('"pricing_tbd":false', '"pricing_tbd":"false"'),
        ('"currency":"USD"', '"currency":"EUR"'),
        ('"input_per_million":0.2925', '"input_per_million":null'),
        ('"output_per_million":2.08', '"output_per_million":-0.1'),
        ('"cached_output_per_million":null', '"cached_output_per_million":0.5'),
        ('"max_context_length":262128', '"max_context_length":4096'),
        ('"max_output_tokens":131072', '"max_output_tokens":-1'),
        ('"input_modalities":["text","image"]', '"input_modalities":"text"'),
        ('"output_modalities":["text"]', '"output_modalities":["audio"]'),
        ("bison-1", "qwen-3.8-27b-flex"),
    ],
)
def test_reject_ambiguous_billing_and_malformed_inventory(old: str, new: str) -> None:
    with pytest.raises((ValueError, TypeError)):
        parse(PROVIDER, NEURALWATT.replace(old, new, 1))


def test_energy_feed_rejects_empty_refresh_and_keeps_its_last_verification_time() -> (
    None
):
    registry = SourceRegistry(
        providers=tuple(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    )
    error = {URL: httpx.Response(503)}
    assert not read(registry, error).models
    good = read(registry, {URL: httpx.Response(200, text=NEURALWATT)})
    assert len(good.models) == 3 and good.sources[0].checked_at
    for bad in (
        error,
        {
            URL: httpx.Response(
                200, json={"object": "list", "scope": "public", "data": []}
            )
        },
    ):
        result = read(registry, bad)
        assert (
            result.sources[0].stale
            and result.sources[0].checked_at == good.sources[0].checked_at
        )
        assert result.models == good.models


def test_unknown_output_limit_and_legacy_offerings_stay_readable() -> None:
    data = json.loads(NEURALWATT)
    data["data"][0]["metadata"]["limits"]["max_output_tokens"] = None
    model = parse(PROVIDER, json.dumps(data))[0]
    assert model.output_limit is None
    legacy = model.model_dump(exclude={"listed_prices"})
    assert Offering.model_validate(legacy).listed_prices is None


def test_a_reference_is_not_a_missing_tariff_and_replacement_is_explicit() -> None:
    from datetime import date

    from catalog.schemas.pricing import Correction, Tariff
    from catalog.services.corrections import corrected

    model = parse(PROVIDER, NEURALWATT)[0]
    rule = Correction.model_validate(
        {
            "provider": PROVIDER,
            "upstream_id": model.upstream_id,
            "mode": "fill_missing",
            "reviewed": "2027-01-01",
            "expires": "2027-01-03",
            "source": "https://example.org/price",
            "reason": "Fixed plan",
            "tariff": Tariff(rates=tokens(Decimal(1), Decimal(2))),
        }
    )
    today = date(2027, 1, 2)
    assert corrected([model], [rule], today) == [model]
    rule.mode = "replace"
    (fixed,) = corrected([model], [rule], today)
    assert not fixed.listed_prices
    assert quote(fixed, input_tokens=1_000, at="2027-01-02T13:00Z").total == Decimal(
        "0.001"
    )
    assert quote(fixed, input_tokens=1_000, at="2027-01-03T00:00Z").total is None
    assert describe_prices(fixed).pricing_status == "complete"
