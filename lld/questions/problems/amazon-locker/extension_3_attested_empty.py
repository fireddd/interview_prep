"""Extension 3 (Staff) — Attested emptiness: what the bank promises when it may be wrong.

The README states the honest position and then does not act on it: `SlotState` is *a belief about
hardware*, not the hardware. Two of the three release paths in the core produce a compartment
marked `FREE` that may not be empty, and one of them is not even a maybe:

* **A reservation the courier never filled.** Usually the van never came. Occasionally the courier
  opened the door, put the parcel in, and the process died before `stock` returned. The sweep then
  frees a compartment with a parcel in it, and nothing in the record distinguishes the two.
* **An uncollected parcel.** `sweep` frees the compartment *while the parcel is physically inside*,
  by design, and it stays inside until a human drives out and removes it. The core knows this — it
  is why `RETURNED` exists — and offers the compartment for reservation anyway.

So the next customer's code opens a door onto a stranger's parcel. That is not a lost item, it is
a disclosure: name, address label, contents.

**The tension.** `reserve` promises a compartment that fits, and the bank wants every working
compartment earning. Privacy wants no door opened onto someone else's parcel. These conflict
exactly where the record and the hardware disagree, and no amount of care in the code resolves it,
because the disagreement is *outside* the process. Something has to give, and it cannot be
correctness-by-construction — only evidence.

**The resolution.** Split `FREE` into two beliefs and change what `reserve` promises.

    Old: a compartment marked free is offered to the next parcel.
    New: a compartment is offered only while its emptiness is *attested* — a positive statement
         from one of exactly three sources: a customer opened the door to take their own parcel, an
         operator asserted they emptied it, or a door sensor read EMPTY. Everything else, including
         silence, is unverified and is withheld.

Three consequences I am choosing deliberately:

1. **This is an approximation and I will not pretend otherwise.** A sensor that reports EMPTY for a
   compartment that is not empty still breaks it. The guarantee is therefore *"no compartment is
   offered without a positive attestation of emptiness"* — not *"no compartment offered is
   non-empty"*. The second is unachievable from inside the process and promising it would be a lie.
2. **Absence of evidence never clears anything.** A sensor reading UNKNOWN — offline keypad, dirty
   optic — leaves the compartment exactly where it was. Only OCCUPIED and EMPTY move it, in either
   direction: attestation is revocable, and the newest evidence wins.
3. **Capacity pays for it, and the bill is visible.** The demo turns away a parcel the core would
   have accepted, and asserts it. `attest_empty` is the operator's lever, because the alternative
   to a human is not certainty, it is a slower lie.

One structural note. The core's `reserve`, `stock` and `collect` each call `sweep()` internally,
which is convenient and hostile to composition: an expiry can free a compartment without any
wrapper hearing about it. This layer sweeps *first* on every call, so the core's internal sweep is
always a no-op and no transition happens unobserved. If this were mine to change I would have
`sweep` emit events rather than have every entry point call it.

Client contract delta.
* `reserve` may now raise `NoSlotAvailableError` for a bank whose compartments all read `FREE`.
  Callers already handle it — it means "route elsewhere" — but its meaning widens from *full* to
  *full or unverified*, so a routing layer that treats it as "come back later" is now wrong.
* `sweep` gains a third consequence: freed compartments leave the offered pool, and
  `quarantined(locker_id)` is the new read-only view of what is withheld and why.
* New calls: `reconcile(locker_id)` (poll the hardware; returns compartments that read occupied
  with nothing expected in them) and `attest_empty(locker_id, slot_id, operator)`.
* `mark_returned` gains meaning: it is no longer only paperwork, it is the attestation that puts
  the compartment back into service.

    python3 problems/amazon-locker/extension_3_attested_empty.py
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from solution import (
    Dimensions,
    Locker,
    LockerNetwork,
    NoSlotAvailableError,
    Parcel,
    Reservation,
    Slot,
    SlotSelectionPolicy,
    SlotSize,
    SmallestAdequateSlot,
)


class Reading(Enum):
    """A door sensor's three answers. UNKNOWN is a first-class answer, not a failure."""

    EMPTY = "empty"
    OCCUPIED = "occupied"
    UNKNOWN = "unknown"


class DoorSensor:
    """Hardware that is often right, sometimes silent, and occasionally wrong."""

    def read(self, locker_id: str, slot_id: str) -> Reading:  # pragma: no cover - interface
        raise NotImplementedError


