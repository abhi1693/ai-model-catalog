"""Xiaomi's overseas price table and ISO currency boundary."""

from decimal import Decimal

import httpx
import pytest

from catalog.schemas.pricing import CacheCost, Multiplier, Rate
from catalog.services.history import changes, state
from catalog.sources.listings import listing, tokens
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import XIAOMI
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://mimo.mi.com/docs/en-US/price/pay-as-you-go.md"


def test_mimo_usd_tables_use_exact_model_rows_and_independent_search_fees() -> None:
    models = {m.upstream_id: m for m in parse("xiaomi", XIAOMI)}
    assert len(models) == 5
    assert source_origin(URL, "xiaomi") == "official"
    assert source_origin(URL, "xiaomi-cn") is None
    pro = models["mimo-v2.6-pro"]
    assert pro.prices and pro.price_source == URL
    assert pro.prices.input == Decimal("0.435") and pro.prices.cache_read == Decimal(
        "0.0036"
    )
    usage = {
        "input_tokens": 1000,
        "output_tokens": 500,
        "cache_read_tokens": 1000,
        "searches": 2,
    }
    assert quote(pro, **usage).total == Decimal("0.0108736")
    assert quote(pro, batch=True, **usage).total == Decimal("0.0104368")
    assert quote(pro, cache_write_tokens=1000).total is None
    ultra = models["mimo-v2.6-pro-ultraspeed"]
    assert quote(ultra, input_tokens=1000).total == Decimal("0.00435")
    assert quote(ultra, input_tokens=1000, batch=True).total is None


def test_same_mimo_batch_prices_switch_evidence_without_a_price_event() -> None:
    old = listing(
        "xiaomi",
        "Xiaomi",
        "https://models.dev",
        "mimo-v2.6-pro",
        [
            *tokens(
                Decimal("0.435"), Decimal("0.87"), CacheCost(read=Decimal("0.0036"))
            ),
            Rate(
                modality="web_search",
                direction="request",
                unit="search",
                quantity=1000,
                price=Decimal(5),
            ),
        ],
        multipliers=[
            Multiplier.text(when={"batch": {"equals": True}}, factor=Decimal("0.5"))
        ],
    )
    new = parse("xiaomi", XIAOMI)[0]
    assert changes(state(old), state(new)) == ["evidence"]
    changed = parse("xiaomi", XIAOMI.replace("$0.0018", "$0.0024"))[0]
    assert "price" in changes(state(old), state(changed))


def test_mimo_completion_counts_remain_compatible_during_the_tts_promotion() -> None:
    direct = next(
        m for m in parse("xiaomi", XIAOMI) if m.upstream_id == "mimo-v2.5-tts"
    )
    previous = listing(
        "xiaomi",
        "Xiaomi",
        "https://models.dev",
        "mimo-v2.5-tts",
        tokens(Decimal(0), Decimal(0)),
        kind="speech",
        inputs=["text"],
        outputs=["audio"],
    )
    assert changes(state(previous), state(direct)) == ["evidence"]
    assert quote(direct, input_tokens=128, output_tokens=2048).total == 0


def test_mimo_truncated_batch_table_does_not_remove_a_discount() -> None:
    start, _, tail = XIAOMI.partition("<tr><td>**Batch API**")
    with pytest.raises(ValueError, match="Batch"):
        parse("xiaomi", start + tail[tail.index("</tbody>") :])


def test_mimo_batch_uses_published_cache_hit_price_even_if_discount_differs() -> None:
    pro = parse("xiaomi", XIAOMI.replace("$0.0018", "$0.0024"))[0]
    assert pro.upstream_id == "mimo-v2.6-pro"
    assert quote(pro, cache_read_tokens=1000000, batch=True).total == Decimal("0.0024")
    assert quote(pro, cache_read_tokens=1000000).total == Decimal("0.0036")


def test_mimo_zero_standard_input_preserves_full_batch_table() -> None:
    model = parse("xiaomi", XIAOMI.replace("$0.435", "$0", 1))[0]
    assert quote(model, input_tokens=1000000).total == 0
    assert quote(model, input_tokens=1000000, batch=True).total == Decimal("0.2175")


def test_mimo_asr_uses_exact_hourly_price_and_tts_requires_explicit_waiver() -> None:
    models = {m.upstream_id: m for m in parse("xiaomi", XIAOMI)}
    asr = models["mimo-v2.5-asr"]
    assert asr.model_type == "transcription"
    assert quote(asr, audio_input_seconds=90).total == Decimal("0.00185")
    assert quote(asr, input_tokens=90).total is None
    for key in ("mimo-v2.5-tts", "mimo-v2.5-tts-voiceclone"):
        speech = models[key]
        assert speech.model_type == "speech" and speech.outputs == ["audio"]
        assert quote(speech, input_tokens=1000, output_tokens=1000).total == 0
        assert quote(speech, searches=1).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("dollar / M", "dollar / K"),
        ("Cache Write: Limited-time Free", "Cache Write: $1"),
        ("### Overseas Pricing", "### Other Pricing"),
        ("Input (Cache Hit)", "Input (Cache Miss)"),
        ("$0.0036", "¥0.0036"),
        ('rowspan="2"', 'rowspan="3"'),
        ("Real-time API", "Reserved"),
        ("<td>**Batch API**</td>", '<td rowspan="2">**Batch API**</td>'),
        ("<tr><td>Domestic", "<tr></tr><tr><td>Domestic"),
        ("Batch API", "Real-time API"),
        ("`mimo-v2.6-pro`</td><td>$0.0018", "`mimo-next`</td><td>$0.0018"),
        ("mimo-v2.6-pro-ultraspeed", "mimo-v2.6-pro"),
        ("$0.074 /h", "$0.074 /min"),
        ("$5 /1000 times", "$5 /100 times"),
        ("Overseas Internet", "Domestic Internet"),
        ("Free for a limited time:", "Trial only:"),
        ("mimo-v2.5-tts-voiceclone", "mimo-v2.6-pro"),
        ("<td>$0.435</td>", ""),
        ("<td>$0.87</td>", "<td>$0.87"),
        ("mimo-v2.5-asr", "Another Label"),
    ],
)
def test_ambiguous_mimo_tables_are_rejected(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse("xiaomi", XIAOMI.replace(old, new, 1))


@pytest.mark.anyio
async def test_mimo_never_falls_back_to_domestic_prices_for_usd_listings() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "xiaomi")
    replies = iter(
        [
            httpx.Response(200, text=XIAOMI),
            httpx.Response(200, text=XIAOMI.partition("### Overseas")[0]),
            httpx.Response(502),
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
            assert kept and kept.model_dump(mode="json") == data.model_dump(mode="json")
            saved = next(m for m in kept.models if m.upstream_id == "mimo-v2.6-pro")
            assert quote(
                saved, batch=True, input_tokens=1000, searches=1
            ).total == Decimal("0.0052175")
