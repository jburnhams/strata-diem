"""Find the mail behind each calendar entry and attach it as a source: the booking, the tickets, the thread where you
arranged it. Two places are searched: the loaded mail export (schema `gmail`, strata-takeout, read-only, with its
embeddings) and Gmail itself (`gmail.py`). `matching.py` decides. An email you remove stays removed."""

import datetime
import hashlib
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import quote

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text, func, inspect, or_, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from strata_python.clients import models as service
from strata_python.db.vectors import Vector, nearest

from strata_diem import gmail, google, sources
from strata_diem.matching import RULES, Mail, Occasion, Verdict, judge, words
from strata_diem.models import Entry, Evidence

log = logging.getLogger("strata_diem.mail")
MOST = 3  # emails kept per entry
CLOSEST = 40
WORDED = 60
REMEMBERED = 2000  # Gmail messages held between entries


class Theirs(DeclarativeBase):  # strata-takeout's tables, the columns read here; never created by this app
    pass


class Message(Theirs):
    __tablename__ = "messages"
    __table_args__ = {"schema": "gmail"}  # noqa: RUF012
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account: Mapped[str] = mapped_column(String(32))
    at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))
    message_id: Mapped[str | None] = mapped_column(Text)
    thread_id: Mapped[str | None] = mapped_column(String(32))
    from_addr: Mapped[str | None] = mapped_column(Text)
    from_name: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)
    labels: Mapped[str | None] = mapped_column(Text)
    size: Mapped[int] = mapped_column(BigInteger)
    has_unsubscribe: Mapped[bool] = mapped_column(Boolean)
    is_bulk: Mapped[bool] = mapped_column(Boolean)
    body_text: Mapped[str | None] = mapped_column(Text)


class Attachment(Theirs):
    __tablename__ = "attachments"
    __table_args__ = {"schema": "gmail"}  # noqa: RUF012
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str | None] = mapped_column(Text)


class Chunk(Theirs):
    __tablename__ = "chunks"
    __table_args__ = {"schema": "gmail"}  # noqa: RUF012
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list[float]] = mapped_column(Vector(1024))


@dataclass
class Candidate:
    mail: Mail
    at: datetime.datetime
    key: str  # the Message-ID, else where it came from
    link: str
    similarity: float = 0.0


@dataclass
class Matched:
    looked: int = 0  # entries searched for
    found: int = 0  # emails attached
    notes: tuple[str, ...] = ()  # what could not be searched


Embed = Callable[[Sequence[str]], list[list[float]]]


def embed(texts: Sequence[str]) -> list[list[float]]:
    """The query vectors, from the model the mail was embedded with (the service's `text-embed` role)."""
    return service.run("text-embed", {"texts": list(texts)}, "strata-diem", priority="high")["vectors"]


def _link(message_id: str | None, fallback: str) -> str:
    where = f"search/rfc822msgid:{quote(message_id, safe='')}" if message_id else f"all/{fallback}"
    return f"https://mail.google.com/mail/u/0/#{where}"


def _window(o: Occasion) -> tuple[datetime.datetime, datetime.datetime]:
    day = datetime.datetime.combine(o.day, datetime.time(), datetime.UTC)
    return day - gmail.BEFORE, day + gmail.AFTER


