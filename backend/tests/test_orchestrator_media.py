"""Image, reasoning and video meters for Orchestrator remain distinct."""

from datetime import date
from decimal import Decimal

import pytest

from catalog.sources.registry import DEFAULT_SOURCES
from tests.perplexity_fixtures import ORCHESTRATOR
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_orchestrator import PROVIDER


def test_image_token_rates_separate_output_and_reasoning() -> None:
    models = {m.upstream_id: m for m in parse(PROVIDER, ORCHESTRATOR)}
    model = models["google/nano-banana-3"]
    assert model.model_type == "image" and model.outputs == ["image"]
    result = quote(
        model,
        input_tokens=1000,
        cache_read_tokens=1000,
        image_output_tokens=2000,
        reasoning_tokens=100,
    )
    assert result.total == Decimal("0.0624")
    assert {line.component: line.price for line in result.lines} == {
        "input_tokens": Decimal("1.50"),
        "cache_read_tokens": Decimal("0.15"),
        "image_output_tokens": Decimal(30),
        "reasoning_tokens": Decimal("7.50"),
    }
    assert quote(model, output_tokens=2000).total is None
    assert quote(model, images=1).total is None
    gpt = models["openai/gpt-image-2"]
    assert quote(gpt, input_tokens=1000, image_output_tokens=2000).total == Decimal(
        "0.065"
    )
    assert quote(gpt, reasoning_tokens=1).total is None
    seed = models["bytedance/seedream-5"]
    assert quote(seed, images=1, requests=3).total == Decimal("0.27")
    assert quote(seed, image_output_tokens=128).total is None


def test_media_deprecation_provides_both_exact_successors() -> None:
    feed = next(f for f in DEFAULT_SOURCES.providers if f.provider == PROVIDER)
    assert feed.notices
    notice = feed.notices(ORCHESTRATOR.encode(), parse(PROVIDER, ORCHESTRATOR))[
        "openai/gpt-image-2"
    ]
    assert notice and notice.retirement == date(2027, 2, 10)
    assert notice.replacements == [
        "openai/gpt-image-2.6-sunburst",
        "openai/gpt-image-2.6-flare",
    ]


def test_orchestrator_video_requires_supported_duration_and_resolution() -> None:
    video = next(m for m in parse(PROVIDER, ORCHESTRATOR) if m.model_type == "video")
    assert video.upstream_id == "bytedance/seedance-2-6"
    assert quote(video, video_seconds=4, resolution="720p").total == Decimal("1.0112")
    assert quote(video, video_seconds=4, resolution="1080p").total == Decimal("2.488")
    assert quote(video, video_seconds=30, resolution="1080p").total == Decimal("18.66")
    assert quote(video, video_seconds=5, resolution="720p").total is None
    assert quote(video, video_seconds=4, resolution="4k").total is None
    assert quote(video, video_seconds=4).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Reasoning (\\$/1M)", "Reasoning (\\$/1K)"),
        ("1.50 | 30.00", "1.50 | —"),
        ("Image, `2k`", "Image, `1k`"),
        ("0.09 per image", "0.09 per token"),
        ("1080p", "720p"),
        ("1080p", "4k"),
        ("per second", "per minute"),
        ("google/nano-banana-3", "openai/gpt-image-2"),
        ("bytedance/seedream", "openai/seedream"),
        ("orchestrator/video-generation", "orchestrator/image-generation"),
        ("## Video Models", "## Pricing by time"),
        ("Model | Output | Price", "Model | Tokens | Price"),
        ("0.622 per second", "0.622 per token"),
        (
            "## Video Models\n\n| Model | Output",
            "## Video Models\n\n| Model | Duration",
        ),
    ],
)
def test_media_column_and_unit_changes_require_review(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse(PROVIDER, ORCHESTRATOR.replace(old, new, 1))
