"""Azure meters are billing evidence for existing listings only."""

from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from catalog.schemas.catalog import Catalog
from catalog.services.refresh import refresh
from catalog.sources.listings import listing, tokens
from catalog.sources.models_dev.endpoints import CATALOG
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.azure import encode, page
from tests.test_estimates import quote
from tests.test_provider_pricing import parsed


def test_azure_prices_use_explicit_meter_units_and_only_exact_deployments() -> None:
    models = {m.upstream_id: m for m in parsed("azure", page())}
    assert set(models) == {
        "gpt-4.1-mini",
        "gpt-5-codex",
        "gpt-5-mini",
        "gpt-5-pro",
        "gpt-5.4",
        "text-embedding-3-small",
    }
    mini = models["gpt-4.1-mini"]
    assert mini.prices and mini.prices.input == Decimal("0.4")
    assert quote(
        mini, input_tokens=1000, cache_read_tokens=500, output_tokens=100
    ).total == Decimal("0.00061")
    assert quote(
        mini,
        region="eastus2",
        input_tokens=1000,
        cache_read_tokens=500,
        output_tokens=100,
    ).total == Decimal("0.000671")
    assert quote(mini, batch=True, input_tokens=1000).total == Decimal("0.0002")
    assert quote(mini, batch=True, cache_read_tokens=3).total is None
    assert quote(mini, region="eastus2", batch=True, input_tokens=100).total is None
    assert quote(mini, region="us", input_tokens=100).total is None
    assert quote(models["gpt-5-codex"], cache_read_tokens=1000).total == Decimal(
        "0.000125"
    )
    assert quote(
        models["gpt-5-mini"], batch=True, cache_read_tokens=1000
    ).total == Decimal("0.0000125")
    assert quote(models["gpt-5-pro"], input_tokens=1000).total == Decimal("0.015")
    assert quote(models["gpt-5-pro"], cache_read_tokens=1000).total is None
    embed = models["text-embedding-3-small"]
    assert embed.model_type == "embedding" and embed.outputs == ["embedding"]
    assert quote(embed, input_tokens=1000).total == Decimal("0.00002")
    assert quote(embed, input_tokens=1000, region="us").total == Decimal("0.000022")
    assert quote(embed, input_tokens=1000, region="eastus2").total == Decimal(
        "0.000023"
    )
    assert quote(embed, input_tokens=1000, output_tokens=100).total is None


def test_context_and_tiers_use_exact_azure_cells_without_deriving_cache_prices() -> (
    None
):
    data = page()
    m = next(m for m in parsed("azure", data) if m.upstream_id == "gpt-5.4")
    assert m.prices and m.prices.input == Decimal("2.5")
    assert quote(
        m, input_tokens=271000, cache_read_tokens=1000, output_tokens=100
    ).total == Decimal("0.67925")
    assert quote(
        m, input_tokens=271001, cache_read_tokens=1000, output_tokens=100
    ).total == Decimal("1.357755")
    assert quote(m, cache_read_tokens=1000, batch=True).total == Decimal("0.00013")
    assert quote(m, input_tokens=1000, service_tier="priority").total == Decimal(
        "0.005"
    )
    assert quote(m, input_tokens=1000, region="us").total == Decimal("0.00275")
    assert quote(m, input_tokens=1000, region="eu").total is None
    assert quote(m, cache_read_tokens=1000, region="us", batch=True).total == Decimal(
        "0.000143"
    )
    assert quote(
        m, input_tokens=300000, output_tokens=100, region="us", batch=True
    ).total == Decimal("0.8262375")
    assert quote(m, input_tokens=300000, service_tier="priority").total is None
    assert (
        quote(m, input_tokens=1000, service_tier="priority", region="us").total is None
    )
    assert quote(m, input_tokens=1000, at="2026-09-30T23:59:59Z").total is None
    data["Items"].reverse()
    assert next(r for r in parsed("azure", data) if r.upstream_id == m.upstream_id) == m


def test_azure_distinguishes_a_zero_from_missing_or_duplicated_skus() -> None:
    data = page()
    data["Items"][1].update(retailPrice=0, unitPrice=0)
    m = next(m for m in parsed("azure", data) if m.upstream_id == "gpt-4.1-mini")
    assert quote(m, cache_read_tokens=1000).total == 0
    data["Items"].append(dict(data["Items"][1]))
    data["Count"] += 1
    with pytest.raises(ValueError):
        parsed("azure", data)
    del data["Items"][-1]
    del data["Items"][1]
    data["Count"] -= 2
    with pytest.raises(ValueError):
        parsed("azure", data)


@pytest.mark.parametrize(
    ("attr", "value"),
    [
        ("tierMinimumUnits", 1000),
        ("skuId", "wrong/product"),
        ("productId", "other"),
        ("unitOfMeasure", "Hours"),
        ("armRegionName", "eastus"),
        ("currencyCode", "EUR"),
        ("type", "Reservation"),
        ("meterName", "input token seconds"),
        ("serviceName", "Other"),
        ("retailPrice", -1),
        ("unitPrice", 0.4),
        ("effectiveStartDate", "invalid"),
    ],
)
def test_invalid_azure_meter_rejects_the_snapshot(attr: str, value: object) -> None:
    data = page()
    data["Items"][0][attr] = value
    with pytest.raises((ValueError, TypeError)):
        parsed("azure", data)


