"""
=============================================================================
Day 75 — Calendar / Meeting Scheduler (Machine Coding Round)
=============================================================================

Asked (in various forms) at: Google, Microsoft, Airbnb, Calendly.

This is a 90-minute "machine coding" round: you build a working, tested program
end-to-end. Marks go to a running demo, clean SRP-respecting classes, and being
able to bolt on the mid-round "live extension" without rewriting the engine. The
interview probe here is INTERVAL logic: conflict detection and gap-finding done
correctly with HALF-OPEN [start, end) intervals.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build a meeting scheduler (a Calendly / Google Calendar without the UI). Users
and meeting rooms hold bookings over time INTERVALS. Booking a meeting reserves
a room and a set of attendees for [start, end); it is REJECTED if it overlaps an
existing booking for the same room OR any attendee. You can cancel a booking,
list a day's agenda sorted, and — the centerpiece — find FREE SLOTS of a given
duration common to several attendees within a window. Recurring meetings (e.g.
weekly) expand into concrete occurrences over a query window.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Time is integer minutes since an epoch (an injected reference, never the wall
   clock). Intervals are HALF-OPEN [start, end): a meeting ending at t and one
   starting at t do NOT conflict (adjacent/touching is allowed).
2. book(room, attendees, start, end) reserves the room + attendees. Reject with
   a clear error if it conflicts with any existing booking on the room or any
   attendee. Return a booking id on success.
3. cancel(booking_id) frees the room/attendees.
4. agenda(entity, day_start, day_end) lists an entity's bookings in the window,
   sorted by start time.
5. free_slots(attendees, window_start, window_end, duration): merge all busy
   intervals of the given attendees, then return the gaps of at least `duration`
   within the window. Conflict detection and gap finding are SEPARATE, testable
   functions.
6. Recurring meetings: a RecurringMeeting (e.g. weekly) expands into concrete
   occurrences across a query window.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only. No external services.
- Deterministic and unattended: no input(), no real sleep, no wall-clock reads.
  Time is plain integer minutes so tests are exact and reproducible.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- Are intervals half-open or closed? (Half-open [start, end): touching is NOT a
  conflict. This is the single most common bug in this problem.)
- Does a booking need BOTH a free room AND all attendees free? (Yes — reject if
  the room OR any attendee is busy in the interval.)
- For free_slots, do we intersect availability across ALL listed attendees?
  (Yes — merge every attendee's busy time into one busy set; gaps are the common
  free time.)
- How far do recurring meetings expand? (Only within the query window; we do not
  materialize an infinite series.)
- Time zones? (Out of scope for core; offered as a live extension.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Persistence, notifications/invites, RSVP state, calendar sharing/ACLs.
- Networking, DST/leap-second correctness, true civil-time calendars.
- Overbooking policies, waitlists, priorities.
- Thread-safety (single-threaded model).

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Find the EARLIEST slot that fits everyone" — reuse free_slots and take the
  first gap. Shown in main() (find_earliest_slot).
- (Others they might throw:) time-zone handling by storing everything in UTC
  minutes and converting at the edges; buffer/travel time between meetings;
  a "suggest N alternative slots" ranker.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: Interval math, Booking store, RecurringMeeting, and the
  Scheduler facade each own one concern.
- Extensibility & OCP: new recurrence rules slot in via a Recurrence strategy;
  the scheduler is untouched.
- Correctness & edge cases: overlap rejected, adjacent allowed, multi-calendar
  gap finding, cancel frees time, recurring expansion, empty window.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Interval                 — half-open [start, end); overlaps() + merge helpers.
  Booking                  — id, room, attendees, interval.
  Recurrence (Strategy) /  — expands a base interval into occurrences within a
    Weekly / Daily            window. New cadence = new subclass (OCP).
  RecurringMeeting         — base booking template + a Recurrence.
  Scheduler                — facade: book/cancel/agenda/free_slots. Owns the
                             booking store and conflict checks.

Free interval helpers (pure functions, unit-testable in isolation):
  merge_intervals(list)               — coalesce overlapping/adjacent busy time.
  free_slots(busy, window, duration)  — complement of busy within window,
                                        filtered by minimum duration.

Patterns & why:
  Strategy   — Recurrence (Weekly/Daily) so new cadences don't touch Scheduler.
  Facade     — Scheduler is the single public surface.
  Value object — Interval / Booking are immutable data with behaviour on Interval.
  Pure functions — merge + gap finding kept side-effect-free and separately
                   testable (the crux of correctness here).

TIME BUDGET (90 min):
  10 read/clarify + design classes
  15 Interval (half-open overlap) + merge_intervals
  20 Scheduler book/cancel with room+attendee conflict checks
  20 free_slots gap finding across multiple calendars
  15 Recurrence strategy + RecurringMeeting expansion
  10 main() demo + asserts + earliest-slot live extension
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from itertools import count
from typing import Iterable, Optional

# One week / one day expressed in minutes (integer time base).
MIN_PER_DAY = 24 * 60
MIN_PER_WEEK = 7 * MIN_PER_DAY


# --- Interval (half-open value object) --------------------------------------

@dataclass(frozen=True)
class Interval:
    """Half-open [start, end) in integer minutes. start < end required."""
    start: int
    end: int

    def __post_init__(self):
        if self.start >= self.end:
            raise ValueError(f"empty/negative interval [{self.start}, {self.end})")

    def overlaps(self, other: "Interval") -> bool:
        # touching (self.end == other.start) is NOT an overlap — half-open.
        return self.start < other.end and other.start < self.end

    def duration(self) -> int:
        return self.end - self.start


# --- Pure interval helpers (separately testable) ----------------------------

def merge_intervals(intervals: Iterable[Interval]) -> list[Interval]:
    """Coalesce overlapping OR adjacent intervals into a minimal sorted list.

    Adjacent [a,b)+[b,c) merge into [a,c): for BUSY time that's correct, since
    there is no free gap between touching meetings.
    """
    ordered = sorted(intervals, key=lambda iv: iv.start)
    if not ordered:
        return []
    merged = [ordered[0]]
    for iv in ordered[1:]:
        last = merged[-1]
        if iv.start <= last.end:  # overlap or touch -> extend
            if iv.end > last.end:
                merged[-1] = Interval(last.start, iv.end)
        else:
            merged.append(iv)
    return merged


def free_slots(busy: Iterable[Interval], window: Interval,
               min_duration: int) -> list[Interval]:
    """Complement of `busy` within `window`, keeping gaps >= min_duration.

    Pure function: no scheduler state. This is the reusable core that both
    "show me free time" and the earliest-slot extension build on.
    """
    # clip busy to the window, then merge
    clipped: list[Interval] = []
    for iv in busy:
        s, e = max(iv.start, window.start), min(iv.end, window.end)
        if s < e:
            clipped.append(Interval(s, e))
    merged = merge_intervals(clipped)

    slots: list[Interval] = []
    cursor = window.start
    for iv in merged:
        if iv.start - cursor >= min_duration:
            slots.append(Interval(cursor, iv.start))
        cursor = max(cursor, iv.end)
    if window.end - cursor >= min_duration:
        slots.append(Interval(cursor, window.end))
    return slots


# --- Booking (value object) -------------------------------------------------

@dataclass(frozen=True)
class Booking:
    id: int
    room: str
    attendees: tuple[str, ...]
    interval: Interval


# --- Recurrence (Strategy) --------------------------------------------------

class Recurrence(ABC):
    """Expands a base interval into occurrences intersecting a query window.

    New cadence = new subclass; the Scheduler and RecurringMeeting are untouched
    (OCP). Occurrences are the base interval shifted by k * period.
    """

    @abstractmethod
    def period(self) -> int:
        """Spacing between occurrences, in minutes."""

    def occurrences(self, base: Interval, window: Interval) -> list[Interval]:
        step = self.period()
        out: list[Interval] = []
        # earliest k so that base shifted by k*step still ends after window.start
        k = 0
        # rewind k below the window, then walk forward
        if base.start > window.start:
            k = -((base.start - window.start) // step) - 1
        for k in count(k):
            shifted = Interval(base.start + k * step, base.end + k * step)
            if shifted.start >= window.end:
                break
            if shifted.end > window.start:  # intersects the window
                out.append(shifted)
        return out


class Daily(Recurrence):
    def period(self) -> int:
        return MIN_PER_DAY


class Weekly(Recurrence):
    def period(self) -> int:
        return MIN_PER_WEEK


@dataclass
class RecurringMeeting:
    """A template booking plus a cadence; materialized on demand over a window."""
    room: str
    attendees: tuple[str, ...]
    base: Interval
    recurrence: Recurrence

    def expand(self, window: Interval) -> list[Interval]:
        return self.recurrence.occurrences(self.base, window)


# --- Scheduler (facade) -----------------------------------------------------

class BookingConflict(Exception):
    """Raised when a requested booking overlaps existing room/attendee time."""


class Scheduler:
    """The single public surface: book / cancel / agenda / free_slots.

    Owns the booking store and enforces that a booking needs BOTH the room and
    every attendee free (half-open overlap) before it is accepted.
    """

    def __init__(self):
        self._bookings: dict[int, Booking] = {}
        self._ids = count(1)

    def book(self, room: str, attendees: Iterable[str],
             start: int, end: int) -> int:
        interval = Interval(start, end)
        attendees = tuple(attendees)
        conflict = self._first_conflict(room, attendees, interval)
        if conflict is not None:
            raise BookingConflict(
                f"conflicts with booking {conflict.id} on "
                f"[{conflict.interval.start}, {conflict.interval.end})")
        bid = next(self._ids)
        self._bookings[bid] = Booking(bid, room, attendees, interval)
        return bid

    def cancel(self, booking_id: int) -> bool:
        return self._bookings.pop(booking_id, None) is not None

    def agenda(self, entity: str, day_start: int, day_end: int) -> list[Booking]:
        """Bookings for a room OR attendee within [day_start, day_end), sorted."""
        window = Interval(day_start, day_end)
        hits = [b for b in self._bookings.values()
                if (b.room == entity or entity in b.attendees)
                and b.interval.overlaps(window)]
        return sorted(hits, key=lambda b: b.interval.start)

    def busy_intervals(self, attendees: Iterable[str],
                       window: Interval) -> list[Interval]:
        """Every busy interval for the given attendees, clipped to the window."""
        wanted = set(attendees)
        out: list[Interval] = []
        for b in self._bookings.values():
            if wanted & set(b.attendees) and b.interval.overlaps(window):
                out.append(b.interval)
        return out

    def free_slots(self, attendees: Iterable[str], window_start: int,
                   window_end: int, duration: int) -> list[Interval]:
        """Common free gaps of >= duration across all attendees in the window."""
        window = Interval(window_start, window_end)
        busy = self.busy_intervals(attendees, window)
        return free_slots(busy, window, duration)

    def find_earliest_slot(self, attendees: Iterable[str], window_start: int,
                           window_end: int, duration: int) -> Optional[Interval]:
        """LIVE EXTENSION: first slot that fits everyone, or None."""
        slots = self.free_slots(attendees, window_start, window_end, duration)
        if not slots:
            return None
        first = slots[0]
        return Interval(first.start, first.start + duration)

    def add_recurring(self, meeting: RecurringMeeting,
                      window: Interval) -> list[int]:
        """Book each occurrence of a recurring meeting inside the window."""
        ids: list[int] = []
        for occ in meeting.expand(window):
            ids.append(self.book(meeting.room, meeting.attendees,
                                  occ.start, occ.end))
        return ids

    # -- internals -----------------------------------------------------------

    def _first_conflict(self, room: str, attendees: tuple[str, ...],
                        interval: Interval) -> Optional[Booking]:
        wanted = set(attendees)
        for b in self._bookings.values():
            if not b.interval.overlaps(interval):
                continue
            if b.room == room or (wanted & set(b.attendees)):
                return b
        return None


# --- Demo -------------------------------------------------------------------

def _hm(hour: int, minute: int = 0) -> int:
    """Minutes-since-midnight helper for readable test times (day 0)."""
    return hour * 60 + minute


def main() -> None:
    sched = Scheduler()

    # ---- Half-open intervals: overlap vs. touching ----------------------
    a = Interval(_hm(9), _hm(10))
    b = Interval(_hm(10), _hm(11))     # starts exactly when a ends
    c = Interval(_hm(9, 30), _hm(10, 30))
    assert not a.overlaps(b)           # adjacent -> NOT a conflict
    assert a.overlaps(c) and c.overlaps(b)
    print("[ok] half-open overlap (adjacent allowed)")

    # ---- Booking: conflict rejected, adjacent accepted ------------------
    id1 = sched.book("RoomA", ["alice", "bob"], _hm(9), _hm(10))
    # same room, overlapping -> reject
    try:
        sched.book("RoomA", ["carol"], _hm(9, 30), _hm(10, 30))
        assert False, "expected room conflict"
    except BookingConflict:
        pass
    # same attendee (alice), overlapping, different room -> reject
    try:
        sched.book("RoomB", ["alice"], _hm(9, 30), _hm(10, 30))
        assert False, "expected attendee conflict"
    except BookingConflict:
        pass
    # adjacent booking (starts at 10:00) -> allowed
    id2 = sched.book("RoomA", ["alice"], _hm(10), _hm(11))
    assert id2 != id1
    print("[ok] conflict rejected, adjacent booking allowed")

    # ---- Agenda sorted -----------------------------------------------------
    sched.book("RoomA", ["alice"], _hm(14), _hm(15))
    agenda = sched.agenda("alice", _hm(0), _hm(24))
    starts = [bk.interval.start for bk in agenda]
    assert starts == sorted(starts)
    assert len(agenda) == 3  # 9-10, 10-11, 14-15
    print("[ok] agenda sorted by start")

    # ---- Cancel frees the time --------------------------------------------
    assert sched.cancel(id2) is True
    assert sched.cancel(id2) is False           # already gone
    # now 10-11 in RoomA is free again for alice
    id3 = sched.book("RoomA", ["alice"], _hm(10), _hm(11))
    assert id3 not in (id1, id2)
    sched.cancel(id3)
    print("[ok] cancel frees the slot")

    # ---- Free slots across MULTIPLE calendars -----------------------------
    fs = Scheduler()
    # alice busy 9-10 and 13-14; bob busy 11-12
    fs.book("R1", ["alice"], _hm(9), _hm(10))
    fs.book("R1", ["alice"], _hm(13), _hm(14))
    fs.book("R2", ["bob"], _hm(11), _hm(12))
    # common free gaps of >= 60 min in [9:00, 17:00) for {alice, bob}
    gaps = fs.free_slots(["alice", "bob"], _hm(9), _hm(17), 60)
    got = [(g.start, g.end) for g in gaps]
    # busy union: 9-10, 11-12, 13-14 -> free: 10-11, 12-13, 14-17
    assert got == [(_hm(10), _hm(11)), (_hm(12), _hm(13)), (_hm(14), _hm(17))], got
    # a 90-minute meeting only fits in the 14-17 block
    gaps90 = fs.free_slots(["alice", "bob"], _hm(9), _hm(17), 90)
    assert [(g.start, g.end) for g in gaps90] == [(_hm(14), _hm(17))]
    print("[ok] free-slot finder across multiple calendars")

    # ---- merge_intervals directly (adjacent busy coalesces) ---------------
    merged = merge_intervals([Interval(0, 10), Interval(10, 20), Interval(25, 30)])
    assert [(m.start, m.end) for m in merged] == [(0, 20), (25, 30)]
    print("[ok] merge_intervals coalesces overlapping + adjacent")

    # ---- Recurring meeting expansion --------------------------------------
    rec = Scheduler()
    weekly = RecurringMeeting(
        room="Standup",
        attendees=("team",),
        base=Interval(_hm(9), _hm(9, 30)),        # day 0, 9:00-9:30
        recurrence=Weekly(),
    )
    # expand over a 3-week window -> 3 occurrences
    window = Interval(0, 3 * MIN_PER_WEEK)
    occ = weekly.expand(window)
    assert len(occ) == 3
    assert [o.start for o in occ] == [_hm(9), _hm(9) + MIN_PER_WEEK,
                                      _hm(9) + 2 * MIN_PER_WEEK]
    ids = rec.add_recurring(weekly, window)
    assert len(ids) == 3
    # booking the 3 occurrences created 3 distinct reservations
    assert len(rec.agenda("team", 0, 3 * MIN_PER_WEEK)) == 3
    print("[ok] recurring weekly expansion + booking")

    # ---- Daily recurrence, partial window at the edges --------------------
    daily = RecurringMeeting("D", ("x",), Interval(_hm(8), _hm(8, 30)), Daily())
    # window starts mid-day-1, so day-0 occurrence is excluded
    w2 = Interval(MIN_PER_DAY + _hm(7), MIN_PER_DAY * 3 + _hm(12))
    occ2 = daily.expand(w2)
    assert [o.start for o in occ2] == [
        MIN_PER_DAY + _hm(8), 2 * MIN_PER_DAY + _hm(8), 3 * MIN_PER_DAY + _hm(8)]
    print("[ok] daily expansion respects window edges")

    # ---- LIVE EXTENSION: earliest slot that fits everyone -----------------
    earliest = fs.find_earliest_slot(["alice", "bob"], _hm(9), _hm(17), 60)
    assert earliest is not None
    assert (earliest.start, earliest.end) == (_hm(10), _hm(11))
    # a 3-hour meeting only fits starting at 14:00
    earliest3 = fs.find_earliest_slot(["alice", "bob"], _hm(9), _hm(17), 180)
    assert (earliest3.start, earliest3.end) == (_hm(14), _hm(17))
    # no room for a 4-hour meeting in this window
    assert fs.find_earliest_slot(["alice", "bob"], _hm(9), _hm(17), 240) is None
    print("[ok] earliest-slot optimizer (live extension)")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - HALF-OPEN [start, end) is the whole correctness story: overlap is
#   `a.start < b.end and b.start < a.end`, so meetings that merely touch
#   (a.end == b.start) do NOT conflict. Getting this boundary right (or wrong)
#   is what the interviewer is watching.
# - Keep the pure interval math (merge_intervals, free_slots) SEPARATE from the
#   stateful Scheduler. They are trivially unit-testable and are reused by both
#   free-slot finding and the earliest-slot extension.
# - Free time across several people = complement of the MERGED union of all
#   their busy intervals within the window. Merge first, then walk the cursor
#   from window.start, emitting gaps >= duration.
# - Merging ADJACENT busy intervals is correct (no free gap between touching
#   meetings), even though adjacent BOOKINGS are allowed — busy-union and
#   conflict-check answer different questions.
# - Recurrence is a Strategy: Weekly/Daily just supply a period; occurrences are
#   the base shifted by k*period, materialized only within the query window
#   (never an infinite series). New cadences need zero scheduler changes (OCP).
# - Time is integer minutes from an injected epoch — deterministic, no wall
#   clock, no sleep. Time zones/DST are a deliberate live extension, not core.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Interval scheduling — the interval overlap / conflict-
#   detection reasoning at the core —
#   https://en.wikipedia.org/wiki/Interval_scheduling
# - Wikipedia: Interval tree — the structure for fast 'what conflicts with
#   this range' queries —
#   https://en.wikipedia.org/wiki/Interval_tree
# =============================================================================
