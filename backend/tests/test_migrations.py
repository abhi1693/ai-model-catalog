"""Run the same migrations as Compose against the isolated test schema."""

import json
import os
import subprocess
from pathlib import Path

import psycopg
import pytest


def test_migration_can_repeat_without_losing_rows() -> None:
    command = ["uv", "run", "--locked", "alembic"]
    root = Path(__file__).resolve().parents[1]
    subprocess.run([*command, "upgrade", "head"], cwd=root, check=True)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""INSERT INTO snapshots (category,name,checked_at,payload)
                      VALUES ('directory','example',now(),'{}')""")
    result = subprocess.run(
        [*command, "upgrade", "head"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    started, finished = [json.loads(line) for line in result.stdout.splitlines()]
    assert started["event"] == "migration.started"
    assert finished["event"] == "migration.finished"
    assert finished["service"] == "migrate"
    assert finished["revision"] == finished["previous"] and finished["revision"]
    assert finished["duration_ms"] > 0
    assert os.environ["DATABASE_URL"] not in result.stdout
    subprocess.run([*command, "check"], cwd=root, check=True)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert list(db.execute("SELECT name FROM snapshots")) == [("example",)]


def test_downgrade_and_recreate_in_temporary_schema() -> None:
    from alembic import command
    from alembic.config import Config

    from tests.postgres import migrate

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        assert list(db.execute("SELECT current_schema() LIKE 'test_%'")) == [(True,)]
        command.downgrade(config, "base")
        assert list(db.execute("SELECT to_regclass('listings')")) == [(None,)]
        migrate()
        assert list(db.execute("SELECT to_regclass('listings')")) == [("listings",)]


def test_first_schema_is_relational_and_search_upgrade_keeps_populated_catalog() -> (
    None
):
    import asyncio

    from alembic import command
    from alembic.config import Config

    from catalog.database import close_database
    from catalog.schemas.catalog import ModelMetadata, ProviderInfo, Route
    from catalog.schemas.changes import ChangeQuery
    from catalog.services.catalog_store import publish, read_catalog
    from catalog.services.history import History
    from tests.test_changes import START, URL, book, sample

    model = sample()
    model.canonical_id = "lab/example"
    model.routes = [Route(id="region", region="us", source=URL, tariff=model.tariff)]
    catalog = book(model, sample("42", key="other"))
    catalog.provider_info["alpha"] = ProviderInfo(id="alpha", name="Alpha")
    catalog.metadata["lab/example"] = ModelMetadata(id="lab/example", name="Example")
    catalog.metadata["lab/example"]._source_url = URL

    async def seed() -> None:
        await publish(catalog)
        await History().record(catalog, START)
        await close_database()

    async def check() -> None:
        assert (await read_catalog(None))[1] == catalog
        page = await History().read(ChangeQuery(provider="alpha", upstream_id="other"))
        assert page.first_observed_at == START and page.items == []
        await close_database()

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.downgrade(config, "base")
    command.upgrade(config, "base+1")
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute(
            "SELECT to_regclass('models'), to_regclass('providers')"
        ).fetchone() == ("models", "providers")
    asyncio.run(seed())
    command.upgrade(config, "head")
    asyncio.run(check())


def test_invalid_database_logs_migration_failure_without_the_connection_string(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.exc import ArgumentError

    monkeypatch.setenv("DATABASE_URL", "private-connection")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with pytest.raises(ArgumentError):
        command.upgrade(config, "head")
    output = capsys.readouterr()
    first, failed = [json.loads(line) for line in output.out.splitlines()]
    assert first["event"] == "migration.started"
    assert failed["event"] == "migration.failed"
    assert failed["level"] == "ERROR"
    assert "private-connection" not in output.out + output.err
