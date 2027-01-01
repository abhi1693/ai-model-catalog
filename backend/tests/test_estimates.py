from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from catalog.api import application as api
from catalog.schemas.catalog import Catalog, Offering, Source
from catalog.schemas.estimates import Estimate
from catalog.schemas.pricing import Correction, Multiplier
from catalog.sources import openrouter
from catalog.sources.models_dev.parser import block
from catalog.sources.models_dev.pricing import RichCost
from tests import startup
from tests.test_rich import Remote, provider

TIME = "2027-01-28T07:30:00Z"


def example(cost: RichCost | None = None) -> Offering:
    data = provider(price="2")
    if cost is not None:
        data["models"]["org/model"]["cost"] = cost
    return block("alpha", data).models[0]


@pytest.fixture
def client(remote: Remote) -> Iterator[TestClient]:
    with TestClient(api.app, base_url="http://localhost:8100") as test:
        startup.publish(test)
        yield test


def get(client: TestClient, **kwargs: str | bool | float | None) -> Response:
    params = {"provider": "alpha", "upstream_id": "org/model", "at": TIME, **kwargs}
    return client.get("/v1/estimate", params=params)


def quote(model: Offering, **kwargs: object) -> Estimate:
    from catalog.schemas.estimates import Workload
    from catalog.services.estimates import estimate

    source = Source(
        name="Alpha", url=model.source, checked_at=datetime.now(UTC), stale=False
    )
    return estimate(model, Workload.model_validate({"at": TIME, **kwargs}), [source])


