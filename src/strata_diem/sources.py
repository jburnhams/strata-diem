"""What the import reads: this app's own live Google Calendar events (`google.py`), and, read-only, what other jobs have
loaded into the shared database: stays, journeys and photo positions
(schema `location`, strata-takeout), calendar events (schema `pim`, strata-takeout) and sleep (schema `garmin`,
garmin-sync). Nothing here is ever written; a schema that is not there is reported, not silently skipped."""

import datetime
from dataclasses import dataclass, field
from typing import Any, cast

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, Integer, MetaData, String, Table, Text, inspect, select
from sqlalchemy.orm import Session

from strata_diem import discover, facts, google, settings
from strata_diem.grouping import Sleep
from strata_diem.models import GoogleCalendar, MailRead

SCHEMAS = ("location", "pim", "garmin", "gmail")
MARGIN = datetime.timedelta(days=2)
PHOTOS = ("google-photos", "iphone-photos")

theirs = MetaData()
stays = Table(
    "stays", theirs, Column("id", Integer, primary_key=True), Column("account", String(32)),
    Column("start_at", DateTime(timezone=True)), Column("end_at", DateTime(timezone=True)),
    Column("lat", Float), Column("lon", Float), Column("name", Text), Column("label", String(64)),
    schema="location",
)  # fmt: skip
journeys = Table(
    "journeys", theirs, Column("id", Integer, primary_key=True), Column("account", String(32)),
    Column("kind", String(8)), Column("start_at", DateTime(timezone=True)), Column("end_at", DateTime(timezone=True)),
    Column("start_lat", Float), Column("start_lon", Float), Column("distance_m", Float), Column("mode", String(64)),
    Column("mode_from", String(8)), schema="location",
)  # fmt: skip
points = Table(
    "points", theirs, Column("id", Integer, primary_key=True), Column("account", String(32)),
    Column("source", String(32)), Column("ext_id", Text), Column("at", DateTime(timezone=True)),
    Column("lat", Float), Column("lon", Float), Column("doubt", String(32)), Column("details", JSON),
    schema="location",
)  # fmt: skip
events = Table(
    "events", theirs, Column("id", Integer, primary_key=True), Column("account", String(32)),
    Column("uid", Text), Column("recurrence_id", Text), Column("summary", Text), Column("location", Text),
    Column("start_at", DateTime(timezone=True)), Column("end_at", DateTime(timezone=True)), Column("all_day", Boolean),
    Column("status", String(32)), Column("description", Text), Column("organizer", Text), Column("tz", String(64)),
    Column("categories", Text), schema="pim",
)  # fmt: skip
attendees = Table(
    "event_attendees", theirs, Column("id", Integer, primary_key=True), Column("event_id", Integer),
    Column("address", Text), Column("name", Text), Column("response", String(32)), schema="pim",
)  # fmt: skip
daily = Table(
    "daily", theirs, Column("kind", Text, primary_key=True), Column("date", Text, primary_key=True),
    Column("json", JSON), schema="garmin",
)  # fmt: skip


@dataclass
class Found:
    """One thing a source says, ready to be kept as evidence."""

    source: str
    kind: str
    ref: str
    title: str
    start: datetime.datetime
    end: datetime.datetime | None = None
    place: str | None = None
    lat: float | None = None
    lon: float | None = None
    link: str | None = None
    all_day: bool = False
    people: list[str] | None = None
    details: dict[str, Any] | None = None


@dataclass
class Reading:
    found: list[Found] = field(default_factory=list[Found])
    sleeps: list[Sleep] = field(default_factory=list[Sleep])
    missing: list[str] = field(default_factory=list[str])  # "schema.table" not in this database


def utc(t: datetime.datetime) -> datetime.datetime:
    return t.replace(tzinfo=datetime.UTC) if t.tzinfo is None else t.astimezone(datetime.UTC)


def _opt(t: datetime.datetime | None) -> datetime.datetime | None:
    return utc(t) if t else None


def _key(t: datetime.datetime) -> str:
    return utc(t).strftime("%Y%m%dT%H%M%SZ")


