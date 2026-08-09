"""
Extension 1 (SDE-1) — time-in-force order types: IOC, FOK and post-only.

What it adds
------------
Three new order *types* that the exchange already knows how to execute, it just does not know
how to name yet:

  * **IOC** (immediate-or-cancel) — take whatever crosses right now, kill the remainder rather
    than resting it.
  * **FOK** (fill-or-kill) — all of it at your price or none of it; never a partial fill, never
    a resting order.
  * **POST_ONLY** — rest or be rejected. A maker who accidentally crosses pays the taker fee and
    loses the rebate, so "if this would take, do not send it" is a real instruction.

The seam
--------
`solution.py` advertises `Allocator` as its extension point, but there is a second, quieter one:
everything about *routing* lives above `OrderBook.match`. The book only ever answers two
questions — "what is resting?" (`depth`, `best_price`) and "sweep this taker" (`match`) — and
`MatchingEngine` exposes both plus `cancel` publicly. A time-in-force is therefore a decision
made before and after `submit`, not inside it. `TimeInForceRouter` composes the engine; it does
not subclass it and it does not reach past a public method.

Client-contract delta
---------------------
None for existing callers. `MatchingEngine`, `OrderBook`, `Order` and `Portfolio` are untouched
and every existing call site behaves identically. New callers get one new object with one new
method, `TimeInForceRouter.submit(..., tif=TimeInForce.FOK)`, which returns the same
`(Order, list[Trade])` pair `MatchingEngine.submit` returns. Two behaviours are new and are
worth writing down:

  * A killed FOK returns an order in `CANCELLED` with `filled == 0` and an empty trade list. It
    never touched the book, so `engine.book(symbol).get(order.id)` raises `UnknownOrderError` —
    a rejected order has no id in the book, by design.
  * A rejected POST_ONLY is the same shape. "Rejected" is modelled as a cancelled order rather
    than an exception because the caller usually wants to reprice and retry, not unwind.

Money is integer minor units throughout and this file asserts it, including the reason: one
maker types 50.10 and another ticks down from 50.30, and in binary floating point those are
50.1 and 50.099999999999994 — two dict keys, two price levels, two queues that never share
time priority for what is one price. In minor units they are both the integer 5010.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from solution import (
    MatchingEngine,
    Money,
    Order,
    OrderStatus,
    OrderType,
    Side,
    Trade,
    UnknownOrderError,
)


class TimeInForce(Enum):
    """How long an order is allowed to live. `DAY` is the engine's existing behaviour."""

    DAY = "day"
    IOC = "immediate-or-cancel"
    FOK = "fill-or-kill"
    POST_ONLY = "post-only"


@dataclass(frozen=True, slots=True)
class Rejection:
    """Why a router refused to send an order. Attached to the result, never raised."""

    tif: TimeInForce
    reason: str


