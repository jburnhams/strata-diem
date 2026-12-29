"""Find what the calendar never heard of: bookings, and appointments arranged by email.

Gmail's own search picks the candidates (booking and ticket mail; threads you wrote in), a model behind strata-models
reads each and says what was booked or agreed, and the answers are kept in `mail_reads`, so nothing is read twice.
`happenings` turns them into what the import proposes (`sources.read`). docs/mail.md has what was measured."""

import datetime
import hashlib
import logging
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote

from sqlalchemy.orm import Session
from strata_python.clients import models as service

from strata_diem import gmail, google, settings
from strata_diem.matching import GENERIC, words
from strata_diem.models import MailRead

log = logging.getLogger("strata_diem.discover")
VERSION = "d2"  # bump after changing the searches, the prompt or the schema: everything is read again
CHUNK = 40  # read, then saved: a long run loses little when it stops
FOUND = 20000  # search results taken at most
BOOKING_SEARCHES = (
    "category:reservations",
    "{filename:pkpass filename:ics filename:ticket filename:tickets filename:e-ticket filename:boarding}",
    '{subject:"your tickets" subject:"e-ticket" subject:"e-tickets" subject:"booking confirmation" '
    'subject:"order confirmation" subject:"reservation confirmed" subject:"confirmation of booking" '
    'subject:"confirmation of your order" subject:"your booking" from:boxoffice from:tickets} -category:promotions',
)
# your own words: a time agreed is nearly always written with one of these
REPLY_SEARCH = (
    'from:me {appointment meet meeting "see you" booking booked viewing visit "works for" "that works" '
    '"are you free" "are you available" "i can do"}'
)
NOT_BOOKINGS = re.compile(r"(?i)deliver|dispatch|shipped|parcel|sign[- ]?in|log[- ]?in|password|verify your|refund")
CALLED_OFF = re.compile(r"(?i)cancel|postpone|reschedul")  # read whatever else the subject says
QUOTED = re.compile(r"(\n\s*>|\nOn [^\n]{5,200}wrote:|\n-+ ?(Original|Forwarded)|\nFrom: ).*", re.DOTALL)
WHEN = re.compile(
    r"(?i)\b(mon|tues|wednes|thurs|fri|satur|sun)day\b|\btomorrow\b|\b\d{1,2}(st|nd|rd|th)\b|"
    r"\b\d{1,2} (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|\b\d{1,2}([:.]\d\d)? ?(am|pm)\b"
)
AGREED = ("booked", "agreed")


def _object(**properties: object) -> dict[str, object]:
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


_TEXT = {"type": "string"}
SCHEMA = _object(
    events={
        "type": "array",
        "items": _object(
            title=_TEXT,
            date=_TEXT,
            start=_TEXT,
            end_date=_TEXT,
            end=_TEXT,
            place=_TEXT,
            status={"type": "string", "enum": [*AGREED, "proposed", "cancelled"]},
        ),
    }
)
SYSTEM = """You read one email, or one email conversation, from the reader's own mailbox, for their diary of where they \
were and what they did. List the occasions at a particular date that the reader (or their household) booked, holds \
tickets for, or arranged: a show, a meal, a journey, a stay, a race, an appointment, a visit by a tradesperson, a \
meeting with someone.

Leave out: adverts and offers; events merely announced or suggested; parcel deliveries and shop orders; bills, \
renewals and deadlines; a date something was bought or written; other people's plans the reader takes no part in.

Each occasion:
- title: short, as it would read in a diary ("Macbeth, Harbour Theatre", "Flight LHR to HEL", "Boiler service").
- date: YYYY-MM-DD, the day it happens. Work out "next Tuesday" from when that message was sent. If the day cannot be \
told, leave the occasion out.
- start, end: HH:MM, 24-hour, local; "" if not given. end_date: YYYY-MM-DD only for something over several days, else "".
- place: venue or address; "" if not given.
- status: "booked" (bought or confirmed by a business), "agreed" (both sides agreed it), "proposed" (suggested, never \
agreed), "cancelled" (called off; after a change of date give the old date as cancelled and the new one).

Most mail shows no occasion: answer with an empty list. Never guess a date."""


@dataclass
class Unread:
    key: str
    fingerprint: str
    kind: str  # booking | reply
    at: datetime.datetime
    subject: str
    sender: str
    link: str
    prompt: str


@dataclass
class Discovered:
    candidates: int = 0  # mails and threads the searches found
    read: int = 0  # read by the model this time
    events: int = 0  # occasions booked or agreed among them
    failed: int = 0
    notes: tuple[str, ...] = ()


Reader = Callable[[Sequence[dict[str, Any]]], list[dict[str, Any] | None]]


