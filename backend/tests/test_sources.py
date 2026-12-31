"""A source can be added without changing refresh, publication or HTTP routes."""

import asyncio
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Catalog, Offering, Source
from catalog.schemas.pricing import Prices
from catalog.schemas.snapshots import Notice
from catalog.services.refresh import refresh
from catalog.sources.feeds import NoticeFeed, ProviderFeed
from catalog.sources.registry import SourceRegistry

URL = "https://provider.example/models"
NOTICE = "https://provider.example/retirements"


def model(provider, price, url):
    return Offering(
        provider=provider,
        provider_name=provider.title(),
        upstream_id="org/shared",
        name="Shared",
        status="active",
        source=url,
        price_source=url,
        prices=Prices(input=price, output="2.00"),
    )


def parse(body):
    # A new source need not publish JSON or use a global HTTP client.
    provider, price = body.decode().split(",")
    return [model(provider, price, URL)]


PROVIDER = ProviderFeed(provider="new", name="New", url=URL, parse=parse)
NOTICES = NoticeFeed(
    provider="new",
    name="New notices",
    url=NOTICE,
    parse=lambda text: {"org/shared": Notice(replacements=[text])},
)


async def directory(client, path, direct):
    url = "https://directory.example/list"
    return Catalog(
        sources=[Source(name="Directory", url=url, checked_at=None, stale=False)],
        models=[model(provider, "99", url) for provider in ("new", "other")],
    )


def read(path, sources, responses):
    seen = []

    def request(req):
        seen.append(str(req.url))
        return responses[str(req.url)]

    catalog = asyncio.run(refresh(path, httpx.MockTransport(request), sources=sources))
    assert sorted(seen) == sorted(responses)
    return catalog


def test_a_registered_provider_and_notice_are_isolated_by_exact_identity(tmp_path):
    registry = SourceRegistry(
        providers=(PROVIDER,), directories=(directory,), notices=(NOTICES,)
    )
    responses = {
        URL: httpx.Response(200, text="new,0"),
        NOTICE: httpx.Response(200, text="org/new"),
    }
    catalog = read(tmp_path, registry, responses)
    assert len(catalog.models) == 2
    new, other = catalog.models
    assert new.prices.input == 0 and new.has_rates
    assert new.source == new.price_source == URL
    assert (new.status, new.replacements, new.notice_source) == (
        "deprecated",
        ["org/new"],
        NOTICE,
    )
    assert (
        other.prices.input == 99 and other.status == "active" and not other.replacements
    )
    assert other.provider == "other"
    checked = catalog.sources[0].checked_at
    assert checked is not None
    for invalid in [
        httpx.Response(503),
        httpx.Response(200, text="other,10"),
        httpx.Response(200, text="new,-2"),
    ]:
        catalog = read(
            tmp_path,
            registry,
            {URL: invalid, NOTICE: httpx.Response(200, text="org/updated")},
        )
        assert catalog.sources[0].stale and catalog.sources[0].checked_at == checked
        assert catalog.models[0].prices.input == 0
        assert catalog.models[0].replacements == ["org/updated"]
        assert not catalog.sources[-1].stale
    recovered = read(
        tmp_path,
        registry,
        {URL: httpx.Response(200, text="new,1.25"), NOTICE: httpx.Response(502)},
    )
    assert not recovered.sources[0].stale and recovered.models[
        0
    ].prices.input == Decimal("1.25")
    assert recovered.sources[-1].stale and recovered.models[0].replacements == [
        "org/updated"
    ]


def test_only_registered_feeds_run_and_invalid_results_are_not_published(tmp_path):
    failed = read(
        tmp_path,
        SourceRegistry(providers=(PROVIDER,)),
        {URL: httpx.Response(200, text="wrong,1")},
    )
    assert not failed.models and failed.sources[0].stale
    assert failed.sources[0].checked_at is None
    assert not list(tmp_path.iterdir())
    missing = replace(PROVIDER, parse=lambda _: [])
    assert not read(
        tmp_path, SourceRegistry(providers=(missing,)), {URL: httpx.Response(200)}
    ).models


def test_registry_rejects_ambiguous_ownership_and_cache_paths():
    with pytest.raises(ValueError):
        SourceRegistry(providers=(PROVIDER, replace(PROVIDER, name="Other")))
    with pytest.raises(ValueError):
        SourceRegistry(providers=(PROVIDER,), notices=(replace(NOTICES, name="New"),))
    with pytest.raises(ValueError):
        SourceRegistry(notices=(NOTICES, replace(NOTICES, name="Second")))
    for bad in ["../escape", "", "/tmp/model", "bad\\name"]:
        with pytest.raises(ValueError):
            SourceRegistry(providers=(replace(PROVIDER, name=bad),))
    with pytest.raises(ValueError):
        SourceRegistry(
            providers=(replace(PROVIDER, url="http://provider.example/models"),)
        )


