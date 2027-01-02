"""Operator selections, source boundaries and shared scheduling."""

import asyncio
import json
from datetime import datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from catalog.api import application as api
from catalog.services.catalog_store import publish, read_catalog
from catalog.services.refresh import refresh
from tests import startup
from tests.test_rich import Remote, provider


@pytest.mark.anyio
async def test_combined_sync_checks_only_selected_shards_and_exact_models(
    remote: Remote,
) -> None:
    items, requests, state = remote
    old = provider("special", "decision")["models"]["org/model"]
    old["id"] = "other/model"
    items["special"]["models"]["other/model"] = old
    prior = await refresh(startup.transport)
    await publish(prior)
    revision, baseline, _ = await read_catalog(None)
    assert baseline
    requests.clear()
    items["special"]["models"]["other/model"]["name"] = "Do not import"
    items["special"]["models"]["org/model"]["name"] = "Selected"
    items["alpha"] = provider(price="3")
    items["openai-codex"] = provider("openai-codex", price="25")
    state["version"] = "new"

    from catalog.sources.selection import Selection

    scope = Selection(
        providers=frozenset({"alpha"}), models=frozenset({("special", "org/model")})
    )
    result = await refresh(startup.transport, selection=scope)
    assert sorted(r.url.path.rsplit("/", 1)[-1] for r in requests) == [
        "alpha.json",
        "index.json",
        "special.json",
    ]
    assert len(result.models) == 4
    rows = {(m.provider, m.upstream_id): m for m in result.models}
    assert rows["special", "other/model"].name == "Example"
    assert rows["special", "org/model"].name == "Selected"
    assert rows["openai-codex", "org/model"] == next(
        m for m in baseline.models if m.provider == "openai-codex"
    )
    prices = rows["alpha", "org/model"].prices
    assert prices and prices.input == Decimal(3)
    assert result.metadata == baseline.metadata
    assert result.sources == baseline.sources
    await publish(result)
    revision, latest, _ = await read_catalog(None)
    requests.clear()
    state["corrupt"] = True
    items["alpha"] = provider(price="123")
    state["version"] = "corrupt"
    with pytest.raises(ValueError, match="verify"):
        await refresh(startup.transport, selection=scope)
    assert (await read_catalog(None))[:2] == (revision, latest)


@pytest.mark.anyio
async def test_model_sync_requires_an_exact_provider_and_cannot_publish_an_empty_match(
    remote: Remote,
) -> None:
    from catalog.sources.selection import Selection

    prior = await refresh(startup.transport)
    await publish(prior)
    revision, baseline, _ = await read_catalog(None)
    assert baseline
    for scope in (
        Selection(models=frozenset({("alpha", "missing")})),
        Selection(providers=frozenset({"missing"})),
    ):
        with pytest.raises(ValueError, match="Unknown"):
            await refresh(startup.transport, selection=scope)
        assert (await read_catalog(None))[:2] == (revision, baseline)


@pytest.mark.anyio
async def test_direct_selection_uses_own_feed_and_does_not_contact_unrelated_providers() -> (
    None
):
    from catalog.sources.selection import Selection

    requests: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.host)
        if request.url.host == "api.cerebras.ai":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "vendor/a", "name": "Exact"},
                        {"id": "b", "name": "Second"},
                    ]
                },
            )
        return httpx.Response(503)

    scoped = Selection(models=frozenset({("cerebras", "vendor/a")}))
    result = await refresh(httpx.MockTransport(handle), selection=scoped)
    assert {m.upstream_id for m in result.models} == {"vendor/a"}
    assert set(requests) <= {"models.dev", "api.cerebras.ai"}
    assert "api.cerebras.ai" in requests
    assert len(requests) <= 2


@pytest.mark.anyio
async def test_two_schedulers_and_a_warm_restart_skip_providers_that_are_not_due(
    remote: Remote,
) -> None:
    from catalog.services.sync import scheduled

    _, requests, _ = remote

    async def tick() -> None:
        async with scheduled() as run:
            if run:
                result = await refresh(startup.transport, selection=run.selection)
                await publish(result)
                run.completed(result)

    await asyncio.gather(tick(), tick())
    assert (
        len(
            [
                r
                for r in requests
                if r.url.host == "models.dev" and r.url.path.endswith("/index.json")
            ]
        )
        == 1
    )
    requests.clear()
    await tick()
    assert not requests


