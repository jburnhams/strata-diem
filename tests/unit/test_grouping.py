import datetime as dt

from strata_diem import grouping as g

UTC, LONDON = dt.UTC, dt.UTC


def at(day: int, h: int, m: int = 0) -> dt.datetime:
    return dt.datetime(2026, 3, day, h, m, tzinfo=UTC)


def item(key: int, kind: str, start: dt.datetime, end: dt.datetime | None = None, lat: float | None = None) -> g.Item:
    return g.Item(key, kind, start, end, lat, None if lat is None else 0.0)


def days(items: list[g.Item], sleeps: list[g.Sleep] | None = None) -> list[int]:
    g.assign_days(items, sleeps or [], UTC)
    return [i.day.day for i in items]


def test_five_past_midnight_is_still_the_night_before():
    assert days([item(1, "photo", at(1, 23, 0)), item(2, "photo", at(2, 0, 5))]) == [1, 1]
    # even with nothing earlier: nobody gets up at five past twelve
    assert days([item(1, "photo", at(2, 0, 5))]) == [1]


def test_three_in_the_morning_after_a_quiet_night_is_an_early_start():
    assert days([item(1, "photo", at(1, 20)), item(2, "journey", at(2, 3))]) == [1, 2]
    assert days([item(1, "photo", at(2, 1, 30)), item(2, "photo", at(2, 3))]) == [1, 1]  # still out


def test_waking_up_is_where_a_day_starts():
    nights = [
        g.Sleep(at(1, 0), at(1, 8), dt.timedelta()),
        g.Sleep(at(2, 2), at(2, 9), dt.timedelta()),
    ]
    items = [item(1, "photo", at(2, 1, 30)), item(2, "photo", at(2, 3)), item(3, "photo", at(2, 9, 30))]
    assert days(items, nights) == [1, 1, 2]


def test_the_sleepers_offset_decides_the_local_day():
    abroad = [g.Sleep(at(1, 14), at(1, 21), dt.timedelta(hours=9))]  # up at 06:00 on the 2nd, local
    items = [item(1, "photo", at(1, 22))]
    assert days(items, abroad) == [2]
    assert items[0].offset == dt.timedelta(hours=9)
    g.assign_days(items, [g.Sleep(at(1, 0), at(1, 1), dt.timedelta(hours=9))], UTC)
    assert items[0].offset == dt.timedelta(hours=9)


def test_an_old_night_says_nothing():
    stale = [g.Sleep(at(1, 0), at(1, 8), dt.timedelta(hours=9))]
    items = [item(1, "photo", at(20, 12))]
    assert days(items, stale) == [20]
    assert items[0].offset == dt.timedelta()


def keys(items: list[g.Item]) -> list[list[int]]:
    g.assign_days(items, [], UTC)
    return [sorted(m.key for m in group) for group in g.group(items)]


def test_a_booking_the_stay_it_matches_and_a_photo_are_one_thing():
    items = [
        item(1, "calendar", at(1, 19, 30), at(1, 22)),
        item(2, "stay", at(1, 19, 5), at(1, 22, 40), lat=51.0),
        item(3, "photo", at(1, 20), lat=51.001),
    ]
    assert keys(items) == [[1, 2, 3]]


def test_a_meeting_does_not_swallow_the_working_day():
    items = [item(1, "stay", at(1, 9), at(1, 18), lat=51.0), item(2, "calendar", at(1, 11), at(1, 12))]
    assert keys(items) == [[1], [2]]


def test_places_far_apart_stay_apart_and_photos_on_a_journey_join_it():
    items = [
        item(1, "stay", at(1, 10), at(1, 11), lat=51.0),
        item(2, "stay", at(1, 10), at(1, 11), lat=52.0),
        item(3, "journey", at(1, 12), at(1, 13), lat=51.0),
        item(4, "photo", at(1, 12, 30), lat=51.5),
    ]
    assert keys(items) == [[1], [2], [3, 4]]


def test_loose_photos_cluster_by_time_and_place():
    items = [
        item(1, "photo", at(1, 10), lat=51.0),
        item(2, "photo", at(1, 10, 20), lat=51.0),
        item(3, "photo", at(1, 10, 25), lat=52.0),
        item(4, "photo", at(1, 15), lat=52.0),
    ]
    items.append(g.Item(5, "calendar", at(1, 0), at(2, 0), all_day=True))
    assert keys(items) == [[5], [1, 2], [3], [4]]
    assert g.metres(items[0], items[4]) is None