def loaded(db: Session, o: Occasion, vector: list[float] | None) -> list[Candidate]:
    """Candidates from the export: mail in the year before that names it, or means it."""
    lo, hi = _window(o)
    within = (Message.at >= lo, Message.at < hi)
    close: dict[int, float] = {}
    if vector:
        q = select(Chunk).join(Message, Message.id == Chunk.message_id)
        for chunk, distance in nearest(db, Chunk.embedding, vector, k=CLOSEST, where=within, select=q):
            close[chunk.message_id] = max(close.get(chunk.message_id, 0.0), 1 - distance)
    named = list(dict.fromkeys([*words(o.title), *words(o.place)]))[:6]
    ids = set(close)
    if named:
        hit = or_(*(c.ilike(f"%{w}%") for w in named for c in (Message.subject, Message.body_text)))
        ids |= set(db.scalars(select(Message.id).where(*within, hit).order_by(Message.at.desc()).limit(WORDED)))
    if not ids:
        return []
    rows = list(db.scalars(select(Message).where(Message.id.in_(ids))))
    files: dict[int, list[str]] = {}
    for a in db.scalars(select(Attachment).where(Attachment.message_id.in_(ids), Attachment.filename.is_not(None))):
        files.setdefault(a.message_id, []).append(a.filename or "")
    threads = {m.thread_id for m in rows if m.thread_id}
    mine = select(Message.thread_id).where(
        Message.thread_id.in_(threads), func.concat(",", Message.labels, ",").like("%,sent,%")
    )
    replied = set(db.scalars(mine))
    return [
        Candidate(
            Mail(
                m.subject or "",
                f"{m.from_name or ''} <{m.from_addr or ''}>",
                m.body_text or "",
                tuple(files.get(m.id, ())),
                m.has_unsubscribe or m.is_bulk or "category promotions" in (m.labels or ""),
                m.thread_id in replied,
            ),
            sources.utc(m.at),
            (m.message_id or "").strip("<> ") or f"{m.account}:{m.id}",
            _link((m.message_id or "").strip("<> "), m.thread_id or ""),
            close.get(m.id, 0.0),
        )
        for m in rows
        if m.at
    ]


def live(box: gmail.Gmail, o: Occasion, read: dict[str, dict[str, Any]]) -> list[Candidate]:
    """Candidates from Gmail's search. `read` keeps messages between entries, as one mail matches several searches."""
    found: dict[str, str] = {}
    mine: set[str] = set()
    for q in gmail.queries(o):
        hits = box.ids(q)
        found |= dict(hits)
        if "from:me" in q:
            mine = {thread for _, thread in hits}
    out: list[Candidate] = []
    for ident, thread in found.items():
        if ident not in read:
            read[ident] = gmail.read(box.message(ident))
        m = read[ident]
        mail = Mail(m["subject"], m["sender"], m["body"], m["files"], m["bulk"], thread in mine)
        key = m["message_id"] or f"{box.account}:{ident}"
        out.append(Candidate(mail, m["at"], key, _link(m["message_id"], ident)))
    return out


def best(o: Occasion, candidates: list[Candidate]) -> list[tuple[Candidate, Verdict]]:
    """The few that qualify, one of each message, what either search knew about it put together."""
    merged: dict[str, Candidate] = {}
    for c in candidates:
        old = merged.get(c.key)
        if old:
            mail = replace(
                c.mail,
                body=max(old.mail.body, c.mail.body, key=len),
                files=old.mail.files or c.mail.files,
                replied=old.mail.replied or c.mail.replied,
            )
            c = replace(c, mail=mail, similarity=max(old.similarity, c.similarity))
        merged[c.key] = c
    judged = [(c, v) for c in merged.values() if (v := judge(o, c.mail, c.similarity))]
    judged.sort(key=lambda p: (-p[1].score, p[0].at))
    # beside mail that gives the date, one that does not must be nearly as good, or it is another visit's
    strongest = max((v.score for _, v in judged if v.dated), default=0.0)
    judged = [(c, v) for c, v in judged if v.dated or v.score >= 0.6 * strongest]
    # the same mail sent twice (a resend, a forward of a forward) is one piece of evidence
    once: dict[tuple[str, str, datetime.date], tuple[Candidate, Verdict]] = {}
    for c, v in judged:
        once.setdefault((c.mail.sender, c.mail.subject, c.at.date()), (c, v))
    return list(once.values())[:MOST]


def _asked(entry: Entry) -> tuple[Occasion, str] | None:
    """What to search for and the calendar event it stands for: only entries a calendar says something about."""
    row = next((e for e in entry.evidence if e.kind == "calendar" and not e.ignored), None)
    if row is None or row.ref is None:
        return None
    day = entry.day or sources.utc(entry.start_at).date()
    o = Occasion(row.title, day, row.place)
    return (o, row.ref) if words(o.title) or words(o.place) else None


