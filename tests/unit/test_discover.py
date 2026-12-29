"""Occasions read out of invented mail: what is searched, what is asked of the model, what gets proposed."""

import base64
import datetime as dt
from collections.abc import Sequence
from typing import Any

import pytest
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema
from strata_python.clients import models as service
from strata_python.http_server import ScriptedServer

from strata_diem import cli, diary, discover, gmail, google, inbox, sources
from strata_diem.models import MailRead

SPAN = inbox.Range(first=dt.date(2026, 3, 1), last=dt.date(2026, 3, 31))
MARCH = (dt.date(2026, 3, 1), dt.date(2026, 3, 31))


def raw(subject: str, body: str, *, sent: bool = False, labels: Sequence[str] = ()) -> dict[str, Any]:
    data = base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")
    return {
        "id": "x",
        "threadId": "t",
        "internalDate": str(int(dt.datetime(2026, 2, 1, tzinfo=dt.UTC).timestamp() * 1000)),
        "labelIds": ["SENT", *labels] if sent else list(labels),
        "payload": {
            "headers": [{"name": "Subject", "value": subject}, {"name": "From", "value": "g.example"}],
            "mimeType": "text/plain",
            "body": {"data": data},
        },
    }


class Box:
    """Gmail answered from invented mail: the edge there is no real server for here."""

    account = "main"

    def __init__(self) -> None:
        self.mails = {
            "a1": raw("Your tickets", "The Glass Orchard, 2 March 7pm"),
            "a2": raw("Your order has been delivered", "A parcel"),
        }
        self.threads = {
            "t1": [raw("Boiler", "Can you come?"), raw("Re: Boiler", "Tuesday at 9am works\n> quoted", sent=True)],
            "t2": [raw("Note", "See you on Friday", sent=True)],  # nobody answered
        }
        self.fetched: list[str] = []

    def every(self, q: str, most: int) -> list[tuple[str, str]]:
        if q.startswith("from:me"):
            return [("b2", "t1"), ("b1", "t1"), ("b3", "t2")]
        return [("a1", "a1"), ("a2", "a2")]

    def message(self, ident: str) -> dict[str, Any]:
        self.fetched.append(ident)
        return self.mails[ident]

    def thread(self, ident: str) -> list[dict[str, Any]]:
        self.fetched.append(ident)
        return self.threads[ident]


def event(
    title: str, date: str, status: str = "booked", start: str = "", place: str = "", **more: str
) -> dict[str, str]:
    return {"title": title, "date": date, "status": status, "start": start, "place": place, **more}


def reader(jobs: Sequence[dict[str, Any]]) -> list[dict[str, Any] | None]:
    out: list[dict[str, Any] | None] = []
    for job in jobs:
        assert job["schema"] == discover.SCHEMA
        assert "quoted" not in job["prompt"]
        if "Boiler" in job["prompt"]:
            out.append({"events": [event("Boiler service", "2026-03-10", "agreed", "09:00")]})
        else:
            out.append({"events": [event("The Glass Orchard", "2026-03-02", start="19:00"), event("Junk", "soon")]})
    return out


@pytest.fixture
def box(monkeypatch: pytest.MonkeyPatch) -> Box:
    box = Box()
    monkeypatch.setattr(google, "accounts", lambda: ["main"])
    monkeypatch.setattr(gmail, "Gmail", lambda account: box)
    return box


@pytest.fixture
def db(db_session: Session) -> Session:
    sources.translated(db_session)
    if db_session.get_bind().dialect.name == "postgresql":
        for name in sources.SCHEMAS:
            db_session.execute(CreateSchema(name, if_not_exists=True))
    # other jobs' tables: there but empty
    sources.theirs.drop_all(db_session.connection())
    sources.theirs.create_all(db_session.connection())
    db_session.commit()
    return db_session


def test_mail_is_read_once_and_becomes_proposed_entries(db: Session, box: Box):
    done = discover.run(db, *MARCH, reader=reader)
    assert (done.candidates, done.read, done.events, done.notes) == (4, 2, 2, ())
    box.fetched.clear()
    assert discover.run(db, *MARCH, reader=reader).read == 0
    assert box.fetched == []
    inbox.run(db, SPAN)
    inbox.run(db, SPAN)
    entries = {e.title: e for e in diary.month(db, "2026-03")}
    assert sorted(entries) == ["Boiler service", "The Glass Orchard"]
    show = entries["The Glass Orchard"]
    assert (show.start, show.kind, show.status, show.proposed) == ("19:00", "event", "possible", True)
    assert [e.source for e in show.evidence] == ["gmail"]


def test_no_transaction_is_open_while_the_model_reads(db: Session, box: Box):
    """Postgres ends a transaction left idle for minutes, which is how long a batch can take. One unread mail is
    followed by ones already read, whose lookups must not leave one open for the model."""
    open_during: list[bool] = []

    def watching(jobs: Sequence[dict[str, Any]]) -> list[dict[str, Any] | None]:
        open_during.append(db.in_transaction())
        return reader(jobs)

    discover.run(db, *MARCH, reader=reader)
    db.delete(db.get_one(MailRead, "main:m:a1"))
    db.commit()
    assert discover.run(db, *MARCH, reader=watching).read == 1
    assert open_during == [False]


