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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
