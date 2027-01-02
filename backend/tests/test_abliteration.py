"""Standard prepaid prices, not plan allowances or per-image fees."""

from decimal import Decimal

import httpx
import pytest

from catalog.services.merge import enrich
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import ABLITERATION as RATES
from tests.test_documents import parse
from tests.test_estimates import quote

PROVIDER = "abliteration-ai"
URL = "https://docs.abliteration.ai/pricing.md"


def test_exact_ids_and_prepaid_usage() -> None:
    arlen, flash, older = parse(PROVIDER, RATES)
    assert [m.upstream_id for m in (arlen, flash, older)] == [
        "arlen-1",
        "abliterated-model-large-flash-v2",
        "abliterated-model-large",
    ]
    assert arlen.price_source == URL and source_origin(URL, PROVIDER) == "official"
    assert source_origin(URL, "abliteratedllm") is None
    assert older.status == "deprecated" and flash.status == "active"
    assert arlen.summary and "Global" in arlen.summary
    assert flash.summary and "web fetch" in flash.summary
    result = quote(
        arlen,
        input_tokens=1000,
        output_tokens=1000,
        reasoning_tokens=1000,
        cache_write_tokens=1000,
        cache_read_tokens=1000,
        searches=2,
        tool_calls=1,
        requests=3,
    )
    assert result.total == Decimal("0.1509")
    assert all(line.source == URL for line in result.lines)
    assert quote(flash, input_tokens=1000, output_tokens=1000).total == Decimal("0.003")
    assert quote(flash, input_images=1).total is None
    assert quote(flash, batch=True, input_tokens=1).total is None
    assert quote(flash, cache_write_tokens=1000).total == Decimal("0.001")
    assert quote(older, reasoning_tokens=1000).total == Decimal("0.005")


def test_directory_provenance_stays_separate_from_charges() -> None:
    direct = parse(PROVIDER, RATES.replace("0.008", "0.0095"))[0]
    directory = parse(PROVIDER, RATES.replace("10.00", "17.00"))[0]
    directory.price_source = directory.source = "https://models.dev/api.json"
    directory.summary = None
    result = enrich(direct, directory, pricing_only=True)
    assert result.summary and result.summary == direct.summary
    assert result.price_source == URL and result.source == directory.source
    assert quote(result, searches=1, tool_calls=1).total == Decimal("0.019")
    assert quote(result, output_tokens=1000).total == Decimal("0.01")
    assert result.comparisons[0].differences == ["output"]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("USD", "EUR"),
        ("Cached input / 1M", "Cached input / 1K"),
        ("**Display label**arlen-1", "**arlen-1**"),
        ("**Display label**arlen-1", "**Display label**arlen-1 (preview)"),
        ("0.30", "0.35"),
        ("standard input rate —", "priority input rate —"),
        ("always billed", "sometimes billed"),
        ("call costs", "page costs"),
        ("0.008", "unknown"),
        ("**Deprecated**", "**Preview**"),
        ("**Older**!", "**Older**"),
        ("!abliterated-model-large", "!arlen-1"),
        ("$10.00", "Contact sales"),
    ],
)
def test_malformed_rate_sheet_cannot_replace_a_good_snapshot(
    old: str, new: str
) -> None:
    assert old in RATES
    with pytest.raises(ValueError):
        parse(PROVIDER, RATES.replace(old, new, 1))


@pytest.mark.anyio
async def test_stale_response_preserves_last_good_verification() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    responses = iter(
        [
            httpx.Response(200, text=RATES),
            httpx.Response(200, text=RATES.replace("0.008", "unknown")),
            httpx.Response(503),
        ]
    )

    def handle(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL and "authorization" not in request.headers
        return next(responses)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        fresh, saved = await feed.fetch(client)
        assert saved and not fresh.stale
        for _ in range(2):
            failed, current = await feed.fetch(client)
            assert failed.stale and failed.checked_at == fresh.checked_at
            assert current == saved


def test_search_rate_uses_the_same_quantity_as_the_directory() -> None:
    arlen = parse(PROVIDER, RATES)[0]
    assert arlen.tariff
    search = next(r for r in arlen.tariff.rates if r.modality == "web_search")
    assert (search.quantity, search.price) == (1000, Decimal(8))
