# Stock Brokerage

> Design the matching engine: a limit order book with price-time priority, market, limit and stop
> orders, partial fills, and the portfolio accounting that every fill settles into.

**Archetype:** Payment & Ledger · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/stock-brokerage)

## Problem

An exchange is, at bottom, one data structure and one rule. The data structure is the order book:
resting buy orders sorted by descending price, resting sell orders sorted by ascending price, and
within each price a queue in arrival order. The rule is price-time priority — a taker takes the
best price available, and among orders at the same price, the one that got there first fills
first. Everything else in a brokerage is layered on top of that.

Getting it right is more subtle than it looks. An incoming order does not fill against one resting
order, it sweeps: it consumes the whole best level, then the next, then the next, until either it
is filled or the book stops crossing its limit. Every stop along the way can produce a partial
fill, so both sides need to track filled versus remaining rather than a boolean. The execution
price is the *resting* order's price, not the taker's, because the maker posted first and the
taker gets the price improvement — a candidate who charges the taker their own limit price has
built something that quietly overcharges every aggressive buyer.

Then there are the order types. A limit order rests when it does not cross. A market order never
rests: it takes whatever is there and cancels the rest, because a market order that sat on the
book would be an order to buy at any price forever. A stop order is not on the book at all — it is
a conditional instruction that watches the trade tape and becomes a market order the moment the
tape trades through its trigger. And behind all of it, every fill has to settle into somebody's
positions: quantity, average cost, realised profit, cash. That accounting has the same exactness
requirement as any ledger, which is why the prices are integers.

## Requirements

### Functional

1. Accept limit, market and stop orders on either side of a symbol, rejecting orders that are
   missing the price their type requires.
2. Match a taker against the opposite side of the book by price, then by arrival time within a
   price, sweeping across levels until it stops crossing.
3. Execute at the resting order's price, so the taker receives any price improvement.
4. Support partial fills on both sides, tracking filled and remaining per order.
5. Rest the unfilled remainder of a limit order; cancel the unfilled remainder of a market order.
6. Park stop orders off-book and trigger them into market orders when the last traded price
   reaches the stop, including stops triggered by a trade that a previous stop caused.
7. Cancel a resting order, and refuse to cancel one that is already filled or cancelled.
8. Expose the book: best bid, best ask, and aggregated depth per side.
9. Settle every fill into both counterparties' portfolios, maintaining position quantity, exact
   average cost, cash and realised profit, and refusing a sell that would go short.

### Non-functional

Prices are integer minor units — a tick size expressed as a float accumulates error across a
day's ticks and makes two orders at "the same price" hash differently. Matching is thread safe:
two takers hitting the same level concurrently must not both fill the same resting size.
Cancellation is O(1) and does not force a heap rebuild. The book must never be crossed after
matching completes: the best bid is always strictly below the best ask. Order identity and time
priority come from a monotonic sequence number rather than a wall clock, so the engine is
deterministic and immune to clock skew.

### Out of scope

