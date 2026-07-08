"""
=============================================================================
Day 67 (Machine Coding Round): STOCK EXCHANGE / ORDER MATCHING ENGINE
=============================================================================
Asked at: Groww, Zerodha (retail brokerages) and quant/market-making firms
Optiver, Jane Street.

You have 90 minutes. Build a correct, in-memory limit order book with a
matching engine for a single symbol. This problem is CORRECTNESS-CRITICAL:
the interviewer will read your trade prints and check exact fill prices,
quantities, and price-time priority. Guess the fill price wrong and you fail
regardless of how clean the code is.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Maintain a limit order book (LOB) for one symbol with a BUY (bid) side and a
SELL (ask) side. Orders arriving on one side match against resting orders on
the opposite side by PRICE-TIME PRIORITY: the best price is served first, and
within a price level, the order that arrived first (FIFO) is served first.
Matching produces Trade records; unfilled remainder of a LIMIT order rests on
the book.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Submit a LIMIT order (side, price, quantity). It matches against the
   opposite side while the price crosses (BUY matches asks priced <= its
   limit; SELL matches bids priced >= its limit), best price first, FIFO
   within a price level.
2. Partial fills: an order may be filled by several resting orders; a resting
   order may be partially consumed and keep the rest of its quantity.
3. Trade price = the RESTING (passive) order's price. The aggressor crosses
   the spread and trades at the price already on the book. This is the rule
   that gives price improvement to the aggressor and is the #1 thing checked.
4. Cancel a resting order by id (removes its remaining quantity from the book).
5. MARKET order: match at the best available price(s) regardless of limit;
   any unfilled remainder is discarded (a market order never rests).
6. Report best bid, best ask, spread, and depth (quantity at each price level).

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only. Python 3, standard library only (heapq, collections.deque).
- No input(). Single symbol, single thread; integer prices (paise/cents) and
  quantities keep arithmetic exact — never match on floats.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these in the room)
-----------------------------------------------------------------------------
- One symbol or many? (One here; a book-per-symbol map is trivial to add.)
- Trade price = resting or aggressor price? (Resting — standard exchange rule.)
- Do market orders that can't fully fill rest or get cancelled? (Cancelled.)
- Are prices integers (ticks)? (Yes — avoid float rounding on money.)
- Self-trade prevention, fees, order modify? (Out of scope unless asked.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
Multi-symbol routing, persistence, networking/FIX, fees, self-trade
prevention, stop / iceberg / GTC-expiry orders, auctions. Name them; skip them.

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- IOC (immediate-or-cancel): match what you can right now, cancel the rest —
  never rests. Enabled by the OrderType flag + a "rest remainder?" decision
  isolated to one place (see `_should_rest`). Shown in main().
- FOK (fill-or-kill): fill entirely or do nothing (dry-run the match first).
- Book-per-symbol: wrap the book in a dict keyed by symbol.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo:        main() runs; trade prices/quantities asserted exactly.
- Class design & SRP:  Order / Trade / PriceLevel / OrderBook each own one job.
- Extensibility & OCP: new order type = a flag + one branch in _should_rest;
                       matching loop untouched.
- Correctness & edges: price-time priority, partial fills, resting price,
                       empty-book market order, cancel of partially-filled.
- Cleanliness:         no dead code, integer money, small methods.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Side / OrderType (enum)  - BUY/SELL ; LIMIT/MARKET/IOC.
  Order                    - id, side, type, price, quantity, remaining, seq.
  Trade                    - aggressor id, resting id, price, quantity.
  PriceLevel               - a FIFO deque of resting orders at ONE price.
  OrderBook (engine)       - two sides, matches, cancels, reports depth.

Patterns & data structures & why:
  Price-time priority is two nested orderings, so we use two structures:
    * BEST PRICE selection -> a heap of prices per side. asks: min-heap
      (lowest sell first); bids: max-heap via negated prices (highest buy
      first). O(log n) to find/pop the best level.
    * TIME priority within a level -> collections.deque, FIFO. O(1) front ops.
  A dict {price -> PriceLevel} gives O(1) access to a level; the heap only
  chooses which price is best. Emptied levels are removed from the dict and
  cleaned lazily off the heap top (stale heap prices are ignored).
  Strategy-lite: order behavior differs only in `_should_rest`, so adding IOC
  is one branch, not a new matching loop (OCP).

-----------------------------------------------------------------------------
TIME BUDGET (90 min)
-----------------------------------------------------------------------------
  0-10  Clarify (resting price! integer ticks!) + sketch the two-structure LOB.
 10-25  Enums, Order, Trade, PriceLevel.
 25-55  OrderBook: best_bid/ask with lazy heap cleanup, the match loop.
 55-70  Cancel, depth, market orders.
 70-85  main(): assert exact fills + price-time priority.
 85-90  Live extension (IOC) + takeaways.
=============================================================================
"""

