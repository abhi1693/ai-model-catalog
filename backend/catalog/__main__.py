"""Operator commands for a migrated catalog database."""

import argparse
import asyncio
import json
import re
import sys

import httpx
from sqlalchemy.exc import SQLAlchemyError

from .database import close_database
from .services.change_cache import close_cache
from .services.collection import collect
from .services.sync import SyncBusy, configure, view
from .sources.selection import Selection


def interval(value: str) -> int:
    match = re.fullmatch(r"([1-9][0-9]{0,4})([mhd])", value)
    if match:
        duration = int(match[1]) * {"m": 60, "h": 3600, "d": 86400}[match[2]]
        if duration <= 2592000:
            return duration
    raise argparse.ArgumentTypeError("Use 1m through 30d, for example 45m or 6h")


def provider_id(value: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", value):
        raise argparse.ArgumentTypeError("Provide an exact provider ID")
    return value


def model_id(value: str) -> tuple[str, str]:
    owner, _, key = value.partition("/")
    if not key.strip() or key != key.strip():
        raise argparse.ArgumentTypeError("Use provider/upstream_id")
    return provider_id(owner), key


def parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m catalog", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("scheduler", help="Dispatch due syncs through RQ or PostgreSQL")
    commands.add_parser(
        "worker", help="Process the catalog queue with RQ and its scheduler"
    )
    run = commands.add_parser(
        "sync", help="Check all sources or selected providers and listings"
    )
    run.add_argument(
        "--all",
        action="store_true",
        help="Refresh all sources, including paused providers",
    )
    run.add_argument(
        "--model",
        type=model_id,
        action="append",
        default=[],
        metavar="PROVIDER/ID",
        help="Exact upstream ID including any further slashes (repeatable)",
    )
    schedule = commands.add_parser(
        "schedule", help="View and change shared automatic syncs"
    )
    actions = schedule.add_subparsers(dest="action", required=True)
    show = actions.add_parser(
        "list", help="View effective schedules, last run and next check"
    )
    change = actions.add_parser("set", help="Set a cadence, pause or resume a target")
    change.add_argument(
        "--every", type=interval, metavar="DURATION", help="For example 45m, 6h or 2d"
    )
    switch = change.add_mutually_exclusive_group()
    switch.add_argument("--pause", dest="paused", action="store_true", default=None)
    switch.add_argument("--resume", dest="paused", action="store_false")
    reset = actions.add_parser("reset", help="Restore default scheduling")
    for sub in (run, show, change, reset):
        sub.add_argument(
            "--provider",
            type=provider_id,
            action="append",
            default=[],
            metavar="ID",
            help="Exact provider ID (repeatable)",
        )
        if sub is not run:
            sub.add_argument(
                "--source",
                choices=("directory", "references"),
                action="append",
                default=[],
            )
            sub.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "sync":
        if args.all == bool(args.provider or args.model):
            parser.error("Choose --all or one or more --provider / --model selections")
    elif args.command == "schedule":
        if args.action != "list" and not (args.provider or args.source):
            parser.error("Select at least one --provider or --source")
        if args.action == "set" and args.every is None and args.paused is None:
            parser.error("Specify --every, --pause or --resume")
    return args


async def command(
    argv: list[str], *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    await execute(parse(argv), transport)


async def execute(
    args: argparse.Namespace, transport: httpx.AsyncBaseTransport | None
) -> None:
    if args.command == "scheduler":
        from .worker import run_scheduler

        await run_scheduler()
        return
    if args.command == "schedule":
        targets = set(args.provider) | {"@" + key for key in args.source}
        if args.action == "set":
            await configure(targets, seconds=args.every, paused=args.paused)
        elif args.action == "reset":
            await configure(targets, reset=True)
        rows = await view(targets)
        if args.json:
            print(json.dumps(rows))
        else:
            print(
                "Target\tInterval (s)\tState\tLast run (UTC)\tResult\tNext check (UTC)"
            )
            for row in rows:
                state = "directory" if row["inherited"] else "enabled"
                if row["paused"]:
                    state = "paused"
                print(
                    row["target"],
                    row["interval_seconds"],
                    state,
                    row["last_run_at"] or "-",
                    row["last_result"] or "-",
                    row["next_run_at"] or "-",
                    sep="\t",
                )
        return
    selection = (
        None
        if args.all
        else Selection(providers=frozenset(args.provider), models=frozenset(args.model))
    )
    result = await collect(manual=True, selection=selection, transport=transport)
    assert result is not None
    print(
        f"Published {result.listings} listings. {result.stale_sources} stale sources in the catalog."
    )
    if not result.history_available:
        raise ValueError("Catalog published but history could not be recorded")


async def main(args: argparse.Namespace | None = None) -> int:
    try:
        await execute(args or parse(sys.argv[1:]), None)
    except SQLAlchemyError:
        print(
            "Catalog database unavailable. Check DATABASE_URL and migrations.",
            file=sys.stderr,
        )
        return 1
    except ValueError as error:
        detail = (
            str(error)
            if type(error) in (ValueError, SyncBusy)
            else "Could not verify the selected catalog data"
        )
        print(detail, file=sys.stderr)
        return 1
    finally:
        await close_cache()
        await close_database()
    return 0


def cli() -> int:
    args = parse(sys.argv[1:])
    if args.command == "worker":
        # RQ manages signals and forks jobs from the main thread.
        from redis.exceptions import RedisError

        from .worker import run_worker

        try:
            run_worker()
        except (ValueError, RedisError) as exc:
            print(
                f"RQ unavailable ({type(exc).__name__}). Check Valkey configuration.",
                file=sys.stderr,
            )
            return 1
        return 0
    return asyncio.run(main(args))


if __name__ == "__main__":
    sys.exit(cli())
