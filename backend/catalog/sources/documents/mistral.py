"""Mistral publishes exact API IDs and a dated withdrawal table in one index."""

import re
from collections.abc import Iterator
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
MODEL_LINK = r"\[[^]]+\]\((/models/[A-Za-z0-9._-]+\.md)\)"
ENTRY = re.compile(r"^- " + MODEL_LINK + r" \(([^)]*)\):")
HEADER = ["Model", "Version", "API", "Deprecation", "Retirement", "Alternative"]


def retirements(text: str) -> dict[str, Notice]:
    aliases: dict[str, list[str]] = {}
    for key, _, page in inventory(text):
        aliases.setdefault(page, []).append(key)
    results: dict[str, Notice] = {}
    for heading, header, rows in tables(text):
        if heading != "Deprecated & retired models" or header != HEADER:
            continue
        for _, _, api, _, end, alternative in rows:
            link = re.fullmatch(MODEL_LINK, alternative)
            replacements = aliases.get(link[1], []) if link else []
            for key in ID.findall(api):
                if key in results:
                    raise ValueError("Duplicate Mistral retirement")
                results[key] = Notice(
                    retirement=date.fromisoformat(end), replacements=replacements
                )
    if not results:
        raise ValueError("Missing Mistral retirement table")
    return results


def hosted(key: str, kind: str) -> Offering:
    if key == "mistral-crash-dynamics-0-1":
        kind = "simulation"
    elif key.startswith("voxtral-mini-tts-"):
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


def inventory(text: str) -> Iterator[tuple[str, str, str]]:
    kind = None
    for line in text.splitlines():
        if line.startswith("## "):
            kind = SECTIONS.get(line[3:])
        if not kind or not line.startswith("- ["):
            continue
        # Only IDs in the index metadata identify hosted models. Links, titles,
        # examples in descriptions and downloadable weights do not.
        link = ENTRY.match(line)
        if link:
            for key in ID.findall(link[2]):
                yield key, kind, link[1]


def price_keys(body: bytes) -> dict[str, str]:
    return {key: page for key, _, page in inventory(body.decode())}


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    ending = retirements(text)
    items: list[Offering] = []
    for key, kind, _ in inventory(text):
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
    "mistral",
    "Mistral models",
    URL,
    parse,
    inventory_only=True,
    notices=notices,
    price_keys=price_keys,
    revision=4,
)
