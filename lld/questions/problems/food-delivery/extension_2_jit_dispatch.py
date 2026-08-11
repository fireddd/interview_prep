"""Extension 2 (Senior) — Just-in-time dispatch with a pending pool.

`assign_courier` may legally be called any time from PLACED through READY, and the README is proud
of that: late assignment is correct marketplace behaviour, not a bug. But nothing in the system
ever *uses* the freedom. Today every caller assigns at confirm, which means a courier is consumed
at minute zero for a biryani that will not exist until minute twenty-five, and stands in the
kitchen while a five-minute dosa order three streets away goes unserved.

So: hold orders in a pending pool and release each one at the moment the courier actually has to
leave — `ready_at - travel_margin` — bundling whatever else falls due at that instant so the
batching assigner can see them together.

That single sentence hides four things that have to be right:
  - the release deadline must never slip past the moment the courier must leave, or the food sits
    under a heat lamp and the whole exercise made the customer worse off;
  - an order cancelled while pending must consume nothing and must not be assignable afterwards;
  - an order that falls due when there is no supply must be retried, not dropped — a pending pool
    is exactly the kind of structure that silently swallows work;
  - and the hold itself is a bet on future supply, so it needs a cap. Past `max_hold_minutes` we
    stop gambling, dispatch anyway, and eat the idle courier.

Composition, not modification: this is a scheduler *in front of* `DeliveryService`, and it calls
the same public `assign_courier`. Capacity atomicity is still the service's problem and is still
solved by the service's lock — the pool never touches a `Courier`.

Client contract delta:
  - None for the service. Every guarantee `assign_courier` makes is unchanged, and callers who
    keep calling it directly are unaffected.
  - New surface, with its own promises: `submit(order)` returns the release deadline and
    guarantees the order is assigned no later than it (supply permitting) and never before, and
    that a withdrawn or cancelled order is never assigned. `tick()` is the only thing that
    assigns, so the caller decides the scheduler's granularity.
  - New failure mode made explicit rather than hidden: after `max_retries` a due order with no
    supply lands in `unassigned` in its original state, still legal to hand-assign. It is not
    silently kept in the pool forever.

    python3 problems/food-delivery/extension_2_jit_dispatch.py
"""
from __future__ import annotations

from dataclasses import dataclass

from solution import (
    BatchingAssigner,
    Courier,
    DeliveryService,
    DistanceBasedEta,
    Location,
    MenuItem,
    NearestIdleAssigner,
    NoCourierAvailableError,
    Order,
    OrderState,
    Restaurant,
)


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance_minutes(self, minutes: float) -> None:
        self._t += minutes * 60.0


@dataclass(slots=True)
class PendingRelease:
    order: Order
    submitted_at: float
    release_at: float
    attempts: int = 0

    @property
    def held_minutes(self) -> float:
        return round((self.release_at - self.submitted_at) / 60.0, 1)


class JustInTimeDispatcher:
    """Holds confirmed orders until the courier has to leave, then flushes them in one batch."""

    def __init__(
        self,
        service: DeliveryService,
        clock: FakeClock,
        travel_margin_minutes: float = 5.0,
        max_hold_minutes: float = 30.0,
        retry_minutes: float = 2.0,
        max_retries: int = 3,
    ) -> None:
        self._service = service
        self._clock = clock
        self.travel_margin_minutes = travel_margin_minutes
        self.max_hold_minutes = max_hold_minutes
        self.retry_minutes = retry_minutes
        self.max_retries = max_retries
        self._pending: dict[str, PendingRelease] = {}
        self.unassigned: list[str] = []
        self.assignments: list[tuple[float, str, str]] = []  # (minute, order_id, courier_id)

    # -- public surface -----------------------------------------------------

    def submit(self, order: Order) -> float:
        """Queue the order and return the deadline (absolute seconds) it will be released by.

        Prep time is read *now*, so the deadline already reflects live kitchen queue depth — the
        same fact the ETA is built on, reused rather than re-derived.
        """
        now = self._clock.now()
        ready_at = now + order.restaurant.prep_minutes(order.lines) * 60.0
        must_leave_by = ready_at - self.travel_margin_minutes * 60.0
        release_at = min(max(must_leave_by, now), now + self.max_hold_minutes * 60.0)
        self._pending[order.order_id] = PendingRelease(order, now, release_at)
        return release_at

    def withdraw(self, order_id: str) -> bool:
        return self._pending.pop(order_id, None) is not None

    @property
    def pending_ids(self) -> list[str]:
        return sorted(self._pending)

    def held_minutes(self, order_id: str) -> float:
        return self._pending[order_id].held_minutes

    def tick(self) -> list[str]:
        """Flush everything due. Returns the order ids assigned on this tick."""
        now = self._clock.now()
        due = [p for p in self._pending.values() if p.release_at <= now]
        # Flush co-located pickups next to each other: the batching assigner is greedy and only
        # sees one order at a time, so the *order* of the flush is what makes batching possible.
        # This is a heuristic standing in for a real routing solve, and it is worth saying so.
        due.sort(key=lambda p: (p.release_at, p.order.restaurant.location.lat,
                                p.order.restaurant.location.lng))
        assigned: list[str] = []
        for pending in due:
            order = pending.order
            del self._pending[order.order_id]
            if order.state in {OrderState.CANCELLED, OrderState.DELIVERED} or order.courier:
                continue  # withdrawn under us; consumes nothing, exactly as promised
            try:
                courier = self._service.assign_courier(order)
            except NoCourierAvailableError:
                pending.attempts += 1
                if pending.attempts >= self.max_retries:
                    self.unassigned.append(order.order_id)
                    continue
                pending.release_at = now + self.retry_minutes * 60.0
                self._pending[order.order_id] = pending
                continue
            assigned.append(order.order_id)
            self.assignments.append((round(now / 60.0, 1), order.order_id, courier.courier_id))
        return assigned


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

