"""Which proposals are sure, which want a look, and what saying yes or no does."""

import datetime as dt
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from strata_diem import db, facts, review
from strata_diem.models import Entry, Evidence

NOW = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)


def ev(source: str, kind: str, why: str = "", **more: Any) -> Evidence:
    return Evidence(source=source, title=kind, created=NOW, kind=kind, details={"why": why}, **more)


def add(s: Session, title: str, *evidence: Evidence, year: int = 2025, proposed: bool = True) -> int:
    start = dt.datetime(year, 3, 2, 19, tzinfo=dt.UTC)
    row = Entry(title=title, kind="event", start_at=start, created=NOW, updated=NOW, proposed=proposed)
    row.evidence.extend(evidence)
    s.add(row)
    s.commit()
    return row.id


def test_sorting():
    calendar, stay = ev("google_calendar", "calendar"), ev("places", "stay")
    assert review.sort([stay]) is None
    assert review.sort([ev("gmail", "calendar")]) == ("sure", "Google Calendar made it from a booking email")
    assert review.sort([calendar, stay]) == ("sure", "You were there")
    assert review.sort([calendar, ev("gmail", "email", "title words, the date")]) == (
        "sure",
        "In your calendar, with its email",
    )
    assert review.sort([calendar, ev("gmail", "email", "title words")]) == (
        "check",
        "In your calendar, the email is a weaker match",
    )
    assert review.sort([calendar, ev("gmail", "email", ignored=True)]) == ("check", "In your calendar only")
    assert review.sort([ev("gmail", "booking", "booked: Tickets")]) == ("sure", "Booking confirmed for a time")
    assert review.sort([ev("gmail", "booking", "booked: Tickets", all_day=True)]) == ("check", "Booked, no time given")
    assert review.sort([ev("gmail", "booking", "agreed: Re: Boiler")]) == ("check", "Arranged by email")
    assert review.sort([Evidence(source="gmail", title="by hand", created=NOW)]) == ("check", "From an email")


def test_queues_and_answers(client: TestClient):
    with db.session() as s:
        show = add(s, "Show", ev("gmail", "booking", "booked: Tickets"), year=2026)
        boiler = add(s, "Boiler", ev("gmail", "booking", "agreed: Boiler"))
        add(s, "Calendar only", ev("google_calendar", "calendar"))
        add(s, "Looked at", ev("gmail", "booking", "booked: x"), proposed=False)
    got = client.get("/api/review").json()
    assert [p["entry"]["title"] for p in got["items"]] == ["Show"]
    assert (got["total"], got["sure"], got["check"], got["years"]) == (1, 1, 1, [2026, 2025])
    assert client.get("/api/review?queue=check&year=2026").json()["items"] == []
    assert client.post("/api/review/approve", json={"ids": [show, 999]}).json() == {"done": 1}
    entry = client.get(f"/api/entries/{show}").json()
    assert (entry["proposed"], entry["confirmed_by_hand"], entry["status"]) == (False, True, "confirmed")
    assert client.post("/api/review/reject", json={"ids": [boiler, show]}).json() == {"done": 1}
    assert client.get(f"/api/entries/{boiler}").status_code == 404
    assert client.get("/api/review?queue=check").json()["check"] == 0
    assert client.post("/api/review/approve", json={"ids": []}).status_code >= 400


def test_a_web_page_for_a_body_reads_as_words():
    body = "<!DOCTYPE html><html><head><style>p {x}</style></head><body><p>Your visit is on  Friday</p><p style='fo"
    assert facts.snippet(body) == "Your visit is on Friday"
    assert facts.snippet("Plain  words < 3") == "Plain words < 3"
    assert facts.listed({"snippet": "<html><table><tr><td>"}) == []
    assert facts.snippet("<p>Your visit is on Friday</p>") == "Your visit is on Friday"
    assert facts.snippet("<html><head><style>p { color: red; }") == ""
    assert facts.snippet("<ada@box> wrote") == "<ada@box> wrote"
