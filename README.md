# strata-diem

A personal calendar of what actually happened: where you were and what you did, each entry backed by the things that say so. A FastAPI backend and CLI (`src/strata_diem/`) and a React app (`web/`) on [strata-react](https://github.com/jburnhams/strata-react), made from python-app-template.

It records entries (no recurrence: this is about what happened) with any number of sources. An entry is **future**, **possible** or **confirmed**: confirmed needs a photo or location history agreeing with another source, or your own say-so. See [docs/data-model.md](docs/data-model.md).

`diem import` (or the Inbox screen) reads location history, photos, calendars and sleep that other jobs have loaded into the same database, groups them and proposes entries for you to check. `diem mail` attaches the booking and ticket mail of each calendar entry, and `diem discover` proposes entries for bookings and arrangements no calendar has ([docs/mail.md](docs/mail.md)).

## Run

```bash
uv sync
cd web && npm ci && npm run build && cd ..
uv run diem serve                              # http://127.0.0.1:8383/
uv run diem set timezone Europe/Dublin         # where a day is cut
uv run diem sync                               # fetch Google Calendar changes and propose entries (docs/google.md)
uv run diem import --from 2026-03-01 --to 2026-03-31   # propose entries from your data
uv run diem entries --month 2026-03            # the month on the command line
```

Records are kept in `~/.diem/diem.db` (SQLite) unless `STRATA_DB_URL` or `DIEM_DATABASE_URL` names a database.

There is no login: serve it on the loopback address, or behind a reverse proxy that asks for one.

## Tests

`scripts/check` for Python and `uv run pytest tests/integration`; in `web/`: `npm run lint`, `typecheck`, `api-types:check`, `test:coverage:gate`, `test:visual`. Conventions in [AGENTS.md](AGENTS.md).
