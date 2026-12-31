"""Exercise the real async client against an isolated RESP endpoint."""

import asyncio
from datetime import timedelta

import pytest

from catalog.schemas.changes import ChangeQuery
from catalog.services import change_cache
from catalog.services.history import History
from tests.test_changes import START, book, sample


@pytest.mark.anyio
@pytest.mark.parametrize("sentinel", [False, True])
async def test_valkey_pages_follow_postgres_and_survive_cache_loss(
    monkeypatch: pytest.MonkeyPatch,
    sentinel: bool,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("DEBUG", logger="catalog")
    cache: dict[bytes, bytes] = {}
    hits: list[bytes] = []
    unavailable = False
    clock = 100.0
    monkeypatch.setattr(change_cache, "monotonic", lambda: clock)

    async def respond(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        while line := await reader.readline():
            parts = []
            for _ in range(int(line[1:])):
                size = int((await reader.readline())[1:])
                parts.append((await reader.readexactly(size + 2))[:-2])
            command, key, *args = parts
            reply = b"+OK\r\n"
            if command.upper() == b"SENTINEL":
                assert key.upper() == b"MASTERS"
                fields = [
                    "name",
                    "catalog",
                    "ip",
                    "127.0.0.1",
                    "port",
                    str(port),
                    "flags",
                    "master",
                    "num-other-sentinels",
                    "0",
                ]
                reply = b"*1\r\n*10\r\n" + b"".join(
                    f"${len(item)}\r\n{item}\r\n".encode() for item in fields
                )
            if command.upper() == b"GET":
                reply = b"$-1\r\n"
                if unavailable:
                    reply = b"-ERR private-upstream-error\r\n"
                elif key in cache:
                    hits.append(key)
                    data = cache[key]
                    reply = f"${len(data)}\r\n".encode() + data + b"\r\n"
            if command.upper() == b"SET":
                assert args[1].upper() == b"EX"
                cache[key] = args[0]
            writer.write(reply)
            await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(respond, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    if sentinel:
        monkeypatch.setenv("VALKEY_SENTINELS", f"127.0.0.1:{port}")
        monkeypatch.setenv("VALKEY_SENTINEL_MASTER", "catalog")
    else:
        monkeypatch.setenv("VALKEY_URL", f"valkey://127.0.0.1:{port}/0")
    async with server:
        history = History()
        await history.record(book(sample()), START)
        query = ChangeQuery()
        assert not (await history.read(query)).items
        assert not (await history.read(query)).items
        assert len(hits) == 1
        cache[hits[0]] = b"invalid"
        assert not (await history.read(query)).items
        await History().record(book(sample("1")), START + timedelta(hours=1))
        assert (await history.read(query)).latest_id == 1
        assert not (await history.read(ChangeQuery(kind="listed"))).items
        assert len(cache) == 3
        unavailable = True
        assert (await history.read(query)).latest_id == 1
        unavailable = False
        clock += 10
        assert (await history.read(query)).latest_id == 1
        assert "cache.recovered" in caplog.messages

        await change_cache.close_cache()
    assert (await history.read(query)).latest_id == 1
    await change_cache.close_cache()
    for name in ("hit", "miss", "stored", "invalid", "unavailable"):
        assert f"cache.{name}" in caplog.messages
    assert "private-upstream-error" not in caplog.text
    assert "catalog:changes" not in caplog.text
    assert "127.0.0.1" not in caplog.text


@pytest.mark.anyio
async def test_invalid_sentinel_settings_cannot_block_postgres(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VALKEY_SENTINELS", "/invalid")
    history = History()
    await history.record(book(sample()), START)
    await history.record(book(sample("1")), START + timedelta(hours=1))
    assert (await history.read(ChangeQuery())).latest_id == 1
    await change_cache.close_cache()
    monkeypatch.setenv("VALKEY_SENTINEL_MASTER", "catalog")
    assert (await history.read(ChangeQuery())).latest_id == 1
    await change_cache.close_cache()


@pytest.mark.anyio
async def test_slow_cache_releases_database_and_backs_off_until_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy.pool import QueuePool

    from catalog.database import database

    history = History()
    await history.record(book(sample()), START)
    pool = (await database()).sync_engine.pool
    assert isinstance(pool, QueuePool)
    checked_out: list[int] = []
    clock = 100.0
    monkeypatch.setattr(change_cache, "monotonic", lambda: clock)

    async def stall(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        checked_out.append(pool.checkedout())
        await reader.read()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(stall, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setenv("VALKEY_URL", f"valkey://127.0.0.1:{port}/0")
    try:
        async with server:
            query = ChangeQuery()
            assert not (await history.read(query)).items
            assert checked_out == [0]
            await history.record(book(sample("1")), START + timedelta(hours=1))
            assert (await history.read(query)).latest_id == 1
            assert checked_out == [0]
            clock += 10
            assert (await history.read(query)).latest_id == 1
            assert checked_out == [0, 0]
    finally:
        await change_cache.close_cache()
