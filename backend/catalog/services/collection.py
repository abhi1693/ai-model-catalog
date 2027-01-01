"""Run a single catalog publication independently of any HTTP process."""

import asyncio
import logging
from contextlib import nullcontext
from dataclasses import dataclass
from time import monotonic

import httpx
from sqlalchemy.exc import SQLAlchemyError

from ..console import correlate, elapsed_ms, log
from ..sources.selection import Selection
from ..telemetry import Telemetry, task_reason
from .history import History
from .publication import Publication
from .refresh import refresh
from .shared_publication import Window, activated, publish_catalog
from .sync import CorrectionsRequired, EmptyCatalog, Run, scheduled


@dataclass(frozen=True)
class Summary:
    listings: int
    stale_sources: int
    history_available: bool


async def collect(
    *,
    manual: bool = False,
    selection: Selection | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    telemetry: Telemetry | None = None,
) -> Summary | None:
    """Read the latest deadlines under the lock, including for delayed RQ jobs."""
    with correlate("refresh_id"):
        started = monotonic()
        attempted = False
        try:
            async with scheduled(
                manual=manual, selection=selection, repair=True
            ) as run:
                if run is None:
                    return None
                attempted = True
                if run.history_only:
                    window, current = await activated()
                    await record_history(window, current, telemetry)
                    return None
                log("refresh.started")
                window, current = await assemble(run, transport, telemetry)
                recorded = await record_history(window, current, telemetry)
                run.completed(current.catalog)
        except asyncio.CancelledError:
            log("refresh.cancelled", duration_ms=elapsed_ms(started))
            raise
        except Exception as exc:
            if not attempted and telemetry:
                telemetry.attempted("refresh", [task_reason(exc)])
            log(
                "refresh.failed",
                level=logging.ERROR,
                reason=task_reason(exc),
                duration_ms=elapsed_ms(started),
            )
            raise
        catalog = current.catalog
        summary = Summary(
            len(catalog.models),
            sum(source.stale for source in catalog.sources),
            recorded,
        )
        log(
            "refresh.finished",
            listings=summary.listings,
            sources=len(catalog.sources),
            stale_sources=summary.stale_sources,
            history_available=recorded,
            duration_ms=elapsed_ms(started),
        )
        return summary


async def assemble(
    run: Run,
    transport: httpx.AsyncBaseTransport | None,
    telemetry: Telemetry | None,
) -> tuple[Window, Publication]:
    try:
        with telemetry.task("refresh") if telemetry else nullcontext():
            collected = await refresh(transport, selection=run.selection, report=run)
            if telemetry:
                telemetry.assembled(collected)
            if not collected.models:
                raise EmptyCatalog("No usable listings")
            try:
                window, current = await publish_catalog(collected)
            except LookupError:
                raise EmptyCatalog("No usable listings") from None
            except ValueError as exc:
                raise CorrectionsRequired("Price corrections require review") from exc
    except (SQLAlchemyError, ValueError):
        if telemetry:
            telemetry.ready.set(0)
            telemetry.history.set(0)
        raise
    if telemetry:
        telemetry.ready.set(1)
    return window, current


async def record_history(
    window: Window, current: Publication, telemetry: Telemetry | None
) -> bool:
    try:
        with telemetry.task("history") if telemetry else nullcontext():
            await History().record(
                current.catalog, window.started, publication=window.revision
            )
    except (OSError, ValueError, SQLAlchemyError) as exc:
        log(
            "history.failed",
            level=logging.ERROR,
            action="record",
            reason=task_reason(exc),
        )
        if telemetry:
            telemetry.history.set(0)
        return False
    if telemetry:
        telemetry.history.set(1)
    return True
