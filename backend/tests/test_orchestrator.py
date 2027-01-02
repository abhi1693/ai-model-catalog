"""Perplexity Orchestrator lists its own channels, limits, cache prices and tiers."""

from datetime import date
from decimal import Decimal

import httpx
import pytest

from catalog.services.refresh import refresh
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.perplexity_fixtures import ORCHESTRATOR
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://docs.perplexity.ai/docs/orchestrator/models.md"
PROVIDER = "perplexity-orchestrator"


def test_orchestrator_channel_uses_the_returned_tier_and_full_id() -> None:
    models = {m.upstream_id: m for m in parse(PROVIDER, ORCHESTRATOR)}
    assert source_origin(URL, PROVIDER) == "official"
    assert source_origin(URL, "perplexity-agent") is None
    assert source_origin(URL, "openai") is None
    luna = models["openai/gpt-6-luna"]
    assert luna.context == 1050000 and luna.output_limit == 128000
    assert luna.provider == PROVIDER and luna.price_source == URL
    assert quote(luna, input_tokens=1000, service_tier="flex").total == Decimal(
        "0.00005"
    )
    assert quote(
        luna, input_tokens=1000, cache_write_tokens=1000, service_tier="fast"
    ).total == Decimal("0.00045")
    assert quote(luna, searches=1).total is None
    astra = models["openai/gpt-6.3-astra"]
    assert quote(astra, input_tokens=1000, service_tier="flex").total is None
    assert quote(
        astra,
        input_tokens=272000,
        cache_write_tokens=1,
        reasoning_tokens=10,
        service_tier="priority",
    ).total == Decimal("8.70524")
    assert quote(
        models["openai/gpt-5.4-nano"], input_tokens=1000, service_tier="priority"
    ).total == Decimal("0.0002")
    google = models["google/gemini-4-argon"]
    assert quote(google, input_tokens=1000, service_tier="flex").total == Decimal(
        "0.002"
    )
    assert quote(google, input_tokens=1000, service_tier="fast").total is None
    assert quote(models["google/gemini-3.8-flash"], input_tokens=1000).total is None


def test_orchestrator_cache_duration_and_tariff_change_at_exact_context() -> None:
    models = {m.upstream_id: m for m in parse(PROVIDER, ORCHESTRATOR)}
    haiku = models["anthropic/claude-haiku-5-5"]
    assert quote(haiku, cache_write_tokens=100000, cache_ttl="5m").total == Decimal(
        "0.0125"
    )
    assert quote(haiku, cache_write_tokens=100001, cache_ttl="5m").total == Decimal(
        "0.062500625"
    )
    assert quote(haiku, cache_write_tokens=100001, cache_ttl="1h").total == Decimal(
        "0.100001"
    )
    assert quote(haiku, cache_write_tokens=1000, cache_ttl="12h").total is None
    assert quote(models["amazon/ergo-1.0"], cache_write_tokens=1000).total == Decimal(
        "0.00125"
    )
    deepseek = models["perplexity/deepseek-v4.1-flash-1214"]
    assert deepseek.context == 1048576 and deepseek.output_limit == 393216
    assert quote(deepseek, cache_write_tokens=1000).total is None
    assert quote(deepseek, cache_read_tokens=1000).total == Decimal("0.000006")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Input (\\$/1M)", "Input (\\$/1K)"),
        ("1,050,000", "unknown"),
        ("128,000", "—"),
        ("Tier 1", "Trial"),
        ("0.10 (≤100k)", "0.10 (≤1M)"),
        ("Anthropic models and on", "partner models and on"),
        ("`openai/gpt-6-*`", "`unknown/*`"),
        ("1.25 times", "variable"),
        ("at the output rate otherwise", "at a fixed rate"),
        ("One-hour cache writes", "Two-hour cache writes"),
        ("`flex` costs 0.5×", "`flex` costs ?×"),
        ("Google Gemini models accept", "Google Gemini models reject"),
        ("Token rates", "Request rates"),
        ("2× the listed rates", "Unknown"),
        ("`fast` | 2×", "`fast` | 3×"),
        ("| `default` | Listed rates", "| `default` | 3× the listed rates"),
        ("`openai/gpt-5.3-codex`: unavailable", "unknown"),
        ("`openai/gpt-5.4-nano` | Tier", "`openai/gpt-6-luna` | Tier"),
        ("`openai/gpt-5.4-nano` | Tier", "`other/another` | Tier"),
    ],
)
def test_orchestrator_rejects_ambiguous_publications(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse(PROVIDER, ORCHESTRATOR.replace(old, new, 1))


@pytest.mark.anyio
async def test_orchestrator_uses_its_own_deprecation_notices_and_last_good_fees() -> (
    None
):
    source = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    replies = iter(
        [
            httpx.Response(200, text=ORCHESTRATOR),
            httpx.Response(200, text=ORCHESTRATOR.partition("## Billing")[0]),
            httpx.Response(502),
        ]
    )

    def load(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL
        return next(replies)

    registry = SourceRegistry(providers=(source,))
    transport = httpx.MockTransport(load)
    current = await refresh(transport, sources=registry)
    models = {m.upstream_id: m for m in current.models}
    assert not current.sources[0].stale
    assert models["anthropic/claude-sonnet-4-5"].retirement == date(2027, 1, 22)
    old = models["perplexity/deepseek-v4.1-flash"]
    assert old.retirement == date(2027, 1, 15) and old.replacements == [
        "perplexity/deepseek-v4.1-flash-1214"
    ]
    for _ in range(2):
        recovered = await refresh(transport, sources=registry)
        assert (
            recovered.sources[0].stale
            and recovered.sources[0].checked_at == current.sources[0].checked_at
        )
        assert len(recovered.models) == len(current.models)
        gemini = next(
            m for m in recovered.models if m.upstream_id == "google/gemini-4-argon"
        )
        assert quote(gemini, input_tokens=1000, service_tier="flex").total == Decimal(
            "0.002"
        )