def test_text_classification_survives_reading_last_good_direct_snapshot(tmp_path):
    from catalog.sources.openrouter import feed

    body = {
        "data": [
            {
                "id": "old/text",
                "name": "Text",
                "architecture": {"output_modalities": ["text"]},
            },
            {
                "id": "old/audio",
                "name": "Audio",
                "architecture": {"output_modalities": ["audio"]},
            },
        ]
    }
    registry = SourceRegistry(providers=(feed,))
    fresh = read(tmp_path, registry, {feed.url: httpx.Response(200, json=body)})
    assert [m.model_type for m in fresh.models] == ["chat", None]
    # The last good snapshot is allowed to contain just the raw provider fields.
    import json

    path = next(tmp_path.rglob("*.json"))
    previous = json.loads(path.read_bytes())
    for item in previous["models"]:
        item.pop("model_type", None)
    path.write_text(json.dumps(previous))
    stale = read(tmp_path, registry, {feed.url: httpx.Response(503)})
    assert stale.sources[0].stale
    assert stale.models == fresh.models


def test_a_reassigned_feed_name_cannot_relabel_a_cached_providers_prices(tmp_path):
    read(
        tmp_path,
        SourceRegistry(providers=(PROVIDER,)),
        {URL: httpx.Response(200, text="new,0")},
    )
    other = replace(
        PROVIDER, provider="different", url="https://different.example/models"
    )
    catalog = read(
        tmp_path, SourceRegistry(providers=(other,)), {other.url: httpx.Response(503)}
    )
    assert not catalog.models
    assert catalog.sources[0].checked_at is None and catalog.sources[0].stale


def test_conditional_refresh_rechecks_validated_snapshot_without_reparsing(tmp_path):
    calls = []

    def server(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(
                200,
                text="new,3",
                headers={
                    "ETag": '"first"',
                    "Last-Modified": "Wed, 06 Jan 2027 08:00:00 GMT",
                },
            )
        return httpx.Response(304) if len(calls) == 2 else httpx.Response(500)

    def collect(feed):
        return asyncio.run(
            refresh(
                tmp_path,
                httpx.MockTransport(server),
                sources=SourceRegistry(providers=(feed,)),
            )
        )

    first = collect(PROVIDER)
    assert first.sources[0].checked_at
    second = collect(
        replace(PROVIDER, parse=lambda body: pytest.fail("304 has no body"))
    )
    assert calls[1].headers.get("If-None-Match") == '"first"'
    assert calls[1].headers.get("If-Modified-Since") == "Wed, 06 Jan 2027 08:00:00 GMT"
    assert second.models == first.models and not second.sources[0].stale
    assert second.sources[0].checked_at > first.sources[0].checked_at
    stale = collect(PROVIDER)
    assert (
        stale.sources[0].stale
        and stale.sources[0].checked_at == second.sources[0].checked_at
    )
    changed = collect(replace(PROVIDER, url="https://other.example/pricing"))
    assert "If-None-Match" not in calls[-1].headers and not changed.models


def test_invalid_snapshot_cannot_be_revalidated_by_a_304(tmp_path):
    seen = []

    def handler(request):
        seen.append(request.headers)
        return (
            httpx.Response(200, text="new,0", headers={"etag": '"ok"'})
            if len(seen) == 1
            else httpx.Response(304)
        )

    def collect():
        return asyncio.run(
            refresh(
                tmp_path,
                httpx.MockTransport(handler),
                sources=SourceRegistry(providers=(PROVIDER,)),
            )
        )

    assert collect().models
    file = next(tmp_path.rglob("*.json"))
    file.write_text(file.read_text().replace('"provider":"new"', '"provider":"wrong"'))
    bad = collect()
    assert not bad.models and bad.sources[0].checked_at is None
    assert "If-None-Match" not in seen[-1]


def test_conditional_notice_is_bound_to_document_as_well_as_public_url(tmp_path):
    seen = []

    def run(document_url):
        def server(request):
            seen.append(request)
            if len(seen) == 1:
                return httpx.Response(200, text="next", headers={"etag": '"1"'})
            return httpx.Response(304)

        notices = replace(NOTICES, document_url=document_url)
        response = asyncio.run(
            refresh(
                tmp_path,
                httpx.MockTransport(server),
                sources=SourceRegistry(notices=(notices,)),
            )
        )
        return response.sources[0]

    assert run(NOTICE + ".md").checked_at
    changed = run(NOTICE + ".txt")
    assert changed.stale and not changed.checked_at
    assert "if-none-match" not in seen[-1].headers
