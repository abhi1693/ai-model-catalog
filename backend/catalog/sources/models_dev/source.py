"""Collect the detailed directory when available, falling back to the stable feed."""

from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import httpx
from pydantic import TypeAdapter

from ...schemas.catalog import Catalog, ModelMetadata
from ...schemas.snapshots import Snapshot
from ..cache import download
from ..feeds import json_models
from . import stable
from .directory import refresh_directory
from .endpoints import LABS, STABLE
from .schemas import Labs

LAB_MODELS = TypeAdapter(dict[str, ModelMetadata])


def parse_labs(body: bytes) -> Labs:
    data = LAB_MODELS.validate_json(body)
    if any(k != v.id for k, v in data.items()):
        raise ValueError("Lab ID mismatch")
    return Labs(checked_at=datetime.now(UTC), models=data)


async def fetch(
    client: httpx.AsyncClient, path: Path, direct: frozenset[str]
) -> Catalog:
    result = await refresh_directory(client, path)
    if result is None:

        def parse(body: bytes) -> Snapshot:
            parser = json_models(partial(stable.parse, excluded=direct))
            return Snapshot(checked_at=datetime.now(UTC), models=parser(body))

        source, snapshot = await download(
            client, path, "Models.dev", STABLE, parse, Snapshot
        )
        return Catalog(sources=[source], models=snapshot.models if snapshot else [])

    source, directory = result
    lab_source, labs = await download(
        client, path, "Model metadata", LABS, parse_labs, Labs
    )
    metadata = labs.models if labs else {}
    for model in metadata.values():
        model._source_url = lab_source.url
    groups = directory.blocks.values()
    return Catalog(
        sources=[source, lab_source],
        models=[m for group in groups for m in group.models],
        provider_info={group.info.id: group.info for group in groups},
        metadata=metadata,
    )
