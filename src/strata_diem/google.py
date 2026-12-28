"""Google Calendar, read live: sign in once per account, then fetch only what changed. Nothing is written to Google.

Sign-in is in two steps so it works without a browser on this machine: `login` prints a link, and after agreeing, the
browser lands on a 127.0.0.1 address that shows nothing; `login --finish <that address>` completes it. The refresh
token is kept in the app's home, readable by you alone. Events are kept in this app's own tables, which the import reads
beside the other sources."""

import base64
import datetime
import hashlib
import os
import secrets
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from strata_python.files import read_json, write_json_atomic
from strata_python.http import Http, Reply

from strata_diem import settings
from strata_diem.models import GoogleCalendar, GoogleEvent

API = "https://www.googleapis.com/calendar/v3"
# Gmail is asked for now, so reading booking emails later needs no second sign-in.
SCOPES = (
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/gmail.readonly",
)
REDIRECT = "http://127.0.0.1:8399/"
MOST_PAGES = 400  # an endlessly repeating event must not keep a sync going for ever
AHEAD = datetime.timedelta(days=730)


class GoogleError(RuntimeError):
    pass


def _http() -> Http:
    return Http("strata-diem", min_interval=0.05)


def _folder() -> str:
    return os.path.join(settings.SETTINGS.home(), "google")


def _file(account: str, suffix: str = "json") -> str:
    if not account.replace("-", "").replace("_", "").isalnum():
        raise GoogleError("An account is named with letters, numbers, - and _, such as main.")
    return os.path.join(_folder(), f"{account}.{suffix}")