class TimeInForceRouter:
    """Wraps a `MatchingEngine` and applies a time-in-force around `submit`.

    Composition, not inheritance: the router holds an engine and can be dropped in front of an
    engine that is already running with resting orders on it.
    """

    def __init__(self, engine: MatchingEngine) -> None:
        self._engine = engine
        self.rejections: list[Rejection] = []

    # -- read-only book questions the engine already answers --------------
    def _available(self, symbol: str, side: Side, limit: Money | None) -> int:
        """Shares resting on the far side that a taker at `limit` would cross.

        `limit=None` means a market order: everything on the far side is reachable.
        """
        book = self._engine.book(symbol)
        total = 0
        for price, quantity in book.depth(side.opposite):
            if limit is not None:
                crosses = (
                    limit.minor >= price.minor if side is Side.BUY else limit.minor <= price.minor
                )
                if not crosses:
                    break  # depth() is sorted away from the touch, so nothing beyond crosses
            total += quantity
        return total

    def _would_cross(self, symbol: str, side: Side, limit: Money) -> bool:
        best = self._engine.book(symbol).best_price(side.opposite)
        if best is None:
            return False
        return limit.minor >= best.minor if side is Side.BUY else limit.minor <= best.minor

    # -- the one new public method ----------------------------------------
    def submit(
        self,
        account: str,
        symbol: str,
        side: Side,
        type_: OrderType,
        quantity: int,
        *,
        limit_price: Money | None = None,
        tif: TimeInForce = TimeInForce.DAY,
    ) -> tuple[Order, list[Trade]]:
        if tif is TimeInForce.FOK:
            available = self._available(symbol, side, limit_price)
            if available < quantity:
                return self._reject(
                    account, symbol, side, type_, quantity, limit_price, tif,
                    f"only {available} of {quantity} shares crossable",
                )

        if tif is TimeInForce.POST_ONLY:
            if type_ is not OrderType.LIMIT or limit_price is None:
                return self._reject(
                    account, symbol, side, type_, quantity, limit_price, tif,
                    "post-only requires a limit price",
                )
            if self._would_cross(symbol, side, limit_price):
                return self._reject(
                    account, symbol, side, type_, quantity, limit_price, tif,
                    f"{limit_price} would take the {side.opposite.value} side",
                )

        order, trades = self._engine.submit(
            account, symbol, side, type_, quantity, limit_price=limit_price
        )

        if tif is TimeInForce.IOC and order.remaining > 0 and order.is_open:
            # A crossing limit that did not fully fill has rested; pull it straight back out.
            # A market order is already cancelled by the engine, so this is a limit-only path.
            self._engine.cancel(symbol, order.id)
        return order, trades

    def _reject(
        self,
        account: str,
        symbol: str,
        side: Side,
        type_: OrderType,
        quantity: int,
        limit_price: Money | None,
        tif: TimeInForce,
        reason: str,
    ) -> tuple[Order, list[Trade]]:
        """Build the order so the caller gets a real object back, but never send it."""
        rejected = Order(
            id=f"rej_{len(self.rejections) + 1}",
            account=account,
            symbol=symbol,
            side=side,
            type=type_,
            quantity=quantity,
            sequence=0,
            limit_price=limit_price,
        )
        rejected.status = OrderStatus.CANCELLED
        self.rejections.append(Rejection(tif, reason))
        return rejected, []


