"""The same lab's direct API, Perplexity Agent and Orchestrator are different offers."""

from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest

from catalog.services.refresh import refresh
from catalog.services.schedule import schedule
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.perplexity_fixtures import AGENT
from tests.test_documents import parse
from tests.test_estimates import quote

AGENT_URL = "https://docs.perplexity.ai/llms-full.txt"
PROVIDER = "perplexity-agent"


def test_agent_cache_and_tier_charges_move_together_above_the_boundary() -> None:
    models = {m.upstream_id: m for m in parse(PROVIDER, AGENT)}
    assert len(models) == 14
    assert source_origin(AGENT_URL, PROVIDER) == "official"
    assert source_origin(AGENT_URL, "openai") is None
    assert "gpt-6.3-astra" not in models and "not/a-real-id" not in models
    model = models["openai/gpt-6.3-astra"]
    assert model.price_source == AGENT_URL and model.provider == PROVIDER
    usage = {"input_tokens": 271000, "cache_read_tokens": 1000, "output_tokens": 100}
    assert quote(model, **usage).total == Decimal("2.1724")
    for tier in ("fast", "priority"):
        assert quote(
            model, **usage, service_tier=tier, cache_write_tokens=1, searches=2
        ).total == Decimal("8.69064")
    assert quote(model, **usage, service_tier="flex").total is None
    assert quote(model, batch=True, **usage).total is None


def test_agent_honors_default_fallbacks_and_does_not_discount_searches() -> None:
    models = {m.upstream_id: m for m in parse(PROVIDER, AGENT)}
    nano = models["openai/gpt-5.4-nano"]
    for name in ("priority", "fast", "standard"):
        assert quote(nano, service_tier=name, cache_write_tokens=1000).total == Decimal(
            "0.0002"
        )
    assert quote(nano, service_tier="flex", input_tokens=1000).total == Decimal(
        "0.0001"
    )
    gemini = models["google/gemini-4-argon"]
    assert quote(
        gemini,
        cache_write_tokens=500,
        reasoning_tokens=100,
        searches=1,
        service_tier="flex",
    ).total == Decimal("0.0045")
    sonar = models["perplexity/sonar"]
    assert quote(sonar, service_tier="priority", input_tokens=1000).total is None
    assert quote(sonar, cache_write_tokens=1000).total == Decimal("0.00025")
    assert quote(sonar, tool_calls=1).total is None


def test_agent_grok_inclusive_threshold_is_not_one_token_late() -> None:
    grok = next(m for m in parse(PROVIDER, AGENT) if m.upstream_id == "xai/grok-4.6")
    assert quote(grok, input_tokens=199999).total == Decimal("0.399998")
    assert quote(grok, input_tokens=199999, cache_read_tokens=1).total == Decimal(
        "0.799997"
    )
    assert quote(grok, cache_write_tokens=200000).total == Decimal("0.8")


def test_agent_expired_prices_are_only_available_for_past_estimates() -> None:
    m = next(
        m for m in parse(PROVIDER, AGENT) if m.upstream_id == "google/gemini-3.7-flash"
    )
    assert quote(m, input_tokens=1000, at="2026-12-31T23:59Z").total == Decimal(
        "0.00075"
    )
    assert quote(m, input_tokens=1000, at="2027-01-01T00:00Z").total is None
    (expired,), _ = schedule([m], datetime(2027, 1, 1, tzinfo=UTC))
    assert expired.prices is None and expired.current_rates == []


def test_agent_missing_model_section_does_not_replace_the_last_table() -> None:
    start, _, tail = AGENT.partition("> [tab] xAI")
    with pytest.raises(ValueError):
        parse(PROVIDER, start + tail[tail.index("> [tab] Perplexity") :])


