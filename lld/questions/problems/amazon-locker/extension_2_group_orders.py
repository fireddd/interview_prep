"""Extension 2 (Senior) — Multi-compartment orders.

A customer orders a cookbook, a kettle and a microwave and they ship together. Three parcels, one
collection trip, and no compartment size holds all three. The customer must get *one* code, and
either all three compartments are held or none is: a group that half-reserves has taken capacity
from the bank and given the customer nothing.

Three hard parts, all of them ordering problems rather than code:

1. **Atomic reservation.** `reserve` is atomic for one parcel, not for three. Calling it in a loop
   lets another courier take the last medium between our first and second parcel, leaving a partial
   group to unwind. The fix needs no core change because `Locker.lock` is public and reentrant:
   the group holds the bank lock across all N reservations, so selection for the whole group is
   one transaction. Lock order is safe — the group takes `locker.lock` then (inside `reserve`)
   the registry lock, and nothing in the core ever holds the registry lock while waiting on a bank
   lock; `sweep` classifies under the registry lock and releases under bank locks in two separate
   phases, so there is no cycle to close.

2. **One secret, N doors.** `stock` returns each door's plaintext exactly once and the design
   forbids keeping it. So the group keeps a hashed code of its own — the same `PickupCode`
   primitive, the same three-attempt lockout — and *throws the per-door plaintexts away*. When the
   group code verifies, each door's code is re-issued and consumed in the same breath through
   `reissue_code`, which already exists as the support path. No plaintext is ever stored.

3. **The group expires as a unit.** `SizeAwareRetention` gives the large compartment a quarter of
   the small one's window, so left alone the customer arrives with a valid code and finds the
   microwave already returned and two doors that still open. The group tightens every member's
   deadline to the earliest in the group. It only ever *shortens* a window, so no member outlives
   the promise `stock` made about it.

Client contract delta. New surface: `reserve_order`, `stock_order`, `collect_order`,
`reissue_order_code`. Single-parcel calls are untouched. Two things a caller must know: a group's
retention is the minimum over its compartments, not the per-compartment value the retention policy
returned; and `sweep()` still reports members individually, so a caller that counts uncollected
parcels sees three, while a caller that dispatches a human should group by `order_id` first.

    python3 problems/amazon-locker/extension_2_group_orders.py
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable, Iterable

from solution import (
    CodeIssuer,
    Dimensions,
    InvalidCodeError,
    InvalidTransitionError,
    Locker,
    LockerError,
    LockerNetwork,
    Parcel,
    PickupCode,
    Reservation,
    ReservationExpiredError,
    ReservationState,
    Slot,
    SlotSelectionPolicy,
    SlotSize,
    SizeAwareRetention,
    NoSlotAvailableError,
)


@dataclass(slots=True)
class GroupOrder:
    order_id: str
    locker_id: str
    members: list[Reservation] = field(default_factory=list)
    code: PickupCode | None = None

    @property
    def slot_ids(self) -> list[str]:
        return [r.slot_id for r in self.members]

    @property
    def deadline(self) -> float | None:
        stamps = [r.pickup_expires_at for r in self.members if r.pickup_expires_at is not None]
        return min(stamps) if stamps else None


class GroupOrders:
    """Coordinator over an unmodified `LockerNetwork`. Owns nothing the network owns."""

    def __init__(self, network: LockerNetwork, issuer: CodeIssuer | None = None) -> None:
        self._network = network
        self._issuer = issuer or CodeIssuer()
        self._orders: dict[str, GroupOrder] = {}
        self._seq = 0

    # -- courier side ------------------------------------------------------

    def reserve_order(
        self,
        locker_id: str,
        parcels: Iterable[Parcel],
        selection: SlotSelectionPolicy | None = None,
        _after_first: Callable[[], None] | None = None,
    ) -> GroupOrder:
        """All N compartments or none, in one acquisition of the bank lock."""
        self._seq += 1
        order = GroupOrder(order_id=f"ord-{self._seq:04d}", locker_id=locker_id)
        locker = self._network.locker(locker_id)
        with locker.lock:
            try:
                for parcel in parcels:
                    order.members.append(self._network.reserve(locker_id, parcel, selection))
                    if _after_first is not None and len(order.members) == 1:
                        _after_first()  # test seam: prove the window is closed
            except LockerError:
                for reservation in order.members:
                    self._network.cancel(reservation.reservation_id)
                raise
        self._orders[order.order_id] = order
        return order

    def stock_order(self, order_id: str) -> str:
        """Returns one plaintext group code. Per-door codes are minted and discarded."""
        order = self._orders[order_id]
        for reservation in order.members:
            self._network.stock(reservation.reservation_id)  # plaintext deliberately dropped
        code, record = self._issuer.issue()
        order.code = record
        self._sync_deadlines(order)
        return code

    # -- customer side -----------------------------------------------------

    def collect_order(self, locker_id: str, order_id: str, code: str) -> list[Slot]:
        order = self._orders[order_id]
        if order.code is None:
            raise InvalidTransitionError(f"{order_id} has not been stocked")
        if order.locker_id != locker_id:
            raise InvalidCodeError(f"{order_id} is not at {locker_id}")
        locker = self._network.locker(locker_id)
        with locker.lock:
            # Check every door before opening any: a group that opens two and then discovers the
            # third expired has already put a stranger's-eye-view of the bank in the wrong state.
            for reservation in order.members:
                if reservation.state is not ReservationState.STOCKED:
                    raise ReservationExpiredError(
                        f"{order_id}: {reservation.reservation_id} is {reservation.state.value}"
                    )
            if not order.code.verify(code):  # raises CodeLockedError once locked
                raise InvalidCodeError(
                    f"wrong code ({order.code.attempts}/{PickupCode.MAX_ATTEMPTS} attempts)"
                )
            opened: list[Slot] = []
            for reservation in order.members:
                fresh = self._network.reissue_code(reservation.reservation_id)
                opened.append(self._network.collect(locker_id, reservation.reservation_id, fresh))
            return opened

    def reissue_order_code(self, order_id: str) -> str:
        order = self._orders[order_id]
        code, record = self._issuer.issue()
        order.code = record
        return code

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _sync_deadlines(order: GroupOrder) -> None:
        earliest = order.deadline
        assert earliest is not None
        for reservation in order.members:
            assert reservation.pickup_expires_at is not None
            # Only ever shortens: the group cannot extend a window stock() already promised.
            reservation.pickup_expires_at = min(reservation.pickup_expires_at, earliest)


def build_bank(locker_id: str = "LKR-GRP") -> Locker:
    return Locker(locker_id, "8 Market Sq", [
        Slot("A1", SlotSize.SMALL, shelf_height_cm=60),
        Slot("A2", SlotSize.SMALL, shelf_height_cm=90),
        Slot("B1", SlotSize.MEDIUM, shelf_height_cm=120),
        Slot("C1", SlotSize.LARGE, shelf_height_cm=60),
    ])


def main() -> None:
    now = [0.0]
    network = LockerNetwork(
        clock=lambda: now[0],
        retention=SizeAwareRetention(base_seconds=1_000.0, shrink=0.5),
        reserve_ttl=300.0,
    )
    network.install(build_bank())
    orders = GroupOrders(network)

    book = Parcel("PKG-1", Dimensions(24, 18, 3), "ana", "+44700900001")
    kettle = Parcel("PKG-2", Dimensions(28, 24, 34), "ana", "+44700900001")
    microwave = Parcel("PKG-3", Dimensions(50, 45, 30), "ana", "+44700900001")

    order = orders.reserve_order("LKR-GRP", [book, kettle, microwave])
    assert order.slot_ids == ["A1", "B1", "C1"], order.slot_ids
    print(f"{order.order_id}: 3 parcels -> {order.slot_ids} (best fit, one per compartment)")

    # One secret for three doors, and the three per-door plaintexts are gone forever.
    code = orders.stock_order(order.order_id)
    assert len(code) == 6 and order.code is not None
    print(f"stocked; one {len(code)}-digit code covers {len(order.members)} doors")

    # The group expires as a unit: the large box's 250s window governs all three.
    stamps = [r.pickup_expires_at for r in order.members]
    assert stamps == [250.0, 250.0, 250.0], stamps
    print(f"retention: small would get 1000s, medium 500s, large 250s -> group takes "
          f"{order.deadline:.0f}s for all three")

    # Wrong codes are counted once per group, and no door opens on the way to a lockout.
    for wrong in ("000000", "111111"):
        try:
            orders.collect_order("LKR-GRP", order.order_id, wrong)
        except InvalidCodeError as exc:
            print(f"wrong group code: {exc}")
    assert all(r.state is ReservationState.STOCKED for r in order.members)
    assert order.code.attempts == 2

    opened = orders.collect_order("LKR-GRP", order.order_id, code)
    assert [s.slot_id for s in opened] == ["A1", "B1", "C1"]
    assert all(r.state is ReservationState.COLLECTED for r in order.members)
    assert len(network.locker("LKR-GRP").free_slots()) == 4
    print(f"one code opened {[s.slot_id for s in opened]}; bank back to "
          f"{network.locker('LKR-GRP').inventory()}")

    # ---- all or nothing when the bank cannot hold the whole order --------
    small_net = LockerNetwork(clock=lambda: now[0], reserve_ttl=300.0)
    small_net.install(Locker("LKR-TINY", "1 Lane", [
        Slot("S1", SlotSize.SMALL, shelf_height_cm=60),
        Slot("S2", SlotSize.SMALL, shelf_height_cm=90),
    ]))
    tiny_orders = GroupOrders(small_net)
    try:
        tiny_orders.reserve_order("LKR-TINY", [book, book, book])
    except NoSlotAvailableError as exc:
        print(f"3 parcels into 2 compartments: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a group that does not fit must not partially reserve")
    assert len(small_net.locker("LKR-TINY").free_slots()) == 2, "rollback left capacity held"
    print("rollback: both compartments still free, no reservation survives")

    # ---- the race the bank lock closes -----------------------------------
    race_net = LockerNetwork(clock=lambda: now[0], reserve_ttl=300.0)
    race_net.install(Locker("LKR-RACE", "2 Lane", [
        Slot("R1", SlotSize.SMALL, shelf_height_cm=60),
        Slot("R2", SlotSize.SMALL, shelf_height_cm=90),
        Slot("R3", SlotSize.SMALL, shelf_height_cm=100),
    ]))
    race_orders = GroupOrders(race_net)
    competitor: list[object] = []
    thread: list[threading.Thread] = []

    def start_competitor() -> None:
        def run() -> None:
            try:
                competitor.append(race_net.reserve("LKR-RACE", book))
            except LockerError as exc:
                competitor.append(exc)

        t = threading.Thread(target=run, daemon=True)
        thread.append(t)
        t.start()

    race = race_orders.reserve_order(
        "LKR-RACE", [book, book, book], _after_first=start_competitor
    )
    thread[0].join(timeout=5.0)
    assert not thread[0].is_alive(), "competitor never unblocked"
    assert race.slot_ids == ["R1", "R2", "R3"], race.slot_ids
    assert isinstance(competitor[0], NoSlotAvailableError), competitor[0]
    print(f"race: a courier reserving mid-group blocked on the bank lock and lost -> "
          f"{type(competitor[0]).__name__}; group kept {race.slot_ids}")

    # ---- one sweep expires the whole group -------------------------------
    second = orders.reserve_order("LKR-GRP", [book, kettle, microwave])
    right_code = orders.stock_order(second.order_id)
    now[0] += 251.0
    lapsed, uncollected = network.sweep()
    assert lapsed == []
    assert {r.reservation_id for r in uncollected} == {r.reservation_id for r in second.members}
    print(f"sweep at t+251s: all {len(uncollected)} members of {second.order_id} expire together, "
          f"none stranded")

    try:
        orders.collect_order("LKR-GRP", second.order_id, right_code)
    except ReservationExpiredError as exc:
        print(f"a correct code after group expiry opens nothing: {exc}")
    else:  # pragma: no cover
        raise AssertionError("expired group must not open any door")
    assert len(network.locker("LKR-GRP").free_slots()) == 4

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
