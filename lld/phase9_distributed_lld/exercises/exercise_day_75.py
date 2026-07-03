"""
Machine Coding Exercise — Day 75: Calendar / Meeting Scheduler
Time limit: 90 minutes

Asked (in various forms) at: Google, Microsoft, Airbnb, Calendly.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a meeting scheduler (Calendly / Google Calendar without the UI). Users and
rooms hold bookings over time INTERVALS. Booking reserves a room + attendees for
[start, end); reject if it overlaps an existing booking on the same room OR any
attendee. Cancel a booking, list a day's agenda sorted, and find FREE SLOTS of a
given duration common to several attendees within a window. Recurring meetings
(e.g. weekly) expand into occurrences over a query window.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. Time is integer minutes (injected epoch, no wall clock). Intervals are
   HALF-OPEN [start, end): touching is NOT a conflict.
2. book(room, attendees, start, end): reject on room OR attendee overlap; else
   return a booking id.
3. cancel(booking_id) frees the room/attendees.
4. agenda(entity, day_start, day_end): entity's bookings in the window, sorted.
5. free_slots(attendees, w_start, w_end, duration): merge all attendees' busy
   time, return gaps >= duration. Keep merge + gap-finding as SEPARATE pure
   functions.
6. Recurring meetings expand into concrete occurrences within a window.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
Pure in-memory, Python 3 stdlib only, deterministic (integer time), no input(),
no wall-clock sleep.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
find_earliest_slot(attendees, w_start, w_end, duration): return the FIRST slot
that fits everyone (or None) by reusing free_slots and taking the first gap.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (Interval / Booking / Recurrence / Scheduler)
| extensibility & OCP (new recurrence = new subclass) | correctness & edge
cases (overlap rejected, adjacent allowed, multi-calendar gaps, cancel frees,
recurring expansion) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. With half-open [start, end) intervals, what is the exact boolean test for
    "A overlaps B", and why does it let two meetings that touch coexist?
Q2. To find common free time for several attendees, what do you do with their
    busy intervals before computing gaps?
Q3. Booking adjacent meetings (10-11 then 11-12) is ALLOWED, yet merge_intervals
    coalesces adjacent BUSY intervals into one. Is that a contradiction?
Q4. Which GoF pattern lets you add a "monthly" recurrence without touching the
    Scheduler, and how do occurrences get generated?
Q5. Why expand a recurring meeting only within the query window instead of
    materializing the whole series up front?

--- ANSWERS ---
A1. overlap = (A.start < B.end) and (B.start < A.end). If they merely touch,
    A.end == B.start, so B.start < A.end is false -> no overlap. Half-open
    intervals make the shared endpoint belong to exactly one meeting.
A2. MERGE them into a single sorted union of busy time first (coalescing
    overlapping/adjacent), then take the complement within the window. The gaps
    of the merged union are the time everyone is simultaneously free.
A3. No. Conflict-check and busy-union answer different questions. Two adjacent
    bookings don't conflict (half-open), but for FREE-TIME purposes there is no
    usable gap between them, so merging them is correct.
A4. Strategy: Recurrence is an interface exposing a period(); Weekly/Daily/
    Monthly are subclasses. Occurrences are the base interval shifted by
    k * period for every k whose shifted interval intersects the window.
A5. A series can be effectively infinite; you only ever need the occurrences
    that fall in the window you're querying. Materializing lazily keeps memory
    bounded and the expansion cheap.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from itertools import count
from typing import Iterable, Optional

MIN_PER_DAY = 24 * 60
MIN_PER_WEEK = 7 * MIN_PER_DAY


@dataclass(frozen=True)
class Interval:
    start: int
    end: int

    def __post_init__(self):
        # TODO(you): reject empty/negative intervals
        raise NotImplementedError

    def overlaps(self, other: "Interval") -> bool:
        # TODO(you): half-open overlap test
        raise NotImplementedError


def merge_intervals(intervals: Iterable[Interval]) -> list[Interval]:
    # TODO(you): coalesce overlapping/adjacent intervals, sorted
    raise NotImplementedError


def free_slots(busy: Iterable[Interval], window: Interval,
               min_duration: int) -> list[Interval]:
    # TODO(you): complement of busy within window, gaps >= min_duration
    raise NotImplementedError


class Scheduler:
    def __init__(self):
        # TODO(you): booking store + id generator
        raise NotImplementedError

    def book(self, room: str, attendees: Iterable[str],
             start: int, end: int) -> int:
        raise NotImplementedError

    def cancel(self, booking_id: int) -> bool:
        raise NotImplementedError

    def free_slots(self, attendees, w_start, w_end, duration):
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

@dataclass(frozen=True)
class _Interval:
    start: int
    end: int

    def __post_init__(self):
        if self.start >= self.end:
            raise ValueError("empty interval")

    def overlaps(self, other) -> bool:
        return self.start < other.end and other.start < self.end


def _merge(intervals):
    ordered = sorted(intervals, key=lambda iv: iv.start)
    if not ordered:
        return []
    merged = [ordered[0]]
    for iv in ordered[1:]:
        last = merged[-1]
        if iv.start <= last.end:
            if iv.end > last.end:
                merged[-1] = _Interval(last.start, iv.end)
        else:
            merged.append(iv)
    return merged


def _free(busy, window, min_duration):
    clipped = []
    for iv in busy:
        s, e = max(iv.start, window.start), min(iv.end, window.end)
        if s < e:
            clipped.append(_Interval(s, e))
    merged = _merge(clipped)
    slots = []
    cursor = window.start
    for iv in merged:
        if iv.start - cursor >= min_duration:
            slots.append(_Interval(cursor, iv.start))
        cursor = max(cursor, iv.end)
    if window.end - cursor >= min_duration:
        slots.append(_Interval(cursor, window.end))
    return slots


@dataclass(frozen=True)
class _Booking:
    id: int
    room: str
    attendees: tuple
    interval: _Interval


class _Recurrence(ABC):
    @abstractmethod
    def period(self) -> int: ...

    def occurrences(self, base, window):
        step = self.period()
        out = []
        k = 0
        if base.start > window.start:
            k = -((base.start - window.start) // step) - 1
        for k in count(k):
            shifted = _Interval(base.start + k * step, base.end + k * step)
            if shifted.start >= window.end:
                break
            if shifted.end > window.start:
                out.append(shifted)
        return out


class _Daily(_Recurrence):
    def period(self) -> int:
        return MIN_PER_DAY


class _Weekly(_Recurrence):
    def period(self) -> int:
        return MIN_PER_WEEK


@dataclass
class _RecurringMeeting:
    room: str
    attendees: tuple
    base: _Interval
    recurrence: _Recurrence

    def expand(self, window):
        return self.recurrence.occurrences(self.base, window)


class _Conflict(Exception):
    pass


class _Scheduler:
    def __init__(self):
        self._bookings = {}
        self._ids = count(1)

    def book(self, room, attendees, start, end):
        interval = _Interval(start, end)
        attendees = tuple(attendees)
        wanted = set(attendees)
        for b in self._bookings.values():
            if b.interval.overlaps(interval) and (b.room == room or wanted & set(b.attendees)):
                raise _Conflict(f"conflict with {b.id}")
        bid = next(self._ids)
        self._bookings[bid] = _Booking(bid, room, attendees, interval)
        return bid

    def cancel(self, booking_id):
        return self._bookings.pop(booking_id, None) is not None

    def agenda(self, entity, day_start, day_end):
        window = _Interval(day_start, day_end)
        hits = [b for b in self._bookings.values()
                if (b.room == entity or entity in b.attendees)
                and b.interval.overlaps(window)]
        return sorted(hits, key=lambda b: b.interval.start)

    def busy_intervals(self, attendees, window):
        wanted = set(attendees)
        return [b.interval for b in self._bookings.values()
                if wanted & set(b.attendees) and b.interval.overlaps(window)]

    def free_slots(self, attendees, w_start, w_end, duration):
        window = _Interval(w_start, w_end)
        return _free(self.busy_intervals(attendees, window), window, duration)

    def find_earliest_slot(self, attendees, w_start, w_end, duration):
        slots = self.free_slots(attendees, w_start, w_end, duration)
        if not slots:
            return None
        return _Interval(slots[0].start, slots[0].start + duration)

    def add_recurring(self, meeting, window):
        return [self.book(meeting.room, meeting.attendees, o.start, o.end)
                for o in meeting.expand(window)]


# =============================================================================
# TESTS
# =============================================================================

def _hm(h, m=0):
    return h * 60 + m


def tests() -> None:
    # half-open overlap: adjacent NOT a conflict
    a = _Interval(_hm(9), _hm(10))
    b = _Interval(_hm(10), _hm(11))
    c = _Interval(_hm(9, 30), _hm(10, 30))
    assert not a.overlaps(b)
    assert a.overlaps(c)

    # empty interval rejected
    try:
        _Interval(5, 5)
        assert False
    except ValueError:
        pass

    sched = _Scheduler()
    id1 = sched.book("RoomA", ["alice", "bob"], _hm(9), _hm(10))
    # overlapping room
    try:
        sched.book("RoomA", ["carol"], _hm(9, 30), _hm(10, 30))
        assert False
    except _Conflict:
        pass
    # overlapping attendee, different room
    try:
        sched.book("RoomB", ["alice"], _hm(9, 30), _hm(10, 30))
        assert False
    except _Conflict:
        pass
    # adjacent -> allowed
    id2 = sched.book("RoomA", ["alice"], _hm(10), _hm(11))
    assert id2 != id1

    # agenda sorted
    sched.book("RoomA", ["alice"], _hm(14), _hm(15))
    ag = sched.agenda("alice", 0, _hm(24))
    assert [x.interval.start for x in ag] == sorted(x.interval.start for x in ag)
    assert len(ag) == 3

    # cancel frees the slot
    assert sched.cancel(id2) is True
    assert sched.cancel(id2) is False
    id3 = sched.book("RoomA", ["alice"], _hm(10), _hm(11))
    assert id3 not in (id1, id2)

    # merge_intervals coalesces overlapping + adjacent
    m = _merge([_Interval(0, 10), _Interval(10, 20), _Interval(25, 30)])
    assert [(x.start, x.end) for x in m] == [(0, 20), (25, 30)]

    # free slots across multiple calendars
    fs = _Scheduler()
    fs.book("R1", ["alice"], _hm(9), _hm(10))
    fs.book("R1", ["alice"], _hm(13), _hm(14))
    fs.book("R2", ["bob"], _hm(11), _hm(12))
    gaps = fs.free_slots(["alice", "bob"], _hm(9), _hm(17), 60)
    assert [(g.start, g.end) for g in gaps] == [
        (_hm(10), _hm(11)), (_hm(12), _hm(13)), (_hm(14), _hm(17))]
    gaps90 = fs.free_slots(["alice", "bob"], _hm(9), _hm(17), 90)
    assert [(g.start, g.end) for g in gaps90] == [(_hm(14), _hm(17))]

    # recurring weekly expansion
    weekly = _RecurringMeeting("Standup", ("team",),
                               _Interval(_hm(9), _hm(9, 30)), _Weekly())
    occ = weekly.expand(_Interval(0, 3 * MIN_PER_WEEK))
    assert [o.start for o in occ] == [_hm(9), _hm(9) + MIN_PER_WEEK,
                                      _hm(9) + 2 * MIN_PER_WEEK]
    rec = _Scheduler()
    assert len(rec.add_recurring(weekly, _Interval(0, 3 * MIN_PER_WEEK))) == 3

    # daily expansion respects window edges
    daily = _RecurringMeeting("D", ("x",), _Interval(_hm(8), _hm(8, 30)), _Daily())
    occ2 = daily.expand(_Interval(MIN_PER_DAY + _hm(7), 3 * MIN_PER_DAY + _hm(12)))
    assert [o.start for o in occ2] == [
        MIN_PER_DAY + _hm(8), 2 * MIN_PER_DAY + _hm(8), 3 * MIN_PER_DAY + _hm(8)]

    # EXTENSION: earliest slot
    e = fs.find_earliest_slot(["alice", "bob"], _hm(9), _hm(17), 60)
    assert (e.start, e.end) == (_hm(10), _hm(11))
    e3 = fs.find_earliest_slot(["alice", "bob"], _hm(9), _hm(17), 180)
    assert (e3.start, e3.end) == (_hm(14), _hm(17))
    assert fs.find_earliest_slot(["alice", "bob"], _hm(9), _hm(17), 240) is None


if __name__ == "__main__":
    tests()
    print("All tests passed.")