@pytest.mark.anyio
async def test_azure_requires_an_exact_api_listing_and_preserves_prices_on_failure() -> (
    None
):
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "azure")
    parts = urlsplit(feed.url)
    assert (parts.scheme, parts.netloc, parts.path) == (
        "https",
        "prices.azure.com",
        "/api/retail/prices",
    )
    assert "armRegionName eq 'eastus2'" in parse_qs(parts.query)["$filter"][0]
    assert source_origin(feed.url, "azure") == "official"
    assert source_origin(feed.url, "openai") is None
    more = page()
    more["NextPageLink"] = "https://example.org/other"
    partial = page()
    partial["Count"] += 1
    replies = iter(
        [
            httpx.Response(200, content=encode(page())),
            httpx.Response(200, content=encode(more)),
            httpx.Response(200, content=encode(partial)),
            httpx.Response(503),
        ]
    )

    def read(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and str(request.url) == feed.url
        assert "authorization" not in request.headers
        return next(replies)

    async def directory(_: httpx.AsyncClient, __: frozenset[str]) -> Catalog:
        rows = [
            listing(
                provider,
                provider,
                CATALOG,
                key,
                tokens(Decimal(8), Decimal(9)),
                name="gpt-5.4",
                status="deprecated",
            )
            for provider, key in [
                ("azure", "gpt-5.4"),
                ("openai", "gpt-5.4"),
                ("azure", "gpt-5.4-preview"),
                ("azure", "gpt-5-mini"),
            ]
        ]
        rows[-1].access = "oauth_plan"
        return Catalog(models=rows, sources=[])

    sources = SourceRegistry(providers=(feed,), directories=(directory,))
    original = None
    for index in range(4):
        result = await refresh(httpx.MockTransport(read), sources=sources)
        (source,) = result.sources
        assert source.stale == (index > 0)
        if not index:
            original = source.checked_at
        assert original and source.checked_at == original
        assert len(result.models) == 4
        for m in result.models:
            assert m.source == CATALOG and m.status == "deprecated"
            if (m.provider, m.upstream_id) == ("azure", "gpt-5.4"):
                assert m.price_source == feed.url
                assert m.comparisons[0].source == CATALOG
                assert quote(m, input_tokens=1000).total == Decimal("0.0025")
            else:
                assert m.price_source == CATALOG


def test_data_zone_charges_follow_the_billing_region_and_supported_tiers() -> None:
    data = page()
    for region, price in [("swedencentral", "0.000023"), ("australiaeast", "0.000024")]:
        meter = next(
            r for r in data["Items"] if r["skuName"] == "text embedding 3 small DZ"
        )
        data["Items"].append(
            {**meter, "armRegionName": region, "unitPrice": price, "retailPrice": price}
        )
    # The retail API returns non-US Data Zone priority meters even though the
    # deployment guide only supports priority in the US zone and Global.
    for row in list(data["Items"]):
        name = str(row["skuName"])
        if name.startswith("5.4 ") and name.endswith(" Dz"):
            data["Items"].append({**row, "armRegionName": "swedencentral"})
        if name.startswith("5.4 pp ") and name.endswith(" Gl"):
            label = name.removesuffix("Gl") + "Dz"
            data["Items"].append(
                {
                    **row,
                    "armRegionName": "swedencentral",
                    "skuName": label,
                    "meterName": label + " 1M Tokens",
                }
            )
    data["Count"] = len(data["Items"])
    models = {m.upstream_id: m for m in parsed("azure", data)}
    embed = models["text-embedding-3-small"]
    assert quote(embed, input_tokens=1000, region="eu").total == Decimal("0.000023")
    assert quote(embed, input_tokens=1000, region="apac").total == Decimal("0.000024")
    gpt = models["gpt-5.4"]
    assert quote(gpt, input_tokens=1000, region="eu").total == Decimal("0.00275")
    assert (
        quote(gpt, input_tokens=1000, region="eu", service_tier="priority").total
        is None
    )


def test_do_not_flatten_long_context_when_the_price_table_loses_its_long_band() -> None:
    data = page()
    data["Items"] = [m for m in data["Items"] if "longco" not in str(m["skuName"])]
    data["Count"] = len(data["Items"])
    with pytest.raises(ValueError):
        parsed("azure", data)


def test_unexpected_cached_batch_price_does_not_silently_change_billing() -> None:
    data = page()
    sku = "gpt 4.1 mini Batch cached Inp glbl"
    data["Items"].append(
        {**data["Items"][1], "skuName": sku, "meterName": sku + " Tokens"}
    )
    data["Count"] += 1
    with pytest.raises(ValueError):
        parsed("azure", data)


@pytest.mark.parametrize("omit", [("Inp", "cached Inp", "Outp"), ("Outp",)])
def test_incomplete_global_price_does_not_fall_back_to_a_regional_charge(
    omit: tuple[str, ...],
) -> None:
    data = page()
    absent = {f"gpt 4.1 mini {label} glbl" for label in omit}
    data["Items"] = [r for r in data["Items"] if r["skuName"] not in absent]
    data["Count"] = len(data["Items"])
    with pytest.raises(ValueError, match="gpt-4.1-mini"):
        parsed("azure", data)
