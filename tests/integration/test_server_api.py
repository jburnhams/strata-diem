"""The real server: the app under uvicorn on a loopback port (the plugin's `live_app`), answering real HTTP requests,
over the settings file and the SQLite fallback database in the test's home folder, which the CLI shares."""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from typing import Any

import pytest
from fastapi import FastAPI
from strata_python.testing import CliResult

Cli = Callable[..., CliResult]  # the `cli` fixture (tests/integration/conftest.py)


@pytest.fixture
def server(live_app: Callable[[FastAPI], AbstractContextManager[str]]) -> Iterator[str]:
    from strata_diem.server.app import create_app

    with live_app(create_app()) as base:
        yield base


def call(base: str, method: str, path: str, body: object = None) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})  # noqa: S310 - loopback
    try:
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - loopback
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_an_entry_made_over_http_is_seen_by_the_cli(server: str, cli: Cli):
    status, health = call(server, "GET", "/api/health")
    assert (status, health["ok"], health["version"]) == (200, True, "0.1.0")
    status, made = call(server, "POST", "/api/entries", {"title": "Show", "date": "2026-01-05", "start": "19:30"})
    assert status == 200
    source = {"source": "places", "title": "Stay", "start_at": "2026-01-05T19:05:00"}
    assert call(server, "POST", f"/api/entries/{made['id']}/evidence", source)[1]["evidence"][0]["seen"] == "19:05"
    assert "Show" in cli("entries", "--month", "2026-01").stdout
    assert call(server, "GET", "/api/system")[1]["entries"] == 1


def test_errors_answer_with_the_sentence(server: str):
    status, body = call(server, "GET", "/api/entries?month=soon")
    assert (status, body["detail"]) == (400, "'soon' is not a month, such as 2026-03.")
    assert call(server, "DELETE", "/api/entries/99")[0] == 404
    assert call(server, "PUT", "/api/settings", {"timezone": "Mars"})[0] == 400


def test_a_reload_on_any_screen_gets_the_app(server: str):
    with urllib.request.urlopen(server + "/settings?tab=appearance", timeout=10) as r:  # noqa: S310 - loopback
        assert r.status == 200
        assert '<base href="./">' in r.read().decode()
