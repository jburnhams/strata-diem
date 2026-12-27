import datetime
import importlib
import json
from pathlib import Path

import pytest

from strata_diem import cli, db, diary
from strata_diem.server import app as server_app


def test_doctor_success_and_missing_module(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch):
    assert cli.main(["doctor"]) == 0
    assert "sqlalchemy" in capsys.readouterr().out

    real_import = importlib.import_module

    def fake_import(name: str):
        if name == "uvicorn":
            raise ImportError("no uvicorn")
        return real_import(name)

    monkeypatch.setattr(importlib, "import_module", fake_import)
    assert cli.main(["doctor"]) == 1
    assert "MISSING  uvicorn" in capsys.readouterr().out


def test_entries_command(capsys: pytest.CaptureFixture[str], db_env: str):
    assert cli.main(["entries"]) == 0
    assert "nothing recorded" in capsys.readouterr().out
    with db.session() as s:
        diary.save(s, diary.EntryIn(title="Show", date=datetime.date(2026, 1, 5)))
    assert cli.main(["entries", "--month", "2026-01"]) == 0
    assert "2026-01-05 all day  possible  Show" in capsys.readouterr().out
    assert cli.main(["entries", "--month", "2026-01", "--json"]) == 0
    assert [e["title"] for e in json.loads(capsys.readouterr().out)] == ["Show"]


def test_set_serve_and_openapi_commands(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    assert cli.main(["set", "timezone", "Europe/Paris"]) == 0
    assert "timezone = Europe/Paris" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="unknown setting"):
        cli.main(["set", "bad_key", "val"])

    called: list[list[str]] = []
    monkeypatch.setattr(server_app, "main", lambda argv: called.append(argv))
    assert cli.main(["serve", "--host", "0.0.0.0", "--port", "9000"]) == 0
    assert called == [["--host", "0.0.0.0", "--port", "9000"]]

    out = tmp_path / "openapi.json"
    assert cli.main(["openapi", "-o", str(out)]) == 0
    assert '"/api/entries"' in out.read_text(encoding="utf8")


def test_import_command(capsys: pytest.CaptureFixture[str], db_env: str):
    assert cli.main(["import", "--from", "2026-03-01", "--to", "2026-03-07"]) == 0
    out = capsys.readouterr().out
    assert "0 entries proposed" in out
    assert "not in this database: location.stays" in out
