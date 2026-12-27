"""The pipeline over synthetic copies of the other jobs' tables."""

import datetime as dt
from typing import Any

import pytest
from sqlalchemy.orm import Session

from strata_diem import diary, inbox, sources

SPAN = inbox.Range(first=dt.date(2026, 3, 1), last=dt.date(2026, 3, 7))


def at(day: int, h: int, m: int = 0) -> dt.datetime:
    return dt.datetime(2026, 3, day, h, m, tzinfo=dt.UTC)


def ms(t: dt.datetime) -> int:
    return int(t.timestamp() * 1000)


@pytest.fixture
def db(db_session: Session) -> Session:
    sources._translated(db_session)
    if db_session.get_bind().dialect.name == "postgresql":
        from sqlalchemy.schema import CreateSchema

        for name in sources.SCHEMAS:
            db_session.execute(CreateSchema(name, if_not_exists=True))
    sources.theirs.drop_all(db_session.connection())
    sources.theirs.create_all(db_session.connection())
    db_session.commit()
    return db_session


def put(db: Session, table: Any, **values: Any) -> None:
    db.execute(table.insert().values(**values))
    db.commit()


def evening(db: Session) -> None:
    put(db, sources.events, id=1, account="a", uid="u1", summary="Play", location="Old Hall",
        start_at=at(2, 19, 30), end_at=at(2, 22), all_day=False, status="CONFIRMED")  # fmt: skip
    put(db, sources.events, id=2, account="b", uid="u1", summary="Play", start_at=at(2, 19, 30), all_day=False)
    put(db, sources.events, id=3, account="a", uid="u2", summary="Off", start_at=at(2, 9), status="CANCELLED")
    put(db, sources.stays, id=1, account="a", start_at=at(2, 19, 10), end_at=at(2, 22, 20), lat=51.0, lon=0.0,
        name="Old Hall")  # fmt: skip
    put(db, sources.points, id=1, account="a", source="google-photos", ext_id="p1", at=at(3, 0, 5), lat=51.3,
        lon=0.0, details={"title": "IMG_1.jpg", "url": "https://example.com/p1"})  # fmt: skip
    put(db, sources.points, id=2, account="a", source="google-photos", ext_id="p2", at=at(2, 20), lat=51.0, lon=0.0,
        doubt="shared-album")  # fmt: skip
    put(db, sources.journeys, id=1, account="a", kind="journey", start_at=at(4, 8), end_at=at(4, 9), start_lat=51.0,
        start_lon=0.0, distance_m=12000.0, mode="running", mode_from="activity")  # fmt: skip


def entries(db: Session) -> list[diary.EntryOut]:
    return diary.month(db, "2026-03")


def test_sources_become_proposed_entries(db: Session):
    evening(db)
    night = {
        "dailySleepDTO": {
            "sleepStartTimestampGMT": ms(at(3, 0, 30)),
            "sleepEndTimestampGMT": ms(at(3, 8)),
            "sleepEndTimestampLocal": ms(at(3, 8)),
        }
    }
    put(db, sources.daily, kind="sleep", date="2026-03-03", json=night)
    put(db, sources.daily, kind="sleep", date="2026-03-04", json={"dailySleepDTO": {}})
    put(db, sources.daily, kind="sleep", date="2026-03-05", json=None)

    r = inbox.run(db, SPAN)
    assert (r.found, r.new, r.proposed, r.nights, r.missing) == (4, 4, 3, 1, [])

    play, photo, run = entries(db)
    assert (play.title, play.kind, play.place, play.status, play.proposed) == (
        "Play",
        "appointment",
        "Old Hall",
        "possible",  # two sources agree, but nobody has looked
        True,
    )
    assert sorted(e.source for e in play.evidence) == ["google_calendar", "places"]
    assert (photo.title, photo.date.day, photo.start) == ("Photo", 2, "00:05")  # still the night of the 2nd
    assert (run.title, run.kind) == ("Running, 12.0 km", "activity")

    listed = inbox.listing(db, "2026-03")
    assert [i.day.day for i in listed] == [4, 2, 2, 2]
    assert all(i.entry_id for i in listed)


def test_running_again_changes_nothing_and_keeps_what_you_touched(db: Session):
    evening(db)
    inbox.run(db, SPAN)
    before = [(e.id, e.title) for e in entries(db)]
    again = inbox.run(db, SPAN)
    assert again.new == 0
    assert [(e.id, e.title) for e in entries(db)] == before

    play = entries(db)[0]
    mine = diary.save(db, diary.EntryIn(title="The play", date=play.date, start=dt.time(19, 30)), play.id)
    assert not mine.proposed
    diary.confirm(db, mine.id, True)
    inbox.run(db, SPAN)
    kept = diary.get(db, mine.id)
    assert (kept.title, kept.status, len(kept.evidence)) == ("The play", "confirmed", 2)


def test_what_you_remove_is_not_proposed_again(db: Session):
    evening(db)
    inbox.run(db, SPAN)
    run = entries(db)[-1]
    diary.remove(db, run.id)
    play = entries(db)[0]
    diary.remove_evidence(db, play.id, play.evidence[0].id)
    inbox.run(db, SPAN)
    assert [e.title for e in entries(db)][-1] != run.title
    assert len(diary.get(db, play.id).evidence) == 1
    assert sum(i.ignored for i in inbox.listing(db, "2026-03")) == 2


def test_what_a_source_stops_saying_goes(db: Session):
    evening(db)
    inbox.run(db, SPAN)
    db.execute(sources.journeys.delete())
    db.execute(sources.points.delete())
    db.commit()
    inbox.run(db, SPAN)
    assert [e.title for e in entries(db)] == ["Play"]
    assert len(inbox.listing(db, "2026-03")) == 2


def test_a_database_without_the_sources_says_which(db_session: Session):
    r = inbox.run(db_session, SPAN)
    assert r.found == 0
    assert r.missing == ["location.stays", "location.journeys", "location.points", "pim.events", "garmin.daily"]


def test_ranges_and_months_are_checked(db: Session):
    with pytest.raises(ValueError, match="at most a year"):
        inbox.Range(first=dt.date(2026, 3, 2), last=dt.date(2026, 3, 1))
    with pytest.raises(ValueError, match="not a month"):
        inbox.listing(db, "March")


def test_a_night_stored_without_its_wrapper_and_an_all_day_event(db: Session):
    night = {
        "sleepStartTimestampGMT": ms(at(1, 23)),
        "sleepEndTimestampGMT": ms(at(2, 7)),
        "sleepEndTimestampLocal": ms(at(2, 8)),
    }
    put(db, sources.daily, kind="sleep", date="2026-03-02", json=night)
    # ends at the midnight after its last day, as calendars write it
    put(db, sources.events, id=1, account="a", uid="u1", summary="Away", start_at=at(3, 0), end_at=at(5, 0),
        all_day=True)  # fmt: skip
    r = inbox.run(db, SPAN)
    assert r.nights == 1
    assert [d.day for d in entries(db)[0].days] == [3, 4]
