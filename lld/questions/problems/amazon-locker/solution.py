"""
Amazon Locker — parcel pickup boxes: reserve a compartment, drop the parcel, collect it with a code.

Central abstraction: `SlotAllocator`, a best-fit search over free compartments. A parcel fits a slot
if its sorted dimensions are componentwise smaller (rotation is free), and the right compartment is
the smallest adequate one, because large compartments are scarce and small parcels are common.
Around it: OTP issue and verification with hashed codes and an attempt limit, and two sweeps —
unused reservations and uncollected parcels — that both hand compartments back.
Patterns: Strategy (`SlotSelectionPolicy`, `RetentionPolicy`), Value Object (`Dimensions`), state
machine on the reservation, per-locker locking, injectable clock.
"""

from __future__ import annotations

import hashlib
import hmac
import itertools
import random
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LockerError(Exception):
    """Base class for deliberate failures in the locker domain."""


class NoSlotAvailableError(LockerError):
    pass


class ParcelTooLargeError(LockerError):
    pass


class InvalidCodeError(LockerError):
    pass


class CodeLockedError(LockerError):
    pass


class InvalidTransitionError(LockerError):
    pass


class ReservationExpiredError(LockerError):
    pass


# ---------------------------------------------------------------------------
# Value objects and closed sets
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Dimensions:
    """Centimetres. Comparison is rotation-invariant: sort both triples and compare."""

    length: int
    width: int
    height: int

    @property
    def sorted_axes(self) -> tuple[int, int, int]:
        a, b, c = sorted((self.length, self.width, self.height))
        return a, b, c

    @property
    def volume(self) -> int:
        return self.length * self.width * self.height

    def fits_in(self, other: Dimensions) -> bool:
        return all(mine <= theirs for mine, theirs in zip(self.sorted_axes, other.sorted_axes))

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.length}x{self.width}x{self.height}"


class SlotSize(Enum):
    """Ordered smallest to largest. The order is the whole allocation heuristic."""

    SMALL = Dimensions(30, 25, 10)
    MEDIUM = Dimensions(45, 35, 25)
    LARGE = Dimensions(60, 50, 40)
    EXTRA_LARGE = Dimensions(90, 70, 60)

    @property
    def dimensions(self) -> Dimensions:
        return self.value

    @property
    def rank(self) -> int:
        return list(SlotSize).index(self)


class SlotState(Enum):
    FREE = "free"
    RESERVED = "reserved"
    OCCUPIED = "occupied"
    OUT_OF_SERVICE = "out_of_service"


class ReservationState(Enum):
    RESERVED = "reserved"
    STOCKED = "stocked"
    COLLECTED = "collected"
    EXPIRED = "expired"
    RETURNED = "returned"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Parcel:
    parcel_id: str
    dimensions: Dimensions
    recipient: str
    phone: str


@dataclass(slots=True)
class Slot:
    slot_id: str
    size: SlotSize
    shelf_height_cm: int
    state: SlotState = SlotState.FREE
    reservation_id: str | None = None

    @property
    def is_free(self) -> bool:
        return self.state is SlotState.FREE

    @property
    def accessible(self) -> bool:
        """Reachable from a wheelchair: not on the top or bottom shelf."""
        return 40 <= self.shelf_height_cm <= 140


# ---------------------------------------------------------------------------
# Extensibility seam 1: which compartment
# ---------------------------------------------------------------------------


class SlotSelectionPolicy(ABC):
    """Which of the compartments that *can* hold this parcel should hold it."""

    @abstractmethod
    def rank(self, slot: Slot, parcel: Parcel) -> tuple: ...

    def choose(self, slots: Iterable[Slot], parcel: Parcel) -> Slot:
        candidates = [
            slot for slot in slots
            if slot.is_free and parcel.dimensions.fits_in(slot.size.dimensions)
        ]
        if not candidates:
            raise NoSlotAvailableError(
                f"no free compartment holds {parcel.parcel_id} ({parcel.dimensions})"
            )
        return min(candidates, key=lambda slot: self.rank(slot, parcel))


class SmallestAdequateSlot(SlotSelectionPolicy):
    """Best fit. Putting a phone case in the extra-large box is how a bank fills up at noon
    and rejects the pushchair at two."""

    def rank(self, slot: Slot, parcel: Parcel) -> tuple:
        return (slot.size.rank, slot.size.dimensions.volume, slot.slot_id)


class AccessibleFirstSlot(SlotSelectionPolicy):
    """Same fit rule, but prefer compartments a wheelchair user can reach — used when the
    recipient has an accessibility flag on their account."""

    def rank(self, slot: Slot, parcel: Parcel) -> tuple:
        return (0 if slot.accessible else 1, slot.size.rank, slot.slot_id)


