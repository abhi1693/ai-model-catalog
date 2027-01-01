"""Collect the detailed directory when available, falling back to the stable feed."""

from datetime import UTC, datetime
from functools import partial

import httpx
from pydantic import TypeAdapter

from ...schemas.catalog import Catalog, ModelMetadata, Source
from ...schemas.snapshots import Snapshot
from ..cache import FETCH_ERRORS, download, has_snapshot
from ..diagnostics import sync_checked, sync_failed, sync_started
from ..feeds import json_models
from ..selection import Selection
from . import stable
from .directory import refresh_directory, selected_blocks
from .endpoints import CATALOG, LABS, STABLE
from .schemas import Labs

LAB_MODELS = TypeAdapter(dict[str, ModelMetadata])


def parse_labs(body: bytes) -> Labs:
    data = LAB_MODELS.validate_json(body)
    if any(k != v.id for k, v in data.items()):
        raise ValueError("Lab ID mismatch")
    return Labs(checked_at=datetime.now(UTC), models=data)


async def fallback(client: httpx.AsyncClient, direct: frozenset[str]) -> Catalog:
    def parse(body: bytes) -> Snapshot:
        parser = json_models(partial(stable.parse, excluded=direct))
        return Snapshot(checked_at=datetime.now(UTC), models=parser(body))

    source, snapshot = await download(
        client, "directory", "Models.dev", STABLE, parse, Snapshot
    )
    return Catalog(sources=[source], models=snapshot.models if snapshot else [])


async def fetch(
    client: httpx.AsyncClient,
    direct: frozenset[str],
    *,
    selection: Selection | None = None,
) -> Catalog:
    failed: set[str] = set()
    if selection is not None:
        started = sync_started("Models.dev")
        try:
            blocks, failed = await selected_blocks(client, selection)
        except FETCH_ERRORS as error:
            # The stable API is a single bulk file. Only the directory's
            # own schedule can use it, and only without a richer baseline.
            if selection.directory and not await has_snapshot("directory", "index"):
                sync_failed("Models.dev index", error, "stable_feed", started)
                backup = await fallback(client, direct)
                backup.models = [
                    m
                    for m in backup.models
                    if selection.listing(m.provider, m.upstream_id)
                ]
                return backup
            sync_failed("Models.dev", error, "none", started)
            # A standalone provider may have no directory entries. The merge
            # checks whether any existing listing would lose directory evidence.
            return Catalog(
                sources=[
                    Source(name="Models.dev", url=CATALOG, checked_at=None, stale=True)
                ],
                models=[],
            )
        if failed:
            sync_failed(
                "Models.dev", ValueError("Unverified provider block"), "cache", started
            )
        else:
            sync_checked("Models.dev", 200, started)
        source = Source(
            name="Models.dev", url=CATALOG, checked_at=datetime.now(UTC), stale=False
        )
    elif (response := await refresh_directory(client)) is None:
        return await fallback(client, direct)
    else:
        source, directory = response
        blocks = directory.blocks
    result = Catalog(
        sources=[source],
        models=[m for group in blocks.values() for m in group.models],
        provider_info={group.info.id: group.info for group in blocks.values()},
    )
    if failed:
        result.provider_checks[source.name] = dict.fromkeys(failed, (None, True))
    if not selection or selection.directory:
        lab_source, labs = await download(
            client, "directory", "Model metadata", LABS, parse_labs, Labs
        )
        result.sources.append(lab_source)
        result.metadata = labs.models if labs else {}
        for model in result.metadata.values():
            model.source_url = lab_source.url
    return result
