from collections.abc import Callable
from pathlib import Path

from strata_python.testing import CliResult

from strata_diem import settings

Cli = Callable[..., CliResult]  # the `cli` fixture (tests/integration/conftest.py)


def test_doctor_reports_the_environment(cli: Cli):
    r = cli("doctor", check=False)
    assert "strata-diem 0.1.0" in r.stdout
    assert "sqlalchemy" in r.stdout
    assert r.code == 0


def test_entries_and_settings_from_the_command_line(cli: Cli):
    assert "nothing recorded" in cli("entries").stdout
    # no database configured: SQLite in the app's home, migrated on first use
    assert (Path(settings.SETTINGS.home()) / "diem.db").is_file()
    assert "timezone = Europe/Paris" in cli("set", "timezone", "Europe/Paris").stdout
    assert cli("set", "timezone", "Mars", check=False).code != 0


def test_the_committed_schema_check_passes(cli: Cli):
    # What CI runs on the Python side, so a stale web/openapi.json fails without Node.
    assert cli("openapi", "--check").code == 0


def test_the_command_line_runs_as_a_real_process(cli_subprocess: Cli):
    assert "strata-diem 0.1.0" in cli_subprocess("doctor").stdout
    assert "nothing recorded" in cli_subprocess("entries").stdout
