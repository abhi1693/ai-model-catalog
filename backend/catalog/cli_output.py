"""Render one command result. Logs use the independent console stream."""

import json
from collections.abc import Sequence
from dataclasses import asdict

from .services.collection import Summary
from .services.sync import ScheduleInfo


def table(headers: tuple[str, ...], rows: Sequence[tuple[str, ...]]) -> None:
    widths = [max(map(len, column)) for column in zip(headers, *rows, strict=True)]
    separator = tuple("-" * width for width in widths)
    for row in (headers, separator, *rows):
        print(
            "  ".join(
                value.ljust(width) for value, width in zip(row, widths, strict=True)
            ).rstrip()
        )


def show_sync(summary: Summary, output: str) -> None:
    if output == "json":
        print(json.dumps(asdict(summary)))
    elif output == "table":
        table(
            ("Listings", "Stale sources", "History"),
            [
                (
                    str(summary.listings),
                    str(summary.stale_sources),
                    "available" if summary.history_available else "unavailable",
                )
            ],
        )


def schedule_state(row: ScheduleInfo) -> str:
    if row["paused"]:
        return "paused"
    return "directory" if row["inherited"] else "enabled"


def show_schedule(rows: list[ScheduleInfo], output: str) -> None:
    if output == "json":
        print(json.dumps(rows))
    elif output == "table":
        table(
            (
                "Target",
                "Interval (s)",
                "State",
                "Last run (UTC)",
                "Result",
                "Next check (UTC)",
            ),
            [
                (
                    row["target"],
                    str(row["interval_seconds"]),
                    schedule_state(row),
                    row["last_run_at"] or "-",
                    row["last_result"] or "-",
                    row["next_run_at"] or "-",
                )
                for row in rows
            ],
        )