HOME = Location(12.9600, 77.5900)


def build_world(clock: FakeClock, assigner_kind: str = "nearest"):
    biryani = Restaurant("r1", "Biryani House", Location(12.9716, 77.5946))
    biryani.add_item(MenuItem("slow", "Dum Biryani", 320.0, prep_minutes=25))
    dosa = Restaurant("r2", "Corner Dosa", Location(12.9726, 77.5952))
    dosa.add_item(MenuItem("fast", "Masala Dosa", 120.0, prep_minutes=5))
    dosa.add_item(MenuItem("platter", "Family Platter", 400.0, prep_minutes=25))

    service = DeliveryService(NearestIdleAssigner(), DistanceBasedEta(), clock.now)
    if assigner_kind == "batching":
        service.set_assigner(BatchingAssigner(service.orders, max_detour_km=2.0))
    return service, biryani, dosa


def place(service: DeliveryService, restaurant: Restaurant, item: str, to: Location) -> Order:
    order = service.place_order("cust", restaurant, [(item, 1)], to)
    service.confirm(order)
    return order


def run_to_delivery(service: DeliveryService, order: Order, clock: FakeClock,
                    cook_minutes: float) -> None:
    service.start_preparing(order)
    clock.advance_minutes(cook_minutes)
    service.mark_ready(order)
    service.pick_up(order)
    service.deliver(order)


