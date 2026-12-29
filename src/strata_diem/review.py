"""Checking proposed entries: which are sure enough to approve in bulk, and which want a look.

Only entries something claims are asked about (a calendar event, a booking or an email): where you were and what you
photographed is evidence, not a question. Nothing is stored about the sorting; it follows the evidence each time.

Sure: the claim is backed by being there (a stay or photo), Google Calendar made a timed event from a booking mail, a
calendar event has a mail that gives its date or carries
its ticket, or a booking was confirmed for a time."""

import datetime
from collections.abc import Sequence
from typing import Literal

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from strata_diem import diary
from strata_diem.models import Entry, Evidence

Queue = Literal["sure", "check"]
CLAIMS = frozenset({"google_calendar", "gmail"})


class Proposal(ApiModel):
    entry: diary.EntryOut
    why: str  # what puts it in its queue


class Queued(ApiModel):
    items: list[Proposal]
    total: int  # in this queue (of the year asked)
    sure: int  # in each queue, whichever was asked
    check: int
    years: list[int]  # years with anything to review, newest first


class Chosen(ApiModel):
    ids: list[int] = Field(min_length=1, max_length=500)


class Done(ApiModel):
    done: int


def sort(evidence: Sequence[Evidence]) -> tuple[Queue, str] | None:
    """An entry's queue and why, from its evidence; None when nothing claims it."""
    live = [e for e in evidence if not e.ignored]
    sources = {e.source for e in live}
    if not sources & CLAIMS:
        return None
    calendar = [e for e in live if e.kind == "calendar"]
    bookings = [e for e in live if e.kind == "booking"]
    mails = [e for e in live if e.kind == "email"]
    if sources & diary.PRESENCE:
        return "sure", "You were there"
    for e in mails:
        why = str((e.details or {}).get("why") or "")
        if calendar and ("the date" in why or "a ticket attached" in why):
            return "sure", "In your calendar, with its email"
    if any(str((e.details or {}).get("why", "")).startswith("booked") and not e.all_day for e in bookings):
        return "sure", "Booking confirmed for a time"
    if any(e.source == "gmail" and not e.all_day for e in calendar):
        return "sure", "Google Calendar made it from a booking email"
    if calendar:
        return "check", "In your calendar, the email is a weaker match" if mails else "In your calendar only"
    if bookings:
        booked = str((bookings[0].details or {}).get("why", "")).startswith("booked")
        return "check", "Booked, no time given" if booked else "Arranged by email"
    return "check", "From an email"


def _waiting(db: Session) -> list[tuple[Entry, Queue, str]]:
    """What has not been looked at, newest first. Calendar events with no mail at all are left out: there are tens of
    thousands, mostly repeats, and the calendar already says them."""
    mailed = select(Evidence.entry_id).where(
        Evidence.source == "gmail", ~Evidence.ignored, Evidence.entry_id.is_not(None)
    )
    q = (
        select(Entry)
        .where(Entry.proposed, ~Entry.confirmed_by_hand, Entry.id.in_(mailed))
        .order_by(Entry.start_at.desc(), Entry.id)
    )
    return [(row, s[0], s[1]) for row in db.scalars(q) if (s := sort(row.evidence))]


def _day(row: Entry) -> datetime.date:
    return row.day or row.start_at.date()


def queue(db: Session, which: Queue, year: int | None = None, offset: int = 0, limit: int = 50) -> Queued:
    waiting = _waiting(db)
    years = sorted({_day(row).year for row, _, _ in waiting}, reverse=True)
    asked = [w for w in waiting if year is None or _day(w[0]).year == year]
    mine = [w for w in asked if w[1] == which]
    now = datetime.datetime.now(datetime.UTC)
    return Queued(
        items=[Proposal(entry=diary.out(row, now), why=why) for row, _, why in mine[offset : offset + limit]],
        total=len(mine),
        sure=sum(w[1] == "sure" for w in asked),
        check=sum(w[1] == "check" for w in asked),
        years=years,
    )


def approve(db: Session, ids: Sequence[int]) -> Done:
    now = datetime.datetime.now(datetime.UTC)
    rows = list(db.scalars(select(Entry).where(Entry.id.in_(ids), Entry.proposed)))
    for row in rows:
        row.confirmed_by_hand, row.proposed, row.updated = True, False, now
    db.commit()
    return Done(done=len(rows))


def reject(db: Session, ids: Sequence[int]) -> Done:
    """Remove them, their evidence set aside so no import proposes them again. Only what is still a proposal."""
    rows = list(db.scalars(select(Entry.id).where(Entry.id.in_(ids), Entry.proposed)))
    for ident in rows:
        diary.remove(db, ident)
    return Done(done=len(rows))
