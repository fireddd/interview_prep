"""
Machine Coding Exercise — Day 67: Order Matching Engine
Time limit: 90 minutes

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build an in-memory limit order book with a matching engine for ONE symbol.
Orders match by PRICE-TIME PRIORITY (best price first, FIFO within a price
level). This is correctness-critical: exact fill prices and quantities are
graded.

REQUIREMENTS
  1. submit(order) for LIMIT orders (side, price, qty). Match against the
     opposite side while the price crosses (BUY vs asks priced <= its limit;
     SELL vs bids priced >= its limit), best price first, FIFO within a level.
  2. Partial fills, on both the aggressor and the resting order.
  3. Trade price = the RESTING order's price (aggressor gets price improvement).
  4. cancel(order_id) removes a resting order's remaining quantity.
  5. MARKET order: match best available regardless of limit; discard remainder
     (never rests).
  6. best_bid / best_ask / spread / depth(side) reporting.

CONSTRAINTS
  In-memory, Python 3, stdlib only (heapq, collections.deque). No input().
  Integer prices (ticks) and quantities — never match on floats.

EXTENSION (attempt if time remains)
  Add an IOC (immediate-or-cancel) order type: match what you can immediately,
  cancel (discard) the remainder — it never rests.

RUBRIC
  Working demo / SRP (Order, Trade, PriceLevel, OrderBook) / OCP (new order
  type = one branch) / correctness (resting price, price-time priority, partial
  fills, cancel, empty book) / cleanliness (integer money, no dead code).

-----------------------------------------------------------------------------
QUIZ (answer before coding)
-----------------------------------------------------------------------------
Q1: A BUY order @101 hits a resting SELL @100. At what price does the trade
    print, and why?
Q2: Why represent each side as a PRICE HEAP plus a dict of FIFO deques, rather
    than one sorted list of orders?
Q3: For the BID side, heapq is a min-heap but you want the HIGHEST buy price
    first. What's the trick?
Q4: Why integer ticks instead of float prices?
Q5: Where does "MARKET/IOC never rests but LIMIT does" belong so that adding a
    new order type doesn't touch the matching loop?

ANSWERS
A1: At 100, the resting order's price. The aggressor crosses the spread and
    trades at the price already resting on the book (price improvement).
A2: Price-time priority is two orderings: the heap picks the best PRICE in
    O(log n); the deque enforces TIME (FIFO) within that price in O(1). One
    sorted list can't do both cheaply.
A3: Push negated prices (-price); the smallest -price is the largest price.
A4: Money on floats accumulates rounding error; ticks (paise/cents) keep every
    comparison and fill exact.
A5: In a single predicate like `_should_rest(order)` — LIMIT returns True,
    MARKET/IOC return False. The match loop never changes.
"""

from __future__ import annotations

import heapq
from collections import deque
from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional


class Side(Enum):
    BUY = auto()
    SELL = auto()


class OrderType(Enum):
    LIMIT = auto()
    MARKET = auto()
    IOC = auto()


@dataclass
class Order:
    order_id: str
    side: Side
    order_type: OrderType
    price: Optional[int]
    quantity: int
    remaining: int = 0
    seq: int = 0

    def __post_init__(self):
        if self.remaining == 0:
            self.remaining = self.quantity


@dataclass
class Trade:
    aggressor_id: str
    resting_id: str
    price: int
    quantity: int
    seq: int = 0


class PriceLevel:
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


# ===========================================================================
# YOUR TASK: implement OrderBook.
# ===========================================================================
class OrderBook:
    def __init__(self, symbol: str):
        self.symbol = symbol
        self._levels: dict[Side, dict[int, PriceLevel]] = {Side.BUY: {}, Side.SELL: {}}
        self._bid_prices: list[int] = []     # max-heap via negated prices
        self._ask_prices: list[int] = []     # min-heap
        self._orders: dict[str, Order] = {}
        self._seq = 0
        self._trade_seq = 0

    def best_ask(self) -> Optional[int]:
        # TODO(you): smallest ask price whose level is non-empty; clean stale tops.
        raise NotImplementedError

    def best_bid(self) -> Optional[int]:
        # TODO(you): largest bid price whose level is non-empty; clean stale tops.
        raise NotImplementedError

    def spread(self) -> Optional[int]:
        # TODO(you): best_ask - best_bid, or None if either side is empty.
        raise NotImplementedError

    def depth(self, side: Side) -> list[tuple[int, int]]:
        # TODO(you): [(price, total_qty)] best price first (bids high->low).
        raise NotImplementedError

    def submit(self, order: Order) -> list[Trade]:
        # TODO(you): assign seq, match against the opposite side, then rest the
        # remainder iff it's a LIMIT order. Return the trades generated.
        raise NotImplementedError

    def cancel(self, order_id: str) -> bool:
        # TODO(you): remove a resting order; return False if unknown/already gone.
        raise NotImplementedError


