"""
Extension 2 (Senior): per-occurrence edits to a recurring series.

What it adds
------------
`SeriesManager`, a facade over `SchedulerService` that lets a single occurrence of a recurring
meeting be cancelled or moved without touching the rest of the series:

* `cancel_occurrence(series_id, day)` — that Tuesday does not happen; everyone's calendar opens up
  for that hour only, and the room is released for that day only.
* `move_occurrence(series_id, day, new_slot)` — that Tuesday happens on Wednesday instead. The
  occurrence is detached into its own one-off meeting with its own room, its own RSVPs and its own
  hold TTL, and the series is excepted on the original day.
* `occurrences(series_id, window)` — the *effective* schedule: base expansion, minus skips, plus
  detached overrides, in time order.
* `cancel_series(series_id)` — cancels the series and every detached override, so no orphan
  survives its parent.

Mechanism: a `SkippingRecurrence` decorator wraps whatever `RecurrenceRule` the series was booked
with and filters occurrences by date. Rules stay a strategy; nothing subclasses `WeeklyRecurrence`.

Client-contract delta
---------------------
Additive, with two new obligations for callers who opt in:

1. `SeriesManager(service, rooms)` must be given the same `Room` objects the service was given, so
   it can rewrite the room's copy of the series entry. Constructing it with a different room list is
   a caller error.
2. A moved occurrence is a *new* meeting with a *new* id and a fresh `TENTATIVE` state — accepting
   "every Tuesday at 2" is not accepting "this Wednesday at 10", so the RSVPs do not carry over. The
   series itself keeps its own state (a CONFIRMED series stays CONFIRMED after an occurrence moves).
3. Once a series is managed, callers must cancel it through `SeriesManager.cancel_series`, not
   `SchedulerService.cancel`, or detached overrides are left behind.

`SchedulerService`, `Calendar` and every existing signature are untouched.
"""

from __future__ import annotations

from datetime import date, datetime, time as clock_time, timedelta
from typing import Iterable, Iterator, Sequence

from solution import (
    Calendar,
    Entry,
    Meeting,
    MeetingState,
    OneOff,
    RecurrenceRule,
    Room,
    SchedulerService,
    SchedulingError,
    SlotConflictError,
    TimeSlot,
    WeeklyRecurrence,
)


class NoSuchOccurrenceError(SchedulingError):
    """The series does not actually meet on that day."""


class SkippingRecurrence(RecurrenceRule):
    """Decorator: any rule, minus a set of dates. Immutable — edits produce a new instance."""

    def __init__(self, inner: RecurrenceRule, skipped: Iterable[date] = ()) -> None:
        super().__init__(())
        self.inner = inner
        self.skipped = frozenset(skipped)

    def _candidates(self, base: TimeSlot, window: TimeSlot) -> Iterator[TimeSlot]:
        yield from self.inner.occurrences(base, window)

    def occurrences(self, base: TimeSlot, window: TimeSlot) -> list[TimeSlot]:
        return [
            slot
            for slot in self.inner.occurrences(base, window)
            if slot.start.date() not in self.skipped
        ]

    def skipping(self, day: date) -> SkippingRecurrence:
        return SkippingRecurrence(self.inner, self.skipped | {day})

    def unskipping(self, day: date) -> SkippingRecurrence:
        return SkippingRecurrence(self.inner, self.skipped - {day})


