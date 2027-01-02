"""Coordinate manual and automatic catalog updates across all workers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import TypedDict

from sqlalchemy import text
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..database import CatalogRevision, HistoryRevision, Listing, SyncSchedule, database
from ..schemas.catalog import Catalog, Source
from ..sources.registry import DEFAULT_SOURCES, SourceRegistry
from ..sources.selection import Selection

DIRECTORY = "@directory"
REFERENCES = "@references"
# Inventory APIs change most frequently. Published price pages, regional
# rate sheets, shared metadata and reference books have independent clocks.
DEFAULTS = {
    **dict.fromkeys(DEFAULT_SOURCES.owners, 6 * 3600),
    **{
        feed.provider: 3600
        for feed in DEFAULT_SOURCES.providers
        if not feed.pricing_only
    },
    DIRECTORY: 6 * 3600,
    REFERENCES: 12 * 3600,
}


class OperatorError(ValueError):
    """A fixed message safe to display to an operator."""


class EmptyCatalog(OperatorError):
    pass


class CorrectionsRequired(OperatorError):
    pass


class SyncBusy(OperatorError):
    pass


def interval(row: SyncSchedule) -> int:
    return row.interval_seconds or DEFAULTS.get(row.target, DEFAULTS[DIRECTORY])


@asynccontextmanager
async def exclusive(*, skip: bool = False) -> AsyncIterator[AsyncSession | None]:
    # The transaction spans collection, publication and history. A lost worker
    # releases the database lock even when its queue is unavailable.
    async with AsyncSession(await database()) as db, db.begin():
        if await db.scalar(text("SELECT pg_try_advisory_xact_lock(8130004)")):
            yield db
        elif skip:
            yield None
        else:
            raise SyncBusy("Another catalog sync is running")


async def schedules(db: AsyncSession) -> dict[str, SyncSchedule]:
    rows = {row.target: row for row in await db.exec(select(SyncSchedule))}
    for key in DEFAULTS:
        if key not in rows:
            rows[key] = SyncSchedule(target=key)
    return rows


def due(row: SyncSchedule, now: datetime) -> bool:
    return not row.paused and (row.next_run_at is None or row.next_run_at <= now)


def advance(row: SyncSchedule, now: datetime, outcome: str) -> None:
    seconds = interval(row)
    if outcome == "failed" and not row.interval_seconds:
        seconds = min(seconds, 300)
    if not row.last_run_at and row.interval_seconds is None:
        # Spread the first checks across the latter half of each interval.
        slot = int.from_bytes(sha256(row.target.encode()).digest()[:4])
        seconds = seconds // 2 + slot % (seconds // 2)
    row.last_run_at = now
    row.last_result = outcome
    row.next_run_at = now + timedelta(seconds=seconds)


def feed_owners(registry: SourceRegistry) -> dict[str, str]:
    owners = {feed.name: feed.provider for feed in registry.providers}
    owners.update({item.name: item.provider for item in registry.supplements})
    owners.update({region.name: region.provider for region in registry.regions})
    owners.update({notice.name: notice.provider for notice in registry.notices})
    owners.update(
        dict.fromkeys((book.name for book in registry.comparisons), REFERENCES)
    )
    return owners


@dataclass
class Run:
    selection: Selection | None
    history_only: bool = False
    success: bool = False
    checks: dict[str, list[Source]] = field(default_factory=dict)
    failed: set[str] = field(default_factory=set)

    def observe(self, registry: SourceRegistry, sources: list[Source]) -> None:
        # Observe actual downloads before combining the previous publication.
        # Its timestamps can cover unrelated models that were not checked.
        owners = feed_owners(registry)
        for source in sources:
            target = owners.get(source.name, DIRECTORY)
            self.checks.setdefault(target, []).append(source)

    def completed(self, catalog: Catalog) -> None:
        if not self.checks:
            self.observe(DEFAULT_SOURCES, catalog.sources)
        self.success = bool(catalog.models)

    def outcome(self, target: str) -> str:
        if target in self.failed:
            return "failed"
        checks = self.checks.get(target, [])
        if not checks and target not in DEFAULTS:
            checks = self.checks.get(DIRECTORY, [])
        if not self.success or not any(source.checked_at for source in checks):
            return "failed"
        if target == DIRECTORY and self.failed:
            return "partial"
        return "partial" if any(source.stale for source in checks) else "completed"


async def missing_history(db: AsyncSession) -> bool:
    # The publishing transaction can commit before a worker dies. The history
    # transaction stores the same revision only after its events are durable.
    revision = await db.scalar(select(CatalogRevision.revision))
    return revision is not None and revision != await db.scalar(
        select(HistoryRevision.revision)
    )


async def next_check() -> datetime | None:
    """Find the next useful queue wake-up without locking out a running job."""
    async with exclusive(skip=True) as db:
        if db is None:
            return None
        now = datetime.now(UTC)
        if await missing_history(db):
            return now
        rows = await schedules(db)
        return min(
            (row.next_run_at or now for row in rows.values() if not row.paused),
            default=None,
        )


@asynccontextmanager
async def scheduled(
    *, manual: bool = False, selection: Selection | None = None, repair: bool = False
) -> AsyncIterator[Run | None]:
    """Manual model-only checks never postpone their provider's next full run."""
    async with exclusive(skip=not manual) as db:
        if db is None:
            yield None
            return
        rows = await schedules(db)
        now = datetime.now(UTC)
        if manual:
            targets = (
                set(rows)
                if selection is None
                else set(selection.providers) & rows.keys()
            )
        else:
            targets = {key for key, row in rows.items() if due(row, now)}
            if not targets:
                if repair and await missing_history(db):
                    yield Run(None, history_only=True)
                else:
                    yield None
                return
            # A single initial baseline allows the directory's verified bulk
            # download. Later checks never silently turn into a full refresh.
            if targets != rows.keys() or (
                any(row.last_run_at for row in rows.values())
            ):
                selection = Selection(
                    providers=frozenset(targets - {DIRECTORY, REFERENCES}),
                    directory=DIRECTORY in targets,
                    references=REFERENCES in targets,
                    independent=frozenset(rows),
                )
        run = Run(selection)

        def finish(session: AsyncSession) -> None:
            completed = datetime.now(UTC)
            for key in targets:
                row = rows[key]
                result = run.outcome(key)
                if manual and result == "failed" and row.last_run_at is not None:
                    continue
                advance(row, completed, result)
                session.add(row)

        try:
            yield run
        except Exception:
            # A failing automatic run still needs a shared retry deadline.
            # Leave operator deadlines untouched on a rejected manual sync.
            if not manual:
                run.success = False
                finish(db)
                await db.commit()
            raise
        if not manual or run.success:
            finish(db)


