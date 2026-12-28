"""The pipeline: what the sources say goes into the inbox (evidence with no entry yet), is grouped into happenings, and
each group becomes a proposed entry. Safe to run again: it keeps what you have touched and redoes what you have not."""

import datetime
from typing import cast

from pydantic import model_validator
from sqlalchemy import func, inspect, or_, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from strata_diem import grouping, settings, sources
from strata_diem.diary import Source
from strata_diem.models import Entry, Evidence, GoogleEvent

MOST_DAYS = 366
KINDS = {
    "stay": "visit",
    "journey": "journey",
    "activity": "activity",
    "calendar": "appointment",
    "booking": "event",
    "photo": "other",
}


class Range(ApiModel):
    first: datetime.date
    last: datetime.date

    @model_validator(mode="after")
    def _sane(self) -> "Range":
        if not 0 <= (self.last - self.first).days < MOST_DAYS:
            raise ValueError("Choose a first and last day, at most a year apart.")
        return self


class Imported(ApiModel):
    found: int
    new: int
    proposed: int
    nights: int  # nights of sleep used to cut the days
    missing: list[str]  # sources this database does not have


class InboxItem(ApiModel):
    id: int
    source: Source
    title: str
    day: datetime.date
    time: str | None
    entry_id: int | None
    entry_title: str | None
    ignored: bool


def _local(t: datetime.datetime, offset: datetime.timedelta) -> datetime.datetime:
    return sources.utc(t).astimezone(datetime.timezone(offset))


def _keep(db: Session, found: list[sources.Found], first: datetime.date, last: datetime.date) -> list[Evidence]:
    """Store what was found, and drop what an earlier run found that its source no longer says."""
    lo = datetime.datetime.combine(first, datetime.time(), datetime.UTC) - sources.MARGIN
    hi = datetime.datetime.combine(last, datetime.time(), datetime.UTC) + datetime.timedelta(1) + sources.MARGIN
    imported = select(Evidence).where(
        Evidence.kind.is_not(None), Evidence.kind != "email", Evidence.start_at >= lo, Evidence.start_at < hi
    )  # matched mail is `mail.py`'s to keep
    old = {(e.source, e.ref): e for e in db.scalars(imported)}
    now = datetime.datetime.now(datetime.UTC)
    kept: list[Evidence] = []
    for f in {(f.source, f.ref): f for f in found}.values():
        row = old.pop((f.source, f.ref), None)
        if row is None:
            # one may have moved in from outside the window
            row = db.scalar(select(Evidence).where(Evidence.source == f.source, Evidence.ref == f.ref))
        if row is None:
            row = Evidence(source=f.source, title=f.title, created=now, ref=f.ref)
            db.add(row)
        row.kind, row.title, row.start_at, row.end_at, row.all_day = f.kind, f.title, f.start, f.end, f.all_day
        row.place, row.lat, row.lon, row.link = f.place, f.lat, f.lon, f.link
        row.people, row.details = f.people, f.details
        kept.append(row)
    for row in old.values():
        entry = db.get(Entry, row.entry_id) if row.entry_id else None
        if not row.ignored and (entry is None or entry.proposed):
            if entry:
                entry.evidence.remove(row)
            db.delete(row)
        else:
            kept.append(row)
    db.flush()
    return kept


def _describe(rows: list[Evidence]) -> tuple[str, str, str | None]:
    """A proposed entry's title, kind and place, from the most telling of its evidence."""
    rank = {"calendar": 0, "booking": 1, "activity": 2, "journey": 3, "stay": 4, "photo": 5}
    best = min(rows, key=lambda r: (rank[cast("str", r.kind)], r.start_at, r.id))
    place = next((r.place for r in sorted(rows, key=lambda r: r.kind != "stay") if r.place), None)
    title = best.title
    if best.kind == "photo":
        title = "Photo" if len(rows) == 1 else f"{len(rows)} photos"
    return title[:200], KINDS[cast("str", best.kind)], place


