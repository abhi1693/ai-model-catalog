from collections.abc import Mapping, Sequence
from decimal import Decimal

import pytest

from catalog.schemas.catalog import Offering
from catalog.sources.registry import DEFAULT_SOURCES
from tests.documents import CLAUDE, DEEPSEEK, GROQ, OPENAI, TOGETHER, promotion
from tests.test_estimates import quote


def parse(provider: str, text: str) -> list[Offering]:
    docs = {f.provider: f for f in DEFAULT_SOURCES.providers}
    assert provider in docs
    return docs[provider].parse(text.encode())


def test_openai_full_request_threshold_includes_hits_and_resets_tier_cache() -> None:
    (row,) = parse("openai", OPENAI)
    assert quote(row, input_tokens=271000, cache_read_tokens=1000).total == Decimal(
        "0.271"
    )
    assert quote(
        row, input_tokens=271001, cache_read_tokens=1000, output_tokens=2000
    ).total == Decimal("0.557202")
    assert quote(row, input_tokens=273000, batch=True).total == Decimal("0.273")
    assert (
        quote(
            row, input_tokens=273000, cache_write_tokens=1, cache_ttl="12h", batch=True
        ).total
        is None
    )
    assert quote(row, cache_write_tokens=1000, cache_ttl="30m").total == Decimal(
        "0.00125"
    )
    with pytest.raises(ValueError):
        parse("openai", OPENAI.replace("272,000", "unspecified"))


def test_deepseek_schedule_comes_from_the_document() -> None:
    (row,) = parse("deepseek", DEEPSEEK)
    assert row.upstream_id == "sample-flash" and row.context == 1000000
    for instant, amount in [
        ("2027-01-04T01:00Z", "0.0011"),
        ("2027-01-04T04:00Z", "0.00055"),
        ("2027-01-01T06:00Z", "0.00055"),
    ]:
        assert quote(
            row, at=instant, input_tokens=1000, cache_read_tokens=1000
        ).total == Decimal(amount)
    with pytest.raises(ValueError):
        parse("deepseek", DEEPSEEK.replace("Monday", "Tuesday"))


def test_claude_reviewed_ids_and_stacking_exclude_tools() -> None:
    (row,) = parse("anthropic", CLAUDE)
    assert row.upstream_id == "claude-haiku-5-5"
    assert quote(
        row,
        cache_write_tokens=100000,
        cache_ttl="1h",
        region="us",
        batch=True,
        searches=2,
    ).total == Decimal("0.13")
    assert quote(row, cache_write_tokens=100001, cache_ttl="1h").total == Decimal(
        "0.400004"
    )


def test_claude_documented_aliases_share_rates_but_keep_their_exact_ids() -> None:
    table = CLAUDE.replace(
        "| Claude Hypothetical 9",
        """| Claude Haiku 4.5 | $1 | $1.25 | $2 | $0.10 | $5 |
| Claude Opus 4.5 | $6 | $7.50 | $12 | $0.60 | $30 |
| Claude Sonnet 4.5 (retired) | $3 | $3.75 | $6 | $0.30 | $15 |
| Claude Hypothetical 9""",
    )
    rows = {row.upstream_id: row for row in parse("anthropic", table)}
    assert set(rows) == {
        "claude-haiku-5-5",
        "claude-haiku-4-5",
        "claude-haiku-4-5-20251001",
        "claude-opus-4-5",
        "claude-opus-4-5-20251101",
    }
    for alias, pinned, amount in (
        ("claude-haiku-4-5", "claude-haiku-4-5-20251001", "0.001"),
        ("claude-opus-4-5", "claude-opus-4-5-20251101", "0.006"),
    ):
        row = rows[alias]
        assert row.tariff == rows[pinned].tariff
        assert row.tariff is not rows[pinned].tariff
        assert quote(row, input_tokens=1000).total == Decimal(amount)
        assert quote(
            row, cache_write_tokens=1000, cache_ttl="1h", batch=True
        ).total == Decimal(amount)
        assert quote(row, input_tokens=1000, region="us").total is None