def read_with_model(jobs: Sequence[dict[str, Any]]) -> list[dict[str, Any] | None]:
    """Each job's JSON answer from strata-models' `text` role (None where the model failed)."""
    model = str(settings.SETTINGS.get("mail_model")) or None
    out: list[dict[str, Any] | None] = []
    for r in service.run_many("text", list(jobs), "strata-diem", model=model):
        answer = r.get("json") if isinstance(r, dict) else None
        out.append(cast("dict[str, Any]", answer) if isinstance(answer, dict) else None)
    return out


def _fingerprint(part: str) -> str:
    return hashlib.sha256(f"{VERSION}|{part}".encode()).hexdigest()


def _link(where: str) -> str:
    return f"https://mail.google.com/mail/u/0/#{where}"


def _sent(at: datetime.datetime) -> str:
    return at.astimezone(settings.timezone()).strftime("%A %d %B %Y %H:%M")


def booking(box: gmail.Gmail, ident: str) -> Unread | None:
    """One booking-like mail as the model is asked about it; None for a delivery, a sign-in link and the like."""
    raw = box.message(ident)
    m = gmail.read(raw)
    if NOT_BOOKINGS.search(m["subject"]) and not CALLED_OFF.search(m["subject"]):
        return None
    files = ", ".join(m["files"][:8])
    prompt = (
        f"Sent: {_sent(m['at'])}\nFrom: {m['sender']}\nSubject: {m['subject']}\nAttachments: {files}\n\n"
        f"{m['body'][:8000]}"
    )
    where = m["message_id"]
    link = _link(f"search/rfc822msgid:{quote(where, safe='')}" if where else f"all/{ident}")
    return Unread(
        f"{box.account}:m:{ident}", _fingerprint(ident), "booking", m["at"], m["subject"], m["sender"], link, prompt
    )


def conversation(box: gmail.Gmail, thread: str, newest: str) -> Unread | None:
    """A thread you wrote in, as the model is asked about it; None unless a person answered and you named a time."""
    messages = [(gmail.read(m), "SENT" in m.get("labelIds", [])) for m in box.thread(thread)]
    theirs = [m for m, mine in messages if not mine and not m["bulk"]]
    own = "\n".join(QUOTED.sub("", m["body"]) for m, mine in messages if mine)
    if not theirs or not WHEN.search(own):
        return None
    first = messages[0][0]
    parts = [
        f"--- {_sent(m['at'])}, from {'the reader' if mine else m['sender']}\n{QUOTED.sub('', m['body'])[:1500]}"
        for m, mine in messages[-12:]
    ]
    return Unread(
        f"{box.account}:t:{thread}",
        _fingerprint(newest),
        "reply",
        first["at"],
        first["subject"],
        theirs[0]["sender"],
        _link(f"all/{thread}"),
        f"Subject: {first['subject']}\n\n" + "\n".join(parts),
    )


def candidates(
    box: gmail.Gmail, first: datetime.date, last: datetime.date
) -> Iterable[tuple[str, str, Callable[[], Unread | None]]]:
    """(key, fingerprint, fetch) of each mail or thread sent in `first`..`last` that may show an occasion."""
    when = f"after:{first:%Y/%m/%d} before:{last + datetime.timedelta(1):%Y/%m/%d} -in:spam -in:chats"
    mails: dict[str, None] = {}
    for q in BOOKING_SEARCHES:
        mails |= dict.fromkeys(ident for ident, _ in box.every(f"{q} {when}", FOUND))
    threads: dict[str, str] = {}
    for ident, thread in box.every(f"{REPLY_SEARCH} {when}", FOUND):
        threads[thread] = max(ident, threads.get(thread, ""))
    for ident in mails:
        yield f"{box.account}:m:{ident}", _fingerprint(ident), lambda i=ident: booking(box, i)
    for thread, newest in threads.items():
        yield f"{box.account}:t:{thread}", _fingerprint(newest), lambda t=thread, n=newest: conversation(box, t, n)


def clean(answer: dict[str, Any]) -> list[dict[str, str]]:
    """The model's occasions that have a real date, every value a short string."""
    out: list[dict[str, str]] = []
    for item in cast("list[object]", answer.get("events") or []):
        if not isinstance(item, dict):
            continue
        e = {str(k): str(v or "").strip()[:200] for k, v in cast("dict[str, object]", item).items()}
        try:
            datetime.date.fromisoformat(e.get("date", ""))
        except ValueError:
            continue
        if e.get("title"):
            out.append(e)
    return out