def main() -> None:
    # --- 1. the deadline arithmetic, including both clamps ---------------------------
    clock = FakeClock()
    service, biryani, dosa = build_world(clock)
    jit = JustInTimeDispatcher(service, clock, travel_margin_minutes=5.0, max_hold_minutes=30.0)
    service.register_courier(Courier("c1", "Ravi", Location(12.9700, 77.5930)))

    slow_order = place(service, biryani, "slow", HOME)
    fast_order = place(service, dosa, "fast", HOME)
    slow_release = jit.submit(slow_order)
    fast_release = jit.submit(fast_order)
    assert slow_release == 20.0 * 60, slow_release  # 25 min prep - 5 min margin
    assert fast_release == clock.now(), fast_release  # 5 - 5 = 0, so: right now
    print(f"25-min biryani held {jit.held_minutes(slow_order.order_id)} min; "
          f"5-min dosa released immediately")

    biryani.kitchen_load = 30  # a queue so deep the prep estimate is an hour out
    huge = place(service, biryani, "slow", HOME)
    assert biryani.prep_minutes(huge.lines) == 79.0
    assert jit.submit(huge) == clock.now() + 30.0 * 60, "max_hold caps the bet on future supply"
    jit.withdraw(huge.order_id)
    biryani.kitchen_load = 0
    print(f"79-min prep would imply a 74-min hold; capped at {jit.max_hold_minutes:.0f} min")

    # --- 2. the payoff: one courier serves both orders instead of one ------------------
    # Baseline: assign at confirm, one order per courier. The biryani takes the only courier at
    # minute zero and the dosa two minutes later has nobody.
    base_clock = FakeClock()
    base_service, base_biryani, base_dosa = build_world(base_clock)
    base_service.register_courier(Courier("c1", "Ravi", Location(12.9700, 77.5930)))
    a = place(base_service, base_biryani, "slow", HOME)
    base_service.assign_courier(a)
    base_clock.advance_minutes(2.0)
    b = place(base_service, base_dosa, "fast", HOME)
    try:
        base_service.assign_courier(b)
    except NoCourierAvailableError as exc:
        print(f"baseline rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("the eager baseline must run out of couriers")
    assert b.courier is None

    # JIT: the biryani waits, the dosa goes out and comes back, and the biryani is still on time.
    clock = FakeClock()
    service, biryani, dosa = build_world(clock)
    jit = JustInTimeDispatcher(service, clock, travel_margin_minutes=5.0)
    service.register_courier(Courier("c1", "Ravi", Location(12.9700, 77.5930)))

    big = place(service, biryani, "slow", HOME)
    big_deadline = jit.submit(big)
    assert jit.tick() == [], "nothing is due at minute zero"
    assert big.courier is None, "the courier is still free for someone else"

    clock.advance_minutes(2.0)
    quick = place(service, dosa, "fast", HOME)
    jit.submit(quick)
    assert jit.tick() == [quick.order_id]
    run_to_delivery(service, quick, clock, cook_minutes=5.0)
    assert quick.state is OrderState.DELIVERED

    clock.advance_minutes(20.0 - (clock.now() / 60.0))
    assert jit.tick() == [big.order_id]
    assert big.courier is not None and big.courier.courier_id == "c1"
    assert clock.now() == big_deadline, (clock.now(), big_deadline)
    assert len(jit.assignments) == 2 and {c for _, _, c in jit.assignments} == {"c1"}
    print(f"JIT: one courier, both orders — dosa at minute "
          f"{jit.assignments[0][0]:.0f}, biryani at minute {jit.assignments[1][0]:.0f} "
          f"(exactly its {jit.travel_margin_minutes:.0f}-min-before-ready deadline)")

    # --- 3. cancelled while pending: consumes nothing ---------------------------------
    clock = FakeClock()
    service, biryani, dosa = build_world(clock)
    jit = JustInTimeDispatcher(service, clock)
    ravi = Courier("c1", "Ravi", Location(12.9700, 77.5930))
    service.register_courier(ravi)
    doomed = place(service, biryani, "slow", HOME)
    jit.submit(doomed)
    service.cancel(doomed, reason="customer changed their mind")
    clock.advance_minutes(25.0)
    assert jit.tick() == [], "a cancelled order must not be assigned on flush"
    assert doomed.courier is None and ravi.active_orders == []
    assert jit.pending_ids == []
    print(f"order cancelled mid-hold: flushed to nothing, {ravi.name} still idle with "
          f"{len(ravi.active_orders)} bags")

    # --- 4. due with no supply: retried, then surfaced — never silently swallowed ------
    clock = FakeClock()
    service, biryani, dosa = build_world(clock)
    jit = JustInTimeDispatcher(service, clock, retry_minutes=2.0, max_retries=3)
    stranded = place(service, dosa, "fast", HOME)
    jit.submit(stranded)
    for _ in range(2):
        assert jit.tick() == []
        assert jit.pending_ids == [stranded.order_id], "still held, will be retried"
        clock.advance_minutes(2.0)
    assert jit.tick() == []
    assert jit.unassigned == [stranded.order_id], jit.unassigned
    assert jit.pending_ids == []
    assert stranded.state is OrderState.CONFIRMED, "surfaced untouched, still hand-assignable"
    print(f"no supply for {jit.max_retries} attempts -> {stranded.order_id} surfaced in "
          f"`unassigned`, state still {stranded.state.value}")

    # Registering a courier and hand-assigning still works: nothing was corrupted.
    service.register_courier(Courier("c9", "Latecomer", Location(12.9700, 77.5930)))
    assert service.assign_courier(stranded).courier_id == "c9"

    # --- 5. two orders due in one tick get batched onto one courier -------------------
    clock = FakeClock()
    service, biryani, dosa = build_world(clock, assigner_kind="batching")
    jit = JustInTimeDispatcher(service, clock, travel_margin_minutes=5.0)
    rider = Courier("c1", "Ravi", Location(12.9700, 77.5930), capacity=2)
    spare = Courier("c2", "Meena", Location(12.9800, 77.6100), capacity=2)
    for courier in (rider, spare):
        service.register_courier(courier)

    left = place(service, biryani, "slow", Location(12.9605, 77.5905))
    right = place(service, dosa, "platter", Location(12.9598, 77.5896))
    jit.submit(left)
    jit.submit(right)
    clock.advance_minutes(20.0)
    flushed = jit.tick()
    assert sorted(flushed) == sorted([left.order_id, right.order_id]), flushed
    assert left.courier is right.courier is rider, "same tick, neighbouring kitchens -> one bag"
    assert len(rider.active_orders) == 2 and not rider.has_room
    assert spare.active_orders == [], "the second courier was never touched"
    print(f"two orders due in the same tick -> {rider.name} carries "
          f"{len(rider.active_orders)}; {spare.name} stays free")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