@pytest.mark.anyio
async def test_operator_can_view_change_pause_and_restore_a_schedule(
    remote: Remote, capsys: pytest.CaptureFixture[str]
) -> None:
    from catalog.__main__ import command
    from catalog.services.sync import scheduled
    from tests.postgres import execute

    _, requests, _ = remote
    await command(["sync", "--all"], transport=startup.transport)
    capsys.readouterr()
    requests.clear()
    await command(["schedule", "set", "--provider", "alpha", "--every", "45m"])
    await command(["schedule", "set", "--provider", "special", "--pause"])
    await command(["schedule", "set", "--source", "references", "--every", "2d"])
    capsys.readouterr()
    await command(["schedule", "list", "--json"])
    listing = {r["target"]: r for r in json.loads(capsys.readouterr().out)}
    assert listing["alpha"]["interval_seconds"] == 2700
    assert listing["special"]["paused"] is True
    assert listing["@references"]["interval_seconds"] == 172800
    assert listing["@directory"]["last_run_at"]
    assert len({row["next_run_at"] for row in listing.values()}) > 5
    execute(
        "UPDATE sync_schedules SET next_run_at=now() WHERE target in ('alpha','special')"
    )
    async with scheduled() as run:
        assert run and run.selection
        assert run.selection.owners == {"alpha"}
        result = await refresh(startup.transport, selection=run.selection)
        run.completed(result)
    assert [r.url.path.rsplit("/", 1)[-1] for r in requests] == ["index.json"]
    await command(["schedule", "set", "--provider", "special", "--resume"])
    await command(
        [
            "schedule",
            "reset",
            "--provider",
            "alpha",
            "--provider",
            "special",
            "--source",
            "references",
        ]
    )
    capsys.readouterr()
    await command(["schedule", "list", "--provider", "alpha", "--json"])
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1 and rows[0]["inherited"] and not rows[0]["paused"]
    with pytest.raises(ValueError, match="Unknown"):
        await command(["schedule", "set", "--provider", "nobody", "--pause"])


@pytest.mark.anyio
async def test_cli_combines_model_and_provider_without_resetting_other_deadlines(
    remote: Remote, capsys: pytest.CaptureFixture[str]
) -> None:
    from catalog.__main__ import command

    items, requests, state = remote
    await command(["sync", "--all"], transport=startup.transport)
    requests.clear()
    items["alpha"]["models"]["org/model"]["name"] = "From CLI"
    state["version"] = "next"
    await command(
        ["sync", "--provider", "special", "--model", "alpha/org/model"],
        transport=startup.transport,
    )
    assert sorted(r.url.path.rsplit("/", 1)[-1] for r in requests) == [
        "alpha.json",
        "index.json",
    ]
    _, result, _ = await read_catalog(None)
    assert (
        result
        and next(m for m in result.models if m.provider == "alpha").name == "From CLI"
    )
    output = capsys.readouterr()
    assert output.out == ""
    events = [json.loads(line) for line in output.err.splitlines()]
    assert [
        row["listings"] for row in events if row["event"] == "refresh.finished"
    ] == [len(result.models)] * 2
    for args in (
        ["sync"],
        ["sync", "--model", "oops"],
        ["sync", "--all", "--provider", "alpha"],
        ["schedule", "set", "--every", "0m", "--provider", "alpha"],
    ):
        with pytest.raises(SystemExit):
            await command(args, transport=startup.transport)


@pytest.mark.anyio
async def test_warm_api_workers_do_not_each_download_the_catalog(
    remote: Remote,
) -> None:
    from tests.postgres import execute

    _, requests, _ = remote
    await startup.synchronize()
    assert requests
    requests.clear()
    execute("UPDATE sync_schedules SET next_run_at=now()")
    for _ in range(2):
        async with api.lifespan(api.app):
            assert (await api.readiness()).status_code == 200
            assert not requests