def _save(db: Session, batch: list[Unread], reader: Reader, result: Discovered) -> None:
    jobs = [{"system": SYSTEM, "prompt": u.prompt, "schema": SCHEMA, "max_tokens": 1500} for u in batch]
    db.commit()  # the model takes minutes on a busy machine: Postgres ends a transaction left idle that long
    for u, answer in zip(batch, reader(jobs), strict=True):
        if answer is None:
            result.failed += 1
            continue
        row = db.get(MailRead, u.key) or MailRead(key=u.key, kind=u.kind, at=u.at, fingerprint="")
        row.fingerprint, row.at, row.events = u.fingerprint, u.at, clean(answer)
        row.subject, row.sender, row.link = u.subject[:300], u.sender[:300], u.link
        db.add(row)
        result.read += 1
        result.events += sum(e.get("status") in AGREED for e in row.events)
    db.commit()


def run(
    db: Session,
    first: datetime.date,
    last: datetime.date,
    *,
    reader: Reader = read_with_model,
    limit: int | None = None,
    again: bool = False,
    progress: Callable[[Discovered], None] | None = None,
) -> Discovered:
    """Read the booking mail and your threads sent in `first`..`last` that have not been read yet (at most `limit`)."""
    result, notes = Discovered(), dict[str, None]()
    batch: list[Unread] = []
    try:
        for account in google.accounts():
            box = gmail.Gmail(account)
            for key, fingerprint, fetch in candidates(box, first, last):
                result.candidates += 1
                row = db.get(MailRead, key)
                known = row is not None and row.fingerprint == fingerprint
                db.commit()  # nothing stays open while Gmail and the model are asked
                if known and not again:
                    continue
                if (unread := fetch()) is None:
                    # remembered as showing nothing, so it is not fetched again
                    kind = "booking" if ":m:" in key else "reply"
                    row = row or MailRead(key=key, kind=kind, at=_EPOCH, fingerprint="")
                    row.fingerprint, row.events = fingerprint, []
                    db.add(row)
                    continue
                batch.append(unread)
                if len(batch) >= CHUNK or (limit and result.read + len(batch) >= limit):
                    _save(db, batch, reader, result)
                    batch = []
                    if progress:
                        progress(result)
                    if limit and result.read >= limit:
                        return result
        if batch:
            _save(db, batch, reader, result)
    except google.GoogleError as e:
        notes[str(e)] = None
    except (service.Unavailable, service.JobFailed) as e:
        notes[f"the model ({e})"] = None
    finally:
        db.commit()
        result.notes = tuple(notes)
    return result


_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC)


@dataclass
class Happening:
    """One occasion, however many mails spoke of it (confirmation, tickets, reminder)."""

    key: str
    title: str
    date: datetime.date
    start: datetime.time | None
    end_date: datetime.date | None
    end: datetime.time | None
    place: str | None
    status: str  # booked | agreed
    subject: str
    sender: str
    link: str | None


def _time(value: str) -> datetime.time | None:
    try:
        return datetime.time.fromisoformat(value)
    except ValueError:
        return None


def _date(value: str) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def telling(*values: str | None) -> set[str]:
    return {w for v in values for w in words(v) if w not in GENERIC}


def _same(a: dict[str, str], b: dict[str, str], one_sender: bool) -> bool:
    """Two accounts of one day are one occasion when they name the same thing, or one sender gives both the same start."""
    if a.get("start") and b.get("start") and a["start"] != b["start"]:
        return False
    if one_sender and a.get("start") and a.get("start") == b.get("start"):
        return True
    return bool(telling(a["title"], a.get("place")) & telling(b["title"], b.get("place")))


def happenings(reads: Iterable[MailRead]) -> list[Happening]:
    """Booked and agreed occasions, merged; what a later mail cancels is dropped."""
    found: list[tuple[MailRead, dict[str, str]]] = []
    for row in sorted(reads, key=lambda r: (r.at.replace(tzinfo=None), r.key)):
        for e in row.events:
            same = [p for p in found if p[1]["date"] == e["date"] and _same(p[1], e, p[0].sender == row.sender)]
            if e.get("status") == "cancelled":
                found = [p for p in found if p not in same]
            elif e.get("status") in AGREED:
                if same:  # the later mail knows more, or later news; keep what it leaves blank
                    old = same[0][1]
                    found[found.index(same[0])] = (
                        row,
                        old | {k: v for k, v in e.items() if v} | {"title": old["title"]},
                    )
                else:
                    found.append((row, e))
    out: list[Happening] = []
    for row, e in found:
        day = datetime.date.fromisoformat(e["date"])
        start = _time(e.get("start", ""))
        ident = " ".join(sorted(telling(e["title"]))) or e["title"].lower()
        out.append(
            Happening(
                key=f"mailed:{day}:{ident}"[:300],
                title=e["title"],
                date=day,
                start=start,
                end_date=_date(e.get("end_date", "")),
                end=_time(e.get("end", "")),
                place=e.get("place") or None,
                status=e["status"],
                subject=row.subject,
                sender=row.sender,
                link=row.link,
            )
        )
    return out
