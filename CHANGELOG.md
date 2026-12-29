# Changelog

Newest first, grouped by day. One entry per change, in the same commit or PR as the change.

## 2026-12-29: browser faults are logged

- Takes strata-react 3.24.6 and starts its client log in the web app's `main.tsx`, so errors and slow or failed requests reach the site's collector.

## 2026-12-29

**The hourly sync failed on a busy machine.** `discover` left a transaction open while the model read a batch, and Postgres ends one left idle for minutes.

- `discover.py`: nothing is open while the model or Gmail is asked. `tests/unit/test_discover.py`.

**A Review screen for proposals.** Asked for: one quick list to approve many confident ones, and a fuller view for the doubtful.

- **new** `review.py`, three routes in `server/app.py`: proposals with a claim and mail are sorted into sure and to check; approve and reject many at once.
- **new** `web/src/screens/ReviewScreen.tsx` with stories, tests and baselines; nav link, mocks; regenerated API types.
- `docs/data-model.md`: what makes one sure.

**Long mail runs stopped when the sign-in token ran out.** Seen on the first run over the whole history: an access token lasts an hour.

- `gmail.py`: a 401 gets a new token once and the request is sent again. `tests/unit/test_mail.py`.

## 2026-12-28

**Entries from mail the calendar never had.** Asked for: find bookings and personally made appointments in mail, erring on the side of proposing.

- **new** `discover.py`: Gmail searches for bookings and threads you replied in; a model reads date, time, place and status; occasions are merged and cancellations honoured.
- `gmail.py`: all pages of a search, and whole threads. `models.py`, **new** migration: `mail_reads`.
- `sources.py`, `inbox.py`: what was read is a `gmail` source of kind `booking`, skipped where a calendar has it.
- `cli.py`: **new** `diem discover`; `diem sync` reads the last fortnight. `settings.py`: **new** `mail_model` (Haiku, by eval).
- `docs/mail.md`; **new** `tests/unit/test_discover.py`.

**The whole calendar with everything it says, and the mail behind each entry.** Asked for: keep all the metadata, turn the whole history into entries, and find the booking and ticket mail of each, telling real bookings from adverts and including threads you replied in.

- `google.py`, `sources.py`, **new** `facts.py`: the whole Google event is kept (`google_events.raw`); description, organiser, guests, your reply and links reach each source (`evidence.details`) and the entry page. The migration clears the sync tokens, so the next sync fetches every event again.
- **new** `matching.py`, `mail.py`, `gmail.py`: each calendar entry is searched for in the loaded mail export (words and embeddings) and in Gmail itself; bookings, tickets and your own threads are attached, adverts are not.
- `inbox.py`, `cli.py`: `diem import --all`, `diem mail`, and `diem sync` matches mail too.
- `.github/workflows/ci.yml`: pgvector for the Postgres tests. `docs/mail.md` **new**; README, `docs/data-model.md`, `docs/google.md`.

**Google Calendar is read live.** Asked for: use the Google APIs, so the calendar does not wait for an export.

- **new** `google.py` (sign-in in two steps, incremental fetch of the calendars you own), two tables and a migration.
- `sources.py`: live events come first; the same event from an export is dropped, a cancelled one overrules it, and one Google made from a booking email counts as Gmail.
- `cli.py`: `diem google login`, `diem sync`. **new** `deploy/diem-sync.{service,timer}` (hourly).
- `docs/google.md` **new**; README, `docs/data-model.md`.

## 2026-12-27

**Garmin sleep was not read, and all-day events ran a day long.** Found on the first import of real data.

- `sources.py`: a night stored as the bare `dailySleepDTO` is read (the earlier code and its test assumed a wrapper); an all-day event's exclusive end becomes its last day.
- `tests/unit/test_inbox.py`: both.

**An inbox, groupings and proposed entries from your data.** Asked for: an inbox, potential groupings, then entries with their sources shown in the calendar as unapproved; day boundaries that allow for time zones and late nights, using Garmin sleep.

- **new** `sources.py` (read-only: location, pim, garmin), `grouping.py` (days and groups), `inbox.py` (the import), a migration.
- `diary.py`, `models.py`: proposed entries, evidence without an entry, set-aside sources.
- `server/app.py`, `cli.py`: `GET /api/inbox`, `POST /api/inbox/import`, `diem import`.
- `web/`: **new** Inbox screen, with mocks, story, tests and baselines (all screens changed: the nav has Inbox).
- `docs/data-model.md`: the pipeline and its rules. Corrects the earlier note that the inbox was an open question.

