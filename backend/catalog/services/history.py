"""One transaction per verified refresh. Keep the baseline across process restarts."""

import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from pydantic import TypeAdapter

from ..schemas.catalog import Catalog, Offering, modalities
from ..schemas.changes import Change, ChangePage, ChangeQuery, ChangeState, Kind
from ..schemas.snapshots import Notice
from .change_details import describe

EVENT_KINDS = TypeAdapter(list[tuple[int, Kind]])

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


def changes(old: ChangeState, new: ChangeState) -> list[Kind]:
    kinds: list[Kind] = []
    if (
        old.tariff != new.tariff
        or old.routes != new.routes
        or (not new.tariff and old.prices != new.prices)
    ):
        kinds.append("price")
    elif old.prices != new.prices:
        kinds.append("schedule")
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
    if (old.comparisons, old.source, old.price_source, old.notice_source) != (
        new.comparisons,
        new.source,
        new.price_source,
        new.notice_source,
    ):
        kinds.append("evidence")
    return kinds


def state(row: Offering) -> ChangeState:
    return ChangeState.model_validate(row, from_attributes=True)


def timestamp(instant: datetime) -> str:
    return instant.astimezone(UTC).isoformat(timespec="microseconds")


class History:
    def __init__(self, directory: Path) -> None:
        self.file = directory / "history.sqlite3"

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
                    *(c.source for c in model.comparisons),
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
                    kinds = changes(prior, current)
                else:
                    kinds = []
                    if initialized:
                        kinds.append("listed")
                for kind in kinds:
                    db.execute(
                        "INSERT INTO events(observed,provider,model,kind,previous,current) VALUES (?,?,?,?,?,?)",
                        (observed, *key, kind, previous, blob),
                    )
                changed = observed if "price" in kinds or "schedule" in kinds else None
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
        direction = "ASC" if query.after is not None else "DESC"
        with closing(
            sqlite3.connect(f"{self.file.resolve().as_uri()}?mode=ro", uri=True)
        ) as db:
            db.execute("BEGIN")
            latest = db.execute("SELECT COALESCE(MAX(id),0) FROM events").fetchone()[0]
            observation = db.execute(
                "SELECT first_seen,last_price FROM baseline WHERE provider=? AND model=?",
                (query.provider, query.upstream_id),
            ).fetchone()
            providers = [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT provider FROM events ORDER BY provider"
                )
            ]
            rows = db.execute(
                "SELECT MAX(id),observed,provider,model,previous,current,"
                "json_group_array(json_array(id,kind)) FROM events"
                + where
                + " GROUP BY observed,provider,model"
                + having
                + " ORDER BY MAX(id) "
                + direction
                + " LIMIT ?",
                (*args, query.limit + 1),
            ).fetchall()
        items = []
        for id_, observed, provider, model, previous, current, recorded in rows[
            : query.limit
        ]:
            old = ChangeState.model_validate_json(previous) if previous else None
            new = ChangeState.model_validate_json(current)
            # Preserve the original classification, even when later normalization
            # would make the two saved states equivalent. Keep insertion order.
            events = sorted(EVENT_KINDS.validate_json(recorded))
            kinds = list(dict.fromkeys(kind for _, kind in events))
            items.append(
                Change(
                    id=id_,
                    observed_at=datetime.fromisoformat(observed),
                    provider=provider,
                    upstream_id=model,
                    name=new.name,
                    kinds=kinds,
                    details=describe(kinds, old, new),
                    before=None if query.compact else old,
                    after=None if query.compact else new,
                )
            )
        return ChangePage(
            items=items,
            providers=providers,
            has_more=len(rows) > query.limit,
            latest_id=latest,
            first_observed_at=(
                datetime.fromisoformat(observation[0]) if observation else None
            ),
            last_price_change=(
                datetime.fromisoformat(observation[1])
                if observation and observation[1]
                else None
            ),
        )