async def configure(
    targets: set[str],
    *,
    seconds: int | None = None,
    paused: bool | None = None,
    reset: bool = False,
) -> None:
    async with exclusive() as db:
        assert db is not None
        rows = await schedules(db)
        known = set(await db.exec(select(Listing.provider).distinct())) | rows.keys()
        if not targets or targets - known:
            raise OperatorError("Unknown provider or source")
        for key in targets:
            row = rows.get(key) or SyncSchedule(target=key)
            if reset and key not in DEFAULTS:
                if key in rows:
                    await db.delete(row)
                continue
            if reset or seconds is not None:
                row.interval_seconds = seconds
                anchor = row.last_run_at or (
                    rows[DIRECTORY].last_run_at if key not in DEFAULTS else None
                )
                row.next_run_at = (
                    anchor + timedelta(seconds=interval(row)) if anchor else None
                )
            if reset or paused is not None:
                row.paused = bool(paused)
            db.add(row)


class ScheduleInfo(TypedDict):
    target: str
    interval_seconds: int
    inherited: bool
    paused: bool
    last_result: str | None
    last_run_at: str | None
    next_run_at: str | None


async def view(targets: set[str]) -> list[ScheduleInfo]:
    async with AsyncSession(await database()) as db:
        rows = await schedules(db)
        known = set(await db.exec(select(Listing.provider).distinct())) | rows.keys()
        if targets - known:
            raise OperatorError("Unknown provider or source")
        result: list[ScheduleInfo] = []
        for key in sorted(targets or known):
            row = rows.get(key, rows[DIRECTORY])
            result.append(
                {
                    "paused": row.paused,
                    "last_result": row.last_result,
                    "target": key,
                    "interval_seconds": interval(row),
                    "inherited": key not in rows,
                    "last_run_at": (
                        row.last_run_at.astimezone(UTC).isoformat()
                        if row.last_run_at
                        else None
                    ),
                    "next_run_at": (
                        row.next_run_at.astimezone(UTC).isoformat()
                        if not row.paused and row.next_run_at
                        else None
                    ),
                }
            )
        return result
