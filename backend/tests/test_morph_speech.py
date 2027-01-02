"""Use Morph's reconciled speech prices only on matching transcription IDs."""

from dataclasses import replace
from decimal import Decimal

import httpx
import pytest

from catalog.schemas.catalog import Catalog, Source
from catalog.schemas.estimates import Workload
from catalog.schemas.pricing import Rate
from catalog.services.estimates import estimate
from catalog.sources.listings import listing
from catalog.sources.models_dev.endpoints import CATALOG
from catalog.sources.registry import DEFAULT_SOURCES, source_origin
from catalog.sources.selection import Selection
from tests.rate_fixtures import MORPH, MORPH_SPEECH
from tests.test_sources import read

SPEECH = "https://docs.morphllm.com/models/speech-to-text.md"
API = "https://www.morphllm.com/api/models/json?prices=list"
MODEL = "morph-transcribe"
SCOPE = Selection(providers=frozenset(["morph"]))


async def directory(_client: httpx.AsyncClient, _direct: frozenset[str]) -> Catalog:
    old = Rate(
        modality="audio",
        direction="input",
        unit="second",
        price=Decimal(1),
        quantity=1,
    )
    return Catalog(
        sources=[Source(name="Models.dev", url=CATALOG, checked_at=None, stale=False)],
        models=[
            listing(
                provider, provider.title(), CATALOG, MODEL, [old], kind="transcription"
            )
            for provider in ("morph", "other")
        ],
    )


def load(speech: str, inventory: str = MORPH) -> Catalog:
    registry = replace(
        DEFAULT_SOURCES.selected(SCOPE), directories=(directory,), comparisons=()
    )
    return read(
        registry,
        {
            API: httpx.Response(200, text=inventory),
            SPEECH: httpx.Response(200, text=speech),
        },
    )


def test_speech_sheet_prices_only_exact_models_using_metered_audio_tokens() -> None:
    book = load(MORPH_SPEECH)
    assert source_origin(SPEECH, "morph") == "official"
    rows = {(m.provider, m.upstream_id): m for m in book.models}
    model = rows["morph", MODEL]
    assert model.model_type == "transcription" and model.inputs == ["audio"]
    assert model.source == API and model.price_source == SPEECH
    assert rows["other", MODEL].price_source == CATALOG
    assert ("morph", "morph-transcribe-live") not in rows
    assert model.tariff and len(model.tariff.rates) == 1
    for count, expected in [(1, "0.000004"), (750, "0.003"), (45000, "0.18")]:
        result = estimate(model, Workload(audio_input_tokens=count), book.sources)
        assert result.total == Decimal(expected)
        assert result.lines[0].source == SPEECH
    assert estimate(model, Workload(audio_input_seconds=1), book.sources).total is None
    live = load(MORPH_SPEECH, MORPH.replace(MODEL, MODEL + "-live"))
    directory_only = next(
        m for m in live.models if m.provider == "morph" and m.upstream_id == MODEL
    )
    assert directory_only.price_source == CATALOG
    row = next(m for m in live.models if m.upstream_id == MODEL + "-live")
    assert estimate(
        row, Workload(audio_input_tokens=45000), live.sources
    ).total == Decimal("0.198")


def test_speech_outage_preserves_the_verified_source_and_timestamp() -> None:
    cold = load("not available")
    row = next(
        m for m in cold.models if m.provider == "morph" and m.upstream_id == MODEL
    )
    assert row.price_source == CATALOG
    verified = load(MORPH_SPEECH)
    stale = load(MORPH_SPEECH.replace("$4.00", "$40.00"))
    assert stale.sources[-1].stale
    assert stale.sources[-1].checked_at == verified.sources[-1].checked_at
    saved = next(
        m for m in stale.models if m.provider == "morph" and m.upstream_id == MODEL
    )
    assert saved.price_source == SPEECH
    assert saved.tariff and saved.tariff.rates[0].price == Decimal("4.00")
    assert estimate(saved, Workload(audio_input_tokens=1), stale.sources).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("## Usage and billing", "## Example"),
        ("| `morph-transcribe-live` |", "Example"),
        ("12.5 tokens", "10 tokens"),
        ("rounded up", "rounded down"),
        ("Output tokens are free", "Output tokens are extra"),
        ("Per audio minute", "Per second"),
        ("$0.198", "$0.199"),
        ("$0.0033", "$0.03"),
        ("morph-transcribe-live", "morph-transcribe"),
        ("morph-transcribe-live", "some-model"),
        ("$4.00", "unknown"),
    ],
)
def test_speech_requires_agreeing_billing_units(old: str, new: str) -> None:
    (sheet,) = DEFAULT_SOURCES.selected(SCOPE).supplements
    with pytest.raises(ValueError):
        sheet.parse(MORPH_SPEECH.replace(old, new).encode())