def test_a_limit_stops_the_run(db: Session, box: Box, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(discover, "CHUNK", 1)
    seen: list[int] = []
    done = discover.run(db, *MARCH, reader=reader, limit=1, progress=lambda r: seen.append(r.read))
    assert (done.read, seen) == (1, [1])


def test_a_model_that_fails_leaves_the_mail_to_be_read_again(db: Session, box: Box):
    assert discover.run(db, *MARCH, reader=lambda jobs: [None] * len(jobs)).failed == 2
    assert discover.run(db, *MARCH, reader=reader).read == 2


def test_no_model_and_no_gmail_are_notes(db: Session, box: Box, monkeypatch: pytest.MonkeyPatch):
    def gone(jobs: Sequence[dict[str, Any]]) -> list[dict[str, Any] | None]:
        raise service.Unavailable("not running")

    assert discover.run(db, *MARCH, reader=gone).notes == ("the model (not running)",)

    def refused(account: str) -> gmail.Gmail:
        raise google.GoogleError("Not signed in")

    monkeypatch.setattr(gmail, "Gmail", refused)
    assert discover.run(db, *MARCH, reader=reader).notes == ("Not signed in",)


def test_the_service_answers_are_its_json(monkeypatch: pytest.MonkeyPatch):
    asked: list[str | None] = []

    def run_many(role: str, jobs: Sequence[object], app: str, model: str | None = None) -> list[object]:
        asked.append(model)
        return [{"json": {"events": []}}, service.JobFailed("no"), {"text": "not JSON"}]

    monkeypatch.setattr(service, "run_many", run_many)
    assert discover.read_with_model([{}, {}, {}]) == [{"events": []}, None, None]
    assert asked == ["claude-haiku-5-5-api"]


def read(key: str, day: int, *events: dict[str, str], sender: str = "box") -> MailRead:
    at = dt.datetime(2026, 2, day, tzinfo=dt.UTC)
    return MailRead(key=key, kind="booking", at=at, fingerprint="f", subject=key, sender=sender, events=list(events))


def test_mails_of_one_occasion_are_one_and_a_later_cancellation_wins():
    reads = [
        read("confirmed", 1, event("The Glass Orchard", "2026-03-02", start="19:00")),
        read("reminder", 2, event("Glass Orchard performance", "2026-03-02", place="Harbour Arts")),
        read("table", 3, event("Dinner at Lantern", "2026-03-02", "agreed", "17:00")),
        read("class", 3, event("Pottery class", "2026-03-02", start="19:00"), sender="kiln"),
        read("idea", 4, event("Kayaking", "2026-03-05", "proposed")),
        read("flight", 5, event("Flight to Oslo", "2026-03-07", start="08:00")),
        read("off", 6, event("Flight to Oslo", "2026-03-07", "cancelled")),
    ]
    found = discover.happenings(reads)
    assert [(h.title, h.start, h.place) for h in found] == [
        ("The Glass Orchard", dt.time(19), "Harbour Arts"),
        ("Pottery class", dt.time(19), None),
        ("Dinner at Lantern", dt.time(17), None),
    ]


def test_what_the_calendar_has_is_not_proposed_again(db: Session):
    db.add(read("c", 1, event("The Glass Orchard", "2026-03-02", start="19:00")))
    db.add(read("w", 2, event("Lantern weekend", "2026-03-14", end_date="2026-03-15")))
    db.commit()
    reading = sources.read(db, SPAN.first, SPAN.last)
    assert [f.title for f in reading.found] == ["The Glass Orchard", "Lantern weekend"]
    assert reading.found[1].all_day
    assert reading.found[1].end == dt.datetime(2026, 3, 15, tzinfo=dt.UTC)
    db.execute(
        sources.events.insert().values(
            id=1, account="a", uid="u", summary="Glass Orchard", start_at=dt.datetime(2026, 3, 2, 19), all_day=False
        )
    )
    db.commit()
    titles = [f.title for f in sources.read(db, SPAN.first, SPAN.last).found]
    assert sorted(titles) == ["Glass Orchard", "Lantern weekend"]


def test_the_command_reads_then_imports(
    db_env: str, box: Box, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(service, "run_many", lambda role, jobs, app, model=None: [{"json": a} for a in reader(jobs)])
    assert cli.main(["discover", "--from", "2026-03-01", "--to", "2026-03-31"]) == 0
    out = capsys.readouterr().out
    assert "2 bookings and arrangements" in out
    assert "entries proposed" in out


def test_a_cancellation_is_read_whatever_else_its_subject_says(box: Box):
    box.mails["a2"] = raw("Your booking is cancelled, refund issued", "The Glass Orchard, 2 March")
    assert discover.booking(box, "a2") is not None  # pyright: ignore[reportArgumentType]


def test_every_page_of_a_search_and_a_whole_thread(http_server: ScriptedServer, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(gmail, "API", f"{http_server.url}/gmail/messages")
    monkeypatch.setattr(google, "access", lambda account: "token")
    for body in (
        {"messages": [{"id": "1", "threadId": "t"}], "nextPageToken": "p2"},
        {"messages": [{"id": "2", "threadId": "t"}]},
    ):
        http_server.route("GET", "/gmail/messages", body, once=True)
    http_server.route("GET", "/gmail/threads/t", {"messages": [{"id": "1"}]})
    real = gmail.Gmail("main")
    assert real.every("q", 10) == [("1", "t"), ("2", "t")]
    http_server.route("GET", "/gmail/messages", {"messages": [{"id": "1", "threadId": "t"}], "nextPageToken": "p"})
    assert real.every("q", 1) == [("1", "t")]
    assert real.thread("t") == [{"id": "1"}]