class ScriptedSensor(DoorSensor):
    def __init__(self, readings: dict[str, Reading]) -> None:
        self._readings = readings

    def read(self, locker_id: str, slot_id: str) -> Reading:
        return self._readings.get(slot_id, Reading.UNKNOWN)


@dataclass(frozen=True, slots=True)
class Ghost:
    """A compartment the record says is empty and the hardware says is not, with nothing that
    explains it. Someone has to go and look."""

    locker_id: str
    slot_id: str
    since_reason: str


class EmptinessLedger:
    """Per-compartment: is emptiness attested, and by what.

    A bank is installed empty and inspected, so compartments start attested. Everything after that
    is evidence — and the most recent piece of evidence wins, in both directions.
    """

    def __init__(self) -> None:
        self._reasons: dict[tuple[str, str], str] = {}
        self._evidence: dict[tuple[str, str], str] = {}

    def attest(self, locker_id: str, slot_id: str, reason: str) -> None:
        self._reasons.pop((locker_id, slot_id), None)
        self._evidence[(locker_id, slot_id)] = reason

    def withhold(self, locker_id: str, slot_id: str, reason: str) -> None:
        self._reasons[(locker_id, slot_id)] = reason
        self._evidence[(locker_id, slot_id)] = reason

    def is_attested(self, locker_id: str, slot_id: str) -> bool:
        return (locker_id, slot_id) not in self._reasons

    def evidence(self, locker_id: str, slot_id: str) -> str:
        """Why this compartment is where it is — the audit answer to "who said it was empty?"."""
        return self._evidence.get((locker_id, slot_id), "installed empty and inspected")

    def withheld(self, locker_id: str) -> dict[str, str]:
        return {s: why for (lid, s), why in sorted(self._reasons.items()) if lid == locker_id}


class AttestedEmptyOnly(SlotSelectionPolicy):
    """Decorator: the wrapped policy ranks, the ledger decides what is even on the table.

    The filter goes on the *input*, and `super().choose` still applies the fit rule and raises
    `NoSlotAvailableError`. Withholding a compartment is a different question from fitting a parcel
    into it, and neither is allowed to overrule the other.
    """

    def __init__(self, inner: SlotSelectionPolicy, ledger: EmptinessLedger, locker_id: str) -> None:
        self._inner = inner
        self._ledger = ledger
        self._locker_id = locker_id

    def rank(self, slot: Slot, parcel: Parcel) -> tuple:
        return self._inner.rank(slot, parcel)

    def choose(self, slots: Iterable[Slot], parcel: Parcel) -> Slot:
        offered = [s for s in slots if self._ledger.is_attested(self._locker_id, s.slot_id)]
        return super().choose(offered, parcel)


