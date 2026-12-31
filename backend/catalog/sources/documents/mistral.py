"""Mistral publishes exact API IDs and a dated withdrawal table in one index."""

from datetime import UTC, date, datetime

from ...schemas.catalog import Offering
from ...schemas.snapshots import Notice
from ..feeds import ProviderFeed
from ..listings import listing
from ..notices.identifiers import ID
from .tables import tables

URL = "https://docs.mistral.ai/models.md"
SECTIONS = {
    "Generalist models": "chat",
    "OCR models": "extraction",
    "Embedding models": "embedding",
    "Moderation and safety models": "moderation",
    "Audio models": "audio",
}
HEADER = ["Model", "Version", "API", "Deprecation", "Retirement", "Alternative"]


def retirements(text: str) -> dict[str, Notice]:
    results: dict[str, Notice] = {}
    for heading, header, rows in tables(text):
        if heading != "Deprecated & retired models" or header != HEADER:
            continue
        for _, _, api, _, end, _ in rows:
            for key in ID.findall(api):
                if key in results:
                    raise ValueError("Duplicate Mistral retirement")
                results[key] = Notice(retirement=date.fromisoformat(end))
    if not results:
        raise ValueError("Missing Mistral retirement table")
    return results


def hosted(key: str, kind: str) -> Offering:
    if key.startswith("voxtral-mini-tts-"):
        kind = "speech"
    elif key.startswith(
        ("voxtral-mini-transcribe-", "voxtral-small-transcribe-")
    ) or key in {
        "voxtral-mini-2602",
        "voxtral-mini-latest",
        "voxtral-mini-realtime-latest",
    }:
        kind = "transcription"
    inputs, outputs = {
        "speech": (["text"], ["audio"]),
        "transcription": (["audio"], ["text"]),
        "embedding": (["text"], ["embedding"]),
        "chat": (["text"], ["text"]),
    }.get(kind, ([], []))
    return listing(
        "mistral", "Mistral", URL, key, [], kind=kind, inputs=inputs, outputs=outputs
    )


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    ending = retirements(text)
    items: list[Offering] = []
    kind = None
    for line in text.splitlines():
        if line.startswith("## "):
            kind = SECTIONS.get(line[3:])
        if not kind or not line.startswith("- ["):
            continue
        # Only IDs in the index metadata identify hosted models. Links, titles,
        # examples in descriptions and downloadable weights do not.
        meta = line.partition(".md) (")[2].partition("):")[0]
        for key in ID.findall(meta):
            if key in ending:
                raise ValueError("Conflicting Mistral lifecycle entries")
            items.append(hosted(key, kind))
    if not items:
        raise ValueError("Missing Mistral API models")
    today = datetime.now(UTC).date()
    for key, notice in ending.items():
        if notice.retirement and notice.retirement > today:
            model = hosted(key, "chat")
            model.status = "deprecated"
            items.append(model)
    return items


def notices(body: bytes, models: list[Offering]) -> dict[str, Notice | None]:
    # An explicit new active entry can supersede a prior shutdown.
    return {**{m.upstream_id: None for m in models}, **retirements(body.decode())}


feed = ProviderFeed(
    "mistral", "Mistral models", URL, parse, inventory_only=True, notices=notices
)
