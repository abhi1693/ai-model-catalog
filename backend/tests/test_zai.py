"""Z.ai's public USD table separates automatic cache storage and input."""

from decimal import Decimal

import httpx
import pytest

from catalog.schemas.pricing import CacheCost
from catalog.services.merge import enrich
from catalog.sources.listings import listing, tokens
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import ZAI
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://docs.z.ai/guides/overview/pricing.md"


def test_zai_matches_api_codes_and_distinguishes_free_from_unknown() -> None:
    chat, image, free, ocr = parse("zai", ZAI)
    assert chat.upstream_id == "glm-5.4" and chat.price_source == URL
    assert source_origin(URL, "zai") == "official"
    assert source_origin(URL, "zhipuai") is None
    assert quote(
        chat,
        input_tokens=2000,
        output_tokens=500,
        cache_read_tokens=1000,
        storage_token_hours=1000000,
    ).total == Decimal("0.00526")
    assert quote(chat, cache_write_tokens=100).total is None
    assert image.upstream_id == "glm-image" and image.model_type == "image"
    assert quote(image, images=3).total == Decimal("0.045")
    assert free.upstream_id == "glm-4.7-flash"
    assert quote(free, input_tokens=100, cache_read_tokens=50).total == 0
    assert ocr.upstream_id == "glm-ocr"
    assert quote(ocr, input_tokens=50).total == Decimal("0.0000015")
    assert quote(ocr, cache_read_tokens=50).total is None


def test_directory_cannot_replace_official_free_storage_with_a_free_write() -> None:
    chat = parse("zai", ZAI)[0]
    directory = listing(
        "zai",
        "Z.ai",
        "https://models.dev/api.json",
        chat.upstream_id,
        tokens(
            Decimal("1.4"),
            Decimal("4.4"),
            CacheCost(read=Decimal("0.26"), write=Decimal(0)),
        ),
    )
    merged = enrich(chat, directory, pricing_only=True)
    assert merged.source == directory.source and merged.price_source == URL
    assert merged.comparisons[0].differences == []
    assert quote(merged, cache_write_tokens=1000).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("USD", "CNY"),
        ("Latest Models", "Latest revised"),
        ("| GLM-5.4 |", "GLM-5.4"),
        ("Prices per 1M tokens.", "Prices per 1K tokens."),
        ("per image.", "per batch."),
        ("Cached Input Storage", "Cache Write"),
        ("GLM-5.4", "GLM-5.4 (US)"),
        ("Limited-time Free", "Contact sales"),
        ("4.4", "4,4"),
    ],
)
def test_zai_rejects_ambiguous_terms(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse("zai", ZAI.replace(old, new, 1))


@pytest.mark.anyio
async def test_zai_reuses_last_valid_prices_on_outage_or_duplicate() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "zai")
    replies = iter(
        [
            httpx.Response(200, text=ZAI),
            httpx.Response(503),
            httpx.Response(200, text=ZAI + ZAI),
        ]
    )

    def load(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL
        return next(replies)

    async with httpx.AsyncClient(transport=httpx.MockTransport(load)) as client:
        fresh, data = await feed.fetch(client)
        assert data and not fresh.stale
        for _ in range(2):
            stale, kept = await feed.fetch(client)
            assert stale.stale and stale.checked_at == fresh.checked_at
            assert kept == data