def test_provider_tables_use_api_identifiers_and_explicit_units() -> None:
    (model,) = parse("together", TOGETHER)
    assert model.upstream_id == "lab/Case-Sensitive" and model.context == 32768
    assert model.prices is not None
    assert model.prices.cache_read is None
    text, sound = parse("groq", GROQ)
    assert text.upstream_id == "lab/t" and text.output_limit == 4096
    assert quote(sound, audio_input_seconds=20).total == Decimal("0.002")


def test_gemini_cache_write_start_and_shared_search_free_quota() -> None:
    from tests.documents import GEMINI

    (row,) = parse("gemini", GEMINI)
    assert quote(
        row, at="2027-01-11T23:59Z", cache_write_tokens=5000, service_tier="flex"
    ).total == Decimal("0.01")
    assert quote(
        row, at="2027-01-12T00:00Z", cache_write_tokens=5000, service_tier="flex"
    ).total == Decimal("0.0125")
    assert quote(row, searches=5, searches_used=4998).total == Decimal("0.042")
    assert quote(row, searches=5).total is None
    assert quote(row, explicit_cache=True, cache_read_tokens=1).total is None


def test_gemini_published_dates_and_storage_are_distinct_from_context() -> None:
    from tests.documents import gemini_table

    header = "## Gemini Sample\n\n*[`gemini-check`](/docs/models/gemini-check)*\n\n"
    change = " through June 30, 2027. "
    start = " starting July 1, 2027."
    hour = " / 1,000,000 tokens per hour (storage price)"
    table = gemini_table(
        "Standard",
        "$2" + change + "$3" + start,
        "$5" + change + "$6" + start,
        "$0.2" + change + "$0.3" + start + " $1" + hour + change + "$2" + hour + start,
    )
    (row,) = parse("gemini", header + table)
    for at, total in [("2027-06-30T23:59Z", "0.0082"), ("2027-07-01T00:00Z", "0.0113")]:
        assert quote(
            row,
            at=at,
            input_tokens=1000,
            reasoning_tokens=1000,
            cache_read_tokens=1000,
            storage_token_hours=1000,
        ).total == Decimal(total)
    table = gemini_table(
        "Standard",
        "$2, prompts <= 200k tokens $4, prompts > 200k tokens",
        "$10, prompts <= 200k tokens $15, prompts > 200k",
        "$0.20, prompts <= 200k tokens $0.40, prompts > 200k $1" + hour,
    )
    (row,) = parse("gemini", header + table)
    assert quote(
        row, input_tokens=200000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.8154")


def test_gemini_escaped_markdown_line_breaks_in_price_cells() -> None:
    from tests.documents import gemini_table

    header = "## Gemini Sample\n\n*[`gemini-check`](/docs/models/gemini-check)*\n\n"
    prices = r"$1 through January 31, 2027. \\ $2 starting February 1, 2027."
    (row,) = parse("gemini", header + gemini_table("Standard", prices, prices, prices))
    assert quote(row, input_tokens=10000, at="2027-02-01T01:00Z").total == Decimal(
        "0.02"
    )


def test_openai_grouped_modalities_keep_units_and_cache_protocol() -> None:
    from tests.documents import OPENAI_MEDIA

    rows = {m.upstream_id: m for m in parse("openai", OPENAI_MEDIA)}
    image = rows["gpt-image-2"]
    assert image.prices is None and image.outputs == ["image"]
    assert quote(
        image, image_input_tokens=1000, input_tokens=1000, image_output_tokens=500
    ).total == Decimal("0.028")
    assert quote(image, image_cached_tokens=1000).total is None
    assert quote(
        image,
        image_cached_tokens=1000,
        cache_read_tokens=1000,
        protocol="responses",
        batch=True,
    ).total == Decimal("0.0015")
    assert quote(
        rows["live-test"],
        session_seconds=20,
        video_session_seconds=10,
        standby_seconds=5,
    ).total == Decimal("0.03")
    assert quote(rows["live-test"], standby_seconds=30).total == Decimal("0.01")
    assert quote(
        rows["audio-test"],
        audio_cached_tokens=100,
        audio_input_tokens=100,
        output_tokens=200,
    ).total == Decimal("0.0021")
    assert quote(
        rows["speech-a"], audio_input_tokens=1000, output_tokens=1000
    ).total == Decimal("0.016")
    assert "speech-b" not in rows
    assert quote(rows["tts-test"], input_characters=10000).total == Decimal("0.15")
    assert quote(rows["embed-test"], input_tokens=10000).total == Decimal("0.0002")


def test_gemini_grounding_periods_and_quotas_are_independent() -> None:
    from tests.documents import gemini_table

    def table(search: str, maps: str) -> Offering:
        header = "## Gemini Sample\n\n*[`gemini-check`](/docs/models/gemini-check)*\n\n"
        text = header + gemini_table("Standard", "$1", "$2", "$0.10", search, maps)
        (model,) = parse("gemini", text)
        return model

    monthly = table(
        "5,000 free search queries per month (shared across all Gemini 3 and newer models), then $14 per 1,000 search queries",
        "5,000 requests per month (free, shared across all Gemini 3 and newer models), then $14 / 1,000 search queries.",
    )
    assert quote(monthly, searches=2, searches_used=4998, maps_searches=2).total is None
    assert quote(
        monthly,
        searches=2,
        searches_used=4998,
        maps_searches=2,
        maps_searches_used=4999,
    ).total == Decimal("0.014")
    daily = table(
        "1,500 RPD (free, limit shared with Flash RPD), then $35 / 1,000 grounded prompts",
        "1,500 RPD (free), then $25 / 1,000 grounded prompts",
    )
    assert quote(daily, searches=1, searches_used=10000).total is None
    assert quote(
        daily,
        grounded_prompts=2,
        grounded_prompts_used=1499,
        maps_grounded_prompts=3,
        maps_grounded_prompts_used=1498,
    ).total == Decimal("0.06")


def test_openai_pacific_midnight_promotion_and_standard_background() -> None:
    text = promotion("gpt-6.2-sol")
    (row,) = parse("openai", text)
    assert quote(
        row, at="2027-03-01T07:59Z", service_tier="ultrafast", input_tokens=300000
    ).total == Decimal("1.80")
    assert quote(
        row, at="2027-03-01T08:00Z", service_tier="ultrafast", input_tokens=300000
    ).total == Decimal("3.60")
    assert quote(row, input_tokens=10000, completion_window="2h").total == Decimal(
        "0.007"
    )
    assert quote(row, input_tokens=10000, completion_window="8h").total == Decimal(
        "0.006"
    )
    options: Sequence[Mapping[str, object]] = [
        {"batch": True},
        {"service_tier": "ultrafast"},
        {"streaming": True},
    ]
    for extra in options:
        assert (
            quote(row, input_tokens=10000, completion_window="2h", **extra).total
            is None
        )


def test_gemini_per_modality_prices_only_when_the_table_names_them() -> None:
    from tests.documents import gemini_table

    header = "## Gemini Sample\n\n*[`gemini-check`](/docs/models/gemini-check)*\n\n"
    media = " (text / image / video) "
    (row,) = parse(
        "gemini",
        header
        + gemini_table(
            "Standard",
            "$1" + media + "$2 (audio)",
            "$5",
            "$0.1" + media + "$0.2 (audio)",
        )
        + gemini_table(
            "Batch",
            "$0.5" + media + "$1 (audio)",
            "$2.5",
            "$0.05" + media + "$0.1 (audio)",
        ),
    )
    assert quote(
        row, video_input_tokens=1000, image_input_tokens=1000, audio_input_tokens=1000
    ).total == Decimal("0.004")
    assert quote(
        row,
        batch=True,
        video_input_tokens=1000,
        image_cached_tokens=1000,
        audio_input_tokens=1000,
    ).total == Decimal("0.00155")
    (simple,) = parse("gemini", header + gemini_table("Standard", "$1", "$5", "$0.1"))
    assert quote(simple, video_input_tokens=1000).total is None


def test_background_windows_reject_malformed_discounts_and_duration() -> None:
    from catalog.sources.documents.openai import windows

    text = promotion("gpt-6.2-sol")
    for malformed in [
        text.replace("30%", "1000%"),
        text.replace("30%", "0" * 10000 + "30%"),
        text.replace("2‑hour", "1000‑hour"),
    ]:
        (remaining,) = windows(malformed)
        assert remaining.when["completion_window"] == {"equals": "8h"}


def test_claude_fast_mode_requires_consistent_multipliers_and_contiguous_rows() -> None:
    # Use a model available in fast mode on the first-party Claude API.
    table = CLAUDE.replace("Claude Haiku 5.5", "Claude Opus 5.5")
    fast = """
## Fast mode pricing
| Model | Input | Output |
| --- | --- | --- |
| Claude Opus 5.5 | $2 | $10 |
"""
    (row,) = parse("anthropic", table + fast)
    assert quote(
        row, service_tier="fast", input_tokens=1000, output_tokens=1000
    ).total == Decimal("0.012")
    for text, reason in [
        (table + fast.replace("$10", "$11"), "Asymmetric fast rates"),
        (CLAUDE.replace("over 100,000", "over 200,000"), "Non-contiguous Claude tiers"),
        (CLAUDE + CLAUDE, "Duplicate Claude base rates"),
        (
            CLAUDE.split("| Claude Haiku 5.5 (for prompts over")[0],
            "Missing Claude long-context rates",
        ),
    ]:
        with pytest.raises(ValueError, match=reason):
            parse("anthropic", text)


def test_google_cloud_fast_mode_does_not_apply_to_the_claude_api() -> None:
    table = CLAUDE.replace(
        "| Claude Hypothetical 9",
        """| Claude Opus 5.5 | $4 | $5 | $8 | $0.20 | $20 |
| Claude Opus 5.6 | $4 | $5 | $8 | $0.20 | $20 |
| Claude Hypothetical 9""",
    )
    fast = """
### Fast mode pricing
| Model | Input | Output |
| --- | --- | --- |
| Claude Opus 5.6 | $8 | $40 |
| Claude Opus 5.5 | $8 | $40 |
"""
    _, direct, cloud = parse("anthropic", table + fast)
    assert quote(cloud, input_tokens=1000, service_tier="fast").total is None
    assert quote(cloud, input_tokens=1000, batch=True).total == Decimal("0.002")
    assert quote(
        direct, input_tokens=1000, service_tier="fast", region="us"
    ).total == Decimal("0.0088")
    assert (
        quote(direct, input_tokens=1000, service_tier="fast", batch=True).total is None
    )


def test_ignore_unrelated_tables_but_reject_ambiguous_prices() -> None:
    unpriced = "| Column | Value |\n| --- | --- |\n| Notes | n/a |\n\n"
    for source, text in [
        ("deepseek", DEEPSEEK),
        ("groq", GROQ),
        ("together", TOGETHER),
    ]:
        assert parse(source, unpriced + text) == parse(source, text)
    vision = TOGETHER.replace("Chat models", "Vision models")
    (combined,) = parse("together", TOGETHER + vision)
    assert combined.prices is not None
    assert combined.inputs == ["text", "image"] and combined.prices.input == Decimal(
        "1.50"
    )
    with pytest.raises(ValueError, match="Ambiguous Together charge"):
        parse("together", TOGETHER + vision.replace("1.50", "1.51"))
    with pytest.raises(ValueError, match="Expected an exact USD price"):
        parse("together", TOGETHER.replace("$1.50", "€1.50"))
    with pytest.raises(ValueError, match="Invalid peak interval"):
        parse("deepseek", DEEPSEEK.replace("01:00 - 04:00", "04:00 - 01:00"))
    with pytest.raises(ValueError, match="Invalid DeepSeek ID"):
        parse("deepseek", DEEPSEEK.replace("sample-flash", "Sample Flash"))


def test_gemini_requires_matching_paid_dates_and_a_base_before_other_tiers() -> None:
    from tests.documents import dated, gemini_table

    heading = "## Gemini Sample\n\n*[`gemini-check`](/docs/models/gemini-check)*\n\n"
    unified = " (text / image / video / audio)"
    standard = gemini_table("Standard", "$1" + unified, "$5", "$0.2" + unified)
    flex = gemini_table("Flex", "$2", "$10", "$0.3")
    (row,) = parse(
        "gemini", heading + standard.replace("in USD", "in EUR") + flex + standard
    )
    assert quote(row, audio_input_tokens=1000).total == Decimal("0.001")
    assert quote(row, service_tier="flex", input_tokens=1000).total is None
    for cell, reason in [
        (dated(1).replace("February 1,", "February 2,"), "Non-contiguous Gemini dates"),
        (dated(1), "Incompatible Gemini pricing intervals"),
    ]:
        with pytest.raises(ValueError, match=reason):
            parse("gemini", heading + gemini_table("Standard", cell, "$5", "$0.2"))


def test_openai_rejects_unrecognized_promotions_and_malformed_models() -> None:
    text = promotion("gpt-6.2-sol")
    with pytest.raises(ValueError, match="Unknown Ultrafast promotion"):
        parse("openai", text.replace("ends February", "through February"))
    with pytest.raises(ValueError, match="Non-contiguous Ultrafast promotion"):
        parse("openai", text.replace("Starting March 1", "Starting March 2"))
    with pytest.raises(ValueError, match="Unexpected OpenAI model"):
        parse("openai", OPENAI.replace("example-a", "Invalid ID"))
    base, batch = OPENAI.split("### Batch pricing data")
    (row,) = parse("openai", base + batch.replace("example-a", "batch-only"))
    assert row.upstream_id == "example-a"
    assert quote(row, input_tokens=1000, batch=True).total is None


def test_openai_media_rejects_unpaired_tiers_and_unknown_session_units() -> None:
    from tests.documents import OPENAI_MEDIA

    rows = parse("openai", OPENAI_MEDIA.replace("$0.07 / minute", "-"))
    live = next(row for row in rows if row.upstream_id == "live-test")
    assert quote(live, session_seconds=60).total == Decimal("0.05")
    assert quote(live, video_session_seconds=60).total is None
    for text, reason in [
        (
            OPENAI_MEDIA.replace("$0.07 / minute", "$0.07 / hour"),
            "Unknown session duration unit",
        ),
        (
            OPENAI_MEDIA.replace(
                "| gpt-image-2 | Image | $4", "| no-base | Image | $4"
            ),
            "Missing matching standard modality price",
        ),
        (
            OPENAI_MEDIA.replace("\nBatch\n", "\nPriority\n"),
            "Unknown grouped pricing tier",
        ),
        (
            OPENAI_MEDIA.replace("live-test", "Invalid ID"),
            "Invalid or overlapping multimodal ID",
        ),
    ]:
        with pytest.raises(ValueError, match=reason):
            parse("openai", text)


SPECIALIZED = """
Specialized models

Prices per 1M tokens.

Standard

### Grouped Pricing Table data
| Category | Model | Input | Output | Cached input | 30m write | 12h write |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="special"></a>Configurations | example-special (short context) | $2 | $10 | $0.20 | $2.50 | $5 |
| Configurations | example-special (long context) | $4 | $15 | $0.40 | $5 | $10 |
| Configurations | example-basic (short context) | $3 | $7 | - | - | - |
| Configurations | example-basic (long context) | - | - | - | - | - |
| Codex | example-code | $1.75 | $14 | $0.175 | - | - |
| Search | example-search | $1.25 | $10 | - | - | - |
| Embedding | example-embed | $0.1 | - | - | - | - |
| Moderation | example-moderation | Free | - | - | - | - |

Fast

### Grouped Pricing Table data
| Category | Model | Input | Output | Cached input |
| --- | --- | --- | --- | --- |
| Configurations | example-special (short context) | $4 | $20 | $0.40 |
| Configurations | example-special (long context) | $8 | $30 | $0.80 |
| Codex | example-code | $3.50 | $28 | $0.35 |
"""


def test_specialized_openai_tables_use_exact_ids_and_replace_the_entire_cache_tier() -> (
    None
):
    models = {m.upstream_id: m for m in parse("openai", OPENAI + SPECIALIZED)}
    assert set(models) == {
        "example-a",
        "example-special",
        "example-basic",
        "example-code",
        "example-search",
        "example-embed",
        "example-moderation",
    }
    special = models["example-special"]
    assert quote(
        special, input_tokens=271000, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("0.5522")
    assert quote(
        special, input_tokens=271001, cache_read_tokens=1000, output_tokens=1000
    ).total == Decimal("1.099404")
    assert quote(special, cache_write_tokens=1000, cache_ttl="12h").total == Decimal(
        "0.005"
    )
    for speed in ("fast", "priority"):
        assert quote(
            special,
            service_tier=speed,
            input_tokens=271001,
            cache_read_tokens=1000,
            output_tokens=1000,
        ).total == Decimal("2.198808")
        assert (
            quote(
                special, service_tier=speed, cache_write_tokens=1000, cache_ttl="12h"
            ).total
            is None
        )
        assert quote(
            models["example-code"],
            service_tier=speed,
            input_tokens=1000,
            output_tokens=1000,
        ).total == Decimal("0.0315")
    assert quote(models["example-basic"], input_tokens=300000).total == Decimal("0.9")
    assert quote(
        models["example-search"], input_tokens=1000, output_tokens=1000
    ).total == Decimal("0.01125")
    assert (
        quote(models["example-search"], input_tokens=1000, service_tier="fast").total
        is None
    )
    assert quote(models["example-embed"], input_tokens=1000).total == Decimal("0.0001")
    free = models["example-moderation"]
    assert free.model_type == "moderation"
    assert quote(free, input_tokens=1000).total == Decimal(0)
    assert quote(free, output_tokens=1000).total is None
    assert quote(free, cache_read_tokens=1000).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("example-special (long context)", "unpaired (long context)"),
        ("example-basic (long context)", "example-basic (short context)"),
        ("example-code | $3.50", "fast-only | $3.50"),
        ("example-search", "example-a"),
        ("example-search", "Example Name"),
        ("$4 | $15 | $0.40", "$4 | - | $0.40"),
        (
            "example-basic (long context) | - | - | -",
            "example-basic (long context) | - | - | $0.12",
        ),
        ("Fast\n", "Experimental\n"),
        ("$1.25 | $10 | - | - | -", "$1.25 | $10 | - | -"),
        ("example-moderation | Free", "example-moderation | unknown"),
        ("example-moderation | Free", "example-embed | Free"),
        ("example-embed | $0.1 | -", "example-embed | $0.1 | $1"),
        ("| Category | Model |", "| Model | Category |"),
        ("| Category | Model |", "| Category |\n\n| Category | Model |"),
        ("Prices per 1M tokens.", "Prices per 1K tokens."),
    ],
)
def test_reject_ambiguous_specialized_openai_rows(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse("openai", OPENAI + SPECIALIZED.replace(old, new, 1))


def test_openai_categories_can_reorder_context_bands_without_repricing_other_models() -> (
    None
):
    lines = SPECIALIZED.splitlines()
    lines.append(
        lines.pop(
            next(
                i
                for i, line in enumerate(lines)
                if "example-special (short context) | $4" in line
            )
        )
    )
    model = next(
        row
        for row in parse("openai", OPENAI + "\n".join(lines))
        if row.upstream_id == "example-special"
    )
    assert quote(model, input_tokens=1000, service_tier="fast").total == Decimal(
        "0.004"
    )
    assert quote(model, input_tokens=1000, service_tier="priority").total == Decimal(
        "0.004"
    )
    assert quote(model, input_tokens=1000, region="regional").total is None
