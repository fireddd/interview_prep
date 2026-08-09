"""
Extension 1 (SDE-1): travel-buffer room policy and a no-back-to-back availability rule.

What it adds
------------
1. `TravelBufferedRoom` — a `RoomPolicy` that refuses a room when the room is occupied within a
   turnaround buffer either side of the requested slot, so cleaners/AV setup get their ten minutes
   and nobody walks into the tail of the previous meeting. Ranking otherwise defers to a wrapped
   policy (composition, not a new ranking rule).
2. `BufferedHours` — a `WorkingHours` subclass that shaves a fixed lead-in off each day's window,
   modelling "I don't take meetings in the first half hour after I sit down".

Client-contract delta
---------------------
None. Both classes drop into existing seams: `SchedulerService(room_policy=...)` already accepts any
`RoomPolicy`, and `register(owner, hours=...)` already accepts any `WorkingHours`. Every existing
call signature, exception type, and return type is unchanged; a caller that passes neither gets
exactly the old behaviour. The only observable difference for a caller who opts in is that
`NoRoomError` can now be raised for a slot that is technically free but too tightly packed.
"""

from __future__ import annotations

from datetime import date, datetime, time as clock_time, timedelta

from solution import (
    BestEquippedRoom,
    NoRoomError,
    Room,
    RoomPolicy,
    SchedulerService,
    SmallestSufficientRoom,
    TimeSlot,
    WorkingHours,
)


class TravelBufferedRoom(RoomPolicy):
    """Wrap another policy; additionally require `buffer` of quiet either side of the slot.

    The check reuses `Calendar.is_free` on a widened slot, so recurring room bookings are honoured
    for free — the widened probe expands through the same recurrence machinery.
    """

    def __init__(self, inner: RoomPolicy, buffer: timedelta = timedelta(minutes=10)) -> None:
        self._inner = inner
        self._buffer = buffer

    def rank(self, room: Room, attendees: int, needs: frozenset[str]) -> tuple | None:
        return self._inner.rank(room, attendees, needs)

    def choose(self, rooms, slot: TimeSlot, attendees: int, needs: frozenset[str]) -> Room:
        padded = TimeSlot(slot.start - self._buffer, slot.end + self._buffer)
        roomy = [room for room in rooms if room.calendar.is_free(padded)]
        if not roomy:
            raise NoRoomError(
                f"no room with {self._buffer} turnaround either side of {slot}"
            )
        return super().choose(roomy, slot, attendees, needs)


class BufferedHours(WorkingHours):
    """Working hours with a settling-in period at the start of each day."""

    def __init__(self, base: WorkingHours, lead_in: timedelta) -> None:
        super().__init__(base.start, base.end, base.weekdays)
        object.__setattr__(self, "_lead_in", lead_in)

    def windows(self, window: TimeSlot) -> list[TimeSlot]:
        trimmed = []
        for day in super().windows(window):
            start = max(day.start, datetime.combine(day.start.date(), self.start) + self._lead_in)
            if start < day.end:
                trimmed.append(TimeSlot(start, day.end))
        return trimmed


def main() -> None:
    monday = date(2026, 3, 2)

    def at(day: int, hour: int, minute: int) -> datetime:
        return datetime.combine(monday + timedelta(days=day), clock_time(hour, minute))

    # --- travel buffer ----------------------------------------------------
    rooms = [Room("Broom", 4, frozenset({"whiteboard"})), Room("Nook", 6, frozenset({"screen"}))]
    service = SchedulerService(
        rooms, room_policy=TravelBufferedRoom(SmallestSufficientRoom(), timedelta(minutes=15))
    )
    for who in ("ana", "bo"):
        service.register(who)

    first = service.hold("kickoff", "ana", ["bo"], TimeSlot(at(0, 10, 0), at(0, 11, 0)))
    assert first.room == "Broom", first.room

    # Back-to-back at 11:00 is legal for people (half-open) but violates the room turnaround,
    # so the policy falls through to the other room rather than reusing Broom.
    service.register("cy")
    service.register("dee")
    second = service.hold("retro", "cy", ["dee"], TimeSlot(at(0, 11, 0), at(0, 12, 0)))
    assert second.room == "Nook", second.room

    # With only one room left and both buffered out, the booking fails loudly.
    tight = SchedulerService(
        [Room("Broom", 4)], room_policy=TravelBufferedRoom(SmallestSufficientRoom(), timedelta(minutes=15))
    )
    for who in ("ana", "bo", "cy", "dee"):
        tight.register(who)
    tight.hold("kickoff", "ana", ["bo"], TimeSlot(at(0, 10, 0), at(0, 11, 0)))
    try:
        tight.hold("retro", "cy", ["dee"], TimeSlot(at(0, 11, 5), at(0, 12, 0)))
    except NoRoomError as exc:
        assert "turnaround" in str(exc), str(exc)
    else:  # pragma: no cover
        raise AssertionError("11:05 is inside the 15-minute turnaround after an 11:00 finish")

    # 11:20 clears the buffer and books the same room again.
    third = tight.hold("later", "cy", ["dee"], TimeSlot(at(0, 11, 20), at(0, 12, 20)))
    assert third.room == "Broom", third.room

    # --- buffered working hours -------------------------------------------
    hours = SchedulerService()
    hours.register("ana")
    hours.register("eve", BufferedHours(WorkingHours(clock_time(9, 0), clock_time(17, 0)),
                                        timedelta(minutes=45)))
    day = TimeSlot(at(0, 0, 0), at(0, 23, 59))
    plain = hours.find_slots(["ana"], timedelta(minutes=30), day, limit=1)
    buffered = hours.find_slots(["eve"], timedelta(minutes=30), day, limit=1)
    assert [str(s) for s in plain] == ["03-02 09:00-09:30"], [str(s) for s in plain]
    assert [str(s) for s in buffered] == ["03-02 09:45-10:15"], [str(s) for s in buffered]

    together = hours.find_slots(["ana", "eve"], timedelta(minutes=30), day, limit=1)
    assert [str(s) for s in together] == ["03-02 09:45-10:15"], [str(s) for s in together]

    # A policy wrapping BestEquippedRoom still ranks by kit, proving composition works.
    av = SchedulerService(
        [Room("Broom", 4, frozenset({"whiteboard"})),
         Room("Atrium", 12, frozenset({"whiteboard", "screen", "polycom"}))],
        room_policy=TravelBufferedRoom(BestEquippedRoom(), timedelta(minutes=5)),
    )
    for who in ("ana", "bo"):
        av.register(who)
    demo = av.hold("customer demo", "ana", ["bo"], TimeSlot(at(0, 14, 0), at(0, 15, 0)))
    assert demo.room == "Atrium", demo.room

    print("extension 1 ok")


if __name__ == "__main__":
    main()