Self-trade prevention and wash-trade surveillance, margin, buying power and risk checks before
acceptance, short selling (positions are long-only here), auctions and opening and closing
crosses, circuit breakers and limit-up/limit-down bands, market data dissemination and the FIX or
binary protocol layer, clearing and settlement beyond the in-memory portfolio, corporate actions,
fees and commissions, and persistence or replay of the tape.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Money` | A price or cash amount in integer minor units; ordered so prices sort naturally. |
| `Side` | Buy or sell, and which side is its opposite. |
| `OrderType` | Market, limit or stop. |
| `OrderStatus` | New, partially filled, filled, cancelled, pending trigger. |
| `Order` | An instruction with quantity, fill progress, a sequence number, and its own validation. |
| `Trade` | An immutable execution: symbol, price, quantity, both order ids and both accounts. |
| `Allocator` | Abstract rule for splitting a taker's quantity among orders at one price level. |
| `PriceTimePriority` | FIFO allocation — the equity market default. |
| `ProRataAllocator` | Size-proportional allocation with deterministic remainder handling. |
| `OrderBook` | One symbol: price heaps over FIFO queues, crossing logic, sweeping, cancellation. |
| `Position` | Quantity plus total cost basis, from which average cost is derived exactly. |
| `Portfolio` | Cash, positions and realised profit; applies fills and refuses to go short. |
| `MatchingEngine` | Owns books, parked stops, the trade tape and settlement into portfolios. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every id lookup raises a `BrokerageError` on a miss — `UnknownOrderError` for an order, `UnknownAccountError` for a portfolio owner. A caller never sees a bare `KeyError`.

Prices and cash cross this boundary as `Money(minor: int, currency: str)` — a whole number of
ticks. A `float` raises `TypeError` at construction and is not merely discouraged: two orders
entered at 50.10 as floats can hash to different price levels, at which point the book stops
crossing itself and the bug is invisible until someone reconciles the tape. Every fill, every
position and every cash movement below is exact integer arithmetic; nothing rounds.

### `open_account(owner, cash, holdings={}) -> Portfolio`
Seeds a portfolio. `holdings` maps symbol to `(quantity, average_cost)` and is converted to a total
cost basis on the way in.
- **Caller must** open an account before submitting for it. There is no lazy account creation.

### `submit(account, symbol, side, type_, quantity, *, limit_price=None, stop_price=None) -> tuple[Order, list[Trade]]`
The whole engine in one call.
- **Caller must** supply the price its order type requires: a limit price for `LIMIT`, a stop price
  for `STOP`, and **no** limit price for `MARKET`. **Raises** `InvalidOrderError` before anything is
  recorded — a rejected order never gets an id in the book.
- **Guarantees** price-time priority. A taker sweeps the opposite side best price first, and within
  a price, earliest arrival first, until it is filled or the book stops crossing its limit. Arrival
  order comes from a monotonic sequence number, not a wall clock, so priority is immune to clock
  skew and is reproducible.
- **Guarantees** each fill executes at the **resting** order's price, not the taker's. A sweep
  across three levels therefore returns three trades at three prices, not one blended average, and
  an aggressive buyer receives the price improvement rather than paying their own limit.
- **Guarantees** a `LIMIT` order's unfilled remainder rests on the book; a `MARKET` order's
  unfilled remainder is cancelled and never rests.
- **Guarantees** after the call returns, the book is not crossed: the best bid is strictly below
  the best ask.
- **`STOP` returns immediately** with `([], PENDING_TRIGGER)`. A stop is not liquidity and is not on
  the book — it watches the tape and becomes a market order when the last traded price reaches its
  trigger.
- **The returned trade list is not only your order's fills.** If your trade trips a resting stop,
  that stop's executions — and any stop those trip in turn — are appended to the same list, because
  they run inside the same critical section as the print that triggered them. Read
  `trade.buyer` / `trade.seller` if you need to attribute them.
- **Not atomic on the settlement failure path.** The short-sell check lives in the portfolio, at
  settlement, *after* matching has already mutated the book and appended to the tape. A sell that
  would go short therefore raises `InsufficientPositionError` with the book already changed. That
  is a known gap in this contract, and the reason a real broker does risk checks pre-trade.

### `cancel(symbol, order_id) -> Order`
- **Guarantees** O(1). The order is flagged rather than unlinked, and it is skipped the next time
  its level is visited — so a cancelled order still occupies memory until something sweeps that
  price.
- **Raises** `UnknownOrderError`, and `OrderNotCancellableError` if the order is already filled or
  already cancelled. These are deliberately distinct: the first is a client bug, the second is a
  race the client lost, and only the second is worth retrying against a fresh order.

### Read-only views

`tape` is a snapshot tuple of every execution, in engine order; a `Trade` is frozen, so it can be
handed on without a defensive copy. `last_price(symbol)` is the price of the most recent print, or
`None` before the first trade. `portfolio(owner)` returns the **live** portfolio — its positions
and cash change under you as fills settle, so read the fields you need rather than holding it and
comparing later. Position average cost is derived from an exact integer cost basis, never stored,
so it cannot drift from the quantity.

`book(symbol)` returns the live order book for `best_price` and `depth`. Depth is a
point-in-time snapshot and it is **not** a reservation — never check depth and then size an order
against it; submit and read the fills you actually got. The book itself carries no lock of its
own; it is safe only because the engine serialises every mutation.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it.

### V1 — two sorted lists, fill the head

Bids sorted descending, asks ascending, prices as floats. An incoming order takes the head of the
opposite list if it crosses, otherwise it is inserted in place.

**What breaks.** A 500-share buy meets 100 @ 50.10 and 400 @ 50.11. It fills 100 and rests the
other 400 at its own limit — above the best ask — so the book is now crossed and stays that way.
Filling is a *sweep* across levels with a partial fill at each stop, not one exchange. Meanwhile
50.10 entered twice as a float lands in two different levels that never match each other.

### V2 — price heaps over FIFO deques, `Money` in ticks

Each side is a min/max heap of integer prices over a `deque` per price, so time priority is the
queue and best price is the heap head. `Order` tracks `filled` and `remaining`; every fill prints
at the *resting* price, so the taker keeps the improvement.

**What breaks.** Cancellation, which is the most common operation on a real book. Unlinking an
order from the middle of its deque is O(n), and emptying the level forces a heap rebuild.

### V3 — tombstone the cancel, sweep levels lazily

`cancel` flips `is_open` and leaves the order in place; `best_price` pops prices only when it
finds their level empty. One `RLock` on `MatchingEngine` serialises find-and-fill — re-entrant
because `_fire_stops` calls `_execute` again for a stop the print just tripped.

**What it costs.** A cancelled order holds memory until something sweeps its price, and the whole
engine serialises on one lock. And the short-sell check lives in `Portfolio.apply`, *after* the
book has mutated and the tape has been appended — so `InsufficientPositionError` leaves a trade
printed. That is why real brokers check risk pre-trade. Name that gap; do not build it unprompted.

## Design patterns

**Strategy** is `Allocator`. Price-time priority is the rule almost everywhere, but pro-rata
allocation is genuinely used in some futures markets, and the difference is entirely local to one
price level. Making it an injected object means `OrderBook.match` contains no branch on allocation
policy, and the demo shows the same 40-share order splitting 40/0 under FIFO and 30/10 under
pro-rata with one constructor argument changed.

**State machine** lives on `Order`. `record_fill` is the only path that changes status, and it
derives `FILLED` versus `PARTIALLY_FILLED` from the remaining quantity rather than trusting a
caller to set it. `cancel` refuses on anything already terminal. The `PENDING_TRIGGER` state is
what keeps stop orders out of the book — they are orders, but they are not liquidity.

**Value object** covers `Money` and `Trade`, both frozen. A `Trade` is a fact, and making it
immutable means the tape can be handed to anyone without a defensive copy.

**Facade** is `MatchingEngine`. `OrderBook` knows nothing about portfolios, cash or stops; the
engine composes book matching with settlement and stop triggering. That split is what makes the
book unit-testable against a plain list of orders with no accounts in sight.

**Lazy deletion** is the implementation trick worth naming. A cancelled order stays in its FIFO
queue and a drained price stays on the heap until something next visits it. Cancellation is
therefore O(1), which matters because in real markets the overwhelming majority of orders are
cancelled rather than filled.

## Key decisions and trade-offs

I chose integer minor units for price over `Decimal` or float. Prices in equities are on a fixed
tick grid — cents, or sub-penny increments that are still a fixed grid — so an integer count of
ticks is the natural representation, comparisons are exact, and `Money` is hashable in a way that
makes "the same price" mean the same dict key. Float would be disqualifying: two orders entered at
50.10 that hash differently would sit at two different price levels and the book would silently
stop matching. I would move to `Decimal` only for an instrument with a genuinely variable tick
size, and even then I would quantise to the tick on entry.

I chose two heaps of FIFO queues over a single sorted structure per side. The operations that
matter are "find the best price" and "append at a price", and a heap plus dict gives O(log P) and
O(1) for those. A balanced tree or a `SortedDict` would additionally give ordered traversal for
deep market data, which is why real engines often use one; my depth query pays an O(P log P) sort
instead, which is fine because depth is a read-mostly display concern and matching never needs it.
I would flip to a tree the moment full-depth market data became a hot path.

I chose lazy deletion for cancels over eager removal. Eagerly removing an order from the middle of
a deque is O(n), and removing its price from the heap is O(P) plus a re-heapify. Lazy deletion
makes cancellation a status flag and pushes the cleanup into the matching path, which is already
walking the level. The cost is memory: a book that is 95 percent cancelled orders holds them all
until something sweeps that price. Production engines fix this with an intrusive doubly-linked
list per level plus an order-id index, giving O(1) unlink and no garbage; that is the right
follow-up and it does not change any interface here.

I chose to execute at the maker's price rather than the taker's. This is what exchanges do and it
is not arbitrary: the maker committed to a price first and bears the adverse-selection risk of
resting, so the taker pays no worse than they asked and often better. Charging the taker their own
limit would make every fill worse for aggressive orders and would make a market order meaningless,
since a market order has no price of its own.

I chose to track a position as quantity plus total cost basis rather than quantity plus average
cost. Storing the average forces a division on every buy and then a multiplication on every sell,
and the rounding error compounds; storing the total keeps every intermediate exact and derives the
average only for display. Relieving basis on a sell is proportional integer arithmetic —
`basis * sold // quantity` — which conserves the remaining basis exactly and cannot invent a
fractional cent. If the product needed tax-lot accounting, FIFO or specific-identification lots
would replace the single basis number, which is a change inside `Position` alone.

