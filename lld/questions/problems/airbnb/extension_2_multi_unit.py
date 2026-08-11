"""Extension 2 (Senior) — Listings that own several identical units.

An aparthotel host lists "Studio, Baixa" once and owns five of them. Availability stops being a
boolean over an interval and becomes a *count* over an interval: the stay is bookable while fewer
than `units` reservations overlap **every night of it**.

`Listing.calendar` is a constructor field and `BookingService` only ever calls four methods on it,
so this is a drop-in replacement rather than a change to the service — but it is not an SDE-1
extension, because getting it right means noticing three things:

1. "How many reservations overlap this window" is the wrong number. Two back-to-back stays both
   overlap a ten-night request and consume one unit, not two. The right number is the **peak**
   concurrent overlap, which is a sweep over clipped interval endpoints.
2. The check and the insert have to stay in one critical section. They do, because `hold` already
   calls `is_free`/`reserve` under `listing.lock` — the concurrency test below is what proves that
   the seam, not this class, is what closes the race.
3. Release must give back the unit belonging to *this* booking, not "a" unit, or the expiry sweep
   silently returns capacity that was never taken.

Client contract delta: `search`, `hold`, `confirm`, `cancel` are unchanged, and so is the
guarantee that a held range is exclusively yours — it now means one *unit* of the listing rather
than the listing. `host_calendar` changes shape in a way callers can see: a multi-unit listing can
report several blocked ranges covering the same night, one per sold unit. That is a display
consequence of counting, and it is the reason `blocked_ranges` is documented as a snapshot rather
than as "the nights this listing is unavailable".

    python3 problems/airbnb/extension_2_multi_unit.py
"""
from __future__ import annotations

import threading
from datetime import date
from typing import Sequence

from solution import (
    BookingService,
    DateRange,
    DatesUnavailableError,
    InCity,
    Listing,
)


class MultiUnitCalendar:
    """Occupancy for a listing that owns `units` interchangeable units.

    Same four-method surface as `AvailabilityCalendar`, so `BookingService` cannot tell the
    difference. The single-unit case degenerates to exactly the old behaviour: peak overlap of
    zero is the only value below one.

    Complexity: `is_free` is O(k log k) in the reservations that overlap the window, against
    O(log n) for the single-unit bisect version. That is the price of counting, and it is fine
    while k is "reservations touching these dates"; a property with hundreds of units wants a
    per-night difference array or a segment tree over nights instead.
    """

    __slots__ = ("units", "_held")

    def __init__(self, units: int = 1) -> None:
        if units < 1:
            raise ValueError("a listing owns at least one unit")
        self.units = units
        self._held: list[tuple[DateRange, str]] = []

    def __len__(self) -> int:
        return len(self._held)

    def peak_overlap(self, window: DateRange) -> int:
        """Maximum units in use on any single night of `window`.

        A sweep over clipped endpoints, not a count of overlapping reservations: two stays that
        merely touch this window at different ends never occupy a unit at the same time.
        """
        events: list[tuple[date, int]] = []
        for booked, _owner in self._held:
            if not booked.overlaps(window):
                continue
            events.append((max(booked.start, window.start), +1))
            events.append((min(booked.end, window.end), -1))
        events.sort()  # (-1) sorts before (+1) on the same date: half-open turnover is free
        peak = running = 0
        for _when, delta in events:
            running += delta
            peak = max(peak, running)
        return peak

    def units_free(self, window: DateRange) -> int:
        return self.units - self.peak_overlap(window)

    def is_free(self, window: DateRange) -> bool:
        return self.peak_overlap(window) < self.units

    def reserve(self, window: DateRange, owner: str) -> None:
        if not self.is_free(window):
            raise DatesUnavailableError(
                f"{window} needs a unit but all {self.units} are taken on some night"
            )
        self._held.append((window, owner))

    def release(self, owner: str) -> None:
        for idx, (_booked, holder) in enumerate(self._held):
            if holder == owner:
                del self._held[idx]
                return

    def blocked_ranges(self) -> Sequence[DateRange]:
        return tuple(sorted(booked for booked, _owner in self._held))


def studio_block(listing_id: str, units: int, nightly: int = 10_000) -> Listing:
    return Listing(
        listing_id,
        "host-ana",
        "Lisbon",
        sleeps=2,
        base_nightly_cents=nightly,
        min_nights=1,
        calendar=MultiUnitCalendar(units),
    )


