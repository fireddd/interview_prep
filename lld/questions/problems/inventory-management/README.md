# Inventory Management

> Track stock across warehouses so nothing is ever sold twice, and be able to prove from history
> how every number got there.

**Archetype:** Catalog & Search · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/inventory-management)

## Problem

An e-commerce company holds stock for each SKU in several warehouses. The storefront needs one
question answered fast — how many of this can I still sell — and the fulfilment system needs a
different one — which warehouses should ship this order. Between those two sits a checkout flow
that can take minutes: a customer puts an item in the cart, the system must stop anyone else from
buying that unit, and then the customer either pays or wanders off.

That gap is the whole problem. If you decrement stock at checkout you oversell, because two
customers can read the same count before either writes. If you decrement at add-to-cart you
undersell, because abandoned carts hold inventory hostage forever. The correct model splits a
stock level into two numbers — what is physically on hand and what is spoken for — and introduces
a reservation with a lifecycle: held, then either committed or released, with a sweeper that
releases holds nobody came back for.

The second half of the problem is that inventory is a financial record. Warehouse staff do cycle
counts and find discrepancies, suppliers deliver short, units get damaged. When the number on the
screen disagrees with the number on the shelf, somebody has to reconstruct what happened. That
means every mutation is an event in an append-only log, and the current stock level is a
projection of that log rather than the primary truth. An interviewer will push on both halves: how
do you make the arithmetic safe under concurrency, and how do you make it auditable.

## Requirements

### Functional

1. Stock a SKU in a warehouse with a reorder point and reorder quantity; receive inbound shipments
   against it.
2. Track on-hand and reserved separately, and expose `available = on_hand - reserved` as the only
   sellable number.
3. Reserve a quantity of a SKU across warehouses, all-or-nothing, choosing warehouses by a
   pluggable allocation policy.
4. Commit a reservation (stock ships, on-hand drops) or release it (stock becomes available
   again), rejecting any illegal transition.
5. Expire holds older than a threshold, so an abandoned cart returns its stock automatically.
6. Apply cycle-count adjustments, positive or negative, refusing any adjustment that would strand
   an existing reservation.
7. Append every movement to an audit trail with a sequence number, timestamp, movement type,
   quantity and a business reference, and be able to replay on-hand from it.
8. Notify subscribers of movements so reorder alerting happens outside the stock arithmetic.

### Non-functional

Availability reads are frequent and must not be blocked for long. Stock arithmetic must be
strictly serialisable — the invariants `on_hand >= 0`, `reserved >= 0` and `reserved <= on_hand`
hold after every operation, checked rather than assumed. The audit trail is append-only and
ordered, so replay is deterministic. Time enters through hold expiry, so the clock is injected.
Thread safety is mandatory: this is a contention problem before it is anything else.

### Out of scope

