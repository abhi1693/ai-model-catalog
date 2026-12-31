from decimal import Decimal

import pytest

from catalog.sources.registry import DEFAULT_SOURCES
from tests.documents import CLAUDE, DEEPSEEK, GROQ, OPENAI, TOGETHER, promotion
from tests.test_estimates import quote


def parse(provider, text):
    docs = {f.provider: f for f in DEFAULT_SOURCES.providers}
    assert provider in docs
    return docs[provider].parse(text.encode())


def test_openai_full_request_threshold_includes_hits_and_resets_tier_cache():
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


def test_deepseek_schedule_comes_from_the_document():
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


def test_claude_reviewed_ids_and_stacking_exclude_tools():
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


def test_provider_tables_use_api_identifiers_and_explicit_units():
    (model,) = parse("together", TOGETHER)
    assert model.upstream_id == "lab/Case-Sensitive" and model.context == 32768
    assert model.prices.cache_read is None
    text, sound = parse("groq", GROQ)
    assert text.upstream_id == "lab/t" and text.output_limit == 4096
    assert quote(sound, audio_input_seconds=20).total == Decimal("0.002")


def test_gemini_cache_write_start_and_shared_search_free_quota():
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


def test_gemini_published_dates_and_storage_are_distinct_from_context():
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


def test_gemini_escaped_markdown_line_breaks_in_price_cells():
    from tests.documents import gemini_table

    header = "## Gemini Sample\n\n*[`gemini-check`](/docs/models/gemini-check)*\n\n"
    prices = r"$1 through January 31, 2027. \\ $2 starting February 1, 2027."
    (row,) = parse("gemini", header + gemini_table("Standard", prices, prices, prices))
    assert quote(row, input_tokens=10000, at="2027-02-01T01:00Z").total == Decimal(
        "0.02"
    )


def test_openai_grouped_modalities_keep_units_and_cache_protocol():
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


def test_gemini_grounding_periods_and_quotas_are_independent():
    from tests.documents import gemini_table

    def table(search, maps):
        header = "## Gemini Sample\n\n*[`gemini-check`](/docs/models/gemini-check)*\n\n"
        text = header + gemini_table("Standard", "$1", "$2", "$0.10", search)
        (model,) = parse(
            "gemini",
            text.replace(
                "</table>",
                f"<tr><th>Grounding with Google Maps</th><td>Free</td><td>{maps}</td></tr></table>",
            ),
        )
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


def test_openai_promotion_uses_pacific_midnight_and_background_is_standard_only():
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
    for extra in [{"batch": True}, {"service_tier": "ultrafast"}, {"streaming": True}]:
        assert (
            quote(row, input_tokens=10000, completion_window="2h", **extra).total
            is None
        )


def test_gemini_per_modality_prices_only_when_the_table_names_them():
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