## Concurrency and failure modes

The order book is the contended resource and the race is the classic one: two market buys arriving
at once, both reading a resting sell of 100 shares, both filling it, and the book handing out 200
shares that only ever existed as 100. `MatchingEngine` takes an `RLock` across the whole of
`submit`, so the read-decide-mutate sequence for a taker is atomic. It is an `RLock` rather than a
`Lock` specifically because `_fire_stops` re-enters `_execute`, and a triggered stop must run
inside the same critical section as the trade that triggered it — otherwise another taker could
interleave between the print and the stop.

`OrderBook` itself is deliberately unsynchronised. It is owned by the engine and never touched
directly by callers, so adding a second lock inside it would buy nothing and create a lock-ordering
hazard. That is the honest answer to "why is there no lock here" — there is no independently shared
mutable state.

What still breaks. One global lock means every symbol serialises on the same mutex, which is
exactly the wrong shape for an exchange; the fix is a lock per book, or better, a single-threaded
matching thread per symbol fed by a queue, which is what real engines do because it removes the
lock entirely and makes the sequence number the total order. Stop triggering is recursive: a stop
that triggers a trade that triggers another stop is handled, but a pathological chain could
cascade, and there is no circuit breaker to stop it. Cancelled orders leak memory until their
level is swept. There is no self-trade prevention, so an account can trade with itself; that is
listed as out of scope but it is a real regulatory requirement. And the portfolio's short check
happens at settlement rather than at order entry, so a sell that will go short is discovered after
it has already matched, which in a real broker must be a pre-trade risk check.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A market buy for more shares than the best ask level holds. It must sweep
> level by level, printing each fill at the **resting** order's price rather than one blended
> average, and the last print may trip a resting stop that becomes a market order and sweeps again
> — all inside the same critical section, before any other taker is allowed in.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- A limit order rests, a crossing order fills, and prices are integer ticks — a `float` price is an
  automatic fail here, because two orders at "the same price" that hash differently split into two
  levels and the book quietly stops matching.
