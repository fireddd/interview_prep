"""
Stock Brokerage — a limit order book with price-time priority, plus positions and P&L.

Central abstraction: the `OrderBook`, two price-ordered heaps of FIFO queues that a taker order
sweeps until it stops crossing. Order types (market, limit, stop) are an `Enum` plus a small state
machine on `Order`; how a price level is shared between resting orders is an `Allocator` strategy
with FIFO and pro-rata implementations; fills feed a `Portfolio` that tracks average cost and
realised profit. Prices are integer minor units: a float tick size will not survive a day of ticks.
"""

from __future__ import annotations

import heapq
import itertools
import threading
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Mapping, Sequence

# Errors
# -----------------------------------------------------------------------------


class BrokerageError(Exception):
    """Base for every failure raised by this module."""


class UnknownAccountError(BrokerageError):
    """No portfolio for that owner."""


class InvalidOrderError(BrokerageError):
    """An order that cannot be accepted: bad quantity, missing price for its type."""


class UnknownOrderError(BrokerageError):
    """No order with that id in this book."""


class OrderNotCancellableError(BrokerageError):
    """The order is already filled or cancelled."""


class InsufficientPositionError(BrokerageError):
    """A sell that would take a position below zero, with shorting disabled."""


# Money — integer minor units, never float
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, order=True)
class Money:
    """A price or a cash amount in cents. Ordering is defined so prices sort naturally."""

    minor: int

    def __post_init__(self) -> None:
        if isinstance(self.minor, bool) or not isinstance(self.minor, int):
            raise TypeError("Money.minor must be an int in minor units, never a float")

    def __add__(self, other: Money) -> Money:
        return Money(self.minor + other.minor)

    def __sub__(self, other: Money) -> Money:
        return Money(self.minor - other.minor)

    def __mul__(self, shares: int) -> Money:
        return Money(self.minor * shares)

    def __str__(self) -> str:
        sign = "-" if self.minor < 0 else ""
        whole, frac = divmod(abs(self.minor), 100)
        return f"{sign}{whole}.{frac:02d}"

    def __format__(self, spec: str) -> str:
        return format(str(self), spec)


# Orders
# -----------------------------------------------------------------------------


class Side(Enum):
    BUY = "buy"
    SELL = "sell"

    @property
    def opposite(self) -> Side:
        return Side.SELL if self is Side.BUY else Side.BUY