class SeriesManager:
    """Occurrence-level edits over a `SchedulerService`. Owns no calendar state of its own."""

    def __init__(self, service: SchedulerService, rooms: Iterable[Room] = ()) -> None:
        self._service = service
        self._rooms = {room.name: room for room in rooms}
        self._overrides: dict[str, dict[date, str]] = {}

    # -- reads -------------------------------------------------------------

    def occurrences(self, series_id: str, window: TimeSlot) -> list[TimeSlot]:
        series = self._meeting(series_id)
        if series.state in (MeetingState.CANCELLED, MeetingState.EXPIRED):
            return []
        slots = list(series.rule.occurrences(series.slot, window))
        for moved_id in self._overrides.get(series_id, {}).values():
            moved = self._meeting(moved_id)
            if moved.state is not MeetingState.CANCELLED:
                slots.extend(moved.rule.occurrences(moved.slot, window))
        return sorted(slots)

    def override_id(self, series_id: str, day: date) -> str | None:
        return self._overrides.get(series_id, {}).get(day)

    # -- writes ------------------------------------------------------------

    def cancel_occurrence(self, series_id: str, day: date) -> Meeting:
        series = self._meeting(series_id)
        self._require_occurrence(series, day)
        self._rewrite(series, self._as_skipping(series.rule).skipping(day))
        return series

    def move_occurrence(self, series_id: str, day: date, new_slot: TimeSlot) -> Meeting:
        """Detach one occurrence to a new time. Rolls the skip back if the new time is taken."""
        series = self._meeting(series_id)
        self._require_occurrence(series, day)
        original = self._as_skipping(series.rule)
        self._rewrite(series, original.skipping(day))
        try:
            moved = self._service.hold(
                f"{series.title} (moved from {day:%m-%d})",
                series.organizer,
                [who for who in series.attendees if who != series.organizer],
                new_slot,
                OneOff(),
            )
        except SchedulingError:
            self._rewrite(series, original)  # the occurrence goes back where it was
            raise
        self._overrides.setdefault(series_id, {})[day] = moved.meeting_id
        return moved

    def cancel_series(self, series_id: str) -> list[Meeting]:
        """Cancel the series and every occurrence that was moved out of it."""
        cancelled = [self._service.cancel(series_id)]
        for moved_id in self._overrides.pop(series_id, {}).values():
            moved = self._meeting(moved_id)
            if moved.state in (MeetingState.TENTATIVE, MeetingState.CONFIRMED):
                cancelled.append(self._service.cancel(moved_id))
        return cancelled

    # -- internals ---------------------------------------------------------

    def _meeting(self, meeting_id: str) -> Meeting:
        return self._service._meetings[meeting_id]  # noqa: SLF001 - registry has no public getter

    @staticmethod
    def _as_skipping(rule: RecurrenceRule) -> SkippingRecurrence:
        return rule if isinstance(rule, SkippingRecurrence) else SkippingRecurrence(rule)

    def _require_occurrence(self, series: Meeting, day: date) -> None:
        probe = TimeSlot(
            datetime.combine(day, clock_time(0, 0)),
            datetime.combine(day, clock_time(0, 0)) + timedelta(days=1),
        )
        if not series.rule.occurrences(series.slot, probe):
            raise NoSuchOccurrenceError(f"{series.meeting_id} does not meet on {day}")

    def _calendars(self, series: Meeting) -> Sequence[Calendar]:
        people = [self._service.calendar(owner) for owner in series.attendees]
        if series.room and series.room in self._rooms:
            people.append(self._rooms[series.room].calendar)
        return sorted(set(people), key=lambda cal: cal.owner)

    def _rewrite(self, series: Meeting, rule: RecurrenceRule) -> None:
        """Swap the rule on every copy of the series entry, under the usual sorted lock order."""
        calendars = self._calendars(series)
        for calendar in calendars:
            calendar.lock.acquire()
        try:
            entry = Entry(series.meeting_id, series.title, series.slot, rule)
            for calendar in calendars:
                calendar.add(entry)
            series.rule = rule
        finally:
            for calendar in reversed(calendars):
                calendar.lock.release()


