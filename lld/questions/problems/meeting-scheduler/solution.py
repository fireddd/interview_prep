"""
Meeting Scheduler — find a time that works for everyone, then hold it while they say yes.

Central abstraction: interval algebra. Each `Calendar` turns entries (including recurring ones) into
a merged busy list, subtracts it from working hours to get free slots, and `intersect_all` folds
those lists across attendees with a two-pointer merge. Recurrence is a strategy so weekly standups
and one-offs share the same expansion API.
Patterns: Strategy (`RecurrenceRule`, `RoomPolicy`), Value Object (`TimeSlot`), tentative-hold
state machine with an injectable clock.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime, time as clock_time, timedelta
from enum import Enum
from typing import Callable, Iterable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class SchedulingError(Exception):
    """Base class for deliberate failures in the scheduling domain."""


class NoCommonSlotError(SchedulingError):
    pass


class UnknownMeetingError(SchedulingError):
    pass


class UnknownOwnerError(SchedulingError):
    pass


class SlotConflictError(SchedulingError):
    pass


class NoRoomError(SchedulingError):
    pass


class InvalidTransitionError(SchedulingError):
    pass


class HoldExpiredError(SchedulingError):
    pass


# ---------------------------------------------------------------------------
# Interval algebra
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, order=True)
class TimeSlot:
    """Half-open [start, end). Back-to-back meetings do not conflict."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError("a slot must have positive duration")

    @property
    def duration(self) -> timedelta:
        return self.end - self.start

    def overlaps(self, other: TimeSlot) -> bool:
        return self.start < other.end and other.start < self.end

    def contains(self, other: TimeSlot) -> bool:
        return self.start <= other.start and other.end <= self.end

    def clip(self, window: TimeSlot) -> TimeSlot | None:
        start, end = max(self.start, window.start), min(self.end, window.end)
        return TimeSlot(start, end) if start < end else None

    def take(self, duration: timedelta) -> TimeSlot:
        return TimeSlot(self.start, self.start + duration)

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        same_day = self.start.date() == self.end.date()
        tail = f"{self.end:%H:%M}" if same_day else f"{self.end:%m-%d %H:%M}"
        return f"{self.start:%m-%d %H:%M}-{tail}"


def merge(slots: Iterable[TimeSlot]) -> list[TimeSlot]:
    """Union of possibly-overlapping intervals, in order. O(n log n)."""
    merged: list[TimeSlot] = []
    for slot in sorted(slots):
        if merged and slot.start <= merged[-1].end:
            if slot.end > merged[-1].end:
                merged[-1] = TimeSlot(merged[-1].start, slot.end)
        else:
            merged.append(slot)
    return merged


def subtract(base: Sequence[TimeSlot], busy: Sequence[TimeSlot]) -> list[TimeSlot]:
    """base minus busy, both assumed sorted and internally non-overlapping."""
    free: list[TimeSlot] = []
    for window in base:
        cursor = window.start
        for block in busy:
            if block.end <= cursor or block.start >= window.end:
                continue
            if block.start > cursor:
                free.append(TimeSlot(cursor, block.start))
            cursor = max(cursor, block.end)
            if cursor >= window.end:
                break
        if cursor < window.end:
            free.append(TimeSlot(cursor, window.end))
    return free


def intersect(left: Sequence[TimeSlot], right: Sequence[TimeSlot]) -> list[TimeSlot]:
    """Two-pointer intersection of two sorted, non-overlapping lists. O(n + m)."""
    result: list[TimeSlot] = []
    i = j = 0
    while i < len(left) and j < len(right):
        overlap = left[i].clip(right[j])
        if overlap is not None:
            result.append(overlap)
        if left[i].end <= right[j].end:
            i += 1
        else:
            j += 1
    return result


def intersect_all(lists: Sequence[Sequence[TimeSlot]]) -> list[TimeSlot]:
    if not lists:
        return []
    common = list(lists[0])
    for other in lists[1:]:
        common = intersect(common, other)
        if not common:
            break
    return common


# ---------------------------------------------------------------------------
# Extensibility seam 1: recurrence
# ---------------------------------------------------------------------------