@pytest.mark.anyio
async def test_selected_sync_does_not_decode_the_entire_directory(
    remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    from catalog.sources.models_dev import directory
    from catalog.sources.selection import Selection

    _, requests, _ = remote
    await publish(await refresh(startup.transport))
    requests.clear()

    async def unexpected() -> None:
        raise AssertionError("Loaded the entire directory to verify a single provider")

    monkeypatch.setattr(directory, "load_cached", unexpected)
    selected = await refresh(
        startup.transport, selection=Selection(providers=frozenset({"alpha"}))
    )
    assert selected.models
    assert [r.url.path.rsplit("/", 1)[-1] for r in requests] == ["index.json"]


def run_time(value: str | None) -> datetime:
    assert value is not None
    return datetime.fromisoformat(value)


@pytest.mark.anyio
async def test_schedule_reports_independent_outcomes_and_preserves_manual_deadlines(
    remote: Remote,
) -> None:
    from catalog.__main__ import command
    from catalog.services.sync import view

    await command(["sync", "--all"], transport=startup.transport)
    rows = {r["target"]: r for r in await view(set())}
    assert rows["@directory"]["last_result"] == "completed"
    assert rows["@references"]["last_result"] == "failed"
    assert rows["cerebras"]["last_result"] == "failed"
    assert rows["alpha"]["inherited"] is True
    await command(["schedule", "set", "--provider", "alpha", "--every", "2h"])

    expected = run_time((await view({"alpha"}))[0]["next_run_at"])
    await command(["sync", "--model", "alpha/org/model"], transport=startup.transport)
    assert run_time((await view({"alpha"}))[0]["next_run_at"]) == expected
    await command(["sync", "--provider", "alpha"], transport=startup.transport)
    row = (await view({"alpha"}))[0]
    assert row["last_result"] == "completed"
    last = run_time(row["last_run_at"])
    assert run_time(row["next_run_at"]) - last == timedelta(hours=2)


@pytest.mark.anyio
async def test_pausing_an_inherited_provider_excludes_it_from_later_directory_updates(
    remote: Remote,
) -> None:
    from catalog.__main__ import command
    from catalog.services.sync import scheduled
    from tests.postgres import execute

    items, requests, state = remote
    await command(["sync", "--all"], transport=startup.transport)
    await command(["schedule", "set", "--provider", "alpha", "--pause"])
    requests.clear()
    items["alpha"]["models"]["org/model"]["name"] = "Paused"
    items["special"]["models"]["org/model"]["name"] = "Fresh"
    state["version"] = "next"
    execute("UPDATE sync_schedules SET next_run_at=now() WHERE target='@directory'")
    async with scheduled() as run:
        assert run and run.selection
        updated = await refresh(startup.transport, selection=run.selection)
        run.completed(updated)
    names = {m.provider: m.name for m in updated.models}
    assert names["alpha"] == "Example"
    assert names["special"] == "Fresh"
    assert not any("alpha.json" in r.url.path for r in requests)


@pytest.mark.anyio
async def test_shared_directory_time_advances_only_after_each_provider_is_checked(
    remote: Remote,
) -> None:
    from catalog.sources.models_dev.endpoints import CATALOG
    from catalog.sources.selection import Selection

    initial = await refresh(startup.transport)
    await publish(initial)
    original = next(s for s in initial.sources if s.url == CATALOG)
    assert original.checked_at
    for owner in ("alpha", "special", "openai-codex"):
        data = await refresh(
            startup.transport, selection=Selection(providers=frozenset({owner}))
        )
        await publish(data)
        _, loaded, _ = await read_catalog(None)
        assert loaded
        current = next(s for s in loaded.sources if s.url == CATALOG)
        if owner == "openai-codex":
            assert current.checked_at and current.checked_at > original.checked_at
        else:
            assert current.checked_at == original.checked_at


@pytest.mark.anyio
async def test_staggered_retries_and_custom_interval_use_utc_in_operator_output(
    remote: Remote,
) -> None:
    from catalog.__main__ import command
    from catalog.services.sync import view

    await command(["schedule", "set", "--provider", "cerebras", "--every", "4h"])
    await command(["sync", "--all"], transport=startup.transport)
    results = await view(set())
    failed = [r for r in results if r["last_result"] == "failed" and not r["inherited"]]
    assert len({r["next_run_at"] for r in failed}) > 3
    for row in failed:
        last = run_time(row["last_run_at"])
        upcoming = run_time(row["next_run_at"])
        assert last.utcoffset() == upcoming.utcoffset() == timedelta()
        if row["target"] == "cerebras":
            assert upcoming - last == timedelta(hours=4)


def test_unavailable_comparison_keeps_previous_evidence_and_check_time() -> None:
    from catalog.schemas.catalog import Catalog, Source
    from catalog.schemas.pricing import PriceEvidence
    from catalog.services.partial import combine
    from catalog.sources.registry import DEFAULT_SOURCES
    from catalog.sources.selection import Selection
    from tests.test_changes import START, book, sample

    original = book(sample("2"))
    name = DEFAULT_SOURCES.comparisons[0].name
    url = "https://example.org/comparison"
    original.sources.append(Source(name=name, url=url, checked_at=START, stale=False))
    evidence = PriceEvidence(
        source=url, input=Decimal(2), output=Decimal(5), differences=[]
    )
    original.models[0].comparisons = [evidence]
    failed = Source(name=name, url=url, checked_at=None, stale=True)
    updated = combine(
        original,
        Catalog(sources=[], models=[]),
        Selection(references=True),
        DEFAULT_SOURCES,
        [(failed, None)],
    )
    assert updated.models[0].comparisons == [evidence]
    assert updated.sources[-1].stale
    assert updated.sources[-1].checked_at == START
    assert original.models[0].comparisons == [evidence]


@pytest.mark.anyio
async def test_corrupt_scheduled_shard_does_not_block_a_healthy_provider(
    remote: Remote,
) -> None:
    from catalog.services.history import changed_states
    from catalog.services.sync import Run
    from catalog.sources.models_dev.endpoints import CATALOG
    from catalog.sources.selection import Selection

    items, _, state = remote
    prior = await refresh(startup.transport)
    await publish(prior)
    original = next(s for s in prior.sources if s.url == CATALOG)
    items["alpha"] = provider(price="5")
    items["special"]["models"]["org/model"]["name"] = "Bad data"
    state["version"] = "new"

    async def handle(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/special.json"):
            return httpx.Response(200, content=b"{}")
        assert startup.transport
        return await startup.transport.handle_async_request(req)

    active = frozenset({"special", "alpha"})
    scope = Selection(providers=active, independent=active)
    run = Run(scope)
    updated = await refresh(httpx.MockTransport(handle), selection=scope, report=run)
    run.completed(updated)
    models = {m.provider: m for m in updated.models}
    price = models["alpha"].prices
    assert price and price.input == Decimal(5)
    assert models["special"].name == "Example"
    assert run.outcome("alpha") == "completed"
    assert run.outcome("special") == "failed"
    source = next(s for s in updated.sources if s.url == CATALOG)
    assert source.stale and source.checked_at == original.checked_at
    await publish(updated)
    _, persisted, _ = await read_catalog(None)
    assert persisted
    verified = changed_states(persisted, {})
    assert ("alpha", "org/model") in verified
    assert ("special", "org/model") not in verified
    # The same persisted receipt drives model and provider reads after a restart.
    async with api.lifespan(api.app):
        good = await api.model("alpha", "org/model")
        bad = await api.get_provider("special")
        directory = next(s for s in good.sources if s.url == CATALOG)
        assert directory.origin == "third_party" and not directory.stale
        assert directory.checked_at and original.checked_at
        assert directory.checked_at > original.checked_at
        failed = next(s for s in bad.sources if s.url == CATALOG)
        assert failed.stale and failed.checked_at == original.checked_at
        assert "provider_checks" not in good.model_dump_json()
        mixed = await (await api.publication()).compare(
            ["alpha/org/model", "special/org/model"]
        )
        combined = next(s for s in mixed.sources if s.url == CATALOG)
        assert combined.stale and combined.checked_at == original.checked_at
    repaired = await refresh(
        startup.transport, selection=Selection(providers=frozenset({"special"}))
    )
    assert not next(s for s in repaired.sources if s.url == CATALOG).stale


@pytest.mark.anyio
async def test_cli_explains_contention_and_rejects_ambiguous_arguments(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import sys

    from catalog.__main__ import main, parse
    from catalog.services.sync import scheduled

    for args in (
        ["sync"],
        ["sync", "--model", "loose"],
        ["sync", "--provider", "not a provider"],
        ["sync", "--all", "--model", "alpha/foo"],
        ["schedule", "set", "--pause"],
        ["schedule", "set", "--provider", "alpha"],
        ["schedule", "set", "--source", "directory", "--every", "31d"],
    ):
        with pytest.raises(SystemExit, match="2"):
            parse(args)
    capsys.readouterr()
    async with scheduled(manual=True):
        monkeypatch.setattr(sys, "argv", ["catalog", "sync", "--all"])
        assert await main() == 1
        message = json.loads(capsys.readouterr().err.splitlines()[-1])
        assert message["event"] == "command.failed"
        assert message["detail"] == "Another catalog sync is running"


@pytest.mark.anyio
async def test_readers_keep_the_old_revision_until_search_and_downloads_are_ready(
    remote: Remote,
) -> None:
    from sqlalchemy import text

    from catalog.__main__ import command
    from catalog.database import database
    from catalog.services.shared_publication import prepare

    items, _, state = remote
    await command(["sync", "--all"], transport=startup.transport)
    previous, _ = await prepare()
    items["alpha"] = provider(price="6")
    state["version"] = "atomic"
    # Pause just the derived table's write, as a slow disk or peer reader
    # might do. The earlier committed revision must stay readable throughout.
    async with (await database()).begin() as db:
        await db.execute(text("LOCK TABLE public_listings IN SHARE MODE"))
        checking = asyncio.create_task(
            command(["sync", "--provider", "alpha"], transport=startup.transport)
        )
        async with asyncio.timeout(8):
            while not await db.scalar(
                text(
                    "SELECT EXISTS(SELECT FROM pg_locks WHERE relation = 'public_listings'::regclass AND NOT granted)"
                )
            ):
                if checking.done():
                    await checking
                    pytest.fail("Provider update did not write its new index")
                await asyncio.sleep(0.02)
        during, _, _ = await read_catalog(None)
    await checking
    assert during == previous.revision
    active, compiled = await prepare()
    assert active.revision != previous.revision
    assert compiled is None


@pytest.mark.anyio
async def test_regular_directory_checks_keep_updating_a_stable_only_baseline() -> None:
    from catalog.sources.models_dev.endpoints import STABLE
    from catalog.sources.registry import DEFAULT_SOURCES
    from catalog.sources.selection import Selection

    price = 1
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if str(request.url) == STABLE:
            return httpx.Response(
                200,
                json={
                    "alpha": {
                        "name": "Alpha",
                        "models": {
                            "abc": {
                                "id": "abc",
                                "name": "Alpha model",
                                "modalities": {"input": ["text"], "output": ["text"]},
                                "cost": {"input": price, "output": 3},
                            }
                        },
                    }
                },
            )
        return httpx.Response(503)

    upstream = httpx.MockTransport(respond)
    initial = await refresh(upstream)
    assert len(initial.models) == 1
    await publish(initial)
    calls.clear()
    price = 2
    selection = Selection(directory=True, independent=DEFAULT_SOURCES.owners)
    result = await refresh(upstream, selection=selection)
    assert STABLE in calls
    assert len(result.models) == 1
    prices = result.models[0].prices
    assert prices is not None and prices.input == Decimal(2)
    assert result.models[0].price_source == STABLE
    calls.clear()
    with pytest.raises(ValueError):
        await refresh(
            upstream, selection=Selection(models=frozenset({("alpha", "abc")}))
        )
    assert STABLE not in calls


@pytest.mark.anyio
async def test_failed_selected_provider_does_not_republish_other_providers(
    remote: Remote,
) -> None:
    from catalog.__main__ import command

    await command(["sync", "--all"], transport=startup.transport)
    revision, _, _ = await read_catalog(None)
    with pytest.raises(ValueError, match="verify"):
        await command(["sync", "--provider", "cerebras"], transport=startup.transport)
    assert revision == (await read_catalog(None))[0]


@pytest.mark.anyio
async def test_scoped_sync_reuses_only_verified_shared_rows(remote: Remote) -> None:
    from unittest.mock import patch

    from catalog.__main__ import command
    from catalog.database import Listing
    from catalog.services import catalog_store
    from catalog.services.catalog_rows import Key
    from tests.postgres import execute

    async def sync_reads() -> list[list[Key] | None]:
        with patch.object(
            catalog_store, "read_rows", wraps=catalog_store.read_rows
        ) as read:
            await command(
                ["sync", "--model", "alpha/org/model"], transport=startup.transport
            )
        return [
            call.args[2] for call in read.await_args_list if call.args[1] is Listing
        ]

    await command(["sync", "--all"], transport=startup.transport)
    assert await sync_reads() == [[], []]

    # One local edit and a valid but misattributed cache record. Neither
    # should be overwritten with stale data during an unrelated sync.
    execute("UPDATE listings SET name='Revised' WHERE provider='special'")
    execute(
        "UPDATE public_listings SET original=(SELECT original FROM public_listings "
        "WHERE provider='alpha') WHERE provider='openai-codex'"
    )
    changed, _ = await sync_reads()
    assert changed is not None
    assert set(changed) == {
        ("special", "org/model"),
        ("openai-codex", "org/model"),
    }
    assert await sync_reads() == [[], []]

    _, saved, _ = await read_catalog(None)
    assert saved
    assert {m.provider: m.name for m in saved.models} == {
        "special": "Revised",
        "alpha": "Example",
        "openai-codex": "Example",
    }


@pytest.mark.anyio
async def test_failed_search_build_rolls_back_listings_and_schedule(
    remote: Remote, caplog: pytest.LogCaptureFixture
) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from catalog.__main__ import command
    from catalog.database import database
    from catalog.services.shared_publication import prepare
    from catalog.services.sync import view

    items, _, state = remote
    await command(["sync", "--all"], transport=startup.transport)
    previous, _ = await prepare()
    deadlines = await view({"alpha"})
    async with (await database()).begin() as db:
        await db.execute(
            text(
                "ALTER TABLE public_listings ADD CONSTRAINT reject_edit "
                "CHECK (body NOT LIKE '%Unpublishable%')"
            )
        )

    items["alpha"]["models"]["org/model"]["name"] = "Unpublishable"
    state["version"] = "reject"
    caplog.set_level("INFO", logger="catalog")
    with pytest.raises(IntegrityError, match="reject_edit"):
        await command(["sync", "--provider", "alpha"], transport=startup.transport)
    assert "catalog.published" not in caplog.messages
    revision, _, _ = await read_catalog(None)
    assert revision == previous.revision
    assert await prepare() == (previous, None)
    assert await view({"alpha"}) == deadlines


def test_shared_freshness_includes_only_contributing_providers_and_preserves_unknowns() -> (
    None
):
    from catalog.schemas.catalog import ProviderChecks
    from catalog.services.discovery import select
    from tests.test_changes import START, book, sample

    alpha = sample()
    beta = alpha.model_copy(update={"provider": "beta"})
    other = alpha.model_copy(update={"provider": "other"})
    catalog = book(alpha, beta, other, stale=True)
    source = catalog.sources[0]
    later = START + timedelta(hours=1)
    checks: ProviderChecks = {
        "alpha": (later, False),
        "beta": (later + timedelta(hours=1), False),
        "other": (START, True),
    }
    catalog.provider_checks[source.name] = checks
    [single] = select(catalog, [beta]).sources
    assert single.checked_at == checks["beta"][0] and not single.stale
    [pair] = select(catalog, [alpha, beta]).sources
    assert pair.checked_at == later and not pair.stale
    assert source.checked_at == START and source.stale
    catalog.provider_checks[source.name]["beta"] = (None, True)
    [unknown] = select(catalog, [alpha, beta]).sources
    assert unknown.checked_at is None and unknown.stale
    catalog.provider_checks[source.name].pop("other")
    assert select(catalog, [other]).sources == [source]
