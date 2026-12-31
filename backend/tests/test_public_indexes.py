"""Provider indexes and shutdown notices use API IDs, including aliases."""

from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from catalog.schemas.catalog import Catalog
from catalog.services.schedule import schedule
from catalog.sources.listings import listing
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry
from tests.notice_fixtures import GROQ, MISTRAL, TOGETHER
from tests.test_sources import read


async def directory(
    _client: httpx.AsyncClient, _path: Path, direct: frozenset[str]
) -> Catalog:
    assert "mistral" not in direct
    return Catalog(
        sources=[],
        models=[
            listing(
                "mistral",
                "Mistral",
                "https://example.net",
                key,
                [],
                inputs=["text", "image"],
            )
            for key in ("gone", "current", "mistral-ocr-test")
        ],
    )


def test_mistral_index_supplements_the_directory_without_inventing_rates(
    tmp_path: Path,
) -> None:
    feeds = tuple(f for f in DEFAULT_SOURCES.providers if f.provider == "mistral")
    assert len(feeds) == 1
    registry = SourceRegistry(providers=feeds, directories=(directory,))

    def collect(text: str) -> Catalog:
        return read(tmp_path, registry, {feeds[0].url: httpx.Response(200, text=text)})

    data = collect(MISTRAL)
    assert not data.sources[0].stale
    rows = {m.upstream_id: m for m in data.models}
    assert set(rows) == {
        "gone",
        "current",
        "current-latest",
        "mistral-ocr-test",
        "mistral-medium-3-5",
        "older-latest",
        "voxtral-mini-transcribe-3",
        "voxtral-mini-tts-3",
        "voxtral-mini-2602",
        "voxtral-mini-tts-2603",
    }
    assert rows["gone"].retirement == date(2025, 6, 1)
    assert rows["current"].inputs == ["text", "image"]
    assert rows["mistral-ocr-test"].model_type == "extraction"
    old = rows["mistral-medium-3-5"]
    assert old.status == "deprecated" and old.retirement == date(2099, 6, 1)
    assert old.prices is None and old.replacements == ["current", "current-latest"]
    assert not rows["gone"].replacements
    no_target = collect(
        MISTRAL.replace(
            "[Example](/models/current.md) |", "[Example](/models/other.md) |"
        )
    )
    assert not next(
        m for m in no_target.models if m.upstream_id == old.upstream_id
    ).replacements
    assert rows["voxtral-mini-2602"].model_type == "transcription"
    assert rows["voxtral-mini-tts-2603"].model_type == "speech"
    assert rows["voxtral-mini-transcribe-3"].inputs == ["audio"]
    assert rows["voxtral-mini-tts-3"].outputs == ["audio"]
    assert collect(MISTRAL.split("## Deprecated")[0]).sources[0].stale
    assert collect(MISTRAL.replace("2099-06-01", "invalid")).sources[0].stale
    assert collect(MISTRAL.replace("`gone`", "`current`")).sources[0].stale


def test_published_status_changes_at_retirement_even_on_unchanged_snapshot() -> None:
    model = listing(
        "example", "Example", "https://example.net", "old", [], status="deprecated"
    )
    model.retirement = date(2027, 1, 6)
    before, _ = schedule([model], datetime(2027, 1, 5, 23, 59, 59, tzinfo=UTC))
    after, _ = schedule([model], datetime(2027, 1, 6, tzinfo=UTC))
    assert before[0].status == model.status == "deprecated"
    assert after[0].status == "retired"


@pytest.mark.parametrize(
    ("provider", "body", "key", "expected", "next_ids"),
    [
        ("groq", GROQ, "org/old", date(2025, 8, 16), ["org/new", "alt/model"]),
        ("groq", GROQ, "legacy", date(2025, 1, 6), []),
        ("together", TOGETHER, "Lab/Old", date(2025, 9, 15), []),
        ("together", TOGETHER, "Lab/Next", date(2099, 9, 10), ["Lab/Current"]),
    ],
)
def test_shutdown_dates_are_exact_and_only_inference_history_supersedes_the_schedule(
    provider: str, body: str, key: str, expected: date, next_ids: list[str]
) -> None:
    feeds = [f for f in DEFAULT_SOURCES.notices if f.provider == provider]
    assert len(feeds) == 1
    items = feeds[0].parse(body)
    assert items[key].retirement == expected
    assert items[key].replacements == next_ids
    assert key.lower() == key or key.lower() not in items
    with pytest.raises(ValueError):
        feeds[0].parse("## Other material")


def test_mistral_rejects_duplicate_ids_and_missing_inventory() -> None:
    from catalog.sources.documents.mistral import parse

    with pytest.raises(ValueError, match="Duplicate"):
        parse(MISTRAL.replace("`gone`", "`older-latest`").encode())
    with pytest.raises(ValueError, match="Missing Mistral API models"):
        parse(MISTRAL[MISTRAL.index("## Deprecated") :].encode())
    unrelated = "| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    assert parse((unrelated + MISTRAL).encode()) == parse(MISTRAL.encode())


def test_only_supported_notice_tables_and_ids_are_parsed() -> None:
    from catalog.sources.notices import groq, together

    unrelated = "| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    label = "| Marketing name | 09/01/25 | other |\n"
    assert groq.parse(unrelated + GROQ + label) == groq.parse(GROQ)
    assert together.parse(unrelated + TOGETHER) == together.parse(TOGETHER)
