"""One transaction per verified refresh. Keep the baseline across process restarts."""

import logging
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from pydantic import TypeAdapter

from ..schemas.catalog import Catalog, Offering, modalities
from ..schemas.changes import Change, ChangePage, ChangeQuery, ChangeState, Kind
from ..schemas.snapshots import Notice
from .change_details import comparison_changes, describe


class StoredEvent(NamedTuple):
    id: int
    kind: Kind


EVENT_KINDS = TypeAdapter(list[StoredEvent])
PRICE_KINDS: frozenset[Kind] = frozenset({"price", "schedule"})

SCHEMA = """
CREATE TABLE IF NOT EXISTS baseline (
    provider TEXT NOT NULL, model TEXT NOT NULL, first_seen TEXT NOT NULL,
    last_price TEXT, state TEXT NOT NULL, PRIMARY KEY(provider, model)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, observed TEXT NOT NULL, provider TEXT NOT NULL,
    model TEXT NOT NULL, kind TEXT NOT NULL, previous TEXT, current TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS by_model ON events(provider, model, id);
CREATE INDEX IF NOT EXISTS by_refresh ON events(observed, provider, model);
"""


def price_change(old: ChangeState, new: ChangeState) -> Kind | None:
    if (
        old.tariff != new.tariff
        or old.routes != new.routes
        or (not new.tariff and old.prices != new.prices)
    ):
        return "price"
    if old.prices != new.prices:
        return "schedule"
    return None


def last_price_change(db: sqlite3.Connection, query: ChangeQuery) -> datetime | None:
    # Older baselines can point at a refresh where the stored tariffs were identical.
    for observed, previous, current in db.execute(
        """SELECT observed,previous,current FROM events
           WHERE provider=? AND model=? AND kind IN ('price','schedule')
           ORDER BY id DESC""",
        (query.provider, query.upstream_id),
    ):
        if price_change(
            ChangeState.model_validate_json(previous),
            ChangeState.model_validate_json(current),
        ):
            return datetime.fromisoformat(observed)
    return None


def changes(old: ChangeState, new: ChangeState) -> list[Kind]:
    kinds: list[Kind] = []
    if pricing := price_change(old, new):
        kinds.append(pricing)
    if (old.context, old.input_limit, old.output_limit) != (
        new.context,
        new.input_limit,
        new.output_limit,
    ):
        kinds.append("limits")
    if (old.status, old.retirement, old.replacements) != (
        new.status,
        new.retirement,
        new.replacements,
    ):
        kinds.append("lifecycle")
    if (
        modalities(old.inputs) != modalities(new.inputs)
        or modalities(old.outputs) != modalities(new.outputs)
        or old.capabilities != new.capabilities
    ):
        kinds.append("capabilities")
    if (
        old.source != new.source
        or old.price_source != new.price_source
        or old.notice_source != new.notice_source
        or (old.comparisons != new.comparisons and any(comparison_changes(old, new)))
    ):
        kinds.append("evidence")
    return kinds


def state(row: Offering) -> ChangeState:
    return ChangeState.model_validate(row, from_attributes=True)


def timestamp(instant: datetime) -> str:
    return instant.astimezone(UTC).isoformat(timespec="microseconds")


def recorded_change(
    db: sqlite3.Connection,
    event_id: int,
    recorded: str,
    query: ChangeQuery,
    sources: Mapping[str, str],
) -> Change | None:
    observed, provider, model, previous, current = db.execute(
        "SELECT observed,provider,model,previous,current FROM events WHERE id=?",
        (event_id,),
    ).fetchone()
    old = ChangeState.model_validate_json(previous) if previous else None
    new = ChangeState.model_validate_json(current)
    # Respect the recorded classification and insertion order even when a later
    # spelling change makes the two stored states equivalent.
    kinds: list[Kind] = []
    for event in sorted(EVENT_KINDS.validate_json(recorded)):
        if event.kind in PRICE_KINDS and old and not price_change(old, new):
            continue
        if event.kind not in kinds:
            kinds.append(event.kind)
    details = describe(kinds, old, new, sources)
    if "evidence" in kinds and not any(d.kind == "evidence" for d in details):
        # Old confirmations share a cursor with real changes from the same refresh.
        kinds.remove("evidence")
    if not kinds or (query.kind is not None and query.kind not in kinds):
        return None
    return Change(
        id=event_id,
        observed_at=datetime.fromisoformat(observed),
        provider=provider,
        upstream_id=model,
        name=new.name,
        kinds=kinds,
        details=details,
        before=None if query.compact else old,
        after=None if query.compact else new,
    )


