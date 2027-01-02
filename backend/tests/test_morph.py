"""Direct Morph list prices are separate from the OpenRouter channel."""

from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import MORPH
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://www.morphllm.com/api/models/json?prices=list"


def test_morph_uses_exact_direct_ids_and_scaled_token_charges() -> None:
    models = {m.upstream_id: m for m in parse("morph", MORPH)}
    assert set(models) == {
        "morph-v3-fast",
        "morph-glm53-744b",
        "reflex",
        "morph-transcribe",
    }
    assert models["morph-transcribe"].tariff is None
    assert models["morph-transcribe"].price_source is None
    assert source_origin(URL, "morph") == "official"
    assert source_origin(URL, "openrouter") is None
    assert source_origin(URL.split("?")[0], "morph") is None
    model = models["morph-glm53-744b"]
    assert model.price_source == URL and model.name == "GLM"
    assert model.context == 1048576 and model.output_limit == 131072
    assert model.prices and model.prices.cache_read == Decimal("0.312")
    assert model.prices.cache_write is None
    usage = {"input_tokens": 1000, "cache_read_tokens": 500, "output_tokens": 250}
    assert quote(model, **usage).total == Decimal("0.003156")
    assert quote(model, batch=True, **usage).total == Decimal("0.001578")
    assert quote(model, service_tier="standby", **usage).total == Decimal("0.001578")
    assert quote(model, batch=True, service_tier="standby", **usage).total is None
    assert quote(model, cache_write_tokens=200).total is None
    apply = models["morph-v3-fast"]
    assert quote(apply, input_tokens=100, output_tokens=100).total == Decimal("0.0002")
    assert quote(apply, cache_read_tokens=100).total is None
    assert quote(apply, batch=True, input_tokens=100).total is None
    decision = models["reflex"]
    assert decision.inputs == ["text", "image"] and decision.outputs == ["decision"]
    assert decision.model_type == "decision"
    assert quote(decision, input_tokens=1000).total == Decimal("0.000042")
    assert decision.prices and decision.prices.output == 0


def test_morph_preserves_fractional_list_prices_and_skips_unready_models() -> None:
    body = MORPH.replace("0.00000168", "0.000000141953125").replace(
        '"id": "reflex"', '"id": "reflex", "is_ready": false'
    )
    chat, apply, speech = parse("morph", body)
    assert speech.model_type == "transcription"
    assert chat.prices and chat.prices.input == Decimal("0.141953125")
    assert apply.context is None and apply.output_limit is None
    assert quote(chat, input_tokens=1000, batch=True).total == Decimal(
        "0.0000709765625"
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"2.4"', '"3.0"'),
        ('"is_ready": true', '"is_ready": "false"'),
        ('"unit": "token"', '"unit": "minute"'),
        ("1048576", "0"),
        ("0.000000312", "-1"),
        ('"implicit": true', '"implicit": false'),
        ('"cost_usd": "0"', '"cost_usd": "0.05"'),
        ('"cached_prompt"', '"prompt"'),
        ('"completion"', '"completion_per_call"'),
        ('"cost_usd"', '"cost_eur"'),
        ('"prompt"', '"tool_call"'),
        ('{"type": "image"}', '{"type": "image", "pricing": [{"type":"image"}]}'),
        ('"decisions"', '"text"'),
        ('"type": "decisions"', '"type": "decisions", "pricing": [{"type":"answer"}]'),
        ('"reflex"', '"other-decision"'),
        ('"type": "transcription"', '"type": "text"'),
        ('"type": "image"', '"type": "text"'),
    ],
)
def test_morph_rejects_incomplete_ambiguous_or_changed_units(
    old: str, new: str
) -> None:
    with pytest.raises((KeyError, TypeError, ValueError)):
        parse("morph", MORPH.replace(old, new, 1))


@pytest.mark.anyio
async def test_morph_reuses_verified_prices_after_duplicate_invalid_data_or_outage() -> (
    None
):
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "morph")
    replies = iter(
        [
            httpx.Response(200, text=MORPH),
            httpx.Response(
                200, text=MORPH.replace("morph-v3-fast", "morph-glm53-744b")
            ),
            httpx.Response(200, json={"data": []}),
            httpx.Response(200, text=MORPH.replace("0.00000528", "unknown")),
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
            assert quote(
                kept.models[0], input_tokens=1000, batch=True
            ).total == Decimal("0.00084")