def test_perplexity_specialists_have_distinct_units_and_free_decision_output() -> None:
    models = {m.upstream_id: m for m in parse(PROVIDER, AGENT)}
    vector = models["pplx-embed-v2-context-0.6b"]
    assert vector.model_type == "embedding" and vector.inputs == ["text", "image"]
    assert quote(vector, input_tokens=10000, image_input_tokens=1000).total == Decimal(
        "0.0006"
    )
    plain = models["pplx-embed-v1-0.6b"]
    assert quote(plain, input_tokens=10000).total == Decimal("0.00004")
    assert quote(plain, image_input_tokens=1000).total is None
    for key in ("pplx-decider-v1.3", "guardian-1-decider"):
        decision = models[key]
        assert decision.model_type == "decision"
        assert quote(
            decision, input_tokens=1000, output_tokens=500, searches=3, tool_calls=1
        ).total == Decimal("0.00352")
        assert quote(
            decision, input_tokens=1000, output_tokens=500, batch=True
        ).total == Decimal("0.00002")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Input (\\$/1M)", "Input (\\$/1K)"),
        ("Cache read", "Cache miss"),
        ("8.00 (≤272k)", "8.00 (<272k)"),
        ("40.00 (≤272k) 60.00 (>272k)", "40.00 (≤200k) 60.00 (>200k)"),
        ("95% off input", "120% off input"),
        ("95% off input", "free at launch"),
        ("openai/gpt-6.3-astra", "GPT 6.3"),
        ("openai/gpt-6.3-astra", "openai/gpt-5.4-nano"),
        ("Flex requests return HTTP 400.", "Flex requires approval."),
        ("0.5 for `flex`", "half"),
        ("December 31, 2026", "Q3"),
        ("Cache write** column", "Cache storage** column"),
        ("### Standard Embeddings", "### Misc"),
        ("Images (\\$/1M tokens)", "Images each"),
        ("per invocation", "per month"),
        ("Free | None", "Free | $0.01"),
        ("Free | None", "$0.02 | None"),
        ("Each successful URL fetch costs", "Each attempted URL fetch costs"),
        ("bill input tokens at the same prices", "offer a discount"),
        ("> [tab] OpenAI", "> [tab] Unknown"),
        ("openai/gpt-6.3-astra", "perplexity/other"),
        (
            "`fast`, `flex`, `priority` Flex requests return HTTP 400.",
            "`fast`, `flex`,  ",
        ),
        ("### Tool Pricing", "### Agent Add-ons"),
        ("Tool | Price", "Tool | Quantity"),
        ("pplx-embed-v1-0.6b", "embedding"),
        ("Per-request fee", "Per-minute fee"),
        ("The `google/gemini-3.8-flash`", "The `google/gemini-3.4-flash`"),
        ("(≤272k)", "(≤0k)"),
        ("5.00 | 25.00", "5.00 | 25.00 | 2.00"),
        ("0.0625 | — | — |", "0.0625 | `priority` | — |"),
    ],
)
def test_bad_agent_rate_cards_are_rejected(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse(PROVIDER, AGENT.replace(old, new, 1))


@pytest.mark.anyio
async def test_agent_publication_uses_current_notices_and_recovers_missing_rate_cards() -> (
    None
):
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    registry = SourceRegistry(providers=(feed,))
    replies = iter(
        [
            httpx.Response(200, text=AGENT),
            httpx.Response(200, text=AGENT.partition("# Pricing")[0]),
            httpx.Response(503),
        ]
    )

    def load(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == AGENT_URL
        return next(replies)

    transport = httpx.MockTransport(load)
    fresh = await refresh(transport, sources=registry)
    assert not fresh.sources[0].stale
    opus = next(m for m in fresh.models if m.upstream_id == "anthropic/claude-opus-4-5")
    assert opus.status == "deprecated" and opus.retirement == date(2027, 1, 22)
    for _ in range(2):
        backup = await refresh(transport, sources=registry)
        assert (
            backup.sources[0].stale
            and backup.sources[0].checked_at == fresh.sources[0].checked_at
        )
        assert len(backup.models) == len(fresh.models)
        saved = next(
            m for m in backup.models if m.upstream_id == "openai/gpt-6.3-astra"
        )
        assert quote(saved, input_tokens=500, service_tier="fast").total == Decimal(
            "0.008"
        )
