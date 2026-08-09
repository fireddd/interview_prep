"""
Extension 3 (Staff): time zones and DST — "every Tuesday at 09:00" stops being a single fact.

What it adds
------------
* `to_utc` / `from_utc` — wall-clock <-> instant conversion with an explicit, documented policy for
  the two clock times that are not facts either: the spring-forward hour that does not exist, and
  the fall-back hour that happens twice.
* `ZonedWeekly` — a `RecurrenceRule` that steps in a *local* wall clock and converts each occurrence
  to UTC independently. Consecutive occurrences of one series can therefore be 168 hours apart, or
  167, or 169.
* `ZonedHours` — `WorkingHours` stated in the attendee's own zone and projected onto the UTC
  timeline, so two people's bookable windows stretch and slide relative to each other twice a year.
* `agenda` / `local_time` — rendering, because a slot no longer has one wall-clock reading.
* `first_clash` — the diagnostic this extension exists for: two series that are back-to-back at
  booking time and collide N occurrences later, purely because their zones change offset on
  different dates.

Client-contract delta
---------------------
This is the tier that renegotiates the contract, in three places:

1. **Every naive `datetime` crossing the `SchedulerService` boundary is now UTC.** The core's
   interval algebra (`merge`, `subtract`, `intersect`) and `WorkingHours.windows` are naive
   wall-clock arithmetic; that is only sound on a single monotone timeline. Callers that used to
   pass local times and read local times must now convert at the edge. `hold`, `find_slots`,
   `block` and `TimeSlot` keep their exact signatures — their *interpretation* changed.

2. **`TimeSlot.__str__` is no longer a display method.** It renders the UTC reading. User-facing
   output must go through `local_time(slot, zone)` or `agenda(...)`.

3. **A recurring booking is a rule, not a period.** `Meeting.slot` is the anchor instant and
   `Meeting.rule` owns the zone; you cannot recover the series by adding a fixed timedelta to the
   anchor. Anything that walked a series that way (a naive report, a cache keyed by
   "start + n*7d") is now wrong.

`solution.py` is unmodified. `SchedulerService._horizon`'s 90-day validation window is what makes
the DST clash catchable at all, and this extension leans on it deliberately.
"""

from __future__ import annotations

from datetime import date, datetime, time as clock_time, timedelta, timezone
from typing import Iterable, Iterator, Mapping, Sequence
from zoneinfo import ZoneInfo

from solution import (
    Room,
    RecurrenceRule,
    SchedulerService,
    SlotConflictError,
    TimeSlot,
    WorkingHours,
    intersect_all,
)

UTC = timezone.utc


# ---------------------------------------------------------------------------
# The conversion layer: where the two undefined wall clocks get a policy
# ---------------------------------------------------------------------------


def to_utc(wall: datetime, zone: ZoneInfo) -> datetime:
    """Naive local wall clock -> naive UTC.

    Policy, stated once so every caller inherits it:
      * ambiguous (fall-back) times resolve to `fold=0`, the first pass through that hour — this is
        what a person who wrote "01:30" before the clocks changed meant;
      * nonexistent (spring-forward) times are pushed forward by the size of the gap, so 02:30 on a
        US spring-forward Sunday becomes 03:30 rather than silently becoming 01:30 or raising.
    """
    aware = wall.replace(tzinfo=zone, fold=0)
    if aware.astimezone(UTC).astimezone(zone).replace(tzinfo=None) != wall:
        gap = wall.replace(tzinfo=zone, fold=1).utcoffset() - aware.utcoffset()
        aware = (wall + gap).replace(tzinfo=zone, fold=0)
    return aware.astimezone(UTC).replace(tzinfo=None)


def from_utc(instant: datetime, zone: ZoneInfo) -> datetime:
    """Naive UTC -> naive local wall clock."""
    return instant.replace(tzinfo=UTC).astimezone(zone).replace(tzinfo=None)


def local_time(slot: TimeSlot, zone: ZoneInfo) -> str:
    return f"{from_utc(slot.start, zone):%m-%d %H:%M}"


def agenda(slot: TimeSlot, zones: Mapping[str, ZoneInfo]) -> dict[str, str]:
    """One slot, one reading per attendee. There is no single 'the' time."""
    return {who: local_time(slot, zone) for who, zone in zones.items()}


# ---------------------------------------------------------------------------
# Recurrence that steps in wall clock, not in elapsed time
# ---------------------------------------------------------------------------