# ===========================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# ===========================================================================
class _RefOrderBook:
    def __init__(self, symbol: str):
        self.symbol = symbol
        self._levels: dict[Side, dict[int, PriceLevel]] = {Side.BUY: {}, Side.SELL: {}}
        self._bid_prices: list[int] = []
        self._ask_prices: list[int] = []
        self._orders: dict[str, Order] = {}
        self._seq = 0
        self._trade_seq = 0

    def best_ask(self) -> Optional[int]:
        while self._ask_prices:
            p = self._ask_prices[0]
            if p in self._levels[Side.SELL] and not self._levels[Side.SELL][p].is_empty:
                return p
            heapq.heappop(self._ask_prices)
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
        levels = [lv for lv in self._levels[side].values() if not lv.is_empty]
        levels.sort(key=lambda lv: lv.price, reverse=(side is Side.BUY))
        return [(lv.price, lv.total_quantity) for lv in levels]

    def submit(self, order: Order) -> list[Trade]:
        self._seq += 1
        order.seq = self._seq
        trades = self._match(order)
        if order.remaining > 0 and order.order_type is OrderType.LIMIT:
            self._rest(order)
        return trades

    def _crosses(self, incoming: Order, resting_price: int) -> bool:
        if incoming.order_type is OrderType.MARKET:
            return True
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
            trades.append(Trade(incoming.order_id, resting.order_id,
                                resting.price, qty, self._trade_seq))
            incoming.remaining -= qty
            resting.remaining -= qty
            if resting.remaining == 0:
                level.pop_front()
                del self._orders[resting.order_id]
        return trades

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
            return False
        self._levels[order.side][order.price].remove(order)
        return True


# ===========================================================================
# TESTS — run green. Swap _RefOrderBook for OrderBook to grade your code.
# ===========================================================================
def tests() -> None:
    book = _RefOrderBook("ACME")
    n = {"i": 0}

    def lim(side, price, qty):
        n["i"] += 1
        return Order(f"O{n['i']}", side, OrderType.LIMIT, price, qty)

    # Resting book.
    for o in (lim(Side.SELL, 101, 10), lim(Side.SELL, 101, 5), lim(Side.SELL, 102, 8)):
        assert book.submit(o) == []
    for o in (lim(Side.BUY, 99, 7), lim(Side.BUY, 100, 4)):
        assert book.submit(o) == []
    assert book.best_bid() == 100 and book.best_ask() == 101 and book.spread() == 1
    assert book.depth(Side.SELL) == [(101, 15), (102, 8)]
    assert book.depth(Side.BUY) == [(100, 4), (99, 7)]

    # Aggressive BUY 12@101 -> O1(10)+O2(2) at resting price 101.
    t = book.submit(lim(Side.BUY, 101, 12))  # O6
    assert [(x.resting_id, x.price, x.quantity) for x in t] == [("O1", 101, 10), ("O2", 101, 2)]
    assert book.depth(Side.SELL) == [(101, 3), (102, 8)]

    # BUY 5@105 sweeps across price levels at their resting prices.
    t = book.submit(lim(Side.BUY, 105, 5))   # O7
    assert [(x.price, x.quantity) for x in t] == [(101, 3), (102, 2)]
    assert book.depth(Side.SELL) == [(102, 6)]

    # SELL 10@100 partially fills bid 100(4), rests 6 on the ask side.
    s = lim(Side.SELL, 100, 10)              # O8
    t = book.submit(s)
    assert [(x.price, x.quantity, x.resting_id) for x in t] == [(100, 4, "O5")]
    assert s.remaining == 6 and book.best_ask() == 100

    # Cancel the partially-filled resting order.
    assert book.cancel("O8") is True and book.cancel("O8") is False
    assert book.depth(Side.SELL) == [(102, 6)]

    # MARKET BUY 9 -> 6@102, remainder discarded.
    m = Order("M1", Side.BUY, OrderType.MARKET, None, 9)
    t = book.submit(m)
    assert [(x.price, x.quantity) for x in t] == [(102, 6)]
    assert m.remaining == 3 and book.best_ask() is None

    # MARKET on empty ask side: no trades, no crash.
    assert book.submit(Order("M2", Side.BUY, OrderType.MARKET, None, 5)) == []

    # Extension: IOC matches then discards remainder (never rests).
    book.submit(lim(Side.SELL, 200, 5))      # O9 rests
    ioc = Order("IOC1", Side.BUY, OrderType.IOC, 200, 8)
    t = book.submit(ioc)
    assert [(x.price, x.quantity, x.resting_id) for x in t] == [(200, 5, "O9")]
    assert ioc.remaining == 3
    assert book.depth(Side.BUY) == [(99, 7)]  # nothing from IOC rested


if __name__ == "__main__":
    tests()
    print("All tests passed.")
