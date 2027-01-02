from dataclasses import replace
from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.rate_fixtures import KIMI
from tests.test_documents import parse
from tests.test_estimates import quote

PROVIDER = "moonshotai"
URL = "https://platform.kimi.ai/docs/pricing/chat"


def test_global_kimi_uses_exact_k3_rates_and_executed_searches() -> None:
    flash, pro, k3 = parse(PROVIDER, KIMI)
    assert [flash.upstream_id, pro.upstream_id, k3.upstream_id] == [
        "kimi-k3.2-flash",
        "kimi-k3.1-pro",
        "kimi-k3",
    ]
    assert flash.price_source == URL and source_origin(URL, PROVIDER) == "official"
    assert source_origin(URL, "moonshotai-cn") is None
    assert source_origin(URL, "kimi-code-plan-global") is None
    assert quote(
        flash, input_tokens=1000, cache_read_tokens=1000, output_tokens=500, searches=2
    ).total == Decimal("0.010906")
    assert quote(flash, input_tokens=1000, batch=True).total is None
    assert quote(pro, cache_write_tokens=1000, cache_ttl="5m").total == Decimal("0.002")
    assert quote(pro, cache_write_tokens=1000, cache_ttl="1h").total == Decimal("0.004")
    assert quote(pro, cache_write_tokens=1000, cache_ttl="30m").total is None
    assert quote(
        pro, cache_write_tokens=1000, cache_ttl="1h", batch=True
    ).total == Decimal("0.0024")
    assert quote(
        k3, input_tokens=1000, cache_read_tokens=1000, output_tokens=500, batch=True
    ).total == Decimal("0.00648")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("platform.kimi.ai/docs/pricing/chat", "platform.kimi.com/docs/pricing/chat"),
        ("pricing/chat#k3-series-models", "pricing/chat#k2-series-models"),
        ('"Input"', '"Output"'),
        ("5m writes", "1h writes"),
        ("$0.30 / MTok", "$0.30 / KTok"),
        ("$0.006 / MTok", "-"),
        ("1,000,000 tokens", "1000 tokens"),
        ("kimi-k3.2-flash</a>", "kimi-k3</a>"),
        ("kimi-k3.1-pro</a>", "kimi-k3.1-pro-highspeed</a>"),
        ("0.005 / call", "0.005 / request"),
        ("POST /v1/responses", "POST /v1/tools/search"),
        ("$2.40 / MTok", "$2.41 / MTok"),
        ("rows={[", "rows={[]}"),
        ("**60%**", "**50%**"),
        ('"$0.30 / MTok"', '$0.30 / MTok"'),
        (
            "Source: https://platform.kimi.ai/docs/pricing/chat",
            "OtherSource: https://platform.kimi.ai/docs/pricing/chat",
        ),
    ],
)
def test_reject_missing_or_conflicting_tool_and_token_evidence(
    old: str, new: str
) -> None:
    with pytest.raises(ValueError):
        parse(PROVIDER, KIMI.replace(old, new, 1))


@pytest.mark.anyio
async def test_incomplete_index_keeps_verified_prices_and_reader_url() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    replies = iter(
        [
            httpx.Response(200, text=KIMI),
            httpx.Response(200, text=KIMI.split("## Product Pricing")[0]),
            httpx.Response(503),
        ]
    )

    def respond(request: httpx.Request) -> httpx.Response:
        assert (
            request.url.host == "platform.kimi.ai"
            and request.url.path == "/docs/.well-known/search"
        )
        assert request.method == "GET" and "authorization" not in request.headers
        return next(replies)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        fresh, saved = await feed.fetch(client)
        assert saved and not fresh.stale and fresh.url == URL
        assert saved.receipt and saved.receipt.request_url != URL
        for _ in range(2):
            stale, kept = await feed.fetch(client)
            assert kept and stale.stale
            assert kept.model_dump(mode="json") == saved.model_dump(mode="json")
            assert quote(
                kept.models[1], batch=True, cache_write_tokens=1000, cache_ttl="1h"
            ).total == Decimal("0.0024")
            assert stale.checked_at == fresh.checked_at
    with pytest.raises(ValueError):
        SourceRegistry(providers=(replace(feed, document_url="http://unsafe.example"),))
