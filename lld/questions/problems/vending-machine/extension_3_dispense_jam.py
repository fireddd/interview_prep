"""Extension 3 (Staff) — The can that may or may not have fallen.

The base machine promises two things at once. `OutOfStockState` says it outright — "money you
cannot spend is money the machine stole" — and the demo's last section checks the other side:
money in equals money out, no free vends. Call them:

    I1  no money without goods      (never charge a customer who got nothing)
    I2  no goods without money      (never hand out stock for free)
    I3  `slot.quantity` is the truth about what is physically in the column

`DispensingState` is careful about the failure it *can* see: if the float moves under it, it
refunds and returns to `Idle` before touching stock. But there is a failure it cannot see. The
motor completes its rotation, the coil turns, and the can hangs on the lip of the shelf. By then
the coins are already in the float (they were deposited on insertion), `inventory.take` has already
decremented the slot, and `_complete_sale` has already written the `SaleRecord`. A drop sensor
gives three answers, not two: it saw the product fall, it saw the motor stall, or **it saw
nothing** — which means either a can stuck on the edge or a dirty sensor that missed a real
delivery. The third answer is not a bug to be fixed. Optical sensors get sticky with sugar; some
columns have no sensor at all.

**The tension.** When the outcome is genuinely unknown, I1 and I2 cannot both be kept, because
keeping either one requires knowing a fact the software does not have. Hold the credit and you
charge a customer who may have got nothing. Auto-refund and you may have given away a can. There
is no third option that preserves both, and a "retry the motor" loop only converts one unknown
into two.

**The resolution.** Weaken I2, keep I1 exactly, and make the weakening bounded and observable.

- On a *confident* jam (motor stalled, nothing left the column) both invariants survive: put the
  unit back in the count, pay the customer back, and the transaction is simply reversed.
- On an *unknown* outcome the customer is refunded unconditionally. The unit is written off — not
  restored to the count — and a `Dispute` is opened. So I2 is violated by at most the cost of
  goods of the disputed units, and only in the branch where the customer already had the can.
  I1 is never violated at all.
- I3 is weakened too, and it has to be: stock is now an *interval*. `slot.quantity` becomes the
  pessimistic bound and `phantom` counts the units whose fate is unknown, so physical stock is
  somewhere in `[quantity, quantity + phantom]`. Every sell decision is made on the low bound,
  which means the machine will refuse to sell a can that may well be sitting there. That is the
  same bias again: prefer a lost sale to a charge without goods.
- `reconcile()` closes the interval at the next service visit, when a human counts the column.
  Note what it can and cannot say: the totals — how many stuck, how much was given away — are
  exact; the pairing of *which* dispute was which is arbitrary and the code says so.

Why this way round and not "hold the credit"? The two errors are not symmetric. A customer with no
can and no money is a phone call, a chargeback that costs more to process than the snack, and a
machine nobody uses again. A customer with a free can costs the operator one wholesale unit,
capped, countable, and visible on the next reconciliation. Choosing the error you can measure over
the error you cannot is the whole decision.

Client contract delta — three breaks, all deliberate:

1. `select()` used to return a `Purchase` or raise. It now returns a `VendOutcome`, because
   "did not deliver, money returned, no exception" is a real result that fits neither. Legacy
   callers can use `select_strict()`, which raises `DispenseFailure` for anything but a delivery —
   at the cost of making a disputed sale invisible to the caller, though never to the audit.
2. Refunds are no longer "the same physical coins back". `_complete_sale` has already cleared the
   inserted-coin record by the time the sensor reports, so a post-hoc refund is an equal-value
   payout planned from the float — and, like any payout, it can be unpayable. When it is, the
   promise degrades one step further to a `Claim`: an IOU that settles on the next float reload.
   The promise is "the customer is never out of pocket", not "the customer is made whole
   instantly".
3. `machine.sales` is now an *attempt* log, not a revenue figure. Delivered revenue comes from the
   wrapper's ledger. Anyone reading `sum(r.price for r in machine.sales)` is now over-counting.

    python3 problems/vending-machine/extension_3_dispense_jam.py
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Mapping

from solution import (
    Coin,
    CoinBank,
    CoinCount,
    ExactChangeStrategy,
    Inventory,
    Product,
    Purchase,
    Slot,
    SoldOutError,
    VendingError,
    VendingMachine,
    total_of,
)


# ---------------------------------------------------------------------------
# The hardware, and the three answers it can give
# ---------------------------------------------------------------------------


class DropResult(Enum):
    DELIVERED = "delivered"   # sensor saw the product fall
    JAMMED = "jammed"         # motor stalled: certain nothing left the column
    UNKNOWN = "unknown"       # rotation completed, sensor saw nothing: could be either


class DropSensor(ABC):
    """Injected so the untestable half of the machine becomes testable. A real implementation
    watches an optical gate for a few hundred milliseconds and reports UNKNOWN on timeout."""

    @abstractmethod
    def observe(self, code: str) -> DropResult: ...


class ScriptedSensor(DropSensor):
    """Deterministic hardware for the demo: a queue of outcomes, DELIVERED once exhausted."""

    def __init__(self, script: Iterable[DropResult] = ()) -> None:
        self._script = list(script)

    def observe(self, code: str) -> DropResult:
        return self._script.pop(0) if self._script else DropResult.DELIVERED


# ---------------------------------------------------------------------------
# What comes back to the caller, and what is left behind for the operator
# ---------------------------------------------------------------------------


class VendStatus(Enum):
    DELIVERED = "delivered"   # product in the tray, money kept
    REVERSED = "reversed"     # confident jam: unit back in stock, money returned
    DISPUTED = "disputed"     # unknown: money returned, unit written off pending a count


class DispenseFailure(VendingError):
    """Raised only by the legacy-shaped `select_strict` adapter."""

    def __init__(self, outcome: "VendOutcome") -> None:
        super().__init__(
            f"slot {outcome.code} did not deliver ({outcome.status.value}); "
            f"{outcome.price}c returned as {'refund' if outcome.refunded else 'claim ' + str(outcome.claim_id)}"
        )
        self.outcome = outcome


@dataclass(frozen=True, slots=True)
class VendOutcome:
    status: VendStatus
    code: str
    sku: str
    price: int
    change: CoinCount          # paid at dispense time, before the sensor reported
    purchase: Purchase | None  # only on DELIVERED
    refunded: int = 0          # cash actually handed back after the failure
    claim_id: str | None = None

    @property
    def delivered(self) -> bool:
        return self.status is VendStatus.DELIVERED

    @property
    def out_of_pocket(self) -> int:
        """Money the customer parted with and did not get back. Equals the price when they got the
        product, and must be exactly 0 otherwise — that is I1, expressed as a number. An open
        claim counts as returned: the debt is recorded and settles, so the customer is owed, not
        charged."""
        if self.delivered:
            return self.price
        return self.price - self.refunded - (self.price if self.claim_id else 0)


@dataclass(slots=True)
class Claim:
    """A refund the float could not pay. Settles on the next reload."""

    claim_id: str
    amount: int
    paid: bool = False


@dataclass(slots=True)
class Dispute:
    """One unit whose physical fate is unknown. Resolved only by a human counting the column."""

    seq: int
    code: str
    sku: str
    price: int
    resolution: str | None = None  # None | "stuck" | "given-away"


@dataclass(slots=True)
class Reconciliation:
    code: str
    recovered: int      # units found still in the column and returned to the count
    given_away: int     # units that really were delivered, and refunded anyway
    shrinkage: int      # cents of I2 violation, now exact instead of bounded
    disputes: list[Dispute] = field(default_factory=list)


# ---------------------------------------------------------------------------
# The wrapper
# ---------------------------------------------------------------------------


class JamTolerantMachine:
    """Sole entry point to a machine whose dispense can fail after the sale is committed.

    Composition, not a subclass: nothing in `VendingMachine` needs to change, because everything
    this does is *compensation* — it happens strictly after `select()` has returned and uses only
    the public `inventory`, `bank` and `restock` surface. What it cannot do is compose with a
    caller who keeps a reference to the raw machine; like the escrow wrapper in extension 2, it
    must be the only door.
    """

    def __init__(self, machine: VendingMachine, sensor: DropSensor) -> None:
        self._machine = machine
        self._sensor = sensor
        self._lock = threading.RLock()
        self._phantom: dict[str, int] = {}
        self._disputes: list[Dispute] = []
        self._claims: list[Claim] = []
        self._refund_coins: list[CoinCount] = []
        self._delivered_revenue = 0
        self.outcomes: list[VendOutcome] = []

    # -- customer API ------------------------------------------------------
    def insert(self, *coins: Coin) -> None:
        with self._lock:
            for coin in coins:
                self._machine.insert_coin(coin)

    def refund(self) -> CoinCount:
        with self._lock:
            return self._machine.refund()

    def select(self, code: str) -> VendOutcome:
        """Sell, then find out whether the sale actually happened.

        Every refusal the base machine already knows how to make — unknown slot, sold out,
        insufficient funds, unpayable change — still propagates unchanged, with the customer's
        credit intact. Those are the cases where nothing was committed. This method only adds
        outcomes for the window *after* the commit.
        """
        with self._lock:
            slot = self._machine.inventory.slot(code)
            before = slot.quantity
            purchase = self._machine.select(code)     # commits: stock down, change paid
            price = purchase.product.price
            sku = purchase.product.sku

            result = self._sensor.observe(code)
            if result is DropResult.DELIVERED:
                self._delivered_revenue += price
                return self._record(VendOutcome(
                    VendStatus.DELIVERED, code, sku, price, purchase.change, purchase))

            # Not delivered, or not known to be. Either way the customer is not charged.
            refunded, claim_id = self._pay_back(price)

            if result is DropResult.JAMMED:
                # Certain the unit never left the column, so I2 and I3 both survive intact.
                self._machine.restock(code, 1)
                assert self._machine.inventory.slot(code).quantity == before
                status = VendStatus.REVERSED
            else:
                # Unknown. Do NOT restore the count: selling a unit that may not exist would
                # charge the next customer for nothing, which is the invariant we are protecting.
                self._phantom[code] = self._phantom.get(code, 0) + 1
                self._disputes.append(Dispute(len(self._disputes) + 1, code, sku, price))
                status = VendStatus.DISPUTED

            return self._record(VendOutcome(
                status, code, sku, price, purchase.change, None, refunded, claim_id))

    def select_strict(self, code: str) -> Purchase:
        """Legacy signature: `Purchase` or an exception. Costs the caller the ability to tell a
        reversal from a dispute — the audit still knows, but the call site no longer does."""
        outcome = self.select(code)
        if not outcome.delivered:
            raise DispenseFailure(outcome)
        assert outcome.purchase is not None
        return outcome.purchase

    # -- operator API ------------------------------------------------------
    def stock_bounds(self, code: str) -> tuple[int, int]:
        """`(certain, possible)`. The machine sells against `certain`; a technician settles the gap."""
        with self._lock:
            certain = self._machine.inventory.slot(code).quantity
            return certain, certain + self._phantom.get(code, 0)

    def reconcile(self, code: str, physical: int) -> Reconciliation:
        """A human counts the column. This is the only thing that can resolve a dispute."""
        with self._lock:
            certain, possible = self.stock_bounds(code)
            if not certain <= physical <= possible:
                raise VendingError(
                    f"slot {code}: counted {physical}, but stock must lie in [{certain}, {possible}]"
                )
            stuck = physical - certain
            open_disputes = [d for d in self._disputes if d.code == code and d.resolution is None]
            # Which specific dispute was which is unknowable — the customer who got a free can and
            # the customer whose can is still on the lip are indistinguishable from here. Only the
            # totals mean anything, so the pairing is by count and declared arbitrary.
            for dispute in open_disputes[:stuck]:
                dispute.resolution = "stuck"
            for dispute in open_disputes[stuck:]:
                dispute.resolution = "given-away"
            given = open_disputes[stuck:]
            if stuck:
                self._machine.restock(code, stuck)
            self._phantom[code] = 0
            return Reconciliation(code, stuck, len(given), sum(d.price for d in given), open_disputes)

    def settle_claims(self) -> int:
        """Pay any refund the float could not cover when it was owed."""
        with self._lock:
            paid = 0
            for claim in self._claims:
                if claim.paid:
                    continue
                plan = self._machine.bank.plan_change(claim.amount)
                if plan is None:
                    continue
                self._machine.bank.withdraw(plan)
                self._refund_coins.append(plan)
                claim.paid = True
                paid += claim.amount
            return paid

    # -- audit -------------------------------------------------------------
    @property
    def machine(self) -> VendingMachine:
        return self._machine

    @property
    def delivered_revenue(self) -> int:
        """Money the operator has actually earned. `machine.sales` is now attempts, not revenue."""
        return self._delivered_revenue

    @property
    def disputes(self) -> list[Dispute]:
        return list(self._disputes)

    @property
    def max_shrinkage(self) -> int:
        """The bound on the I2 violation: what it would have cost if every open dispute turned out
        to be a can the customer already had."""
        return sum(d.price for d in self._disputes if d.resolution is None)

    @property
    def outstanding_claims(self) -> int:
        return sum(c.amount for c in self._claims if not c.paid)

    @property
    def refunds_paid(self) -> int:
        return sum(total_of(coins) for coins in self._refund_coins)

    # -- internals ---------------------------------------------------------
    def _pay_back(self, amount: int) -> tuple[int, str | None]:
        """Plan the whole payout before taking a single coin.

        `CoinBank.withdraw` debits denomination by denomination and raises partway if one runs
        short, so asking for coins it cannot supply leaves the float short *and* the debt unpaid.
        `plan_change` returns a plan that is feasible against the counts it was given, so the
        withdraw that follows cannot fail.
        """
        plan = self._machine.bank.plan_change(amount)
        if plan is None:
            claim = Claim(f"RC-{len(self._claims) + 1:03d}", amount)
            self._claims.append(claim)
            return 0, claim.claim_id
        self._machine.bank.withdraw(plan)
        self._refund_coins.append(plan)
        return amount, None

    def _record(self, outcome: VendOutcome) -> VendOutcome:
        self.outcomes.append(outcome)
        return outcome


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _build(script: Iterable[DropResult], float_coins: Mapping[Coin, int] | None = None,
           slots: Iterable[Slot] | None = None) -> JamTolerantMachine:
    inventory = Inventory(list(slots) if slots is not None else [
        Slot("A1", Product("CH-01", "Chips", 70), quantity=3),
        Slot("B1", Product("GM-01", "Gum", 20), quantity=2),
    ])
    bank = CoinBank(
        ExactChangeStrategy(),
        dict(float_coins or {Coin.NICKEL: 6, Coin.DIME: 8, Coin.QUARTER: 6}),
    )
    return JamTolerantMachine(VendingMachine(inventory, bank), ScriptedSensor(script))


def main() -> None:
    vm = _build([
        DropResult.DELIVERED,   # 1. chips fall
        DropResult.JAMMED,      # 2. motor stalls: certain no goods
        DropResult.UNKNOWN,     # 3. gum: sensor saw nothing
        DropResult.UNKNOWN,     # 4. gum again
    ])
    machine = vm.machine

    # --- 1. the ordinary case is unchanged -----------------------------------
    vm.insert(Coin.DOLLAR)
    ok = vm.select("A1")
    assert ok.status is VendStatus.DELIVERED
    assert ok.purchase is not None and ok.purchase.product.name == "Chips"
    assert ok.purchase.change_value == 30, ok.purchase.change
    assert vm.stock_bounds("A1") == (2, 2), vm.stock_bounds("A1")
    assert vm.delivered_revenue == 70 and ok.out_of_pocket == 70
    print(f"delivered: Chips, {ok.purchase.change_value}c change, A1 stock {vm.stock_bounds('A1')}, "
          f"revenue {vm.delivered_revenue}c")

    # --- 2. a confident jam keeps every invariant ----------------------------
    float_before = machine.bank.balance
    vm.insert(Coin.DOLLAR)
    jam = vm.select("A1")
    assert jam.status is VendStatus.REVERSED, jam.status
    assert jam.refunded == 70 and jam.claim_id is None
    assert jam.out_of_pocket == 0, "the customer must be whole"
    assert vm.stock_bounds("A1") == (2, 2), "the unit went back on the shelf"
    assert machine.bank.balance == float_before, (machine.bank.balance, float_before)
    assert vm.delivered_revenue == 70, "a reversed sale is not revenue"
    assert len(machine.sales) == 2, "but the core still logged it as an attempt"
    print(f"jammed:    motor stalled -> {jam.refunded}c refunded, A1 back to "
          f"{vm.stock_bounds('A1')[0]}, float unchanged at {machine.bank.balance}c; "
          f"machine.sales says {len(machine.sales)} sales, revenue says {vm.delivered_revenue}c")

    # --- 3. the unknown: refund the customer, write off the unit -------------
    for _ in range(2):
        vm.insert(Coin.QUARTER)
        gum = vm.select("B1")
        assert gum.status is VendStatus.DISPUTED, gum.status
        assert gum.refunded == 20 and gum.out_of_pocket == 0
        assert gum.purchase is None
    assert vm.stock_bounds("B1") == (0, 2), vm.stock_bounds("B1")
    assert len(vm.disputes) == 2 and vm.max_shrinkage == 40
    print(f"unknown:   2 gum vends, sensor silent -> 2 x 20c refunded, B1 stock is the interval "
          f"{vm.stock_bounds('B1')}, shrinkage bounded at {vm.max_shrinkage}c")

    # --- 4. the machine refuses to sell a can that might be sitting there ----
    vm.insert(Coin.QUARTER)
    try:
        vm.select("B1")
        raise AssertionError("selling against the optimistic bound would re-charge for a phantom")
    except SoldOutError as exc:
        print(f"pessimistic: {exc} -- even though up to 2 gum may physically be in the column")
    assert machine.balance == 25, "the refusal leaves the credit alone, as it always did"
    assert vm.refund() == {Coin.QUARTER: 1}

    # --- 5. I1 held exactly; I2 is the one that bent, and by a bounded amount -
    #     This is the whole trade, stated as an assertion rather than a comment.
    assert all(o.out_of_pocket == 0 for o in vm.outcomes if not o.delivered), \
        "no customer may ever pay for goods they did not receive"
    assert sum(o.price for o in vm.outcomes if o.delivered) == vm.delivered_revenue
    assert vm.max_shrinkage == 40, vm.max_shrinkage
    assert vm.refunds_paid == 70 + 20 + 20, vm.refunds_paid
    print(f"trade:     I1 exact (0c of customer money kept without goods), "
          f"I2 bent by at most {vm.max_shrinkage}c across {len(vm.disputes)} disputes, "
          f"{vm.refunds_paid}c refunded in total")

    # --- 6. a human closes the interval --------------------------------------
    #     One gum is still on the lip; the other really did drop and was refunded anyway.
    report = vm.reconcile("B1", physical=1)
    assert report.recovered == 1 and report.given_away == 1
    assert report.shrinkage == 20, report.shrinkage
    assert vm.stock_bounds("B1") == (1, 1), vm.stock_bounds("B1")
    assert vm.max_shrinkage == 0, "no dispute is open any more"
    assert [d.resolution for d in report.disputes] == ["stuck", "given-away"]
    print(f"reconcile: technician counts 1 in B1 -> {report.recovered} recovered, "
          f"{report.given_away} given away ({report.shrinkage}c actual shrinkage), "
          f"bounds collapse to {vm.stock_bounds('B1')}")

    try:
        vm.reconcile("B1", physical=5)
        raise AssertionError("a count outside the interval is an error, not a new truth")
    except VendingError as exc:
        print(f"  and the count is checked against the interval: {exc}")

    # --- 7. when even the refund is unpayable --------------------------------
    #     The float is holding the customer's own dollar and still cannot give them 75c of it.
    poor = _build([DropResult.JAMMED], {Coin.QUARTER: 1},
                  [Slot("C1", Product("SN-01", "Snack", 75), quantity=1)])
    poor.insert(Coin.DOLLAR)
    stuck = poor.select("C1")
    assert stuck.status is VendStatus.REVERSED
    assert stuck.refunded == 0 and stuck.claim_id == "RC-001", stuck
    assert stuck.out_of_pocket == 0, "an IOU still counts as not out of pocket"
    assert poor.outstanding_claims == 75
    assert poor.machine.bank.counts() == {Coin.NICKEL: 0, Coin.DIME: 0, Coin.QUARTER: 0,
                                          Coin.DOLLAR: 1}, poor.machine.bank.counts()
    assert poor.stock_bounds("C1") == (1, 1), "the snack is definitely back on the shelf"
    print(f"unpayable: float holds the customer's dollar but cannot pay 75c back -> claim "
          f"{stuck.claim_id} for {poor.outstanding_claims}c")

    poor.machine.load_float({Coin.QUARTER: 3})
    assert poor.settle_claims() == 75
    assert poor.outstanding_claims == 0 and poor.refunds_paid == 75
    print(f"  after a quarter top-up, {stuck.claim_id} settles: outstanding "
          f"{poor.outstanding_claims}c, {poor.refunds_paid}c paid")

    # --- 8. the legacy adapter still works, and states what it costs ---------
    legacy = _build([DropResult.UNKNOWN])
    legacy.insert(Coin.DOLLAR)
    try:
        legacy.select_strict("A1")
        raise AssertionError("a non-delivery must not look like a Purchase")
    except DispenseFailure as exc:
        assert exc.outcome.status is VendStatus.DISPUTED
        assert exc.outcome.refunded == 70
        print(f"adapter:   {exc}")
    assert legacy.max_shrinkage == 70, "the dispute is recorded even though the caller only saw a raise"

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
