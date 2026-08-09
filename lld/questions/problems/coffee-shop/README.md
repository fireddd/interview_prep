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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Money` | Exact amount in integer minor units; refuses float and cross-currency arithmetic. |
| `apply_rate` | The single Decimal-rate-to-cents conversion, used by sales tax. |
| `Size` | The cup sizes, carrying ounces, because add-on price scales with volume. |
| `Recipe` | Immutable shared definition of a base drink: prices per size, prep time, included pumps. |
| `Beverage` | The recursive interface: size, description, cost, prep time, receipt components. |
| `BaseDrink` | A recipe in a cup — the innermost object of every chain. |
| `Condiment` | The decorator base: wraps a beverage, delegates size, adds a label and a surcharge. |
| `MilkChoice` | Milk substitution priced per ounce of cup. |
| `ExtraShot` | Espresso shots: flat price each, real time on the machine. |
| `Syrup` | Charged per pump above the number the cup size includes. |
| `WhippedCream` | Flat-price topping, the simplest decorator. |
| `Decaf` | A free modifier that still appears on the ticket. |
| `MilkKind` | The milk options and their per-ounce upcharge. |
| `Menu` | Recipe catalogue and the entry point to the builder. |
| `DrinkBuilder` | Fluent assembly of a condiment chain. |
| `OrderItem` | A beverage and a quantity, with its line total. |
| `OrderState` | The lifecycle states. |
| `Order` | Items, money, the state machine, and the outstanding-drink counter. |
| `Channel` | In-store or mobile — what the priority policy reads. |
| `Ticket` | One drink for one barista, with the sequence number that makes ordering total. |
| `QueuePolicy` | How the next drink is chosen. |
| `FifoPolicy` / `MobileFirstPolicy` / `ShortestDrinkFirstPolicy` | Fair, channel-priority and throughput-maximising orderings. |
| `WorkQueue` | Blocking priority queue with a `Condition`, closed for a clean shutdown. |
| `Barista` | Consumer thread: pulls tickets, drives order state, records stats. |
| `BaristaStats` | Drinks made, tickets discarded, seconds of bar time. |
| `CoffeeShop` | Facade: menu, tax rate, queue, baristas, receipts. |
| `ShopError` | Base exception; state, empty-order, unknown-recipe and size errors specialise it. |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a class per drink on the menu

`Latte`, `OatLatte`, `OatLatteExtraShot`. Each one knows its own price and prep time, and the menu
is a dict of them. Nothing is clever and nothing is wrong for a shop selling eight drinks.

**What breaks.** Six bases × five milks × four syrups × shots × whipped cream is a class list
nobody can maintain, and "grande latte, oat, two pumps vanilla and one hazelnut" has no class at
all — the customisations *compose*, and a class hierarchy cannot.

### V2 — condiments wrapping a beverage

A `Condiment` wraps a `Beverage`, implements `label()` and `surcharge()`, and inherits recursion,
receipts and resizing. `components()` builds the itemised receipt by walking the chain, and
`resized()` rebuilds it. Delegating `size` rather than storing it is what lets `Syrup._included()`
reach the `BaseDrink` and charge five pumps of vanilla differently in a venti (four included) than
in a tall (three).

**What breaks.** The bar. An order of five drinks is one unit of work, so one barista makes all
five while three stand idle, and there is no defined moment at which the order becomes ready —
"is it done?" is answered by looking.

### V3 — one ticket per drink on a shared queue

`place` sets `_outstanding` to the drink count and fans the order out into `Ticket`s; baristas pull
from a `WorkQueue`. `complete_one` decrements and transitions to `READY` inside one critical
section, so two baristas finishing the last two drinks of an order neither both fire it nor
both miss it.

**What breaks.** A plain FIFO deque is fair and the shop still wants mobile pre-orders first at
08:00 and shortest-first during the rush. Closing time is worse: baristas parked in `take()` either
block forever or the queue is dropped with drinks unmade. And a cancelled order's tickets are
already in the queue, where cancellation cannot reach them.

### V4 — a policy-keyed queue with an explicit close

Shipped. `QueuePolicy.key(ticket)` returns a tuple that always ends in `ticket.sequence`, so
ordering is total and two tickets are never compared by object identity. The alternatives are named
with their cost stated rather than hidden: `MobileFirstPolicy` starves the customer standing at the
counter, `ShortestDrinkFirstPolicy` starves the elaborate drink. `close()` flips a flag and
`notify_all`s, and `take()` returns `None` only once the queue is closed **and drained**, so
baristas exit having made every ticket. Cancellation is handled where it can be: `Barista._make`
re-checks the order state on pickup and discards.

**What it costs.** Discarding at pickup means a cancelled order's tickets still sit in the heap and
still get popped — cheap, and honest about the fact that a heap has no removal. `Syrup._included`
walks the chain to the base on every price, O(depth) per lookup. And a drink already begun when the
order is cancelled is still made: you cannot un-pour a shot, so the counter simply stops.

## Design patterns

**Decorator** is the reason this problem is a classic and it is the spine of the file.
`Condiment` implements `Beverage` and holds a `Beverage`, so `cost`, `description`, `prep_seconds`
and `components` all recurse down the chain and a caller holding the outermost wrapper gets the
whole answer. Two details make it more than the textbook version. The first is that `size` is a
property delegated up the chain, so `MilkChoice` can price itself against the cup it will
eventually be in — without that, a decorator cannot depend on the base and half of real add-on
pricing is inexpressible. The second is `resized`, which rebuilds the entire chain immutably: the
customer upgrading a grande to a venti reprices every add-on automatically, and the demo asserts
that oat milk alone goes from 0.60 to 1.00 in the process.

**Builder** is `DrinkBuilder`, and it exists because `WhippedCream(Syrup(ExtraShot(MilkChoice(
BaseDrink(...)))))` is unreadable and is written inside-out. The fluent form reads in the order the
customer says it, and adding a condiment class costs one method here.

**Flyweight** is `Recipe`. Four recipe objects serve every drink ever ordered; the only per-drink
state is the cup size and the wrapper chain. It matters because the price table and the included
pump counts are shared configuration, not per-order data.

**State machine** is `Order`, with the legal transitions in a module-level table and
`transition_to` as the only mutator. Every business rule that sounds like "you cannot do X once Y"
becomes an absent entry in that table rather than a scattered guard clause, and the order's history
is a list of (state, time) pairs because "when did this order go on the bar" is a real question.

**Strategy** is `QueuePolicy`, three implementations of one `key` method, injected into the queue.
It is the answer to "how would you prioritise mobile orders" being a one-line change.

**Producer/consumer** is `WorkQueue` and `Barista`. The till produces tickets, barista threads
consume them, and a `threading.Condition` handles the blocking wait and the shutdown signal. The
queue is a heap rather than a FIFO precisely so the policy can reorder it.

**Facade** is `CoffeeShop`, which composes the menu, the tax rate, the queue and the baristas so a
caller writes `shop.place(order)` rather than assembling tickets by hand.

## Key decisions and trade-offs

I chose decorators over a drink object with a list of add-ons. The list version is easier to
serialise and easier to display in a UI, and it puts every pricing rule in one method that grows a
branch per add-on. The decorator version distributes each rule into the class that owns it, so a
new add-on is a new class and nothing else changes — which is the whole Open/Closed argument, and
it is worth the cost that the object graph is now a chain you have to walk to answer questions like
"does this drink have oat milk". I would flip to a list of typed modifier objects if the system
needed to query and filter by modifier constantly, for example for allergen reporting, because
walking a chain for that is worse than iterating a list.

I chose to make `size` a property delegated through the decorators rather than a parameter passed
to `cost()`. Passing it in would be simpler and it would make `Beverage.cost(size)` a lie —
different components would be free to disagree about the size. Delegating means the base holds the
single source of truth and every wrapper sees the same value. The consequence is that resizing has
to rebuild the chain, which is why beverages are frozen and `resized` returns a new object.

I chose one ticket per drink rather than one ticket per order. Per-order is simpler and it makes a
four-drink order block one barista while two stand idle. Per-drink lets an order be worked in
parallel, at the cost of needing the outstanding counter and the "who marks it ready" question,
which is the concurrency content of the problem. The demo shows twelve orders and thirty-six
drinks spread evenly across three baristas, which per-order tickets could not do.

I chose to let a barista discover cancellation when it picks up the ticket rather than removing
tickets from the heap. Removing from a binary heap by identity is O(n) and needs a second index,
and the tickets involved are about to be discarded anyway. The cost is bounded waste — a barista
briefly holds a ticket it will not make — and the benefit is that cancellation is O(1) and touches
only the order. This is the standard "lazy deletion" trade, and the demo asserts all four tickets
of the cancelled order are discarded unmade.

I chose to accumulate preparation seconds rather than sleep them, with a millisecond of real pace
only so the demo's threads interleave visibly. A simulation that sleeps its model time takes
minutes to run and turns every assertion into a flaky one. Keeping model time as data means the
demo asserts exactly that total bar time equals the sum of the recipes, which a sleeping version
could never assert.

I chose to let `IN_PROGRESS` transition to `CANCELLED` and to say in a comment that the shop has
already paid for the milk. The alternative — cancellation only before preparation — is cleaner and
wrong: customers walk out, and the system should record what happened rather than refuse to. The
line is drawn at `READY`, because a made drink is either collected or wasted, and neither is a
cancellation.

## Concurrency and failure modes

The shared mutable state is the work queue and, inside each order, the state and the outstanding
counter. The queue is a heap guarded by a `threading.Condition`: producers push and notify,
consumers wait while it is empty and not closed, and `close` sets the flag and wakes everyone so
the barista threads return rather than blocking forever. That last part is the piece people forget
— a producer/consumer design without a shutdown protocol leaves threads parked on a condition
variable and the process never exits.

Each `Order` owns an `RLock`, and the interesting critical section is `complete_one`: it
decrements the outstanding counter and, if it hit zero, performs the `READY` transition, both
under the same lock. Two baristas finishing the last two drinks of an order at the same instant is
the classic lost-update race, and splitting those two operations is how an order ends up READY
twice or never. `begin_preparation` is idempotent for the same reason: several baristas may pick
up drinks from the same order at once and only the first should move it to `IN_PROGRESS`. The lock
is reentrant because `place` and `cancel` call `transition_to` while already holding it.

What still breaks. Cancellation and preparation genuinely race: a customer who cancels at the
moment the last drink is finished may find the order already `READY`, in which case the transition
is refused and the drink is wasted, which is correct behaviour but must be handled at the till
rather than allowed to raise into a user's face. A barista thread that dies mid-drink loses that
ticket permanently — the order sits in `IN_PROGRESS` forever, and a real system needs a lease with
a timeout so an unfinished ticket returns to the queue. `MobileFirstPolicy` can starve in-store
customers indefinitely under sustained mobile load; the standard fix is ageing, which the policy
interface can express by folding wait time into the key. Nothing is persisted, so a crash loses the
queue. And the shop's clock is injected but the demo passes a constant, which means the recorded
history is ordered but not spaced — fine for assertions, misleading if you tried to compute
throughput from it.

## Expectations by level

Target level: **SDE-1 / Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two baristas finish the last two drinks of one four-drink order at the same instant. The counter decrement and the `READY` transition have to be a single step, or the order goes ready twice — or never, and the customer stands at the bar holding a finished drink the system still thinks is in progress. Separately: upgrading that order's grande to a venti must reprice every add-on, and a decorator that captured its surcharge at construction quietly keeps charging the grande price.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A drink is assembled from a base plus add-ons, and its description, price and prep time all come from the outermost object.
- Order state is an enum driven by a transition table, and money is integer minor units — not booleans and floats.

### Senior — expected
- A condiment reads the cup size through the chain rather than storing it, so size-dependent add-ons price correctly and `resized` reprices the whole drink.
- The order fans out to one ticket per drink, so a four-drink order is worked in parallel rather than blocking one barista.
- The outstanding-drink decrement and the `READY` transition happen under one lock, and `begin_preparation` is idempotent because several baristas hit it at once.
- The work queue has a shutdown protocol that wakes blocked consumers, so the process actually exits.

### Staff — differentiators
- Chooses lazy deletion for cancelled tickets *because* removing from a heap by identity is O(n) and the drinks are being discarded anyway, and states the bounded waste that buys.
- Names the cancel-versus-last-drink race as a real one, decides that refusing the transition is correct, and puts the handling at the till rather than in the customer's face.
- Notices that `MobileFirstPolicy` can starve in-store customers indefinitely, and that ageing fits the existing policy interface without changing it.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×2 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Enumerating combinations as menu items. Four bases, four milks, five syrups and two toppings is
hundreds of classes, and the first new syrup doubles it.

Putting the add-ons on the drink as boolean fields and summing them in one method. It works, and
every price change touches that one method, which is the Open/Closed violation this problem exists
to teach.

Writing decorators that cannot see the base. If `MilkChoice` cannot read the cup size, per-size
add-on pricing is impossible and candidates usually respond by moving the price into the base
class, which puts the milk pricing rule back where it started.

Making the beverage mutable so `size` can be changed in place. Two orders that share a beverage
then change together, and the receipt printed a moment ago no longer matches the price charged.

Using floats for prices. 3.95 + 0.80 + 1.80 is not what you expect, and the difference shows up as
a penny discrepancy in the till at the end of the day.

Modelling the order lifecycle as booleans — `is_paid`, `is_ready`, `is_cancelled`. Every
combination is representable including the impossible ones, and every method has to check three
flags in the right order.

One ticket per order. It looks simpler and it serialises a four-drink order onto one barista while
the others idle.

Doing the "decrement outstanding, then check if zero, then mark ready" dance without a lock. Under
two baristas it is wrong occasionally, which is the worst frequency for a bug.

Forgetting to close the queue. The demo hangs, and in production the process refuses to shut down.

Sleeping the real preparation time in tests. The suite takes minutes and the assertions become
timing-dependent.

## Follow-up questions

1. **How would you add a new syrup, or a new base drink?** A syrup is a `Recipe` price entry away
   from free — the `Syrup` decorator already takes the flavour as data. A new base drink is one
   `Recipe` in the menu. A genuinely new *kind* of customisation, like a temperature modifier, is
   one `Condiment` subclass and one builder method.
2. **How do you support combo pricing — a bundle of a drink and a pastry for less?** Not with a
   decorator: the discount is a property of the order, not the drink. It belongs at the order
   level as a promotion rule, which is exactly the `discount-engine` problem, applied to the
   subtotal and apportioned back to lines.
3. **How would you show the customer an estimated wait?** Sum `prep_seconds` over the tickets
   ahead of theirs and divide by the number of baristas — the queue already knows both. It is an
   approximation because the policy can reorder, which is a good place to discuss why priority
   queues make estimates lie.
4. **How would you stop mobile orders starving walk-ins?** Fold waiting time into the policy key so
   a ticket's priority improves as it ages. The policy interface takes the whole ticket, so this
   is a new implementation and no change anywhere else.
5. **What happens if a barista drops a drink?** A remake: push the ticket back onto the queue and
   increment the outstanding counter again. That is one method on `Order`, and it argues for
   making the counter the authority on readiness rather than the ticket count.
6. **How do you handle inventory — running out of oat milk?** A stock check at order time and a
   decrement when the drink is made, which introduces a second contended resource and the same
   check-then-act race as the outstanding counter. The interesting question is whether you reject
   at ordering or at preparation, and the answer is at ordering, because telling a customer at the
   bar is worse.
7. **The shop grows to twenty baristas. What breaks first?** The single lock in the queue, which
   every consumer contends for. Shard by station — espresso bar, cold bar, brew — which is really
   several queues and a routing rule derived from the recipe. That is a better answer than making
   the lock finer, because it matches how a shop is physically laid out.
8. **How do you make this survive a restart?** The order and its state machine are the durable
   part; the queue can be rebuilt by scanning for orders in `PLACED` or `IN_PROGRESS`. That is the
   argument for the state machine being explicit and timestamped rather than implied by which
   collection an order is sitting in.
9. **Why is `Recipe` separate from `BaseDrink`?** Because the recipe is configuration shared by
   every order and the base drink is per-order state. Merging them means each drink carries its own
   copy of the price table, and changing a price no longer changes anything already built.

## Complexity

Let `k` be the number of condiments on a drink, `n` the drinks in an order, and `q` the tickets in
the queue.

Every `Beverage` method is O(k) — one walk down the chain — and `components` is O(k) allocations
for the receipt. `Syrup.surcharge` walks to the base to read the included pump count, which is also
O(k); caching the base reference on construction would make it O(1) and is not worth the loss of
the trivially-correct recursive definition at k below ten. `resized` is O(k) and allocates a new
chain, which is the price of immutability.

`Order.subtotal` is O(n·k). `place` is O(drinks) to fan out tickets. State transitions are O(1)
dictionary lookups in the legal-transition table.

`WorkQueue.put` and `take` are O(log q) for the heap, under one lock; the policy key is computed
once at insertion, which matters because `ShortestDrinkFirstPolicy` walks the beverage chain and
you do not want that inside the comparison. Cancellation is O(1) on the order and lazily O(1) per
ticket when a barista discovers it, rather than O(q) to purge the heap.

Space is O(k) per drink, O(n·k) per order, and O(q) for the queue. The recipe table is shared, so
the menu costs nothing per order.

## Run it

```bash
python3 problems/coffee-shop/solution.py
```

The demo builds a grande latte with oat milk, two shots, six pumps of vanilla and whipped cream,
prints its component-by-component price and asserts the total equals the sum of the parts. It then
resizes the same drink to a venti to show the oat milk upcharge move with the cup, rebuilds the
identical customisations in reverse order to show surcharges commute, prices a free modifier, and
refuses a cold brew in a size it is not sold in. It prints a receipt with tax, walks an order
through placed, in progress, ready and collected while refusing three illegal transitions, drains
the same two tickets under three different queue policies to show the ordering change, and closes
with a morning rush: twelve orders and thirty-six drinks across three barista threads, all ending
`READY`, plus a cancelled order whose four tickets are discarded unmade.
