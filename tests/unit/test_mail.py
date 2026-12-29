"""Matching over a synthetic copy of the mail export, and Gmail's answers read as Gmail sends them."""

import base64
import datetime as dt
from typing import Any

import pytest
from sqlalchemy.orm import Session
from strata_python.clients import models as service
from strata_python.http import Reply

from strata_diem import cli, diary, gmail, google, inbox, mail, sources
from strata_diem.matching import Occasion

SPAN = inbox.Range(first=dt.date(2026, 3, 1), last=dt.date(2026, 3, 7))


def at(month: int, day: int, h: int = 9) -> dt.datetime:
    return dt.datetime(2026, month, day, h, tzinfo=dt.UTC)


@pytest.fixture
def db(db_session: Session) -> Session:
    sources.translated(db_session)
    if db_session.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text
        from sqlalchemy.schema import CreateSchema

        for name in sources.SCHEMAS:
            db_session.execute(CreateSchema(name, if_not_exists=True))
        db_session.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    for tables in (sources.theirs, mail.Theirs.metadata):
        tables.drop_all(db_session.connection())
        tables.create_all(db_session.connection())
    db_session.execute(
        sources.events.insert().values(
            id=1,
            account="a",
            uid="u1",
            summary="The Glass Orchard",
            start_at=at(3, 2, 19),
            all_day=False,
            description="<p>Row F</p>",
            organizer="mailto:ada",
        )
    )
    db_session.execute(
        sources.attendees.insert().values(id=1, event_id=1, name="Grace", address="g.example", response="accepted")
    )
    db_session.commit()
    inbox.run(db_session, SPAN)
    return db_session


def vector(*_: object) -> list[list[float]]:
    return [[1.0] + [0.0] * 1023]


def message(db: Session, ident: int, subject: str, body: str, labels: str = "", **more: Any) -> None:
    values: dict[str, Any] = {
        "account": "a", "at": at(2, 1), "message_id": f"<m{ident}.example>", "thread_id": f"t{ident}",
        "size": 1, "from_addr": "box.example", "from_name": "Box Office", "has_unsubscribe": False,
        "is_bulk": False,
    }  # fmt: skip
    db.add(mail.Message(id=ident, subject=subject, body_text=body, labels=labels, **{**values, **more}))
    db.commit()


def only(db: Session) -> diary.EntryOut:
    (entry,) = diary.month(db, "2026-03")
    return entry


def run(db: Session, again: bool = False) -> mail.Matched:
    return mail.run(db, SPAN.first, SPAN.last, embedder=vector, again=again)


def test_the_calendar_keeps_all_it_said(db: Session):
    (source,) = only(db).evidence
    assert source.people == ["Grace"]
    assert {(f.label, f.value) for f in source.facts} == {("Description", "Row F"), ("Organiser", "ada")}


def test_the_booking_is_attached_and_the_advert_is_not(db: Session):
    message(db, 1, "Your booking: The Glass Orchard", "2 March, 7pm. Order confirmation.")
    message(db, 2, "The Glass Orchard on sale", "Book now for 2 March", labels="category promotions")
    db.add(mail.Attachment(id=1, message_id=1, filename="tickets.pdf"))
    db.add(mail.Chunk(id=1, message_id=1, embedding=vector()[0]))
    db.commit()
    assert run(db).found == 1
    entry = only(db)
    booking = next(e for e in entry.evidence if e.source == "gmail")
    assert booking.title == "Your booking: The Glass Orchard"
    assert booking.seen == "sent 1 Feb 2026"
    assert booking.link == "https://mail.google.com/mail/u/0/#search/rfc822msgid:m1.example"
    assert entry.status == "possible"  # meant to go, not shown to have gone


def test_running_again_changes_nothing_and_what_you_remove_stays_removed(db: Session):
    message(db, 1, "Your tickets: The Glass Orchard", "2 March")
    run(db)
    inbox.run(db, SPAN)  # a new import leaves matched mail where it is
    assert len(only(db).evidence) == 2
    assert run(db).looked == 0
    booking = next(e for e in only(db).evidence if e.source == "gmail")
    diary.remove_evidence(db, only(db).id, booking.id)
    assert run(db, again=True).found == 0
    assert [e.source for e in only(db).evidence] == ["google_calendar"]


def test_a_thread_you_replied_in(db: Session):
    message(db, 1, "Glass Orchard?", "Shall we see the Glass Orchard?", thread_id="t9", from_name="Grace")
    message(db, 2, "Re: Glass Orchard?", "Yes", labels="sent,important", thread_id="t9")
    run(db)
    why = [f.value for e in only(db).evidence for f in e.facts if f.label == "Matched on"]
    assert why
    assert all("you replied" in w for w in why)


def test_mail_of_an_event_that_is_gone_goes_with_it(db: Session):
    message(db, 1, "Your tickets: The Glass Orchard", "2 March")
    run(db)
    db.execute(sources.events.delete())
    db.commit()
    inbox.run(db, SPAN)
    assert diary.month(db, "2026-03") == []