def sleep_of(data: object) -> Sleep | None:
    """One night from Garmin's dailySleep answer, whole or just its `dailySleepDTO` (garmin-sync stores the latter);
    None for a night it has no times for."""
    if not isinstance(data, dict):
        return None
    dto = cast("dict[str, Any]", data).get("dailySleepDTO", cast("dict[str, Any]", data))
    if not isinstance(dto, dict):
        return None
    d = cast("dict[str, Any]", dto)
    start, end, local = (d.get(k) for k in ("sleepStartTimestampGMT", "sleepEndTimestampGMT", "sleepEndTimestampLocal"))
    if not (isinstance(start, int) and isinstance(end, int) and isinstance(local, int)):
        return None
    at = [datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC) for ms in (start, end)]
    return Sleep(at[0], at[1], datetime.timedelta(milliseconds=local - end))


def _event(
    source: str,
    ref: str,
    title: str,
    start: datetime.datetime,
    end: datetime.datetime | None,
    all_day: bool,
    location: str | None,
    link: str | None,
    details: dict[str, Any],
) -> Found:
    if all_day and end:
        # calendars end an all-day event at the next midnight; the last day it is on is the one before
        end = max(start, end - datetime.timedelta(days=1))
    place = (location or "")[:200] or None
    return Found(
        source, "calendar", ref, title[:300], start, end, place=place, link=link, all_day=all_day,
        people=facts.people(details), details=details,
    )  # fmt: skip


def translated(db: Session) -> None:
    """SQLite (tests, a laptop) has no schemas: their tables sit beside the app's own."""
    if db.get_bind().dialect.name == "sqlite":
        db.bind = db.get_bind().execution_options(schema_translate_map=dict.fromkeys(SCHEMAS))


def _mailed(db: Session, r: Reading, lo: datetime.datetime, hi: datetime.datetime) -> None:
    """Bookings and arrangements `discover.py` read out of mail, except those a calendar already has that day."""
    zone = settings.timezone()
    calendar: dict[datetime.date, set[str]] = {}
    for f in r.found:
        calendar.setdefault(f.start.astimezone(zone).date(), set()).update(discover.telling(f.title, f.place))
    q = select(events.c.summary, events.c.location, events.c.start_at).where(
        events.c.start_at >= lo, events.c.start_at < hi
    )
    if inspect(db.connection()).has_table("events", schema=None if db.get_bind().dialect.name == "sqlite" else "pim"):
        for e in db.execute(q):
            calendar.setdefault(utc(e.start_at).astimezone(zone).date(), set()).update(
                discover.telling(e.summary, e.location)
            )
    for h in discover.happenings(db.scalars(select(MailRead))):
        start = datetime.datetime.combine(h.date, h.start or datetime.time(), zone).astimezone(datetime.UTC)
        if not lo <= start < hi or calendar.get(h.date, set()) & discover.telling(h.title, h.place):
            continue  # its mail is attached to the calendar's entry by `mail.py`
        end = None
        if h.end_date and h.end_date > h.date:
            last = datetime.datetime.combine(h.end_date, h.end or datetime.time(), zone)
            end = last.astimezone(datetime.UTC)
        elif h.start and h.end and h.end > h.start:
            end = datetime.datetime.combine(h.date, h.end, zone).astimezone(datetime.UTC)
        said = {"from": h.sender, "why": f"{h.status}: {h.subject}"}
        r.found.append(
            Found(
                "gmail", "booking", h.key, h.title, start, end, place=h.place, link=h.link, all_day=h.start is None,
                details=said,
            )
        )  # fmt: skip