def _key(o: Occasion, today: datetime.date) -> str:
    # still to come or only just gone: its tickets may not have arrived, so look again each day
    fresh = today.isoformat() if o.day >= today - datetime.timedelta(7) else ""
    return hashlib.sha256(f"{RULES}|{o.title}|{o.day}|{o.place}|{fresh}".encode()).hexdigest()


def _attach(db: Session, entry: Entry, event: str, picks: list[tuple[Candidate, Verdict]]) -> int:
    now = datetime.datetime.now(datetime.UTC)
    refs = {f"mail:{c.key}|{event}"[:300]: (c, v) for c, v in picks}
    for row in [r for r in entry.evidence if r.kind == "email" and not r.ignored and r.ref not in refs]:
        entry.evidence.remove(row)
        db.delete(row)
    new = 0
    for ref, (c, v) in refs.items():
        row = db.scalar(select(Evidence).where(Evidence.source == "gmail", Evidence.ref == ref))
        if row is None:
            row = Evidence(source="gmail", title="", created=now, ref=ref, kind="email")
            entry.evidence.append(row)
            new += 1
        elif row.ignored:
            continue
        elif row not in entry.evidence:  # its event moved to another entry
            entry.evidence.append(row)
        row.title, row.link, row.start_at = (c.mail.subject or "(no subject)")[:300], c.link, c.at
        row.details = {
            "why": ", ".join(v.why),
            "from": c.mail.sender,
            "snippet": " ".join(c.mail.body.split())[:300],
            "score": v.score,
        }
    return new


def run(
    db: Session, first: datetime.date, last: datetime.date, *, embedder: Embed | None = embed, again: bool = False
) -> Matched:
    """Look for the mail of every calendar entry on the days asked. Commits entry by entry, so a long run can stop and
    carry on, and no transaction waits on Gmail or the model."""
    sources.translated(db)
    result, notes = Matched(), dict[str, None]()
    today = datetime.datetime.now(datetime.UTC).date()
    q = select(Entry.id).where(Entry.day >= first, Entry.day <= last).order_by(Entry.day.desc(), Entry.id)
    ids = list(db.scalars(q))
    seen = inspect(db.connection())
    schema = None if db.get_bind().dialect.name == "sqlite" else "gmail"
    export = seen.has_table("messages", schema=schema)
    if not export:
        notes["the loaded mail (gmail.messages is not in this database)"] = None
    boxes: list[gmail.Gmail] = []
    for account in google.accounts():
        try:
            boxes.append(gmail.Gmail(account))
        except google.GoogleError as e:
            notes[str(e)] = None
    read: list[dict[str, dict[str, Any]]] = [{} for _ in boxes]
    db.commit()
    for entry_id in ids:
        entry = db.get(Entry, entry_id)
        asked = _asked(entry) if entry else None
        if entry is None or asked is None:
            continue
        o, event = asked
        key = _key(o, today)
        if entry.mail_key == key and not again:
            continue
        db.commit()  # nothing may stay open while the model and Gmail are asked
        for kept in read:  # a whole history reads tens of thousands of messages: keep the recent ones only
            if len(kept) > REMEMBERED:
                kept.clear()
        vector = None
        if export and embedder:
            try:
                vector = embedder([f"Booking confirmation or tickets: {o.title} {o.place or ''} {o.day:%d %B %Y}"])[0]
            except (service.Unavailable, service.JobFailed) as e:
                notes[f"search by meaning ({e})"] = None
                embedder = None
        complete = True
        candidates: list[Candidate] = []
        for box, kept in zip(boxes, read, strict=True):
            try:
                candidates += live(box, o, kept)
            except google.GoogleError as e:
                notes[str(e)] = None
                complete = False
        if export:
            candidates += loaded(db, o, vector)
        entry = db.get(Entry, entry_id)
        if entry is None:
            continue
        if complete:  # a search that failed says nothing about what is there, so nothing is taken away
            result.found += _attach(db, entry, event, best(o, candidates))
            entry.mail_key = key
        result.looked += 1
        db.commit()
    result.notes = tuple(notes)
    return result
