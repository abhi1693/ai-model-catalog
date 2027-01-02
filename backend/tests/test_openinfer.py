"""Exact OpenInfer slugs, public pricing query and stale fallback."""

import json
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.rate_fixtures import OPENINFER as CARD
from tests.test_documents import parse
from tests.test_estimates import quote

PROVIDER = "openinfer"
PAGE = "https://console.openinfer.ai/models"
ENDPOINT = "https://api.openinfer.ai/api/graphql"


def test_exact_text_and_image_prices_keep_their_own_units() -> None:
    text, image = parse(PROVIDER, CARD)
    assert text.upstream_id == "@oi/GLM-5.3-Flash"
    assert text.name == "GLM-5.3-Flash-FP4" and text.context == 1048576
    assert text.model_type == "chat" and text.price_source == text.source == PAGE
    assert source_origin(PAGE, PROVIDER) == "official"
    assert source_origin(PAGE, "zai") is None
    assert quote(text, input_tokens=1000, output_tokens=1000).total == Decimal(
        "0.00029"
    )
    assert quote(text, cache_read_tokens=1).total is None
    assert quote(text, images=1).total is None
    assert image.upstream_id == "z-image" and image.model_type == "image"
    assert image.outputs == ["image"] and image.inputs == ["text"]
    assert image.context == 4096
    assert image.price_source == PAGE and image.prices is None
    result = quote(image, images=2, requests=4)
    assert result.total == Decimal("0.028") and result.lines[0].source == PAGE
    assert quote(image, output_tokens=1).total is None


def test_token_quantities_scale_and_zero_is_not_missing() -> None:
    text, _ = parse(PROVIDER, CARD.replace("1000000", "1000").replace('"0.07"', '"0"'))
    assert quote(text, input_tokens=1).total == 0
    assert quote(text, output_tokens=1000).total == Decimal("0.22")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"USD"', '"EUR"'),
        ('"prompt"', '"input"'),
        ('"prompt"', '"completion"'),
        ('"unitSize":1000000', '"unitSize":1001'),
        ('"unitSize":1}', '"unitSize":true}'),
        ('"unitSize":1}', '"unitSize":1000}'),
        ('"sku":"image"', '"sku":"pixel"'),
        ('"contextLength":1048576', '"contextLength":0'),
        ('"0.07"', "null"),
        ('"0.07"', '"-1"'),
        ('"text_gen"', '"new_tariff"'),
        ('"@oi/GLM-5.3-Flash"', '"z-image"'),
        ('"@oi/GLM-5.3-Flash"', '""'),
        ('"data":', '"errors":[{"message":"partial result"}],"data":'),
        ('"data":', '"data":null,"data":'),
    ],
)
def test_incomplete_or_incompatible_feed_cannot_replace_prices(
    old: str, new: str
) -> None:
    assert old in CARD
    with pytest.raises((ValueError, TypeError)):
        parse(PROVIDER, CARD.replace(old, new, 1))


@pytest.mark.anyio
async def test_public_query_is_constant_and_never_reuses_get_validators() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    responses = iter(
        [
            httpx.Response(200, text=CARD, headers={"etag": '"value"'}),
            httpx.Response(
                200, json={"errors": [{"message": "no data"}], "data": None}
            ),
            httpx.Response(200, json={"data": {"publicPricing": []}}),
            httpx.Response(503),
            httpx.Response(304),
        ]
    )

    def handle(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == ENDPOINT and request.method == "POST"
        assert not {"authorization", "cookie", "if-none-match"} & request.headers.keys()
        assert request.headers["x-openinfer-provider"].startswith("org_")
        body = json.loads(request.content)
        assert list(body) == ["query"]
        assert "".join(body["query"].split()) == (
            "queryPublicPricing{publicPricing{slugnametypecontextLengthprices{skuunitPriceunitSizecurrency}}}"
        )
        return next(responses)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        fresh, saved = await feed.fetch(client)
        assert fresh.url == PAGE and not fresh.stale and saved and saved.receipt
        assert saved.receipt.request_url == ENDPOINT
        assert saved.receipt.source_url == PAGE
        for _ in range(4):
            failed, current = await feed.fetch(client)
            assert failed.stale and failed.checked_at == fresh.checked_at
            assert current == saved


def test_query_origin_must_also_be_public_https() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    assert feed.query
    for url in ("http://example.com/prices", "https://user@example.com/prices"):
        invalid = replace(feed, query=replace(feed.query, url=url))
        with pytest.raises(ValueError, match="HTTPS"):
            SourceRegistry(providers=(invalid,))


@pytest.mark.parametrize("index", [0, 1])
def test_dropping_a_single_price_rejects_the_whole_page(index: int) -> None:
    body = json.loads(CARD)
    body["data"]["publicPricing"][index]["prices"].pop()
    with pytest.raises(ValueError, match="Missing OpenInfer price"):
        parse(PROVIDER, json.dumps(body))