def main() -> None:
    now = [1_000.0]
    service = BookingService(clock=lambda: now[0], hold_ttl=600.0)
    block = service.publish(studio_block("L1", units=3))
    calendar: MultiUnitCalendar = block.calendar  # type: ignore[assignment]

    stay = DateRange(date(2026, 6, 12), date(2026, 6, 16))
    assert calendar.units_free(stay) == 3
    ids = [service.hold("L1", f"guest-{n}", stay).booking_id for n in ("ana", "bo", "cy")]
    print(f"three guests hold the same week on one listing: {ids}")
    assert calendar.units_free(stay) == 0

    # The fourth is refused, and the listing drops out of search — for that window only.
    try:
        service.hold("L1", "guest-di", stay)
    except DatesUnavailableError as exc:
        print(f"fourth guest refused: {exc}")
    else:  # pragma: no cover - the assert is the guard
        raise AssertionError("a 3-unit listing sells three units, not four")
    assert service.search(stay, InCity("Lisbon")) == []
    assert [item.listing_id for item in service.search(DateRange(date(2026, 6, 16), date(2026, 6, 18)), InCity("Lisbon"))] == ["L1"]
    print("sold out 06-12..16, still searchable for 06-16..18")

    # Counting reservations instead of sweeping them is the bug this replaces.
    pair = service.publish(studio_block("L2", units=2))
    pair_cal: MultiUnitCalendar = pair.calendar  # type: ignore[assignment]
    early = service.hold("L2", "guest-ed", DateRange(date(2026, 7, 1), date(2026, 7, 5)))
    late = service.hold("L2", "guest-fi", DateRange(date(2026, 7, 5), date(2026, 7, 10)))
    long_stay = DateRange(date(2026, 7, 1), date(2026, 7, 10))
    assert len(pair_cal) == 2 and pair_cal.peak_overlap(long_stay) == 1
    print(f"two back-to-back stays overlap {long_stay}: 2 reservations, peak occupancy 1")
    spanning = service.hold("L2", "guest-gu", long_stay)
    print(f"{spanning.booking_id} takes the second unit across both of them")
    assert pair_cal.peak_overlap(long_stay) == 2
    try:
        service.hold("L2", "guest-hu", long_stay)
    except DatesUnavailableError:
        print("a second spanning stay is refused: 07-01..05 would need three units")
    else:  # pragma: no cover
        raise AssertionError("peak overlap on the first four nights is already 2")
    assert early.booking_id and late.booking_id  # both still live

    # Release returns this booking's unit, not just any unit.
    service.cancel(spanning.booking_id)
    assert pair_cal.peak_overlap(long_stay) == 1 and len(pair_cal) == 2
    assert pair_cal.blocked_ranges() == (early.window, late.window)
    print("cancelling the spanning stay leaves exactly the two original ranges")

    # The hard part: the check and the insert are one critical section under listing.lock.
    race = service.publish(studio_block("L3", units=3))
    race_cal: MultiUnitCalendar = race.calendar  # type: ignore[assignment]
    contested = DateRange(date(2026, 8, 1), date(2026, 8, 4))
    barrier = threading.Barrier(6)
    won: list[str] = []
    lost: list[str] = []
    won_lock = threading.Lock()

    def contend(name: str) -> None:
        barrier.wait()
        try:
            booking = service.hold("L3", name, contested)
        except DatesUnavailableError:
            with won_lock:
                lost.append(name)
        else:
            with won_lock:
                won.append(booking.booking_id)

    threads = [threading.Thread(target=contend, args=(f"racer-{i}",)) for i in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(f"6 concurrent holds on a 3-unit listing: {len(won)} won, {len(lost)} refused")
    assert len(won) == 3 and len(lost) == 3, (won, lost)
    assert len(race_cal) == 3 and race_cal.units_free(contested) == 0
    assert race_cal.peak_overlap(contested) == 3, "never oversold, not even by one"

    # Expiry hands a unit back, and the next guest gets it.
    now[0] += 601.0
    expired = service._sweep_expired()
    assert {bk.booking_id for bk in expired} >= set(won), "every contested hold aged out"
    assert race_cal.units_free(contested) == 3
    reclaimed = service.hold("L3", "guest-late", contested)
    print(f"after the TTL sweep, {reclaimed.booking_id} takes a reclaimed unit")
    assert race_cal.units_free(contested) == 2

    # host_calendar now reports one range per sold unit — the visible shape change.
    host_view = service.host_calendar("host-ana")
    print(f"host view of L3: {[str(r) for r in host_view['L3']]}")
    assert len(host_view["L3"]) == 1 and host_view["L3"][0] == contested

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
