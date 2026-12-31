"""Run PostgreSQL schema changes under a transaction-scoped advisory lock."""

import asyncio
import logging
from time import monotonic

from alembic import context
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel

from catalog.console import console, elapsed_ms, log
from catalog.database import database_url


def migrate(connection: Connection) -> tuple[str | None, str | None]:
    connection.execute(text("SELECT pg_advisory_xact_lock(8130001)"))
    context.configure(connection=connection, target_metadata=SQLModel.metadata)
    migration = context.get_context()
    previous = migration.get_current_revision()
    with context.begin_transaction():
        context.run_migrations()
    return previous, migration.get_current_revision()


async def run() -> tuple[str | None, str | None]:
    engine = create_async_engine(
        database_url(), poolclass=NullPool, hide_parameters=True
    )
    try:
        async with engine.begin() as connection:
            return await connection.run_sync(migrate)
    finally:
        await engine.dispose()


with console("migrate"):
    started = monotonic()
    log("migration.started")
    try:
        previous, revision = asyncio.run(run())
    except Exception as exc:
        log(
            "migration.failed",
            level=logging.ERROR,
            error=type(exc).__name__,
            duration_ms=elapsed_ms(started),
        )
        raise
    log(
        "migration.finished",
        previous=previous,
        revision=revision,
        duration_ms=elapsed_ms(started),
    )
