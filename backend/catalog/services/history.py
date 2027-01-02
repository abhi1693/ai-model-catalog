"""One transaction per verified refresh. Keep the baseline across process restarts."""

import asyncio
import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from hashlib import sha256
from itertools import batched
from time import monotonic
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import func, text, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..console import elapsed_ms, log
from ..database import EVENT_LABEL, Baseline, Event, HistoryRevision, database
from ..schemas.catalog import Catalog, Offering, Route, modalities
from ..schemas.changes import Change, ChangePage, ChangeQuery, ChangeState, Kind
from ..schemas.pricing import Tariff
from ..schemas.snapshots import Notice
from . import change_cache
from .change_details import comparison_changes, describe, price_sources
from .verification import evidence

EVENT_KINDS = TypeAdapter(list[Kind])
PRICE_KINDS: frozenset[Kind] = frozenset({"price", "schedule"})

# Seek to the next provider using events_provider_cursor. DISTINCT would scan
# all historical events for every uncached page, even when the page is empty.
FEED_METADATA = text("""
    WITH RECURSIVE hosts(provider) AS (
        (SELECT provider FROM events ORDER BY provider LIMIT 1)
        UNION ALL
        SELECT next_provider.provider
        FROM hosts p
        CROSS JOIN LATERAL (
            SELECT provider FROM events
            WHERE provider > p.provider ORDER BY provider LIMIT 1
        ) next_provider
    )
    SELECT COALESCE((SELECT max(id) FROM events), 0),
           ARRAY(SELECT provider FROM hosts ORDER BY provider),
           (SELECT json_object_agg(id, icon_key) FROM providers
            WHERE icon_key IS NOT NULL AND id IN (SELECT provider FROM hosts))
    """)


def observed_state(data: dict[str, object]) -> ChangeState:
    """Apply the source's price precision without rewriting the stored observation."""
    from ..sources.registry import HISTORY_NORMALIZERS

    item = ChangeState.model_validate(data)
    if item.price_source and (normalize := HISTORY_NORMALIZERS.get(item.price_source)):
        normalize(item)
    return item


def ordered_tariff(table: Tariff | None) -> Tariff | None:
    """Charge keys are unique. Keep the order of overrides and multipliers intact."""
    if table is None:
        return table
    rates = sorted(table.rates, key=lambda r: (r.modality, r.direction, r.unit))
    rates = [r.model_copy(update={"source": None}) if r.source else r for r in rates]
    return table.model_copy(update={"rates": rates})


def route_terms(route: Route) -> tuple[dict[str, object], Tariff | None]:
    terms = route.model_dump(exclude={"source", "tariff"})
    return terms, ordered_tariff(route.tariff)


def price_change(old: ChangeState, new: ChangeState) -> Kind | None:
    if (
        ordered_tariff(old.tariff) != ordered_tariff(new.tariff)
        or len(old.routes) != len(new.routes)
        or any(
            left != right and route_terms(left) != route_terms(right)
            for left, right in zip(old.routes, new.routes, strict=True)
        )
        or (not new.tariff and old.prices != new.prices)
    ):
        return "price"
    if old.prices != new.prices:
        return "schedule"
    return None


async def last_price_change(db: AsyncSession, query: ChangeQuery) -> datetime | None:
    rows = (
        select(Event)
        .where(
            Event.provider == query.provider,
            Event.model == query.upstream_id,
            col(Event.kinds).bool_op("&&")(list(PRICE_KINDS)),
        )
        .order_by(col(Event.id).desc())
        .execution_options(yield_per=20)
    )
    async for event in await db.stream_scalars(rows):
        # A listing's initial observation never has a price-change kind.
        assert isinstance(event, Event) and event.previous is not None
        if price_change(
            observed_state(event.previous),
            observed_state(event.current),
        ):
            return event.observed.astimezone(UTC)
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
        or any(price_sources(old, new))
        or old.notice_source != new.notice_source
        or (old.comparisons != new.comparisons and any(comparison_changes(old, new)))
    ):
        kinds.append("evidence")
    return kinds


def state(row: Offering) -> ChangeState:
    return ChangeState.model_validate(row, from_attributes=True)