class ZonedWeekly(RecurrenceRule):
    """Every n weeks at the anchor's local wall time in `zone`.

    The base slot is a UTC anchor; its local reading defines the wall time that is held fixed. Each
    occurrence is re-derived from that wall time, so the *instant* moves when the zone's offset
    changes. Duration stays absolute: a 60-minute meeting is 60 minutes even across a transition.
    """

    def __init__(self, zone: ZoneInfo, interval_weeks: int = 1, count: int | None = None,
                 exceptions: Iterable[date] = ()) -> None:
        super().__init__(exceptions)
        self.zone = zone
        self._interval = interval_weeks
        self._count = count

    def _candidates(self, base: TimeSlot, window: TimeSlot) -> Iterator[TimeSlot]:
        wall = from_utc(base.start, self.zone)
        step = timedelta(weeks=self._interval)
        emitted = 0
        while self._count is None or emitted < self._count:
            start = to_utc(wall, self.zone)
            if start >= window.end + base.duration:
                return
            yield TimeSlot(start, start + base.duration)
            wall += step
            emitted += 1

    def local_readings(self, base: TimeSlot, window: TimeSlot, zone: ZoneInfo) -> list[str]:
        """What this series says on someone else's wall clock — the whole point of the tier."""
        return [local_time(slot, zone) for slot in self.occurrences(base, window)]


class ZonedHours(WorkingHours):
    """Working hours stated in an attendee's zone, projected onto the UTC timeline."""

    def __init__(self, zone: ZoneInfo, start: clock_time = clock_time(9, 0),
                 end: clock_time = clock_time(17, 0),
                 weekdays: frozenset[int] = frozenset({0, 1, 2, 3, 4})) -> None:
        super().__init__(start, end, weekdays)
        object.__setattr__(self, "zone", zone)

    def windows(self, window: TimeSlot) -> list[TimeSlot]:
        cursor = from_utc(window.start, self.zone).date() - timedelta(days=1)
        last = from_utc(window.end, self.zone).date() + timedelta(days=1)
        days: list[TimeSlot] = []
        while cursor <= last:
            if cursor.weekday() in self.weekdays:
                day = TimeSlot(to_utc(datetime.combine(cursor, self.start), self.zone),
                               to_utc(datetime.combine(cursor, self.end), self.zone))
                clipped = day.clip(window)
                if clipped is not None:
                    days.append(clipped)
            cursor += timedelta(days=1)
        return days


def first_clash(left: RecurrenceRule, left_base: TimeSlot,
                right: RecurrenceRule, right_base: TimeSlot,
                window: TimeSlot) -> tuple[TimeSlot, TimeSlot] | None:
    """The first pair of occurrences that overlap. Two series contiguous today can find one."""
    rights: Sequence[TimeSlot] = right.occurrences(right_base, window)
    for a in left.occurrences(left_base, window):
        for b in rights:
            if a.overlaps(b):
                return a, b
    return None


