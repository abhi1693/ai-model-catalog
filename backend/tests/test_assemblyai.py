from decimal import Decimal

import httpx
import pytest

from catalog.services.merge import enrich
from catalog.services.pricing_info import describe_prices
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from tests.rate_fixtures import ASSEMBLYAI
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_sources import read

URL = "https://www.assemblyai.com/docs/getting-started/models"


def test_assemblyai_uses_the_billed_quantity_for_each_speech_endpoint() -> None:
    a, b, stt, universal, agent, live, previous = parse("assemblyai", ASSEMBLYAI)
    assert source_origin(URL, "assemblyai") == "official"
    assert a.price_source == b.price_source == stt.price_source == URL
    assert a.upstream_id == "assemblyai-tts-1" and b.upstream_id == "assemblyai-tts-1-1"
    assert b.model_type == "speech" and b.outputs == ["audio"]
    assert quote(b, input_characters=1234).total == Decimal("0.01851")
    assert quote(b, audio_output_seconds=30).total is None
    assert stt.upstream_id == "assemblyai-stt-3-7"
    assert quote(stt, audio_input_seconds=90).total == Decimal("0.00525")
    assert quote(stt, session_seconds=90).total is None
    assert quote(universal, audio_input_seconds=3600).total == Decimal("0.15")
    assert agent.upstream_id == "assemblyai-stt-3-7-realtime-agent"
    assert live.upstream_id == "assemblyai-stt-3-7-realtime"
    assert previous.upstream_id == "universal-3-6-pro"
    for speech, amount in [(agent, "0.45"), (live, "0.30"), (previous, "0.45")]:
        assert speech.inputs == ["audio"] and speech.outputs == ["text"]
        assert speech.model_type == "transcription"
        assert describe_prices(speech).pricing_status == "complete"
        assert quote(speech, session_seconds=3600).total == Decimal(amount)
        assert quote(speech, audio_input_seconds=3600).total is None
        assert quote(speech, session_seconds=60, audio_input_seconds=60).total is None


def test_streaming_duration_replaces_the_directorys_per_audio_minute_cost() -> None:
    *_, direct = parse("assemblyai", ASSEMBLYAI)
    _, _, batch, *_ = parse("assemblyai", ASSEMBLYAI)
    directory = batch.model_copy(
        update={
            "upstream_id": direct.upstream_id,
            "price_source": "https://models.dev/api.json",
        }
    )
    merged = enrich(direct, directory, pricing_only=True, allow_directory_prices=False)
    assert merged.price_source == URL
    assert merged.tariff and [r.modality for r in merged.tariff.rates] == ["session"]
    assert quote(merged, session_seconds=600).total == Decimal("0.075")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("## Pricing", "## Example"),
        ("Price per Hour (session duration)", "Price per Hour"),
        ("1M input characters", "1000 input characters"),
        ("$0.21/hr", "$0.21/min"),
        ("$0.45/hr", "$-1/hr"),
        ("AssemblyAI-TTS-1.1", "AssemblyAI-TTS-1"),
        ("Universal-2", "Universal-3.5 Pro"),
        ("### Streaming Speech to Text", "### Voice Agents"),
        ("### Dictation", "### Streaming Speech to Text"),
    ],
)
def test_reject_changed_units_and_incomplete_speech_prices(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse("assemblyai", ASSEMBLYAI.replace(old, new, 1))


def test_keep_verified_assemblyai_prices_when_markdown_is_unavailable() -> None:
    registry = SourceRegistry(
        providers=tuple(
            f for f in DEFAULT_SOURCES.providers if f.provider == "assemblyai"
        )
    )
    url = URL + ".md"
    good = read(registry, {url: httpx.Response(200, text=ASSEMBLYAI)})
    assert good.sources[0].url == URL and not good.sources[0].stale
    for error in (
        httpx.Response(503),
        httpx.Response(200, text="<html>Loading</html>"),
    ):
        cached = read(registry, {url: error})
        assert cached.sources[0].stale
        assert cached.sources[0].checked_at == good.sources[0].checked_at
        assert cached.models == good.models
