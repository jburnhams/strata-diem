# Google Calendar

Diem reads the calendars you own, read-only, and only what changed since last time. Calendars others share with you
are left out. Events Google makes from booking emails (flights, hotels, tickets) come with them and count as Gmail.

## Once: a sign-in client

In the [Google Cloud console](https://console.cloud.google.com/projectcreate): make a project; enable the Calendar and
Gmail APIs; under Auth, set the audience to External and **publish it** (left in "Testing", sign-ins expire after 7
days; a tool only you use needs no verification); under Clients, make a **Desktop app** client and download its JSON.
Keep that file private.

## Once per account

```bash
uv run diem google login --client client.json        # prints a link; --account work for a second one
uv run diem google login --finish '<address>'        # the 127.0.0.1 address the browser ended on
```

Gmail is read too, to find each entry's booking mail ([mail.md](mail.md)). The token is kept in `~/.diem/google/`,
readable by you only; remove the file to sign out. Changing your Google password signs you out.

## Keeping up

`diem sync` fetches the changes, proposes entries from 30 days back to 90 ahead and looks for their mail.
`diem import --all` then `diem mail` does the same for the whole history, once. `deploy/diem-sync.timer` runs it
hourly. Give it the same environment as the server, so both use one database.
