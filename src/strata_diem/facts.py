"""Everything a source says beyond time, place and title, in one plain shape (`Evidence.details`) whether it came
live from Google or from an export, and how it is listed on the page. Pure."""

import html
import re
from typing import Any, cast

MOST = 4000  # a description or invitation can be pages long


def text(value: object) -> str:
    """Plain text from a field Google may send as HTML."""
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", str(value or ""))
    s = html.unescape(re.sub(r"<[^>]*>", "", s))
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()[:MOST]


def snippet(body: str) -> str:
    """The opening of a mail as words: some senders put a web page where the plain text should be."""
    if re.match(r"\s*<(!|[a-z][a-z0-9]*[\s/>])", body, re.IGNORECASE):  # a tag, not "<ada@...>"
        body = re.sub(r"<[^>]*$", "", text(re.sub(r"(?is)<(style|head|script)\b.*?(</\1>|$)", "", body)))
    return " ".join(body.split())[:300]


def _who(value: object) -> str:
    d = cast("dict[str, Any]", value) if isinstance(value, dict) else {}
    return str(d.get("displayName") or d.get("name") or d.get("email") or "")


def _kept(details: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in details.items() if v}


def from_google(raw: dict[str, Any] | None, calendar: str | None) -> dict[str, Any]:
    """The readable parts of a Google event; the whole of it stays in `google_events.raw`."""
    r = raw or {}
    guests = cast("list[dict[str, Any]]", r.get("attendees") or [])
    links = [str(r.get("hangoutLink") or "")]
    links += [str(e.get("uri") or "") for e in r.get("conferenceData", {}).get("entryPoints", [])]
    links += [str(a.get("fileUrl") or "") for a in r.get("attachments", [])]
    links.append(str(r.get("source", {}).get("url") or ""))
    return _kept(
        {
            "calendar": calendar,
            "description": text(r.get("description")),
            "organizer": _who(r.get("organizer")),
            "creator": _who(r.get("creator")),
            "guests": [
                _kept({"name": g.get("displayName"), "email": g.get("email"), "response": g.get("responseStatus")})
                for g in guests
                if not g.get("self") and not g.get("resource")
            ],
            "response": next((g.get("responseStatus") for g in guests if g.get("self")), None),
            "status": r.get("status"),
            "links": list(dict.fromkeys(x for x in links if x)),
            "timezone": r.get("start", {}).get("timeZone"),
            "created": r.get("created"),
            "updated": r.get("updated"),
            "repeats": "yes" if r.get("recurringEventId") else None,
        }
    )


def from_export(
    description: str | None,
    organizer: str | None,
    status: str | None,
    timezone: str | None,
    categories: str | None,
    guests: list[dict[str, str]] | None,
) -> dict[str, Any]:
    return _kept(
        {
            "description": text(description),
            "organizer": (organizer or "").removeprefix("mailto:"),
            "guests": guests,
            "status": (status or "").lower(),
            "timezone": timezone,
            "categories": categories,
        }
    )


def people(details: dict[str, Any]) -> list[str] | None:
    """Who else was asked, without those who said no."""
    guests = cast("list[dict[str, str]]", details.get("guests") or [])
    names = [g.get("name") or g.get("email") or "" for g in guests if g.get("response") != "declined"]
    return [n for n in names if n][:100] or None


LABELS = (
    ("why", "Matched on"),
    ("from", "From"),
    ("snippet", "Says"),
    ("calendar", "Calendar"),
    ("description", "Description"),
    ("organizer", "Organiser"),
    ("response", "Your reply"),
    ("links", "Links"),
)


def listed(details: dict[str, Any] | None) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for key, label in LABELS:
        value = (details or {}).get(key)
        if key == "snippet":
            value = snippet(str(value or ""))  # what was kept before mail was tidied
        if value:
            out.append(
                (label, "\n".join(map(str, cast("list[object]", value))) if isinstance(value, list) else str(value))
            )
    return out