class RecurrenceRule(ABC):
    """Expands a base slot into the occurrences that fall inside a window.

    Every calendar read goes through this, so a new pattern (monthly-by-weekday, every other
    Tuesday) is a new class and nothing else changes.
    """

    def __init__(self, exceptions: Iterable[date] = ()) -> None:
        self.exceptions = frozenset(exceptions)

    @abstractmethod
    def _candidates(self, base: TimeSlot, window: TimeSlot) -> Iterator[TimeSlot]: ...

    def occurrences(self, base: TimeSlot, window: TimeSlot) -> list[TimeSlot]:
        return [
            slot
            for slot in self._candidates(base, window)
            if slot.start.date() not in self.exceptions and slot.overlaps(window)
        ]


class OneOff(RecurrenceRule):
    def _candidates(self, base: TimeSlot, window: TimeSlot) -> Iterator[TimeSlot]:
        yield base


class DailyRecurrence(RecurrenceRule):
    """Every n days, optionally restricted to certain weekdays — the standup rule."""

    def __init__(self, interval_days: int = 1, weekdays: Iterable[int] | None = None,
                 until: date | None = None, exceptions: Iterable[date] = ()) -> None:
        super().__init__(exceptions)
        self._interval = interval_days
        self._weekdays = frozenset(weekdays) if weekdays is not None else None
        self._until = until

    def _candidates(self, base: TimeSlot, window: TimeSlot) -> Iterator[TimeSlot]:
        offset = max(0, (window.start.date() - base.start.date()).days)
        offset -= offset % self._interval
        cursor = base.start + timedelta(days=offset)
        horizon = window.end + base.duration
        while cursor < horizon:
            if self._until is not None and cursor.date() > self._until:
                return
            if self._weekdays is None or cursor.weekday() in self._weekdays:
                yield TimeSlot(cursor, cursor + base.duration)
            cursor += timedelta(days=self._interval)


class WeeklyRecurrence(RecurrenceRule):
    """Every n weeks on the base slot's weekday — the sprint review rule."""

    def __init__(self, interval_weeks: int = 1, count: int | None = None,
                 exceptions: Iterable[date] = ()) -> None:
        super().__init__(exceptions)
        self._interval = interval_weeks
        self._count = count

    def _candidates(self, base: TimeSlot, window: TimeSlot) -> Iterator[TimeSlot]:
        step = timedelta(weeks=self._interval)
        cursor, emitted = base.start, 0
        while cursor < window.end + base.duration:
            if self._count is not None and emitted >= self._count:
                return
            yield TimeSlot(cursor, cursor + base.duration)
            cursor += step
            emitted += 1


# ---------------------------------------------------------------------------
# Calendars
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WorkingHours:
    """When this person is bookable at all. Nothing outside these windows is offered."""

    start: clock_time = clock_time(9, 0)
    end: clock_time = clock_time(17, 0)
    weekdays: frozenset[int] = frozenset({0, 1, 2, 3, 4})

    def windows(self, window: TimeSlot) -> list[TimeSlot]:
        days, cursor = [], window.start.date()
        while cursor <= window.end.date():
            if cursor.weekday() in self.weekdays:
                slot = TimeSlot(datetime.combine(cursor, self.start), datetime.combine(cursor, self.end))
                clipped = slot.clip(window)
                if clipped is not None:
                    days.append(clipped)
            cursor += timedelta(days=1)
        return days


@dataclass(slots=True)
class Entry:
    """One calendar item: a base slot plus how it repeats."""

    entry_id: str
    title: str
    base: TimeSlot
    rule: RecurrenceRule

    def occurrences(self, window: TimeSlot) -> list[TimeSlot]:
        return self.rule.occurrences(self.base, window)


class Calendar:
    """One attendee's (or room's) entries, and the free/busy arithmetic over them."""

    def __init__(self, owner: str, hours: WorkingHours | None = None) -> None:
        self.owner = owner
        self.hours = hours or WorkingHours()
        self._entries: dict[str, Entry] = {}
        self.lock = threading.Lock()

    def add(self, entry: Entry) -> None:
        self._entries[entry.entry_id] = entry

    def remove(self, entry_id: str) -> None:
        self._entries.pop(entry_id, None)

    def busy(self, window: TimeSlot) -> list[TimeSlot]:
        return merge(
            occurrence
            for entry in self._entries.values()
            for occurrence in entry.occurrences(window)
        )

    def free(self, window: TimeSlot, min_duration: timedelta) -> list[TimeSlot]:
        gaps = subtract(self.hours.windows(window), self.busy(window))
        return [gap for gap in gaps if gap.duration >= min_duration]

    def is_free(self, slot: TimeSlot) -> bool:
        return not any(slot.overlaps(block) for block in self.busy(slot))


