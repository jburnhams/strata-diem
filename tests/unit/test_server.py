from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from strata_python.testing import assert_openapi_current

from strata_diem import __version__
from strata_diem.server import app as server_app
from strata_diem.server.app import create_app

OPENAPI = Path(__file__).parents[2] / "web" / "openapi.json"


def test_the_committed_schema_is_what_the_server_answers():
    # The web app's types are generated from this file (web/src/api.generated.ts); a route change without
    # `./app openapi` (then `npm run api-types` in web/) fails here, before the types drift from the server.
    assert_openapi_current(create_app, OPENAPI)


def test_landing_page_and_built_static_index(tmp_path, monkeypatch: pytest.MonkeyPatch, db_env: str):
    monkeypatch.setattr(server_app, "STATIC", str(tmp_path / "no_static"))
    with TestClient(create_app()) as c:
        assert "<h1>Diem</h1>" in c.get("/").text
        assert c.get("/api/health").json()["ok"] is True

    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<h1>built react app</h1>", encoding="utf8")
    (static / "assets" / "main.js").write_text("console.log(1)", encoding="utf8")
    monkeypatch.setattr(server_app, "STATIC", str(static))
    with TestClient(create_app()) as c:
        assert c.get("/").text == '<base href="./"><h1>built react app</h1>'
        assert "console.log(1)" in c.get("/assets/main.js").text
        assert '<base href="../">' in c.get("/entries/1").text  # one level down: one step back up
        assert c.get("/api/nope").json() == {"detail": "no such endpoint"}


def test_entries_and_sources_over_http(client: TestClient):
    assert client.get("/api/entries", params={"month": "2026-01"}).json() == []
    made = client.post("/api/entries", json={"title": "Show", "date": "2026-01-05", "start": "19:30"}).json()
    assert (made["status"], made["start"]) == ("possible", "19:30")
    assert (
        client.put(f"/api/entries/{made['id']}", json={"title": "Play", "date": "2026-01-05"}).json()["title"] == "Play"
    )
    assert (
        client.put(f"/api/entries/{made['id']}/confirmation", json={"confirmed": True}).json()["status"] == "confirmed"
    )
    sources = client.post(f"/api/entries/{made['id']}/evidence", json={"source": "photo", "title": "Pier"}).json()
    assert [v["source"] for v in sources["evidence"]] == ["photo"]
    gone = client.delete(f"/api/entries/{made['id']}/evidence/{sources['evidence'][0]['id']}").json()
    assert gone["evidence"] == []
    assert client.get(f"/api/entries/{made['id']}").json()["title"] == "Play"
    assert client.get("/api/entries", params={"month": "soon"}).status_code == 400
    assert client.post("/api/entries", json={"title": "", "date": "2026-01-05"}).status_code == 422
    assert client.delete(f"/api/entries/{made['id']}").json()["title"] == "Play"
    missing = client.get(f"/api/entries/{made['id']}")
    assert (missing.status_code, missing.json()["detail"]) == (404, f"There is no entry {made['id']}.")


def test_settings_system_and_server_main(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    client.post("/api/entries", json={"title": "Show", "date": "2026-01-05"})
    assert client.get("/api/settings").json() == {"timezone": "Europe/London", "mail_model": "claude-haiku-5-5-api"}
    assert client.put("/api/settings", json={"timezone": "Nowhere"}).status_code == 400
    assert client.put("/api/settings", json={"timezone": "Europe/Paris"}).json() == {
        "timezone": "Europe/Paris",
        "mail_model": "claude-haiku-5-5-api",
    }
    s = client.get("/api/system").json()
    assert (s["version"], s["entries"]) == (__version__, 1)
    (home,) = s["folders"]
    assert s["home_bytes"] == (Path(home["path"]) / "settings.json").stat().st_size  # the test database is elsewhere

    runs: list[tuple[str, int, str]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port, log_level: runs.append((host, port, log_level)))
    server_app.main(["--host", "127.0.0.1", "--port", "8383"])
    assert runs == [("127.0.0.1", 8383, "warning")]