def b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def test_a_gmail_message_as_read():
    full = {
        "id": "x1",
        "threadId": "t1",
        "internalDate": str(int(at(2, 1).timestamp() * 1000)),
        "labelIds": ["CATEGORY_PROMOTIONS"],
        "payload": {
            "headers": [{"name": "Subject", "value": "Tickets"}, {"name": "Message-ID", "value": "<m.example>"}],
            "parts": [
                {"mimeType": "text/html", "body": {"data": b64("<p>Row F</p>")}},
                {"mimeType": "application/pdf", "filename": "e-ticket.pdf", "body": {}},
            ],
        },
    }
    m = gmail.read(full)
    assert (m["subject"], m["message_id"], m["body"], m["files"], m["bulk"]) == (
        "Tickets", "m.example", "Row F", ("e-ticket.pdf",), True,
    )  # fmt: skip


def test_searches_name_the_occasion_and_the_year_before():
    qs = gmail.queries(Occasion("The Glass Orchard", dt.date(2026, 3, 2)))
    assert all("{glass orchard}" in q and "after:2025/03/02 before:2026/03/05" in q for q in qs)
    assert gmail.queries(Occasion("Dinner", dt.date(2026, 3, 2))) == []


class Box:
    """Gmail's two calls, answered from a few invented messages: the edge there is no real server for here."""

    account = "main"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.fetched = 0

    def ids(self, q: str) -> list[tuple[str, str]]:
        if self.fail:
            raise google.GoogleError("Google refused a mail search (500)")
        return [("x1", "t1")]

    def message(self, ident: str) -> dict[str, Any]:
        self.fetched += 1
        headers = [{"name": "Subject", "value": "Glass Orchard"}, {"name": "From", "value": "g.example"}]
        body = {"data": b64("Tickets for the Glass Orchard on 2 March")}
        payload = {"headers": headers, "mimeType": "text/plain", "body": body}
        return {"threadId": "t1", "internalDate": "0", "payload": payload}


def test_gmail_itself_is_searched_too(db: Session, monkeypatch: pytest.MonkeyPatch):
    box = Box()
    monkeypatch.setattr(google, "accounts", lambda: ["main"])
    monkeypatch.setattr(gmail, "Gmail", lambda account: box)
    assert run(db).found == 1
    assert box.fetched == 1  # one message, however many searches found it
    assert "you replied" in next(f.value for e in only(db).evidence for f in e.facts if f.label == "Matched on")


def test_a_search_that_failed_takes_nothing_away(db: Session, monkeypatch: pytest.MonkeyPatch):
    message(db, 1, "Your tickets: The Glass Orchard", "2 March")
    run(db)
    monkeypatch.setattr(google, "accounts", lambda: ["main"])
    monkeypatch.setattr(gmail, "Gmail", lambda account: Box(fail=True))
    r = run(db, again=True)
    assert r.notes == ("Google refused a mail search (500)",)
    assert len(only(db).evidence) == 2


def test_without_the_model_words_still_match(db: Session):
    message(db, 1, "Your tickets: The Glass Orchard", "2 March")

    def down(texts: object) -> list[list[float]]:
        raise service.Unavailable("not running")

    r = mail.run(db, SPAN.first, SPAN.last, embedder=down)
    assert r.found == 1
    assert r.notes == ("search by meaning (not running)",)


def test_the_whole_history_is_imported_a_year_at_a_time(db: Session):
    assert inbox.first_day(db) == dt.date(2026, 3, 2)
    spans = inbox.years(dt.date(2024, 1, 1), dt.date(2026, 3, 2))
    assert [(s.first, s.last) for s in spans][-1][1] == dt.date(2026, 3, 2)
    assert len(spans) == 3


def test_the_commands(db: Session, capsys: pytest.CaptureFixture[str]):
    assert cli.main(["import", "--all", "--to", "2026-03-07"]) == 0
    assert cli.main(["mail"]) == 0
    assert "searched for" in capsys.readouterr().out


def test_gmail_waits_out_its_quota(monkeypatch: pytest.MonkeyPatch):
    said = [Reply("u", 403, b"Quota exceeded for quota metric"), Reply("u", 200, b'{"messages": []}')]
    waits: list[float] = []
    monkeypatch.setattr(google, "access", lambda _account: "token")
    monkeypatch.setattr(google, "get", lambda *_: said.pop(0))
    monkeypatch.setattr(gmail.time, "sleep", waits.append)
    assert gmail.Gmail("main").ids("orchard") == []
    assert waits == [gmail.QUOTA_WAIT]


def test_a_long_run_signs_in_again_when_its_token_expires(http_server: Any, monkeypatch: pytest.MonkeyPatch):
    tokens = iter(["old", "new"])
    monkeypatch.setattr(google, "access", lambda account: next(tokens))  # Google's sign-in: a true external
    http_server.route("GET", "/m", {}, status=401, once=True)
    http_server.route("GET", "/m", {}, once=True)
    box = gmail.Gmail("main")
    monkeypatch.setattr(gmail, "API", f"{http_server.url}/m")
    assert box.ids("anything") == []
    assert [{k.lower(): v for k, v in r.headers.items()}["authorization"] for r in http_server.requests] == [
        "Bearer old",
        "Bearer new",
    ]


def test_a_refused_sign_in_is_renewed_only_once(http_server: Any, monkeypatch: pytest.MonkeyPatch):
    tokens = iter(["old", "new"])  # a third sign-in would run out
    monkeypatch.setattr(google, "access", lambda account: next(tokens))
    http_server.route("GET", "/m", {}, status=401)
    box = gmail.Gmail("main")
    monkeypatch.setattr(gmail, "API", f"{http_server.url}/m")
    with pytest.raises(google.GoogleError, match="401"):
        box.ids("anything")
    assert len(http_server.requests) == 2