def recorded_change(
    event: Event,
    query: ChangeQuery,
    sources: Mapping[str, str],
) -> Change | None:
    old = observed_state(event.previous) if event.previous else None
    new = observed_state(event.current)
    kinds: list[Kind] = []
    for kind in EVENT_KINDS.validate_python(event.kinds):
        if kind in PRICE_KINDS and old and not price_change(old, new):
            continue
        if kind not in kinds:
            kinds.append(kind)
    # Older events can record a component or route source change as a rate change.
    switched = old is not None and any(price_sources(old, new))
    if switched and "evidence" not in kinds:
        kinds.append("evidence")
    details = describe(kinds, old, new, sources, event.provider)
    if "evidence" in kinds and not any(d.kind == "evidence" for d in details):
        # Old confirmations share a cursor with real changes from the same refresh.
        kinds.remove("evidence")
    include_switch = query.kind == "price" and query.include_price_sources and switched
    if not kinds or (query.kind and query.kind not in kinds and not include_switch):
        return None
    assert event.id is not None
    return Change(
        id=event.id,
        observed_at=event.observed.astimezone(UTC),
        provider=event.provider,
        upstream_id=event.model,
        name=new.name,
        kinds=kinds,
        details=details,
        before=None if query.compact else old,
        after=None if query.compact else new,
    )


type Key = tuple[str, str]
type Update = tuple[bytes, dict[str, object]]


def changed_states(
    catalog: Catalog, fingerprints: dict[Key, bytes]
) -> dict[Key, Update]:
    # A failed shard must not suppress verified changes to other providers.
    # Without a provider receipt the feed's stale flag still applies.
    verified = {
        source.url: {
            owner
            for owner, (_, stale) in catalog.provider_checks.get(
                source.name, {}
            ).items()
            if not stale
        }
        for source in catalog.sources
        if source.stale
    }
    updates: dict[Key, Update] = {}
    for model in catalog.models:
        if model.access != "api" or model.status == "missing":
            continue
        if verified and any(
            url in verified and model.provider not in verified[url]
            for url in evidence(model, comparisons=False)
            if url
        ):
            continue
        key = model.provider, model.upstream_id
        current = state(model)
        digest = sha256(
            current.model_dump_json(exclude_defaults=True).encode()
        ).digest()
        if digest != fingerprints.get(key):
            updates[key] = (
                digest,
                current.model_dump(mode="json", exclude_defaults=True),
            )
    return updates


async def cached_history(query: ChangeQuery) -> ChangePage | None:
    if not change_cache.available():
        return None
    # Never occupy a PostgreSQL pool slot while waiting for Valkey or Sentinel.
    async with AsyncSession(await database()) as db:
        revision = (await db.exec(select(HistoryRevision.revision))).one_or_none()
    if revision is None:
        raise ValueError("Uninitialized history")
    return await change_cache.cached_page(change_cache.page_key(revision, query))