class OrderType(Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"


class OrderStatus(Enum):
    NEW = "new"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    PENDING_TRIGGER = "pending_trigger"


@dataclass
class Order:
    """A resting or incoming instruction. `sequence` is the logical clock for time priority."""

    id: str
    account: str
    symbol: str
    side: Side
    type: OrderType
    quantity: int
    sequence: int
    limit_price: Money | None = None
    stop_price: Money | None = None
    filled: int = 0
    status: OrderStatus = OrderStatus.NEW

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise InvalidOrderError(f"{self.id}: quantity must be positive")
        if self.type is OrderType.LIMIT and self.limit_price is None:
            raise InvalidOrderError(f"{self.id}: a limit order needs a limit price")
        if self.type is OrderType.STOP and self.stop_price is None:
            raise InvalidOrderError(f"{self.id}: a stop order needs a stop price")
        if self.type is OrderType.MARKET and self.limit_price is not None:
            raise InvalidOrderError(f"{self.id}: a market order must not carry a limit price")

    @property
    def remaining(self) -> int:
        return self.quantity - self.filled

    @property
    def is_open(self) -> bool:
        return self.status in (OrderStatus.NEW, OrderStatus.PARTIALLY_FILLED)

    def record_fill(self, shares: int) -> None:
        if shares <= 0 or shares > self.remaining:
            raise InvalidOrderError(f"{self.id}: cannot fill {shares} of {self.remaining}")
        self.filled += shares
        self.status = OrderStatus.FILLED if self.remaining == 0 else OrderStatus.PARTIALLY_FILLED

    def cancel(self) -> None:
        if not self.is_open and self.status is not OrderStatus.PENDING_TRIGGER:
            raise OrderNotCancellableError(f"{self.id} is {self.status.value}")
        self.status = OrderStatus.CANCELLED


@dataclass(frozen=True, slots=True)
class Trade:
    """An execution. Price is the resting order's price: the taker gets the improvement."""

    id: str
    symbol: str
    price: Money
    quantity: int
    buy_order_id: str
    sell_order_id: str
    buyer: str
    seller: str

    def __str__(self) -> str:
        return f"{self.quantity} {self.symbol} @ {self.price} ({self.buyer} <- {self.seller})"


# Allocation within a price level — the extensibility seam
# -----------------------------------------------------------------------------


class Allocator(ABC):
    """How a taker's quantity is shared among the resting orders at one price level."""

    name: str

    @abstractmethod
    def allocate(self, quantity: int, resting: Sequence[Order]) -> list[tuple[Order, int]]: ...


class PriceTimePriority(Allocator):
    """First in, first filled. What every equity exchange does, and the default here."""

    name = "price-time"

    def allocate(self, quantity: int, resting: Sequence[Order]) -> list[tuple[Order, int]]:
        out: list[tuple[Order, int]] = []
        left = quantity
        for order in resting:  # the queue is already in arrival order
            if left == 0:
                break
            take = min(left, order.remaining)
            out.append((order, take))
            left -= take
        return out


class ProRataAllocator(Allocator):
    """Share the level in proportion to resting size. Common in some futures markets, where
    it rewards showing size rather than being fast. Remainders go to the largest order first,
    ties broken by arrival, so the split is deterministic."""

    name = "pro-rata"

    def allocate(self, quantity: int, resting: Sequence[Order]) -> list[tuple[Order, int]]:
        total = sum(order.remaining for order in resting)
        if quantity >= total:
            return [(order, order.remaining) for order in resting]
        base = [quantity * order.remaining // total for order in resting]
        remainder = quantity - sum(base)
        order_by_size = sorted(
            range(len(resting)), key=lambda i: (-resting[i].remaining, resting[i].sequence)
        )
        for index in order_by_size[:remainder]:
            base[index] += 1
        return [(resting[i], base[i]) for i in range(len(resting)) if base[i] > 0]


# The order book
# -----------------------------------------------------------------------------


class OrderBook:
    """One symbol. Bids and asks are heaps of prices over dicts of FIFO queues.

    Levels are removed lazily: a price stays on the heap until it is popped and found empty,
    which keeps cancellation O(1) instead of forcing a heap rebuild.
    """

    def __init__(self, symbol: str, allocator: Allocator | None = None) -> None:
        self.symbol = symbol
        self._allocator = allocator or PriceTimePriority()
        self._levels: dict[Side, dict[int, deque[Order]]] = {Side.BUY: {}, Side.SELL: {}}
        self._prices: dict[Side, list[int]] = {Side.BUY: [], Side.SELL: []}
        self._orders: dict[str, Order] = {}

    # -- level bookkeeping ------------------------------------------------
    @staticmethod
    def _key(side: Side, price: int) -> int:
        """Bids are a max-heap, so their keys are negated. Asks are a min-heap already."""
        return -price if side is Side.BUY else price

    def _rest(self, order: Order) -> None:
        assert order.limit_price is not None
        price = order.limit_price.minor
        level = self._levels[order.side].setdefault(price, deque())
        if not level:
            heapq.heappush(self._prices[order.side], self._key(order.side, price))
        level.append(order)
        self._orders[order.id] = order

    def best_price(self, side: Side) -> Money | None:
        heap = self._prices[side]
        while heap:
            price = abs(heap[0])
            level = self._levels[side].get(price)
            if level and any(o.is_open for o in level):
                return Money(price)
            heapq.heappop(heap)
            self._levels[side].pop(price, None)
        return None

    def depth(self, side: Side) -> list[tuple[Money, int]]:
        prices = sorted(
            (p for p, q in self._levels[side].items() if any(o.is_open for o in q)),
            reverse=side is Side.BUY,
        )
        return [
            (Money(p), sum(o.remaining for o in self._levels[side][p] if o.is_open))
            for p in prices
        ]

    def get(self, order_id: str) -> Order:
        try:
            return self._orders[order_id]
        except KeyError:
            raise UnknownOrderError(order_id) from None

    def cancel(self, order_id: str) -> Order:
        order = self.get(order_id)
        order.cancel()  # left in place; swept out when its level is next visited
        return order

    # -- matching ---------------------------------------------------------
    def _crosses(self, taker: Order, level_price: int) -> bool:
        if taker.type is OrderType.MARKET:
            return True
        assert taker.limit_price is not None
        if taker.side is Side.BUY:
            return taker.limit_price.minor >= level_price
        return taker.limit_price.minor <= level_price

    def match(self, taker: Order, trade_ids: Iterable[str]) -> list[Trade]:
        """Sweep the opposite side while the taker still crosses. Rest the remainder if a limit."""
        ids = iter(trade_ids)
        trades: list[Trade] = []
        maker_side = taker.side.opposite
        while taker.remaining > 0:
            best = self.best_price(maker_side)
            if best is None or not self._crosses(taker, best.minor):
                break
            level = self._levels[maker_side][best.minor]
            resting = [o for o in level if o.is_open]
            for maker, shares in self._allocator.allocate(taker.remaining, resting):
                if shares <= 0:
                    continue
                maker.record_fill(shares)
                taker.record_fill(shares)
                buy, sell = (taker, maker) if taker.side is Side.BUY else (maker, taker)
                trades.append(
                    Trade(next(ids), self.symbol, best, shares, buy.id, sell.id,
                          buy.account, sell.account)
                )
            while level and not level[0].is_open:
                level.popleft()
            if not level:
                self._levels[maker_side].pop(best.minor, None)
        if taker.remaining > 0 and taker.type is OrderType.LIMIT and taker.is_open:
            self._rest(taker)
        elif taker.remaining > 0 and taker.type is OrderType.MARKET:
            # No liquidity left. A market order never rests; the remainder is cancelled.
            taker.status = OrderStatus.CANCELLED
        return trades


# Positions and portfolios
# -----------------------------------------------------------------------------


@dataclass
class Position:
    """Quantity plus the total cost of that quantity, so average cost is always exact."""

    symbol: str
    quantity: int = 0
    cost_basis: Money = field(default_factory=lambda: Money(0))

    @property
    def average_cost(self) -> Money:
        return Money(self.cost_basis.minor // self.quantity) if self.quantity else Money(0)


@dataclass
class Portfolio:
    """Cash, positions and realised profit. Every number is derived from applied fills."""

    owner: str
    cash: Money
    positions: dict[str, Position] = field(default_factory=dict)
    realised_pnl: Money = field(default_factory=lambda: Money(0))
    allow_short: bool = False

    def position(self, symbol: str) -> Position:
        return self.positions.setdefault(symbol, Position(symbol))

    def apply(self, side: Side, symbol: str, shares: int, price: Money) -> None:
        position = self.position(symbol)
        consideration = price * shares
        if side is Side.BUY:
            self.cash = self.cash - consideration
            position.cost_basis = position.cost_basis + consideration
            position.quantity += shares
            return
        if shares > position.quantity and not self.allow_short:
            raise InsufficientPositionError(
                f"{self.owner} holds {position.quantity} {symbol}, tried to sell {shares}"
            )
        # Relieve cost basis in proportion to the shares sold, so the remaining average is
        # unchanged and no fractional cent is invented.
        relieved = Money(position.cost_basis.minor * shares // position.quantity)
        self.realised_pnl = self.realised_pnl + (consideration - relieved)
        self.cash = self.cash + consideration
        position.cost_basis = position.cost_basis - relieved
        position.quantity -= shares

    def market_value(self, marks: dict[str, Money]) -> Money:
        total = self.cash
        for symbol, position in self.positions.items():
            total = total + marks.get(symbol, Money(0)) * position.quantity
        return total


# The exchange
# -----------------------------------------------------------------------------


class MatchingEngine:
    """Owns books, stop orders, the trade tape and the portfolios that fills settle into."""

    def __init__(self, allocator: Allocator | None = None) -> None:
        self._allocator = allocator or PriceTimePriority()
        self._books: dict[str, OrderBook] = {}
        self._portfolios: dict[str, Portfolio] = {}
        self._stops: list[Order] = []
        self._tape: list[Trade] = []
        self._last: dict[str, Money] = {}
        self._order_ids = itertools.count(1)
        self._trade_ids = itertools.count(1)
        self._sequence = itertools.count(1)
        # The book is the contended resource: two takers hitting the same level concurrently
        # would otherwise both see the same resting size and both fill it.
        self._lock = threading.RLock()

    def open_account(
        self, owner: str, cash: Money, holdings: Mapping[str, tuple[int, Money]] = {}
    ) -> Portfolio:
        """`holdings` seeds opening positions as (quantity, average cost) per symbol."""
        with self._lock:
            portfolio = Portfolio(owner, cash)
            for symbol, (quantity, average) in holdings.items():
                portfolio.positions[symbol] = Position(symbol, quantity, average * quantity)
            self._portfolios[owner] = portfolio
            return portfolio

    def book(self, symbol: str) -> OrderBook:
        with self._lock:
            return self._books.setdefault(symbol, OrderBook(symbol, self._allocator))

    def submit(
        self,
        account: str,
        symbol: str,
        side: Side,
        type_: OrderType,
        quantity: int,
        *,
        limit_price: Money | None = None,
        stop_price: Money | None = None,
    ) -> tuple[Order, list[Trade]]:
        with self._lock:
            order = Order(
                f"ord_{next(self._order_ids)}", account, symbol, side, type_, quantity,
                next(self._sequence), limit_price, stop_price,
            )
            if type_ is OrderType.STOP:
                order.status = OrderStatus.PENDING_TRIGGER
                self._stops.append(order)
                return order, []
            return order, self._execute(order)

    def _execute(self, order: Order) -> list[Trade]:
        book = self.book(order.symbol)
        trades = book.match(order, (f"trd_{next(self._trade_ids)}" for _ in itertools.count()))
        for trade in trades:
            self._settle(trade)
        if trades:
            self._last[order.symbol] = trades[-1].price
            trades.extend(self._fire_stops(order.symbol))
        return trades

    def _settle(self, trade: Trade) -> None:
        self._tape.append(trade)
        self._portfolios[trade.buyer].apply(Side.BUY, trade.symbol, trade.quantity, trade.price)
        self._portfolios[trade.seller].apply(Side.SELL, trade.symbol, trade.quantity, trade.price)

    def _fire_stops(self, symbol: str) -> list[Trade]:
        """A stop becomes a market order the moment the tape trades through its trigger."""
        last = self._last[symbol]
        def tripped(order: Order) -> bool:
            assert order.stop_price is not None  # guaranteed by Order.__post_init__
            if order.side is Side.BUY:
                return last.minor >= order.stop_price.minor
            return last.minor <= order.stop_price.minor

        triggered = [
            order
            for order in self._stops
            if order.symbol == symbol
            and order.status is OrderStatus.PENDING_TRIGGER
            and tripped(order)
        ]
        trades: list[Trade] = []
        for order in triggered:
            self._stops.remove(order)
            order.type = OrderType.MARKET
            order.status = OrderStatus.NEW
            trades.extend(self._execute(order))
        return trades

    def cancel(self, symbol: str, order_id: str) -> Order:
        with self._lock:
            return self.book(symbol).cancel(order_id)

    @property
    def tape(self) -> tuple[Trade, ...]:
        with self._lock:
            return tuple(self._tape)

    def last_price(self, symbol: str) -> Money | None:
        return self._last.get(symbol)

    def portfolio(self, owner: str) -> Portfolio:
        try:
            return self._portfolios[owner]
        except KeyError as exc:
            raise UnknownAccountError(owner) from exc


# Demo
# -----------------------------------------------------------------------------


def _print_book(book: OrderBook) -> None:
    bids = ", ".join(f"{qty}@{price}" for price, qty in book.depth(Side.BUY)) or "-"
    asks = ", ".join(f"{qty}@{price}" for price, qty in book.depth(Side.SELL)) or "-"
    print(f"  {book.symbol} bids [{bids}]  asks [{asks}]")


def demo() -> None:
    engine = MatchingEngine()
    opening = {"ACME": (200, Money(49_00))}
    for trader in ("mia", "raj", "opal"):
        engine.open_account(trader, Money(20_000_00), opening)
    engine.open_account("sam", Money(20_000_00))

    print("== resting liquidity ==")
    engine.submit("mia", "ACME", Side.SELL, OrderType.LIMIT, 100, limit_price=Money(50_10))
    engine.submit("raj", "ACME", Side.SELL, OrderType.LIMIT, 60, limit_price=Money(50_00))
    engine.submit("opal", "ACME", Side.SELL, OrderType.LIMIT, 40, limit_price=Money(50_00))
    engine.submit("raj", "ACME", Side.BUY, OrderType.LIMIT, 30, limit_price=Money(49_80))
    book = engine.book("ACME")
    _print_book(book)
    assert book.best_price(Side.SELL) == Money(50_00)
    assert book.best_price(Side.BUY) == Money(49_80)

    print("\n== a market buy sweeps two levels and partially fills the last maker ==")
    order, trades = engine.submit("sam", "ACME", Side.BUY, OrderType.MARKET, 130)
    for trade in trades:
        print(f"  {trade}")
    _print_book(book)
    assert [t.quantity for t in trades] == [60, 40, 30], "price-time priority, cheapest level first"
    assert trades[0].seller == "raj", "raj rested at 50.00 before opal, so raj fills first"
    assert order.status is OrderStatus.FILLED
    assert book.best_price(Side.SELL) == Money(50_10)
    assert sum(t.quantity for t in trades) == 130

    print("\n== a limit that does not cross simply rests ==")
    resting, none_yet = engine.submit("opal", "ACME", Side.BUY, OrderType.LIMIT, 25,
                                      limit_price=Money(49_90))
    assert none_yet == [] and resting.status is OrderStatus.NEW
    _print_book(book)
    assert book.best_price(Side.BUY) == Money(49_90)
    assert book.best_price(Side.BUY) < book.best_price(Side.SELL), "the book must never cross"

    print("\n== cancel ==")
    engine.cancel("ACME", resting.id)
    _print_book(book)
    assert book.best_price(Side.BUY) == Money(49_80)
    try:
        engine.cancel("ACME", resting.id)
    except OrderNotCancellableError as exc:
        print(f"  {exc}")

    print("\n== a stop-loss waits for the tape to reach it ==")
    stop, _ = engine.submit("sam", "ACME", Side.SELL, OrderType.STOP, 20,
                            stop_price=Money(49_85))
    print(f"  {stop.id} parked, status {stop.status.value}, last {engine.last_price('ACME')}")
    assert stop.status is OrderStatus.PENDING_TRIGGER
    _, tail = engine.submit("opal", "ACME", Side.SELL, OrderType.LIMIT, 10,
                            limit_price=Money(49_80))
    print(f"  tape prints {tail[0]}, which trips the stop")
    for trade in tail[1:]:
        print(f"  stop fills: {trade}")
    assert stop.status is OrderStatus.FILLED, "the stop turned into a market sell and filled"
    assert len(tail) == 2

    print("\n== positions and realised P&L ==")
    sam = engine.portfolio("sam")
    position = sam.position("ACME")
    print(f"  sam holds {position.quantity} ACME at average cost {position.average_cost}")
    print(f"  cash {sam.cash}, realised P&L {sam.realised_pnl}")
    assert position.quantity == 110, "130 bought, 20 sold by the stop"
    assert position.average_cost == Money(50_02)
    assert sam.realised_pnl.minor < 0, "sold below average cost, so the stop realised a loss"
    marks = {"ACME": Money(50_00)}
    print(f"  marked to 50.00 the account is worth {sam.market_value(marks)}")

    print("\n== share conservation across the whole tape ==")
    bought: dict[str, int] = {}
    for trade in engine.tape:
        bought[trade.buyer] = bought.get(trade.buyer, 0) + trade.quantity
        bought[trade.seller] = bought.get(trade.seller, 0) - trade.quantity
    assert sum(bought.values()) == 0, "every share sold was bought by someone"
    print(f"  {len(engine.tape)} trades, net share creation {sum(bought.values())}")

    print("\n== the same level under pro-rata allocation ==")
    prorata = MatchingEngine(ProRataAllocator())
    for trader in ("mia", "raj"):
        prorata.open_account(trader, Money(1_000_00), {"BETA": (100, Money(9_00))})
    prorata.open_account("sam", Money(1_000_00))
    prorata.submit("mia", "BETA", Side.SELL, OrderType.LIMIT, 90, limit_price=Money(10_00))
    prorata.submit("raj", "BETA", Side.SELL, OrderType.LIMIT, 30, limit_price=Money(10_00))
    _, split = prorata.submit("sam", "BETA", Side.BUY, OrderType.MARKET, 40)
    print("  " + ", ".join(f"{t.seller} fills {t.quantity}" for t in split))
    assert sorted(t.quantity for t in split) == [10, 30], "40 split 3:1 by resting size"
    assert sum(t.quantity for t in split) == 40
    print("  price-time would have given all 40 to mia; the seam is one constructor argument")
    print("all invariants held")


if __name__ == "__main__":
    demo()