def _propose(db: Session, rows: list[Evidence], sleeps: list[grouping.Sleep], span: Range) -> int:
    """Group what is not yet in an entry you have touched, and make (or update) a proposed entry of each group."""
    mine = {
        e.id: e
        for e in db.scalars(select(Entry).where(Entry.proposed, Entry.day >= span.first, Entry.day <= span.last))
    }
    others = {r.entry_id for r in rows if r.entry_id and r.entry_id not in mine}
    mine |= {e.id: e for e in db.scalars(select(Entry).where(Entry.proposed, Entry.id.in_(others)))}
    free = {r.id: r for r in rows if not r.ignored and (r.entry_id is None or r.entry_id in mine)}
    items = [
        grouping.Item(
            r.id, cast("str", r.kind), sources.utc(cast("datetime.datetime", r.start_at)),
            sources.utc(r.end_at) if r.end_at else None, r.lat, r.lon, r.all_day,
        )
        for r in free.values()
    ]  # fmt: skip
    grouping.assign_days(items, sleeps, settings.timezone())
    now = datetime.datetime.now(datetime.UTC)
    claimed: set[int] = set()
    made = 0
    for members in grouping.group(items):
        first = min(members, key=lambda m: (m.start, m.key))
        if not span.first <= first.day <= span.last:
            continue  # in the margin: its own run proposes it
        rs = [free[m.key] for m in members]
        entry = next((mine[r.entry_id] for r in rs if r.entry_id in mine and r.entry_id not in claimed), None)
        title, kind, place = _describe(rs)
        start = min(m.start for m in members)
        end = max((m.until for m in members), default=start)
        if entry is None:
            entry = Entry(title=title, kind=kind, start_at=start, created=now, updated=now, proposed=True)
            db.add(entry)
        entry.title, entry.kind, entry.place, entry.start_at = title, kind, place, start
        entry.end_at = end if end > start else None
        entry.all_day, entry.day, entry.updated = first.all_day, first.day, now
        entry.offset_minutes = int(first.offset.total_seconds() // 60)
        entry.lat, entry.lon = next(((r.lat, r.lon) for r in rs if r.lat is not None), (None, None))
        for r in rs:
            if r.entry_id and r.entry_id != entry.id and r.entry_id in mine:
                mine[r.entry_id].evidence.remove(r)
            if r not in entry.evidence:
                entry.evidence.append(r)
        db.flush()
        claimed.add(entry.id)
        made += 1
    for entry in mine.values():
        if entry.id not in claimed and not any(not r.ignored and r.kind != "email" for r in entry.evidence):
            for r in [r for r in entry.evidence if r.kind == "email" and not r.ignored]:
                entry.evidence.remove(r)  # found again for wherever its event went
                db.delete(r)
            entry.evidence.clear()  # what was set aside stays in the inbox
            db.delete(entry)
    return made


def first_day(db: Session) -> datetime.date | None:
    """The day of the earliest calendar event, live or exported."""
    sources.translated(db)
    found = [db.scalar(select(func.min(GoogleEvent.start_at)).where(~GoogleEvent.cancelled))]
    schema = None if db.get_bind().dialect.name == "sqlite" else "pim"
    if inspect(db.connection()).has_table("events", schema=schema):
        # a birthday or an empty date in an old export can claim any year
        since = datetime.datetime(2000, 1, 1, tzinfo=datetime.UTC)
        found.append(db.scalar(select(func.min(sources.events.c.start_at)).where(sources.events.c.start_at >= since)))
    return min((sources.utc(t).date() for t in found if t), default=None)


def years(first: datetime.date, last: datetime.date) -> list[Range]:
    """`first`..`last` in pieces one import takes."""
    out: list[Range] = []
    while first <= last:
        end = min(last, first + datetime.timedelta(MOST_DAYS - 1))
        out.append(Range(first=first, last=end))
        first = end + datetime.timedelta(1)
    return out


def run(db: Session, span: Range) -> Imported:
    reading = sources.read(db, span.first, span.last)
    before = set(db.scalars(select(Evidence.id)))
    rows = _keep(db, reading.found, span.first, span.last)
    proposed = _propose(db, rows, reading.sleeps, span)
    new = sum(r.id not in before for r in rows)
    db.commit()
    return Imported(
        found=len(reading.found), new=new, proposed=proposed, nights=len(reading.sleeps), missing=reading.missing
    )


def listing(db: Session, month: str) -> list[InboxItem]:
    """Everything the sources said that month, newest day first, with the entry each ended up in."""
    try:
        first = datetime.datetime.strptime(month, "%Y-%m").date()
    except ValueError as e:
        raise ValueError(f"{month!r} is not a month, such as 2026-03.") from e
    after = (first + datetime.timedelta(32)).replace(day=1)
    zone = settings.timezone()
    lo, hi = (datetime.datetime.combine(d, datetime.time(), zone).astimezone(datetime.UTC) for d in (first, after))
    day = datetime.timedelta(1)
    q = select(Evidence, Entry).outerjoin(Entry, Evidence.entry_id == Entry.id).where(
        Evidence.kind.is_not(None),
        Evidence.kind != "email",
        or_(Entry.day.between(first, after - day), Evidence.start_at.between(lo - day, hi + day)),
    )  # fmt: skip
    out: list[tuple[datetime.datetime, InboxItem]] = []
    for row, entry in db.execute(q).all():
        start = sources.utc(cast("datetime.datetime", row.start_at))
        minutes = entry.offset_minutes if entry else None
        local = start.astimezone(zone) if minutes is None else _local(start, datetime.timedelta(minutes=minutes))
        on = entry.day if entry and entry.day else local.date()
        if not first <= on < after:
            continue
        out.append(
            (
                start,
                InboxItem(
                    id=row.id, source=cast("Source", row.source), title=row.title, day=on,
                    time=None if row.all_day else local.strftime("%H:%M"), entry_id=row.entry_id,
                    entry_title=entry.title if entry else None, ignored=row.ignored,
                ),
            )
        )  # fmt: skip
    out.sort(key=lambda p: p[0])
    return sorted((i for _, i in out), key=lambda i: i.day, reverse=True)
