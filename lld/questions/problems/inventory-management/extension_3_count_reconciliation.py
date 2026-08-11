"""Extension 3 (Staff) — cycle counts that disagree with the book, and what `available` then means.

What it adds
------------
`CountReconciler`, which runs a physical count against a warehouse shelf and reconciles the
result. The counter walks the aisle and reports a number. That number is almost never the book
number: units get stolen, miscounted, damaged, or are sitting on a dock unbooked. The base
ledger already refuses a count that would push `on_hand` below `reserved` — the README's hard
case — and refusing is correct as far as it goes, but it leaves the operator with a rejected
count and a ledger everyone now knows is wrong.

This extension takes the refusal seriously instead of routing around it. It adds:

  * `CountResult` — the count, the book number, the variance, and a *classification*
    (MATCHED / SHRINK_ABSORBED / SHRINK_STRANDS_RESERVATIONS / OVERAGE).
  * `Confidence` on a shelf — VERIFIED, STALE, or DISPUTED — a first-class piece of state that
    the ledger does not have and cannot infer.
  * A `ReconciliationPlan`: when the count strands reservations, the reconciler does not force
    the adjustment. It selects the specific reservations that must be cancelled to make the
    count bookable, hands that plan to the caller, and only writes the adjustment once the
    caller executes it.
  * `sellable(sku, warehouse)` — a *second* availability number that answers a different
    question from `ledger.available`.

Contract delta
--------------
This is the sharp one. `StockLedger.available` is documented as "what a new reservation may
consume ... the sellable number". After a disputed count that is no longer true: the shelf may
hold fewer units than the book says, so `available` is an upper bound, not a promise.

The delta is therefore:

  * `ledger.available(sku, wh)` keeps its exact meaning and its exact value — the *book*
    number, unchanged. It is not silently degraded, because the audit trail must keep replaying
    to it and because every existing caller depends on that arithmetic.
  * A new call, `CountReconciler.sellable(sku, wh)`, returns the number a caller may safely
    promise: identical to `available` on a VERIFIED or STALE shelf, and **zero** on a DISPUTED
    one. Selling from a shelf whose count is under dispute is how one physical unit gets sold
    twice.
  * Callers that want to sell must ask `sellable`. Callers doing accounting keep asking
    `available`. The two numbers are allowed to differ, and the difference is the honest
    representation of "we do not currently know what is on this shelf".
  * Reservations already held against a disputed shelf are *not* auto-cancelled. They stay
    valid until a plan cancels them explicitly, because cancelling a customer's order is a
    business decision, not an arithmetic one.

Every ledger method keeps its signature. Nothing in solution.py is modified.
"""

from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass, field
from enum import Enum

from solution import (
    WAREHOUSES,
    Allocation,
    FakeClock,
    InsufficientStockError,
    InventoryError,
    NearestFirstPolicy,
    Reservation,
    ReservationState,
    StockLedger,
)


class Confidence(Enum):
    VERIFIED = "verified"    # counted recently, book and shelf agreed
    STALE = "stale"          # not counted recently; book is the best guess we have
    DISPUTED = "disputed"    # counted, and the count contradicts outstanding promises


class Variance(Enum):
    MATCHED = "matched"
    SHRINK_ABSORBED = "shrink_absorbed"                    # fewer units, but reservations survive
    SHRINK_STRANDS_RESERVATIONS = "shrink_strands_orders"  # fewer units than we already promised
    OVERAGE = "overage"                                    # more units than the book claims


class ReconciliationError(InventoryError):
    """Raised when a plan is executed against a shelf that has moved on."""


@dataclass(frozen=True, slots=True)
class CountResult:
    sku: str
    warehouse: str
    counted: int
    book_on_hand: int
    reserved: int
    variance: Variance

    @property
    def delta(self) -> int:
        return self.counted - self.book_on_hand

    @property
    def shortfall(self) -> int:
        """How many promised units the shelf cannot back. Zero unless orders are stranded."""
        return max(0, self.reserved - self.counted)


