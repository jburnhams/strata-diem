"""Command line. From strata-python: `doctor`, `set`, `serve` and `openapi`. The app's own: `entries` lists a month."""

import argparse
import datetime
import json
from collections.abc import Sequence
from typing import TYPE_CHECKING

from strata_python import cli as shared

from strata_diem import __version__, db, diary, inbox, settings

if TYPE_CHECKING:
    from fastapi import FastAPI


def run_server(host: str, port: int) -> None:
    from strata_diem.server import app as server_app  # here, so the other commands do not import FastAPI's routes

    server_app.main(["--host", host, "--port", str(port)])


def create_app() -> "FastAPI":
    from strata_diem.server.app import create_app as create  # only when `openapi` runs

    return create()


def cmd_entries(args: argparse.Namespace) -> int:
    with db.session() as s:
        items = diary.month(s, args.month or datetime.datetime.now(settings.timezone()).strftime("%Y-%m"))
    if args.json:
        print(json.dumps([e.model_dump(mode="json") for e in items], indent=1))
    elif not items:
        print("  (nothing recorded that month)")
    for e in [] if args.json else items:
        print(f"  {e.date} {e.start or 'all day':8} {e.status:9} {e.title}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    today = datetime.datetime.now(settings.timezone()).date()
    last = args.to or today
    span = inbox.Range(first=args.since or last - datetime.timedelta(30), last=last)
    with db.session() as s:
        r = inbox.run(s, span)
    print(f"  {span.first} to {span.last}: {r.found} found ({r.new} new), {r.proposed} entries proposed, "
          f"{r.nights} nights of sleep")  # fmt: skip
    for name in r.missing:
        print(f"  not in this database: {name}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="diem")
    sub = p.add_subparsers(dest="cmd", required=True)
    shared.add_doctor(
        sub, "strata-diem", __version__, ("fastapi", "uvicorn", "pydantic", "sqlalchemy", "strata_python")
    )
    e = sub.add_parser("entries", help="list a month's entries")
    e.add_argument("--month", help="YYYY-MM (default: this month)")
    e.add_argument("--json", action="store_true")
    e.set_defaults(fn=cmd_entries)
    i = sub.add_parser("import", help="read the sources and propose entries")
    i.add_argument("--from", dest="since", type=datetime.date.fromisoformat, help="YYYY-MM-DD (default: 30 days back)")
    i.add_argument("--to", type=datetime.date.fromisoformat, help="YYYY-MM-DD (default: today)")
    i.set_defaults(fn=cmd_import)
    shared.add_set(sub, settings.SETTINGS)
    shared.add_serve(sub, run_server, default_port=8383)
    shared.add_openapi(sub, create_app)
    a = p.parse_args(argv)
    return a.fn(a)
