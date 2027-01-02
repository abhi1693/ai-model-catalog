"""Lyceum list prices, overnight service window and exact retirement notices."""

from datetime import date
from decimal import Decimal

import httpx
import pytest

from catalog.services.refresh import refresh
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.lyceum import PRICES, RETIREMENTS
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://mcp.lyceum.technology/prices"
NOTICES = "https://docs.lyceum.technology/docs/inference/model-retirements"
PROVIDER = "lyceum"
FLASH = "deepseek/deepseek-v4.1-flash"
PINNED = FLASH + "-1214"
OLDER = "deepseek/deepseek-v4-flash-0731"


@pytest.mark.parametrize(
    ("time", "amount"),
    [
        ("20:59:59", "0.002963"),
        ("21:00:00", "0.0014815"),
        ("23:59:59", "0.0014815"),
        ("00:00:00", "0.0014815"),
        ("04:59:59", "0.0014815"),
        ("05:00:00", "0.002963"),
    ],
)
def test_half_price_only_for_explicitly_discounted_ids_and_hours(
    time: str, amount: str
) -> None:
    models = {m.upstream_id: m for m in parse(PROVIDER, PRICES)}
    assert len(models) == 7 and models[PINNED].price_source == URL
    assert source_origin(URL, PROVIDER) == "official"
    assert source_origin(URL, "deepseek") is None
    workload = {
        "input_tokens": 1000,
        "cache_read_tokens": 1000,
        "output_tokens": 1000,
        "reasoning_tokens": 1000,
        "at": f"2027-01-02T{time}Z",
    }
    result = quote(models[PINNED], **workload)
    assert result.total == Decimal(amount)
    assert all(line.source == URL for line in result.lines)
    assert quote(models[FLASH], **workload).total == Decimal("0.002963")
    assert quote(models[PINNED], input_tokens=1, batch=True).total is None
    assert quote(models[PINNED], cache_write_tokens=1).total is None


def test_input_only_models_and_routers_do_not_charge_for_generated_text() -> None:
    models = {m.upstream_id: m for m in parse(PROVIDER, PRICES)}
    for key, kind, price in [
        ("cloudflare/clef", "decision", "0.00024"),
        ("qwen/qwen3-embedding-8b", "embedding", "0.00002"),
    ]:
        m = models[key]
        assert m.model_type == kind and m.outputs == [kind]
        assert quote(m, input_tokens=1000).total == Decimal(price)
        if kind == "decision":
            assert m.prices and m.prices.output == 0
            assert quote(m, input_tokens=1000, output_tokens=1).total == Decimal(price)
        else:
            assert m.prices is None and quote(m, output_tokens=1).total is None
    router = models["lyceum/router"]
    assert router.pricing_status == "variable" and not router.tariff
    assert quote(router, input_tokens=1000).total is None
    instant = models["qwen/qwen3.8-27b-instant"]
    assert quote(instant, input_tokens=1000).total == Decimal("0.0004")
    assert "qwen/qwen3.8-27b" not in models


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"context":"1M"', '"context":"1M","note":"A minimum spend applies."'),
        ("22:00", "20:00"),
        ("CET", "CEST"),
        ("50%", "40%"),
        ("automatically", "optionally"),
        ("0.0165", "0.0166"),
        ("0.125", "0.1249"),
        ("0.65", "0.63"),
        ('"usd"', '"aud"'),
        ('"cached"', '"other"'),
        ("0.033", "null"),
        ('"input":0.33', '"input":-0.33'),
        ("1.3", '"NaN"'),
        ("Billed on input only.", "Minimum charge applies."),
        ('"output":0}', '"output":0.3}'),
        ("qwen/qwen3.8-27b-instant", "unknown/redirect"),
    ],
)
def test_reject_inconsistent_dollar_rates_and_schedule(old: str, new: str) -> None:
    with pytest.raises((TypeError, ValueError, KeyError)):
        parse(PROVIDER, PRICES.replace(old, new, 1))


@pytest.mark.anyio
async def test_retirements_apply_to_exact_lyceum_ids_and_survive_failed_sources() -> (
    None
):
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    notices = next(f for f in DEFAULT_SOURCES.notices if f.provider == PROVIDER)
    sources = SourceRegistry(providers=(feed,), notices=(notices,))
    payloads = {URL: PRICES, NOTICES + ".md": RETIREMENTS}

    def serve(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and "authorization" not in request.headers
        return httpx.Response(200, text=payloads[str(request.url)])

    fresh = await refresh(httpx.MockTransport(serve), sources=sources)
    assert len(fresh.sources) == 2 and not any(s.stale for s in fresh.sources)
    models = {m.upstream_id: m for m in fresh.models}
    old = models[OLDER]
    assert old.status == "deprecated" and old.retirement == date(2099, 1, 5)
    assert old.notice_source == NOTICES and old.replacements == [FLASH]
    assert not models[FLASH].retirement and not models[PINNED].retirement
    payloads[URL] = PRICES.replace("0.0165", "0.099")
    payloads[NOTICES + ".md"] = RETIREMENTS.replace("Retires on", "Released")
    stale = await refresh(httpx.MockTransport(serve), sources=sources)
    assert all(s.stale for s in stale.sources)
    assert [s.checked_at for s in fresh.sources] == [
        s.checked_at for s in stale.sources
    ]
    assert {m.upstream_id: m for m in stale.models}[OLDER].retirement == old.retirement
    assert (
        quote(models[OLDER], input_tokens=1000, at="2099-01-05T00:00:00Z").total is None
    )


@pytest.mark.parametrize(
    "body",
    [
        RETIREMENTS.replace("Retires on", "Released on"),
        RETIREMENTS.replace("5 January 2099", "not scheduled"),
        RETIREMENTS.replace("`" + OLDER + "`", "DeepSeek V4 Flash"),
        RETIREMENTS.replace("`" + FLASH + "`", "DeepSeek V4.1 Flash"),
        RETIREMENTS + RETIREMENTS,
    ],
)
def test_invalid_announcements_cannot_set_or_overwrite_a_retirement(body: str) -> None:
    notices = next(f for f in DEFAULT_SOURCES.notices if f.provider == PROVIDER)
    with pytest.raises(ValueError):
        notices.parse(body)
