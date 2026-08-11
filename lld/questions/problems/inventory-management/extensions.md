# Extensions — Inventory Management

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

The invariant `0 <= reserved <= on_hand` holds after every operation in every extension, and each
one asserts that the audit trail still replays to the ledger. Nothing here modifies `solution.py`.

## Extension 1 — Fewest parcels wins *(SDE-1)*

**Ask.** Nearest-first splits a 9-unit order into `BLR(5) + DEL(4)` — two parcels, two handling
fees, two chances to be late. Add an allocation policy that prefers a single warehouse able to
fill the whole order alone, and a coster that shows the saving.

**Requirements.**
1. `FewestSplitsPolicy` partitions candidates into whole-order fillers and everyone else, keeping
   distance order inside each group.
2. When no single site can fill the order, it must degrade to *exactly* nearest-first — not
   "something similar".
3. `ShipmentCoster` scores a finished `Reservation` from the reservation and the warehouse table
   only. It is read-only and touches no stock.
4. The core file is untouched, and existing policies behave identically.

**Contract delta.** None. `AllocationPolicy.order(candidates, warehouses) -> list[StockLevel]` is
the existing Strategy seam and `set_policy` the existing injection point. The only observable
change is *which* warehouses appear in `Reservation.allocations`, which was never promised stable.

**Why this tier.** It is a drop-in at a seam the design already built for. The one judgement call
is that `order` receives no quantity — it is handed an ordering problem, not an allocation
problem. Rather than widening the interface, the policy is constructed with the quantity it is
optimising for, and a stale target degrades to nearest-first. Keeping the narrow signature means a
buggy policy can reorder warehouses but can never oversell: the quantity check and the
`check_invariants` call both live in the ledger, before and after the policy runs.

Solution: [`extension_1_shipping_cost_policy.py`](extension_1_shipping_cost_policy.py)

## Extension 2 — Stock on a truck *(Senior)*

**Ask.** Move stock between warehouses. Dispatch takes units off the source shelf; arrival puts
them on the destination shelf. In between they exist, the company owns them, and they are sellable
from nowhere.

**Requirements.**
1. `dispatch` consumes `available`, never `on_hand` — a unit already promised to a customer may
   not be trucked away.
2. In-transit units are excluded from every sellable number until they arrive.
3. A lot can be **diverted** to a third warehouse mid-journey (still in transit, endpoint changed)
   or **written off** as lost. Neither may resurrect stock at the source.
4. A rejected dispatch leaves no phantom lot, and an arrived lot cannot arrive twice.
5. The audit trail keeps replaying to the ledger at every warehouse.

**Contract delta.** Additive; `StockLedger` is not touched. Two new obligations on the client:

* `ledger.available(sku)` — the network-wide sum — now *excludes* in-transit units, because the
  ledger never sees them. Anyone quoting a company-wide number must ask
  `TransferDesk.network_position(sku)`, which reports `available`, `in_transit` and `total_owned`
  as three separate numbers instead of one misleading total.
* Dispatch and arrival are recorded as ordinary `ADJUSTMENT` / `RECEIPT` movements with
  `TRANSFER-OUT/` and `TRANSFER-IN/` references, so the desk adds no second source of truth.

**Why this tier.** The naive version stores a `destination` field on a `StockLevel` and calls it
done. The real work is that a transfer and a customer order are two claims on the same unit, and
the extension has to decide which wins — reservations do, because a promise to a customer outranks
a plan to move a box. That decision is what forces `dispatch` onto `available` rather than
`on_hand`, and it is what makes the existing `reserved` invariant do useful work in a subsystem
that did not exist when the invariant was written. Lock order (desk lock, then ledger lock, never
the reverse) and the rule that desk state mutates only *after* the ledger call succeeds are the
other two things a senior candidate is expected to get right without being told.

Solution: [`extension_2_in_transit.py`](extension_2_in_transit.py)

## Extension 3 — The count says five *(Staff)*

**Ask.** A counter walks the aisle and reports a number. The book says eight and eight are already
promised to customers. `ledger.adjust` refuses the correction, correctly — booking it would make
`available` negative. So the operator is left with a rejected count and a ledger that everyone now
knows is wrong. Decide what the system promises next.

**Requirements.**
1. Classify a count: `MATCHED`, `OVERAGE`, `SHRINK_ABSORBED` (free stock covers it, no order
   affected), or `SHRINK_STRANDS_RESERVATIONS` (fewer units on the shelf than we already sold).
2. Track per-shelf `Confidence` — `VERIFIED` / `STALE` / `DISPUTED`. This is state the ledger does
   not have and cannot infer from its own arithmetic.
3. A stranding count produces a `ReconciliationPlan`, not a write. The plan names the specific
   reservations that must be cancelled, and is inert until executed.
4. Executing a plan against a shelf that has moved since the count is refused, not merged.
5. A plan cannot execute twice, and every correction is still one `ADJUSTMENT` line in the audit
   trail.

**The tension.** `StockLevel.available` is documented as "what a new reservation may consume ...
the sellable number". After a disputed count that sentence is false. The shelf may hold fewer
units than the book says, so `available` is an upper bound, not a promise — and the whole design
rests on `available` being the one number a caller can trust.

There are three ways out and two of them are wrong.

*Redefine `available` to subtract suspected shrink.* This poisons the primary abstraction. The
audit trail must replay to `on_hand`, `check_invariants` is written against book arithmetic, and
every existing caller — the reorder monitor, the allocation policies, the transfer desk from
extension 2 — is doing accounting, not selling. A shrink estimate is a guess, and guesses do not
belong in the number that a replay is checked against.

*Force the adjustment and let `available` go negative.* This is the README's hard case and it is
not a fix, it is the bug. A negative `available` silently oversells on the next order.

**The resolution.** Split the question, because it was two questions wearing one name.
`ledger.available` keeps its exact meaning and its exact value: the book number, unchanged, still
replayable, still the input to reorder policy and allocation. A new call,
`CountReconciler.sellable(sku, warehouse)`, answers the different question "what may I promise a
customer" — identical to `available` on a `VERIFIED` or `STALE` shelf, and **zero** on a
`DISPUTED` one.

Zero, not a smaller positive number. A count we do not trust gives a ceiling, never a floor, and a
ceiling is useless for making a promise. Quoting `min(book, counted)` would feel more helpful and
would be a guess dressed as a fact.

Two further calls the extension makes deliberately:

* **Held reservations against a disputed shelf are not auto-cancelled.** They stay valid until a
  plan cancels them explicitly. Cancelling a customer's order is a business decision, not an
  arithmetic one, and a system that silently drops orders to make its own numbers add up is worse
  than one that admits it is confused.
* **Cancellation is newest-first.** The oldest order is closest to shipping and most likely
  already picked; the newest customer is the one least invested in the promise.

The demo also shows the ugly middle: a receipt lands while the shelf is under dispute, so
`ledger.available(BLR)` reads 4 while `sellable(BLR)` reads 0, and the plan built from the older
count is refused as stale rather than quietly applied to a shelf that moved. That divergence is
not a bug to be smoothed over — it is the system correctly reporting that it knows its book and
does not know its shelf.

Solution: [`extension_3_count_reconciliation.py`](extension_3_count_reconciliation.py)
