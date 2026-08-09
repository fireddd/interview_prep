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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
