"""Command line. From strata-python: `doctor`, `set`, `serve` and `openapi`. The app's own: `entries` lists a month."""

import argparse
import datetime
import json
from collections.abc import Sequence
from typing import TYPE_CHECKING

from strata_python import cli as shared

from strata_diem import __version__, db, diary, discover, google, inbox, mail, settings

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


def cmd_login(args: argparse.Namespace) -> int:
    try:
        if args.finish:
            google.finish_login(args.account, args.finish)
            print(f"  signed in as {args.account}")
        elif args.client:
            print("  1. Open this and agree:\n")
            print(f"  {google.start_login(args.account, args.client)}\n")
            print("  2. The browser ends on a 127.0.0.1 page that will not load. Copy its whole address and run:")
            print(f"     diem google login --account {args.account} --finish '<address>'")
        else:
            print("  give --client <the client JSON>, then --finish <address>")
            return 2
    except google.GoogleError as e:
        print(f"  {e}")
        return 1
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    """Fetch each signed-in account's calendar changes; with `--import`, then propose entries for them."""
    failed = 0
    if not google.accounts():
        print("  no Google account is signed in (diem google login)")
    with db.session() as s:
        for account in google.accounts():
            try:
                r = google.sync(s, account)
                print(f"  {account}: {r.changed} changes in {r.calendars} calendars")
            except google.GoogleError as e:
                s.rollback()
                print(f"  {account}: {e}")
                failed = 1
        if args.then_import:
            today = datetime.datetime.now(settings.timezone()).date()
            _discovered(discover.run(s, today - datetime.timedelta(14), today))
            span = inbox.Range(first=today - datetime.timedelta(30), last=today + datetime.timedelta(90))
            done = inbox.run(s, span)
            print(f"  {done.found} found ({done.new} new), {done.proposed} entries proposed")
            _mail(mail.run(s, span.first, span.last))
    return failed


def _mail(r: mail.Matched) -> None:
    print(f"  mail: searched for {r.looked} entries, {r.found} emails attached")
    for note in r.notes:
        print(f"  could not search {note}")


def cmd_mail(args: argparse.Namespace) -> int:
    today = datetime.datetime.now(settings.timezone()).date()
    with db.session() as s:
        _mail(mail.run(s, args.since or inbox.first_day(s) or today, args.to or today + google.AHEAD, again=args.again))
    return 0


def _discovered(r: discover.Discovered) -> None:
    print(
        f"  mail read: {r.read} of {r.candidates} candidates, {r.events} bookings and arrangements, {r.failed} failed"
    )
    for note in r.notes:
        print(f"  could not read: {note}")


def cmd_discover(args: argparse.Namespace) -> int:
    """Read the mail, then import the days it spoke of."""
    today = datetime.datetime.now(settings.timezone()).date()
    with db.session() as s:
        first = args.since or today - datetime.timedelta(365)
        done = discover.run(
            s, first, args.to or today, limit=args.limit, again=args.again,
            progress=lambda r: print(f"  read {r.read} ({r.events} found)", flush=True),
        )  # fmt: skip
        _discovered(done)
        if args.then_import:
            # tickets are bought up to a year before
            for span in inbox.years(first, today + datetime.timedelta(365)):
                r = inbox.run(s, span)
                print(f"  {span.first} to {span.last}: {r.proposed} entries proposed")
    return 1 if done.notes else 0


def cmd_import(args: argparse.Namespace) -> int:
    today = datetime.datetime.now(settings.timezone()).date()
    last = args.to or today
    first = args.since or last - datetime.timedelta(30)
    with db.session() as s:
        if args.all:
            first, last = inbox.first_day(s) or first, args.to or today + google.AHEAD
        missing: dict[str, None] = {}
        for span in inbox.years(first, last):
            r = inbox.run(s, span)
            missing |= dict.fromkeys(r.missing)
            print(f"  {span.first} to {span.last}: {r.found} found ({r.new} new), {r.proposed} entries proposed, "
                  f"{r.nights} nights of sleep")  # fmt: skip
    for name in missing:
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
    i.add_argument("--all", action="store_true", help="from the first calendar event to the last")
    i.set_defaults(fn=cmd_import)
    m = sub.add_parser("mail", help="find the booking and ticket mail of calendar entries")
    m.add_argument("--from", dest="since", type=datetime.date.fromisoformat, help="YYYY-MM-DD (default: the first)")
    m.add_argument("--to", type=datetime.date.fromisoformat, help="YYYY-MM-DD (default: the last)")
    m.add_argument("--again", action="store_true", help="also where it has been looked for")
    m.set_defaults(fn=cmd_mail)
    d = sub.add_parser("discover", help="find bookings and arrangements in your mail")
    d.add_argument(
        "--from", dest="since", type=datetime.date.fromisoformat, help="mail sent from (default: a year ago)"
    )
    d.add_argument("--to", type=datetime.date.fromisoformat, help="YYYY-MM-DD (default: today)")
    d.add_argument("--limit", type=int, help="read at most this many")
    d.add_argument("--again", action="store_true", help="also what has been read")
    d.add_argument("--no-import", dest="then_import", action="store_false")
    d.set_defaults(fn=cmd_discover)
    g = sub.add_parser("google", help="sign in to Google").add_subparsers(dest="google_cmd", required=True)
    login = g.add_parser("login", help="sign in, in two steps")
    login.add_argument("--account", default="main", help="your name for it (default: main)")
    login.add_argument("--client", help="the Desktop app client JSON")
    login.add_argument("--finish", metavar="ADDRESS", help="the address the browser ended on")
    login.set_defaults(fn=cmd_login)
    y = sub.add_parser("sync", help="fetch calendar changes, then propose entries from the last month to three ahead")
    y.add_argument("--no-import", dest="then_import", action="store_false")
    y.set_defaults(fn=cmd_fetch)
    shared.add_set(sub, settings.SETTINGS)
    shared.add_serve(sub, run_server, default_port=8383)
    shared.add_openapi(sub, create_app)
    a = p.parse_args(argv)
    return a.fn(a)
