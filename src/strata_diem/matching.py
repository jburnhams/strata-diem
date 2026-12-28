"""Does this email belong to that calendar entry? Pure, so the weights can be tuned against real mail.

A calendar entry typed by hand is often only a day and a rough title; its booking and tickets say the same words, the
same date, or mean the same thing (embedding similarity). No one clue is enough: the words must agree with something
that ties the mail to the occasion."""

import datetime
import re
from dataclasses import dataclass

RULES = "m1"  # bump to have everything looked for again
KEEP = 0.55
# say nothing about which occasion it is
COMMON = frozenset(
    [
        "a",
        "an",
        "and",
        "at",
        "the",
        "to",
        "of",
        "in",
        "on",
        "for",
        "with",
        "from",
        "by",
        "or",
        "my",
        "our",
        "your",
        "is",
        "be",
        "go",
        "going",
        "see",
        "get",
        "new",
        "lunch",
        "dinner",
        "breakfast",
        "drinks",
        "meet",
        "meeting",
        "call",
        "catch",
        "up",
        "day",
        "night",
        "morning",
        "evening",
        "weekend",
        "week",
        "trip",
        "visit",
        "party",
        "birthday",
        "holiday",
        "home",
        "work",
        "office",
        "appointment",
        "event",
        "booking",
        "tickets",
        "ticket",
    ]
)
BOOKING = re.compile(
    r"\b(book(ing|ed)|e-?tickets?|tickets?|order|confirm(ation|ed)|reservation|itinerary|receipt|box office)\b"
)
TICKET_FILE = re.compile(
    r"\.pkpass$|(ticket|booking|confirmation|itinerary|boarding|reservation|order|receipt).*\.pdf$"
)
# said by mail that sells, not by mail that records a sale
ADVERT = re.compile(
    r"on sale|book now|don'?t miss|last chance|\d+% off|newsletter|what'?s on|coming soon|just announced|presale|"
    r"recommended for you|view in (your )?browser"
)
CONFIRMS = re.compile(
    r"(booking|order|reservation|payment) (is )?(confirm|ref|number|no\b)|thank(s| you) for (your )?(booking|order|purchas)|"
    r"your (e-?)?(tickets?|booking|order|reservation)\b"
)
MONTHS = "january february march april may june july august september october november december".split()  # noqa: SIM905


@dataclass(frozen=True)
class Occasion:
    title: str
    day: datetime.date
    place: str | None = None


@dataclass(frozen=True)
class Mail:
    subject: str
    sender: str
    body: str = ""
    files: tuple[str, ...] = ()  # attachment names
    bulk: bool = False  # mailing list or advert, as the headers and labels have it
    replied: bool = False  # you wrote in this thread: an arrangement made in person


@dataclass(frozen=True)
class Verdict:
    score: float
    why: list[str]


def words(value: str | None) -> list[str]:
    """The words that tell one occasion from another."""
    found = re.findall(r"[^\W_]+(?:'[^\W_]+)?", (value or "").lower())
    return list(dict.fromkeys(w for w in found if len(w) > 2 and w not in COMMON and not w.isdigit()))


def dates(day: datetime.date) -> re.Pattern[str]:
    """The ways a confirmation writes `day`."""
    month = MONTHS[day.month - 1]
    m = rf"(?:{month}|{month[:3]}\.?)"
    d = rf"0?{day.day}(?:st|nd|rd|th)?"
    return re.compile(
        rf"(?<![\w/])(?:{d}\s+(?:of\s+)?{m}(?!\w)|{m}\s+{d}(?!\w)|{day.isoformat()}"
        rf"|0?{day.day}[/.]0?{day.month}[/.](?:{day.year}|{day.year % 100:02d})(?!\d))"
    )


def _share(wanted: list[str], text: str) -> float:
    if not wanted:
        return 0.0
    return sum(bool(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text)) for w in wanted) / len(wanted)


def judge(o: Occasion, mail: Mail, similarity: float = 0.0) -> Verdict | None:
    """A score and its reasons, or None when the mail is not good enough to show."""
    subject, sender, body = mail.subject.lower(), mail.sender.lower(), mail.body.lower()
    title, place = words(o.title), words(o.place)
    in_subject, anywhere = _share(title, subject), _share(title, f"{subject}\n{sender}\n{body}")
    where = _share(place, f"{subject}\n{body}")
    dated = bool(dates(o.day).search(f"{subject}\n{body}"))
    ticket = any(TICKET_FILE.search(f.lower()) for f in mail.files)
    confirms = bool(CONFIRMS.search(f"{subject}\n{sender}\n{body[:1500]}"))
    booking = ticket or confirms or bool(BOOKING.search(f"{subject}\n{sender}"))
    advert = not (ticket or confirms or mail.replied) and (
        mail.bulk or bool(ADVERT.search(f"{subject}\n{body[:1500]}"))
    )
    why: list[str] = []
    if anywhere:
        why.append("title words" + (" in the subject" if in_subject else ""))
    if dated:
        why.append("the date")
    if where >= 0.5:
        why.append("the place")
    if ticket:
        why.append("a ticket attached")
    elif confirms:
        why.append("a confirmation")
    elif booking:
        why.append("looks like a booking")
    if mail.replied:
        why.append("you replied")
    if similarity >= 0.6:
        why.append("similar meaning")
    # words alone are chatter, and a date alone is anybody's: something must name it and something must tie it down
    named = anywhere >= 0.5 or where >= 0.5 or similarity >= 0.65
    tied = dated or ((booking or mail.replied) and anywhere >= 0.5) or (in_subject >= 0.5 and similarity >= 0.6)
    score = (
        0.2 * in_subject
        + 0.2 * anywhere
        + 0.35 * dated
        + 0.15 * where
        + 0.15 * booking
        + 0.15 * ticket
        + 0.15 * mail.replied
        + min(max(similarity - 0.45, 0.0), 0.3)
    )
    # an advert names the show and its date as well as a ticket does: never enough on its own
    return Verdict(round(score, 3), why) if named and tied and not advert and score >= KEEP else None
