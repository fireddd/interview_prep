"""Extension 2 (Senior) — branches, and copies that are in transit between them.

What this adds
--------------
``BranchNetwork``: an overlay on one ``Library`` that gives every ``Copy`` a home branch and moves
copies between branches. The whole point is the third state a copy can be in: **in transit**, where
it counts towards neither branch's shelf. A patron at the destination cannot borrow it yet; a
patron at the origin can no longer borrow it at all.

Two pieces of new state, both owned by the overlay, never by the core:

* ``_branch_of``: barcode -> branch name.
* ``_transfers``: an in-transit ledger, keyed by transfer id, with a small state machine
  (IN_TRANSIT -> DELIVERED | CANCELLED).

Three places it collides with existing invariants, and how each is resolved:

1. *A copy in transit must not be lendable.* Rather than inventing a status the core does not
   know, transit parks the copy as ``CopyStatus.HELD`` with ``held_for="TRANSIT:<id>"``. No member
   has that id, so ``Library._claim_copy`` already refuses it and ``Catalog.available_count``
   already excludes it. The core's own vocabulary was sufficient; we only had to speak it.
2. *``Library.place_hold`` refuses while any copy is available anywhere.* That is now the right
   rule for the wrong reason: a copy on the far branch's shelf is genuinely available to somebody.
   ``serve()`` therefore tries lend -> transfer -> hold in that order, and by the time it reaches
   ``place_hold`` the remote copy has been parked, so the core's precondition is honestly met.
3. *``Library._claim_copy`` hands out the first available copy of the title, wherever it sits.*
   ``borrow_at`` masks foreign shelves for the duration of the call: every copy available at
   another branch is flipped to HELD, the borrow runs, and the mask is lifted in a ``finally``.
   The mask is not a lie — from the counter at branch *south*, a copy sitting at *north* really is
   not on the shelf. Masking just makes the core agree with the patron.

Client-contract delta
---------------------
Additive. ``Library``, ``Catalog``, ``HoldQueue`` are untouched and every existing call still
behaves identically; a program that ignores ``BranchNetwork`` sees the single-branch library it
always had. New obligations for callers who *do* opt in:

* Copies must be stocked through ``network.stock(branch, isbn, barcode)`` instead of
  ``catalog.add_copy``, otherwise the copy has no home and ``branch_of`` raises.
* Borrowing should go through ``serve``/``borrow_at`` rather than ``library.borrow``, or the
  branch guarantee is not enforced (``library.borrow`` remains correct, just branch-blind).
* ``deliver`` must be called for a transfer to complete; nothing happens on a timer. An
  earmarked transfer hands the arriving copy to the member it was opened for and leaves the hold
  queue alone — the requester queued *before* those holds existed, and stealing their copy on
  arrival would punish them for the shipping time.
"""

from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass
from enum import Enum

from solution import (
    Catalog,
    Copy,
    CopyStatus,
    DAY,
    FakeClock,
    InboxNotifier,
    Library,
    LibraryError,
    Loan,
    Member,
    NoCopyAvailableError,
    Notifier,
    Title,
)

# ---------------------------------------------------------------------------
# New error and value objects
# ---------------------------------------------------------------------------


class TransferError(LibraryError):
    """Raised when a copy cannot legally leave, or arrive at, a branch."""


class UnknownBranchError(LibraryError):
    """Raised for a branch that was never opened, or a copy that was never stocked."""


class TransferStatus(Enum):
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class Transfer:
    transfer_id: str
    barcode: str
    isbn: str
    origin: str
    destination: str
    requested_at: float
    for_member: str | None = None
    settled_at: float | None = None
    status: TransferStatus = TransferStatus.IN_TRANSIT


@dataclass(frozen=True, slots=True)
class ServeResult:
    """What the counter did for a patron who asked for a title at a branch."""

    outcome: str  # "lent" | "transfer_opened" | "queued"
    loan: Loan | None = None
    transfer: Transfer | None = None
    hold_position: int | None = None


# ---------------------------------------------------------------------------
# The overlay
# ---------------------------------------------------------------------------


