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

`evidence`: each thing that says so, many to an entry.

| column | what |
|---|---|
| `source` | google_calendar, gmail, places, photo, other |
| `ref` | the source's own id; unique with `source`, so an importer can run again |
| `link` | back to the original (http or https only) |
| `title` | what it shows |
| `start_at`, `end_at`, `place`, `lat`, `lon`, `people` | the clues it carries, as the source has them |

## Status

Worked out on each read, not stored (`diary.status`):

1. Not started yet: **future**.
2. You confirmed it, or a source that shows you were there (`places`, `photo`) agrees with another source: **confirmed**.
3. Otherwise **possible**. A calendar event plus a booking email stays here: both say you meant to go.

## Open questions

- Is a single photo with coordinates enough to confirm by itself? Today it is not.
- A photo only shows you were there if you took it or are in it; importers must decide that before attaching it.
- How detective work runs: importers propose evidence, something matches it to entries by time and place, and you accept or reject what it is unsure of. That wants an inbox of unattached evidence (`entry_id` nullable) and a `match_confidence`.
- People as their own table (shared with the face store in strata-models) instead of names on evidence.
- Where it lives: its own schema on the shared Postgres. Reading `unified.events_all`, `unified.emails_all` and schema `location` directly there, against copying what each entry needs (as `evidence` allows).