from __future__ import annotations

import heapq
from collections import deque
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional


class Side(Enum):
    BUY = auto()
    SELL = auto()


class OrderType(Enum):
    LIMIT = auto()
    MARKET = auto()
    IOC = auto()      # immediate-or-cancel (live extension)


@dataclass
class Order:
    order_id: str
    side: Side
    order_type: OrderType
    price: Optional[int]        # None for MARKET; integer ticks otherwise
    quantity: int
    remaining: int = 0
    seq: int = 0                # arrival sequence, for FIFO within a price level

    def __post_init__(self):
        if self.remaining == 0:
            self.remaining = self.quantity


@dataclass
class Trade:
    aggressor_id: str
    resting_id: str
    price: int                  # the resting order's price
    quantity: int
    seq: int = 0

    def __repr__(self):
        return (f"Trade(#{self.seq} {self.quantity}@{self.price} "
                f"aggressor={self.aggressor_id} resting={self.resting_id})")


class PriceLevel:
    """FIFO queue of resting orders at a single price (time priority)."""

    def __init__(self, price: int):
        self.price = price
        self._orders: deque[Order] = deque()

    def add(self, order: Order) -> None:
        self._orders.append(order)

    def front(self) -> Order:
        return self._orders[0]

    def pop_front(self) -> Order:
        return self._orders.popleft()

    def remove(self, order: Order) -> None:
        self._orders.remove(order)

    @property
    def is_empty(self) -> bool:
        return not self._orders

    @property
    def total_quantity(self) -> int:
        return sum(o.remaining for o in self._orders)


class OrderBook:
    """Single-symbol matching engine with price-time priority."""

    def __init__(self, symbol: str):
        self.symbol = symbol
        self._levels: dict[Side, dict[int, PriceLevel]] = {Side.BUY: {}, Side.SELL: {}}
        # Heaps of prices choosing the best level per side.
        self._bid_prices: list[int] = []    # max-heap via negated prices
        self._ask_prices: list[int] = []    # min-heap
        self._orders: dict[str, Order] = {}  # resting orders, for cancel/lookup
        self._seq = 0
        self._trade_seq = 0

    # ---- best-price accessors (lazy cleanup of stale heap entries) ----
    def best_ask(self) -> Optional[int]:
        while self._ask_prices:
            p = self._ask_prices[0]
            if p in self._levels[Side.SELL] and not self._levels[Side.SELL][p].is_empty:
                return p
            heapq.heappop(self._ask_prices)      # stale: level gone/empty
        return None

    def best_bid(self) -> Optional[int]:
        while self._bid_prices:
            p = -self._bid_prices[0]
            if p in self._levels[Side.BUY] and not self._levels[Side.BUY][p].is_empty:
                return p
            heapq.heappop(self._bid_prices)
        return None

    def spread(self) -> Optional[int]:
        bid, ask = self.best_bid(), self.best_ask()
        return None if bid is None or ask is None else ask - bid

    def depth(self, side: Side) -> list[tuple[int, int]]:
        """(price, total_quantity) per level, best price first."""
        levels = [lv for lv in self._levels[side].values() if not lv.is_empty]
        reverse = side is Side.BUY   # bids: high->low ; asks: low->high
        levels.sort(key=lambda lv: lv.price, reverse=reverse)
        return [(lv.price, lv.total_quantity) for lv in levels]

    # ---- submission / matching ----
    def submit(self, order: Order) -> list[Trade]:
        self._seq += 1
        order.seq = self._seq
        trades = self._match(order)
        if order.remaining > 0 and self._should_rest(order):
            self._rest(order)
        return trades

    def _crosses(self, incoming: Order, resting_price: int) -> bool:
        """Would `incoming` trade against a resting order at resting_price?"""
        if incoming.order_type is OrderType.MARKET:
            return True                          # market takes any price
        if incoming.side is Side.BUY:
            return incoming.price >= resting_price
        return incoming.price <= resting_price

    def _match(self, incoming: Order) -> list[Trade]:
        trades: list[Trade] = []
        opposite = Side.SELL if incoming.side is Side.BUY else Side.BUY
        best_fn = self.best_ask if incoming.side is Side.BUY else self.best_bid

        while incoming.remaining > 0:
            best_price = best_fn()
            if best_price is None or not self._crosses(incoming, best_price):
                break
            level = self._levels[opposite][best_price]
            resting = level.front()

            qty = min(incoming.remaining, resting.remaining)
            self._trade_seq += 1
            trades.append(Trade(
                aggressor_id=incoming.order_id,
                resting_id=resting.order_id,
                price=resting.price,             # <-- trade at the RESTING price
                quantity=qty,
                seq=self._trade_seq,
            ))
            incoming.remaining -= qty
            resting.remaining -= qty
            if resting.remaining == 0:
                level.pop_front()
                del self._orders[resting.order_id]
                # Level may now be empty; best_*() will clean the heap lazily.
        return trades

    def _should_rest(self, order: Order) -> bool:
        # LIMIT rests its remainder; MARKET and IOC never rest.
        return order.order_type is OrderType.LIMIT

    def _rest(self, order: Order) -> None:
        side_levels = self._levels[order.side]
        if order.price not in side_levels:
            side_levels[order.price] = PriceLevel(order.price)
            if order.side is Side.BUY:
                heapq.heappush(self._bid_prices, -order.price)
            else:
                heapq.heappush(self._ask_prices, order.price)
        side_levels[order.price].add(order)
        self._orders[order.order_id] = order

    def cancel(self, order_id: str) -> bool:
        order = self._orders.pop(order_id, None)
        if order is None:
            return False                          # unknown or already filled
        level = self._levels[order.side][order.price]
        level.remove(order)
        return True