**The template became Diem, a calendar of what happened.** Asked for: standard appointment fields without recurrence, status future, possible and confirmed, a source, link and type, several sources to confirm, and a frontend first.

- `src/app/` renamed `src/strata_diem/`, launchers `diem`, `diem.cmd`, `deploy/diem.service`, port 8383.
- `src/strata_diem/diary.py`, `models.py`, a new first migration: **new** entries and evidence; the greeting sample is removed.
- `server/app.py`, `cli.py`, `settings.py` (time zone), `system.py`: the new routes and command.
- `web/`: **new** calendar, entry and form screens with mocks, stories and tests; the greeting and log screens are removed. Needs strata-react's `MonthCalendar`.
- `tests/`, `README.md`, `AGENTS.md`, `docs/` (**new** `data-model.md`): match.

## 2026-12-24: Python 3.13 or later

- `requires-python`, `uv.lock` and the lint and type-check targets now say 3.13, the version CI and the deployments already run.

## 2026-12-24: one CI job per PR

- `.github/workflows/ci.yml` **new** replaces `unit.yml` and `integration.yml`: one Linux job with parallel steps.
- `.github/workflows/extended.yml` **new** replaces `macos.yml`: macOS and Windows, which nothing waits for.

## 2026-12-23

**macOS CI runs in its own workflow, so nothing waits for it**
Asked: still see real macOS failures, without waiting for runners that are slow to start.

- **new** `.github/workflows/macos.yml`: the macOS jobs, moved as they were.
- The other workflows no longer have macOS in their matrices; docs that describe CI say so.

## 2026-12-20

**Every dependency current: strata-python 1.0, strata-react 2.7, the System screen on `SystemPanel` (branch `claude/project-thread-8dbn9d`)**
Jonathan asked for the latest of every dependency and for the template to adopt what strata-python and strata-react have added since 2026-11-26. strata-python went 0.2.7 to 1.0.13 and strata-react 1.3.3 to 2.7.3; none of the breaking lines in strata-python's changelog (effects, stories, scores) touch the template, and strata-react's `UPGRADING.md` lists nothing the template used, so the move was the version bump and a refreshed lockfile.

