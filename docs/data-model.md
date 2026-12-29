# Data model

## What it records

`entries`: one thing that happened or is planned.

| column | what |
|---|---|
| `title`, `notes` | in your words |
| `kind` | appointment, event, journey, visit, activity, other |
| `start_at`, `end_at`, `all_day` | UTC; typed and shown in the `timezone` setting |
| `place`, `lat`, `lon` | where |
| `confirmed_by_hand` | your own say-so |
| `proposed` | grouped by an import and not yet touched |
| `day`, `offset_minutes` | the day it belongs to and the local zone there, when not those of `start_at` |

`evidence`: each thing that says so, many to an entry, or none yet (the inbox).

| column | what |
|---|---|
| `source` | google_calendar, gmail, places, photo, other |
| `ref` | the source's own id; unique with `source`, so an importer can run again |
| `link` | back to the original (http or https only) |
| `title` | what it shows |
| `start_at`, `end_at`, `place`, `lat`, `lon`, `people` | the clues it carries, as the source has them |
| `details` | the rest: description, guests, links; for mail, sender and why it matched |

## Status

Worked out on each read, not stored (`diary.status`):

1. Not started yet: **future**.
2. Proposed by an import and not looked at: **possible**, whatever its sources.
3. You confirmed it, or a source that shows you were there (`places`, `photo`) agrees with another source: **confirmed**.
4. Otherwise **possible**. A calendar event plus a booking email stays here: both say you meant to go.

## From sources to entries

`diem import --from 2026-03-01 --to 2026-03-31` (or "Read this month" on the Inbox screen) runs `inbox.run`:

1. **Read** (`sources.py`): this app's live Google Calendar events ([google.md](google.md)), then, read-only, the
   same database's stays and journeys (`location.stays`, `location.journeys`),
   positioned photos (`location.points`, doubtful ones left out), calendar events (`pim.events`) and nights of sleep
   (`garmin.daily`). A table that is not there is named in the result.
2. **Keep** each as evidence, keyed by `(source, ref)`. What a source no longer says is dropped unless you touched it.
3. **Cut into days** (`grouping.assign_days`). A day runs from waking to waking, from the watch's sleep times, which also
   give the local time zone. Without them: before 05:00 an item carries on the evening it follows (under 4 h quiet);
   after longer quiet, from 02:00 it is an early start and before 02:00 still the night before.
4. **Group** (`grouping.group`): spans that mostly overlap, are of a like length and are within 500 m are one happening
   (so a meeting does not swallow the working day); a photo joins the tightest span it falls in, else photos within
   30 minutes and 500 m make one.
5. **Propose** an entry per group. A proposed entry is at most `possible` until you confirm or edit it; from then on an
   import leaves it alone. Removing an entry or a source sets the source aside, so it is not proposed again.

The database user needs `USAGE` on schemas `location`, `pim` and `garmin` and `SELECT` on those tables.

## Open questions

- What should approve an entry without you looking: which combinations of sources, and how sure?
- Mail is matched to calendar entries only ([mail.md](mail.md)). A booking with no calendar event makes no entry yet.
- Recurring calendar events give only their first date.
- People on a photo (Google Takeout names them; strata-models has faces) are not read yet.
- Entries with no watch and no location abroad use the `timezone` setting.

## Review (`review.py`)

The Review screen asks about proposals that have mail: a booking, a mail-made calendar event, or an email matched to a
calendar event. **Sure** (tick many, approve once): a stay or photo backs it, Google Calendar made a timed event from a booking mail, the calendar event's mail gives its date or
carries its ticket, or a booking was confirmed for a time. **To check**: the rest, each shown with its evidence. Calendar
events with no mail are not asked about (tens of thousands, mostly repeats). Yes sets `confirmed_by_hand`; No removes the
entry and sets its evidence aside, so no import proposes it again.
