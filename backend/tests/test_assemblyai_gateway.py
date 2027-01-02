import json
from datetime import date
from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.rate_fixtures import ASSEMBLYAI_GATEWAY
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_sources import read

PROVIDER = "assemblyai-llm-gateway"
URL = "https://llmgw.us.assemblyai.com/v1/models"


def test_in_region_default_and_global_routing_have_separate_complete_tables() -> None:
    (row,) = parse(PROVIDER, ASSEMBLYAI_GATEWAY)
    assert source_origin(URL, PROVIDER) == "official"
    assert row.upstream_id == "claude-haiku-5-5" and row.name == "Haiku 5.5"
    assert row.context == 1_000_000 and row.output_limit == 128_000
    assert (
        row.inputs == ["text", "image"] and row.summary and "AWS Bedrock" in row.summary
    )
    assert row.capabilities == {"tools": True, "reasoning": True}
    assert row.prices and row.prices.input == Decimal("0.11")
    assert row.prices.tiers[0].above_tokens == 100_000
    assert [r.id for r in row.routes] == ["eu", "global"]
    assert quote(row, input_tokens=99_000, cache_read_tokens=1000).total == Decimal(
        "0.010901"
    )
    assert quote(row, input_tokens=100_000, output_tokens=1000).total == Decimal(
        "0.01155"
    )
    assert quote(row, input_tokens=100_001, reasoning_tokens=1000).total == Decimal(
        "0.05775055"
    )
    assert quote(row, input_tokens=1000, route="eu").total == Decimal("0.00011")
    assert quote(row, input_tokens=1000, route="global").total == Decimal("0.0001")
    assert quote(
        row,
        input_tokens=100_000,
        cache_write_tokens=1000,
        cache_ttl="1h",
        route="global",
    ).total == Decimal("0.0502")
    assert quote(row, cache_write_tokens=1000, cache_ttl="5m").total == Decimal(
        "0.0001375"
    )
    assert quote(row, cache_write_tokens=1000, cache_ttl="30m").total is None
    assert quote(row, output_tokens=128001, route="eu").total is None
    assert quote(row, input_tokens=1, route="other").total is None
    assert quote(row, input_tokens=1, service_tier="fast").total is None


def test_chat_uses_the_declared_provider_and_served_tier_even_with_long_prompts() -> (
    None
):
    doc = json.loads(ASSEMBLYAI_GATEWAY)
    item = doc["data"][0]
    host = item["providers"][0]
    prices = host["prices"]
    item["providers"].insert(
        0, {"id": "other", "prices": [dict(prices[0], tier="ultrafast")]}
    )
    fast = dict(
        prices[0],
        tier="fast",
        cached_input=0.025,
        input=[
            {"prompt_size": "0-100K", "price": 0.25},
            {"prompt_size": "100K+", "price": 1},
        ],
        output=[
            {"prompt_size": "0-100K", "price": 1.2},
            {"prompt_size": "100K+", "price": 6},
        ],
    )
    del fast["cache_write"]
    prices.insert(0, fast)
    prices.extend(
        [
            dict(fast, tier="ultrafast", endpoints=["responses"]),
            dict(fast, endpoints=["decisions"]),
        ]
    )
    (row,) = parse(PROVIDER, json.dumps(doc))
    assert row.prices and row.prices.tiers[0].input == Decimal("0.55")
    assert quote(row, input_tokens=1000, service_tier="fast").total == Decimal(
        "0.00025"
    )
    assert quote(
        row,
        input_tokens=100000,
        cache_read_tokens=1,
        output_tokens=100,
        service_tier="fast",
    ).total == Decimal("0.100600025")
    assert (
        quote(row, cache_write_tokens=10, cache_ttl="5m", service_tier="fast").total
        is None
    )
    assert quote(row, input_tokens=1, route="eu", service_tier="fast").total is None
    assert quote(row, input_tokens=1, service_tier="ultrafast").total is None


def test_short_context_does_not_expose_unreachable_bands_and_flat_pricing_can_be_free() -> (
    None
):
    doc = json.loads(ASSEMBLYAI_GATEWAY)
    item = doc["data"][0]
    item["supported_parameters"] = []
    item["context_length"] = item["top_provider"]["context_length"] = 100000
    item["top_provider"]["max_completion_tokens"] = 8192
    item["available_regions"] = ["us"]
    prices = item["providers"][0]["prices"]
    prices[1:] = [
        {
            "tier": "ultrafast",
            "endpoints": ["chat_completions", "responses"],
            "geo": "us",
            "input": [{"prompt_size": "all", "price": 0}],
            "output": [{"prompt_size": "all", "price": 2}],
        }
    ]
    (row,) = parse(PROVIDER, json.dumps(doc))
    assert (
        not row.routes
        and row.inputs == ["text"]
        and row.prices
        and not row.prices.tiers
    )
    assert quote(row, input_tokens=5000, service_tier="ultrafast").total == 0
    assert quote(row, cache_read_tokens=1, service_tier="ultrafast").total is None
    assert quote(row, input_tokens=1, route="global").total is None