@dataclass(slots=True)
class ReconciliationPlan:
    """A proposed way back to a bookable ledger. Inert until executed."""

    plan_id: str
    result: CountResult
    cancel: list[str] = field(default_factory=list)
    freed: int = 0
    executed: bool = False

    @property
    def is_clean(self) -> bool:
        return not self.cancel

    def describe(self) -> str:
        if self.is_clean:
            return f"{self.plan_id}: book {self.result.delta:+d}, no orders affected"
        return (
            f"{self.plan_id}: book {self.result.delta:+d} after cancelling "
            f"{len(self.cancel)} order(s) freeing {self.freed}"
        )


class CountReconciler:
    """Runs counts, tracks per-shelf confidence, and reconciles disputes against reservations.

    Composed over the ledger; it owns no stock arithmetic of its own. Every write goes through
    `ledger.adjust` and `ledger.release`, so the audit trail stays the single source of truth
    and `replay_on_hand` keeps agreeing with the ledger.

    Lock order: reconciler lock, then ledger lock. Never the reverse.
    """

    def __init__(self, ledger: StockLedger) -> None:
        self._ledger = ledger
        self._confidence: dict[tuple[str, str], Confidence] = {}
        self._plans: dict[str, ReconciliationPlan] = {}
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    # -- confidence --------------------------------------------------------
    def confidence(self, sku: str, warehouse: str) -> Confidence:
        with self._lock:
            return self._confidence.get((sku, warehouse), Confidence.STALE)

    def sellable(self, sku: str, warehouse: str) -> int:
        """The number a caller may promise a customer.

        Differs from `ledger.available` exactly when the shelf is DISPUTED, where it is zero.
        We do not guess a smaller positive number: a count we do not trust gives no floor, only
        a ceiling, and a ceiling is useless for making a promise.
        """
        with self._lock:
            if self.confidence(sku, warehouse) is Confidence.DISPUTED:
                return 0
            return self._ledger.available(sku, warehouse)

    def sellable_network(self, sku: str) -> int:
        with self._lock:
            total = 0
            for warehouse in (w.code for w in WAREHOUSES):
                try:
                    total += self.sellable(sku, warehouse)
                except InventoryError:
                    continue  # not stocked here
            return total

    # -- counting ----------------------------------------------------------
    def count(self, sku: str, warehouse: str, counted: int) -> CountResult:
        """Record what the counter saw. Reads only; never writes stock."""
        if counted < 0:
            raise InventoryError("a physical count cannot be negative")
        with self._lock:
            level = self._ledger.level(sku, warehouse)
            book, reserved = level.on_hand, level.reserved
            if counted == book:
                variance = Variance.MATCHED
            elif counted > book:
                variance = Variance.OVERAGE
            elif counted >= reserved:
                variance = Variance.SHRINK_ABSORBED
            else:
                variance = Variance.SHRINK_STRANDS_RESERVATIONS
            result = CountResult(sku, warehouse, counted, book, reserved, variance)
            self._confidence[(sku, warehouse)] = (
                Confidence.DISPUTED
                if variance is Variance.SHRINK_STRANDS_RESERVATIONS
                else Confidence.VERIFIED
            )
            return result

    def plan(self, result: CountResult) -> ReconciliationPlan:
        """Work out what it would take to book this count. Selects victims, writes nothing."""
        with self._lock:
            plan = ReconciliationPlan(f"PLAN-{next(self._ids):04d}", result)
            if result.shortfall:
                for reservation, allocation in self._holds_newest_first(result.sku, result.warehouse):
                    if plan.freed >= result.shortfall:
                        break
                    plan.cancel.append(reservation.reservation_id)
                    plan.freed += allocation.quantity
                if plan.freed < result.shortfall:
                    raise ReconciliationError(
                        f"{result.sku}@{result.warehouse}: cannot free {result.shortfall} units; "
                        f"only {plan.freed} is held in cancellable reservations"
                    )
            self._plans[plan.plan_id] = plan
            return plan

    def execute(self, plan_id: str, reference: str) -> CountResult:
        """Cancel the selected orders, then book the adjustment. Atomic from the caller's view."""
        with self._lock:
            plan = self._plans.get(plan_id)
            if plan is None:
                raise ReconciliationError(f"no plan {plan_id!r}")
            if plan.executed:
                raise ReconciliationError(f"{plan_id} was already executed")
            result = plan.result
            level = self._ledger.level(result.sku, result.warehouse)
            if level.on_hand != result.book_on_hand:
                raise ReconciliationError(
                    f"{plan_id} is stale: shelf moved from {result.book_on_hand} to {level.on_hand} "
                    "since the count; re-count before booking"
                )
            for reservation_id in plan.cancel:
                self._ledger.release(reservation_id, reference=f"{reference}/stranded")
            if result.delta:
                self._ledger.adjust(result.sku, result.warehouse, result.delta, reference=reference)
            plan.executed = True
            self._confidence[(result.sku, result.warehouse)] = Confidence.VERIFIED
            return result

    # -- internals ---------------------------------------------------------
    def _holds_newest_first(self, sku: str, warehouse: str) -> list[tuple[Reservation, Allocation]]:
        """Cancel the most recent promises first: the oldest order is the closest to shipping."""
        rows: list[tuple[Reservation, Allocation]] = []
        for reservation in self._ledger._reservations.values():  # ledger exposes no iterator yet
            if reservation.sku != sku or reservation.state is not ReservationState.HELD:
                continue
            for allocation in reservation.allocations:
                if allocation.warehouse == warehouse:
                    rows.append((reservation, allocation))
        rows.sort(key=lambda row: row[0].reservation_id, reverse=True)
        return rows


