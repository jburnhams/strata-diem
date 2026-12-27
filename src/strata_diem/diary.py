"""The business logic: entries, their evidence, and how sure each one is.

The rule (docs/data-model.md): a calendar event or a booking only says something was meant to happen. An entry is
`confirmed` when something that shows you were there (`PRESENCE`) agrees with at least one other source, or when you say
so yourself; before it starts it is `future`; otherwise `possible`, as you may never have turned up.

Times are stored in UTC and typed and shown in the configured time zone, so the browser never does zone arithmetic."""

import datetime
from typing import Literal, cast
from urllib.parse import urlsplit

from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from strata_diem import settings
from strata_diem.models import Entry, Evidence

Kind = Literal["appointment", "event", "journey", "visit", "activity", "other"]
Source = Literal["google_calendar", "gmail", "places", "photo", "other"]
Status = Literal["future", "possible", "confirmed"]
PRESENCE: frozenset[str] = frozenset(
    {"places", "photo"}
)  # sources that show you were there, not only that you meant to


def status(sources: list[str], start: datetime.datetime, by_hand: bool, now: datetime.datetime) -> Status:
    if start > now:
        return "future"
    if by_hand or (PRESENCE & set(sources) and len(set(sources)) > 1):
        return "confirmed"
    return "possible"


class EvidenceIn(ApiModel):
    source: Source
    title: str = Field(min_length=1, max_length=300)
    ref: str | None = Field(default=None, max_length=300)
    link: str | None = Field(default=None, max_length=2000)
    place: str | None = Field(default=None, max_length=200)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    people: list[str] = Field(default_factory=list[str])
    start_at: datetime.datetime | None = (
        None  # as the source has it (arrived, photo taken); no zone: the configured one
    )
    end_at: datetime.datetime | None = None


class EvidenceOut(ApiModel):
    id: int
    source: Source
    title: str
    link: str | None
    place: str | None
    lat: float | None
    lon: float | None
    people: list[str]
    seen: str | None  # "19:05" or "19:05 to 22:40" in the configured zone


class EntryIn(ApiModel):
    """An entry as typed: a date, and times of day in the configured zone (none: all day)."""

    title: str = Field(min_length=1, max_length=200)
    kind: Kind = "appointment"
    date: datetime.date
    start: datetime.time | None = None
    end_date: datetime.date | None = None
    end: datetime.time | None = None
    place: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=5000)


class EntryOut(ApiModel):
    id: int
    title: str
    kind: Kind
    status: Status
    confirmed_by_hand: bool
    date: datetime.date
    start: str | None  # "19:30" in the configured zone; None for all day
    end_date: datetime.date | None
    end: str | None
    days: list[datetime.date]  # every day it falls on
    place: str | None
    notes: str | None
    evidence: list[EvidenceOut]


def _utc(t: datetime.datetime) -> datetime.datetime:
    # SQLite keeps no zone, so its times come back naive; every one stored is UTC.
    return t.replace(tzinfo=datetime.UTC) if t.tzinfo is None else t.astimezone(datetime.UTC)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _seen(e: Evidence) -> str | None:
    zone = settings.timezone()
    times = [_utc(t).astimezone(zone).strftime("%H:%M") for t in (e.start_at, e.end_at) if t]
    return " to ".join(times) or None


def _aware(t: datetime.datetime | None) -> datetime.datetime | None:
    if t is None:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=settings.timezone())).astimezone(datetime.UTC)


def out(row: Entry, now: datetime.datetime | None = None) -> EntryOut:
    zone = settings.timezone()
    start = _utc(row.start_at).astimezone(zone)
    end = _utc(row.end_at).astimezone(zone) if row.end_at else None
    last = max(end.date(), start.date()) if end else start.date()
    days = [start.date() + datetime.timedelta(n) for n in range(min((last - start.date()).days, 365) + 1)]
    return EntryOut(
        id=row.id,
        title=row.title,
        kind=cast("Kind", row.kind),  # only ever a Kind: EntryIn validates it
        status=status([e.source for e in row.evidence], _utc(row.start_at), row.confirmed_by_hand, now or _now()),
        confirmed_by_hand=row.confirmed_by_hand,
        date=start.date(),
        start=None if row.all_day else start.strftime("%H:%M"),
        end_date=end.date() if end else None,
        end=end.strftime("%H:%M") if end and not row.all_day else None,
        days=days,
        place=row.place,
        notes=row.notes,
        evidence=[
            EvidenceOut(
                id=e.id,
                source=cast("Source", e.source),
                title=e.title,
                link=e.link,
                place=e.place,
                lat=e.lat,
                lon=e.lon,
                people=e.people or [],
                seen=_seen(e),
            )
            for e in row.evidence
        ],
    )


