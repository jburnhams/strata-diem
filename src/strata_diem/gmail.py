"""Searching your Gmail for one occasion's booking, live (`gmail.readonly`, the sign-in `google.py` made). Current where
the loaded export is not, and Gmail's own search reads attachment names. Nothing is changed or marked."""

import base64
import datetime
import time
from typing import Any, cast

from strata_python.http import Reply

from strata_diem import facts, google
from strata_diem.matching import Occasion, words

API = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
EACH = 8  # results read per search
TRIES = 4
QUOTA_WAIT = 20.0  # seconds, growing: the limit is per minute
BEFORE = datetime.timedelta(days=365)  # tickets are often bought a year ahead
AFTER = datetime.timedelta(days=3)
BOOKED = '{confirmation confirmed "box office" ticket e-ticket booking reservation "order number" filename:pkpass}'


def queries(o: Occasion) -> list[str]:
    """Searches that each catch a different kind of trace: a booking, a ticket file, the date, your own replies."""
    lo, hi = o.day - BEFORE, o.day + AFTER
    when = f"after:{lo:%Y/%m/%d} before:{hi:%Y/%m/%d} -in:spam -in:chats"
    named = list(dict.fromkeys(w.replace('"', "") for w in [*words(o.title), *words(o.place)]))[:6]
    if not named:
        return []
    any_of = "{" + " ".join(named) + "}"
    day = f'{{"{o.day.day} {o.day:%B}" "{o.day:%B} {o.day.day}" "{o.day.day} {o.day:%b}"}}'
    return [
        f"{any_of} {BOOKED} -category:promotions {when}",
        f"{any_of} has:attachment filename:pdf {when}",
        f"{any_of} {day} -category:promotions {when}",
        f"{any_of} from:me {when}",
    ]


class Gmail:
    def __init__(self, account: str) -> None:
        self.account = account
        self.token = google.access(account)

    def ids(self, q: str) -> list[tuple[str, str]]:
        """(message id, thread id) of what `q` finds, best first."""
        r = self._get(API, {"q": q, "maxResults": str(EACH)})
        found = google.answer(r, "a mail search").get("messages", [])
        return [(str(m["id"]), str(m["threadId"])) for m in found]

    def every(self, q: str, most: int) -> list[tuple[str, str]]:
        """`ids`, page after page."""
        found: list[tuple[str, str]] = []
        params = {"q": q, "maxResults": "500"}
        while len(found) < most:
            page = google.answer(self._get(API, params), "a mail search")
            found += [(str(m["id"]), str(m["threadId"])) for m in page.get("messages", [])]
            if "nextPageToken" not in page:
                break
            params = params | {"pageToken": str(page["nextPageToken"])}
        return found[:most]

    def thread(self, ident: str) -> list[dict[str, Any]]:
        url = API.removesuffix("messages") + f"threads/{ident}"
        return google.answer(self._get(url, {"format": "full"}), "a thread").get("messages", [])

    def message(self, ident: str) -> dict[str, Any]:
        return google.answer(self._get(f"{API}/{ident}", {"format": "full"}), "a message")

    def _get(self, url: str, params: dict[str, str]) -> Reply:
        """`google.get`, waiting out Gmail's per-minute quota (reported as a 403 as well as a 429), and signing in
        again when the access token has run out: it lasts an hour, and a run over years of mail lasts far longer."""
        waits = 0
        renewed = False
        while True:
            r = google.get(url, self.token, params)
            if r.status == 401 and not renewed:
                self.token, renewed = google.access(self.account), True
            elif waits < TRIES - 1 and (
                r.status == 429 or (r.status == 403 and ("Quota exceeded" in r.text() or "ateLimit" in r.text()))
            ):
                waits += 1
                time.sleep(QUOTA_WAIT * waits)
            else:
                return r


def _parts(part: dict[str, Any]) -> list[dict[str, Any]]:
    return [part, *(p for child in part.get("parts", []) for p in _parts(child))]


def _decode(part: dict[str, Any]) -> str:
    data = str(part.get("body", {}).get("data") or "")
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def read(message: dict[str, Any]) -> dict[str, Any]:
    """What matching needs of a full Gmail message."""
    payload = cast("dict[str, Any]", message.get("payload") or {})
    headers = {str(h["name"]).lower(): str(h["value"]) for h in payload.get("headers", [])}
    parts = _parts(payload)
    plain = "\n".join(_decode(p) for p in parts if p.get("mimeType") == "text/plain")
    rich = "" if plain.strip() else "\n".join(facts.text(_decode(p)) for p in parts if p.get("mimeType") == "text/html")
    labels = set(cast("list[str]", message.get("labelIds") or []))
    return {
        "subject": headers.get("subject", ""),
        "sender": headers.get("from", ""),
        "message_id": headers.get("message-id", "").strip("<> "),
        "body": (plain or rich)[:20000],
        "files": tuple(str(p["filename"]) for p in parts if p.get("filename")),
        "bulk": "CATEGORY_PROMOTIONS" in labels or "list-unsubscribe" in headers,
        "at": datetime.datetime.fromtimestamp(int(message.get("internalDate", 0)) / 1000, datetime.UTC),
        "thread": str(message.get("threadId") or ""),
    }