# ---------------------------------------------------------------------------
# Extensibility seam 2: how long a parcel may sit
# ---------------------------------------------------------------------------


class RetentionPolicy(ABC):
    @abstractmethod
    def seconds_for(self, slot: Slot, parcel: Parcel) -> float: ...


class FixedRetention(RetentionPolicy):
    def __init__(self, seconds: float = 3 * 24 * 3600) -> None:
        self._seconds = seconds

    def seconds_for(self, slot: Slot, parcel: Parcel) -> float:
        return self._seconds


class SizeAwareRetention(RetentionPolicy):
    """Big compartments are the scarce resource, so they get a shorter fuse."""

    def __init__(self, base_seconds: float = 3 * 24 * 3600, shrink: float = 0.25) -> None:
        self._base = base_seconds
        self._shrink = shrink

    def seconds_for(self, slot: Slot, parcel: Parcel) -> float:
        return self._base * (1 - self._shrink) ** slot.size.rank


# ---------------------------------------------------------------------------
# Pickup codes
# ---------------------------------------------------------------------------


class PickupCode:
    """A one-time code, stored hashed with a per-code salt.

    The plaintext leaves in a text message and is never kept: the locker verifies with
    `hmac.compare_digest` so a wrong code cannot be found by timing. Three misses lock the
    compartment and force a re-issue, which is what stops someone walking the keypad.
    """

    MAX_ATTEMPTS = 3

    __slots__ = ("_salt", "_digest", "attempts", "locked")

    def __init__(self, code: str, salt: bytes) -> None:
        self._salt = salt
        self._digest = self._hash(code, salt)
        self.attempts = 0
        self.locked = False

    @staticmethod
    def _hash(code: str, salt: bytes) -> bytes:
        return hashlib.sha256(salt + code.encode()).digest()

    def verify(self, attempt: str) -> bool:
        if self.locked:
            raise CodeLockedError("too many wrong codes; a new one must be issued")
        self.attempts += 1
        if hmac.compare_digest(self._digest, self._hash(attempt, self._salt)):
            return True
        if self.attempts >= self.MAX_ATTEMPTS:
            self.locked = True
        return False


class CodeIssuer:
    """Seeded RNG so the demo is reproducible; a deployment injects `secrets.SystemRandom`."""

    def __init__(self, rng: random.Random | None = None, digits: int = 6) -> None:
        self._rng = rng or random.Random(42)
        self._digits = digits

    def issue(self) -> tuple[str, PickupCode]:
        code = "".join(str(self._rng.randrange(10)) for _ in range(self._digits))
        salt = bytes(self._rng.randrange(256) for _ in range(8))
        return code, PickupCode(code, salt)


# ---------------------------------------------------------------------------
# Reservations and lockers
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Reservation:
    reservation_id: str
    parcel: Parcel
    locker_id: str
    slot_id: str
    state: ReservationState
    reserve_expires_at: float
    pickup_expires_at: float | None = None
    code: PickupCode | None = None

    @property
    def holds_slot(self) -> bool:
        return self.state in (ReservationState.RESERVED, ReservationState.STOCKED)