Persistence and the transactional boundary with the order service (in reality the reservation and
the order row are written in one database transaction, or reconciled by an outbox). Lot numbers,
serial numbers, expiry dates and FIFO/FEFO picking. Bin and shelf locations inside a warehouse.
Actually placing purchase orders — the reorder monitor emits a suggestion and stops there.
Multi-SKU orders as a single atomic unit, which needs either a two-phase protocol or a saga.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Warehouse` | Immutable site descriptor: code, region and a distance rank standing in for geo. |
| `MovementType` | Closed set of stock movements: receipt, reserve, release, commit, adjustment. |
| `ReservationState` | Closed set of reservation states: held, committed, released. |
| `StockEvent` | One immutable audit line; the ledger is a projection of these. |
| `StockLevel` | On-hand and reserved for one (SKU, warehouse), plus its reorder thresholds and invariant check. |
| `Allocation` | One warehouse's share of a reservation. |
| `Reservation` | A hold across warehouses with an explicit lifecycle state. |
| `AuditSubscriber` | Interface for anything reacting to movements without the ledger knowing it exists. |
| `AuditTrail` | Append-only event log, sequence numbering, subscriber fan-out, and on-hand replay. |
| `ReorderAlert` | A purchase suggestion emitted when availability crosses the reorder point. |
| `ReorderMonitor` | Subscriber that raises edge-triggered reorder alerts. |
| `MovementLog` | Second subscriber keeping a human-readable tail of recent movements. |
| `AllocationPolicy` | Strategy interface deciding which warehouses fill an order and in what order. |
| `NearestFirstPolicy` | Sorts candidate warehouses by distance rank. |
| `MostStockFirstPolicy` | Sorts by deepest available pool first. |
| `StockLedger` | The only writer of `StockLevel`; owns the lock, the reservation lifecycle and the audit trail. |
| `InventoryError` | Base exception; `InsufficientStockError`, `UnknownSkuError` and `ReservationStateError` specialise it. |
| `FakeClock` | Injected clock double so hold expiry is exercised without sleeping. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Two invariants hold after **every** call that returns normally, and are re-checked rather than
assumed: `on_hand >= 0`, `reserved >= 0`, and `reserved <= on_hand`. If a call raises, none of its
arithmetic happened.

### `stock_item(sku, warehouse, reorder_point=0, reorder_quantity=0) -> StockLevel`
Idempotent: calling it again for the same pair updates the thresholds and **never resets the
counts**. Zero means "leave the existing threshold alone", not "set it to zero".
- **Raises** `UnknownSkuError` for a warehouse the ledger was not constructed with.

### `receive(sku, warehouse, quantity, reference) -> StockEvent`
- **Caller must** pass a strictly positive quantity and a business reference — the reference is not
  decoration, it is the only thing that makes the resulting audit line attributable.
- **Guarantees** on-hand rises and `available` rises with it; existing reservations are untouched.

### `adjust(sku, warehouse, delta, reference) -> StockEvent`
Cycle-count correction, signed.
- **Guarantees** a negative adjustment is validated against **currently reserved stock, not against
  zero**. A shrinkage that would leave less on the shelf than the ledger has already promised is
  refused outright rather than applied and reconciled later.
- **Raises** `InsufficientStockError` naming both the post-adjustment on-hand and the reserved
  figure, leaving the level exactly as it was.

### `reserve(sku, quantity, reference) -> Reservation`
The contended operation and the heart of the problem.
- **Guarantees all-or-nothing across warehouses.** Either the full quantity is held — possibly split
  across several sites — or nothing is held anywhere and the call raises. There is no partial
  reservation and therefore no "what do I do with half an order" decision pushed onto the caller.
- **Guarantees** the availability check, every per-warehouse decrement and every audit line are one
  atomic step. Two callers cannot both be told they hold the same last unit.
- **Guarantees** the returned `Reservation` names *which* warehouses and how many from each, so
  fulfilment does not have to re-derive the plan.
- **Does not guarantee** the split is stable: the same request against the same stock returns a
  different plan under a different allocation policy. Callers must not assume a single warehouse.
- **Raises** `InventoryError` for a non-positive quantity, `UnknownSkuError` when the SKU has no
  availability anywhere, `InsufficientStockError` when the total falls short.
- **Not idempotent.** Two identical calls create two independent holds. Deduplication by business
  reference belongs at the API layer above.

### `commit(reservation_id, reference) -> Reservation` / `release(reservation_id, reference) -> Reservation`
The two legal exits from a hold, and both are terminal.
- `commit` drops reserved **and** on-hand: the stock has left the building. `release` drops reserved
  only — on-hand never moved, so it is not touched.
- **Guarantees** each is legal exactly once. A retried payment webhook calling `commit` twice gets
  a raise on the second, not a second decrement.
- **Raises** `ReservationStateError` naming both the actual and the expected state, and leaving the
  reservation untouched. A caller wanting at-most-once semantics should treat this raise as
  success-already-applied; the ledger deliberately will not make that judgement for you.

### `expire_holds(older_than, reference='hold-expiry') -> list[str]`
The compensating sweeper, and **the only thing standing between a crashed checkout and permanently
leaked stock**. Returns the ids it released.
- **Guarantees nothing about correctness** — no reservation is wrong because this has not run. It is
  a liveness mechanism: without it availability decays toward zero while the shelves stay full.
- Age is measured against the injected clock, so a caller controls it in tests rather than sleeping.

### `available(sku, warehouse=None) -> int`
**The only sellable number**, defined as `on_hand - reserved`. With no warehouse it sums every site.
- This is a **snapshot**. Reading it and then reserving is the exact time-of-check-to-time-of-use
  bug the reservation model exists to prevent — do not check-then-act. `reserve` is the only
  operation that may conclude anything about availability.

### Read-only views
`on_hand(sku, warehouse)`, `level(sku, warehouse)`, `reservation(id)`, and the `audit` trail's
`events(sku=None)` and `replay_on_hand(sku, warehouse)`.
- `available` and `on_hand` answer **different questions** and are meant to disagree: on-hand is a
  physical fact about a shelf, available is a commercial promise. A caller that only has one number
  cannot answer either question honestly.
- `replay_on_hand` reconstructs a level from the event log alone. **It is the authority**: if it
  disagrees with `on_hand`, the ledger is wrong, not the log.
- `level` and `reservation` hand back **live mutable objects**, not copies. Read them; mutating one
  bypasses the lock and the invariant check. `level` raises `UnknownSkuError`, `reservation` raises
  `KeyError`.

## Design evolution

### V1 — one count per SKU per warehouse

`levels[(sku, warehouse)] = 42`. Receiving adds, selling subtracts, anything that would go below
zero is refused. For a shop that ships instantly this is enough.

**What breaks.** Checkout takes ten minutes. Decrement at cart time and an abandoned cart burns a
unit forever, and nobody can answer how many are physically on the shelf. Decrement at payment time
and two customers are both told they bought the last one.

### V2 — on-hand and reserved, with a hold that expires

`available = on_hand - reserved` becomes the only sellable figure. `expire_holds` sweeps abandoned
holds back, and a negative cycle-count adjustment is validated against *reserved*, not zero, so
shrinkage cannot strand a promise.

**What breaks.** The arithmetic is not atomic. Two threads read `available == 1`, both reserve, and
`reserved > on_hand` — an oversell that surfaces days later as an unfulfillable order. A ten-unit
order across three sites is worse: a failure at the third leaves two sites holding stock for an
order nobody placed.

### V3 — the whole reservation is one critical section

The availability check, every per-warehouse decrement and every write happen under one lock, so
`reserve` is all-or-nothing across sites. `check_invariants` runs after each mutation, and
`ReservationState` makes a retried payment webhook raise instead of decrementing twice.

**What breaks.** Two unrelated concerns now crowd the code guarding the oversell invariant. *Which*
warehouse fills an order is a supply-chain rule — nearest for shipping cost, deepest to keep the
shipment whole — and reorder alerting is a purchasing rule. Neither belongs in `reserve`.

### V4 — allocation injected, everything else notified

`AllocationPolicy` sorts the candidate warehouses and `reserve` iterates whatever order it is
handed. `StockEvent` is immutable and sequence-numbered, and `AuditTrail.record` fans out to
`ReorderMonitor` (edge-triggered, so a low shelf does not alert on every movement) and
`MovementLog`, neither known to the ledger. `replay_on_hand` rebuilds a level from the log.

**What it costs.** Subscribers run synchronously inside the lock, so a slow one extends the critical
section and a raising one aborts the movement mid-way. The levels are a projection of the log, and
across a real database boundary those are two writes that can disagree. And `expire_holds` must
actually run, or availability decays to zero while the shelves stay full.

## Design patterns

**Strategy** appears as `AllocationPolicy`. `NearestFirstPolicy` and `MostStockFirstPolicy` sort
the same candidate list differently, and `StockLedger.reserve` just iterates whatever order it is
given. The demo reserves the identical quantity twice under the two policies and gets two
genuinely different plans — one split across sites to minimise distance, one concentrated to keep
the shipment whole. Allocation is exactly the kind of rule that changes with business priorities,
which is why it is the seam.

**Observer** appears as `AuditSubscriber` and the fan-out in `AuditTrail.record`. `ReorderMonitor`
and `MovementLog` both subscribe; neither is known to the ledger. This matters more than it looks:
reorder policy is a supply-chain concern that changes on its own schedule, and putting it inline
in `reserve` would mean a purchasing rule change touching the code that guards the oversell
invariant. The observer boundary also guarantees a subscriber cannot veto a movement.

**Event sourcing, in miniature.** `StockEvent` is immutable and sequence-numbered, and
`AuditTrail.replay_on_hand` rebuilds a stock level from the log alone. The demo asserts the replay
equals the live ledger, which turns "we have an audit trail" from a claim into a test. The
projection is kept in memory for read speed; the log is what you would trust in a dispute.

**State machine** governs `Reservation`. `ReservationState` is a three-value enum and every
transition goes through `_require_reservation`, which checks the expected state and raises
`ReservationStateError` naming both the actual and expected state. Committing an already-committed
reservation is the single most likely bug in this domain — payment webhooks retry — and it is
rejected structurally rather than by a comment.

## Key decisions and trade-offs

I chose to model reservations explicitly rather than decrementing on-hand at cart time, because
on-hand is a physical fact about a shelf and a hold is a commercial promise about a future. Fusing
them means you can no longer answer "how many units are actually in the building," which is the
question the warehouse manager asks. The cost is a second number to keep consistent and a sweeper
job that must run, and if that sweeper stops, stock leaks silently. I would flip to a plain
decrement only in a low-value, no-cancellation domain where the operational simplicity is worth
losing the distinction.

I chose all-or-nothing multi-warehouse reservation over partial fulfilment, checking the total
available before touching any level. Partial reservations push the "what do I do with half an
order" decision into every caller, and they make the release path ambiguous. The trade-off is real
lost sales: a customer wanting ten units when nine are available gets nothing rather than nine.
I would flip the moment the product decided backorders were acceptable, and the change is
localised to `reserve` because the allocation loop already builds a per-warehouse plan.

I chose a single coarse `RLock` over per-SKU striping. The critical section is a few dozen
arithmetic operations and a list append, so the lock is held for microseconds, and a single lock
means the multi-warehouse reservation is trivially atomic across all the levels it touches. Per-SKU
locks would need consistent ordering to avoid deadlock the moment an operation spans SKUs. I would
stripe by SKU only after measuring contention, and I would keep the reservation path taking all
relevant locks in sorted order.

I chose to make reorder alerting edge-triggered rather than level-triggered. A level-triggered
check fires on every single movement while stock is low, which produces an alert storm and trains
everyone to ignore it. `ReorderMonitor` tracks which (SKU, warehouse) pairs are already alerting
and re-arms only after a restock. The trade-off is that a genuine second alert during a prolonged
outage is suppressed, which is the right default and would need a time-based re-arm in production.

I chose to run subscribers synchronously inside the audit record, which means a slow subscriber
extends the time the ledger lock is held. That is a deliberate simplification and it is the first
thing I would change under load — the fix is to append to the log under the lock and fan out from
a queue afterwards, accepting that alerts become eventually consistent.

## Concurrency and failure modes

The contended resource is `StockLevel.available`, and the canonical race is two threads both
reading `available == 1` and both reserving it, producing `reserved > on_hand` and an oversell that
surfaces days later as an unfulfillable order. `reserve` is therefore a whole-method critical
section: the availability check, the per-warehouse decrements and the audit writes all happen under
one lock, and `check_invariants` runs after every mutation so a violation fails immediately at the
point of corruption rather than being discovered later. The same argument applies to `adjust`,
which must compare the post-adjustment on-hand against currently reserved, not against zero.

Reservation transitions have their own race: two payment webhook deliveries for the same order
arriving at once. Both call `commit`, and without serialisation both would decrement. The state
check and the state write happen under the same lock, so the second one loses and raises. That is
the correct behaviour — an idempotency key at the API layer would turn the raise into a no-op
response, but the ledger should still refuse.

What still breaks. A crash between `reserve` and `commit` leaks the hold; `expire_holds` is the
compensating sweeper, and if it does not run, availability decays to zero while the shelves stay
full. Nothing here is durable, so a process restart loses both the ledger and the log — in
production the log is the durable artifact and the ledger is rebuilt from it, which is exactly why
`replay_on_hand` exists. The audit trail and the stock level are updated under one in-process
lock, but across a real database boundary they are two writes: if the event insert fails after the
level update commits, the log no longer explains the number, and the standard fix is to write both
in one transaction or to make the event the only write and the level a derived read model. Clock
skew affects `expire_holds` only in how aggressively it sweeps, which is why it uses an injected
monotonic clock rather than wall time. And a subscriber that raises will propagate out of
`AuditTrail.record` and abort the movement mid-way, which is an argument for catching per
subscriber once the fan-out is real.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A cycle count comes back three units short on a SKU that already has four units reserved. The obvious guard compares the adjustment against zero, passes, and quietly leaves `reserved > on_hand` — stock the system has promised and does not have. Nothing fails at the time; it surfaces days later at the packing bench as an unfulfillable order, and the ledger cannot say when it went wrong.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Stock can be received, reserved and shipped, and availability never goes negative in a single-threaded run.
- A stock level is an object with on-hand and reserved as separate fields, and reservations have an explicit state enum — not a dict with a `pending` boolean.

### Senior — expected
- `available = on_hand - reserved` is the only sellable number, and the check-then-decrement is one critical section, so two threads cannot both claim the last unit.
- A multi-warehouse reservation is all-or-nothing: it either holds the full quantity or leaves every level exactly as it found it.
- Every negative movement is validated against `reserved`, not against zero.
- Commit and release are guarded transitions from `HELD`, so a retried payment webhook raises instead of decrementing twice.

### Staff — differentiators
- Names the abandoned hold unprompted: a crash between reserve and commit leaks stock forever, and the sweeper is a liveness mechanism, not a correctness one.
- Treats the event log as the authority and the stock level as a projection, then *proves* it by asserting replay equals the live number rather than claiming an audit trail exists.
- Says out loud that the in-process lock becomes a conditional `UPDATE ... WHERE on_hand - reserved >= n` across a real database, and that the ledger write and the audit write then need one transaction or an outbox.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Keeping one number per SKU. Without the on-hand/reserved split there is no honest way to represent
"promised but still here," and every design that starts this way ends up bolting on a
`pending_orders` table that means the same thing with worse invariants.

Checking availability and then reserving in two separate lock acquisitions. Time-of-check to
time-of-use is the entire bug class this problem is about, and releasing the lock between the two
reintroduces it perfectly.

Forgetting the hold expiry sweeper. Candidates almost always model reserve, commit and release,
and almost never mention what happens to a hold nobody resolves. Naming the leak is most of the
credit even if you do not implement it.

Allowing a negative cycle-count adjustment to push on-hand below reserved. It looks like a simple
subtraction and it silently breaks the invariant that makes the whole model work. The guard has to
compare against `reserved`, not against zero.

Putting reorder logic inside the ledger. It reads as convenient — you are right there when the
number drops — and it welds a purchasing policy onto the concurrency-critical path.

Treating the audit trail as a logging concern. If the log is best-effort and written after the
fact, it cannot be used to reconstruct state, and reconstruction is the reason it exists. Asserting
that replay equals the live projection is what separates an audit trail from a log file.

Ignoring which warehouse ships. A single global count is easier and answers none of the questions
that make multi-warehouse inventory interesting, including the follow-up about split shipments.

## Follow-up questions

1. **How do you reserve several SKUs atomically for one order?** Either take all the SKU locks in
   a canonical order inside one critical section, or model the order as a saga: reserve each SKU,
   and on any failure issue compensating releases for the ones that succeeded. The saga is what
   you use once the SKUs live in different services.
2. **How does this work across multiple processes or nodes?** The in-process lock becomes a
   database row lock or a conditional update — `UPDATE ... SET reserved = reserved + n WHERE
   on_hand - reserved >= n` — with the affected-row count telling you whether you won. That is
   optimistic concurrency and it scales further than pessimistic locking.
3. **How would you make availability reads cheap at storefront scale?** Serve them from a cache
   that is updated from the audit stream, and accept a small staleness on the product page while
   keeping the reservation path authoritative. Overselling is prevented at reserve time, not at
   browse time.
4. **What if a warehouse goes offline mid-order?** Allocation should consider warehouse health, so
   `AllocationPolicy` gains a filter step; existing holds at that site need a re-allocation path
   that releases and re-reserves elsewhere, which is only safe because release and reserve are
   already separate operations.
5. **How do you support backorders?** Let `reserve` return a partial plan plus a shortfall, and
   record the shortfall as a demand event. Incoming `receive` calls then check a queue of waiting
   demand before making stock generally available, which is where allocation fairness starts to
   matter.
6. **How do you handle FIFO or expiry-date picking?** Stock levels stop being a single integer per
   (SKU, warehouse) and become a list of lots with received dates. `AllocationPolicy` then chooses
   lots rather than warehouses, which is the same seam applied one level down.
7. **How do you reconcile a cycle count that disagrees with the ledger?** That is exactly what
   `adjust` is for — the discrepancy becomes an explicit, referenced, signed event rather than a
   silent overwrite, so the difference is attributable afterwards.
8. **What does the reorder monitor do about in-flight purchase orders?** It should net expected
   receipts against the reorder point, otherwise it re-suggests the same purchase every day until
   the truck arrives. That means the monitor needs a view of open POs, which is an argument for it
   being a separate service subscribing to the stream rather than a class inside this one.

## Complexity

Let `W` be the number of warehouses stocking a SKU and `E` the number of audit events.

`receive`, `adjust`, `on_hand` and `level` are O(1) dictionary operations plus an O(subscribers)
fan-out. `reserve` is O(W log W) — dominated by the policy's sort of candidate warehouses — plus
O(W) for the allocation loop and its audit writes. `commit` and `release` are O(A) in the number
of allocations the reservation spans, which is at most `W`.

`available(sku)` with no warehouse argument scans the level map and is O(number of stocked
(SKU, warehouse) pairs); a per-SKU index would make it O(W), and is worth adding the moment the
storefront calls it on every page view. `expire_holds` is O(R) in the number of live reservations,
so a real system indexes holds by expiry time in a heap instead.

`replay_on_hand` is O(E) — a full scan of history, which is fine for an audit operation and is
precisely why the projection exists for the read path.

Space is O(stocked pairs) for levels, O(live reservations) for holds, and O(E) for the audit
trail, which grows without bound and would be compacted by periodic snapshotting in production.

## Run it

```bash
python3 problems/inventory-management/solution.py
```

The demo stocks one SKU across three warehouses, reserves nine units under the nearest-first
policy and shows the split plan, then reserves the same quantity again under most-stock-first to
show the seam producing a different answer from identical data. It demonstrates that a hold moves
availability without moving on-hand, watches the reorder observer fire without the ledger knowing
it exists, and then walks four failures the design is built to catch: a double commit, an
oversell, a cycle-count adjustment that would strand a reservation, and an abandoned hold swept by
the expiry sweeper. It closes by replaying on-hand from the audit trail and asserting it matches
the live ledger.
