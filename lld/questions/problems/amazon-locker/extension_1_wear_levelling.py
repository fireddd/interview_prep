"""Extension 1 (SDE-1) — Wear-levelling compartment selection.

Locker doors are the part that breaks. A latch is rated for a few thousand open/close cycles,
and best fit is deterministic: with two identical small compartments free, `SmallestAdequateSlot`
breaks the tie on `slot_id` and picks A1 every single time. A1 fails a year before A2 has been
opened once, and the failures cluster on whichever compartments sort first.

`WearLevellingSlot` is a decorator over any `SlotSelectionPolicy`. It keeps the wrapped policy's
*preference* (best fit stays best fit; accessible-first stays accessible-first) and replaces the
arbitrary tail of its rank tuple with a duty-cycle count, so within a tied group the least-worn
compartment wins. A rank tuple is "preference, then tiebreak"; this only touches the tiebreak,
which is why `primary_keys` says how much of the head to keep.

Note what it does *not* do: it never overrides `choose`'s fit filter. Filtering is a correctness
rule owned by `SlotSelectionPolicy`, so no amount of wear on A1 can put a kettle in a box it does
not fit. Overriding `choose` here is only to observe the outcome and bump the counter.

Client contract delta: none. `reserve` still returns a `Reservation` against a compartment the
parcel provably fits; only *which* of the equally good compartments it picks changes.

    python3 problems/amazon-locker/extension_1_wear_levelling.py
"""
from __future__ import annotations

from typing import Iterable

from solution import (
    AccessibleFirstSlot,
    Dimensions,
    Locker,
    LockerNetwork,
    Parcel,
    Slot,
    SlotSelectionPolicy,
    SlotSize,
    SmallestAdequateSlot,
)


class WearLevellingSlot(SlotSelectionPolicy):
    """Best fit first, least-worn compartment second.

    `primary_keys` is how many leading components of the wrapped policy's rank tuple express a
    real preference rather than a tiebreak. `SmallestAdequateSlot` ranks
    `(size.rank, volume, slot_id)` — one real key, so 1. `AccessibleFirstSlot` ranks
    `(accessible, size.rank, slot_id)` — two, so 2.

    Counts can be seeded from the bank's maintenance record: the hardware keeps its own latch
    counter, and a compartment replaced last month should not inherit the old door's wear.
    """

    def __init__(
        self,
        inner: SlotSelectionPolicy,
        cycles: dict[str, int] | None = None,
        primary_keys: int = 1,
    ) -> None:
        self._inner = inner
        self._cycles: dict[str, int] = dict(cycles or {})
        self._primary_keys = primary_keys

    def rank(self, slot: Slot, parcel: Parcel) -> tuple:
        head = tuple(self._inner.rank(slot, parcel)[: self._primary_keys])
        return head + (self.cycles(slot.slot_id), slot.slot_id)

    def choose(self, slots: Iterable[Slot], parcel: Parcel) -> Slot:
        # super() keeps the fit filter and the NoSlotAvailableError; we only observe the result.
        slot = super().choose(slots, parcel)
        self._cycles[slot.slot_id] = self.cycles(slot.slot_id) + 1
        return slot

    def cycles(self, slot_id: str) -> int:
        return self._cycles.get(slot_id, 0)

    def spread(self, slot_ids: Iterable[str]) -> int:
        """Worst-case imbalance across a set of compartments — the thing being minimised."""
        counts = [self.cycles(s) for s in slot_ids]
        return max(counts) - min(counts)


def build_bank() -> Locker:
    return Locker("LKR-WEAR", "3 Depot Way", [
        Slot("A1", SlotSize.SMALL, shelf_height_cm=20),
        Slot("A2", SlotSize.SMALL, shelf_height_cm=60),
        Slot("A3", SlotSize.SMALL, shelf_height_cm=100),
        Slot("A4", SlotSize.SMALL, shelf_height_cm=170),
        Slot("B1", SlotSize.MEDIUM, shelf_height_cm=120),
    ])


def cycle_once(network: LockerNetwork, locker_id: str, parcel: Parcel) -> str:
    """Reserve then cancel, so the compartment is free again for the next parcel."""
    reservation = network.reserve(locker_id, parcel)
    network.cancel(reservation.reservation_id)
    return reservation.slot_id


def main() -> None:
    now = [0.0]
    book = Parcel("PKG-BOOK", Dimensions(24, 18, 3), "ana", "+44700900001")
    smalls = ["A1", "A2", "A3", "A4"]

    # Baseline: best fit is deterministic, so one door does all the work.
    plain = LockerNetwork(clock=lambda: now[0], selection=SmallestAdequateSlot())
    plain.install(build_bank())
    baseline = [cycle_once(plain, "LKR-WEAR", book) for _ in range(6)]
    assert baseline == ["A1"] * 6, baseline
    print(f"best fit alone:   {baseline}  -> A1 wears out, A4 is never opened")

    # Same preference, wear-levelled tiebreak.
    policy = WearLevellingSlot(SmallestAdequateSlot())
    network = LockerNetwork(clock=lambda: now[0], selection=policy)
    network.install(build_bank())
    levelled = [cycle_once(network, "LKR-WEAR", book) for _ in range(6)]
    assert levelled == ["A1", "A2", "A3", "A4", "A1", "A2"], levelled
    print(f"wear levelled:    {levelled}")
    assert policy.spread(smalls) == 1, policy.spread(smalls)
    assert [policy.cycles(s) for s in smalls] == [2, 2, 1, 1]
    print(f"cycles {[(s, policy.cycles(s)) for s in smalls]}, spread {policy.spread(smalls)} "
          f"(best fit's spread after the same 6 parcels: 6)")

    # Fit is still a correctness rule, not a preference. A kettle only fits the medium, and the
    # medium has never been opened or not — it does not matter, wear cannot override fit.
    kettle = Parcel("PKG-KETTLE", Dimensions(28, 24, 34), "bo", "+44700900002")
    assert not kettle.dimensions.fits_in(SlotSize.SMALL.dimensions)
    assert cycle_once(network, "LKR-WEAR", kettle) == "B1"
    print("kettle -> B1: wear never overrides the fit filter")

    # Seeded from the maintenance record: A1 and A2 are near their service interval, so the
    # next two parcels go to the doors with life left in them.
    seeded_policy = WearLevellingSlot(SmallestAdequateSlot(), cycles={"A1": 900, "A2": 880})
    seeded = LockerNetwork(clock=lambda: now[0], selection=seeded_policy)
    seeded.install(build_bank())
    picks = [cycle_once(seeded, "LKR-WEAR", book) for _ in range(2)]
    assert picks == ["A3", "A4"], picks
    print(f"seeded from latch counters (A1=900, A2=880): next two parcels -> {picks}")

    # It composes with the other shipped policy too — keep two leading keys and accessibility
    # still wins outright, with wear breaking ties among the reachable shelves.
    access_policy = WearLevellingSlot(AccessibleFirstSlot(), primary_keys=2)
    access = LockerNetwork(clock=lambda: now[0], selection=access_policy)
    access.install(build_bank())
    reachable = [cycle_once(access, "LKR-WEAR", book) for _ in range(4)]
    assert reachable == ["A2", "A3", "A2", "A3"], reachable
    assert access_policy.cycles("A1") == 0 and access_policy.cycles("A4") == 0
    print(f"accessible-first + wear: {reachable} (A1 at 20cm and A4 at 170cm stay unreachable)")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