# ---------------------------------------------------------------------------
# Extensibility seam 2: room choice
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Room:
    name: str
    capacity: int
    equipment: frozenset[str] = field(default_factory=frozenset)
    calendar: Calendar = field(init=False)

    def __post_init__(self) -> None:
        self.calendar = Calendar(
            self.name, WorkingHours(clock_time(0, 0), clock_time(23, 59), frozenset(range(7)))
        )


class RoomPolicy(ABC):
    @abstractmethod
    def rank(self, room: Room, attendees: int, needs: frozenset[str]) -> tuple | None: ...

    def choose(self, rooms: Iterable[Room], slot: TimeSlot, attendees: int,
               needs: frozenset[str]) -> Room:
        best, best_key = None, None
        for room in rooms:
            if room.capacity < attendees or not needs <= room.equipment:
                continue
            if not room.calendar.is_free(slot):
                continue
            key = self.rank(room, attendees, needs)
            if key is not None and (best_key is None or key < best_key):
                best, best_key = room, key
        if best is None:
            raise NoRoomError(f"no free room for {attendees} people at {slot}")
        return best


class SmallestSufficientRoom(RoomPolicy):
    """Do not put two people in the twenty-seat boardroom."""

    def rank(self, room: Room, attendees: int, needs: frozenset[str]) -> tuple:
        return (room.capacity - attendees, room.name)


class BestEquippedRoom(RoomPolicy):
    """Prefer the room with the most kit, size second — for demos and interviews."""

    def rank(self, room: Room, attendees: int, needs: frozenset[str]) -> tuple:
        return (-len(room.equipment), room.capacity - attendees, room.name)


# ---------------------------------------------------------------------------
# Meetings
# ---------------------------------------------------------------------------


class MeetingState(Enum):
    TENTATIVE = "tentative"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass(slots=True)
class Meeting:
    meeting_id: str
    title: str
    organizer: str
    attendees: tuple[str, ...]
    slot: TimeSlot
    rule: RecurrenceRule
    room: str | None
    state: MeetingState
    expires_at: float
    responses: dict[str, bool] = field(default_factory=dict)

    def accepted(self) -> int:
        return sum(1 for said_yes in self.responses.values() if said_yes)