def test_gateway_optional_cache_columns_stay_with_the_selected_route() -> None:
    doc = json.loads(ASSEMBLYAI_GATEWAY)
    item = doc["data"][0]
    us, eu, global_route = item["providers"][0]["prices"]
    us["cache_write"] = [
        {"ttl": "30m", "price": 0.1375},
        {"ttl": "12h", "price": 0.275},
    ]
    del item["pricing"]["us"]["input_cache_write_1h"]
    for regional in [eu, global_route]:
        del regional["cache_write"]
        del item["pricing"][regional["geo"]]["input_cache_write"]
        del item["pricing"][regional["geo"]]["input_cache_write_1h"]
    del global_route["cached_input"]
    del item["pricing"]["global"]["input_cache_read"]
    (row,) = parse(PROVIDER, json.dumps(doc))
    assert quote(row, cache_write_tokens=1000, cache_ttl="30m").total == Decimal(
        "0.0001375"
    )
    assert quote(row, cache_write_tokens=1000, cache_ttl="12h").total == Decimal(
        "0.000275"
    )
    assert (
        quote(row, cache_write_tokens=1000, cache_ttl="30m", route="eu").total is None
    )
    assert quote(row, cache_read_tokens=1000, route="eu").total == Decimal("0.000011")
    assert quote(row, cache_read_tokens=1000, route="global").total is None


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('"bedrock"', '"other"'),
        ('"us","eu","global"', '"us","global"'),
        ('"geo":"us"', '"geo":"eu"'),
        ('"geo":"us"', '"geo":"uk"'),
        ('"tier":"default"', '"tier":"unknown"'),
        ('"tier":"default"', '"tier":"fast"'),
        ('"endpoints":["chat_completions"]', '"endpoints":["other"]'),
        ('"input":[', '"fixed_charge":1,"input":['),
        ('"output":[', '"output":[{"prompt_size":"all","price":1},'),
        ('"prompt_size":"0-100K"', '"prompt_size":"0-100K","unit":"hour"'),
        (
            '"input":[{"prompt_size":"0-100K","price":0.11},{"prompt_size":"100K+","price":0.55}]',
            '"input":[{"prompt_size":"all","price":0.11}]',
        ),
        ('"0-100K"', '"0-200K"'),
        ('"100K+"', '"101K+"'),
        ('"cached_input":0.011', '"cached_input":0'),
        ('"prompt":0.11', '"prompt":0.1'),
        ('"input_cache_write_1h":0.22', '"input_cache_write_1h":0.2'),
        ('"ttl":"1h"', '"ttl":"5m"'),
        ('"ttl":"1h"', '"ttl":"unknown"'),
        ('"price":0.11', '"price":-1'),
        ('"retirement_date":0', '"retirement_date":true'),
        ('"context_length":1000000', '"context_length":200000'),
        ('"max_completion_tokens":128000', '"max_completion_tokens":0'),
        ('"supported_parameters":[', '"supported_parameters":[true,'),
        ('"data":[', '"next":"cursor","data":['),
    ],
)
def test_inconsistent_or_incomplete_gateway_prices_are_rejected(
    before: str, after: str
) -> None:
    with pytest.raises((ValueError, TypeError)):
        parse(PROVIDER, ASSEMBLYAI_GATEWAY.replace(before, after, 1))


def test_retirements_and_last_verified_prices_survive_bad_gateway_responses() -> None:
    sources = SourceRegistry(
        providers=tuple(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    )
    entry = json.loads(ASSEMBLYAI_GATEWAY)["data"][0]
    entry["retirement_date"] = 1799884800
    good = read(sources, {URL: httpx.Response(200, json={"data": [entry]})})
    (row,) = good.models
    assert row.retirement == date(2027, 1, 14)
    assert row.notice_source == URL and row.price_source == URL
    for response in [
        httpx.Response(503),
        httpx.Response(200, json={"data": []}),
        httpx.Response(200, json={"data": [entry, entry]}),
    ]:
        stale = read(sources, {URL: response})
        assert (
            stale.sources[0].stale
            and stale.sources[0].checked_at == good.sources[0].checked_at
        )
        assert stale.models == good.models
    updated = read(sources, {URL: httpx.Response(200, text=ASSEMBLYAI_GATEWAY)})
    assert updated.models[0].retirement is None