- Orders carry `Side`, `OrderType` and `OrderStatus` enums with filled/remaining quantities, not a
  `done` boolean.

### Senior — expected

- Matching sweeps levels rather than filling against one resting order, and partial fills are
  tracked on both sides.
- Execution price is the maker's, and the candidate can say why: the maker posted first and bears
  the adverse-selection risk, so the taker gets the improvement.
- Time priority comes from a monotonic sequence number, not `time.time()`, so the engine is
  deterministic and two orders in the same millisecond still have an order.
- The read-decide-mutate of a taker is one critical section, so two concurrent market buys cannot
  both fill the same resting 100 shares.

### Staff — differentiators

- Recognises that a stop triggered by a trade must execute inside the same critical section as that
  trade, and that the trigger chain is recursive with no circuit breaker on it.
- Names lazy deletion as a deliberate memory-for-latency trade and knows the production answer —
  an intrusive linked list per level plus an order-id index — without changing any interface.
- Points out that the short check at settlement is too late and belongs in pre-trade risk, and that
  one global lock across all symbols is the wrong shape for an exchange when a matching thread per
  symbol removes the lock entirely.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×1 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Matching one resting order and stopping. An incoming order sweeps levels; the test that catches
this is a market order larger than the best level.

Charging the taker their own limit price. It looks harmless in a demo where the prices are equal
and it is wrong in every case where they are not.