class Locker:
    """One physical bank of compartments at a location."""

    def __init__(self, locker_id: str, address: str, slots: Iterable[Slot]) -> None:
        self.locker_id = locker_id
        self.address = address
        self.slots: dict[str, Slot] = {slot.slot_id: slot for slot in slots}
        self.lock = threading.RLock()

    def free_slots(self) -> list[Slot]:
        return [slot for slot in self.slots.values() if slot.is_free]

    def inventory(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for slot in self.slots.values():
            if slot.is_free:
                counts[slot.size.name] = counts.get(slot.size.name, 0) + 1
        return counts

    def largest_free(self) -> SlotSize | None:
        free = self.free_slots()
        return max((slot.size for slot in free), key=lambda size: size.rank, default=None)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class LockerNetwork:
    """Reserve, stock, collect, sweep.

    Locking: one `RLock` per locker. Compartments are only contended with other parcels routed
    to the same bank, and a bank has tens of compartments, so a per-locker lock is both cheap
    and the natural transaction boundary for "find a free slot and take it".
    """

    def __init__(
        self,
        clock: Callable[[], float],
        selection: SlotSelectionPolicy | None = None,
        retention: RetentionPolicy | None = None,
        reserve_ttl: float = 4 * 3600,
        issuer: CodeIssuer | None = None,
    ) -> None:
        self._clock = clock
        self._selection = selection or SmallestAdequateSlot()
        self._retention = retention or FixedRetention()
        self._reserve_ttl = reserve_ttl
        self._issuer = issuer or CodeIssuer()
        self._lockers: dict[str, Locker] = {}
        self._reservations: dict[str, Reservation] = {}
        self._registry_lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- network -----------------------------------------------------------

    def install(self, locker: Locker) -> Locker:
        with self._registry_lock:
            self._lockers[locker.locker_id] = locker
        return locker

    def locker(self, locker_id: str) -> Locker:
        return self._lockers[locker_id]

    def take_out_of_service(self, locker_id: str, slot_id: str) -> Slot:
        locker = self._lockers[locker_id]
        with locker.lock:
            slot = locker.slots[slot_id]
            if not slot.is_free:
                raise InvalidTransitionError(f"{slot_id} still has a parcel in it")
            slot.state = SlotState.OUT_OF_SERVICE
            return slot

    # -- courier side ------------------------------------------------------

    def reserve(self, locker_id: str, parcel: Parcel,
                selection: SlotSelectionPolicy | None = None) -> Reservation:
        """Called before the van leaves the depot: hold a compartment for this parcel."""
        self.sweep()
        locker = self._lockers[locker_id]
        policy = selection or self._selection
        if not any(parcel.dimensions.fits_in(size.dimensions) for size in SlotSize):
            raise ParcelTooLargeError(
                f"{parcel.parcel_id} ({parcel.dimensions}) exceeds every compartment size"
            )
        with locker.lock:
            slot = policy.choose(locker.slots.values(), parcel)
            reservation = Reservation(
                reservation_id=f"res-{next(self._ids):04d}",
                parcel=parcel,
                locker_id=locker_id,
                slot_id=slot.slot_id,
                state=ReservationState.RESERVED,
                reserve_expires_at=self._clock() + self._reserve_ttl,
            )
            slot.state = SlotState.RESERVED
            slot.reservation_id = reservation.reservation_id
        with self._registry_lock:
            self._reservations[reservation.reservation_id] = reservation
        return reservation

    def stock(self, reservation_id: str) -> str:
        """The courier shuts the door. Returns the plaintext code, which is never stored."""
        self.sweep()
        with self._registry_lock:
            reservation = self._reservations[reservation_id]
        if reservation.state is ReservationState.EXPIRED:
            raise ReservationExpiredError(f"{reservation_id} lapsed before delivery")
        self._require(reservation, ReservationState.RESERVED)
        locker = self._lockers[reservation.locker_id]
        with locker.lock:
            slot = locker.slots[reservation.slot_id]
            code, record = self._issuer.issue()
            slot.state = SlotState.OCCUPIED
            reservation.state = ReservationState.STOCKED
            reservation.code = record
            reservation.pickup_expires_at = self._clock() + self._retention.seconds_for(
                slot, reservation.parcel
            )
        return code

    # -- customer side -----------------------------------------------------

    def collect(self, locker_id: str, reservation_id: str, code: str) -> Slot:
        """Open the door. Wrong codes are counted; three of them lock the compartment."""
        self.sweep()
        with self._registry_lock:
            reservation = self._reservations[reservation_id]
        if reservation.state is ReservationState.EXPIRED:
            raise ReservationExpiredError(f"{reservation_id} was returned to the courier")
        self._require(reservation, ReservationState.STOCKED)
        if reservation.locker_id != locker_id:
            raise InvalidCodeError(f"{reservation_id} is not at {locker_id}")
        assert reservation.code is not None
        locker = self._lockers[locker_id]
        with locker.lock:
            if not reservation.code.verify(code):
                raise InvalidCodeError(
                    f"wrong code ({reservation.code.attempts}/{PickupCode.MAX_ATTEMPTS} attempts)"
                )
            slot = locker.slots[reservation.slot_id]
            reservation.state = ReservationState.COLLECTED
            return self._release(locker, slot)

    def reissue_code(self, reservation_id: str) -> str:
        """The support path after a lockout, and the only way to clear the attempt counter."""
        with self._registry_lock:
            reservation = self._reservations[reservation_id]
        self._require(reservation, ReservationState.STOCKED)
        code, record = self._issuer.issue()
        reservation.code = record
        return code

    def cancel(self, reservation_id: str) -> Reservation:
        with self._registry_lock:
            reservation = self._reservations[reservation_id]
            if not reservation.holds_slot:
                raise InvalidTransitionError(f"cannot cancel a {reservation.state.value} reservation")
            reservation.state = ReservationState.CANCELLED
        locker = self._lockers[reservation.locker_id]
        with locker.lock:
            self._release(locker, locker.slots[reservation.slot_id])
        return reservation

    # -- sweeps ------------------------------------------------------------

    def sweep(self) -> tuple[list[Reservation], list[Reservation]]:
        """Two different expiries, one pass.

        A reservation the courier never filled simply frees the compartment. A parcel nobody
        collected also frees it, but the parcel becomes physical work for a human — it is
        flagged for return rather than silently forgotten.
        """
        now = self._clock()
        lapsed: list[Reservation] = []
        uncollected: list[Reservation] = []
        with self._registry_lock:
            for reservation in self._reservations.values():
                if (reservation.state is ReservationState.RESERVED
                        and reservation.reserve_expires_at <= now):
                    reservation.state = ReservationState.EXPIRED
                    lapsed.append(reservation)
                elif (reservation.state is ReservationState.STOCKED
                      and reservation.pickup_expires_at is not None
                      and reservation.pickup_expires_at <= now):
                    reservation.state = ReservationState.EXPIRED
                    uncollected.append(reservation)
        for reservation in lapsed + uncollected:
            locker = self._lockers[reservation.locker_id]
            with locker.lock:
                self._release(locker, locker.slots[reservation.slot_id])
        return lapsed, uncollected

    def mark_returned(self, reservation_id: str) -> Reservation:
        """A courier physically removes an uncollected parcel and scans it out."""
        with self._registry_lock:
            reservation = self._reservations[reservation_id]
            if reservation.state is not ReservationState.EXPIRED:
                raise InvalidTransitionError(f"{reservation_id} is {reservation.state.value}")
            reservation.state = ReservationState.RETURNED
            return reservation

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _require(reservation: Reservation, expected: ReservationState) -> None:
        if reservation.state is not expected:
            raise InvalidTransitionError(
                f"{reservation.reservation_id} is {reservation.state.value}, "
                f"expected {expected.value}"
            )

    @staticmethod
    def _release(locker: Locker, slot: Slot) -> Slot:
        if slot.state is not SlotState.OUT_OF_SERVICE:
            slot.state = SlotState.FREE
            slot.reservation_id = None
        return slot


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def build_locker() -> Locker:
    return Locker("LKR-KINGS-X", "12 Station Rd", [
        Slot("A1", SlotSize.SMALL, shelf_height_cm=20),
        Slot("A2", SlotSize.SMALL, shelf_height_cm=90),
        Slot("B1", SlotSize.MEDIUM, shelf_height_cm=120),
        Slot("C1", SlotSize.LARGE, shelf_height_cm=60),
    ])


def demo() -> None:
    fake_now = [0.0]
    network = LockerNetwork(
        clock=lambda: fake_now[0],
        retention=SizeAwareRetention(base_seconds=1_000.0, shrink=0.5),
        reserve_ttl=300.0,
        issuer=CodeIssuer(random.Random(42)),
    )
    locker = network.install(build_locker())
    print(f"{locker.locker_id}: {locker.inventory()}")

    book = Parcel("PKG-1", Dimensions(24, 18, 3), "ana", "+44700900001")
    kettle = Parcel("PKG-2", Dimensions(28, 24, 34), "bo", "+44700900002")
    pushchair = Parcel("PKG-3", Dimensions(85, 40, 35), "cy", "+44700900003")

    # Best fit: a paperback takes a small compartment, not the large one.
    first = network.reserve(locker.locker_id, book)
    print(f"{first.parcel.parcel_id} {book.dimensions} -> {first.slot_id} "
          f"({locker.slots[first.slot_id].size.name})")
    assert locker.slots[first.slot_id].size is SlotSize.SMALL

    # Rotation is free: 28x24x34 does not fit a 45x35x25 medium as given, but turned on its
    # side it does — sorted axes (24,28,34) vs (25,35,45).
    assert not kettle.dimensions.fits_in(SlotSize.SMALL.dimensions)
    second = network.reserve(locker.locker_id, kettle)
    print(f"{second.parcel.parcel_id} {kettle.dimensions} rotates into {second.slot_id} "
          f"({locker.slots[second.slot_id].size.name}), not the large one")
    assert locker.slots[second.slot_id].size is SlotSize.MEDIUM

    try:
        network.reserve(locker.locker_id, pushchair)
    except NoSlotAvailableError as exc:
        print(f"pushchair refused at this bank: {exc}")
    else:  # pragma: no cover
        raise AssertionError("85cm does not fit a 60cm large compartment")

    lorry = Parcel("PKG-4", Dimensions(120, 80, 70), "dee", "+44700900004")
    try:
        network.reserve(locker.locker_id, lorry)
    except ParcelTooLargeError as exc:
        print(f"and this one fits no locker anywhere: {exc}")

    # When the smalls are gone, a small parcel takes the next size up.
    envelope = Parcel("PKG-5", Dimensions(20, 15, 2), "eli", "+44700900005")
    third = network.reserve(locker.locker_id, envelope)
    fourth_parcel = Parcel("PKG-6", Dimensions(22, 16, 4), "fay", "+44700900006")
    fourth = network.reserve(locker.locker_id, fourth_parcel)
    print(f"smalls exhausted: {third.parcel.parcel_id}->{third.slot_id}, "
          f"{fourth.parcel.parcel_id}->{fourth.slot_id} (upgraded to "
          f"{locker.slots[fourth.slot_id].size.name})")
    assert third.slot_id == "A2" and locker.slots[fourth.slot_id].size is SlotSize.LARGE
    assert locker.free_slots() == []

    # Accessibility is a different ranking over the same fitting rule.
    network.cancel(third.reservation_id)
    accessible = network.reserve(locker.locker_id, envelope, selection=AccessibleFirstSlot())
    print(f"AccessibleFirstSlot puts the envelope in {accessible.slot_id} "
          f"(shelf {locker.slots[accessible.slot_id].shelf_height_cm}cm)")
    assert locker.slots[accessible.slot_id].accessible

    # The courier drops the parcel and a code goes out to the customer.
    code = network.stock(first.reservation_id)
    print(f"{first.reservation_id} stocked; a {len(code)}-digit code was texted to ana "
          f"(stored only as a salted hash)")
    assert first.code is not None and len(code) == 6

    try:
        network.collect(locker.locker_id, first.reservation_id, "000000")
    except InvalidCodeError as exc:
        print(f"wrong code: {exc}")
    network.collect(locker.locker_id, first.reservation_id, code)
    print(f"correct code opened {first.slot_id}; compartment is {locker.slots[first.slot_id].state.value}")
    assert first.state is ReservationState.COLLECTED and locker.slots["A1"].is_free

    # Three misses lock the keypad for that compartment until support re-issues.
    second_code = network.stock(second.reservation_id)
    for attempt in ("111111", "222222", "333333"):
        try:
            network.collect(locker.locker_id, second.reservation_id, attempt)
        except InvalidCodeError:
            pass
    try:
        network.collect(locker.locker_id, second.reservation_id, second_code)
    except CodeLockedError as exc:
        print(f"brute force stopped: {exc}")
    else:  # pragma: no cover
        raise AssertionError("three wrong codes must lock the compartment")
    fresh = network.reissue_code(second.reservation_id)
    network.collect(locker.locker_id, second.reservation_id, fresh)
    print(f"support re-issued a code and {second.parcel.recipient} collected {second.slot_id}")
    assert second.state is ReservationState.COLLECTED

    # Two clocks, two sweeps. The large compartment expires first under SizeAwareRetention.
    big_code = network.stock(fourth.reservation_id)
    assert fourth.pickup_expires_at is not None
    print(f"large compartment retention: {fourth.pickup_expires_at - fake_now[0]:.0f}s "
          f"(a small one would get 1000s)")
    assert fourth.pickup_expires_at - fake_now[0] == 250.0

    fake_now[0] += 301.0
    lapsed, uncollected = network.sweep()
    print(f"sweep: {[r.reservation_id for r in lapsed]} never delivered, "
          f"{[r.reservation_id for r in uncollected]} never collected")
    assert accessible in lapsed and fourth in uncollected
    assert locker.slots[fourth.slot_id].is_free, "an uncollected parcel still frees the box"

    try:
        network.collect(locker.locker_id, fourth.reservation_id, big_code)
    except ReservationExpiredError as exc:
        print(f"collecting after expiry fails: {exc}")
    network.mark_returned(fourth.reservation_id)
    print(f"{fourth.reservation_id} handed back to the courier: {fourth.state.value}")
    assert fourth.state is ReservationState.RETURNED

    network.take_out_of_service(locker.locker_id, "C1")
    print(f"C1 out of service; free inventory now {locker.inventory()}")
    assert "LARGE" not in locker.inventory()
    microwave = Parcel("PKG-7", Dimensions(50, 45, 30), "gus", "+44700900007")
    try:
        network.reserve(locker.locker_id, microwave)
    except NoSlotAvailableError as exc:
        print(f"with the only large compartment down, the microwave has nowhere to go: {exc}")
    else:  # pragma: no cover
        raise AssertionError("50x45x30 needs a large compartment and C1 is out of service")
    print("all invariants held")


if __name__ == "__main__":
    demo()
