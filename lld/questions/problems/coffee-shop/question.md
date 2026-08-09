# Coffee Shop Ordering

> Drinks built by wrapping decorators, an order that can only move through legal states, and a
> queue two baristas can work at once.

**Archetype:** Rule / Pricing Engine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/coffee-shop)

## Problem


Model the ordering system for a coffee shop. A customer orders a grande latte with oat milk, two
extra shots, six pumps of vanilla and whipped cream; the till has to print an itemised receipt and
a total; the drink has to reach a barista, get made, and reach the customer.

The pricing is the part that looks trivial and is not. There are four base drinks and a dozen
add-ons, and the combinations are the product — you cannot enumerate them as menu items, and you
cannot hang them off the drink as a pile of boolean fields either, because then every price change
edits the same class and `if has_whipped_cream: total += 60` shows up in three different places.
The add-ons are also not independently priced: oat milk in a venti costs more than oat milk in a
tall because there is more of it, and a syrup pump only costs money past the number the cup size
already includes. So the customisation needs to know the size of the cup it is eventually attached
to, without any of them knowing about each other.

The second half is operational. An order is not a number, it is a lifecycle: drafted, placed, in
progress, ready, collected — and cancellable up to a point that the design has to name. Multiple
drinks on one order can be made by different baristas at the same time, so "is this order ready"
is a counter that two threads decrement, which is the one genuine race in the system. And the
queue is not FIFO by decree: mobile pre-orders arguably jump it, short drinks arguably jump it,
and whichever you pick you should be able to swap it out.

## Requirements


### Functional

1. Build a drink from a base recipe and any number of customisations, and get its description,
   price, preparation time and itemised component list from the outermost object.
2. Price each add-on correctly, including add-ons whose price depends on cup size and on what the
   size already includes.
3. Offer recipes in a restricted set of sizes and refuse a size a recipe is not sold in.
4. Compose an order of several items with quantities, and produce a receipt with subtotal, tax and
   total in exact minor units.
5. Move an order through a documented state machine, rejecting every transition that is not in the
   table, including editing an order that has already been placed.
6. Fan an order out into one work ticket per drink, so several baristas can work one order.
7. Order the work queue by a swappable policy — arrival order, mobile first, shortest first.
8. Run several baristas concurrently, marking an order ready exactly when its last drink is done.
9. Discard tickets belonging to a cancelled order rather than making the drinks.

### Non-functional

Money is exact: integer minor units, a `Decimal` tax rate, one rounding function. Drinks are
immutable value objects, so a beverage can be shared between orders, cached, or resized without
anyone mutating a shared object. The order state machine must be authoritative — no code path may
change state except through the transition table — and every state change is timestamped from an
injected clock. Barista concurrency is real threading with a blocking queue, and the demo must be
deterministic in what it asserts despite that, which means preparation time is accumulated rather
than slept.

### Out of scope

Payment, refunds and tips, which belong in a payment system. Inventory: this shop never runs out
of oat milk, though the extension point is obvious. Persistence, the point-of-sale UI, and the
customer-facing app. Loyalty programmes and promotions — the composable-discount problem is
`discount-engine`, and the two would meet at the order subtotal. Scheduling pickups for a future
time, and estimating wait times, which needs a queueing model rather than a queue.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every amount crossing this boundary is a `Money` in integer minor units. Tax is a `Decimal` rate
applied through one rounding function; no float touches a price.

### `menu.order(name, size=TALL) -> DrinkBuilder` → `.with_milk(...).with_shots(...).build()`
- **Guarantees** the built beverage answers `description()`, `cost`, `prep_seconds` and
  `components()` **from the outermost object** — a caller never walks the drink to price it.
- **Guarantees add-ons are priced against the cup they are actually in.** Oat milk in a venti costs
  more than oat milk in a tall, and a syrup pump is only charged past what that size already
  includes. The caller specifies size once, on the base.
- **Guarantees the beverage is immutable and shareable.** The same object may sit on two orders and
  be cached; `resized(size)` returns a **new** drink with every add-on repriced, and never mutates
  the original.
- **Raises** `UnknownRecipeError` for something not on the menu and `SizeUnavailableError` for a
  size that recipe is not sold in. Distinct on purpose: one is a typo, the other is a real menu
  constraint the till must show the customer.
- `components()` is the receipt line-by-line. It is a **guarantee that the parts sum to `cost`** —
  which is what makes an itemised receipt trustworthy rather than a re-derivation.

### `order.add(beverage, quantity=1) -> Order`
- **Raises** `OrderStateError` once the order has left `DRAFT`. An order is editable up to the
  moment it is placed and never after — there is no "just one more shot" path once a ticket exists.

### `shop.place(order) -> Order`
The handoff from till to bar.
- **Guarantees** one work ticket **per drink**, not per order, so a four-drink order can be worked
  by four baristas at once.
- **Guarantees** the outstanding-drink count is fixed at placement, so adding drinks later cannot
  desynchronise it — which is exactly why `add` is refused after `DRAFT`.
- **Raises** `EmptyOrderError` for an order with no drinks, and `OrderStateError` for one already
  placed. **Neither leaves a partial fan-out**: state transitions before any ticket is queued.
- **Does not guarantee ordering.** Tickets are served by the queue policy, so a mobile order placed
  second may be made first. FIFO is a policy choice, not a property of this method.

### `order.complete_one(at) -> bool` / `begin_preparation(at)`
Called by whoever is making the drinks.
- `complete_one` **guarantees the decrement and the `READY` transition are one atomic step**, and
  returns `True` to **exactly one** caller — the one that finished the last drink. Two baristas
  finishing the last two drinks at the same instant cannot both be told they closed the order, and
  cannot both leave it open.
- `complete_one` on a cancelled order returns `False` and changes nothing; it does not raise,
  because a barista finishing a drink for an order that was just cancelled has done nothing wrong.
- `begin_preparation` is **idempotent**: the first barista to pick up any drink moves the whole
  order, and the rest are no-ops rather than errors.

### `order.cancel(at)` / `collect(at)` / `transition_to(state, at)`
- **Guarantees** the transition table is the only authority. Every rule that sounds like "you
  cannot do X once Y" is an absent entry, not a scattered guard.
- **Guarantees cancellation is legal right up to `READY` and not after** — the shop has already
  paid for the milk, but a made drink is either collected or wasted, and neither is a cancellation.
- **Raises** `OrderStateError` naming both states, leaving the order unchanged. A customer
  cancelling at the instant the last drink lands will legitimately get this raise; **the caller must
  handle that race at the till**, not let it reach the customer.
- Cancelled tickets are **discovered by the barista at pickup, not removed from the queue**. A
  caller may therefore observe a small delay between cancelling and the work actually stopping.

### `shop.open()` / `shop.close()`
`close` shuts the queue and joins every barista. **Guarantees the threads exit rather than parking
on a condition variable forever** — a producer/consumer boundary without this is a process that
never terminates. Once closed, the shop does not restart.

### Read-only views
`order.state`, `order.history` (every state with its timestamp — "when did this go on the bar" is a
real question), `order.items`, `order.drink_count`, `order.subtotal`, `order.tax(rate)`,
`order.total(rate)`, `shop.receipt(order)`, `shop.orders`, `menu.names`, and each barista's `stats`.
- `state` and `items` are snapshots taken under the order's lock; `shop.orders` is a snapshot tuple.
- Money accessors are computed on demand, so a total read mid-assembly reflects that instant.
- Timestamps come from the **injected clock**; a caller that passes a constant gets an ordered but
  unspaced history, which is fine for assertions and misleading for throughput.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
