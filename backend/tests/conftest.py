import asyncio
import os
from collections.abc import Iterator
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import URL

from catalog.database import close_database
from tests.postgres import migrate, postgres

pytest_plugins = ["tests.test_rich"]


@pytest.fixture(autouse=True)
def isolate_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must not contact an operator's collector or open a configured port."""
    monkeypatch.delenv("CATALOG_LOG_LEVEL", raising=False)
    monkeypatch.delenv("CATALOG_LOG_FORMAT", raising=False)
    monkeypatch.delenv("CATALOG_LOG_FIELDS", raising=False)
    monkeypatch.delenv("CATALOG_LOG_OMIT_FIELDS", raising=False)
    monkeypatch.delenv("CATALOG_CF_TRUSTED_PROXIES", raising=False)
    for name in tuple(os.environ):
        if name.startswith(("OTEL_", "VALKEY_", "CATALOG_RATE_LIMIT_")):
            monkeypatch.delenv(name)


@pytest.fixture
def repeated_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let export tests compare six snapshots without waiting for a refill."""
    monkeypatch.setenv("CATALOG_RATE_LIMIT_DOWNLOAD_BURST", "6")
    monkeypatch.setenv("CATALOG_RATE_LIMIT_GLOBAL_DOWNLOAD_BURST", "6")


@pytest.fixture(scope="session")
def server() -> Iterator[URL]:
    with postgres() as url:
        yield url


@pytest.fixture(autouse=True)
def isolated_database(server: URL, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    schema = "test_" + uuid4().hex
    with psycopg.connect(
        server.render_as_string(hide_password=False), autocommit=True
    ) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        url = server.update_query_dict({"options": f"-csearch_path={schema}"})
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        try:
            migrate()
            yield
        finally:
            asyncio.run(close_database())
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