# --------------------------------------------------------------------------
# Demo: correctness-first. Every trade's exact price/qty is asserted.
# --------------------------------------------------------------------------
def main() -> None:
    print("=== Day 67: Order Matching Engine ===\n")
    book = OrderBook("RELIANCE")
    counter = {"n": 0}

    def limit(side: Side, price: int, qty: int) -> Order:
        counter["n"] += 1
        return Order(f"O{counter['n']}", side, OrderType.LIMIT, price, qty)

    def market(side: Side, qty: int) -> Order:
        counter["n"] += 1
        return Order(f"O{counter['n']}", side, OrderType.MARKET, None, qty)

    # --- Build a resting book on both sides ---
    # Asks (sells) at 101 (two orders, FIFO), 102.
    a1 = limit(Side.SELL, 101, 10)   # O1
    a2 = limit(Side.SELL, 101, 5)    # O2  (behind O1 at 101)
    a3 = limit(Side.SELL, 102, 8)    # O3
    for o in (a1, a2, a3):
        assert book.submit(o) == []  # nothing to cross yet
    # Bids (buys) at 99, 100.
    b1 = limit(Side.BUY, 99, 7)      # O4
    b2 = limit(Side.BUY, 100, 4)     # O5
    for o in (b1, b2):
        assert book.submit(o) == []

    print(f"best bid={book.best_bid()} best ask={book.best_ask()} spread={book.spread()}")
    assert book.best_bid() == 100 and book.best_ask() == 101
    assert book.spread() == 1
    assert book.depth(Side.SELL) == [(101, 15), (102, 8)]
    assert book.depth(Side.BUY) == [(100, 4), (99, 7)]

    # --- Aggressive BUY LIMIT @ 101 for 12: fills O1(10)+O2(2) at RESTING 101 ---
    agg = limit(Side.BUY, 101, 12)   # O6
    trades = book.submit(agg)
    print("BUY 12@101 ->", trades)
    assert len(trades) == 2
    assert (trades[0].resting_id, trades[0].price, trades[0].quantity) == ("O1", 101, 10)
    assert (trades[1].resting_id, trades[1].price, trades[1].quantity) == ("O2", 101, 2)
    # O1 fully gone; O2 has 3 left resting at 101.
    assert book.depth(Side.SELL) == [(101, 3), (102, 8)]
    assert agg.remaining == 0

    # --- Price improvement: BUY LIMIT @ 105 crosses; trades at resting prices ---
    # Remaining asks: O2 (3@101), O3 (8@102). Buy 5 => 3@101 then 2@102.
    imp = limit(Side.BUY, 105, 5)    # O7
    trades = book.submit(imp)
    print("BUY 5@105 ->", trades)
    assert [(t.price, t.quantity, t.resting_id) for t in trades] == [
        (101, 3, "O2"), (102, 2, "O3")]
    # imp fully filled at prices <= its 105 limit; nothing rests.
    assert imp.remaining == 0
    assert book.depth(Side.SELL) == [(102, 6)]   # O3 has 6 left

    # --- Partial fill that RESTS: SELL LIMIT @ 100 for 10 hits bid 100(4) ---
    sell = limit(Side.SELL, 100, 10)  # O8
    trades = book.submit(sell)
    print("SELL 10@100 ->", trades)
    assert [(t.price, t.quantity, t.resting_id) for t in trades] == [(100, 4, "O5")]
    # 6 remain and rest on the ASK side at 100 (it no longer crosses bid 99).
    assert sell.remaining == 6
    assert book.best_ask() == 100
    assert book.depth(Side.SELL) == [(100, 6), (102, 6)]

    # --- Cancel a resting (partially-filled) order: cancel O8's remainder ---
    assert book.cancel("O8") is True
    assert book.cancel("O8") is False            # already gone
    assert book.depth(Side.SELL) == [(102, 6)]
    assert book.best_ask() == 102

    # --- MARKET order: take best available, discard unfilled remainder ---
    # Book asks: only O3 (6@102). MARKET BUY 9 => fills 6@102, 3 discarded.
    mkt = market(Side.BUY, 9)         # O9
    trades = book.submit(mkt)
    print("MARKET BUY 9 ->", trades)
    assert [(t.price, t.quantity, t.resting_id) for t in trades] == [(102, 6, "O3")]
    assert mkt.remaining == 3                     # never rests
    assert book.best_ask() is None                # asks exhausted

    # --- MARKET order on an empty side: no trades, no crash ---
    empty = market(Side.BUY, 5)       # O10
    assert book.submit(empty) == []

    # --- LIVE EXTENSION: IOC — match now, cancel remainder (never rests) ---
    # Rebuild a small ask book, then an IOC BUY that can't fully fill.
    book.submit(limit(Side.SELL, 200, 5))         # O11 rests
    ioc = Order("IOC1", Side.BUY, OrderType.IOC, price=200, quantity=8)
    trades = book.submit(ioc)
    print("IOC BUY 8@200 ->", trades)
    assert [(t.price, t.quantity, t.resting_id) for t in trades] == [(200, 5, "O11")]
    assert ioc.remaining == 3                      # 3 cancelled, not rested
    assert book.depth(Side.BUY) == [(99, 7)]       # IOC left nothing resting

    print("\nAll assertions passed.")

    # -----------------------------------------------------------------------
    # KEY TAKEAWAYS
    # -----------------------------------------------------------------------
    # 1. Trade at the RESTING order's price. The aggressor crosses the spread
    #    and gets price improvement; getting this wrong fails the round.
    # 2. Price-time priority = two structures: a per-side price heap picks the
    #    best level (asks min-heap, bids max-heap via negation); a deque per
    #    level enforces FIFO. Don't try to do both with one container.
    # 3. Use integer ticks for price/quantity — never float money in a matcher.
    # 4. Order-type behavior collapses to ONE decision (`_should_rest`): LIMIT
    #    rests, MARKET/IOC don't. Adding IOC was a flag + a branch, not a rewrite.
    # 5. Lazy heap cleanup keeps the hot path simple: emptied levels are dropped
    #    from the dict and skipped at the heap top on the next best-price query.


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Central limit order book — the CLOB data structure your
#   engine implements per symbol —
#   https://en.wikipedia.org/wiki/Central_limit_order_book
# - Wikipedia: Order matching system — price-time priority and the matching
#   rules you must get right —
#   https://en.wikipedia.org/wiki/Order_matching_system
# =============================================================================
