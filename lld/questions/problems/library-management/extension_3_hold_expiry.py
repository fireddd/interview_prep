"""Extension 3 (Staff) — hold priority, pickup expiry, and the walk-in who is physically present.

What this adds
--------------
* ``PriorityHoldQueue``: a drop-in substitute for ``Library.holds``. Order is no longer arrival
  order. A tier bonus gives researchers a **head start**, not a rank: the bonus lapses after
  ``head_start_days``, after which the queue falls back to placement time. That is the
  anti-starvation rule — priority can delay you, it cannot bury you.
* ``HoldDesk``: reservations acquire a shelf life. A copy promoted to a named member must be
  collected within ``shelf_days`` or the reservation lapses, the copy is re-offered to the next
  member in priority order, and — if nobody is left — goes back on the shelf.
* ``HoldDesk.walk_in(..., override=...)``: a named, logged, compensated way to hand a live
  reservation to the person standing at the counter.

The tension
-----------
The core makes three promises. Once holds can expire and humans can stand at a desk, at most two
of them can hold at once:

  (A) *The queue is absolute.* ``_promote_next_hold`` — "a returned copy belongs to the queue
      before it belongs to the shelf" — and ``_claim_copy`` refusing every ``HELD`` copy that is
      not yours. Together: if you are next, the copy is yours, full stop.
  (B) *No copy leaves circulation indefinitely.* The core has no pickup deadline, so a member who
      places a hold and never comes back parks that copy in ``HELD`` forever. It is the abandoned
      shopping cart, and the README calls it out as the Staff-level tell.
  (C) *The person at the counter can be served.* A clerk facing a patron holding a book that has
      sat on the hold shelf for a fortnight cannot answer "the system says no" indefinitely.

(A) and (B) are in direct conflict: an absolute claim with no deadline is an indefinite claim.
(A) and (C) conflict the moment the reservation is stale but not yet reaped.

The resolution
--------------
Downgrade (A) from a guarantee about *copies* to a guarantee about *offers*, and pay for the
downgrade twice:

1. **Offer, not entitlement.** The new invariant is: *you are offered a copy in priority order, and
   it is yours if you collect it inside the shelf window.* (B) is bought outright — a reservation
   cannot outlive ``shelf_days``, so no copy is parked forever, and an abandoned hold is dropped
   rather than re-queued: you had your turn.
2. **Sweep before decide.** Expiry is lazy, never timer-driven, and every desk operation reaps
   lapsed reservations *before* it looks at the shelf. This is deliberate: it makes the walk-in win
   exactly when the reservation has genuinely lapsed and never one second earlier. Without an
   override, ``walk_in`` on a live reservation still raises ``NoCopyAvailableError`` — the README's
   hard case survives intact, and the returned copy still reaches the queue atomically inside the
   core's own lock, because ``PriorityHoldQueue`` substitutes *underneath* ``return_copy`` rather
   than racing it.
3. **Override as a compensated exception, not a hole.** Bumping needs a named authorizer, is
   written to an audit log, notifies the bumped member, and re-queues them with a boost that puts
   them first for the next copy — and if the walk-in turns out to be ineligible (blocked on fines,
   at their loan limit) the whole bump rolls back and the reservation is restored untouched. The
   library trades "never bumped" for "bumped at most once, then first in line", which is the only
   version of the rule a human at a desk can actually carry out.

What we deliberately did *not* do: silently shorten the promise by making ``_claim_copy`` prefer
walk-ins, or add a background expiry thread. The first makes the queue decorative again; the second
makes every test time-dependent.

Client-contract delta
---------------------
Breaking for callers who opt in, and the breaks are the point:

* ``library.holds`` is replaced by ``PriorityHoldQueue``. ``place_hold`` still returns an int, but
  it now means *priority rank at this instant*, not arrival index — and it can change under you as
  head starts lapse. Code that cached a position number is wrong.
* A hold can now be **lost**. ``place_hold`` no longer eventually yields a copy; it yields an offer
  with a deadline. Callers must surface ``shelf_days`` to members or they will be surprised.
* Returns and borrows must go through ``desk.return_copy`` / ``desk.checkout`` / ``desk.walk_in``.
  Calling ``library.return_copy`` directly still promotes correctly (the queue substitution is
  transparent) but the new reservation gets no deadline stamped until the next desk call
  reconciles it, so expiry is measured from the reconcile, not the promotion.
* ``walk_in`` may raise ``NoCopyAvailableError`` even when a physical copy is on the hold shelf.
  That is not a bug to route around; it is promise (A) still doing its job.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from solution import (
    Catalog,
    CopyStatus,
    DAY,
    FakeClock,
    FlatDailyFinePolicy,
    Hold,
    HoldError,
    HoldQueue,
    InboxNotifier,
    Library,
    Loan,
    Member,
    MemberBlockedError,
    NoCopyAvailableError,
    Notifier,
    Tier,
    Title,
)

_TIER_BONUS: dict[Tier, int] = {Tier.STANDARD: 0, Tier.RESEARCHER: 1}


# ---------------------------------------------------------------------------
# A queue that ranks instead of merely queueing
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _Entry:
    hold: Hold
    seq: int
    boost: int = 0  # compensation for a bumped member; dominates every other term


class PriorityHoldQueue(HoldQueue):
    """Substitutable for ``HoldQueue``: same five methods, different ordering.

    Every method that touches storage is overridden, so the base ``_queues`` mapping is never read
    or written and there is no split-brain state. ``Library`` calls ``place``, ``pop_next``,
    ``cancel``, ``position`` and ``depth`` and nothing else, so it cannot tell the difference —
    which is exactly what lets expiry and priority land without editing the core.
    """

    def __init__(self, clock, tier_of, head_start_days: int = 7) -> None:
        super().__init__()
        self._lines: dict[str, list[_Entry]] = {}
        self._clock = clock
        self._tier_of = tier_of
        self.head_start_days = head_start_days
        self._seq = 0

    # -- ordering ----------------------------------------------------------
    def _bonus(self, entry: _Entry, now: float) -> int:
        if entry.boost:
            return 10 * entry.boost
        age_days = (now - entry.hold.placed_at) / DAY
        if age_days >= self.head_start_days:
            return 0  # the head start has been spent; fall back to plain placement order
        return _TIER_BONUS.get(self._tier_of(entry.hold.member_id), 0)

    def _key(self, entry: _Entry, now: float) -> tuple[int, float, int]:
        return (-self._bonus(entry, now), entry.hold.placed_at, entry.seq)

    def _ordered(self, isbn: str) -> list[_Entry]:
        now = self._clock()
        return sorted(self._lines.get(isbn, ()), key=lambda e: self._key(e, now))

    # -- HoldQueue interface ------------------------------------------------
    def place(self, hold: Hold) -> int:
        line = self._lines.setdefault(hold.isbn, [])
        if any(e.hold.member_id == hold.member_id for e in line):
            raise HoldError(f"{hold.member_id} already holds a place in the queue for {hold.isbn}")
        self._seq += 1
        line.append(_Entry(hold, self._seq))
        return self.position(hold.isbn, hold.member_id) or len(line)

    def place_boosted(self, hold: Hold) -> int:
        """Re-queue a bumped member ahead of everyone. Their original ``placed_at`` is preserved."""
        line = self._lines.setdefault(hold.isbn, [])
        line[:] = [e for e in line if e.hold.member_id != hold.member_id]
        self._seq += 1
        line.append(_Entry(hold, self._seq, boost=1))
        return self.position(hold.isbn, hold.member_id) or 1

    def pop_next(self, isbn: str) -> Hold | None:
        ordered = self._ordered(isbn)
        if not ordered:
            return None
        winner = ordered[0]
        self._lines[isbn].remove(winner)
        return winner.hold

    def cancel(self, isbn: str, member_id: str) -> bool:
        line = self._lines.get(isbn)
        if not line:
            return False
        for entry in list(line):
            if entry.hold.member_id == member_id:
                line.remove(entry)
                return True
        return False

    def position(self, isbn: str, member_id: str) -> int | None:
        for index, entry in enumerate(self._ordered(isbn), start=1):
            if entry.hold.member_id == member_id:
                return index
        return None

    def depth(self, isbn: str) -> int:
        return len(self._lines.get(isbn, ()))

    def ranking(self, isbn: str) -> list[str]:
        return [e.hold.member_id for e in self._ordered(isbn)]

    def hold_of(self, isbn: str, member_id: str) -> Hold | None:
        for entry in self._lines.get(isbn, ()):
            if entry.hold.member_id == member_id:
                return entry.hold
        return None


# ---------------------------------------------------------------------------
# Reservations with a shelf life
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Reservation:
    barcode: str
    isbn: str
    member_id: str
    reserved_at: float
    expires_at: float


@dataclass(frozen=True, slots=True)
class DeskEvent:
    kind: str  # "reserved" | "expired" | "bumped" | "shelved" | "collected"
    at: float
    member_id: str
    barcode: str
    detail: str = ""


class HoldDesk:
    """The counter. Owns pickup deadlines and the awkward human cases; the core owns the loans."""

    def __init__(
        self,
        library: Library,
        clock,
        shelf_days: int = 3,
        head_start_days: int = 7,
        notifier: Notifier | None = None,
    ) -> None:
        self._library = library
        self._clock = clock
        self.shelf_days = shelf_days
        self._notifier = notifier
        self.queue = PriorityHoldQueue(clock, self._tier_of, head_start_days=head_start_days)
        library.holds = self.queue  # the substitution: the core keeps calling the same five methods
        self._reservations: dict[str, Reservation] = {}
        self._seen: set[str] = set()
        self.events: list[DeskEvent] = []
        self._lock = threading.RLock()

    def _tier_of(self, member_id: str) -> Tier:
        try:
            return self._library.member(member_id).tier
        except Exception:
            return Tier.STANDARD

    # -- queries -----------------------------------------------------------
    def reservation_for(self, barcode: str) -> Reservation | None:
        with self._lock:
            return self._reservations.get(barcode)

    def events_of(self, kind: str) -> list[DeskEvent]:
        return [e for e in self.events if e.kind == kind]

    # -- the operations ----------------------------------------------------
    def place_hold(self, member_id: str, isbn: str) -> int:
        with self._lock:
            self._seen.add(isbn)
            self.sweep()
            return self._library.place_hold(member_id, isbn)

    def return_copy(self, loan_id: str) -> tuple[Loan, float]:
        """Delegate to the untouched core, then stamp a deadline on whatever it just reserved."""
        with self._lock:
            self.sweep()
            loan, fine = self._library.return_copy(loan_id)
            self._seen.add(loan.isbn)
            self._reconcile(loan.isbn)
            return loan, fine

    def checkout(self, member_id: str, isbn: str) -> Loan:
        with self._lock:
            self._seen.add(isbn)
            self.sweep()
            loan = self._library.borrow(member_id, isbn)
            reservation = self._reservations.pop(loan.barcode, None)
            if reservation is not None and reservation.member_id == member_id:
                self._log("collected", member_id, loan.barcode)
            return loan

    def walk_in(self, member_id: str, isbn: str, *, override: str | None = None) -> Loan:
        """Serve the person at the counter. Only an authorised override touches a live reservation."""
        with self._lock:
            self._seen.add(isbn)
            self.sweep()
            try:
                return self.checkout(member_id, isbn)
            except NoCopyAvailableError:
                if override is None:
                    raise  # promise (A) intact: a live reservation outranks a walk-in
                victim = self._bumpable(isbn)
                if victim is None:
                    raise  # nothing live to bump — the shelf is genuinely empty
            return self._bump(victim, member_id, override)

    def sweep(self, now: float | None = None) -> list[Reservation]:
        """Reap every lapsed reservation and re-offer the copy. Idempotent; called before every decision."""
        with self._lock:
            at = self._clock() if now is None else now
            lapsed = [r for r in self._reservations.values() if at >= r.expires_at]
            for reservation in lapsed:
                del self._reservations[reservation.barcode]
                copy = self._library.catalog.copy(reservation.barcode)
                if copy.status is not CopyStatus.HELD or copy.held_for != reservation.member_id:
                    continue  # someone already collected or bumped it; nothing to reap
                copy.status = CopyStatus.AVAILABLE
                copy.held_for = None
                self._log("expired", reservation.member_id, copy.barcode,
                          f"not collected within {self.shelf_days} day(s)")
                self._announce(reservation.member_id,
                               f"your hold on copy {copy.barcode} lapsed; it went to the next member")
                # An abandoned hold is dropped, never re-queued. That is what stops one absent
                # member from cycling to the front forever and blocking the queue.
                self._offer(copy.isbn, at)
            return lapsed

    # -- internals ---------------------------------------------------------
    def _offer(self, isbn: str, at: float) -> None:
        """Hand a shelf-able copy to the next member in priority order, or leave it on the shelf."""
        copy = next(
            (c for c in self._library.catalog.copies_of(isbn) if c.status is CopyStatus.AVAILABLE),
            None,
        )
        if copy is None:
            return
        hold = self.queue.pop_next(isbn)
        if hold is None:
            self._log("shelved", "-", copy.barcode, "queue empty")
            return
        self._reserve(copy.barcode, isbn, hold.member_id, at)

    def _reserve(self, barcode: str, isbn: str, member_id: str, at: float) -> Reservation:
        copy = self._library.catalog.copy(barcode)
        copy.status = CopyStatus.HELD
        copy.held_for = member_id
        reservation = Reservation(barcode, isbn, member_id, at, at + self.shelf_days * DAY)
        self._reservations[barcode] = reservation
        self._log("reserved", member_id, barcode, f"collect by day {reservation.expires_at / DAY:.0f}")
        self._announce(
            member_id,
            f"copy {barcode} is on the hold shelf until day {reservation.expires_at / DAY:.0f}",
        )
        return reservation

    def _reconcile(self, isbn: str) -> None:
        """The core promotes without a deadline; give every unstamped reservation one."""
        at = self._clock()
        for copy in self._library.catalog.copies_of(isbn):
            if copy.status is CopyStatus.HELD and copy.held_for and copy.barcode not in self._reservations:
                self._reserve(copy.barcode, isbn, copy.held_for, at)

    def _bumpable(self, isbn: str) -> Reservation | None:
        """Bump the freshest reservation: the holder was notified most recently, so is least likely
        to already be on their way in."""
        live = [r for r in self._reservations.values() if r.isbn == isbn]
        return max(live, key=lambda r: r.reserved_at) if live else None

    def _bump(self, victim: Reservation, member_id: str, authorizer: str) -> Loan:
        copy = self._library.catalog.copy(victim.barcode)
        original = self.queue.hold_of(victim.isbn, victim.member_id)
        bumped_hold = original or Hold(victim.isbn, victim.member_id, victim.reserved_at)

        # Reassign the reservation to the walk-in, so the core's own "held for me" fast path in
        # _claim_copy hands over this exact copy without the queue-depth check rejecting them.
        del self._reservations[victim.barcode]
        copy.held_for = member_id
        self.queue.place_boosted(bumped_hold)
        try:
            loan = self._library.borrow(member_id, victim.isbn)
        except Exception:
            # The walk-in turned out to be ineligible. Nothing may be left half-done.
            copy.status = CopyStatus.HELD
            copy.held_for = victim.member_id
            self._reservations[victim.barcode] = victim
            self.queue.cancel(victim.isbn, victim.member_id)
            raise
        self._log("bumped", victim.member_id, victim.barcode, f"to {member_id} by {authorizer}")
        self._announce(
            victim.member_id,
            f"copy {victim.barcode} was released to a member at the counter by {authorizer}; "
            f"you are first for the next copy",
        )
        return loan

    def _log(self, kind: str, member_id: str, barcode: str, detail: str = "") -> None:
        self.events.append(DeskEvent(kind, self._clock(), member_id, barcode, detail))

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
    catalog.add_copy("978-0", "DDIA-A")  # exactly one copy — scarcity is the whole story

    library = Library(catalog, fine_policy=FlatDailyFinePolicy(per_day=5.0), clock=clock)
    inbox = InboxNotifier()
    library.subscribe(inbox)
    desk = HoldDesk(library, clock, shelf_days=3, head_start_days=7, notifier=inbox)
    assert library.holds is desk.queue, "the priority queue substitutes for the core's FIFO queue"

    library.register(Member("M-1", "Asha"))
    library.register(Member("M-2", "Ravi"))
    library.register(Member("M-3", "Nina", tier=Tier.RESEARCHER))
    library.register(Member("M-4", "Omar"))
    library.register(Member("M-5", "Priya", fines_due=500.0))

    asha = desk.checkout("M-1", "978-0")
    assert catalog.available_count("978-0") == 0, catalog.available_count("978-0")

    # --- priority is a head start, not a rank -------------------------------------------------
    assert desk.place_hold("M-2", "978-0") == 1, "Ravi is alone in the queue"
    clock.advance_days(1)
    assert desk.place_hold("M-3", "978-0") == 1, "the researcher's head start jumps the queue"
    assert desk.queue.ranking("978-0") == ["M-3", "M-2"], desk.queue.ranking("978-0")
    print(f"day 1 ranking {desk.queue.ranking('978-0')} — Nina's researcher head start outranks Ravi")

    clock.advance_days(4)  # day 5: Nina's hold is 4 days old, still inside the head start
    assert desk.queue.ranking("978-0") == ["M-3", "M-2"], desk.queue.ranking("978-0")

    clock.advance_days(4)  # day 9: Nina's hold is 8 days old, the head start is spent
    assert desk.queue.ranking("978-0") == ["M-2", "M-3"], desk.queue.ranking("978-0")
    assert desk.queue.position("978-0", "M-2") == 1, desk.queue.position("978-0", "M-2")
    print(f"day 9 ranking {desk.queue.ranking('978-0')} — head start lapsed, placement order returns")

    # --- the return still reaches the queue before the shelf ----------------------------------
    returned, fine = desk.return_copy(asha.loan_id)
    assert fine == 0.0 and returned.returned_at == 9 * DAY, (fine, returned.returned_at)
    copy = catalog.copy("DDIA-A")
    assert copy.status is CopyStatus.HELD and copy.held_for == "M-2", copy
    reservation = desk.reservation_for("DDIA-A")
    assert reservation is not None and reservation.expires_at == 12 * DAY, reservation
    assert desk.queue.ranking("978-0") == ["M-3"], desk.queue.ranking("978-0")
    print(f"returned copy went to Ravi with a deadline: collect by day {reservation.expires_at / DAY:.0f}")

    # --- the README's hard case, still refused --------------------------------------------------
    clock.advance_days(1)  # day 10, reservation still live
    assert desk.sweep() == [], "nothing has lapsed yet"
    try:
        desk.walk_in("M-4", "978-0")
        raise AssertionError("a walk-in must not take a live reservation")
    except NoCopyAvailableError as exc:
        print(f"walk-in refused while the reservation is live: {exc}")

    # --- an ineligible walk-in cannot bump, and the bump rolls back fully ------------------------
    try:
        desk.walk_in("M-5", "978-0", override="STAFF-9")
        raise AssertionError("a member blocked on fines must not bump anyone")
    except MemberBlockedError as exc:
        print(f"override refused for a blocked member: {exc}")
    assert copy.status is CopyStatus.HELD and copy.held_for == "M-2", copy
    assert desk.reservation_for("DDIA-A") is reservation, "the reservation survived the failed bump"
    assert desk.queue.ranking("978-0") == ["M-3"], desk.queue.ranking("978-0")
    assert desk.events_of("bumped") == [], desk.events_of("bumped")

    # --- an authorised bump: logged, notified, compensated ---------------------------------------
    omar = desk.walk_in("M-4", "978-0", override="STAFF-9")
    assert omar.barcode == "DDIA-A" and omar.member_id == "M-4", omar
    assert desk.reservation_for("DDIA-A") is None, desk.reservation_for("DDIA-A")
    bump = desk.events_of("bumped")
    assert len(bump) == 1 and bump[0].member_id == "M-2", bump
    assert bump[0].detail == "to M-4 by STAFF-9", bump[0].detail
    assert bump[0].at == 10 * DAY, bump[0].at
    assert desk.queue.ranking("978-0") == ["M-2", "M-3"], "Ravi is compensated to the front"
    assert any("released to a member at the counter" in m for m in inbox.for_member("M-2"))
    print(f"STAFF-9 bumped Ravi for the walk-in; Ravi is back at position "
          f"{desk.queue.position('978-0', 'M-2')} with a logged, notified compensation")

    # --- an abandoned hold does not block the queue forever ---------------------------------------
    clock.advance_days(1)  # day 11
    ravi_turn, _ = desk.return_copy(omar.loan_id)
    assert catalog.copy("DDIA-A").held_for == "M-2", catalog.copy("DDIA-A")
    ravi_reservation = desk.reservation_for("DDIA-A")
    assert ravi_reservation is not None and ravi_reservation.expires_at == 14 * DAY, ravi_reservation

    clock.advance_days(2)  # day 13: still inside Ravi's window
    assert desk.sweep() == [], "day 13 is still Ravi's"
    clock.advance_days(2)  # day 15: lapsed
    lapsed = desk.sweep()
    assert [r.member_id for r in lapsed] == ["M-2"], lapsed
    assert catalog.copy("DDIA-A").held_for == "M-3", "the copy moved on to Nina"
    nina_reservation = desk.reservation_for("DDIA-A")
    assert nina_reservation is not None and nina_reservation.expires_at == 18 * DAY, nina_reservation
    assert desk.queue.depth("978-0") == 0, "Ravi was dropped, not re-queued"
    assert [e.member_id for e in desk.events_of("expired")] == ["M-2"], desk.events_of("expired")
    print("Ravi never collected: his hold lapsed, was dropped rather than re-queued, and Nina got the copy")

    # --- and if nobody ever collects, the copy returns to circulation -------------------------------
    clock.advance_days(4)  # day 19: Nina's window has lapsed too, and the queue is empty
    walk_up = desk.checkout("M-4", "978-0")  # sweep-before-decide reaps Nina inside this very call
    assert walk_up.barcode == "DDIA-A" and walk_up.member_id == "M-4", walk_up
    assert [e.member_id for e in desk.events_of("expired")] == ["M-2", "M-3"], desk.events_of("expired")
    assert len(desk.events_of("shelved")) == 1, desk.events_of("shelved")
    assert desk.reservation_for("DDIA-A") is None, desk.reservation_for("DDIA-A")
    print("two abandoned holds later the copy is lending again — no reservation outlives its shelf window")

    # --- and the ordinary happy path is untouched: queue, offer, collect ---------------------------
    clock.advance_days(1)  # day 20
    assert desk.place_hold("M-2", "978-0") == 1, "Ravi may queue again on a fresh loan"
    desk.return_copy(walk_up.loan_id)
    assert desk.reservation_for("DDIA-A") is not None, "Ravi is offered the copy again"
    collected = desk.checkout("M-2", "978-0")
    assert collected.barcode == "DDIA-A" and collected.member_id == "M-2", collected
    assert desk.reservation_for("DDIA-A") is None, desk.reservation_for("DDIA-A")
    assert [e.member_id for e in desk.events_of("collected")] == ["M-2"], desk.events_of("collected")

    kinds = [e.kind for e in desk.events]
    assert kinds == ["reserved", "bumped", "reserved", "expired", "reserved",
                     "expired", "shelved", "reserved", "collected"], kinds
    print(f"audit trail: {kinds}")

    print("extension 3 ok")


if __name__ == "__main__":
    main()
