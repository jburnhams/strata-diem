"""User settings: one JSON file, `~/.diem/settings.json` (the folder moves with DIEM_HOME); DIEM_TIMEZONE overrides it.

  timezone   where a day is cut: which date an entry falls on, and what a typed time means.
  mail_model strata-models model that reads booking mail and threads (`discover.py`); empty: the `text` role's own.
             Haiku by eval mail-events (docs/mail.md).

The file handling, precedence and the `GET`/`PUT /api/settings` routes are strata_python.settings; this module only
declares the app's settings."""

import zoneinfo

from strata_python.settings import Setting, Settings


def _zone(value: object) -> str:
    name = str(value).strip()
    try:
        zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError(f"timezone: {name!r} is not a time zone, such as Europe/London.") from e
    return name


SETTINGS = Settings(
    "diem",
    [
        Setting("timezone", default="Europe/London", normalise=_zone),
        Setting("mail_model", default="claude-haiku-5-5-api", normalise=lambda v: str(v).strip()),
    ],
)


def timezone() -> zoneinfo.ZoneInfo:
    return zoneinfo.ZoneInfo(SETTINGS.get("timezone"))
