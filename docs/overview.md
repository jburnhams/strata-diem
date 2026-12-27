# Design brief

## Goal

Say what you were doing and where, at points in time, and how sure that is. Future events may be shown; the point is the past.

## Shape

- [Data model](data-model.md): entries with many sources, and the status rule.
- `diary.py` holds the logic; `server/app.py` the typed routes; `models.py` and `migrations/` the two tables.
- Screens (`web/src/screens/`): the month with the chosen day, one entry with its sources, the entry form, settings and system.
- Everything shared is in strata-python and strata-react (`MonthCalendar` is there).
