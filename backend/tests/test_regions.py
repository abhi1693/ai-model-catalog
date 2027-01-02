import asyncio
from decimal import Decimal

import httpx

from catalog.schemas.catalog import Catalog, Route
from catalog.schemas.pricing import Tariff
from catalog.services.refresh import refresh
from catalog.sources.listings import listing, tokens
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry
from tests.bedrock import pricelist
from tests.test_estimates import quote


def test_ambiguous_or_mismatched_routes_never_quote_a_default_subtotal() -> None:
    model = listing(
        "provider",
        "Provider",
        "https://directory.example",
        "model",
        tokens(Decimal(100), Decimal(200)),
        routes=[
            Route(
                id=f"{name}/east",
                region="east",
                source=f"https://provider.example/{name}",
                tariff=Tariff(rates=tokens(Decimal(cost), Decimal(8))),
            )
            for name, cost in (("first", 1), ("second", 2))
        ],
    )
    ambiguous = quote(model, input_tokens=1000, region="east")
    unknown = quote(model, input_tokens=1000, route="missing")
    mismatch = quote(model, input_tokens=1000, route="second/east", region="west")
    for result in [ambiguous, unknown, mismatch]:
        assert result.total is None and result.subtotal == 0
        assert not result.lines and not result.applied and result.valid_until is None
    assert (
        "first/east" in ambiguous.warnings[0] and "second/east" in ambiguous.warnings[0]
    )
    assert unknown.warnings == ["Unknown route."]
    assert mismatch.warnings == ["Route and region disagree."]
    assert quote(model, input_tokens=1000).total == Decimal("0.1")
    specific = quote(model, input_tokens=1000, route="second/east", region="east")
    assert specific.total == Decimal("0.002")
    assert specific.lines[0].source == "https://provider.example/second"


def test_bedrock_routes_keep_sku_effective_terms_and_channels_separate() -> None:
    assert DEFAULT_SOURCES.regions
    east = next(feed for feed in DEFAULT_SOURCES.regions if "/us-east-1/" in feed.url)
    key = "openai.gpt-oss-120b"

    async def directory(_client: httpx.AsyncClient, _direct: frozenset[str]) -> Catalog:
        rows = [
            listing(
                "amazon-bedrock",
                "Bedrock",
                "https://example.org",
                upstream_id,
                tokens(Decimal(2), Decimal(3)),
            )
            for upstream_id in [key, key + "-1:0", "global." + key]
        ]
        return Catalog(models=rows, sources=[])

    sources = SourceRegistry(regions=(east,), directories=(directory,))

    def read(data: object) -> Catalog:
        return asyncio.run(
            refresh(
                httpx.MockTransport(lambda r: httpx.Response(200, json=data)),
                sources=sources,
            )
        )

    book = read(pricelist())
    model, runtime, glob = book.models
    assert not runtime.routes and not glob.routes
    (route,) = model.routes
    assert route.region == "us-east-1" and route.id == "bedrock-mantle/us-east-1"
    assert route.skus["standard/input-tokens"] == "SKU0"
    assert quote(model, input_tokens=1000).total == Decimal("0.002")
    assert quote(
        model, input_tokens=1000, region="us-east-1", service_tier="flex"
    ).total == Decimal("0.000075")
    assert quote(
        model,
        route=route.id,
        output_tokens=1000,
        cache_write_tokens=1000,
        cache_ttl="30m",
    ).total == Decimal("0.0008")
    assert (
        quote(model, route=route.id, cache_read_tokens=5, service_tier="flex").total
        is None
    )
    assert (
        quote(model, route=route.id, region="eu-west-1", input_tokens=1).total is None
    )
    for field in ["region", "price", "unit", "sku"]:
        invalid = pricelist()
        price = invalid["terms"]["OnDemand"]["SKU0"]["offer"]["priceDimensions"][
            "price"
        ]
        if field == "region":
            invalid["products"]["SKU0"]["attributes"]["regionCode"] = "other"
        elif field == "price":
            price["pricePerUnit"] = {"EUR": "1"}
        elif field == "unit":
            price["unit"] = "hour"
        else:
            invalid["products"]["SKU0"]["sku"] = "wrong"
        cached = read(invalid)
        assert cached.sources[0].stale and cached.models == book.models


def test_aws_million_token_prices_are_never_scaled_twice() -> None:
    import json

    feed = DEFAULT_SOURCES.regions[0]
    raw = pricelist()
    charge = raw["terms"]["OnDemand"]["SKU0"]["offer"]["priceDimensions"]["price"]
    charge["unit"] = "1M tokens"
    charge["pricePerUnit"] = {"USD": "1.25"}
    (row,) = feed.parse(json.dumps(raw).encode())
    assert row.routes[0].tariff is not None
    assert row.routes[0].tariff.rates[0].price == Decimal("1.25")