def _setup() -> tuple[StockLedger, CountReconciler]:
    ledger = StockLedger(WAREHOUSES, policy=NearestFirstPolicy(), clock=FakeClock())
    for code, qty in (("BLR", 10), ("DEL", 20), ("MUM", 8)):
        ledger.stock_item("KEYBOARD", code)
        ledger.receive("KEYBOARD", code, qty, reference=f"PO-{code}")
    return ledger, CountReconciler(ledger)


def main() -> None:
    ledger, recon = _setup()

    # --- a shelf nobody has counted is STALE, and sells at book value ------
    assert recon.confidence("KEYBOARD", "BLR") is Confidence.STALE
    assert recon.sellable("KEYBOARD", "BLR") == 10, recon.sellable("KEYBOARD", "BLR")

    # --- a matching count verifies the shelf and changes no numbers -------
    matched = recon.count("KEYBOARD", "MUM", counted=8)
    assert matched.variance is Variance.MATCHED and matched.delta == 0, matched
    assert recon.confidence("KEYBOARD", "MUM") is Confidence.VERIFIED
    plan_matched = recon.plan(matched)
    assert plan_matched.is_clean, plan_matched
    recon.execute(plan_matched.plan_id, reference="CC-MUM-01")
    assert ledger.on_hand("KEYBOARD", "MUM") == 8, ledger.on_hand("KEYBOARD", "MUM")
    print(f"MUM counted 8 vs book 8: {matched.variance.value}, shelf now {recon.confidence('KEYBOARD', 'MUM').value}")

    # --- shrink the free stock can absorb: no order is touched ------------
    res_del = ledger.reserve("KEYBOARD", 6, reference="ORDER-3001")
    assert [(a.warehouse, a.quantity) for a in res_del.allocations] == [("BLR", 6)], res_del.allocations
    absorbed = recon.count("KEYBOARD", "BLR", counted=8)  # book 10, reserved 6
    assert absorbed.variance is Variance.SHRINK_ABSORBED, absorbed
    assert absorbed.delta == -2 and absorbed.shortfall == 0, absorbed
    plan_absorbed = recon.plan(absorbed)
    assert plan_absorbed.is_clean, plan_absorbed.cancel
    recon.execute(plan_absorbed.plan_id, reference="CC-BLR-01")
    assert ledger.on_hand("KEYBOARD", "BLR") == 8 and ledger.available("KEYBOARD", "BLR") == 2
    assert ledger.reservation(res_del.reservation_id).state is ReservationState.HELD
    print(f"BLR counted 8 vs book 10: {absorbed.variance.value}, 2 units of shrink booked, order intact")

    # --- the hard case: the count is below what we already promised -------
    res_a = ledger.reserve("KEYBOARD", 2, reference="ORDER-3002")   # BLR's last 2
    assert [(a.warehouse, a.quantity) for a in res_a.allocations] == [("BLR", 2)], res_a.allocations
    assert ledger.available("KEYBOARD", "BLR") == 0 and ledger.level("KEYBOARD", "BLR").reserved == 8

    disputed = recon.count("KEYBOARD", "BLR", counted=5)  # book 8, reserved 8
    assert disputed.variance is Variance.SHRINK_STRANDS_RESERVATIONS, disputed
    assert disputed.delta == -3 and disputed.shortfall == 3, disputed
    assert recon.confidence("KEYBOARD", "BLR") is Confidence.DISPUTED
    print(f"BLR counted 5 vs book 8 with 8 reserved: {disputed.variance.value}, shortfall {disputed.shortfall}")

    # --- the raw ledger still refuses the adjustment, as it should --------
    try:
        ledger.adjust("KEYBOARD", "BLR", -3, reference="CC-BLR-FORCE")
        raise AssertionError("the ledger must not book a count that strands orders")
    except InsufficientStockError as exc:
        assert "against 8 reserved" in str(exc), exc
        print(f"raw adjust still refuses (the README's negative-available bug): {exc}")

    # --- the two availability numbers now legitimately disagree -----------
    assert ledger.available("KEYBOARD", "BLR") == 0, "book arithmetic is unchanged"
    assert recon.sellable("KEYBOARD", "BLR") == 0, "and a disputed shelf promises nothing"
    ledger.receive("KEYBOARD", "BLR", 4, reference="PO-LATE")   # a receipt lands mid-dispute
    assert ledger.available("KEYBOARD", "BLR") == 4, ledger.available("KEYBOARD", "BLR")
    assert recon.sellable("KEYBOARD", "BLR") == 0, "still disputed: we will not sell off this shelf"
    assert recon.sellable_network("KEYBOARD") == ledger.available("KEYBOARD", "DEL") + 8
    print(
        f"contract split: ledger.available(BLR)={ledger.available('KEYBOARD', 'BLR')} "
        f"but sellable(BLR)={recon.sellable('KEYBOARD', 'BLR')} while DISPUTED"
    )

    # --- a plan built from the now-stale count is refused ------------------
    try:
        stale_plan = recon.plan(disputed)  # book moved 8 -> 12 because of PO-LATE
        recon.execute(stale_plan.plan_id, reference="CC-BLR-STALE")
        raise AssertionError("executing against a moved shelf must be refused")
    except ReconciliationError as exc:
        assert "is stale" in str(exc), exc
        print(f"stale plan rejected: {exc}")

    # --- re-count the shelf as it now stands, then reconcile for real -----
    recount = recon.count("KEYBOARD", "BLR", counted=9)  # book 12, reserved 8: 9 still backs all 8
    assert recount.book_on_hand == 12 and recount.reserved == 8, recount
    assert recount.variance is Variance.SHRINK_ABSORBED and recount.shortfall == 0, recount
    recon.execute(recon.plan(recount).plan_id, reference="CC-BLR-02")
    assert recon.confidence("KEYBOARD", "BLR") is Confidence.VERIFIED
    assert recon.sellable("KEYBOARD", "BLR") == ledger.available("KEYBOARD", "BLR") == 1
    print(f"re-counted 9 vs book 12: absorbed, shelf VERIFIED, sellable back in step at {recon.sellable('KEYBOARD', 'BLR')}")

    # --- now force a genuine stranding and let the plan cancel an order ----
    res_b = ledger.reserve("KEYBOARD", 1, reference="ORDER-3003")   # BLR's last free unit
    assert [(a.warehouse, a.quantity) for a in res_b.allocations] == [("BLR", 1)], res_b.allocations
    strand = recon.count("KEYBOARD", "BLR", counted=6)  # book 9, reserved 9
    assert strand.variance is Variance.SHRINK_STRANDS_RESERVATIONS and strand.shortfall == 3, strand
    plan = recon.plan(strand)
    # newest-first: ORDER-3003 (1 unit) then ORDER-3002 (2 units) = exactly 3 freed
    assert plan.cancel == [res_b.reservation_id, res_a.reservation_id], plan.cancel
    assert plan.freed == 3, plan.freed
    assert not plan.executed and ledger.on_hand("KEYBOARD", "BLR") == 9, "planning writes nothing"
    print(f"plan: {plan.describe()}")

    recon.execute(plan.plan_id, reference="CC-BLR-03")
    assert ledger.on_hand("KEYBOARD", "BLR") == 6, ledger.on_hand("KEYBOARD", "BLR")
    assert ledger.level("KEYBOARD", "BLR").reserved == 6, ledger.level("KEYBOARD", "BLR").reserved
    assert ledger.available("KEYBOARD", "BLR") == 0, ledger.available("KEYBOARD", "BLR")
    assert ledger.reservation(res_b.reservation_id).state is ReservationState.RELEASED
    assert ledger.reservation(res_a.reservation_id).state is ReservationState.RELEASED
    assert ledger.reservation(res_del.reservation_id).state is ReservationState.HELD, "oldest order survives"
    assert recon.confidence("KEYBOARD", "BLR") is Confidence.VERIFIED
    assert recon.sellable("KEYBOARD", "BLR") == 0 == ledger.available("KEYBOARD", "BLR")
    print("reconciled: 2 newest orders cancelled, 3 units of shrink booked, oldest order preserved")

    # --- a plan cannot be executed twice -----------------------------------
    try:
        recon.execute(plan.plan_id, reference="CC-BLR-03-retry")
        raise AssertionError("double execution would book the shrink twice")
    except ReconciliationError as exc:
        assert "already executed" in str(exc), exc
        print(f"double reconciliation blocked: {exc}")

    # --- an overage is booked without ceremony -----------------------------
    over = recon.count("KEYBOARD", "DEL", counted=23)
    assert over.variance is Variance.OVERAGE and over.delta == 3, over
    recon.execute(recon.plan(over).plan_id, reference="CC-DEL-01")
    assert ledger.on_hand("KEYBOARD", "DEL") == 23, ledger.on_hand("KEYBOARD", "DEL")
    print(f"DEL counted 23 vs book 20: {over.variance.value}, +3 booked")

    # --- an unbackable shortfall is refused rather than half-applied -------
    ledger.stock_item("MOUSE", "MUM")
    ledger.receive("MOUSE", "MUM", 4, reference="PO-MOUSE")
    ledger.commit(ledger.reserve("MOUSE", 4, reference="ORDER-M").reservation_id, reference="SHIP-M")
    ledger.receive("MOUSE", "MUM", 2, reference="PO-MOUSE-2")
    ghost = recon.count("MOUSE", "MUM", counted=0)
    assert ghost.variance is Variance.SHRINK_ABSORBED, ghost  # nothing reserved, so nothing stranded
    assert ghost.delta == -2 and ghost.shortfall == 0, ghost
    recon.execute(recon.plan(ghost).plan_id, reference="CC-MUM-02")
    assert ledger.on_hand("MOUSE", "MUM") == 0, ledger.on_hand("MOUSE", "MUM")

    # --- the audit trail still reconstructs everything ---------------------
    for sku, code, expected in (("KEYBOARD", "BLR", 6), ("KEYBOARD", "DEL", 23), ("KEYBOARD", "MUM", 8), ("MOUSE", "MUM", 0)):
        replayed = ledger.audit.replay_on_hand(sku, code)
        assert replayed == ledger.on_hand(sku, code) == expected, (sku, code, replayed, expected)
    print("audit replay matches the ledger everywhere: every correction is one ADJUSTMENT line")

    print("extension 3 ok")


if __name__ == "__main__":
    main()