class AttestedNetwork:
    """Facade over an unmodified `LockerNetwork`. Composition, not a subclass: every seam it
    needs — the selection policy, the sweep's two lists, `Locker.slots` — is already public."""

    def __init__(
        self,
        network: LockerNetwork,
        sensor: DoorSensor,
        selection: SlotSelectionPolicy | None = None,
    ) -> None:
        self._network = network
        self._sensor = sensor
        self._selection = selection or SmallestAdequateSlot()
        self._ledger = EmptinessLedger()
        # Compartments we *expect* to hold a parcel: swept-uncollected, awaiting a courier.
        self._expected: dict[tuple[str, str], str] = {}

    # -- pass-through, but never unobserved --------------------------------

    def reserve(self, locker_id: str, parcel: Parcel) -> Reservation:
        self.sweep()
        policy = AttestedEmptyOnly(self._selection, self._ledger, locker_id)
        return self._network.reserve(locker_id, parcel, selection=policy)

    def stock(self, reservation_id: str) -> str:
        self.sweep()
        return self._network.stock(reservation_id)

    def collect(self, locker_id: str, reservation_id: str, code: str) -> Slot:
        self.sweep()
        slot = self._network.collect(locker_id, reservation_id, code)
        # The customer opened this door to take their own parcel. If they left it behind the loss
        # is theirs and it is not a disclosure, so this is the one belief we are content to hold.
        self._ledger.attest(locker_id, slot.slot_id, "collected")
        return slot

    def sweep(self) -> tuple[list[Reservation], list[Reservation]]:
        lapsed, uncollected = self._network.sweep()
        for reservation in lapsed:
            self._ledger.withhold(
                reservation.locker_id, reservation.slot_id,
                f"never filled ({reservation.reservation_id}); a crashed drop looks identical",
            )
        for reservation in uncollected:
            key = (reservation.locker_id, reservation.slot_id)
            self._expected[key] = reservation.reservation_id
            self._ledger.withhold(
                reservation.locker_id, reservation.slot_id,
                f"parcel left inside ({reservation.reservation_id}); awaiting courier",
            )
        return lapsed, uncollected

    def mark_returned(self, locker_id: str, reservation_id: str) -> Reservation:
        reservation = self._network.mark_returned(reservation_id)
        self._expected.pop((locker_id, reservation.slot_id), None)
        self._ledger.attest(locker_id, reservation.slot_id, f"courier emptied it ({reservation_id})")
        return reservation

    # -- the new surface ---------------------------------------------------

    def attest_empty(self, locker_id: str, slot_id: str, operator: str) -> None:
        """A human looked. This is the only lever that beats a silent sensor."""
        self._expected.pop((locker_id, slot_id), None)
        self._ledger.attest(locker_id, slot_id, f"attested by {operator}")

    def reconcile(self, locker_id: str) -> list[Ghost]:
        """Poll every compartment the record calls free, and let the hardware speak.

        EMPTY returns it to service. OCCUPIED withholds it, and is a ghost unless we already know
        a parcel is sitting in there. UNKNOWN changes nothing in either direction.
        """
        locker = self._network.locker(locker_id)
        ghosts: list[Ghost] = []
        with locker.lock:
            for slot in locker.slots.values():
                if not slot.is_free:
                    continue
                reading = self._sensor.read(locker_id, slot.slot_id)
                if reading is Reading.EMPTY:
                    self._ledger.attest(locker_id, slot.slot_id, "sensor read empty")
                elif reading is Reading.OCCUPIED:
                    expected = self._expected.get((locker_id, slot.slot_id))
                    reason = (f"parcel left inside ({expected}); awaiting courier" if expected
                              else "sensor read occupied with nothing expected")
                    self._ledger.withhold(locker_id, slot.slot_id, reason)
                    if expected is None:
                        ghosts.append(Ghost(locker_id, slot.slot_id, reason))
        return ghosts

    def quarantined(self, locker_id: str) -> dict[str, str]:
        return self._ledger.withheld(locker_id)

    def evidence(self, locker_id: str, slot_id: str) -> str:
        return self._ledger.evidence(locker_id, slot_id)

    def offered(self, locker_id: str) -> list[str]:
        locker = self._network.locker(locker_id)
        return sorted(s.slot_id for s in locker.free_slots()
                      if self._ledger.is_attested(locker_id, s.slot_id))


def build_bank() -> Locker:
    return Locker("LKR-BELIEF", "40 Quay St", [
        Slot("A1", SlotSize.SMALL, shelf_height_cm=60),
        Slot("A2", SlotSize.SMALL, shelf_height_cm=90),
        Slot("B1", SlotSize.MEDIUM, shelf_height_cm=120),
        Slot("C1", SlotSize.LARGE, shelf_height_cm=60),
    ])


