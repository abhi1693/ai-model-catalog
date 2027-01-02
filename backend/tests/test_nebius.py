"""Token Factory serverless records cannot borrow dedicated or alternate prices."""

from decimal import Decimal

import httpx
import pytest

from catalog.sources.references import record, rows
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.nebius import EMBED, FAST, FLASH, PRICING, card, catalog
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://nebius.com/token-factory/models"


def test_nebius_charges_exact_public_ids_and_counts_cached_input_once() -> None:
    base, fast, embed = parse("nebius", PRICING)
    assert [row.upstream_id for row in (base, fast, embed)] == [FLASH, FAST, EMBED]
    assert source_origin(URL, "nebius") == "official"
    assert source_origin(URL, "deepseek") is None
    assert base.price_source == fast.price_source == embed.price_source == URL
    assert base.prices and base.prices.cache_read == Decimal("0.006")
    assert base.inputs == ["text", "image"]
    assert quote(base, output_tokens=200, reasoning_tokens=300).total == Decimal(
        "0.0006"
    )
    assert quote(
        base, input_tokens=1000, cache_read_tokens=2000, output_tokens=500
    ).total == Decimal("0.000912")
    assert quote(
        fast, input_tokens=1000, cache_read_tokens=2000, output_tokens=500
    ).total == Decimal("0.001824")
    assert quote(base, cache_write_tokens=1).total is None
    assert quote(base, batch=True, input_tokens=1).total is None
    assert embed.outputs == ["embedding"] and embed.model_type == "embedding"
    assert quote(embed, input_tokens=1000).total == Decimal("0.00001")
    assert quote(embed, output_tokens=1).total is None


def test_nebius_never_infers_a_public_rate_or_an_unpublished_cache_fee() -> None:
    paid = dict(
        card(FLASH, 0.3, 1.2, None),
        modality="text2text",
        inputModalities=["text"],
        capabilities={"reasoning": False},
    )
    free = card(FAST, 0.6, 2.4, 0)
    private = dict(
        card("org/private", 9, 9, None), availability={"public_endpoint": False}
    )
    previous = dict(card("org/legacy", 9, 9, None), isDeprecated=True)
    a, b = parse("nebius", catalog(private, paid, previous, free))
    assert a.upstream_id == FLASH and b.upstream_id == FAST
    assert quote(a, reasoning_tokens=1000).total is None
    assert quote(a, cache_read_tokens=1000).total is None
    assert quote(b, cache_read_tokens=1000).total == 0


@pytest.mark.parametrize(
    "bad",
    [
        PRICING + PRICING,
        PRICING.replace("__NEXT_DATA__", "other"),
        PRICING.replace('"models": [', '"models": null, "models": ['),
        PRICING.replace('"image2text"', '"video"'),
        PRICING.replace('["text", "image"]', '"text"'),
        PRICING.replace('["text", "image"]', '["image"]'),
        PRICING.replace('["embedding"]', '["text"]'),
        PRICING.replace('"inputPer1M"', '"inputPer1K"'),
        PRICING.replace('"outputPer1M": 1.2', '"outputPer1M": null'),
        PRICING.replace('"outputPer1M": null', '"outputPer1M": 0'),
        PRICING.replace('"cachedInputPer1M": 0.006', '"cachedInputPer1M": -1'),
        PRICING.replace('"Base"', '"Turbo"'),
        PRICING.replace("endpoints/public/", "endpoints/private/"),
        PRICING.replace('"public_endpoint": true', '"public_endpoint": "true"'),
        PRICING.replace('"inputPer1M": 0.3', '"currency":"EUR", "inputPer1M": 0.3'),
        PRICING.replace('"modelId": "' + FLASH + '"', '"modelId": "' + FAST + '"'),
    ],
)
def test_nebius_rejects_ambiguous_prices(bad: str) -> None:
    with pytest.raises((ValueError, TypeError, KeyError)):
        parse("nebius", bad)


@pytest.mark.anyio
async def test_conflicting_nebius_quotes_retain_the_previous_public_catalog() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "nebius")
    wrong = card(FLASH, 1, 2, None)
    record(rows(wrong["flavors"])[0]["prices"])["inputPer1M"] = 0
    replies = iter(
        [
            httpx.Response(200, text=PRICING),
            httpx.Response(200, text=catalog(wrong)),
            httpx.Response(200, text=PRICING.replace(FAST, FLASH)),
            httpx.Response(200, text=catalog()),
            httpx.Response(403),
        ]
    )

    def load(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and str(request.url) == URL
        assert "authorization" not in request.headers
        return next(replies)

    async with httpx.AsyncClient(transport=httpx.MockTransport(load)) as client:
        fresh, saved = await feed.fetch(client)
        assert saved and not fresh.stale
        for _ in range(4):
            stale, kept = await feed.fetch(client)
            assert stale.stale and stale.checked_at == fresh.checked_at
            assert kept and kept.models == saved.models
