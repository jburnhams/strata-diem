"""Sign-in and calendar sync against a scripted local server standing in for Google."""

import datetime as dt
import os
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy.orm import Session
from strata_python.files import write_json_atomic
from strata_python.http_server import ScriptedServer

from strata_diem import cli, diary, gmail, google, inbox


@pytest.fixture
def signed_in(http_server: ScriptedServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ScriptedServer:
    monkeypatch.setattr(google, "API", http_server.url + "/cal")
    client = {
        "client_id": "id",
        "client_secret": "secret",
        "auth_uri": "https://accounts.example.com/auth",
        "token_uri": http_server.url + "/token",
    }
    write_json_atomic(tmp_path / "client.json", {"installed": client})
    url = google.start_login("main", str(tmp_path / "client.json"))
    state = parse_qs(urlsplit(url).query)["state"][0]
    http_server.route("POST", "/token", {"refresh_token": "r", "access_token": "a"})
    google.finish_login("main", f"{google.REDIRECT}?state={state}&code=c")
    return http_server


def test_sign_in_keeps_a_private_token(signed_in: ScriptedServer):
    assert google.accounts() == ["main"]
    sent = parse_qs(signed_in.requests[0].body.decode())
    assert sent["code"] == ["c"]
    assert sent["code_verifier"]
    if os.name == "posix":
        assert os.stat(google._file("main")).st_mode & 0o777 == 0o600


def test_sign_in_refusals(tmp_path: Path, signed_in: ScriptedServer):
    write_json_atomic(tmp_path / "web.json", {"web": {}})
    with pytest.raises(google.GoogleError, match="Desktop app"):
        google.start_login("main", str(tmp_path / "web.json"))
    with pytest.raises(google.GoogleError, match="login first"):
        google.finish_login("other", "http://127.0.0.1/")
    google.start_login("other", str(tmp_path / "client.json"))
    with pytest.raises(google.GoogleError, match="not the address"):
        google.finish_login("other", f"{google.REDIRECT}?state=nope&code=c")
    with pytest.raises(google.GoogleError, match="letters"):
        google.start_login("../x", str(tmp_path / "client.json"))


CALENDAR = {"items": [{"id": "mine#1", "summary": "Mine"}]}


def event(event_id: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": event_id,
        "iCalUID": f"uid-{event_id}",
        "summary": event_id.capitalize(),
        "start": {"dateTime": "2026-03-02T19:30:00+00:00"},
        "end": {"dateTime": "2026-03-02T22:00:00+00:00"},
    } | extra


def path() -> str:
    return "/cal/calendars/mine%231/events"


SPAN = inbox.Range(first=dt.date(2026, 3, 1), last=dt.date(2026, 3, 7))


def test_sync_fetches_then_only_changes(signed_in: ScriptedServer, db_session: Session):
    signed_in.route("GET", "/cal/users/me/calendarList", CALENDAR)
    signed_in.route(
        "GET", path(), {"items": [event("play", eventType="fromGmail", htmlLink="https://example.com/e")],
                        "nextPageToken": "2"}, once=True,
    )  # fmt: skip
    away = event("away", start={"date": "2026-03-04"}, end={"date": "2026-03-06"})
    signed_in.route("GET", path(), {"items": [away], "nextSyncToken": "t1"}, once=True)
    assert google.sync(db_session, "main") == google.Synced("main", 1, 2)

    inbox.run(db_session, SPAN)
    play, trip = diary.month(db_session, "2026-03")
    # an event Google made from an email is that email's evidence, not a calendar entry of your own
    assert [(e.source, e.link) for e in play.evidence] == [("gmail", "https://example.com/e")]
    assert [d.day for d in trip.days] == [4, 5]

    signed_in.route("GET", path(), {"items": [{"id": "play", "status": "cancelled"}], "nextSyncToken": "t2"}, once=True)
    google.sync(db_session, "main")
    assert signed_in.requests[-1].query["syncToken"] == ["t1"]
    inbox.run(db_session, SPAN)
    assert [e.title for e in diary.month(db_session, "2026-03")] == ["Away"]


def test_a_cancelled_event_first_seen_cancelled_is_remembered(signed_in: ScriptedServer, db_session: Session):
    signed_in.route("GET", "/cal/users/me/calendarList", CALENDAR)
    gone = event("gone", status="cancelled")
    far = event("far", start={"date": "2090-01-01"}, end={"date": "2090-01-02"})
    bare = {"id": "bare", "status": "cancelled"}
    signed_in.route("GET", path(), {"items": [gone, far, bare], "nextSyncToken": "t"})
    google.sync(db_session, "main")
    lo = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    assert [(e.event_id, e.cancelled) for e in google.events(db_session, lo, lo + dt.timedelta(365))] == [
        ("gone", True)
    ]
    assert inbox.run(db_session, SPAN).found == 0


def test_an_expired_sync_token_starts_over(signed_in: ScriptedServer, db_session: Session):
    signed_in.route("GET", "/cal/users/me/calendarList", CALENDAR)
    signed_in.route("GET", path(), {"items": [event("old")], "nextSyncToken": "t1"}, once=True)
    google.sync(db_session, "main")
    signed_in.route("GET", path(), "gone", status=410, once=True)
    signed_in.route("GET", path(), {"items": [event("new")], "nextSyncToken": "t2"}, once=True)
    google.sync(db_session, "main")
    lo = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    assert [e.event_id for e in google.events(db_session, lo, lo + dt.timedelta(365))] == ["new"]


def test_a_withdrawn_sign_in_says_so(signed_in: ScriptedServer, db_session: Session):
    signed_in.routes.clear()
    signed_in.route("POST", "/token", {"error": "invalid_grant"}, status=400)
    with pytest.raises(google.GoogleError, match="login"):
        google.sync(db_session, "main")
    with pytest.raises(google.GoogleError, match="Not signed in"):
        google.sync(db_session, "work")


def test_commands(
    signed_in: ScriptedServer,
    db_env: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(gmail, "API", f"{signed_in.url}/gmail/messages")
    signed_in.route("GET", "/gmail/messages", {})
    signed_in.route("GET", "/cal/users/me/calendarList", CALENDAR)
    signed_in.route("GET", path(), {"items": [], "nextSyncToken": "t"})
    assert cli.main(["sync"]) == 0
    assert "0 changes in 1 calendars" in capsys.readouterr().out
    assert cli.main(["google", "login", "--account", "w", "--client", str(tmp_path / "client.json")]) == 0
    assert "accounts.example.com" in capsys.readouterr().out
    assert cli.main(["google", "login", "--account", "w", "--finish", "http://127.0.0.1/"]) == 1
    assert cli.main(["google", "login"]) == 2
    signed_in.routes.clear()
    signed_in.route("POST", "/token", "no", status=401)
    assert cli.main(["sync", "--no-import"]) == 1
    os.remove(google._file("main"))
    assert cli.main(["sync", "--no-import"]) == 0
    assert "no Google account" in capsys.readouterr().out