def main() -> None:
    monday = date(2026, 3, 2)

    def at(day: int, hour: int, minute: int) -> datetime:
        return datetime.combine(monday + timedelta(days=day), clock_time(hour, minute))

    rooms = [Room("Broom", 3, frozenset({"whiteboard"})), Room("Nook", 8, frozenset({"screen"}))]
    service = SchedulerService(rooms, hold_ttl=1_000.0, clock=lambda: 0.0)
    for who in ("ana", "bo"):
        service.register(who)
    series_mgr = SeriesManager(service, rooms)

    # Six-week sprint review, Tuesdays 14:00.
    series = service.hold("sprint review", "ana", ["bo"], TimeSlot(at(1, 14, 0), at(1, 15, 0)),
                          WeeklyRecurrence(interval_weeks=1, count=6))
    service.rsvp(series.meeting_id, "bo", True)
    assert series.state is MeetingState.CONFIRMED
    assert series.room == "Broom", series.room

    quarter = TimeSlot(at(0, 0, 0), at(45, 0, 0))
    everything = [str(s) for s in series_mgr.occurrences(series.meeting_id, quarter)]
    assert everything == [
        "03-03 14:00-15:00", "03-10 14:00-15:00", "03-17 14:00-15:00",
        "03-24 14:00-15:00", "03-31 14:00-15:00", "04-07 14:00-15:00",
    ], everything

    # --- cancel one occurrence -------------------------------------------
    series_mgr.cancel_occurrence(series.meeting_id, date(2026, 3, 17))
    after_skip = [str(s) for s in series_mgr.occurrences(series.meeting_id, quarter)]
    assert after_skip == [
        "03-03 14:00-15:00", "03-10 14:00-15:00",
        "03-24 14:00-15:00", "03-31 14:00-15:00", "04-07 14:00-15:00",
    ], after_skip
    assert series.state is MeetingState.CONFIRMED, "editing an occurrence is not an RSVP event"

    # That hour is genuinely back on both calendars, and the room is free that day only.
    that_tuesday = TimeSlot(datetime(2026, 3, 17, 13, 0), datetime(2026, 3, 17, 16, 0))
    reopened = service.find_slots(["ana", "bo"], timedelta(hours=1), that_tuesday, limit=1)
    assert [str(s) for s in reopened] == ["03-17 13:00-14:00"], [str(s) for s in reopened]
    assert service.calendar("ana").is_free(TimeSlot(datetime(2026, 3, 17, 14, 0),
                                                    datetime(2026, 3, 17, 15, 0)))
    assert rooms[0].calendar.is_free(TimeSlot(datetime(2026, 3, 17, 14, 0),
                                              datetime(2026, 3, 17, 15, 0)))
    assert not rooms[0].calendar.is_free(TimeSlot(datetime(2026, 3, 24, 14, 0),
                                                  datetime(2026, 3, 24, 15, 0)))

    # --- move one occurrence ----------------------------------------------
    moved = series_mgr.move_occurrence(
        series.meeting_id, date(2026, 3, 24),
        TimeSlot(datetime(2026, 3, 25, 10, 0), datetime(2026, 3, 25, 11, 0)),
    )
    assert moved.meeting_id != series.meeting_id
    assert moved.state is MeetingState.TENTATIVE, "a new time needs new consent"
    assert moved.responses == {"ana": True}, moved.responses
    assert moved.room == "Broom", moved.room
    assert series.state is MeetingState.CONFIRMED

    effective = [str(s) for s in series_mgr.occurrences(series.meeting_id, quarter)]
    assert effective == [
        "03-03 14:00-15:00", "03-10 14:00-15:00", "03-25 10:00-11:00",
        "03-31 14:00-15:00", "04-07 14:00-15:00",
    ], effective
    assert series_mgr.override_id(series.meeting_id, date(2026, 3, 24)) == moved.meeting_id

    # The detached occurrence really occupies its new time for everyone.
    try:
        service.register("cy")
        service.hold("clash", "cy", ["bo"],
                     TimeSlot(datetime(2026, 3, 25, 10, 30), datetime(2026, 3, 25, 11, 30)))
    except SlotConflictError as exc:
        assert "bo" in str(exc), str(exc)
    else:  # pragma: no cover
        raise AssertionError("bo is at the moved sprint review")

    # --- a move onto an occupied slot rolls back --------------------------
    try:
        series_mgr.move_occurrence(
            series.meeting_id, date(2026, 3, 31),
            TimeSlot(datetime(2026, 4, 7, 14, 0), datetime(2026, 4, 7, 15, 0)),
        )
    except SlotConflictError:
        pass
    else:  # pragma: no cover
        raise AssertionError("April 7 is still an occurrence of this very series")
    restored = [str(s) for s in series_mgr.occurrences(series.meeting_id, quarter)]
    assert restored == effective, restored
    assert series_mgr.override_id(series.meeting_id, date(2026, 3, 31)) is None

    # Asking to edit a day the series does not meet is a domain error, not a silent no-op.
    try:
        series_mgr.cancel_occurrence(series.meeting_id, date(2026, 3, 18))
    except NoSuchOccurrenceError as exc:
        assert "2026-03-18" in str(exc), str(exc)
    else:  # pragma: no cover
        raise AssertionError("Wednesdays are not sprint review days")

    # --- cancelling the series takes the detached occurrence with it ------
    cancelled = series_mgr.cancel_series(series.meeting_id)
    assert [m.meeting_id for m in cancelled] == [series.meeting_id, moved.meeting_id]
    assert moved.state is MeetingState.CANCELLED
    assert series_mgr.occurrences(series.meeting_id, quarter) == []
    assert service.calendar("bo").is_free(TimeSlot(datetime(2026, 3, 25, 10, 0),
                                                   datetime(2026, 3, 25, 11, 0)))
    assert service.calendar("bo").is_free(TimeSlot(datetime(2026, 4, 7, 14, 0),
                                                   datetime(2026, 4, 7, 15, 0)))
    assert rooms[0].calendar.is_free(TimeSlot(datetime(2026, 3, 10, 14, 0),
                                              datetime(2026, 3, 10, 15, 0)))

    print("extension 2 ok")


if __name__ == "__main__":
    main()
