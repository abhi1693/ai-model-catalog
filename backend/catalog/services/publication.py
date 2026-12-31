"""One consistent catalog revision, including a conditional index and provider files."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from threading import RLock
from time import monotonic
from urllib.parse import quote

from pydantic import TypeAdapter

from ..console import elapsed_ms, log
from ..schemas.base import Record
from ..schemas.catalog import Catalog, ProviderInfo
from ..schemas.pricing import Correction
from ..schemas.publication import Entry, Manifest, Shard
from .corrections import corrected
from .discovery import BrowseIndex, model_types, select, values, visible
from .schedule import schedule

CATALOG = TypeAdapter(Catalog)


@dataclass(frozen=True)
class Document:
    body: bytes
    digest: str

    @classmethod
    def encode(cls, value: Record) -> "Document":
        body = value.model_dump_json(exclude_none=True).encode()
        return cls(body, sha256(body).hexdigest())


class Publication:
    def __init__(self, raw: Catalog, rules: list[Correction], now: datetime) -> None:
        self.raw = raw
        self.rules = rules
        self.started = now
        models, self.until = schedule(corrected(raw.models, rules, now.date()), now)
        today = now.astimezone(UTC).date()
        removed = {
            identity: (
                info.model_copy(update={"status": "retired"})
                if info.retirement and info.retirement <= today
                else info
            )
            for identity, info in raw.removed_notices.items()
        }
        self.catalog = raw.model_copy(
            update={"models": models, "removed_notices": removed}
        )
        self.plans = sorted(
            {m.provider for m in self.catalog.models if m.access == "oauth_plan"}
        )
        self._lock = RLock()
        self._export_lock = asyncio.Lock()
        self._export: bytes | None = None
        self._views: dict[frozenset[str], BrowseIndex] = {}
        self._shards: dict[str, tuple[Entry, Document]] = {}
        self._manifests: dict[frozenset[str], Document] = {}

    def scope(self, include: list[str] | None) -> frozenset[str]:
        # Only actual subscription IDs form cache keys, never arbitrary user input.
        return frozenset(values(include).intersection(self.plans))

    def view(self, include: list[str] | None = None) -> BrowseIndex:
        scope = self.scope(include)
        with self._lock:
            if scope not in self._views:
                self._views[scope] = BrowseIndex(
                    visible(self.catalog, list(scope)), self.plans
                )
            return self._views[scope]

    def compare(self, ids: list[str]) -> Catalog:
        pairs = [key.partition("/") for key in ids]
        view = self.view([provider for provider, _, _ in pairs])
        return select(
            view.catalog,
            [view.exact(provider, key) for provider, _, key in pairs],
        )

    def selected(self, include: list[str] | None, types: list[str] | None) -> Catalog:
        catalog = self.view(include).catalog
        return visible(catalog, include, types) if types else catalog

    async def export(self, include: list[str] | None, types: list[str] | None) -> bytes:
        # Keep at most one full payload per revision. A user-selected scope or
        # combination of types must never replace the default public snapshot.
        started = monotonic()
        if types or self.scope(include):
            mode = "filtered"
            body = await asyncio.to_thread(
                CATALOG.dump_json, self.selected(include, types)
            )
        else:
            async with self._export_lock:
                mode = "reuse"
                if self._export is None:
                    mode = "build"
                    self._export = await asyncio.to_thread(
                        CATALOG.dump_json, self.view().catalog
                    )
                body = self._export
        log(
            "catalog.export",
            level=logging.DEBUG,
            mode=mode,
            bytes=len(body),
            duration_ms=elapsed_ms(started),
        )
        return body

    def shard(self, provider: str) -> tuple[Entry, Document]:
        with self._lock:
            if provider not in self._shards:
                rows = self.view([provider]).groups.get(provider)
                if not rows:
                    raise KeyError(provider)
                info = self.catalog.provider_info.get(provider) or ProviderInfo(
                    id=provider,
                    name=rows[0].provider_name,
                    icon_key=rows[0].provider_icon_key,
                )
                # Source check times belong to the manifest. Polling alone must not
                # invalidate the content hash of unchanged offerings.
                payload = Document.encode(
                    Shard(
                        provider=info, models=sorted(rows, key=lambda m: m.upstream_id)
                    )
                )
                entry = Entry(
                    **info.model_dump(),
                    model_count=len(rows),
                    types=model_types(rows),
                    path="/v1/shards/" + quote(provider, safe="") + ".json",
                    bytes=len(payload.body),
                    sha256=payload.digest,
                )
                self._shards[provider] = entry, payload
            return self._shards[provider]

    def manifest(self, include: list[str] | None) -> Document:
        scope = self.scope(include)
        with self._lock:
            if scope not in self._manifests:
                entries = {
                    key: self.shard(key)[0] for key in sorted(self.view(include).groups)
                }
                self._manifests[scope] = Document.encode(
                    Manifest(sources=self.catalog.sources, providers=entries)
                )
            return self._manifests[scope]