class SchedulerService:
    """Propose slots, hold them tentatively, confirm on RSVP.

    Locking: one lock per calendar. Booking touches every attendee's calendar plus the room's,
    so `_locked` acquires them sorted by owner name — a fixed order is what stops two meetings
    with overlapping invite lists from deadlocking each other.
    """

    def __init__(
        self,
        rooms: Iterable[Room] = (),
        room_policy: RoomPolicy | None = None,
        hold_ttl: float = 3_600.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._calendars: dict[str, Calendar] = {}
        self._rooms: dict[str, Room] = {room.name: room for room in rooms}
        self._room_policy = room_policy or SmallestSufficientRoom()
        self._hold_ttl = hold_ttl
        self._clock = clock
        self._meetings: dict[str, Meeting] = {}
        self._registry_lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- people ------------------------------------------------------------

    def register(self, owner: str, hours: WorkingHours | None = None) -> Calendar:
        with self._registry_lock:
            calendar = Calendar(owner, hours)
            self._calendars[owner] = calendar
            return calendar

    def calendar(self, owner: str) -> Calendar:
        try:
            return self._calendars[owner]
        except KeyError as exc:
            raise UnknownOwnerError(owner) from exc

    def block(self, owner: str, title: str, slot: TimeSlot,
              rule: RecurrenceRule | None = None) -> Entry:
        """Personal commitments: focus time, a recurring standup, someone's holiday."""
        entry = Entry(f"blk-{next(self._ids):03d}", title, slot, rule or OneOff())
        calendar = self._calendars[owner]
        with calendar.lock:
            calendar.add(entry)
        return entry

    # -- the search --------------------------------------------------------

    def find_slots(self, attendees: Sequence[str], duration: timedelta,
                   window: TimeSlot, limit: int = 3) -> list[TimeSlot]:
        """Intersect everyone's free time, then offer the earliest starts that fit."""
        self._sweep_expired()
        frees = []
        for owner in attendees:
            calendar = self._calendars[owner]
            with calendar.lock:
                frees.append(calendar.free(window, duration))
        common = [slot for slot in intersect_all(frees) if slot.duration >= duration]
        return [slot.take(duration) for slot in common[:limit]]

    # -- booking -----------------------------------------------------------

    def hold(self, title: str, organizer: str, attendees: Sequence[str], slot: TimeSlot,
             rule: RecurrenceRule | None = None, needs: Iterable[str] = ()) -> Meeting:
        rule = rule or OneOff()
        everyone = tuple(dict.fromkeys((organizer, *attendees)))
        calendars = [self._calendars[owner] for owner in everyone]
        meeting_id = f"mtg-{next(self._ids):03d}"
        with self._locked(calendars):
            busy = [
                cal.owner
                for cal in calendars
                for occurrence in rule.occurrences(slot, self._horizon(slot, rule))
                if not cal.is_free(occurrence)
            ]
            if busy:
                raise SlotConflictError(f"{', '.join(sorted(set(busy)))} busy during {slot}")
            room = None
            if self._rooms:
                room = self._room_policy.choose(
                    self._rooms.values(), slot, len(everyone), frozenset(needs)
                )
                with room.calendar.lock:
                    room.calendar.add(Entry(meeting_id, title, slot, rule))
            entry = Entry(meeting_id, title, slot, rule)
            for calendar in calendars:
                calendar.add(entry)
        meeting = Meeting(
            meeting_id=meeting_id,
            title=title,
            organizer=organizer,
            attendees=everyone,
            slot=slot,
            rule=rule,
            room=room.name if room else None,
            state=MeetingState.TENTATIVE,
            expires_at=self._clock() + self._hold_ttl,
            responses={organizer: True},
        )
        with self._registry_lock:
            self._meetings[meeting_id] = meeting
        return meeting

    def rsvp(self, meeting_id: str, attendee: str, accept: bool) -> Meeting:
        with self._registry_lock:
            meeting = self._require_meeting(meeting_id)
            if meeting.state is MeetingState.EXPIRED:
                raise HoldExpiredError(f"{meeting_id} lapsed before everyone replied")
            if meeting.state is not MeetingState.TENTATIVE:
                raise InvalidTransitionError(f"{meeting_id} is {meeting.state.value}")
            meeting.responses[attendee] = accept
            if meeting.accepted() == len(meeting.attendees):
                meeting.state = MeetingState.CONFIRMED
            return meeting

    def _require_meeting(self, meeting_id: str) -> Meeting:
        """Caller holds `_registry_lock`. A miss is a client error, not a dict miss."""
        try:
            return self._meetings[meeting_id]
        except KeyError as exc:
            raise UnknownMeetingError(meeting_id) from exc

    def cancel(self, meeting_id: str) -> Meeting:
        with self._registry_lock:
            meeting = self._require_meeting(meeting_id)
            if meeting.state not in (MeetingState.TENTATIVE, MeetingState.CONFIRMED):
                raise InvalidTransitionError(f"cannot cancel a {meeting.state.value} meeting")
            meeting.state = MeetingState.CANCELLED
        self._unbook(meeting)
        return meeting

    def schedule(self, title: str, organizer: str, attendees: Sequence[str],
                 duration: timedelta, window: TimeSlot, needs: Iterable[str] = ()) -> Meeting:
        """The one-call path: find the earliest slot everyone can make, and hold it."""
        everyone = [organizer, *attendees]
        options = self.find_slots(everyone, duration, window, limit=1)
        if not options:
            raise NoCommonSlotError(
                f"no {duration} slot for {len(everyone)} people inside {window}"
            )
        return self.hold(title, organizer, attendees, options[0], needs=needs)

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _horizon(slot: TimeSlot, rule: RecurrenceRule) -> TimeSlot:
        """How far ahead a recurring booking is validated. Checking to infinity is impossible;
        a quarter is what calendar products actually do."""
        return TimeSlot(slot.start, slot.start + timedelta(days=90))

    class _Locks:
        def __init__(self, calendars: Sequence[Calendar]) -> None:
            self._locks = [cal.lock for cal in sorted(set(calendars), key=lambda c: c.owner)]

        def __enter__(self) -> None:
            for lock in self._locks:
                lock.acquire()

        def __exit__(self, *exc: object) -> None:
            for lock in reversed(self._locks):
                lock.release()

    def _locked(self, calendars: Sequence[Calendar]) -> SchedulerService._Locks:
        return SchedulerService._Locks(calendars)

    def _unbook(self, meeting: Meeting) -> None:
        calendars = [self._calendars[owner] for owner in meeting.attendees]
        with self._locked(calendars):
            for calendar in calendars:
                calendar.remove(meeting.meeting_id)
        if meeting.room:
            room = self._rooms[meeting.room]
            with room.calendar.lock:
                room.calendar.remove(meeting.meeting_id)

    def _sweep_expired(self) -> list[Meeting]:
        now = self._clock()
        with self._registry_lock:
            stale = [
                mtg for mtg in self._meetings.values()
                if mtg.state is MeetingState.TENTATIVE and mtg.expires_at <= now
            ]
            for meeting in stale:
                meeting.state = MeetingState.EXPIRED
        for meeting in stale:
            self._unbook(meeting)
        return stale


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    fake_now = [0.0]
    rooms = [
        Room("Broom", 3, frozenset({"whiteboard"})),
        Room("Atrium", 12, frozenset({"whiteboard", "screen", "polycom"})),
        Room("Nook", 6, frozenset({"screen"})),
    ]
    service = SchedulerService(rooms, hold_ttl=1_000.0, clock=lambda: fake_now[0])
    for who in ("ana", "bo", "cy"):
        service.register(who)
    service.register("dee", WorkingHours(clock_time(13, 0), clock_time(21, 0)))

    monday = date(2026, 3, 2)
    at = lambda d, h, m: datetime.combine(monday + timedelta(days=d), clock_time(h, m))  # noqa: E731

    # A daily standup, and the usual personal clutter.
    service.block("ana", "standup", TimeSlot(at(0, 9, 30), at(0, 9, 45)),
                  DailyRecurrence(weekdays={0, 1, 2, 3, 4}, exceptions={monday + timedelta(days=2)}))
    service.block("bo", "standup", TimeSlot(at(0, 9, 30), at(0, 9, 45)),
                  DailyRecurrence(weekdays={0, 1, 2, 3, 4}))
    service.block("ana", "focus", TimeSlot(at(1, 10, 45), at(1, 12, 0)))
    service.block("bo", "1:1 with cy", TimeSlot(at(1, 13, 0), at(1, 14, 0)))
    service.block("cy", "sprint review", TimeSlot(at(1, 14, 0), at(1, 15, 0)),
                  WeeklyRecurrence(interval_weeks=1, count=4))

    tuesday = TimeSlot(at(1, 0, 0), at(1, 23, 59))
    print(f"ana busy on Tue: {[str(s) for s in service.calendar('ana').busy(tuesday)]}")
    print(f"cy  busy on Tue: {[str(s) for s in service.calendar('cy').busy(tuesday)]}")

    options = service.find_slots(["ana", "bo", "cy"], timedelta(minutes=60), tuesday, limit=3)
    print(f"60-min options for ana+bo+cy on Tue: {[str(s) for s in options]}")
    assert [str(s) for s in options] == ["03-03 09:45-10:45", "03-03 12:00-13:00", "03-03 15:00-16:00"]

    # 09:45 is offered because the standup ends then: half-open intervals, no artificial gap.
    meeting = service.hold("design review", "ana", ["bo", "cy"], options[1], needs={"whiteboard"})
    print(f"held {meeting.meeting_id} at {meeting.slot} in {meeting.room} "
          f"(smallest room that fits 3 with a whiteboard)")
    assert meeting.room == "Broom" and meeting.state is MeetingState.TENTATIVE

    try:
        service.hold("overlap", "cy", ["ana"], TimeSlot(at(1, 12, 30), at(1, 13, 30)))
    except SlotConflictError as exc:
        print(f"overlapping invite rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("the design review already owns 12:00-13:00")

    # Working hours are part of the intersection, not an afterthought.
    dee_options = service.find_slots(["ana", "dee"], timedelta(minutes=60), tuesday, limit=2)
    print(f"ana (09-17) + dee (13-21) can only meet: {[str(s) for s in dee_options]}")
    assert all(slot.start.hour >= 13 for slot in dee_options)

    try:
        service.schedule("impossible", "dee", ["ana"], timedelta(hours=5), tuesday)
    except NoCommonSlotError as exc:
        print(f"no five-hour overlap exists: {exc}")
    else:  # pragma: no cover
        raise AssertionError("their working hours only overlap for four hours")

    # RSVPs turn a tentative hold into a real meeting.
    service.rsvp(meeting.meeting_id, "bo", True)
    assert meeting.state is MeetingState.TENTATIVE
    service.rsvp(meeting.meeting_id, "cy", True)
    print(f"{meeting.meeting_id} confirmed once all {len(meeting.attendees)} accepted")
    assert meeting.state is MeetingState.CONFIRMED

    # Recurrence: the standup blocks every weekday except the exception date.
    week = TimeSlot(at(0, 0, 0), at(4, 23, 59))
    ana_standups = [str(s) for s in service.calendar("ana").busy(week) if s.duration == timedelta(minutes=15)]
    print(f"ana standups this week: {ana_standups}")
    assert len(ana_standups) == 4, "Wednesday is an exception date"
    wednesday = TimeSlot(at(2, 9, 30), at(2, 10, 30))
    free_wed = service.find_slots(["ana"], timedelta(minutes=60), wednesday, limit=1)
    print(f"the cancelled Wednesday standup opens 09:30: {[str(s) for s in free_wed]}")
    assert [str(s) for s in free_wed] == ["03-04 09:30-10:30"]

    # A recurring booking is validated against every occurrence in the horizon.
    weekly = service.hold("sprint planning", "bo", ["cy"], TimeSlot(at(3, 14, 0), at(3, 15, 0)),
                          WeeklyRecurrence(interval_weeks=1, count=6))
    service.rsvp(weekly.meeting_id, "cy", True)
    print(f"{weekly.meeting_id} recurs weekly in {weekly.room}, confirmed by both")
    try:
        service.hold("clash", "cy", ["bo"], TimeSlot(at(10, 14, 30), at(10, 15, 30)))
    except SlotConflictError as exc:
        print(f"a clash a week later still counts: {exc}")
    else:  # pragma: no cover
        raise AssertionError("the recurring sprint planning occupies that hour next week too")

    # Different policy, different room for the same request.
    av = SchedulerService(rooms, room_policy=BestEquippedRoom(), clock=lambda: fake_now[0])
    for who in ("ana", "bo", "cy"):
        av.register(who)
    demo_meeting = av.hold("customer demo", "ana", ["bo"], TimeSlot(at(4, 10, 0), at(4, 11, 0)))
    print(f"BestEquippedRoom picks {demo_meeting.room} where SmallestSufficientRoom picked Broom")
    assert demo_meeting.room == "Atrium"

    # Nobody replied: the tentative hold lapses and the slot returns to everyone's calendar.
    lapsing = service.hold("maybe", "cy", ["ana"], TimeSlot(at(1, 16, 0), at(1, 17, 0)))
    fake_now[0] += 1_001.0
    expired = service._sweep_expired()
    print(f"TTL sweep expired {[m.meeting_id for m in expired]}; ana's Tue 16:00 is free again")
    assert expired == [lapsing]
    assert service.calendar("ana").is_free(TimeSlot(at(1, 16, 0), at(1, 17, 0)))
    assert meeting.state is MeetingState.CONFIRMED, "confirmed meetings survive the sweep"

    service.cancel(meeting.meeting_id)
    print(f"cancelling {meeting.meeting_id} frees {meeting.room} and three calendars")
    assert service.calendar("bo").is_free(meeting.slot)
    try:
        service.cancel(meeting.meeting_id)
    except InvalidTransitionError as exc:
        print(f"double cancel rejected: {exc}")
    print("all invariants held")


if __name__ == "__main__":
    demo()