- `pyproject.toml`, `uv.lock`, `AGENTS.md`: `strata-python[db]>=1.0.13,<2` (the cap is the next major now that it is 1.x); the lock also moves fastapi, starlette, uvicorn, sqlalchemy, httpx, ruff, ty 1.4, coverage, hypothesis and diff-cover.
- `web/package.json`, `web/package-lock.json`: `strata-react ^2.7.3`, `typescript7` ~7.1, the lock regenerated so every caret range sits on its newest release. Held back on purpose: `vite-plus` 1.8.0 / `vitest` 5.1.1 (the pins strata-react itself uses; 1.9 and later need vitest 5.1.2 and `npm install` failed on that pair here, so try it on Node 26), `msw-storybook-addon` pinned at 3.0.3 (3.0.4 declares a peer of msw ^2 while the template is on msw 3), `playwright` 1.65.1 (the Chromium the baselines are written with), Storybook at 10 (strata-react is on 10; 11 is out).
- `web/src/screens/SystemScreen.tsx`: **changed** to strata-react's `SystemPanel` (server, folders with their disk, `facts` for the greetings count) read through `usePoll` with a `PauseButton`, instead of the hand-written Data disk and Running sections; the finding, the `CompositionBar` and the link cards stay. The stale notice now comes from the panel, and "Not answering" lives only in the finding.
- `web/strata-visual.config.ts`: the clock is frozen (`time`), because `SystemPanel` prints the uptime from the current time and the System shots then differed on every run (found when the baselines workflow's own check failed).
- `web/tests/integration/SystemScreen.test.tsx`: the meter is named by the panel (`home folder disk space used`); the Answering and unread-disk assertions follow the new screen.
- `web/tests/integration/SystemScreen.test.tsx`, `pyproject.toml`: a test with fake timers that the poll reads each minute, stops while paused and reads at once on resume, and the strata-python comment now says a major release is what may break (an automated review's two findings).
- Checked: `scripts/check` (24 unit tests, 100%), `pytest tests/integration` (9), `app openapi --check`, web `lint`, `typecheck`, `api-types:check`, `test:coverage:gate` (41 tests, 100%), `test:integration`, `build`, `build-storybook`. Not done: `test:visual --update`. This sandbox has Chromium 158, the baselines are 159, and 54 shots differ by under 0.2% of pixels (glyph edges, checkboxes) plus the System screen's new layout; run the manual `update-visual-baselines.yml` workflow on this branch so they are written on the CI runner.

## 2026-11-26

**Web toolchain on Vite+ (branch `claude/project-thread-wu2cpj`)**
Jonathan asked whether the template used the full VoidZero stack and then to adopt Vite+ to standardise; strata-react did the same in jburnhams/strata-react#394. The template already had Vite 8, Vitest 5 and Oxlint; Biome did the formatting and the general linting. Dependencies: `vite-plus` added; `@biomejs/biome`, `oxlint` and `oxlint-tsgolint` removed (Vite+ brings Oxlint and its type-aware backend, and Oxfmt does the formatting).

- `web/package.json`: scripts call `vp` (`vp dev`, `vp build`, `vp test`), `lint` is `vp check --deny-warnings`, `format` is `vp fmt`. `vite` and `vitest` are `overrides` pointing at Vite+'s builds, and `vite-plus` is overridden to itself, because Storybook's optional peer `vite-plus ^0.1.15 || ^0.2.0` otherwise pulls in 0.2.9 and `vp migrate` then downgrades Vite and Vitest.
- `web/vite.config.ts`: new `fmt` block (single quotes, no semicolons, width 140, the style the code already had) and `lint` block (the type-aware rules from the old `.oxlintrc.json`, plus Oxlint's default correctness rules, which Biome used to cover in part). `web/biome.json` and `web/.oxlintrc.json` deleted. Not carried over: Biome's own lint rules (accessibility and style rules among them); Strata's components carry the accessibility behaviour.
- `web/tests/**`, `web/vitest*.config.ts`: imports of `vitest` rewritten to `vite-plus/test`; Oxfmt reformatted a few test files that Biome had formatted slightly differently. `web/.gitignore` **new** (`.vitest/`).
- `.github/workflows/unit.yml`, `README.md`, `AGENTS.md`, `docs/overview.md`: wording for the new lint and format commands.
- Checked: `npm run lint`, `typecheck`, `test:coverage:gate` (100% on every measure), `build`, and `test:visual` (78 of 78 shots match). `scripts/check` (lockfile, ruff, pyright, ty, 24 unit tests at 100% coverage): all passed.

## 2026-11-23

**strata-python 0.2.7: the system and page types come from the schema (branch `claude/project-thread-61o806`)**
Jonathan asked for the template to take the strata-python release that fixed the two issues found in the move above (strata-python#45, #46), so the web app no longer writes those types by hand.

- `pyproject.toml`, `uv.lock`: `strata-python[db]>=0.2.7,<0.3`.
- `src/app/server/app.py`: the `extra` callable returns `AppNumbers` and is annotated so, so `/api/system` is `PythonAppTemplateSystemInfo` in the schema with `greetings` and `home_bytes`.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated; `Page.next`, `Page.total`, `Folder.free_bytes`/`total_bytes` and `SystemInfo.commit` are required (sent, possibly null).
- `web/src/api.ts`: `SystemStatus` is `Schema<'PythonAppTemplateSystemInfo'>`, no hand-written fields.
- `web/src/screens/LogScreen.tsx`: the `page.next ?? null` fill-in is gone.
- `web/src/mocks/handlers.ts`, `web/tests/unit/logic.test.ts`: mock pages send `total: null` as the server does; a folder fixture names its unread disk fields.

**Latest strata-python and strata-react, every dependency current, the template as the example app (branch `claude/project-thread-61o806`)**
Jonathan asked for the template to use the latest strata-python and strata-react, for every other dependency to be at its latest, and for it to adopt the working practices that make it a good starting point for new apps. That meant taking strata-python from PyPI rather than a git source, keeping the sample's greetings in a database through `strata_python.db`, typing the API end to end, and moving the web tooling onto leaflet-node's stack (Biome + oxlint). Correction: the earlier rule that the template ships no database is superseded; greetings now live in SQLite (or Postgres) and `data_dir` is gone.

- `pyproject.toml`, `uv.lock`: `strata-python[db]>=0.2.6,<0.3` from PyPI, dev group `strata-python[dev]` plus hypothesis and diff-cover; lock upgraded; `[tool.strata-db]`; pytest `--import-mode=importlib` so both suites run together.
- `.github/dependabot.yml`: grouped uv, npm and Actions updates. `.github/workflows/upgrade-strata-python.yml`: removed (Dependabot does it).
- `src/app/strata-db.toml`, `src/app/models.py`, `src/app/db.py`, `src/app/migrations/`: **new**; the greetings table, its first revision, and where the records are (`STRATA_DB_URL`/`APP_DATABASE_URL`, else `~/.app/app.db`).
- `src/app/settings.py`: `greeting` and `style` (`choices`); `data_dir` removed.
- `src/app/greet.py`: `ApiModel` contracts (`Greeting`, `Sent`, `Cleared`), database reads and writes, a cursor-paged `Page[Sent]`; times read back from Postgres answered in UTC.
- `src/app/system.py`: the app's own numbers on the shared `/api/system`.
- `src/app/server/app.py`: `base_app(commit=)`, `add_error_handlers`, `add_database`, `add_system`; typed routes. `src/app/server/landing.html`: no data folder.
- `src/app/cli.py`: `hello --save` and `messages` through `db.session()`; `openapi [--check]`.
- `web/openapi.json`, `web/src/api.generated.ts`: **new**, generated (`uv run app openapi`, `npm run api-types`).
- `web/package.json`, `web/package-lock.json`: strata-react 1.3.3 and every dependency at its latest (React Router 8, MSW 3, Vitest 5, Storybook 10.6, Playwright 1.65.1); the TypeScript 6/7 split; `lint`, `format`, `api-types`, `api-types:check`. `web/biome.json`, `web/.oxlintrc.json`: **new**.
- `web/src/api.ts`, `web/src/main.tsx`, `web/src/screens/*`, `web/src/mocks/*`: `createTypedApi`, `appBase()`, `ButtonLink`, `useAsyncAction` field errors, `ChoiceGroup`, the system page from `/api/system`; mocks answer the new shapes (new `systemUnread` state).
- `web/stories/`, `web/tests/`, `web/strata-visual.config.ts`: React Aria roles, `expectOneFilledButton`, new disk-unread story; the selected state presses Space on the row checkboxes.
- `web/tests/visual/baselines/`: all 78 rewritten (React Aria controls, lucide 1.78, Chromium 159, the new system and settings screens).
- `tests/`: the plugin's `db_session`/`db_env`/`live_app` and `strata_python.testing` (`run_cli`, `run_module`, `assert_openapi_current`, the standard database tests) replace the app's own helpers; `tests/utils/fakes.py` removed.
- `.github/workflows/unit.yml`: `strata-db check`, `strata-public-check` on the tree and wheel, unit tests on Postgres, web lint and generated-types check. `update-visual-baselines.yml`: checkout v7.
- `README.md`, `AGENTS.md`, `docs/*`, `deploy/app.service`, `tests/**/README.md`, `web/tests/README.md`: describe the database, the typed API and the new commands; `APP_DATA` and `withBase()` references removed.

## 2026-11-09

**Regenerate visual baselines on the CI runner (branch `claude/project-thread-iw7199`)**
Jonathan wants every dependency kept current, including Dependabot's playwright and lucide-react bumps. Those change the Chromium or the icons behind every screenshot, and a laptop cannot reproduce the CI Chromium, so the baselines are now written by a manual workflow.

- `.github/workflows/update-visual-baselines.yml`: **new**; manual run on a chosen branch: `test:visual:update`, then `test:visual` to prove stability, then commits `web/tests/visual/baselines` to that branch.
- `AGENTS.md`: CI section mentions it.

**Move onto the strata-python library (branch `claude/project-thread-iw7199`)**
Jonathan asked for the shared server code to live in a `strata-python` project (like strata-react) so the template stops duplicating it, and for apps to track its latest. This replaces the template's own copies; behaviour is unchanged except where noted.

- `pyproject.toml`, `uv.lock`: depend on `strata-python` as a git source tracking `main` (the lock pins the commit); pytest options `strata_env_prefix`/`strata_tuning_vars` configure the library's plugin.
- `src/app/oslib.py`, `scripts/check.py`, `tests/utils/http_server.py`, `tests/unit/test_oslib.py`, `tests/unit/test_http_server.py`: **removed**, now `strata_python.oslib`, `strata-check` and the plugin's `http_server` fixture (the library tests them, with real processes and sockets).
- `src/app/settings.py`: declares the two settings with `strata_python.settings.Settings`; same files and `APP_*` variables. Corrections: a bad `data_dir` or blank greeting now raises ValueError from `save` (the API answers 400, as it did for a relative path), `~` in `data_dir` is expanded when saved, and a bad stored or environment value falls back to the default instead of crashing.
- `src/app/server/app.py`, `src/app/cli.py`: health, settings and page routes, `serve`, `doctor` and `set` come from the library; the app keeps its own routes and `hello`/`messages`.
- `tests/conftest.py`: hermetic environment, no-network guard and `http_server` fixture removed (plugin). The `fake_*` fixtures stay as last resorts.
- `scripts/check`, `.github/workflows/unit.yml`: run `strata-check`. `.github/workflows/upgrade-strata-python.yml` **new**: weekly lock upgrade that runs the gate and opens a PR.
- `AGENTS.md`, `README.md`: describe the library, the tracking-main rule and the upgrade workflow.

**Testing policy: real code over mocks (branch `claude/project-thread-iw7199`)**
Asked to steer tests away from mocks towards real HTTP, embedded databases and installed tools, and to make skipping deliberate.

- `AGENTS.md`: **new** Testing policy section (real by default; mocks only for true externals in quick many-case unit tests; install ffmpeg and the like instead of mocking; no silent skips, a skip is a marker with a reason and a switch; machine-heavy tests are marked and run where the machine is).
- `tests/utils/http_server.py`, `tests/unit/test_http_server.py`: **new**. A real loopback HTTP server scripted per test (`http_server` fixture in `tests/conftest.py`); a request no route answers fails the test at teardown.
- `tests/utils/fakes.py`: docstring marks the doubles as a last resort. `tests/README.md`: layout notes point to the policy.
- `pyproject.toml`: ruff `TID` rules selected, `pytest.importorskip` banned with the reason.

**AGENTS.md reorganised as the basis for apps made from the template (branch `claude/project-thread-iw7199`)**
Asked to make the agent instructions suitable as the starting point for future apps, and to point database work at the shared database project.

- `AGENTS.md`: regrouped into rules for every change (run `scripts/check`, changelog and docs in the same commit, comment the why, no secrets or machine-specific details, strict types, tests, report what was run), layout, Python tooling, tests, web, CI and a closing checklist. Says which parts to keep unchanged in a derived app. Content of the earlier bullets is kept.
- `AGENTS.md`: **new** Database section. Apps use [jburnhams/database](https://github.com/jburnhams/database) (one shared database, one schema per app, models and migrations in the app repo, `dbtool check` in CI, never one database per app) and link its adoption guide rather than repeating it.

**Generic deployment notes and a systemd unit example (branch `claude/project-thread-iw7199`)**
A Docker image was dropped from the plan because apps are not deployed that way. These files are deliberately free of machine-specific details.

- `deploy/app.service`: **new**. Example systemd user unit running `uv run --locked --no-dev app serve`.
- `docs/deploying.md`: **new**. Build, install, run, reverse-proxy and how to keep a service file in step with the repo.
- `AGENTS.md`: points to them; the stale `setup_env` mention is gone (corrects the earlier line left behind by the uv change).

**Move the Python side to uv, typed strict, one gate (branch `claude/project-thread-iw7199`)**
Asked for an evaluation of this template against current best practice; the tooling gaps it found are closed here. Behaviour of the app is unchanged.

- `pyproject.toml`: now a real project (`[project]`, hatchling build, `app` console script, `[dependency-groups] dev`), with `--strict-markers --strict-config` for pytest, ruff rules `E,F,I,B,UP,SIM,RUF,C4,PT,S` at line length 120, and pyright strict.
- `uv.lock`, `.python-version`: **new**. Builds are reproducible; CI installs with `uv sync --locked`.
- `requirements.txt`, `requirements-test.txt`, `scripts/setup_env.sh`, `scripts/setup_env.ps1`: **removed**; `uv sync` replaces them. `app` and `app.cmd` stay as thin wrappers over `uv run app`.
- `scripts/check`, `scripts/check.py`: **new**. The one gate (lockfile, ruff lint and format, pyright, ty, unit tests with coverage) for git hooks, agents and CI.
- `src/app/`: fully annotated; `__version__` now reads the package metadata. `oslib.py` relaxes pyright for that one file because its Windows branches use APIs the Linux stubs lack. Formatting is `ruff format` (separate commit, no behaviour change).
- `tests/`: new `test_version.py` and a partial-settings test (coverage is 100% again); a few asserts split for ruff's PT018.
- `.github/workflows/unit.yml`, `integration.yml`: uv with cache; lint, format and types run once on Linux 3.13; weekly `uv audit`. `.github/dependabot.yml`: **new** (uv, npm, actions).
- README, AGENTS.md, test READMEs, docs: commands updated to uv and `scripts/check`.
- Not done yet: Dockerfile and systemd unit, copier conversion, release workflow (next phases).
