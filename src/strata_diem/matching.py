"""Does this email belong to that calendar entry? Pure, so the weights can be tuned against real mail.

A calendar entry typed by hand is often only a day and a rough title; its booking and tickets say the same words, the
same date, or mean the same thing (embedding similarity). No one clue is enough: the words must agree with something
that ties the mail to the occasion."""

import datetime
import re
from dataclasses import dataclass
from itertools import pairwise

RULES = "m2"  # bump to have everything looked for again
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
        *[
            "are",
            "was",
            "were",
            "will",
            "can",
            "you",
            "we",
            "they",
            "it",
            "its",
            "this",
            "that",
            "these",
            "what",
            "how",
            "all",
            "not",
            "but",
            "out",
            "now",
            "here",
            "there",
        ],
        *[
            "into",
            "off",
            "about",
            "some",
            "new",
            "see",
            "me",
            "us",
            "them",
            "then",
            "than",
            "just",
            "over",
            "after",
            "before",
        ],
        *[
            "mon",
            "tue",
            "wed",
            "thu",
            "fri",
            "sat",
            "sun",
            "jan",
            "feb",
            "mar",
            "apr",
            "may",
            "jun",
            "jul",
            "aug",
            "sep",
            "oct",
            "nov",
            "dec",
        ],
        *["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
        *[
            "january",
            "february",
            "march",
            "april",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
    ]
)
# a title that is one of these and a word or two more is only a venue: every visit's mail says it
VENUE = frozenset(["theatre", "theater", "cinema", "club", "arena", "stadium", "museum", "gallery"])
# name a kind of place or occasion, not which one: they count only beside a word that does
GENERIC = frozenset(
    [
        "theatre",
        "theater",
        "cinema",
        "hotel",
        "studio",
        "centre",
        "center",
        "hall",
        "club",
        "station",
        "square",
        "street",
        "road",
        "house",
        "park",
        "race",
        "train",
        "flight",
        "screen",
        "upstairs",
        "downstairs",
        "stay",
        "live",
        "show",
        "festival",
        "london",
        "end",
        "west",
        "east",
        "north",
        "south",
    ]
)
# links (which can carry a meeting's password), addresses and UK postcodes
NOISE = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+|\b[a-z]{1,2}\d[a-z\d]?\s*\d[a-z]{2}\b")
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

    @property
    def dated(self) -> bool:
        return "the date" in self.why


def words(value: str | None) -> list[str]:
    """The words that tell one occasion from another."""
    plain = NOISE.sub(" ", (value or "").lower())
    found = re.findall(r"[^\W_]+(?:'[^\W_]+)?", plain)
    return list(dict.fromkeys(w for w in found if len(w) > 2 and w not in COMMON and not w.isdigit()))


def dates(day: datetime.date) -> re.Pattern[str]:
    """The ways a confirmation writes `day`."""
    month = MONTHS[day.month - 1]
    m = rf"(?:{month}|{month[:3]}\.?)"
    d = rf"0?{day.day}(?:st|nd|rd|th)?"
    # "12-13th june" and "12th & 13th june" name both days
    d = rf"(?:{d}(?=\s*(?:-|\u2013|&|and|to)\s*\d{{1,2}}(?:st|nd|rd|th)?\s+{m})(?:\s*(?:-|\u2013|&|and|to)\s*\d{{1,2}}(?:st|nd|rd|th)?)|{d})"
    return re.compile(
        rf"(?<![\w/])(?:{d}\s+(?:of\s+)?{m}(?!\w)|{m}\s+{d}(?!\w)|{day.isoformat()}"
        rf"|0?{day.day}[/.]0?{day.month}[/.](?:{day.year}|{day.year % 100:02d})(?!\d))"
    )


def _share(wanted: list[str], text: str) -> float:
    if not wanted:
        return 0.0
    return sum(bool(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text)) for w in wanted) / len(wanted)


def _numbered(title: str, text: str) -> bool:
    """A name with its number ("harbour 50"), which the words alone would drop."""
    pairs = re.findall(r"([^\W\d_]{3,})\s+(\d{2,4})(?!\d)", NOISE.sub(" ", title.lower()))
    return any(w not in COMMON and re.search(rf"(?<!\w){re.escape(w)}\W{{0,3}}{n}(?!\d)", text) for w, n in pairs)


def _phrase(wanted: list[str], text: str) -> bool:
    """Two of the title's words side by side, as a venue or a show writes its name ("harbour arts", "harbourarts")."""
    return any(re.search(rf"(?<!\w){re.escape(a)}\W{{0,3}}{re.escape(b)}", text) for a, b in pairwise(wanted))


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
    heading = f"{subject}\n{sender}"
    telling = [w for w in [*title, *place] if w not in GENERIC]
    told = sum(bool(re.search(rf"(?<!\w){re.escape(w)}", heading)) for w in dict.fromkeys(telling))
    phrase = _phrase(title, heading) or _phrase(place, heading) or _numbered(o.title, heading)
    specific = [w for w in place if w not in GENERIC]
    # words alone are chatter, and a date alone is anybody's: something must name it and something must tie it down.
    # "theatre" names nothing: a word that tells which one, or two of the words side by side.
    named = (
        phrase
        or (
            any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", f"{heading}\n{body}") for w in telling)
            and (
                _share([w for w in title if w not in GENERIC], f"{heading}\n{body}") >= 0.5
                or (len(specific) >= 2 and _share(specific, f"{heading}\n{body}") > 0.5)
            )
        )
        or (
            # the booking system of the place itself, on the day: "Appointment confirmed for 12 March" says no title
            dated and booking and bool(specific) and _share(specific, sender) == 1
        )
        or (similarity >= 0.65 and bool(anywhere))
    )
    # without its date, one shared word could be any other booking: the heading has to say which
    venue_only = len(title) <= 2 and any(w in VENUE for w in title)
    tied = dated or (
        not venue_only
        and (booking or mail.replied)
        and (phrase or told >= 2 or (ticket and told and told == len(set(telling))))
    )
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