def main() -> None:
    now = [0.0]
    core = LockerNetwork(clock=lambda: now[0], reserve_ttl=300.0)
    core.install(build_bank())
    sensor = ScriptedSensor({
        "A1": Reading.EMPTY,      # the van genuinely never came
        "A2": Reading.OCCUPIED,   # the uncollected parcel really is still in there
        "B1": Reading.OCCUPIED,   # nothing explains this one
        "C1": Reading.UNKNOWN,    # sensor offline
    })
    bank = AttestedNetwork(core, sensor)
    locker = core.locker("LKR-BELIEF")

    book = Parcel("PKG-1", Dimensions(24, 18, 3), "ana", "+44700900001")
    novel = Parcel("PKG-2", Dimensions(22, 15, 4), "bo", "+44700900002")
    kettle = Parcel("PKG-3", Dimensions(28, 24, 34), "cy", "+44700900003")
    microwave = Parcel("PKG-4", Dimensions(50, 45, 30), "dee", "+44700900004")

    # ---- case 1: the drop that may or may not have happened --------------
    first = bank.reserve("LKR-BELIEF", book)
    assert first.slot_id == "A1"
    now[0] += 301.0
    lapsed, _ = bank.sweep()
    assert [r.reservation_id for r in lapsed] == [first.reservation_id]
    assert locker.slots["A1"].is_free, "the core frees it — that is the whole problem"
    # And the unguarded policy would hand it straight to the next parcel.
    assert SmallestAdequateSlot().choose(locker.slots.values(), novel).slot_id == "A1"
    second = bank.reserve("LKR-BELIEF", novel)
    assert second.slot_id == "A2", second.slot_id
    print(f"A1 lapsed: core says free, best fit would reuse it, we route {novel.parcel_id} to "
          f"{second.slot_id} instead")
    print(f"  withheld: {bank.quarantined('LKR-BELIEF')['A1']}")

    # ---- case 2: the compartment the core frees with a parcel inside -----
    code = bank.stock(second.reservation_id)
    assert len(code) == 6
    now[0] += 3 * 24 * 3600 + 1
    _, uncollected = bank.sweep()
    assert [r.reservation_id for r in uncollected] == [second.reservation_id]
    assert locker.slots["A2"].is_free
    assert set(bank.quarantined("LKR-BELIEF")) == {"A1", "A2"}
    print(f"A2 uncollected: core reports {len(locker.free_slots())} free compartments, we offer "
          f"{bank.offered('LKR-BELIEF')}")

    # ---- case 3: reconciliation, and the three answers -------------------
    ghosts = bank.reconcile("LKR-BELIEF")
    assert [g.slot_id for g in ghosts] == ["B1"], ghosts
    assert bank.offered("LKR-BELIEF") == ["A1", "C1"], bank.offered("LKR-BELIEF")
    assert set(bank.quarantined("LKR-BELIEF")) == {"A2", "B1"}
    print(f"reconcile: A1 sensor=EMPTY -> back in service; A2 sensor=OCCUPIED and expected -> "
          f"stays; B1 sensor=OCCUPIED, unexplained -> ghost {ghosts[0].slot_id}")
    print(f"  C1 sensor=UNKNOWN -> unchanged; silence neither clears nor condemns")

    # ---- the bill for the new promise ------------------------------------
    big = bank.reserve("LKR-BELIEF", microwave)
    assert big.slot_id == "C1"
    assert locker.slots["B1"].is_free, "the core would happily take the kettle"
    try:
        bank.reserve("LKR-BELIEF", kettle)
    except NoSlotAvailableError as exc:
        print(f"the price, stated: {exc}")
    else:  # pragma: no cover
        raise AssertionError("B1 fits the kettle and must be withheld anyway")
    # ...and that really is a parcel turned away from a compartment the core called free.
    assert SmallestAdequateSlot().choose(locker.slots.values(), kettle).slot_id == "B1"
    assert len(bank.quarantined("LKR-BELIEF")) == 2

    # ---- evidence is revocable, and the newest wins ----------------------
    bank.mark_returned("LKR-BELIEF", second.reservation_id)
    assert bank.offered("LKR-BELIEF") == ["A1", "A2"]
    print(f"courier emptied A2 and scanned out: offered again -> {bank.offered('LKR-BELIEF')} "
          f"(a human outranks the sensor that said OCCUPIED)")

    bank.attest_empty("LKR-BELIEF", "B1", operator="ops-dana")
    assert bank.quarantined("LKR-BELIEF") == {}
    assert bank.evidence("LKR-BELIEF", "B1") == "attested by ops-dana"
    back = bank.reserve("LKR-BELIEF", kettle)
    assert back.slot_id == "B1", back.slot_id
    print(f"ops-dana opened the ghost compartment and found it empty: {back.slot_id} takes the "
          f"kettle, bank whole again")

    # ---- what we did NOT promise -----------------------------------------
    # A sensor that lies EMPTY is still believed. That is the residual, and it is the reason the
    # guarantee is "no compartment offered without an attestation", not "no compartment offered
    # is non-empty".
    liar = ScriptedSensor({"A1": Reading.EMPTY})
    optimistic = AttestedNetwork(core, liar)
    optimistic.sweep()
    optimistic.reconcile("LKR-BELIEF")
    assert optimistic.quarantined("LKR-BELIEF") == {}
    print("residual: a sensor that wrongly reads EMPTY is still believed — the promise is about "
          "evidence, not about the world")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
