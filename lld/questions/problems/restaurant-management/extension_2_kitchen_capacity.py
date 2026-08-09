"""Extension 2 (Senior) — the kitchen is the second resource.

A table is only half of a cover. The other half is a burner, a pass and a plating station, and
the line saturates long before the dining room does: seven tables can be empty while the kitchen
is three tickets deep and physically cannot fire another entree in the next fifteen minutes.
So seating becomes a **two-resource commit** — a seating exists only if the floor *and* the
kitchen both accept it, and neither may be left half-taken if the other refuses.

What is modelled. `KitchenLine` is a bucketed load board: `covers_per_bucket` covers can be
fired per 15-minute ticket bucket, and a party loads every bucket its *fire window* touches —
the first half hour of the seating, when the orders actually land. Not the whole turn: a party
of four occupies a table for a hundred minutes but only occupies the line while it is ordering.
That asymmetry is the whole reason the kitchen cannot be folded into `TableSchedule`.

How atomicity is obtained — and why it needs no two-phase commit. `SeatingService` guards the
entire floor with one coarse `_floor_lock`, and it is an `RLock`. So `KitchenAwareSeating.hold`
takes that same lock, calls `super().hold` re-entrantly to take the floor, then asks the kitchen;
if the kitchen refuses it cancels the reservation and deletes it, all still under the lock. No
other thread can ever observe the intermediate state where the floor is taken and the kitchen is
not, so the compensating cancel is invisible and the pair commits as one. The rule the extension
encodes is: **the kitchen is protected by the floor lock, not by a lock of its own.** A second
lock would have introduced the ordering problem the original design was written to avoid.

`KitchenLine.admit` is itself all-or-nothing — it checks every bucket in the fire window before
mutating any of them — so a refusal leaves the load board byte-identical. The demo asserts that.

The bug this surfaces in the base class. `seat_next_walk_in` pops the head of the queue and
*then* calls `hold`. That was safe only while the pre-check it runs (`free_combo`) was the sole
reason `hold` could fail. Adding a second resource makes `hold` fail for a reason the pre-check
does not cover, and the head of the waitlist would be silently dropped on the floor. The override
extends the pre-check to the kitchen before anything is popped.

Client contract delta:
  * `hold` gains a new failure mode, `KitchenSaturatedError`, raised when the floor could seat
    the party but the line cannot cook for it. It is a sibling of `SlotUnavailableError`, not a
    replacement: callers that catch `RestaurantError` are unaffected, callers that catch
    `SlotUnavailableError` specifically must widen.
  * `quote_wait` still returns the earliest instant the party can be seated, but "seatable" now
    means floor-free *and* line-clear. Quotes get longer; they do not get wrong. Its search is
    bounded by `quote_horizon` (6h) because kitchen relief happens on bucket boundaries, which
    are an infinite set.
  * Every release path — `cancel`, hold expiry — returns both resources, because both funnel
    through `_free`.

    python3 problems/restaurant-management/extension_2_kitchen_capacity.py
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

from solution import (
    NoTableFitsError,
    Reservation,
    RestaurantError,
    SeatingService,
    SlotUnavailableError,
    build_floor,
)


class KitchenSaturatedError(RestaurantError):
    """The floor could seat them; the line cannot cook for them."""


class KitchenLine:
    """Bucketed cover-load board for the kitchen.

    Loads are keyed by bucket start. A ticket occupies every bucket its fire window touches,
    which is the only part of a seating the line actually feels.
    """

    def __init__(
        self,
        covers_per_bucket: int,
        bucket_minutes: int = 15,
        fire_window: timedelta = timedelta(minutes=30),
    ) -> None:
        self.covers_per_bucket = covers_per_bucket
        self.bucket_minutes = bucket_minutes
        self.fire_window = fire_window
        self._load: dict[datetime, int] = {}
        self._tickets: dict[str, tuple[datetime, int]] = {}

    # -- bucket arithmetic -------------------------------------------------

    def _floor_to_bucket(self, moment: datetime) -> datetime:
        minute = (moment.minute // self.bucket_minutes) * self.bucket_minutes
        return moment.replace(minute=minute, second=0, microsecond=0)

    def _buckets(self, start: datetime) -> list[datetime]:
        bucket, end = self._floor_to_bucket(start), start + self.fire_window
        out = []
        while bucket < end:
            out.append(bucket)
            bucket += timedelta(minutes=self.bucket_minutes)
        return out

    # -- queries -----------------------------------------------------------

    def load(self, moment: datetime) -> int:
        """Covers already committed in the bucket containing `moment`."""
        return self._load.get(self._floor_to_bucket(moment), 0)

    def headroom(self, start: datetime) -> int:
        """Largest party the line could accept firing at `start`. The binding bucket wins."""
        return min(
            (self.covers_per_bucket - self._load.get(b, 0) for b in self._buckets(start)),
            default=self.covers_per_bucket,
        )

    def relief_instants(self, after: datetime, horizon: timedelta) -> list[datetime]:
        """Bucket boundaries — the only instants at which headroom can improve."""
        bucket = self._floor_to_bucket(after) + timedelta(minutes=self.bucket_minutes)
        out = []
        while bucket <= after + horizon:
            out.append(bucket)
            bucket += timedelta(minutes=self.bucket_minutes)
        return out

    # -- mutation ----------------------------------------------------------

    def admit(self, owner: str, start: datetime, covers: int) -> bool:
        """All-or-nothing. Checks every bucket before touching any, so a refusal is a no-op."""
        buckets = self._buckets(start)
        if any(self._load.get(b, 0) + covers > self.covers_per_bucket for b in buckets):
            return False
        for bucket in buckets:
            self._load[bucket] = self._load.get(bucket, 0) + covers
        self._tickets[owner] = (start, covers)
        return True

    def release(self, owner: str) -> None:
        ticket = self._tickets.pop(owner, None)
        if ticket is None:
            return
        start, covers = ticket
        for bucket in self._buckets(start):
            self._load[bucket] = self._load.get(bucket, 0) - covers


class KitchenAwareSeating(SeatingService):
    """`SeatingService` where every seating must clear the floor and the line together."""

    quote_horizon = timedelta(hours=6)

    def __init__(self, floor, kitchen: KitchenLine, **kwargs) -> None:
        super().__init__(floor, **kwargs)
        self._kitchen = kitchen

    @property
    def kitchen(self) -> KitchenLine:
        return self._kitchen

    def hold(self, guest: str, party_size: int, start: datetime) -> Reservation:
        with self._floor_lock:
            res = super().hold(guest, party_size, start)
            if not self._kitchen.admit(res.reservation_id, res.seating.start, party_size):
                # Compensating rollback, invisible because we never dropped the lock.
                self.cancel(res.reservation_id)
                self._reservations.pop(res.reservation_id, None)
                raise KitchenSaturatedError(
                    f"line saturated at {start:%H:%M}: headroom "
                    f"{self._kitchen.headroom(start)} covers, party of {party_size}"
                )
            return res

    def _free(self, res: Reservation) -> None:
        """Single choke point for both resources: cancel and hold-expiry both land here."""
        super()._free(res)
        self._kitchen.release(res.reservation_id)

    def seat_next_walk_in(self, now: datetime) -> Reservation | None:
        """Pre-check the kitchen *before* the base pops the head of the queue."""
        with self._floor_lock:
            head = self._waitlist.peek()
            if head is not None and self._kitchen.headroom(now) < head.party_size:
                return None
            return super().seat_next_walk_in(now)

    def quote_wait(self, party_size: int, now: datetime) -> timedelta:
        duration = self._estimator.estimate(party_size) + self.CLEAN_DOWN
        with self._floor_lock:
            combos = self._floor.candidate_combos(party_size, self._ranker)
            if not combos:
                raise NoTableFitsError(f"party of {party_size} does not fit any legal combination")
            instants = {now}
            for combo in combos:
                for table in combo:
                    instants.update(self._floor.schedules[table.table_id].busy_until(now))
            instants.update(self._kitchen.relief_instants(now, self.quote_horizon))
            for instant in sorted(i for i in instants if i <= now + self.quote_horizon):
                if self._kitchen.headroom(instant) < party_size:
                    continue
                if self._floor.free_combo(party_size, instant, instant + duration, self._ranker):
                    return instant - now
        raise SlotUnavailableError(
            f"no combination and line clear for a party of {party_size} within {self.quote_horizon}"
        )


def free_tables(service: SeatingService, start: datetime, end: datetime) -> set[str]:
    """Snapshot of which tables are unbooked for a window — used to prove nothing was taken."""
    return {
        tid for tid, sched in service._floor.schedules.items() if sched.is_free(start, end)
    }


def main() -> None:
    at = lambda h, m: datetime(2026, 5, 8, h, m)  # noqa: E731 - terse demo helper
    fake_now = [0.0]
    clock: Callable[[], float] = lambda: fake_now[0]

    kitchen = KitchenLine(covers_per_bucket=6)
    svc = KitchenAwareSeating(build_floor(), kitchen=kitchen, hold_ttl=120.0, clock=clock)

    # Two parties at 19:00 fill the line: 4 + 2 = 6 covers in the 19:00 and 19:15 buckets.
    ana = svc.hold("ana", 4, at(19, 0))
    bo = svc.hold("bo", 2, at(19, 0))
    print(f"ana  party of 4 -> {'+'.join(ana.seating.tables)}  line 19:00 = {kitchen.load(at(19, 0))}")
    print(f"bo   party of 2 -> {'+'.join(bo.seating.tables)}  line 19:00 = {kitchen.load(at(19, 0))}")
    assert kitchen.load(at(19, 0)) == 6
    assert kitchen.load(at(19, 15)) == 6
    assert kitchen.load(at(19, 30)) == 0, "fire window is 30min, not the whole turn"
    assert kitchen.headroom(at(19, 0)) == 0

    # The floor still has plenty of room. The line does not.
    window = svc.window_for(2, at(19, 0))
    before = free_tables(svc, *window)
    assert len(before) >= 4, before
    print(f"\nfloor still free for 19:00-20:10: {sorted(before)}")

    try:
        svc.hold("cy", 2, at(19, 0))
    except KitchenSaturatedError as exc:
        print(f"cy   party of 2 refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("kitchen was at capacity")

    # THE TIER'S HARD PART: the refusal left neither resource half-taken.
    after = free_tables(svc, *window)
    assert after == before, (before, after)
    assert kitchen.load(at(19, 0)) == 6 and kitchen.load(at(19, 15)) == 6
    assert len(svc._reservations) == 2, "the failed hold left no reservation behind"
    print("rollback verified: same tables free, line unchanged, no orphan reservation")

    # The quote tells the truth about both resources: tables are free *now*, the line is not.
    assert svc.quote_wait(2, at(19, 0)) == timedelta(minutes=30)
    print(f"\nquote for a party of 2 at 19:00: {svc.quote_wait(2, at(19, 0))} (line clears 19:30)")

    # The waitlist head is not consumed by a kitchen refusal.
    cy = svc.join_waitlist("cy", 2, at(19, 0))
    assert cy.quoted_wait == timedelta(minutes=30)
    assert svc.seat_next_walk_in(at(19, 0)) is None
    assert svc.waitlist_depth() == 1, "the head must still be in the queue"
    print("seat_next_walk_in declined without dropping cy from the queue")

    # Cancelling gives back both resources.
    svc.cancel(ana.reservation_id)
    assert kitchen.load(at(19, 0)) == 2
    seated = svc.seat_next_walk_in(at(19, 0))
    assert seated is not None and seated.guest == "cy"
    assert kitchen.load(at(19, 0)) == 4
    assert svc.waitlist_depth() == 0
    print(f"\nana cancelled -> line 19:00 = 2; cy seated on {'+'.join(seated.seating.tables)}, line = 4")

    # ...and so does a hold that times out, because expiry funnels through the same `_free`.
    dee = svc.hold("dee", 2, at(21, 0))
    assert kitchen.load(at(21, 0)) == 2
    fake_now[0] += 200.0  # past the 120s hold TTL
    svc.hold("eli", 2, at(22, 0))  # any call that sweeps
    assert kitchen.load(at(21, 0)) == 0, "expired hold must return its kitchen covers"
    assert svc._reservations[dee.reservation_id].state.value == "expired"
    print("dee's hold expired -> line 21:00 = 0 (floor and kitchen released together)")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
