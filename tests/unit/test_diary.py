import datetime

import pytest
from sqlalchemy.orm import Session

from strata_diem import diary

NOW = datetime.datetime(2026, 3, 10, tzinfo=datetime.UTC)
PAST, LATER = NOW - datetime.timedelta(1), NOW + datetime.timedelta(1)


@pytest.mark.parametrize(
    ("sources", "start", "by_hand", "expected"),
    [
        ([], LATER, True, "future"),
        ([], PAST, False, "possible"),
        ([], PAST, True, "confirmed"),
        (["google_calendar", "gmail"], PAST, False, "possible"),  # meant to go; nothing shows it
        (["photo"], PAST, False, "possible"),  # one source only
        (["places", "places"], PAST, False, "possible"),
        (["google_calendar", "places"], PAST, False, "confirmed"),
        (["photo", "places"], PAST, False, "confirmed"),
    ],
)
def test_status(sources: list[str], start: datetime.datetime, by_hand: bool, expected: str):
    assert diary.status(sources, start, by_hand, NOW) == expected


def entry(**fields: object) -> diary.EntryIn:
    return diary.EntryIn.model_validate({"title": "Show", "date": "2026-07-01", **fields})


def test_times_are_typed_in_the_zone_and_stored_in_utc(db_session: Session):
    made = diary.save(db_session, entry(start="00:30", end="02:00", place=" Hall ", notes=" "))
    assert (made.date.isoformat(), made.start, made.end, made.place, made.notes) == (
        "2026-07-01",
        "00:30",
        "02:00",
        "Hall",
        None,
    )
    # 00:30 in London in July is the day before in UTC, and still lists under July
    assert [e.id for e in diary.month(db_session, "2026-07")] == [made.id]
    assert diary.month(db_session, "2026-06") == []


def test_all_day_and_spans_across_months(db_session: Session):
    trip = diary.save(db_session, entry(title="Trip", date="2026-06-29", end_date="2026-07-02"))
    assert (trip.start, trip.end, len(trip.days)) == (None, None, 4)
    assert [e.title for e in diary.month(db_session, "2026-07")] == ["Trip"]
    late = diary.save(db_session, entry(title="Late", start="23:00", end_date="2026-07-02"))
    assert late.end == "23:00"


@pytest.mark.parametrize(
    ("fields", "sentence"),
    [
        ({"title": "   "}, "Give the entry a title"),
        ({"end": "10:00"}, "Give a start time"),
        ({"start": "10:00", "end": "09:00"}, "end is before the start"),
    ],
)
def test_refusals(db_session: Session, fields: dict[str, str], sentence: str):
    with pytest.raises(ValueError, match=sentence):
        diary.save(db_session, entry(**fields))


def test_evidence_confirm_edit_and_remove(db_session: Session):
    made = diary.save(db_session, entry(date="2026-01-05", start="19:30"))
    diary.add_evidence(db_session, made.id, diary.EvidenceIn(source="google_calendar", title="Show", ref="ev1"))
    seen = diary.EvidenceIn(
        source="places",
        title="Stay",
        start_at=datetime.datetime(2026, 1, 5, 19, 5),
        end_at=datetime.datetime(2026, 1, 5, 22, 40, tzinfo=datetime.UTC),
        people=[" Ada ", " "],
    )
    out = diary.add_evidence(db_session, made.id, seen)
    assert out.status == "confirmed"
    assert (out.evidence[1].seen, out.evidence[1].people) == ("19:05 to 22:40", ["Ada"])
    with pytest.raises(ValueError, match="already attached"):
        diary.add_evidence(db_session, made.id, diary.EvidenceIn(source="google_calendar", title="x", ref="ev1"))
    with pytest.raises(ValueError, match="http"):
        diary.add_evidence(db_session, made.id, diary.EvidenceIn(source="other", title="x", link="javascript:alert(1)"))
    assert diary.remove_evidence(db_session, made.id, out.evidence[1].id).status == "possible"
    with pytest.raises(KeyError, match="no source"):
        diary.remove_evidence(db_session, made.id, 999)
    assert diary.confirm(db_session, made.id, True).status == "confirmed"
    edited = diary.save(db_session, entry(title="Play", date="2026-01-06"), made.id)
    assert (edited.title, edited.confirmed_by_hand, len(edited.evidence)) == ("Play", True, 1)
    assert diary.count(db_session) == 1
    assert diary.remove(db_session, made.id).title == "Play"
    with pytest.raises(KeyError, match="no entry"):
        diary.get(db_session, made.id)
    with pytest.raises(ValueError, match="not a month"):
        diary.month(db_session, "July")