def test_exact_boundary_cache_tier_and_scoped_batch(client: TestClient) -> None:
    response = get(
        client,
        input_tokens=90000,
        cache_read_tokens=10000,
        output_tokens=1000,
        batch=True,
        images=2,
        searches=1,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert Decimal(result["total"]) == Decimal("0.185")
    assert result["currency"] == "USD"
    assert result["applied"] and result["sources"][0]["name"] == "Models.dev"
    assert Decimal(
        get(
            client, input_tokens=90001, cache_read_tokens=10000, output_tokens=1000
        ).json()["total"]
    ) == Decimal("0.285003")
    assert Decimal(
        get(client, cache_write_tokens=10000, cache_ttl="1h").json()["total"]
    ) == Decimal("0.04")


def test_no_false_quotes_or_lost_zero(client: TestClient) -> None:
    invalid: Sequence[Mapping[str, str | int | bool]] = [
        {"input_tokens": -1},
        {"at": "2027-02-01T00:00:00"},
        {"extra": True},
        {"output_tokens": 10**16},
    ]
    for params in invalid:
        assert get(client, **params).status_code == 422
    assert get(client, provider="wrong").status_code == 404
    unpriced: Sequence[Mapping[str, str | int | bool]] = [
        {"cache_write_tokens": 20},
        {"input_tokens": 1000, "service_tier": "unexpected"},
        {"audio_input_tokens": 1},
        {"input_tokens": 1, "region": "unknown"},
        {"output_tokens": 999999},
    ]
    for params in unpriced:
        result = get(client, **params).json()
        assert result["total"] is None and result["warnings"]
    free = example({"text": {"input": {"price": 0}, "output": {"price": 1}}})
    assert quote(free, input_tokens=2000).total == Decimal(0)


def test_composite_time_condition_chinese_holidays_and_missing_calendar() -> None:
    windows = [
        {"all": [{"utc_hours": {"gte": start}}, {"utc_hours": {"lt": end}}]}
        for start, end in [("01:00", "04:00"), ("06:00", "10:00")]
    ]
    peak = {
        "utc_days": {"in": ["mon", "tue", "wed", "thu", "fri"]},
        "any": windows,
        "not": {"holiday": {"equals": "CN"}},
    }
    m = example(
        {
            "text": {
                "input": {"price": "0.15", "cache": {"read": "0.003"}},
                "output": {"price": "0.60"},
            },
            "multipliers": [{"when": peak, "factor": 2}],
        }
    )
    for at, price in [
        (TIME, "0.04230"),
        ("2027-01-28T04:00:00Z", "0.02115"),
        ("2027-01-28T11:30:00+05:30", "0.04230"),
        ("2027-01-01T07:30:00Z", "0.02115"),
        ("2027-01-24T01:00:00Z", "0.02115"),
    ]:
        assert quote(
            m, at=at, input_tokens=100000, cache_read_tokens=50000, output_tokens=10000
        ).total == Decimal(price)
    assert quote(m, at="2030-01-01T02:00:00Z", input_tokens=1).total is None


def test_schedule_cache_storage_search_quota_and_service_tier() -> None:
    m = example(
        {
            "text": {
                "input": {"price": "1.50", "cache": {"read": "0.15", "storage": 1}},
                "output": {"price": "7.5"},
            },
            "web_search": {"price": 14},
            "multipliers": [
                {"when": {"date": {"lt": "2027-02-01"}}, "factor": {"text": "0.5"}},
                {
                    "when": {"service_tier": {"equals": "priority"}},
                    "factor": {
                        "text": {
                            "input": {"price": "1.8", "cache": {"read": "1.8"}},
                            "output": "1.8",
                        }
                    },
                },
            ],
        }
    )
    assert m.tariff is not None
    m.tariff.rates[2].included_monthly = 5000
    args = {
        "service_tier": "priority",
        "input_tokens": 10000,
        "cache_read_tokens": 10000,
        "output_tokens": 10000,
        "storage_token_hours": 1000000,
        "searches": 10,
        "searches_used": 4992,
    }
    assert quote(m, **args).total == Decimal("0.61035")
    assert quote(m, **args, at="2027-02-01T00:00:00Z").total == Decimal("1.19270")
    assert quote(m, searches=10).total is None


def test_media_rule_requires_resolution_and_uses_units() -> None:
    m = example(
        {
            "video": {
                "output": {
                    "unit": "second",
                    "price": 1,
                    "overrides": [
                        {
                            "when": {
                                "resolution": {"equals": "4K"},
                                "generate_audio": {"equals": True},
                            },
                            "price": 3,
                        }
                    ],
                }
            }
        }
    )
    assert quote(
        m, video_seconds="1.25", resolution="4K", generate_audio=True
    ).total == Decimal("3.75")
    assert quote(m, video_seconds="1.25", generate_audio=True).total is None
    assert quote(
        m, video_seconds="1.25", resolution="720p", generate_audio=False
    ).total == Decimal("1.25")


def test_router_overnight_fee_and_reasoning_breakdown() -> None:
    m = openrouter.parse(
        {
            "data": [
                {
                    "id": "org/test",
                    "name": "Routed",
                    "architecture": {"output_modalities": ["text"]},
                    "pricing": {
                        "prompt": "0.000001",
                        "completion": "0.000002",
                        "internal_reasoning": "0.000003",
                        "request": "0.01",
                        "overrides": [
                            {
                                "utc_start": 1500,
                                "utc_end": 100,
                                "prompt": "0.0000005",
                                "completion": "0.000001",
                                "internal_reasoning": "0.000002",
                            }
                        ],
                    },
                }
            ]
        }
    )[0]
    q = quote(
        m,
        at="2027-01-28T23:00:00Z",
        input_tokens=2000,
        reasoning_tokens=1000,
        requests=2,
    )
    assert q.total == Decimal("0.026")
    assert len(q.lines) == 3
    assert quote(m, at="2027-01-28T01:00:00Z", input_tokens=2000).total == Decimal(
        "0.012"
    )


def test_mcp_supports_same_quote(client: TestClient) -> None:
    from tests.test_discovery import rpc

    params = {
        "provider": "alpha",
        "upstream_id": "org/model",
        "workload": {"at": TIME, "input_tokens": 5000},
    }
    result = rpc(client, "tools/call", {"name": "estimate_cost", "arguments": params})
    assert result["structuredContent"] == get(client, input_tokens=5000).json()


def test_published_rates_roll_over_without_repricing_custom_workloads() -> None:
    from catalog.schemas.discovery import SearchFilters
    from catalog.services.discovery import search
    from catalog.services.publication import Publication

    item = example(
        {
            "text": {
                "input": {
                    "price": "1.50",
                    "overrides": [{"when": {"context": {"gt": 50000}}, "price": "3"}],
                },
                "output": {"price": "7.50"},
            },
            "multipliers": [
                {"when": {"date": {"lt": "2027-02-01"}}, "factor": {"text": "0.5"}},
            ],
        }
    )
    alternative = example().model_copy(update={"upstream_id": "another"})
    data = Catalog(models=[alternative, item], sources=[])
    today = Publication(data, [], datetime.fromisoformat(TIME))
    current = today.catalog.models[1]
    assert current.prices is not None
    assert current.tariff is not None
    assert current.prices.input == Decimal("0.75")
    assert current.prices.tiers[0].input == Decimal("1.5")
    assert current.tariff.rates[0].price == Decimal("1.50")
    assert (
        search(today.view(), SearchFilters(sort="Input"))
        .results[0]
        .input_usd_per_million
        == "0.750"
    )
    assert quote(current, input_tokens=1000).total == Decimal("0.00075")
    assert quote(
        current, input_tokens=1000, at="2027-02-01T00:00:00Z"
    ).total == Decimal("0.0015")
    tomorrow = Publication(data, [], datetime.fromisoformat("2027-02-01T00:00:00Z"))
    assert tomorrow.catalog.models[1].prices is not None
    assert tomorrow.catalog.models[1].prices.input == Decimal("1.50")
    assert today.shard("alpha")[0].sha256 != tomorrow.shard("alpha")[0].sha256


def test_correction_replaces_entire_tariff_and_expires() -> None:
    from datetime import date

    from catalog.schemas.pricing import Rates
    from catalog.services.corrections import corrected
    from catalog.services.evidence import compare

    old = example()
    old.discount = Decimal("0.5")
    old.cache_block_tokens = 100
    assert old.prices is not None
    old.comparisons = [
        compare(
            old.prices,
            Rates(input=Decimal(1), output=Decimal(2)),
            "https://other.example/rates",
        )
    ]
    assert old.comparisons[0].differences
    rates: list[dict[str, object]] = [
        {
            "modality": "text",
            "direction": "input",
            "quantity": 1000000,
            "price": "1",
        },
        {
            "modality": "text",
            "direction": "output",
            "quantity": 1000000,
            "price": "2",
        },
    ]
    rule = {
        "provider": "alpha",
        "upstream_id": old.upstream_id,
        "reviewed": "2027-01-01",
        "expires": "2027-02-01",
        "mode": "replace",
        "source": "https://alpha.example/prices",
        "reason": "Table update",
        "tariff": {
            "rates": rates,
            "multipliers": [{"when": {"batch": {"equals": True}}, "factor": "0.25"}],
        },
    }
    blob = [Correction.model_validate(rule)]
    new = corrected([old], blob, date(2027, 1, 28))[0]
    assert quote(new, batch=True, input_tokens=1000).total == Decimal("0.00025")
    assert corrected([old], blob, date(2027, 2, 1)) == [old]
    assert new.tariff is not None
    assert not new.tariff.rates[0].cache
    assert new.discount is None and new.cache_block_tokens is None
    assert new.comparisons[0].differences == []
    assert old.comparisons[0].differences
    rates[0]["source"] = "http://unreviewed.example"
    with pytest.raises(ValueError):
        Correction.model_validate(rule)


def test_standard_price_uses_non_batch_calendar_and_inclusive_tiers() -> None:
    from catalog.services.schedule import schedule

    row = example(
        {
            "text": {
                "input": {
                    "price": 2,
                    "overrides": [{"when": {"context": {"gte": 50001}}, "price": 4}],
                },
                "output": {"price": 5},
            },
            "multipliers": [
                {
                    "when": {
                        "date": {"lt": "2027-02-01"},
                        "not": {"batch": {"equals": True}},
                    },
                    "factor": {"text": "0.5"},
                }
            ],
        }
    )
    current = schedule([row], datetime.fromisoformat(TIME))[0][0]
    assert current.prices is not None
    assert row.prices is not None
    assert (
        current.prices.input == Decimal(1)
        and current.prices.tiers[0].above_tokens == 50000
    )
    assert current.prices.tiers[0].input == Decimal(2)
    assert row.prices.tiers[0].above_tokens == 50000
    assert quote(row, input_tokens=50001, batch=True).total is None


@pytest.mark.parametrize(
    "condition",
    [
        {"utc_hours": {"lt": "29:99"}},
        {"utc_hours": {"in": ["12:00"]}},
        {"date": {"lt": "2027-02-31"}},
        {"context": {"gt": "lots"}},
        {"batch": {"equals": "no"}},
        {"context": {"gt": False}},
        {"quality": {"in": [{}]}},
    ],
)
def test_bad_rules_are_rejected_before_snapshot_publication(
    condition: dict[str, object],
) -> None:

    with pytest.raises(ValueError):
        Multiplier(when=condition, factor=Decimal("1.1"))


def test_malformed_nested_factors_and_distinct_context_units() -> None:

    values: list[object] = [-3, "NaN", {}, "not a number"]
    for value in values:
        factors: dict[str, object] = {"text": {"input": {"price": value}}}
        with pytest.raises(ValueError):
            Multiplier(when={"region": {"equals": "us"}}, factor=factors)
    row = example(
        {
            "image": {
                "output": {
                    "price": 1,
                    "unit": "image",
                    "overrides": [{"when": {"megapixels": {"gt": 2}}, "price": 2}],
                }
            }
        }
    )
    assert quote(row, images=3, megapixels=4).total == Decimal(6)


def test_all_media_token_directions_count_towards_the_right_limit() -> None:
    model = example(
        {
            "video": {"input": {"price": "5"}, "output": {"price": "10"}},
            "image": {"input": {"unit": "megapixel", "price": "0.02"}},
        }
    )
    answer = quote(
        model, video_input_tokens=200, video_output_tokens=300, input_megapixels=1.5
    )
    assert answer.total == Decimal("0.034")
    assert quote(model, video_input_tokens=200, context_tokens=100).total is None
    model.output_limit = 250
    assert quote(model, video_output_tokens=300).total is None


def test_reject_unpublished_combinations_and_unmatched_any_branches() -> None:
    table = example(
        {
            "text": {
                "input": {
                    "price": 1,
                    "overrides": [
                        {"when": {"context": {"gt": 100}}, "price": 2},
                        {"when": {"service_tier": {"equals": "fast"}}, "price": 3},
                    ],
                },
                "output": {"price": 5},
            },
            "multipliers": [
                {
                    "when": {
                        "any": [
                            {"batch": {"equals": True}},
                            {"region": {"equals": "us"}},
                        ]
                    },
                    "factor": "0.5",
                },
            ],
        }
    )
    assert quote(table, input_tokens=100, service_tier="fast").total == Decimal(
        "0.0003"
    )
    assert quote(table, input_tokens=101, service_tier="fast").total is None
    assert quote(table, input_tokens=100, batch=True, service_tier="fast").total is None
    assert quote(table, input_tokens=100, batch=True, region="unknown").total is None
    assert quote(table, input_tokens=100, region="us").total == Decimal("0.00005")


def test_explicit_storage_uses_its_own_rate_even_when_free() -> None:
    explicit = {"read": "0.1", "storage": 0}
    cache = {"read": "0.2", "storage": 3, "explicit": explicit}
    model = example(
        {"text": {"input": {"price": 2, "cache": cache}, "output": {"price": 5}}}
    )
    assert quote(model, storage_token_hours=1000000).total == Decimal(3)
    assert quote(
        model, storage_token_hours=1000000, explicit_cache=True
    ).total == Decimal(0)
    del explicit["storage"]
    model = example(
        {"text": {"input": {"price": 2, "cache": cache}, "output": {"price": 5}}}
    )
    assert quote(
        model, storage_token_hours=1000000, explicit_cache=True
    ).total == Decimal(3)


def test_current_context_tiers_replace_cache_even_when_the_new_table_is_empty() -> None:
    from catalog.services.schedule import schedule

    model = example(
        {
            "text": {
                "input": {
                    "price": 1,
                    "cache": {"read": "0.1", "write": "0.5"},
                    "overrides": [
                        {
                            "when": {"context": {"gt": 10}},
                            "price": 2,
                            "replace_cache": True,
                        },
                    ],
                },
                "output": {"price": 4},
            },
            "multipliers": [{"when": {"date": {"gte": "2027-01-01"}}, "factor": "0.5"}],
        }
    )
    current = schedule([model], datetime.fromisoformat(TIME))[0][0]
    assert current.prices is not None
    assert current.current_rates is not None
    assert current.prices.cache_read == Decimal("0.05")
    assert current.prices.tiers[0].input == Decimal(1)
    assert current.prices.tiers[0].cache_read is None
    assert current.prices.tiers[0].cache_write is None
    assert current.current_rates[0].overrides[0].replace_cache
    assert quote(model, input_tokens=10, cache_read_tokens=1).total is None


@pytest.mark.parametrize("status", ["deprecated", "retired", "active"])
def test_retirement_is_an_exclusive_utc_boundary(status: str) -> None:
    model = example().model_copy(
        update={"status": status, "retirement": datetime.fromisoformat(TIME).date()}
    )
    before = quote(model, input_tokens=1500, at="2027-01-28T05:29:59.999999+05:30")
    assert before.total == Decimal("0.003") and not before.warnings
    for instant in ("2027-01-28T05:30:00+05:30", "2027-01-29T00:00:00Z"):
        result = quote(model, input_tokens=1500, at=instant)
        assert (
            result.total is None and result.subtotal == Decimal(0) and not result.lines
        )
        assert result.sources and "2027-01-28" in result.warnings[0]


def test_retirement_without_requested_time_or_known_boundary() -> None:
    from datetime import date

    model = example()
    model.retirement = date.min
    assert quote(model, at=None, input_tokens=1).total is None
    model.status = "retired"
    model.retirement = None
    result = quote(model, input_tokens=100)
    assert not result.lines and result.total is None and "retired" in result.warnings[0]
