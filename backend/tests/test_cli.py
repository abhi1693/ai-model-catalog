"""Operator output belongs on stdout and diagnostics on stderr."""

import asyncio
import json
import sys

import pytest

from catalog.__main__ import cli, command, main, parse
from tests import startup
from tests.test_rich import Remote


def streams(capsys: pytest.CaptureFixture[str]) -> tuple[str, str]:
    result = capsys.readouterr()
    return result.out, result.err


@pytest.mark.anyio
async def test_sync_result_and_logs_are_independent(
    remote: Remote, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CATALOG_LOG_LEVEL", "CRITICAL")
    await command(
        ["sync", "--all", "--output", "json", "--log-level", "debug"],
        transport=startup.transport,
    )
    out, err = streams(capsys)
    summary = json.loads(out)
    assert set(summary) == {"listings", "stale_sources", "history_available"}
    assert summary["history_available"] is True and summary["listings"] > 0
    records = [json.loads(line) for line in err.splitlines()]
    assert all(record["service"] == "cli" for record in records)
    assert records[0]["event"] == "command.started" and records[0]["command"] == "sync"
    assert (
        records[-1]["event"] == "command.finished" and records[-1]["duration_ms"] >= 0
    )
    assert any(
        r["event"] == "source.started" and r["level"] == "DEBUG" for r in records
    )
    [refresh] = [r for r in records if r["event"] == "refresh.finished"]
    assert refresh["listings"] == summary["listings"]
    assert refresh["stale_sources"] == summary["stale_sources"]
    assert {r["refresh_id"] for r in records if r["event"] == "source.started"} == {
        refresh["refresh_id"]
    }

    await command(
        ["sync", "--model", "alpha/org/model", "--output", "table"],
        transport=startup.transport,
    )
    out, err = streams(capsys)
    assert not err
    assert "Listings" in out and "Stale sources" in out and "History" in out
    assert out.splitlines()[-1].split() == [
        str(summary["listings"]),
        str(summary["stale_sources"]),
        "available",
    ]


@pytest.mark.anyio
async def test_schedule_formats_and_logging_thresholds(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    base = ["--provider", "anthropic"]
    await command(["schedule", "set", *base, "--every", "3h", "--pause"])
    out, err = streams(capsys)
    assert not out
    started, ready, finished = [json.loads(line) for line in err.splitlines()]
    assert ready["event"] == "database.ready"
    assert started["action"] == "set" and started["command"] == "schedule"
    assert finished["targets"] == 1 and finished["level"] == "INFO"

    await command(
        ["--log-level", "WARNING", "schedule", "list", *base, "--output", "table"]
    )
    out, err = streams(capsys)
    assert not err
    assert "Target" in out and "Next check (UTC)" in out
    assert out.splitlines()[-1].split() == [
        "anthropic",
        "10800",
        "paused",
        "-",
        "-",
        "-",
    ]
    await command(
        ["schedule", "--output", "json", "reset", *base, "--log-level", "error"]
    )
    out, err = streams(capsys)
    assert not err
    [row] = json.loads(out)
    assert row["target"] == "anthropic" and not row["paused"]
    assert row["interval_seconds"] != 10800
    monkeypatch.setenv("CATALOG_LOG_FORMAT", "plain")
    await command(
        [
            "schedule",
            "list",
            "--source",
            "directory",
            "--output",
            "none",
            "--log-level",
            "Info",
        ]
    )
    out, err = streams(capsys)
    assert not out and "INFO cli command.finished" in err and "action=list" in err


@pytest.mark.anyio
async def test_errors_respect_critical_and_keep_stdout_and_credentials_clean(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    options = ["--log-level", "critical", "--output", "json"]
    args = parse(["schedule", "list", "--provider", "private-unknown", *options])
    assert await main(args) == 1
    out, err = streams(capsys)
    assert not out and "private-unknown" not in err
    failure = json.loads(err)
    assert failure["event"] == "command.failed" and failure["level"] == "CRITICAL"
    assert failure["detail"] == "Unknown provider or source"
    monkeypatch.setenv("DATABASE_URL", "invalid-private-connection")
    assert await main(parse(["sync", "--all", *options])) == 1
    out, err = streams(capsys)
    assert not out and "private-connection" not in err
    assert "DATABASE_URL" in json.loads(err)["detail"]


@pytest.mark.parametrize(
    "options",
    [
        ["sync", "--all", "--output", "yaml"],
        ["schedule", "list", "--output", "table", "--json"],
        ["schedule", "list", "--log-level", "verbose"],
        ["worker", "--output", "json"],
        ["scheduler", "--log-level", "verbose"],
    ],
)
def test_cli_rejects_unusable_options(options: list[str]) -> None:
    with pytest.raises(SystemExit, match="2"):
        parse(options)


def test_worker_uses_the_requested_threshold_without_leaking_a_broker_address(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VALKEY_URL", "invalid://private")
    monkeypatch.setattr(sys, "argv", ["catalog", "worker", "--log-level", "critical"])
    assert cli() == 1
    out, err = streams(capsys)
    assert not out and "private" not in err
    assert "Valkey" in json.loads(err)["detail"]


@pytest.mark.anyio
async def test_scheduler_starts_quietly_at_warning(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from catalog.services.sync import scheduled

    async with scheduled(manual=True):
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.2):
                await main(parse(["scheduler", "--log-level", "warning"]))
    assert capsys.readouterr() == ("", "")


@pytest.mark.anyio
async def test_published_result_remains_visible_if_history_cannot_be_saved(
    remote: Remote, capsys: pytest.CaptureFixture[str]
) -> None:
    from tests.postgres import execute

    execute("ALTER TABLE baseline RENAME COLUMN state TO unavailable")
    with pytest.raises(ValueError, match="history could not be recorded"):
        await command(
            ["sync", "--all", "--output", "json", "--log-level", "ERROR"],
            transport=startup.transport,
        )
    out, err = streams(capsys)
    result = json.loads(out)
    assert result["listings"] > 0 and result["history_available"] is False
    failures = [json.loads(line) for line in err.splitlines()]
    assert [entry["event"] for entry in failures] == [
        "history.failed",
        "command.failed",
    ]
    assert "Catalog published" in failures[-1]["detail"]


def test_cli_invocation_uses_table_without_exposing_untrusted_diagnostics(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from catalog.__main__ import failure_detail

    monkeypatch.setattr(
        sys, "argv", ["catalog", "schedule", "list", "--output", "table"]
    )
    assert cli() == 0
    out, err = streams(capsys)
    assert "anthropic" in out and "enabled" in out and "@directory" in out
    assert json.loads(err.splitlines()[-1])["event"] == "command.finished"
    assert "private" not in failure_detail(ValueError("private-upstream-payload"))


@pytest.mark.anyio
async def test_log_field_flags_preserve_stdout_and_do_not_leak_between_commands(
    remote: Remote, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CATALOG_LOG_FIELDS", "timestamp,level,event")
    await command(
        [
            "--log-fields",
            "event, source,refresh_id,event",
            "sync",
            "--all",
            "--omit-log-fields",
            "refresh_id",
            "--output",
            "json",
        ],
        transport=startup.transport,
    )
    out, err = streams(capsys)
    assert json.loads(out)["history_available"] is True
    records = [json.loads(line) for line in err.splitlines()]
    assert records[0] == {"event": "command.started"}
    assert all(row.keys() <= {"event", "source"} for row in records)
    assert any(row.get("source") for row in records)

    monkeypatch.setenv("CATALOG_LOG_FORMAT", "plain")
    await command(
        [
            "schedule",
            "list",
            "--provider",
            "anthropic",
            "--log-fields",
            "action,event,targets",
        ]
    )
    assert streams(capsys) == (
        "",
        "action=list command.started\naction=list command.finished targets=1\n",
    )
    await command(["schedule", "list"])
    _, err = streams(capsys)
    assert " INFO command.finished" in err and "targets=" not in err


@pytest.mark.parametrize(
    "fields",
    ["", "event,,status", "service,*", "level --output", "request_id\nprivate"],
)
def test_invalid_log_field_names_are_rejected(fields: str) -> None:
    with pytest.raises(SystemExit, match="2"):
        parse(["schedule", "list", "--log-fields", fields])


def test_worker_filters_startup_errors(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        sys, "argv", ["catalog", "worker", "--log-fields", "event,command"]
    )
    assert cli() == 1
    out, err = streams(capsys)
    assert not out and json.loads(err) == {
        "event": "command.failed",
        "command": "worker",
    }