Losing time priority. Using a dict or a set for the orders at a price, or re-sorting a level on
every insert, destroys the guarantee that arriving first means filling first — which is the one
property market participants care most about.

Letting a market order rest. A market order with no counterparty must be cancelled, not posted; a
resting market order is an unbounded liability.

Rebuilding the heap on every cancel. It turns the most common operation in the system into the
most expensive one.

Treating stop orders as book liquidity. A stop is invisible until it triggers; putting it on the
book makes it match early and leaks the trader's intent.

Storing average cost instead of total basis, and then discovering the position's cost drifts by a
cent every time it is partially sold.

Using floats for price. Two orders at "the same" price that do not compare equal is the specific
failure, and it produces a book that looks correct and does not match.

## Follow-up questions

1. **How do you make cancellation O(1) without leaking memory?** Give each level an intrusive
   doubly-linked list and keep an order-id index to the node. Unlink is then O(1) and the level
   shrinks immediately, at the cost of writing your own list rather than using `deque`.
2. **How would you add immediate-or-cancel and fill-or-kill?** IOC is the market-order path applied
   to a limit: match, then cancel the remainder instead of resting. FOK needs a dry run first —
   walk the book counting available crossing quantity, and only execute if it covers the full size.
3. **How do you add iceberg orders?** Give the order a display quantity and a hidden reserve. When
   the displayed part fills, replenish it and re-queue it at the back of the level, which is what
   makes icebergs lose time priority on each refill.
4. **How do you prevent self-trading?** Filter the taker's own orders out of the resting list at
   each level and decide a policy for the leftover — cancel the incoming, cancel the resting, or
   cancel both. Whichever you choose, the sweep loop needs a no-progress guard so it cannot spin
   on a level it may not trade with.
5. **What changes when one process handles a thousand symbols?** Shard by symbol: one lock or one
   matching thread per book, with a queue in front. Since no order touches two symbols, this
   parallelises cleanly and removes the global lock that this implementation uses for clarity.
6. **How would you support stop-limit orders?** The trigger logic is unchanged; on firing, the
   order becomes a limit rather than a market order. That is a field on `Order` and two lines in
   `_fire_stops`, which is the point of keeping the trigger separate from the order type.
7. **How do you produce a level-2 market data feed?** Publish a delta per book mutation rather than
   snapshotting depth, and keep a sequence number so a consumer can detect gaps and resynchronise
   from a periodic snapshot.
8. **How do you handle tax lots rather than a single average cost?** Replace `Position.cost_basis`
   with a list of lots and pick a relief policy — FIFO, LIFO, highest-cost-first. Everything
   outside `Position` is unaffected, which is a good sign the decomposition is right.

## Complexity

Resting a limit order is O(log P) in distinct price levels, dominated by the heap push, and O(1)
when the level already exists. Finding the best price is O(1) amortised, with the lazy pops
charged to the cancels that created them. Matching a taker is O(K + F log P) for K resting orders
examined and F levels fully consumed. Cancellation is O(1). Depth is O(P log P + N) because it
sorts the levels, and it is a display query rather than part of the matching path.
`PriceTimePriority.allocate` is O(R) in the resting orders at a level; `ProRataAllocator.allocate`
is O(R log R) for its remainder sort. Portfolio updates are O(1) per fill. Space is O(N) orders
plus O(P) levels per book, plus an unbounded tape that a real system would roll to storage.

## Run it

```bash
python3 problems/stock-brokerage/solution.py
```

The demo posts liquidity at two ask levels, sends a market buy that sweeps both and partially
fills the far level, and asserts that the two orders resting at the same price fill in arrival
order. It then rests a non-crossing limit, cancels it and refuses the second cancel, parks a
stop-loss and shows it firing as a market sell the moment the tape prints through its trigger,
reports the resulting position with its exact average cost and realised loss, checks that every
share sold was bought by someone across the whole tape, and finally runs the same price level
through the pro-rata allocator to show the split change with no other code touched.