class History:
    def __init__(self, directory: Path) -> None:
        self.file = directory / "history.sqlite3"
        self._sources: dict[str, str] = {}

    def retirements(self, provider: str, url: str) -> dict[str, Notice]:
        """Seed a new notice snapshot from verified history of this exact authority."""
        if not self.file.is_file():
            return {}
        # Only the most recent lifecycle change can represent a displaced notice.
        # An explicit re-listing by the authority must never resurrect an older date.
        query = """
            SELECT model, previous FROM events
            WHERE id IN (
                SELECT MAX(id) FROM events
                WHERE provider=? AND kind='lifecycle' GROUP BY model
            ) AND json_extract(previous, '$.notice_source')=?
              AND json_extract(previous, '$.retirement') IS NOT NULL
              AND json_extract(current, '$.notice_source') IS NULL
              AND json_extract(current, '$.source')!=?
            UNION ALL
            SELECT model, state FROM baseline WHERE provider=?
              AND json_extract(state, '$.notice_source')=?
              AND json_extract(state, '$.retirement') IS NOT NULL
        """
        try:
            with closing(
                sqlite3.connect(f"{self.file.resolve().as_uri()}?mode=ro", uri=True)
            ) as db:
                rows = db.execute(query, (provider, url, url, provider, url))
                return {
                    key: Notice.model_validate_json(blob, extra="ignore").model_copy(
                        update={"retained": True}
                    )
                    for key, blob in rows
                }
        except (sqlite3.Error, ValueError) as exc:
            logging.getLogger(__name__).warning(
                "Retirement history unavailable for %s (%s)",
                provider,
                type(exc).__name__,
            )
            return {}

    def record(self, catalog: Catalog, instant: datetime) -> None:
        observed = timestamp(instant)
        self._sources = {s.url: s.name for s in catalog.sources}
        stale = {s.url for s in catalog.sources if s.stale}
        with closing(sqlite3.connect(self.file)) as db, db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            initialized = bool(db.execute("SELECT 1 FROM baseline LIMIT 1").fetchone())
            for model in catalog.models:
                if model.access != "api" or model.status == "missing":
                    continue
                evidence = {
                    model.source,
                    model.metadata_source,
                    model.price_source,
                    model.notice_source,
                    *(r.source for r in model.routes),
                    *(
                        r.source
                        for r in (model.tariff.rates if model.tariff else [])
                        if r.source
                    ),
                }
                if stale.intersection(evidence):
                    continue
                current = state(model)
                blob = current.model_dump_json(exclude_defaults=True)
                key = model.provider, model.upstream_id
                before = db.execute(
                    "SELECT state FROM baseline WHERE provider=? AND model=?", key
                ).fetchone()
                previous: str | None = before[0] if before else None
                if previous == blob:
                    continue
                kinds: list[Kind]
                if previous is not None:
                    prior = ChangeState.model_validate_json(previous)
                    # Nested decimal factors serialize as strings. Compare the
                    # same representation so metadata updates cannot reprice a tariff.
                    kinds = changes(prior, ChangeState.model_validate_json(blob))
                else:
                    kinds = []
                    if initialized:
                        kinds.append("listed")
                for kind in kinds:
                    db.execute(
                        "INSERT INTO events(observed,provider,model,kind,previous,current) VALUES (?,?,?,?,?,?)",
                        (observed, *key, kind, previous, blob),
                    )
                changed = observed if PRICE_KINDS.intersection(kinds) else None
                db.execute(
                    """INSERT INTO baseline(provider,model,first_seen,last_price,state) VALUES (?,?,?,?,?)
                            ON CONFLICT(provider,model) DO UPDATE SET
                            state=excluded.state,last_price=COALESCE(excluded.last_price,baseline.last_price)""",
                    (*key, observed, changed, blob),
                )

    def read(self, query: ChangeQuery) -> ChangePage:
        clauses = []
        args: list[object] = []
        for predicate, value in (
            ("provider=?", query.provider),
            ("model=?", query.upstream_id),
            ("observed>=?", timestamp(query.since) if query.since else None),
            (
                "instr(lower(provider || '/' || model || ' ' || json_extract(current, '$.name')), lower(?))>0",
                query.q,
            ),
        ):
            if value is not None:
                clauses.append(predicate)
                args.append(value)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        # Apply filters and cursors to complete model updates. Even a one-row
        # page includes every related event for that model in the refresh.
        groups = []
        for predicate, cursor in (
            ("MAX(kind=?)", query.kind),
            ("MAX(id)<?", query.before),
            ("MAX(id)>?", query.after),
        ):
            if cursor is not None:
                groups.append(predicate)
                args.append(cursor)
        having = " HAVING " + " AND ".join(groups) if groups else ""
        order = (
            " ORDER BY MAX(id) ASC"
            if query.after is not None
            else " ORDER BY MAX(id) DESC"
        )
        with closing(
            sqlite3.connect(f"{self.file.resolve().as_uri()}?mode=ro", uri=True)
        ) as db:
            db.execute("BEGIN")
            latest = db.execute("SELECT COALESCE(MAX(id),0) FROM events").fetchone()[0]
            observation = db.execute(
                "SELECT first_seen,last_price FROM baseline WHERE provider=? AND model=?",
                (query.provider, query.upstream_id),
            ).fetchone()
            last_change = (
                last_price_change(db, query) if observation and observation[1] else None
            )
            providers = [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT provider FROM events ORDER BY provider"
                )
            ]
            # Sort lightweight group IDs, then load only the visible page and
            # one more item. Confirmation-only updates must not consume a slot.
            groups_by_time = db.execute(
                "SELECT MAX(id),json_group_array(json_array(id,kind)) FROM events"
                + where
                + " GROUP BY observed,provider,model"
                + having
                + order,
                args,
            )
            items: list[Change] = []
            for event_id, recorded in groups_by_time:
                change = recorded_change(db, event_id, recorded, query, self._sources)
                if change is not None:
                    items.append(change)
                    if len(items) > query.limit:
                        break
        return ChangePage(
            items=items[: query.limit],
            providers=providers,
            has_more=len(items) > query.limit,
            latest_id=latest,
            first_observed_at=(
                datetime.fromisoformat(observation[0]) if observation else None
            ),
            last_price_change=last_change,
        )