class History:
    async def retirements(self, provider: str, url: str) -> dict[str, Notice]:
        """Only the last lifecycle change can represent a displaced notice."""
        latest = (
            select(func.max(Event.id))
            .where(Event.provider == provider, col(Event.kinds).contains(["lifecycle"]))
            .group_by(Event.model)
        )
        displaced = select(Event.model, Event.previous).where(
            col(Event.id).in_(latest),
            col(Event.previous)["notice_source"].as_string() == url,
            col(Event.previous)["retirement"].as_string().is_not(None),
            col(Event.current)["notice_source"].as_string().is_(None),
            col(Event.current)["source"].as_string() != url,
        )
        active = select(Baseline.model, Baseline.state).where(
            Baseline.provider == provider,
            col(Baseline.state)["notice_source"].as_string() == url,
            col(Baseline.state)["retirement"].as_string().is_not(None),
        )
        try:
            async with AsyncSession(await database()) as db:
                return {
                    key: Notice.model_validate(blob, extra="ignore").model_copy(
                        update={"retained": True}
                    )
                    for key, blob in await (await db.connection()).execute(
                        displaced.union_all(active)
                    )
                }
        except (SQLAlchemyError, ValueError) as exc:
            log(
                "history.failed",
                level=logging.WARNING,
                action="retirements",
                error=type(exc).__name__,
            )
            return {}

    async def record(
        self, catalog: Catalog, instant: datetime, *, publication: UUID | None = None
    ) -> None:
        started = monotonic()
        event_count = 0
        observed = instant.astimezone(UTC)
        async with AsyncSession(await database()) as db, db.begin():
            # Compare against the last committed refresh, even with multiple workers.
            await (await db.connection()).execute(
                text("SELECT pg_advisory_xact_lock(8130002)")
            )
            fingerprints = {
                (provider, model): digest
                for provider, model, digest in await db.exec(
                    select(Baseline.provider, Baseline.model, Baseline.digest)
                )
            }
            initialized = bool(fingerprints)
            updates = await asyncio.to_thread(changed_states, catalog, fingerprints)
            keys = [key for key in updates if key in fingerprints]
            previous_states: dict[Key, dict[str, object]] = {}
            for batch in batched(keys, 2000):
                previous_states.update(
                    {
                        (provider, model): dict(blob)
                        for provider, model, blob in await db.exec(
                            select(
                                Baseline.provider, Baseline.model, Baseline.state
                            ).where(
                                tuple_(col(Baseline.provider), col(Baseline.model)).in_(
                                    batch
                                )
                            )
                        )
                    }
                )
            rows = []
            for key, (digest, blob) in updates.items():
                previous = previous_states.get(key)
                kinds: list[Kind] = []
                if previous is not None:
                    kinds = changes(
                        observed_state(previous),
                        observed_state(blob),
                    )
                elif initialized:
                    kinds.append("listed")
                if kinds:
                    event_count += 1
                    db.add(
                        Event(
                            observed=observed,
                            provider=key[0],
                            model=key[1],
                            kinds=list(kinds),
                            previous=previous,
                            current=blob,
                        )
                    )
                changed = observed if PRICE_KINDS.intersection(kinds) else None
                rows.append(
                    Baseline(
                        digest=digest,
                        provider=key[0],
                        model=key[1],
                        first_seen=observed,
                        last_price=changed,
                        state=blob,
                    ).model_dump()
                )
            if updates:
                statement = insert(Baseline)
                await (await db.connection()).execute(
                    statement.on_conflict_do_update(
                        index_elements=["provider", "model"],
                        set_={
                            "digest": statement.excluded.digest,
                            "state": statement.excluded.state,
                            "last_price": func.coalesce(
                                statement.excluded.last_price, Baseline.last_price
                            ),
                        },
                    ),
                    rows,
                )
            revision = insert(HistoryRevision).values(
                id=1,
                revision=publication or uuid4(),
                sources={s.url: s.name for s in catalog.sources},
            )
            await db.exec(
                revision.on_conflict_do_update(
                    index_elements=["id"],
                    set_={
                        "revision": revision.excluded.revision,
                        "sources": revision.excluded.sources,
                    },
                )
            )

        log(
            "history.recorded",
            updates=len(updates),
            events=event_count,
            duration_ms=elapsed_ms(started),
        )

    async def read(self, query: ChangeQuery) -> ChangePage:
        if cached := await cached_history(query):
            return cached
        events = select(Event)
        if query.provider is not None:
            events = events.where(Event.provider == query.provider)
        if query.upstream_id is not None:
            events = events.where(Event.model == query.upstream_id)
        if query.since is not None:
            events = events.where(Event.observed >= query.since)
        if query.q is not None:
            # The user supplied literal text, including any LIKE metacharacters.
            term = query.q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
            events = events.where(EVENT_LABEL.like(func.lower(f"%{term}%"), escape="!"))
        if query.kind == "evidence" or (
            query.kind == "price" and query.include_price_sources
        ):
            events = events.where(col(Event.kinds).bool_op("&&")(["price", "evidence"]))
        elif query.kind is not None:
            events = events.where(col(Event.kinds).contains([query.kind]))
        if query.before is not None:
            events = events.where(col(Event.id) < query.before)
        if query.after is not None:
            events = events.where(col(Event.id) > query.after)
        events = events.order_by(
            col(Event.id).asc() if query.after is not None else col(Event.id).desc()
        ).execution_options(yield_per=query.limit + 1)
        async with AsyncSession(await database()) as db:
            await (await db.connection()).execute(
                text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            )
            revision = await db.get(HistoryRevision, 1)
            if revision is None:
                raise ValueError("Uninitialized history")
            # A refresh may have committed during the cache lookup. Store only
            # under the revision read from the same transaction as the events.
            key = change_cache.page_key(revision.revision, query)
            connection = await db.connection()
            latest, providers, icons = (await connection.execute(FEED_METADATA)).one()
            observation = None
            if query.provider is not None and query.upstream_id is not None:
                observation = (
                    await db.exec(
                        select(Baseline.first_seen, Baseline.last_price).where(
                            Baseline.provider == query.provider,
                            Baseline.model == query.upstream_id,
                        )
                    )
                ).first()
            last_change = (
                await last_price_change(db, query)
                if observation and observation[1]
                else None
            )
            items: list[Change] = []
            async for event in await db.stream_scalars(events):
                change = recorded_change(event, query, revision.sources)
                if change is not None:
                    items.append(change)
                    if len(items) > query.limit:
                        break
        page = ChangePage(
            items=items[: query.limit],
            providers=providers,
            provider_icons=icons or {},
            has_more=len(items) > query.limit,
            latest_id=latest,
            first_observed_at=observation[0].astimezone(UTC) if observation else None,
            last_price_change=last_change,
        )
        await change_cache.cache_page(key, page)
        return page
