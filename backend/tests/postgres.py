"""Disposable PostgreSQL for pytest and the fixture-backed browser server."""

import os
import subprocess
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.types.json import Jsonb
from sqlalchemy import URL, make_url


@contextmanager
def postgres() -> Iterator[URL]:
    if target := os.getenv("CATALOG_TEST_DATABASE_URL"):
        # Reuse a development server without migrating or seeding its own database.
        name = "catalog_test_" + uuid4().hex
        identifier = sql.Identifier(name)
        with psycopg.connect(target, autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(identifier))
            try:
                yield make_url(target).set(database=name)
            finally:
                admin.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(identifier)
                )
        return
    binaries = Path(
        subprocess.check_output(["pg_config", "--bindir"], text=True).strip()
    )
    with TemporaryDirectory() as directory:
        data = Path(directory) / "data"
        subprocess.run(
            [
                binaries / "initdb",
                "-D",
                data,
                "-U",
                "catalog",
                "-A",
                "trust",
                "--no-sync",
                "--locale=C",
                "-E",
                "UTF8",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        ctl = [str(binaries / "pg_ctl"), "-D", str(data), "-w"]
        subprocess.run(
            [
                *ctl,
                "-l",
                str(data / "log"),
                "-o",
                f"-F -c listen_addresses='' -k {directory}",
                "start",
            ],
            check=True,
        )
        try:
            yield URL.create(
                "postgresql",
                username="catalog",
                database="postgres",
                query={"host": directory},
            )
        finally:
            subprocess.run([*ctl, "-m", "immediate", "stop"], check=True)


def migrate() -> None:
    command.upgrade(
        Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head"
    )


def execute(statement: str) -> None:
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute(sql.SQL(statement))


def corrections(*rules: Mapping[str, object]) -> None:
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("DELETE FROM corrections")
        for rule in rules:
            db.execute(
                """INSERT INTO corrections (provider, upstream_id, mode, reviewed, expires, source, reason, tariff)
                VALUES (%(provider)s, %(upstream_id)s, %(mode)s, %(reviewed)s, %(expires)s, %(source)s, %(reason)s, %(tariff)s)""",
                {**rule, "tariff": Jsonb(rule["tariff"])},
            )
