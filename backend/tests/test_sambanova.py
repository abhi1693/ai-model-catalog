"""SambaCloud publishes USD per token in its unauthenticated list API."""

from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import SAMBANOVA
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://api.sambanova.ai/v1/models"


def test_automatic_cache_hits_and_uncached_prompts_have_distinct_prices() -> None:
    glm, gemma = parse("sambanova", SAMBANOVA)
    assert [glm.upstream_id, gemma.upstream_id] == ["GLM-5.3", "gemma-4-31B-it"]
    assert glm.price_source == gemma.price_source == URL
    assert source_origin(URL, "sambanova") == "official"
    assert source_origin(URL, "zai") is None
    assert glm.context is None and glm.output_limit is None
    assert glm.prices and glm.prices.cache_read == Decimal("0.14")
    assert glm.prices.cache_write is None
    assert quote(
        glm, input_tokens=1000, cache_read_tokens=500, output_tokens=250
    ).total == Decimal("0.00507")
    assert quote(glm, cache_write_tokens=1000).total is None
    assert quote(gemma, input_tokens=1000, output_tokens=1000).total == Decimal(
        "0.00153"
    )
    assert quote(gemma, cache_read_tokens=500).total is None
    free_hit, _ = parse("sambanova", SAMBANOVA.replace("0.00000014", "0"))
    assert quote(free_hit, input_tokens=1000, cache_read_tokens=500).total == Decimal(
        "0.0028"
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"list"', '"page"'),
        ('"model"', '"embedding"'),
        ('"GLM-5.3"', '" GLM-5.3"'),
        ('"completion"', '"audio"'),
        ('"prompt"', '"cost_per_minute"'),
        ('"prompt":', '"currency": "EUR", "prompt":'),
        ('"0.00000280"', "null"),
        ('"0.00000880"', '"NaN"'),
        ('"0.00000014"', "-1"),
        ('"0.00000000"', "0.000001"),
        ('"input_cache_read": "0.00000014",', ""),
        ('"input_cache_write"', '"explicit_write"'),
    ],
)
def test_sambanova_rejects_ambiguous_charges(old: str, new: str) -> None:
    with pytest.raises((ValueError, TypeError, KeyError)):
        parse("sambanova", SAMBANOVA.replace(old, new, 1))


@pytest.mark.anyio
async def test_a_bad_sambanova_refresh_retains_the_last_verified_rates() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "sambanova")
    replies = iter(
        [
            httpx.Response(200, text=SAMBANOVA),
            httpx.Response(200, text=SAMBANOVA.replace("gemma-4-31B-it", "GLM-5.3")),
            httpx.Response(200, json={"object": "list", "data": []}),
            httpx.Response(200, text=SAMBANOVA.replace("0.00000280", "unknown")),
            httpx.Response(503),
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
            assert kept and kept.model_dump(mode="json") == saved.model_dump(
                mode="json"
            )
            assert quote(kept.models[0], input_tokens=1000).total == Decimal("0.0028")
