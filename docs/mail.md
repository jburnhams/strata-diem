# The mail behind an entry

`diem mail` (and `diem sync`, for its window) looks for the mail of every entry that has a calendar event, and attaches
up to three emails as `gmail` sources. They say you meant to go, not that you did, so they never confirm an entry alone.

## Where it looks (`mail.py`)

- **The loaded export** (`gmail.messages`, `attachments`, `chunks`; strata-takeout), read-only: mail of the year before
  that uses the entry's words, plus the closest by meaning (strata-models `text-embed`, the model the mail was embedded
  with). Without the service, words alone.
- **Gmail itself** (`gmail.py`), for every signed-in account: searches for a booking, a PDF ticket, the date, and your
  own messages. Current where the export is not. Gmail limits requests per minute, so a long run waits and carries
  on: allow hours for years of history.

## What counts (`matching.py`)

Something must name the occasion (the title's or place's telling words, or close meaning) and something must tie the
mail to it: its date written in the mail, a booking or your reply beside the words, or words in the subject with close
meaning. A word many places share ("theatre", "hotel", "London") names nothing by itself, a title that is only a
venue needs the date in the mail, and beside dated mail an undated one must be nearly as good. Links, addresses and
postcodes in an entry are never searched for. Ticket attachments and confirmations score higher. Mail from a list, under Promotions, or that reads like
selling ("on sale", "book now") is left out unless it has a ticket, confirms an order or you replied. A title with no
telling word ("Dinner") is not searched for. The page shows why each was matched.

An email you remove stays removed. An entry is searched once, again if its title, day or place change, and daily while
it is still to come or under a week old. `--again` repeats everything (after changing the rules, bump `matching.RULES`).
