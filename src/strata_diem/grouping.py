"""Which day something belongs to, and which things belong together. Pure, so the fuzzy rules can be tested and tuned.

A day runs from getting up to getting up, not midnight to midnight: a photo at five past twelve is still the night
before. Where a watch recorded sleep, waking is the boundary. Where it did not, a small-hours item carries on the
evening it follows; after a long quiet, 3am is an early start."""

import datetime
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

DAY = datetime.timedelta(days=1)
STALE = datetime.timedelta(hours=30)  # a wake older than this says nothing: the watch was off
CARRIES_ON = datetime.timedelta(hours=4)
SMALL_HOURS = 5  # before this local hour an item may still be the night before
EARLY_START = 2  # from this hour, with nothing before it, it is a new day
NEAR_M = 500.0
BURST = datetime.timedelta(minutes=30)
SLACK = datetime.timedelta(minutes=10)


@dataclass(frozen=True)
class Sleep:
    start: datetime.datetime  # UTC
    end: datetime.datetime
    offset: datetime.timedelta  # local minus UTC where the sleeper was: the only zone clue the data gives


@dataclass
class Item:
    key: int
    kind: str  # stay | journey | activity | calendar | photo
    start: datetime.datetime  # UTC
    end: datetime.datetime | None = None
    lat: float | None = None
    lon: float | None = None
    all_day: bool = False
    day: datetime.date = datetime.date.min
    offset: datetime.timedelta = field(default_factory=datetime.timedelta)

    @property
    def until(self) -> datetime.datetime:
        return self.end or self.start


def assign_days(items: list[Item], sleeps: Sequence[Sleep], zone: datetime.tzinfo) -> None:
    """Set each item's `day` and local `offset`."""
    woke = sorted(sleeps, key=lambda s: s.end)
    before: Item | None = None
    i = 0
    last: Sleep | None = None
    for item in sorted(items, key=lambda x: (x.start, x.key)):
        while i < len(woke) and woke[i].end <= item.start:
            last = woke[i]
            i += 1
        fresh = last if last and item.start - last.end < STALE else None
        offset = fresh.offset if fresh else item.start.astimezone(zone).utcoffset() or datetime.timedelta()
        item.offset = offset
        local = item.start + offset
        if item.all_day:
            item.day = local.date()
            continue  # a whole day says nothing about when anyone was up
        woken = (fresh.end + fresh.offset).date() if fresh else None
        # yesterday's waking only still holds in the small hours: by morning it is a new day, watch or no watch
        if woken and (woken == local.date() or (woken == local.date() - DAY and local.hour < SMALL_HOURS)):
            item.day = woken
        elif local.hour >= SMALL_HOURS:
            item.day = local.date()
        elif before and item.start - before.until < CARRIES_ON:
            item.day = before.day
        else:
            item.day = local.date() if local.hour >= EARLY_START else local.date() - DAY
        if before is None or item.until > before.until:
            before = item


def metres(a: Item, b: Item) -> float | None:
    if a.lat is None or a.lon is None or b.lat is None or b.lon is None:
        return None
    x = math.radians(b.lon - a.lon) * math.cos(math.radians((a.lat + b.lat) / 2))
    return 6_371_000 * math.hypot(x, math.radians(b.lat - a.lat))


def _near(a: Item, b: Item) -> bool:
    d = metres(a, b)
    return d is None or d <= NEAR_M


def _same_occasion(a: Item, b: Item) -> bool:
    """Two spans that are one thing: mostly overlapping and of a like length, so a meeting does not swallow the whole
    working day around it."""
    if a.end is None or b.end is None or {a.kind, b.kind} & {"journey", "activity"} or not _near(a, b):
        return False
    short, long = sorted((a.end - a.start, b.end - b.start))
    overlap = min(a.end, b.end) - max(a.start, b.start)
    return overlap > datetime.timedelta() and overlap >= short / 2 and long <= 3 * short + datetime.timedelta(hours=1)


def group(items: Sequence[Item]) -> list[list[Item]]:
    """Items of one day that are one happening. Spans group by occasion; a moment (a photo) joins the tightest span it
    falls inside, else the other moments around it."""
    groups: list[list[Item]] = []
    ordered = sorted(items, key=lambda x: (x.day, x.start, x.key))
    spans = [x for x in ordered if x.end is not None and not x.all_day]
    for item in spans:
        home = next((g for g in groups if g[0].day == item.day and any(_same_occasion(m, item) for m in g)), None)
        if home:
            home.append(item)
        else:
            groups.append([item])
    bursts: list[list[Item]] = []
    for item in ordered:
        if item.all_day:
            groups.append([item])
            continue
        if item.end is not None:
            continue
        around = [
            (m.until - m.start, n)
            for n, g in enumerate(groups)
            for m in g
            if m.end is not None
            and not m.all_day
            and m.start - SLACK <= item.start <= m.end + SLACK
            # a journey is everywhere along its way, so where it began says nothing about a photo from it
            and (m.kind in ("journey", "activity") or _near(m, item))
        ]
        if around:
            groups[min(around)[1]].append(item)
            continue
        last = bursts[-1] if bursts else None
        if last and last[-1].day == item.day and item.start - last[-1].start <= BURST and _near(last[-1], item):
            last.append(item)
        else:
            bursts.append([item])
    return sorted(groups + bursts, key=lambda g: min((m.start, m.key) for m in g))
