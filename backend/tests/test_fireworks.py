from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest

from catalog.services.pricing_info import describe_prices
from catalog.services.schedule import schedule
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import FIREWORKS
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://docs.fireworks.ai/serverless/pricing"
MODEL = "accounts/fireworks/models/"
ROUTER = "accounts/fireworks/routers/"
FLASH = "kimi-k3p2-flash"


def test_model_ids_and_router_ids_use_distinct_tiers() -> None:
    prices = {m.upstream_id: m for m in parse("fireworks", FIREWORKS)}
    assert set(prices) == {
        MODEL + FLASH,
        ROUTER + FLASH + "-flex",
        ROUTER + FLASH + "-spot",
        MODEL + "glm-5p3-flash",
        ROUTER + "glm-5p3-flash-spot",
        ROUTER + "glm-5p3-flash-us",
        ROUTER + "glm-5p3-flash-us-spot",
        ROUTER + "glm-5p3-flash-ultrafast",
        MODEL + "glm-5p3",
        MODEL + "glm-5p3-spot",
        ROUTER + "glm-5p3-fast",
        ROUTER + "glm-5p3-flex",
        ROUTER + "glm-5p3-flex-spot",
        MODEL + "rune",
    }
    assert all(m.price_source == URL for m in prices.values())
    assert source_origin(URL, "fireworks") == "official"
    base = prices[MODEL + FLASH]
    assert quote(
        base,
        input_tokens=1000,
        cache_read_tokens=1000,
        output_tokens=1000,
        service_tier="priority",
    ).total == Decimal("0.002259")
    spot = prices[ROUTER + FLASH + "-spot"]
    assert (
        quote(base, service_tier="spot", cache_read_tokens=1000).total
        == quote(spot, cache_read_tokens=1000).total
        == Decimal("0.000003")
    )
    assert quote(spot, input_tokens=1000, service_tier="spot").total is None
    us = prices[ROUTER + "glm-5p3-flash-us"]
    assert quote(us, input_tokens=1000, service_tier="priority").total == Decimal(
        "0.00028125"
    )
    assert quote(
        prices[ROUTER + "glm-5p3-flash-us-spot"], output_tokens=1000
    ).total == Decimal("0.000375")
    assert quote(
        prices[ROUTER + "glm-5p3-flex-spot"], input_tokens=1000
    ).total == Decimal("0.00035")
    assert quote(
        prices[ROUTER + "glm-5p3-flash-ultrafast"], output_tokens=1000
    ).total == Decimal("0.00125")
    assert (
        quote(
            prices[ROUTER + "glm-5p3-fast"], service_tier="priority", output_tokens=1000
        ).total
        is None
    )
    rune = prices[MODEL + "rune"]
    assert quote(rune, input_tokens=1000, cache_read_tokens=1000).total == Decimal(
        "0.0000504"
    )
    assert rune.outputs == ["decision"]
    assert rune.prices and rune.prices.output == 0
    assert describe_prices(rune).pricing_status == "complete"


def test_only_flex_cache_reads_change_during_promotion() -> None:
    prices = {m.upstream_id: m for m in parse("fireworks", FIREWORKS)}
    flex = prices[ROUTER + FLASH + "-flex"]
    for at, cache in [
        ("2026-12-30T23:59Z", "0.003"),
        ("2026-12-31T00:00Z", "0"),
        ("2027-01-31T23:59Z", "0"),
        ("2027-02-01T00:00Z", "0.003"),
    ]:
        assert quote(
            flex,
            at=at,
            input_tokens=1000,
            cache_read_tokens=1000000,
            output_tokens=1000,
        ).total == Decimal("0.00075") + Decimal(cache)
        (current,), _ = schedule([flex], datetime.fromisoformat(at))
        assert current.prices and current.prices.cache_read == Decimal(cache)
    assert quote(prices[MODEL + FLASH], cache_read_tokens=1000).total == Decimal(
        "0.000006"
    )
    assert quote(flex, service_tier="spot", input_tokens=1000).total is None
    expired = FIREWORKS.replace(r"\$0.00 / \$0.60", r"\$0.003 / \$0.60").split(
        "Kimi K3.2 Flash Flex cached"
    )[0]
    expired += "\n## Decision models" + FIREWORKS.split("## Decision models")[1]
    later = {m.upstream_id: m for m in parse("fireworks", expired)}
    assert quote(
        later[flex.upstream_id],
        at=datetime(2027, 2, 1, tzinfo=UTC),
        cache_read_tokens=1000,
    ).total == Decimal("0.000003")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("USD per 1M tokens", "USD per 1K tokens"),
        ("cached input / output", "output / cached input"),
        ("Standard | Priority", "Priority | Standard"),
        ("https://app.fireworks.ai/", "https://example.org/"),
        ("Kimi K3.2 Flash Flex]", "Kimi K3.2 Flash]"),
        ("Kimi K3.2 Flash Flex]", "Kimi K3.2 Flash Free]"),
        ("glm-5p3-flash)", "other)"),
        ("GLM 5.3 Fast]", "GLM 5.3 Flex]"),
        (r"\$0.006 / ", ""),
        (r"\$0.009", "unknown"),
        ("January 31, 2027", "February 30, 2027"),
        ("then returns to", "then changes to"),
        (r"\$0.00 / \$0.60", r"\$0.005 / \$0.60"),
        ("## Decision models\n\n| Model", "## Decision models\n\n| Unknown"),
        ("$0.0084 / $0.00", "$0.0084 / $0.01"),
        ("accounts/fireworks/models/rune", "accounts/fireworks/routers/rune"),
    ],
)
def test_reject_unverified_routes_units_and_schedules(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse("fireworks", FIREWORKS.replace(old, new, 1))


@pytest.mark.anyio
async def test_keep_last_verified_prices_on_incomplete_or_failed_table() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "fireworks")
    replies = iter(
        [
            httpx.Response(200, text=FIREWORKS),
            httpx.Response(200, text=FIREWORKS.split("## Text")[0]),
            httpx.Response(503),
        ]
    )

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and str(request.url) == URL + ".md"
        return next(replies)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        fresh, saved = await feed.fetch(client)
        assert saved and fresh.url == URL and not fresh.stale
        for _ in range(2):
            stale, previous = await feed.fetch(client)
            assert stale.stale and stale.checked_at == fresh.checked_at
            assert previous and previous.model_dump(mode="json") == saved.model_dump(
                mode="json"
            )
