"""Operator commands for a migrated catalog database."""

import argparse
import asyncio
import logging
import re
import sys
from time import monotonic

import httpx
from sqlalchemy.exc import SQLAlchemyError

from .cli_output import show_schedule, show_sync
from .console import LOG_LEVELS, command_logs, console, elapsed_ms, log
from .database import close_database
from .services.change_cache import close_cache
from .services.collection import collect
from .services.sync import OperatorError, configure, view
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


def log_fields(value: str) -> str:
    if not all(
        re.fullmatch(r"[a-z][a-z0-9_]*", field.strip()) for field in value.split(",")
    ):
        raise argparse.ArgumentTypeError(
            "Use comma-separated log fields, for example level,event,source"
        )
    return value


def parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m catalog", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scheduler = commands.add_parser(
        "scheduler", help="Dispatch due syncs through RQ or PostgreSQL"
    )
    worker = commands.add_parser(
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
    # Do not let a subparser default overwrite an explicit option before it.
    for sub in (parser, run, schedule, show, change, reset, worker, scheduler):
        sub.add_argument(
            "--log-level",
            type=str.lower,
            choices=[level.lower() for level in LOG_LEVELS],
            default=argparse.SUPPRESS,
            help="Minimum log level on stderr (default CATALOG_LOG_LEVEL or info)",
        )
        sub.add_argument(
            "--log-fields",
            type=log_fields,
            metavar="FIELDS",
            default=argparse.SUPPRESS,
            help="Keep only these log fields, in order (e.g. level,event,source)",
        )
        sub.add_argument(
            "--omit-log-fields",
            type=log_fields,
            metavar="FIELDS",
            default=argparse.SUPPRESS,
            help="Remove these fields from logs (e.g. request_id,refresh_id)",
        )
    for sub in (parser, run, schedule, show, change, reset):
        output = sub.add_mutually_exclusive_group()
        output.add_argument(
            "--output",
            choices=("none", "json", "table"),
            default=argparse.SUPPRESS,
            help="Result on stdout for sync and schedule (default none)",
        )
        if sub in (show, change, reset):
            output.add_argument(
                "--json",
                dest="output",
                action="store_const",
                const="json",
                default=argparse.SUPPRESS,
                help="Alias for --output json",
            )
    parser.set_defaults(
        log_level=None, log_fields=None, omit_log_fields=None, output="none"
    )
    args = parser.parse_args(argv)
    if args.command == "sync":
        if args.all == bool(args.provider or args.model):
            parser.error("Choose --all or one or more --provider / --model selections")
    elif args.command == "schedule":
        if args.action != "list" and not (args.provider or args.source):
            parser.error("Select at least one --provider or --source")
        if args.action == "set" and args.every is None and args.paused is None:
            parser.error("Specify --every, --pause or --resume")
    elif args.output != "none":
        parser.error("--output json and table apply to sync and schedule")
    return args


async def command(
    argv: list[str], *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    await execute(parse(argv), transport)


async def execute(
    args: argparse.Namespace, transport: httpx.AsyncBaseTransport | None
) -> None:
    with (
        command_logs(args.log_level, args.log_fields, args.omit_log_fields),
        console("scheduler" if args.command == "scheduler" else "cli"),
    ):
        try:
            if args.command == "scheduler":
                from .worker import run_scheduler

                await run_scheduler()
                return
            started = monotonic()
            action = getattr(args, "action", None)
            log(
                "command.started",
                command=args.command,
                action=action,
                providers=len(set(args.provider)),
                models=len(set(getattr(args, "model", []))),
            )
            count: int | None
            if args.command == "schedule":
                count = await manage_schedule(args)
            else:
                count = await run_sync(args, transport)
            log(
                "command.finished",
                command=args.command,
                action=action,
                targets=count,
                duration_ms=elapsed_ms(started),
            )
        except (SQLAlchemyError, ValueError, OSError, httpx.HTTPError) as error:
            log(
                "command.failed",
                level=logging.CRITICAL,
                command=args.command,
                detail=failure_detail(error),
            )
            raise


def failure_detail(error: Exception) -> str:
    if isinstance(error, SQLAlchemyError):
        return "Catalog database unavailable. Check DATABASE_URL and migrations."
    if isinstance(error, OperatorError):
        return str(error)
    return "Could not verify the selected catalog data"


async def manage_schedule(args: argparse.Namespace) -> int:
    targets = set(args.provider) | {"@" + key for key in args.source}
    if args.action == "set":
        await configure(targets, seconds=args.every, paused=args.paused)
    elif args.action == "reset":
        await configure(targets, reset=True)
    rows = await view(targets)
    show_schedule(rows, args.output)
    return len(rows)


async def run_sync(
    args: argparse.Namespace, transport: httpx.AsyncBaseTransport | None
) -> int | None:
    selection = (
        None
        if args.all
        else Selection(providers=frozenset(args.provider), models=frozenset(args.model))
    )
    result = await collect(manual=True, selection=selection, transport=transport)
    assert result is not None
    show_sync(result, args.output)
    if not result.history_available:
        raise OperatorError("Catalog published but history could not be recorded")
    return len(selection.owners) if selection else None


async def main(args: argparse.Namespace | None = None) -> int:
    try:
        await execute(args or parse(sys.argv[1:]), None)
    except (SQLAlchemyError, ValueError, OSError, httpx.HTTPError):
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

        with command_logs(
            args.log_level, args.log_fields, args.omit_log_fields
        ) as level:
            try:
                run_worker(level)
            except (ValueError, RedisError) as exc:
                with console("worker"):
                    log(
                        "command.failed",
                        level=logging.CRITICAL,
                        command="worker",
                        detail=f"RQ unavailable ({type(exc).__name__}). Check Valkey configuration.",
                    )
                return 1
            return 0
    return asyncio.run(main(args))


if __name__ == "__main__":
    sys.exit(cli())
