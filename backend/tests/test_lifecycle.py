from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from catalog.schemas.catalog import Catalog, Offering, Source
from catalog.services.discovery import replacements
from catalog.services.history import History
from catalog.sources import openrouter
from catalog.sources.registry import SourceRegistry
from tests.test_sources import model, read

DIRECTORY = "https://directory.example/list"
END = date(2027, 1, 6)


async def directory(
    _client: httpx.AsyncClient, _path: Path, _direct: frozenset[str]
) -> Catalog:
    return Catalog(
        sources=[Source(name="Directory", url=DIRECTORY, checked_at=None, stale=False)],
        models=[
            model(provider, "2", DIRECTORY) for provider in ("openrouter", "other")
        ],
    )


def refresh_router(
    path: Path, *rows: openrouter.Model, include_directory: bool = True
) -> Catalog:
    return read(
        path,
        SourceRegistry(
            providers=(openrouter.feed,),
            directories=(directory,) if include_directory else (),
        ),
        {
            openrouter.URL: httpx.Response(
                200, json={"data": [*rows, {"id": "org/another", "name": "Another"}]}
            )
        },
    )


def router(catalog: Catalog) -> Offering:
    return next(
        m
        for m in catalog.models
        if m.provider == "openrouter" and m.upstream_id == "org/shared"
    )


def test_direct_notice_outlives_listing_and_is_scoped_to_source(tmp_path: Path) -> None:
    row = openrouter.Model(
        id="org/shared", name="Shared", expiration_date=END.isoformat()
    )
    first = refresh_router(tmp_path, row)
    assert router(first).retirement == END
    assert len(refresh_router(tmp_path, include_directory=False).models) == 1
    second = refresh_router(tmp_path)
    retained = router(second)
    assert retained.source == DIRECTORY and retained.notice_source == openrouter.URL
    assert retained.retirement == END and retained.status == "deprecated"
    assert retained.notice_last_seen == first.sources[0].checked_at
    assert retained.notice_retained
    info = replacements(second, retained.provider, retained.upstream_id)
    assert info.notice_retained and info.notice_last_seen == retained.notice_last_seen
    assert next(m for m in second.models if m.provider == "other").retirement is None
    bad = read(
        tmp_path,
        SourceRegistry(providers=(openrouter.feed,), directories=(directory,)),
        {openrouter.URL: httpx.Response(503)},
    )
    assert bad.sources[0].stale and router(bad) == retained
    row.pop("expiration_date")
    assert router(refresh_router(tmp_path, row)).retirement == END
    row["expiration_date"] = "2027-02-01"
    updated = router(refresh_router(tmp_path, row))
    assert updated.retirement == date(2027, 2, 1)
    assert not updated.notice_retained and updated.notice_last_seen is None
    row["expiration_date"] = None
    assert router(refresh_router(tmp_path, row)).retirement is None
    assert router(refresh_router(tmp_path)).notice_source is None


def test_recover_displaced_direct_retirement_from_history_once(tmp_path: Path) -> None:
    store = History(tmp_path)
    source = model("openrouter", "2", openrouter.URL)
    source.status = "deprecated"
    source.retirement = END
    source.notice_source = openrouter.URL
    source.replacements = ["org/next"]
    original = Catalog(models=[source], sources=[])
    store.record(original, datetime(2027, 1, 1, tzinfo=UTC))
    original.models = [model("openrouter", "2", DIRECTORY)]
    store.record(original, datetime(2027, 1, 2, tzinfo=UTC))
    restored = router(refresh_router(tmp_path))
    assert restored.retirement == END and restored.replacements == ["org/next"]
    assert restored.notice_retained and restored.notice_last_seen is None
    assert restored.notice_source == openrouter.URL
    refresh_router(
        tmp_path, openrouter.Model(id="org/shared", name="Shared", expiration_date=None)
    )
    assert router(refresh_router(tmp_path)).retirement is None


def test_notice_retention_survives_page_rotation(tmp_path: Path) -> None:
    from dataclasses import replace

    from catalog.schemas.snapshots import Notice
    from tests.test_sources import NOTICE, NOTICES, directory as new_directory

    feed = replace(
        NOTICES, parse=lambda key: {key: Notice(retirement=END, replacements=["next"])}
    )
    registry = SourceRegistry(directories=(new_directory,), notices=(feed,))
    first = read(tmp_path, registry, {NOTICE: httpx.Response(200, text="org/shared")})
    next_page = read(
        tmp_path, registry, {NOTICE: httpx.Response(200, text="org/other")}
    )
    entry, other = next_page.models
    assert entry.retirement == END and entry.notice_source == NOTICE
    assert entry.notice_last_seen == first.sources[-1].checked_at
    assert entry.replacements == ["next"] and not other.retirement


def test_expiry_on_a_parsed_listing_and_on_an_old_snapshot(tmp_path: Path) -> None:
    from catalog.schemas.snapshots import Receipt, Snapshot
    from catalog.sources.cache import save

    dated = openrouter.parse(
        {
            "data": [
                {
                    "id": "org/shared",
                    "name": "Shared",
                    "expiration_date": END.isoformat(),
                },
                {"id": "org/other", "name": "Other"},
            ]
        }
    )
    assert dated[0].retirement == END and dated[0].status == "deprecated"
    prior = datetime(2027, 1, 1, tzinfo=UTC)
    save(
        tmp_path / "tariffs" / "OpenRouter.json",
        Snapshot(
            models=dated,
            checked_at=prior,
            receipt=Receipt(
                revision=1,
                source_url=openrouter.URL,
                request_url=openrouter.URL,
                etag="old",
            ),
        ),
    )
    failed = read(
        tmp_path,
        SourceRegistry(providers=(openrouter.feed,)),
        {openrouter.URL: httpx.Response(304)},
    )
    assert failed.sources[0].stale and router(failed).retirement == END
    actual = router(refresh_router(tmp_path))
    assert actual.notice_last_seen == prior and actual.retirement == END


def test_new_undated_notice_preserves_confirmed_date_and_updates_replacement(
    tmp_path: Path,
) -> None:
    from dataclasses import replace

    from catalog.schemas.snapshots import Notice
    from tests.test_sources import NOTICE, NOTICES, directory as new_directory

    def collect(notice: Notice) -> Catalog:
        feed = replace(NOTICES, parse=lambda _: {"org/shared": notice})
        registry = SourceRegistry(directories=(new_directory,), notices=(feed,))
        return read(tmp_path, registry, {NOTICE: httpx.Response(200, text="verified")})

    first = collect(Notice(retirement=END))
    later = collect(Notice(status="retired", replacements=["current"])).models[0]
    assert later.status == "retired" and later.retirement == END
    assert (
        later.replacements == ["current"]
        and later.notice_last_seen == first.sources[-1].checked_at
    )


def test_unreadable_history_cannot_prevent_a_verified_notice_refresh(
    tmp_path: Path,
) -> None:
    history = History(tmp_path)
    damaged = b"invalid history"
    history.file.write_bytes(damaged)
    model_after = router(
        refresh_router(
            tmp_path,
            {"id": "org/shared", "name": "Example", "expiration_date": END.isoformat()},
        )
    )
    assert model_after.retirement == END
    assert history.file.read_bytes() == damaged