def _times(b: EntryIn) -> tuple[datetime.datetime, datetime.datetime | None, bool]:
    zone = settings.timezone()
    all_day = b.start is None
    if all_day and b.end is not None:
        raise ValueError("Give a start time as well as an end time, or neither for all day.")
    start = datetime.datetime.combine(b.date, b.start or datetime.time(), zone)
    end = None
    if b.end is not None or b.end_date is not None:
        end_time = b.end if b.end is not None else (None if all_day else b.start)
        end = datetime.datetime.combine(b.end_date or b.date, end_time or datetime.time(), zone)
        if end < start:
            raise ValueError("The end is before the start.")
    return start.astimezone(datetime.UTC), end.astimezone(datetime.UTC) if end else None, all_day


def _clean(text: str | None) -> str | None:
    return (text or "").strip() or None


def _get(db: Session, entry_id: int) -> Entry:
    row = db.get(Entry, entry_id)
    if row is None:
        raise KeyError(f"There is no entry {entry_id}.")
    return row


def get(db: Session, entry_id: int) -> EntryOut:
    return out(_get(db, entry_id))


def month(db: Session, month: str) -> list[EntryOut]:
    """Every entry with a day in `YYYY-MM`, in order."""
    try:
        first = datetime.datetime.strptime(month, "%Y-%m").date()
    except ValueError as e:
        raise ValueError(f"{month!r} is not a month, such as 2026-03.") from e
    after = (first + datetime.timedelta(32)).replace(day=1)
    zone = settings.timezone()
    lo, hi = (datetime.datetime.combine(d, datetime.time(), zone).astimezone(datetime.UTC) for d in (first, after))
    q = (
        select(Entry)
        .where(Entry.start_at < hi, or_(Entry.start_at >= lo, Entry.end_at >= lo))
        .order_by(Entry.start_at, Entry.id)
    )
    now = _now()
    return [out(r, now) for r in db.scalars(q)]


def save(db: Session, b: EntryIn, entry_id: int | None = None) -> EntryOut:
    """Add an entry, or replace what was typed about one (its evidence and confirmation stay)."""
    title = b.title.strip()
    if not title:
        raise ValueError("Give the entry a title.")
    start, end, all_day = _times(b)
    now = _now()
    if entry_id is None:
        row = Entry(title=title, kind=b.kind, start_at=start, created=now, updated=now)
        db.add(row)
    else:
        row = _get(db, entry_id)
    row.title, row.kind, row.start_at, row.end_at, row.all_day = title, b.kind, start, end, all_day
    row.place, row.notes, row.updated = _clean(b.place), _clean(b.notes), now
    db.commit()
    return out(row)


def confirm(db: Session, entry_id: int, confirmed: bool) -> EntryOut:
    row = _get(db, entry_id)
    row.confirmed_by_hand, row.updated = confirmed, _now()
    db.commit()
    return out(row)


def remove(db: Session, entry_id: int) -> EntryOut:
    row = _get(db, entry_id)
    gone = out(row)
    db.delete(row)
    db.commit()
    return gone


def add_evidence(db: Session, entry_id: int, b: EvidenceIn) -> EntryOut:
    row = _get(db, entry_id)
    link, ref = _clean(b.link), _clean(b.ref)
    # A link is followed from the page: only web addresses, never `javascript:` or `data:`.
    if link and urlsplit(link).scheme not in ("http", "https"):
        raise ValueError("A link starts with http:// or https://.")
    if ref and db.scalar(select(Evidence.id).where(Evidence.source == b.source, Evidence.ref == ref)) is not None:
        raise ValueError("That source is already attached to an entry.")
    row.evidence.append(
        Evidence(
            source=b.source,
            title=b.title.strip(),
            created=_now(),
            ref=ref,
            link=link,
            place=_clean(b.place),
            lat=b.lat,
            lon=b.lon,
            people=[p.strip() for p in b.people if p.strip()],
            start_at=_aware(b.start_at),
            end_at=_aware(b.end_at),
        )
    )
    db.commit()
    return out(row)


def remove_evidence(db: Session, entry_id: int, evidence_id: int) -> EntryOut:
    row = _get(db, entry_id)
    found = next((e for e in row.evidence if e.id == evidence_id), None)
    if found is None:
        raise KeyError(f"Entry {entry_id} has no source {evidence_id}.")
    row.evidence.remove(found)
    db.commit()
    return out(row)


def count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Entry)) or 0