def main() -> None:
    print("== money is integer minor units, and here is why ==")
    quoted, ticked_down = 50.10, 50.30 - 0.20  # both are "50.10" to a trader
    assert quoted != ticked_down, "50.10 is not representable in binary"
    assert len({quoted: 1, ticked_down: 1}) == 2, "two price levels for one price"
    assert Money(50_10) == Money(50_30) - Money(20), "minor units are exact"
    assert len({Money(50_10): 1, Money(50_30) - Money(20): 1}) == 1, "one level, one queue"
    print(f"  as float: {quoted!r} vs {ticked_down!r} -> two dict keys")
    print(f"  as Money: {Money(50_10)} vs {Money(50_30) - Money(20)} -> one dict key")

    engine = MatchingEngine()
    router = TimeInForceRouter(engine)
    for trader in ("mia", "raj"):
        engine.open_account(trader, Money(100_000_00), {"ACME": (500, Money(49_00))})
    engine.open_account("sam", Money(100_000_00))
    engine.open_account("kai", Money(100_000_00), {"ACME": (500, Money(49_00))})

    print("\n== resting asks: 40 @ 50.00, 60 @ 50.10 ==")
    engine.submit("raj", "ACME", Side.SELL, OrderType.LIMIT, 40, limit_price=Money(50_00))
    engine.submit("mia", "ACME", Side.SELL, OrderType.LIMIT, 60, limit_price=Money(50_10))
    book = engine.book("ACME")
    assert book.depth(Side.SELL) == [(Money(50_00), 40), (Money(50_10), 60)]

    print("\n== FOK for 150 is killed: only 100 shares are crossable ==")
    fok, no_trades = router.submit(
        "sam", "ACME", Side.BUY, OrderType.LIMIT, 150, limit_price=Money(50_10),
        tif=TimeInForce.FOK,
    )
    print(f"  {fok.status.value}, filled {fok.filled}, {router.rejections[-1].reason}")
    assert fok.status is OrderStatus.CANCELLED and fok.filled == 0 and no_trades == []
    assert book.depth(Side.SELL) == [(Money(50_00), 40), (Money(50_10), 60)], "book untouched"
    try:
        book.get(fok.id)
        raise AssertionError("a killed order must never reach the book")
    except UnknownOrderError:
        pass
    assert engine.portfolio("sam").cash == Money(100_000_00), "a kill costs exactly nothing"

    print("\n== FOK for 40 at 50.00 fills whole ==")
    fok2, filled = router.submit(
        "sam", "ACME", Side.BUY, OrderType.LIMIT, 40, limit_price=Money(50_00),
        tif=TimeInForce.FOK,
    )
    assert fok2.status is OrderStatus.FILLED
    assert [(t.price, t.quantity) for t in filled] == [(Money(50_00), 40)]
    assert engine.portfolio("sam").cash == Money(100_000_00) - Money(50_00) * 40
    assert engine.portfolio("sam").cash == Money(98_000_00)
    print(f"  40 @ 50.00, sam's cash {engine.portfolio('sam').cash}")

    print("\n== IOC takes 60 of 100 and kills the rest instead of resting it ==")
    ioc, partial = router.submit(
        "sam", "ACME", Side.BUY, OrderType.LIMIT, 100, limit_price=Money(50_10),
        tif=TimeInForce.IOC,
    )
    print(f"  filled {ioc.filled} of {ioc.quantity}, status {ioc.status.value}")
    assert ioc.filled == 60 and sum(t.quantity for t in partial) == 60
    assert ioc.status is OrderStatus.CANCELLED, "the 40-share remainder was killed, not rested"
    assert book.depth(Side.BUY) == [], "IOC never leaves a bid behind"
    assert book.depth(Side.SELL) == [], "it swept the whole far side"
    assert engine.portfolio("sam").cash == Money(98_000_00) - Money(50_10) * 60
    assert engine.portfolio("sam").cash == Money(94_994_00)

    print("\n== a plain DAY limit in the same shape does rest ==")
    engine.submit("mia", "ACME", Side.SELL, OrderType.LIMIT, 60, limit_price=Money(50_10))
    day, _ = router.submit(
        "sam", "ACME", Side.BUY, OrderType.LIMIT, 100, limit_price=Money(50_10),
        tif=TimeInForce.DAY,
    )
    assert day.status is OrderStatus.PARTIALLY_FILLED and day.filled == 60
    assert book.depth(Side.BUY) == [(Money(50_10), 40)], "DAY leaves the remainder working"
    print(f"  bids now {[(str(p), q) for p, q in book.depth(Side.BUY)]}")

    print("\n== POST_ONLY refuses to take ==")
    crossing, none_yet = router.submit(
        "kai", "ACME", Side.SELL, OrderType.LIMIT, 25, limit_price=Money(50_10),
        tif=TimeInForce.POST_ONLY,
    )
    print(f"  rejected: {router.rejections[-1].reason}")
    assert crossing.status is OrderStatus.CANCELLED and none_yet == []
    assert book.depth(Side.BUY) == [(Money(50_10), 40)], "the resting bid was not hit"
    assert len(engine.tape) == 3, "three fills so far; the rejection printed nothing on the tape"
    assert engine.tape[-1].price == Money(50_10)

    print("\n== POST_ONLY one tick away rests happily ==")
    posted, _ = router.submit(
        "kai", "ACME", Side.SELL, OrderType.LIMIT, 25, limit_price=Money(50_11),
        tif=TimeInForce.POST_ONLY,
    )
    assert posted.status is OrderStatus.NEW
    assert book.depth(Side.SELL) == [(Money(50_11), 25)]
    assert book.best_price(Side.BUY) < book.best_price(Side.SELL), "the book never crosses"
    print(f"  asks {[(str(p), q) for p, q in book.depth(Side.SELL)]}")

    print("\n== share conservation across the tape ==")
    net: dict[str, int] = {}
    for trade in engine.tape:
        net[trade.buyer] = net.get(trade.buyer, 0) + trade.quantity
        net[trade.seller] = net.get(trade.seller, 0) - trade.quantity
    assert sum(net.values()) == 0
    cash = sum(engine.portfolio(t).cash.minor for t in ("mia", "raj", "sam", "kai"))
    assert cash == 4 * 100_000_00, "cash only moves between accounts; none is created"
    print(f"  {len(engine.tape)} trades, net shares {sum(net.values())}, total cash {Money(cash)}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