def main() -> None:
    london = ZoneInfo("Europe/London")
    new_york = ZoneInfo("America/New_York")

    # --- the two wall clocks that are not facts ---------------------------
    # 2026-03-08 02:30 New York does not exist; it is pushed to 03:30 EDT = 07:30 UTC.
    assert to_utc(datetime(2026, 3, 8, 2, 30), new_york) == datetime(2026, 3, 8, 7, 30)
    # 2026-11-01 01:30 New York happens twice; fold=0 means EDT (UTC-4) = 05:30 UTC.
    assert to_utc(datetime(2026, 11, 1, 1, 30), new_york) == datetime(2026, 11, 1, 5, 30)
    # An ordinary winter time round-trips exactly.
    assert to_utc(datetime(2026, 2, 3, 9, 0), london) == datetime(2026, 2, 3, 9, 0)
    assert from_utc(datetime(2026, 4, 7, 8, 0), london) == datetime(2026, 4, 7, 9, 0)

    # --- one series, two irreconcilable readings --------------------------
    # Tuesdays 09:00 London, anchored 2026-03-03 (09:00 London == 09:00 UTC in winter).
    anchor = TimeSlot(datetime(2026, 3, 3, 9, 0), datetime(2026, 3, 3, 10, 0))
    weekly = ZonedWeekly(london, count=6)
    quarter = TimeSlot(datetime(2026, 3, 1), datetime(2026, 4, 30))

    assert weekly.local_readings(anchor, quarter, london) == [
        "03-03 09:00", "03-10 09:00", "03-17 09:00",
        "03-24 09:00", "03-31 09:00", "04-07 09:00",
    ], weekly.local_readings(anchor, quarter, london)

    # The same series, on a New York wall clock: 04:00, then 05:00 (US springs forward 03-08),
    # then 04:00 again (EU springs forward 03-29). Nobody moved the meeting.
    ny_readings = weekly.local_readings(anchor, quarter, new_york)
    assert ny_readings == [
        "03-03 04:00", "03-10 05:00", "03-17 05:00",
        "03-24 05:00", "03-31 04:00", "04-07 04:00",
    ], ny_readings

    # And on the absolute timeline the gaps between occurrences are not all a week.
    instants = weekly.occurrences(anchor, quarter)
    gaps = [instants[i + 1].start - instants[i].start for i in range(len(instants) - 1)]
    assert gaps == [
        timedelta(weeks=1), timedelta(weeks=1), timedelta(weeks=1),
        timedelta(days=6, hours=23),  # 03-24 -> 03-31: London springs forward in between
        timedelta(weeks=1),
    ], gaps

    # --- contiguous today, overlapping in three weeks ---------------------
    # A: 09:00-10:00 London.  B: 05:00-06:00 New York, which in winter is 10:00-11:00 UTC —
    # back-to-back, no conflict, half-open intervals. Until 03-08.
    ny_anchor = TimeSlot(datetime(2026, 3, 3, 10, 0), datetime(2026, 3, 3, 11, 0))
    ny_weekly = ZonedWeekly(new_york, count=6)
    assert local_time(ny_anchor, new_york) == "03-03 05:00"
    assert not weekly.occurrences(anchor, quarter)[0].overlaps(
        ny_weekly.occurrences(ny_anchor, quarter)[0]
    ), "week one is genuinely back-to-back"

    clash = first_clash(weekly, anchor, ny_weekly, ny_anchor, quarter)
    assert clash is not None
    assert (str(clash[0]), str(clash[1])) == ("03-10 09:00-10:00", "03-10 09:00-10:00"), clash
    assert agenda(clash[0], {"ana": london, "bo": new_york}) == {
        "ana": "03-10 09:00", "bo": "03-10 05:00",
    }

    # --- the service rejects the pair, on an occurrence nobody booked -----
    rooms = [Room("Broom", 4, frozenset({"whiteboard"})), Room("Nook", 9, frozenset({"screen"}))]
    service = SchedulerService(rooms, hold_ttl=1_000.0, clock=lambda: 0.0)
    service.register("ana", ZonedHours(london))
    service.register("bo", ZonedHours(new_york))

    standup = service.hold("london standup", "ana", ["bo"], anchor, weekly)
    assert standup.room == "Broom", standup.room
    try:
        service.hold("ny early call", "bo", ["ana"], ny_anchor, ny_weekly)
    except SlotConflictError as exc:
        # The first occurrence is fine; occurrence two is not. The 90-day horizon caught it.
        assert "ana" in str(exc) and "bo" in str(exc), str(exc)
    else:  # pragma: no cover
        raise AssertionError("03-10 collides once New York springs forward")

    # Anchor the second series an hour later in local terms and it survives the whole quarter.
    later_anchor = TimeSlot(datetime(2026, 3, 3, 11, 0), datetime(2026, 3, 3, 12, 0))
    call = service.hold("ny mid-morning call", "bo", ["ana"], later_anchor,
                        ZonedWeekly(new_york, count=6))
    assert local_time(call.slot, new_york) == "03-03 06:00"
    # Both series fit in Broom: 06:00 New York never lands on 09:00 London inside the quarter.
    assert call.room == "Broom", call.room
    assert first_clash(weekly, anchor, ZonedWeekly(new_york, count=6), later_anchor, quarter) is None

    # --- working hours in two zones slide past each other ------------------
    def overlap_hours(day: date) -> float:
        window = TimeSlot(datetime.combine(day, clock_time(0, 0)),
                          datetime.combine(day, clock_time(23, 59)))
        quiet = SchedulerService()
        quiet.register("ana", ZonedHours(london))
        quiet.register("bo", ZonedHours(new_york))
        common = intersect_all([
            quiet.calendar(who).free(window, timedelta(minutes=30)) for who in ("ana", "bo")
        ])
        return sum((s.duration for s in common), timedelta()) / timedelta(hours=1)

    # Winter: London 09-17 UTC vs New York 14-22 UTC -> 3h.
    # After 03-08 New York is UTC-4 (13-21) while London has not moved -> 4h.
    # After 03-29 London is UTC+1 (08-16) -> back to 3h.
    assert overlap_hours(date(2026, 3, 3)) == 3.0
    assert overlap_hours(date(2026, 3, 10)) == 4.0
    assert overlap_hours(date(2026, 3, 31)) == 3.0

    # The slot the service offers is one instant with two readings; both are inside working hours.
    tuesday = TimeSlot(datetime(2026, 3, 10, 0, 0), datetime(2026, 3, 10, 23, 59))
    fresh = SchedulerService()
    fresh.register("ana", ZonedHours(london))
    fresh.register("bo", ZonedHours(new_york))
    offered = fresh.find_slots(["ana", "bo"], timedelta(hours=1), tuesday, limit=1)[0]
    assert str(offered) == "03-10 13:00-14:00", str(offered)
    assert agenda(offered, {"ana": london, "bo": new_york}) == {
        "ana": "03-10 13:00", "bo": "03-10 09:00",
    }

    print("extension 3 ok")


if __name__ == "__main__":
    main()