class BranchNetwork:
    """Branch ownership and inter-branch transfers, composed around an untouched ``Library``."""

    TRANSIT_PREFIX = "TRANSIT:"
    MASK_PREFIX = "MASK:"

    def __init__(self, library: Library, notifier: Notifier | None = None) -> None:
        self._library = library
        self._catalog: Catalog = library.catalog
        self._notifier = notifier
        self._branches: set[str] = set()
        self._branch_of: dict[str, str] = {}
        self._transfers: dict[str, Transfer] = {}
        self._transit_of: dict[str, str] = {}  # barcode -> transfer_id, only while IN_TRANSIT
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    # -- setup -------------------------------------------------------------
    def open_branch(self, name: str) -> str:
        with self._lock:
            self._branches.add(name)
            return name

    def stock(self, branch: str, isbn: str, barcode: str) -> Copy:
        """Catalogue a copy and give it a home shelf in one step."""
        with self._lock:
            self._require_branch(branch)
            copy = self._catalog.add_copy(isbn, barcode)
            self._branch_of[barcode] = branch
            return copy

    # -- queries -----------------------------------------------------------
    def branch_of(self, barcode: str) -> str:
        try:
            return self._branch_of[barcode]
        except KeyError:
            raise UnknownBranchError(f"copy {barcode!r} was never stocked at a branch") from None

    def available_at(self, branch: str, isbn: str) -> int:
        """Copies of this title physically on this branch's shelf right now.

        In-transit copies are HELD, so they fall out of this count for both branches at once —
        which is the whole reason transit is modelled instead of being a straight reassignment.
        """
        with self._lock:
            self._require_branch(branch)
            return sum(
                1
                for c in self._catalog.copies_of(isbn)
                if c.status is CopyStatus.AVAILABLE and self._branch_of.get(c.barcode) == branch
            )

    def in_transit(self, isbn: str | None = None) -> list[Transfer]:
        with self._lock:
            return [
                t
                for t in self._transfers.values()
                if t.status is TransferStatus.IN_TRANSIT and (isbn is None or t.isbn == isbn)
            ]

    def transfer(self, transfer_id: str) -> Transfer:
        with self._lock:
            return self._transfers[transfer_id]

    def audit(self, isbn: str) -> dict[str, object]:
        """Every copy of a title, bucketed. The buckets must sum to the total — that is the invariant."""
        with self._lock:
            copies = self._catalog.copies_of(isbn)
            shelf = {b: self.available_at(b, isbn) for b in sorted(self._branches)}
            transit = sum(1 for c in copies if c.barcode in self._transit_of)
            on_loan = sum(1 for c in copies if c.status is CopyStatus.ON_LOAN)
            reserved = sum(
                1
                for c in copies
                if c.status is CopyStatus.HELD and c.barcode not in self._transit_of
            )
            lost = sum(1 for c in copies if c.status is CopyStatus.LOST)
            total = len(copies)
            counted = sum(shelf.values()) + transit + on_loan + reserved + lost
            if counted != total:
                raise AssertionError(f"copy accounting for {isbn}: {counted} bucketed vs {total} catalogued")
            return {"shelf": shelf, "in_transit": transit, "on_loan": on_loan,
                    "reserved": reserved, "lost": lost, "total": total}

    # -- transfers ---------------------------------------------------------
    def request_transfer(
        self, barcode: str, to_branch: str, *, for_member: str | None = None, now: float | None = None
    ) -> Transfer:
        """Take a copy off its origin shelf and put it on the road. It belongs to nobody until it lands."""
        with self._lock:
            self._require_branch(to_branch)
            origin = self.branch_of(barcode)
            copy = self._catalog.copy(barcode)
            if barcode in self._transit_of:
                raise TransferError(f"{barcode} is already in transit ({self._transit_of[barcode]})")
            if origin == to_branch:
                raise TransferError(f"{barcode} is already at {to_branch}")
            if copy.status is not CopyStatus.AVAILABLE:
                raise TransferError(
                    f"cannot ship {barcode}: it is {copy.status.value}"
                    + (f" for {copy.held_for}" if copy.held_for else "")
                )
            transfer = Transfer(
                transfer_id=f"TR-{next(self._ids):03d}",
                barcode=barcode,
                isbn=copy.isbn,
                origin=origin,
                destination=to_branch,
                requested_at=self._now(now),
                for_member=for_member,
            )
            # Park it in the core's own vocabulary: HELD for an id no member can ever have.
            copy.status = CopyStatus.HELD
            copy.held_for = f"{self.TRANSIT_PREFIX}{transfer.transfer_id}"
            self._transfers[transfer.transfer_id] = transfer
            self._transit_of[barcode] = transfer.transfer_id
            if for_member is not None:
                self._announce(for_member, f"copy {barcode} is on its way to {to_branch} for you")
            return transfer

    def deliver(self, transfer_id: str, now: float | None = None) -> Transfer:
        """The van arrives. The copy joins the destination shelf, or the person it was sent for."""
        with self._lock:
            transfer = self._require_transit(transfer_id, "deliver")
            copy = self._catalog.copy(transfer.barcode)
            self._branch_of[transfer.barcode] = transfer.destination
            del self._transit_of[transfer.barcode]
            transfer.status = TransferStatus.DELIVERED
            transfer.settled_at = self._now(now)

            if transfer.for_member is not None:
                # Earmarked: the requester asked before these holds existed. Shipping time is not
                # their fault, so arrival honours the earmark and leaves the queue untouched.
                copy.status = CopyStatus.HELD
                copy.held_for = transfer.for_member
                self._announce(
                    transfer.for_member,
                    f"copy {copy.barcode} has arrived at {transfer.destination} and is ready for pickup",
                )
                return transfer

            # Not earmarked: arrival is just another moment when a copy becomes shelf-able, so it
            # obeys the core's rule — the queue is consulted before the shelf.
            copy.status = CopyStatus.AVAILABLE
            copy.held_for = None
            hold = self._library.holds.pop_next(copy.isbn)
            if hold is not None:
                copy.status = CopyStatus.HELD
                copy.held_for = hold.member_id
                title = self._catalog.title(copy.isbn)
                self._announce(hold.member_id, f"'{title.name}' arrived at {transfer.destination} and is ready")
            return transfer

    def cancel_transfer(self, transfer_id: str, now: float | None = None) -> Transfer:
        """The van turns around. The copy goes back on the origin shelf, unreserved."""
        with self._lock:
            transfer = self._require_transit(transfer_id, "cancel")
            copy = self._catalog.copy(transfer.barcode)
            copy.status = CopyStatus.AVAILABLE
            copy.held_for = None
            del self._transit_of[transfer.barcode]
            transfer.status = TransferStatus.CANCELLED
            transfer.settled_at = self._now(now)
            if transfer.for_member is not None:
                self._announce(transfer.for_member, f"transfer {transfer_id} was cancelled")
            return transfer

    # -- lending -----------------------------------------------------------
    def borrow_at(self, branch: str, member_id: str, isbn: str) -> Loan:
        """Borrow, but only from this branch's shelf (or a copy already held for this member)."""
        with self._lock:
            self._require_branch(branch)
            masked = self._mask_foreign_shelves(branch, isbn)
            try:
                loan = self._library.borrow(member_id, isbn)
            finally:
                self._unmask(masked)
            return loan

    def serve(self, branch: str, member_id: str, isbn: str, now: float | None = None) -> ServeResult:
        """What a counter clerk does: lend it, ship it, or queue for it — in that order."""
        with self._lock:
            self._require_branch(branch)
            self._catalog.title(isbn)
            if self.available_at(branch, isbn) > 0:
                return ServeResult("lent", loan=self.borrow_at(branch, member_id, isbn))
            source = self._first_available_elsewhere(branch, isbn)
            if source is not None:
                transfer = self.request_transfer(source.barcode, branch, for_member=member_id, now=now)
                return ServeResult("transfer_opened", transfer=transfer)
            return ServeResult("queued", hold_position=self._library.place_hold(member_id, isbn))

    # -- internals ---------------------------------------------------------
    def _mask_foreign_shelves(self, branch: str, isbn: str) -> list[Copy]:
        masked: list[Copy] = []
        for copy in self._catalog.copies_of(isbn):
            if copy.status is CopyStatus.AVAILABLE and self._branch_of.get(copy.barcode) != branch:
                copy.status = CopyStatus.HELD
                copy.held_for = f"{self.MASK_PREFIX}{branch}"
                masked.append(copy)
        return masked

    @staticmethod
    def _unmask(masked: list[Copy]) -> None:
        for copy in masked:
            copy.status = CopyStatus.AVAILABLE
            copy.held_for = None

    def _first_available_elsewhere(self, branch: str, isbn: str) -> Copy | None:
        for copy in self._catalog.copies_of(isbn):
            if copy.status is CopyStatus.AVAILABLE and self._branch_of.get(copy.barcode) != branch:
                return copy
        return None

    def _require_branch(self, branch: str) -> None:
        if branch not in self._branches:
            raise UnknownBranchError(f"no branch {branch!r}")

    def _require_transit(self, transfer_id: str, action: str) -> Transfer:
        transfer = self._transfers.get(transfer_id)
        if transfer is None:
            raise TransferError(f"no transfer {transfer_id!r}")
        if transfer.status is not TransferStatus.IN_TRANSIT:
            raise TransferError(f"cannot {action} {transfer_id}: status is {transfer.status.value}")
        return transfer

    @staticmethod
    def _now(now: float | None) -> float:
        return 0.0 if now is None else now

    def _announce(self, member_id: str, message: str) -> None:
        if self._notifier is not None:
            self._notifier.notify(member_id, message)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock = FakeClock()
    catalog = Catalog()
    catalog.add_title(Title("978-0", "Designing Data-Intensive Applications", "Kleppmann"))

    library = Library(catalog, clock=clock)
    inbox = InboxNotifier()
    library.subscribe(inbox)
    network = BranchNetwork(library, notifier=inbox)
    network.open_branch("north")
    network.open_branch("south")

    network.stock("north", "978-0", "DDIA-A")
    network.stock("north", "978-0", "DDIA-C")
    network.stock("south", "978-0", "DDIA-B")
    for who in ("M-1", "M-2", "M-3", "M-4"):
        library.register(Member(who, f"Member {who}"))

    assert network.audit("978-0") == {
        "shelf": {"north": 2, "south": 1}, "in_transit": 0, "on_loan": 0,
        "reserved": 0, "lost": 0, "total": 3,
    }, network.audit("978-0")
    print(f"stocked 3 copies: {network.audit('978-0')['shelf']}")

    # --- a copy in transit belongs to neither shelf ------------------------------------------
    trip = network.request_transfer("DDIA-C", "south", now=clock())
    assert network.available_at("north", "978-0") == 1, network.available_at("north", "978-0")
    assert network.available_at("south", "978-0") == 1, network.available_at("south", "978-0")
    assert catalog.available_count("978-0") == 2, catalog.available_count("978-0")
    assert network.audit("978-0")["in_transit"] == 1, network.audit("978-0")
    print(f"{trip.transfer_id}: DDIA-C left north for south — counted by neither ({network.audit('978-0')['shelf']})")

    reverted = network.cancel_transfer(trip.transfer_id, now=clock())
    assert reverted.status is TransferStatus.CANCELLED, reverted.status
    assert network.branch_of("DDIA-C") == "north", network.branch_of("DDIA-C")
    assert network.available_at("north", "978-0") == 2, network.available_at("north", "978-0")
    try:
        network.deliver(trip.transfer_id)
        raise AssertionError("a cancelled transfer must not deliver")
    except TransferError as exc:
        print(f"cancelled trip cannot land: {exc}")
    try:
        network.request_transfer("DDIA-C", "north")
        raise AssertionError("shipping a copy to the branch it already sits at should fail")
    except TransferError as exc:
        print(f"refused (redundant leg): {exc}")

    # --- borrowing is branch-local ------------------------------------------------------------
    local = network.serve("south", "M-1", "978-0")
    assert local.outcome == "lent" and local.loan is not None, local
    assert local.loan.barcode == "DDIA-B", f"south must lend its own copy, got {local.loan.barcode}"
    assert network.available_at("north", "978-0") == 2, "the mask was lifted"
    assert network.available_at("south", "978-0") == 0, network.available_at("south", "978-0")
    print(f"M-1 walked into south and got {local.loan.barcode}, not one of north's two copies")

    # --- nothing local, so ship it ------------------------------------------------------------
    shipped = network.serve("south", "M-2", "978-0", now=clock())
    assert shipped.outcome == "transfer_opened" and shipped.transfer is not None, shipped
    assert shipped.transfer.origin == "north" and shipped.transfer.destination == "south", shipped.transfer
    assert shipped.transfer.for_member == "M-2", shipped.transfer.for_member

    shipped_again = network.serve("south", "M-3", "978-0", now=clock())
    assert shipped_again.outcome == "transfer_opened", shipped_again
    assert network.audit("978-0") == {
        "shelf": {"north": 0, "south": 0}, "in_transit": 2, "on_loan": 1,
        "reserved": 0, "lost": 0, "total": 3,
    }, network.audit("978-0")
    print("two copies on the road for M-2 and M-3; every shelf reads 0")

    # --- with both remote copies parked, the core's hold precondition is honestly met ----------
    queued = network.serve("south", "M-4", "978-0")
    assert queued.outcome == "queued" and queued.hold_position == 1, queued
    assert library.holds.depth("978-0") == 1, library.holds.depth("978-0")
    print(f"M-4 queued at position {queued.hold_position} — legal only because the road copies left the shelf")

    # --- guards --------------------------------------------------------------------------------
    for barcode, why in (("DDIA-B", "on loan"), ("DDIA-A", "already in transit")):
        try:
            network.request_transfer(barcode, "north")
            raise AssertionError(f"shipping a copy that is {why} should fail")
        except TransferError as exc:
            print(f"refused ({why}): {exc}")
    try:
        library.borrow("M-4", "978-0")
        raise AssertionError("an in-transit copy must not be lendable by the core either")
    except NoCopyAvailableError as exc:
        print(f"core refuses the road copies too: {exc}")

    # --- arrival honours the earmark, not the newer queue ---------------------------------------
    clock.advance_days(2)
    landed = network.deliver(shipped.transfer.transfer_id, now=clock())
    assert landed.status is TransferStatus.DELIVERED and landed.settled_at == 2 * DAY, landed
    assert network.branch_of("DDIA-A") == "south", network.branch_of("DDIA-A")
    arrived = catalog.copy("DDIA-A")
    assert arrived.status is CopyStatus.HELD and arrived.held_for == "M-2", arrived
    assert library.holds.position("978-0", "M-4") == 1, "M-4 keeps their place; the earmark is older"
    print(f"DDIA-A landed at south held for M-2; M-4 still position {library.holds.position('978-0', 'M-4')}")

    claimed = network.borrow_at("south", "M-2", "978-0")
    assert claimed.barcode == "DDIA-A", claimed.barcode
    assert network.available_at("south", "978-0") == 0, network.available_at("south", "978-0")

    network.deliver(shipped_again.transfer.transfer_id, now=clock())
    assert catalog.copy("DDIA-C").held_for == "M-3", catalog.copy("DDIA-C")
    assert network.branch_of("DDIA-C") == "south", network.branch_of("DDIA-C")

    # --- the core's own return path still runs untouched -----------------------------------------
    assert local.loan is not None
    returned, fine = library.return_copy(local.loan.loan_id)
    assert fine == 0.0 and returned.returned_at == 2 * DAY, (fine, returned.returned_at)
    handed_over = catalog.copy("DDIA-B")
    assert handed_over.status is CopyStatus.HELD and handed_over.held_for == "M-4", handed_over
    assert library.holds.depth("978-0") == 0, library.holds.depth("978-0")
    print("M-1 returned DDIA-B and the untouched core promoted M-4 off the queue")

    final = network.audit("978-0")
    assert final == {
        "shelf": {"north": 0, "south": 0}, "in_transit": 0, "on_loan": 1,
        "reserved": 2, "lost": 0, "total": 3,
    }, final
    assert len(network.in_transit("978-0")) == 0, network.in_transit("978-0")
    assert len(inbox.for_member("M-2")) == 2, inbox.for_member("M-2")
    print(f"final audit: {final}")

    print("extension 2 ok")


if __name__ == "__main__":
    main()