def read(db: Session, first: datetime.date, last: datetime.date) -> Reading:
    """Everything that starts in `first`..`last`, with a margin so days can be cut properly at both ends."""
    translated(db)
    lo = datetime.datetime.combine(first, datetime.time(), datetime.UTC) - MARGIN
    hi = datetime.datetime.combine(last, datetime.time(), datetime.UTC) + datetime.timedelta(1) + MARGIN
    r = Reading()
    named = {(c.account, c.calendar): c.name for c in db.scalars(select(GoogleCalendar))}
    once: set[str] = set()  # the same event often comes live, from several exports and from several calendars
    for g in google.events(db, lo, hi):
        ref = f"event:{g.uid}:{_key(g.first_at or g.start_at)}"[:300]
        if ref in once or not (g.summary or g.cancelled):
            continue
        once.add(ref)
        if g.cancelled:
            continue  # claimed, so an older export cannot bring it back
        r.found.append(
            _event(
                # Google made it from a booking email: the same evidence as that email, not a second calendar
                "gmail" if g.event_type == "fromGmail" else "google_calendar",
                ref, g.summary, utc(g.start_at), _opt(g.end_at), g.all_day, g.location, g.link,
                facts.from_google(g.raw, named.get((g.account, g.calendar))),
            )
        )  # fmt: skip
    sqlite = db.get_bind().dialect.name == "sqlite"
    seen = inspect(db.connection())

    def has(t: Table) -> bool:
        there = seen.has_table(t.name, schema=None if sqlite else t.schema)
        if not there:
            r.missing.append(f"{t.schema}.{t.name}")
        return there

    _mailed(db, r, lo, hi)
    if has(stays):
        q = select(stays).where(stays.c.start_at >= lo, stays.c.start_at < hi)
        for s in db.execute(q):
            name = s.name or (s.label.capitalize() if s.label else None)
            r.found.append(
                Found(
                    "places", "stay", f"stay:{s.account}:{_key(s.start_at)}",
                    f"At {name}" if name else "Stayed somewhere", utc(s.start_at), utc(s.end_at),
                    place=name, lat=s.lat, lon=s.lon,
                )
            )  # fmt: skip
    if has(journeys):
        q = select(journeys).where(journeys.c.start_at >= lo, journeys.c.start_at < hi, journeys.c.kind == "journey")
        for j in db.execute(q):
            sport = j.mode_from == "activity"
            r.found.append(
                Found(
                    "places", "activity" if sport else "journey", f"journey:{j.account}:{_key(j.start_at)}",
                    f"{str(j.mode).replace('_', ' ').capitalize()}, {j.distance_m / 1000:.1f} km",
                    utc(j.start_at), utc(j.end_at), lat=j.start_lat, lon=j.start_lon,
                )
            )  # fmt: skip
    if has(points):
        # doubtful positions are mostly other people's pictures (shared albums, partners): not evidence of being there
        q = select(points).where(
            points.c.at >= lo, points.c.at < hi, points.c.source.in_(PHOTOS), points.c.doubt.is_(None)
        )
        for p in db.execute(q):
            details = cast("dict[str, Any]", p.details or {})
            r.found.append(
                Found(
                    "photo", "photo", f"photo:{p.source}:{p.ext_id}"[:300], str(details.get("title") or "Photo")[:300],
                    utc(p.at), lat=p.lat, lon=p.lon, link=details.get("url"),
                )
            )  # fmt: skip
    if has(events):
        guests: dict[int, list[dict[str, str]]] = {}
        if has(attendees):
            a = select(attendees).join(events, events.c.id == attendees.c.event_id)
            for g in db.execute(a.where(events.c.start_at >= lo, events.c.start_at < hi).order_by(attendees.c.id)):
                who = {"name": g.name, "email": g.address, "response": g.response}
                guests.setdefault(g.event_id, []).append({k: str(v) for k, v in who.items() if v})
        q = select(events).where(events.c.start_at >= lo, events.c.start_at < hi).order_by(events.c.id)
        for e in db.execute(q):
            if (e.status or "").upper() == "CANCELLED" or not e.summary:
                continue
            ref = f"event:{e.uid or e.summary}:{e.recurrence_id or _key(e.start_at)}"[:300]
            if ref in once:
                continue
            once.add(ref)
            start, end = utc(e.start_at), _opt(e.end_at)
            more = facts.from_export(e.description, e.organizer, e.status, e.tz, e.categories, guests.get(e.id))
            r.found.append(
                _event("google_calendar", ref, e.summary, start, end, bool(e.all_day), e.location, None, more)
            )
    if has(daily):
        q = select(daily.c.json).where(
            daily.c.kind == "sleep", daily.c.date >= lo.date().isoformat(), daily.c.date <= hi.date().isoformat()
        )
        r.sleeps = sorted((s for s in map(sleep_of, db.scalars(q)) if s), key=lambda s: s.end)
    return r
