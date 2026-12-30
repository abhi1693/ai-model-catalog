"""Replace only complete, validated source snapshots. Retain the last good copy on failure."""

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path

import httpx

from ..schemas.base import Record
from ..schemas.catalog import Source
from ..schemas.snapshots import Checked

log = logging.getLogger(__name__)
FETCH_ERRORS = (
    httpx.HTTPError,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
    OSError,
    ArithmeticError,
)


def save(file: Path, snapshot: Record) -> None:
    temporary = file.with_suffix(".tmp")
    temporary.write_text(snapshot.model_dump_json(exclude_none=True))
    temporary.replace(file)


async def download[T: Checked](
    client: httpx.AsyncClient,
    directory: Path,
    name: str,
    url: str,
    parse: Callable[[bytes], T],
    schema: type[T],
    *,
    document_url: str | None = None,
    validate: Callable[[T], None] | None = None,
) -> tuple[Source, T | None]:
    file = directory / f"{name}.json"
    try:
        response = await client.get(document_url or url)
        response.raise_for_status()
        snapshot = await asyncio.to_thread(parse, response.content)
        if validate:
            validate(snapshot)
        await asyncio.to_thread(save, file, snapshot)
        stale = False
    except FETCH_ERRORS as error:
        log.warning("%s refresh failed (%s)", name, type(error).__name__)
        stale = True
        try:
            snapshot = await asyncio.to_thread(
                lambda: schema.model_validate_json(file.read_bytes())
            )
            if validate:
                validate(snapshot)
        except (ValueError, OSError):
            return Source(name=name, url=url, checked_at=None, stale=True), None
    return Source(
        name=name, url=url, checked_at=snapshot.checked_at, stale=stale
    ), snapshot
