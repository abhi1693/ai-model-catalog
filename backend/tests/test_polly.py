"""Amazon Polly uses a character meter for each engine and AWS region."""

import json
from datetime import date
from decimal import Decimal

import httpx
import pytest

from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.polly import polly_prices
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonPolly/current/index.json"


def test_speech_quotes_require_a_published_engine_and_region() -> None:
    models = {
        m.upstream_id: m for m in parse("amazon-polly", json.dumps(polly_prices()))
    }
    assert set(models) == {"standard", "neural", "long-form", "generative"}
    assert source_origin(URL, "amazon-polly") == "official"
    assert source_origin(URL, "amazon-bedrock") is None
    for m in models.values():
        assert (
            m.model_type == "speech" and m.inputs == ["text"] and m.outputs == ["audio"]
        )
        assert m.price_source == URL and m.has_rates and not m.prices
        assert quote(m, input_characters=1000).total is None
        assert quote(m, input_characters=1000, region="ca-west-1").total is None
    standard = models["standard"]
    assert [r.region for r in standard.routes] == ["us-east-1", "us-gov-west-1"]
    assert quote(standard, region="us-east-1", input_characters=123).total == Decimal(
        "0.000492"
    )
    assert quote(
        standard, route="us-gov-west-1", input_characters=1000
    ).total == Decimal("0.0048")
    assert quote(standard, region="us-east-1", input_tokens=1000).total is None
    assert (
        quote(
            standard,
            region="us-east-1",
            input_characters=1000,
            at="2026-09-30T23:59:59Z",
        ).total
        is None
    )
    assert quote(
        models["neural"], region="ap-south-1", input_characters=1000
    ).total == Decimal("0.016")
    assert quote(
        models["long-form"], region="us-east-1", input_characters=1000
    ).total == Decimal("0.1")
    generative = models["generative"]
    (route,) = generative.routes
    assert route.skus == {"input_characters": "G"} and route.source == URL
    assert route.tariff and route.tariff.effective_from == date(2026, 10, 1)
    result = quote(generative, region="us-east-1", input_characters=1000)
    assert result.total == Decimal("0.03") and result.lines[0].source == URL


def test_only_an_explicit_zero_on_the_matching_meter_counts_as_free() -> None:
    data = polly_prices()
    data["terms"]["OnDemand"]["G"]["offer"]["priceDimensions"]["character"][
        "pricePerUnit"
    ]["USD"] = "0"
    models = parse("amazon-polly", json.dumps(data))
    model = next(m for m in models if m.upstream_id == "generative")
    assert quote(model, route="us-east-1", input_characters=100).total == 0


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("AmazonPolly", "AmazonBedrock"),
        ('"servicecode": "AmazonPolly"', '"servicecode": "AmazonS3"'),
        ('"sku": "GOV"', '"sku": "N"'),
        ('"Generative"', '"Standard"'),
        ("SynthesizeSpeechNeural-Characters", "SynthesizeSpeechNeural-Hours"),
        ('"us-gov-west-1"', '"us-east-1"'),
        ('"us-gov-west-1"', '"unknown"'),
        ('"unit": "Characters"', '"unit": "Minutes"'),
        ('"beginRange": "0"', '"beginRange": "100"'),
        ('"appliesTo": []', '"appliesTo": ["limited"]'),
        ('"USD":', '"EUR":'),
        ("0.0000048", "-1"),
    ],
)
def test_invalid_or_ambiguous_polly_prices_fail_validation(
    before: str, after: str
) -> None:
    payload = json.dumps(polly_prices())
    assert before in payload
    with pytest.raises((TypeError, ValueError, KeyError)):
        parse("amazon-polly", payload.replace(before, after, 1))


@pytest.mark.anyio
async def test_polly_retains_prices_on_a_partial_or_failed_download() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "amazon-polly")
    partial = polly_prices()
    del partial["products"]["G"]
    replies = iter(
        [
            httpx.Response(200, json=polly_prices()),
            httpx.Response(200, json=partial),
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
        for _ in range(2):
            stale, kept = await feed.fetch(client)
            assert stale.stale and stale.checked_at == fresh.checked_at
            assert kept and kept.model_dump(mode="json") == saved.model_dump(
                mode="json"
            )