def _save(path: str, data: dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    write_json_atomic(path, data)
    os.chmod(path, 0o600)


def accounts() -> list[str]:
    """The accounts signed in to."""
    if not os.path.isdir(_folder()):
        return []
    return sorted(n.removesuffix(".json") for n in os.listdir(_folder()) if n.endswith(".json"))


def answer(r: Reply, doing: str) -> dict[str, Any]:
    if not r.ok:
        raise GoogleError(f"Google refused {doing} ({r.status or r.error}): {r.text()[:300]}")
    return cast("dict[str, Any]", r.json())


def _form(url: str, fields: dict[str, str]) -> Reply:
    return _http().post(
        url, data=urlencode(fields).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"}
    )


def start_login(account: str, client_file: str) -> str:
    """The address to sign in at. `client_file` is the Desktop app client's JSON from the Google Cloud console."""
    client = cast("dict[str, dict[str, str]]", read_json(client_file) or {}).get("installed")
    if not client:
        raise GoogleError(f"{client_file} is not a Desktop app client file.")
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(16)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    _save(_file(account, "pending"), {"client": client, "verifier": verifier, "state": state})
    return (
        client["auth_uri"]
        + "?"
        + urlencode(
            {
                "client_id": client["client_id"],
                "redirect_uri": REDIRECT,
                "response_type": "code",
                "scope": " ".join(SCOPES),
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
    )


def finish_login(account: str, address: str) -> None:
    pending = read_json(_file(account, "pending"))
    if not pending:
        raise GoogleError("Run login first, without --finish.")
    query = parse_qs(urlsplit(address).query)
    if query.get("state") != [pending["state"]] or "code" not in query:
        raise GoogleError("That is not the address this sign-in ended on. Copy all of it, or start again.")
    client = pending["client"]
    r = _form(
        client["token_uri"],
        {
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "code": query["code"][0],
            "code_verifier": pending["verifier"],
            "grant_type": "authorization_code",
            "redirect_uri": REDIRECT,
        },
    )
    token = answer(r, "the sign-in").get("refresh_token")
    if not token:
        raise GoogleError("Google gave no refresh token; start the sign-in again.")
    _save(_file(account), {"client": client, "refresh_token": token})
    os.remove(_file(account, "pending"))


def access(account: str) -> str:
    kept = read_json(_file(account))
    if not kept:
        raise GoogleError(f"Not signed in as {account!r}: run `diem google login --account {account}`.")
    client = kept["client"]
    r = _form(
        client["token_uri"],
        {
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "refresh_token": kept["refresh_token"],
            "grant_type": "refresh_token",
        },
    )
    if r.status == 400 and "invalid_grant" in r.text():
        raise GoogleError(f"Google no longer accepts the sign-in for {account!r}: run `diem google login` again.")
    return cast("str", answer(r, "a token")["access_token"])


def get(url: str, token: str, params: dict[str, str]) -> Reply:
    return _http().get(url, params=params, headers={"Authorization": f"Bearer {token}"})


def _when(value: dict[str, str]) -> tuple[datetime.datetime, bool]:
    """A `start` or `end`: a day (all day, kept as its midnight UTC) or an instant."""
    if "date" in value:
        day = datetime.date.fromisoformat(value["date"])
        return datetime.datetime.combine(day, datetime.time(), datetime.UTC), True
    return datetime.datetime.fromisoformat(value["dateTime"]).astimezone(datetime.UTC), False


def _keep(db: Session, account: str, calendar: str, item: dict[str, Any]) -> None:
    key = (account, calendar, str(item["id"])[:300])
    row = db.get(GoogleEvent, key)
    start = _when(item["start"]) if "start" in item else None
    original = item.get("originalStartTime")
    first = _when(original)[0] if original else None
    # A cancelled event is remembered, not forgotten: an older export may still list it, and must be overruled.
    if item.get("status") == "cancelled":
        if row:
            row.cancelled = True
        elif "iCalUID" in item and (first or start):
            when = first or cast("tuple[datetime.datetime, bool]", start)[0]
            uid = str(item["iCalUID"])[:300]
            db.add(GoogleEvent(*key, uid=uid, start_at=when, first_at=when, cancelled=True))
        return
    if not start or start[0] > datetime.datetime.now(datetime.UTC) + AHEAD:
        if row:
            db.delete(row)
        return
    if row is None:
        row = GoogleEvent(*key, uid="", start_at=start[0])
        db.add(row)
    row.uid = str(item.get("iCalUID") or item["id"])[:300]
    row.summary = str(item.get("summary") or "")[:300]
    row.location = str(item.get("location") or "")[:200] or None
    row.start_at, row.all_day = start
    row.end_at = _when(item["end"])[0] if "end" in item else None
    # an instance of a repeating event is named by when it was first due, as calendar exports name it
    row.first_at = first or start[0]
    row.event_type = str(item.get("eventType") or "default")[:32]
    row.link = str(item.get("htmlLink") or "")[:2000] or None
    row.cancelled = False
    row.raw = item


@dataclass
class Synced:
    account: str
    calendars: int
    changed: int


def _sync_calendar(db: Session, account: str, token: str, row: GoogleCalendar) -> int:
    url = f"{API}/calendars/{quote(row.calendar, safe='')}/events"
    params = {"singleEvents": "true", "showDeleted": "true", "maxResults": "2500"}
    if row.sync_token:
        params["syncToken"] = row.sync_token
    changed = 0
    for _ in range(MOST_PAGES):
        r = get(url, token, params)
        if r.status == 410 and row.sync_token:  # too old to continue from: start over
            db.execute(delete(GoogleEvent).where(GoogleEvent.account == account, GoogleEvent.calendar == row.calendar))
            db.flush()
            row.sync_token = None
            return _sync_calendar(db, account, token, row)
        page = answer(r, f"the events of {row.name!r}")
        for item in page.get("items", []):
            _keep(db, account, row.calendar, item)
            changed += 1
        db.flush()
        if "nextPageToken" not in page:
            row.sync_token = page.get("nextSyncToken")
            return changed
        params["pageToken"] = page["nextPageToken"]
    raise GoogleError(f"{row.name!r} has more than {MOST_PAGES} pages of events.")


def sync(db: Session, account: str) -> Synced:
    """Fetch what changed in the calendars you own (not other people's that are shared with you)."""
    token = access(account)
    listed: list[dict[str, Any]] = []
    params: dict[str, str] = {"minAccessRole": "owner"}
    while True:
        page = answer(get(f"{API}/users/me/calendarList", token, params), "your calendars")
        listed += page.get("items", [])
        if "nextPageToken" not in page:
            break
        params["pageToken"] = page["nextPageToken"]
    changed = 0
    for c in listed:
        key = (account, str(c["id"])[:300])
        row = db.get(GoogleCalendar, key)
        if row is None:
            row = GoogleCalendar(account=account, calendar=key[1])
            db.add(row)
        row.name = str(c.get("summary") or c["id"])[:300]
        changed += _sync_calendar(db, account, token, row)
        db.commit()  # each calendar is whole on its own
    return Synced(account, len(listed), changed)


def events(db: Session, lo: datetime.datetime, hi: datetime.datetime) -> list[GoogleEvent]:
    q = select(GoogleEvent).where(GoogleEvent.start_at >= lo, GoogleEvent.start_at < hi)
    return list(db.scalars(q.order_by(GoogleEvent.account, GoogleEvent.calendar, GoogleEvent.event_id)))
