from decimal import Decimal

import httpx
import pytest

from catalog.services.pricing_info import describe_prices
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from tests.rate_fixtures import META
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://dev.meta.ai/docs/pricing-rate-limits"


def test_meta_standard_prices_reasoning_searches_and_cached_context() -> None:
    models = {m.upstream_id: m for m in parse("meta", META)}
    assert set(models) == {
        "muse-wonder-1.0",
        "muse-spark-1.1",
        "muse-spark-1.2",
        "muse-spark-1.3",
        "muse-ember-1.0",
        "muse-ember-1.1",
        "muse-image-1.0",
        "muse-image-2.0",
        "muse-video-2.0",
        "muse-voice-transcribe-1.0",
        "muse-realtime-voice-1.0",
    }
    assert source_origin(URL, "meta") == "official"
    assert all(
        m.price_source == URL and describe_prices(m).pricing_status == "complete"
        for m in models.values()
    )
    wonder = models["muse-wonder-1.0"]
    assert quote(
        wonder,
        input_tokens=1000,
        cache_read_tokens=1000,
        output_tokens=300,
        reasoning_tokens=200,
        searches=2,
    ).total == Decimal("0.0192")
    spark = models["muse-spark-1.1"]
    assert quote(
        spark, input_tokens=1000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.00565")
    assert quote(spark, service_tier="contributor", input_tokens=1000).total is None
    ember = models["muse-ember-1.0"]
    assert quote(
        ember, input_tokens=199000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.020404")
    assert quote(
        ember,
        input_tokens=199001,
        cache_read_tokens=1000,
        output_tokens=500,
        reasoning_tokens=500,
        searches=1,
    ).total == Decimal("0.0637123")
    assert quote(
        models["muse-ember-1.1"],
        input_tokens=199001,
        cache_read_tokens=1000,
        output_tokens=1000,
    ).total == Decimal("0.01428207")


def test_media_uses_generated_images_video_seconds_or_connected_time() -> None:
    models = {m.upstream_id: m for m in parse("meta", META)}
    image = models["muse-image-1.0"]
    assert image.outputs == ["image"] and quote(image, images=3).total == Decimal(
        "0.03"
    )
    assert quote(image, images=3, searches=1).total is None
    assert quote(
        models["muse-video-2.0"], video_seconds=4, video_input_seconds=2
    ).total == Decimal("0.46")
    assert quote(
        models["muse-voice-transcribe-1.0"], audio_input_seconds=61
    ).total == Decimal("0.00305")
    voice = models["muse-realtime-voice-1.0"]
    assert quote(voice, session_seconds=90).total == Decimal("0.03")
    assert quote(voice, audio_input_seconds=90).total is None
    assert quote(voice, session_seconds=60, searches=1).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("muse-spark-1.1`", "muse-spark-1.1-contributor`"),
        ("muse-spark-1.3`", "muse-spark-1.2`"),
        ("`muse-wonder-1.0`", "Muse Wonder"),
        ("muse-ember-1.1", "muse-ember-1.2"),
        ("Generated image", "Input image"),
        ("Session time", "Speaking time"),
        ("muse-wonder-1.0", "muse-ember-1.1"),
        ("Standard mode (per 1M tokens)", "Contributor mode (per 1M tokens)"),
        ("Over 200K", "Over 300K"),
        ("cached tokens included", "cached tokens excluded"),
        ("Cached input |", "Output |"),
        ("$4.00", "€4.00"),
        ("$4.00 |", "$4.00 | $1.00 |"),
        ("1,000 search queries", "100 search queries"),
        ("### Muse Video", "### Muse Spark"),
        ("$0.01 per image", "$0.01 per request"),
        ("`muse-image-1.0`", "`muse-video-2.0`"),
        ("Input video", "Generated video"),
        ("$0.18 per hour", "$0.18 per minute"),
        ("muse-voice-transcribe-1.0", "muse-voice-transcribe-2.0"),
        ("https://dev.meta.ai/docs/muse-realtime-voice", "https://example.com/"),
    ],
)
def test_incomplete_or_ambiguous_meta_tables_are_rejected(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse("meta", META.replace(old, new, 1))


@pytest.mark.anyio
async def test_failed_meta_document_retains_last_complete_price_sheet() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == "meta")
    replies = iter(
        [
            httpx.Response(200, text=META),
            httpx.Response(200, text=META.split("### Muse Image")[0]),
            httpx.Response(502),
        ]
    )

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and str(request.url) == URL + ".md"
        return next(replies)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        fresh, saved = await feed.fetch(client)
        assert saved and not fresh.stale and fresh.url == URL
        for _ in range(2):
            stale, previous = await feed.fetch(client)
            assert stale.stale and stale.checked_at == fresh.checked_at
            assert previous and previous.model_dump(mode="json") == saved.model_dump(
                mode="json"
            )
