"""
Extension 2 (Senior) — a stop desk: stop-limit orders, and triggers that never fire mid-sweep.

What it adds
------------
`solution.py` parks stop orders and turns each one into a market order once the tape trades
through its trigger. Three things are missing, and all three are the same piece of state
interacting with an invariant the book already has.

  1. **Stop-limit.** A triggered stop becomes a *limit* order rather than a market order, so a
     stop-loss in a gapping market does not sell at any price at all. New state: a triggered
     stop-limit that does not cross **rests in the book**. A stop is no longer only a thing that
     consumes liquidity; after it triggers it can *become* liquidity, which the next stop in the
     cascade may then trade against.
  2. **The whole price path, not the last print.** `MatchingEngine._fire_stops` looks at
     `self._last[symbol]`, one number. A sweep prints a *sequence* of prices. The desk evaluates
     every parked stop against the whole path of the completed sweep, so a stop is tripped by any
     price the tape actually printed.
  3. **Deferred firing, and a bound on the cascade.** See below.

The invariant this collides with
--------------------------------
`OrderBook.match` computes an allocation plan against a snapshot of the resting orders at a
level, then applies it:

    resting = [o for o in level if o.is_open]
    for maker, shares in self._allocator.allocate(taker.remaining, resting):
        maker.record_fill(shares)

Between the plan and its application, the book must not change. A stop evaluated *during* the
sweep breaks exactly that: the taker's second level prints 49.50, a sell-stop at 49.80 trips, and
if it fires now its own market sell eats the level the outer taker is halfway through allocating.
The plan says "fill raj 60"; raj has 30 left; `Order.record_fill` raises
`InvalidOrderError: cannot fill 60 of 30`. The engine's `threading.RLock` does not help — this is
one thread re-entering itself, which is precisely what a re-entrant lock permits.
`_naive_reentrant_failure()` in this file provokes that failure on purpose, through the
`Allocator` seam, and `main` asserts the exact error text.

So the rule is: **evaluate triggers against a price path that is already history, and execute
them against a book that nobody is mid-sweep in.** `StopOrderDesk` runs a FIFO work queue after
each sweep returns. Each triggered stop executes as its own complete sweep, its prints extend
the path, and any stops those prints trip go on the back of the queue. Bounded by
`max_cascade_rounds`: a stop cascade in a thin book is how a flash crash works, and an unbounded
`_execute -> _fire_stops -> _execute` recursion is the software version of one. On the bound
being hit the desk halts, reports `halted=True`, and leaves the untriggered stops parked and
describable rather than half-applied.

Client-contract delta
---------------------
`solution.py` is unchanged and existing callers are unaffected. The desk parks its own stops and
never hands `OrderType.STOP` to the engine, so `MatchingEngine._fire_stops` stays dormant.
For callers of the desk:

  * `desk.submit(...)` returns a `SweepResult`, not `(Order, list[Trade])`. This is the delta
    that matters. `MatchingEngine.submit` already returns trades belonging to *other people's*
    stop orders mixed in with your own fills — a caller who sums `t.quantity` to get "my fill"
    is silently wrong the moment a stop trips. `SweepResult` splits `own` from `cascade` so the
    mixing is impossible to do by accident, and adds `triggered` and `halted`.
  * A parked stop is not an order: it has no book id and cannot be cancelled through
    `engine.cancel`. `desk.cancel_stop(stop_id)` is its own path, and cancelling a stop that has
    already triggered raises rather than silently succeeding.
  * `desk.pending` is the parked set. After a halt it is non-empty by design, and the caller is
    expected to look at it.

Money stays integer minor units end to end and every assertion below is an exact `Money` value.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from enum import Enum
from typing import Sequence

from solution import (
    BrokerageError,
    InvalidOrderError,
    MatchingEngine,
    Money,
    Order,
    OrderType,
    PriceTimePriority,
    Side,
    Trade,
)


class StopStatus(Enum):
    PARKED = "parked"
    TRIGGERED = "triggered"
    CANCELLED = "cancelled"


class StopDeskError(BrokerageError):
    """A stop the desk refuses to act on."""


@dataclass
class ParkedStop:
    """A stop or stop-limit waiting for the tape. Not an `Order` until it triggers."""

    id: str
    account: str
    symbol: str
    side: Side
    quantity: int
    stop_price: Money
    limit_price: Money | None = None  # None => becomes a market order
    status: StopStatus = StopStatus.PARKED
    order: Order | None = None  # the order it became, once triggered

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise StopDeskError(f"{self.id}: quantity must be positive")
        if self.limit_price is not None and self.side is Side.SELL:
            if self.limit_price.minor > self.stop_price.minor:
                raise StopDeskError(
                    f"{self.id}: a sell stop-limit priced above its trigger can never fill"
                )
        if self.limit_price is not None and self.side is Side.BUY:
            if self.limit_price.minor < self.stop_price.minor:
                raise StopDeskError(
                    f"{self.id}: a buy stop-limit priced below its trigger can never fill"
                )

    @property
    def is_stop_limit(self) -> bool:
        return self.limit_price is not None

    def tripped_by(self, price: Money) -> bool:
        if self.side is Side.BUY:
            return price.minor >= self.stop_price.minor
        return price.minor <= self.stop_price.minor

    def __str__(self) -> str:
        kind = f"stop-limit {self.limit_price}" if self.is_stop_limit else "stop-market"
        return f"{self.id} {self.side.value} {self.quantity} @stop {self.stop_price} ({kind})"


@dataclass(frozen=True, slots=True)
class SweepResult:
    """Everything one submission caused, with the caller's own fills kept separate."""

    order: Order
    own: tuple[Trade, ...] = ()
    cascade: tuple[Trade, ...] = ()
    triggered: tuple[ParkedStop, ...] = ()
    halted: bool = False

    @property
    def all_trades(self) -> tuple[Trade, ...]:
        return self.own + self.cascade

    @property
    def own_quantity(self) -> int:
        return sum(t.quantity for t in self.own)

    @property
    def path(self) -> tuple[Money, ...]:
        return tuple(t.price for t in self.all_trades)


class StopOrderDesk:
    """Parks stops, evaluates them against completed price paths, fires them in a bounded queue.

    Composition: the desk holds a `MatchingEngine` and only ever calls its public surface.
    """

    def __init__(self, engine: MatchingEngine, *, max_cascade_rounds: int = 8) -> None:
        self._engine = engine
        self._max_rounds = max_cascade_rounds
        self._stops: dict[str, ParkedStop] = {}
        self._ids = itertools.count(1)
        self.halts: list[str] = []

    @property
    def engine(self) -> MatchingEngine:
        return self._engine

    @property
    def pending(self) -> tuple[ParkedStop, ...]:
        return tuple(s for s in self._stops.values() if s.status is StopStatus.PARKED)

    def get_stop(self, stop_id: str) -> ParkedStop:
        try:
            return self._stops[stop_id]
        except KeyError:
            raise StopDeskError(f"no stop {stop_id}") from None

    def park(
        self,
        account: str,
        symbol: str,
        side: Side,
        quantity: int,
        *,
        stop_price: Money,
        limit_price: Money | None = None,
    ) -> ParkedStop:
        stop = ParkedStop(
            f"stp_{next(self._ids)}", account, symbol, side, quantity, stop_price, limit_price
        )
        self._stops[stop.id] = stop
        return stop

    def cancel_stop(self, stop_id: str) -> ParkedStop:
        stop = self.get_stop(stop_id)
        if stop.status is not StopStatus.PARKED:
            raise StopDeskError(f"{stop_id} is {stop.status.value}, too late to cancel")
        stop.status = StopStatus.CANCELLED
        return stop

    # -- submission -------------------------------------------------------
    def submit(
        self,
        account: str,
        symbol: str,
        side: Side,
        type_: OrderType,
        quantity: int,
        *,
        limit_price: Money | None = None,
    ) -> SweepResult:
        """Run one ordinary order to completion, then drain the stops its prints tripped."""
        order, own = self._engine.submit(
            account, symbol, side, type_, quantity, limit_price=limit_price
        )
        cascade, triggered, halted = self._drain(symbol, [t.price for t in own])
        return SweepResult(order, tuple(own), tuple(cascade), tuple(triggered), halted)

    def _tripped(self, symbol: str, path: Sequence[Money]) -> list[ParkedStop]:
        """Parked stops for `symbol` that any price on this already-completed path trips.

        Deterministic order: park order, which is `stp_` id order.
        """
        return [
            stop
            for stop in self._stops.values()
            if stop.symbol == symbol
            and stop.status is StopStatus.PARKED
            and any(stop.tripped_by(price) for price in path)
        ]

    def _drain(
        self, symbol: str, path: Sequence[Money]
    ) -> tuple[list[Trade], list[ParkedStop], bool]:
        """FIFO work queue. Nothing here runs while a sweep is in progress: `_engine.submit` has
        already returned before the first trigger is even evaluated."""
        cascade: list[Trade] = []
        triggered: list[ParkedStop] = []
        seen = list(path)
        for _round in range(self._max_rounds):
            batch = self._tripped(symbol, seen)
            if not batch:
                return cascade, triggered, False
            for stop in batch:
                # Mark before executing, so a stop can never trip itself with its own prints.
                stop.status = StopStatus.TRIGGERED
                order, trades = self._engine.submit(
                    stop.account,
                    stop.symbol,
                    stop.side,
                    OrderType.LIMIT if stop.is_stop_limit else OrderType.MARKET,
                    stop.quantity,
                    limit_price=stop.limit_price,
                )
                stop.order = order
                triggered.append(stop)
                cascade.extend(trades)
                seen.extend(t.price for t in trades)
        # The bound was reached and stops are still trippable. Stop rather than recurse.
        remaining = self._tripped(symbol, seen)
        if remaining:
            note = (
                f"{symbol}: cascade halted after {self._max_rounds} rounds with "
                f"{len(remaining)} stop(s) still trippable"
            )
            self.halts.append(note)
            return cascade, triggered, True
        return cascade, triggered, False


# The failure this design exists to prevent
# -----------------------------------------------------------------------------


class _MidSweepStopAllocator(PriceTimePriority):
    """A deliberately wrong design, kept only to prove what it costs.

    It evaluates a stop against the level it is *about to trade at* — i.e. from inside
    allocation, while `OrderBook.match` is holding a plan it has not applied yet.
    """

    name = "price-time-firing-stops-mid-sweep"

    def __init__(self) -> None:
        self.engine: MatchingEngine | None = None
        self.stop: tuple[str, str, Side, int, Money] | None = None
        self.fired = False

    def allocate(self, quantity: int, resting: Sequence[Order]) -> list[tuple[Order, int]]:
        plan = super().allocate(quantity, resting)
        if self.engine is None or self.stop is None or self.fired or not resting:
            return plan
        level = resting[0].limit_price
        account, symbol, side, qty, stop_price = self.stop
        if level is not None and level.minor <= stop_price.minor:
            self.fired = True  # re-entering our own allocator; only do this once
            self.engine.submit(account, symbol, side, OrderType.MARKET, qty)
        return plan


def _naive_reentrant_failure() -> str:
    """Provoke the mid-sweep trigger bug and return the exact error text it produces."""
    allocator = _MidSweepStopAllocator()
    engine = MatchingEngine(allocator)
    allocator.engine = engine
    engine.open_account("mia", Money(1_000_000_00))
    engine.open_account("raj", Money(1_000_000_00))
    engine.open_account("sam", Money(0), {"ACME": (100, Money(49_00))})
    engine.open_account("kai", Money(0), {"ACME": (30, Money(49_00))})
    engine.submit("mia", "ACME", Side.BUY, OrderType.LIMIT, 40, limit_price=Money(50_00))
    engine.submit("raj", "ACME", Side.BUY, OrderType.LIMIT, 60, limit_price=Money(49_50))
    allocator.stop = ("kai", "ACME", Side.SELL, 30, Money(49_80))
    try:
        engine.submit("sam", "ACME", Side.SELL, OrderType.MARKET, 100)
    except InvalidOrderError as exc:
        return str(exc)
    raise AssertionError("expected the mid-sweep trigger to corrupt the allocation plan")


# Demo
# -----------------------------------------------------------------------------


def _seed(engine: MatchingEngine, *traders: str, shares: int = 1_000) -> None:
    for trader in traders:
        engine.open_account(trader, Money(1_000_000_00), {"ACME": (shares, Money(49_00))})


def main() -> None:
    print("== why triggers are never evaluated mid-sweep ==")
    message = _naive_reentrant_failure()
    print(f"  firing from inside allocate(): InvalidOrderError: {message}")
    assert message.endswith("cannot fill 60 of 30"), message
    assert "cannot fill" in message, "the plan was applied to a book that moved underneath it"

    # ------------------------------------------------------------------
    print("\n== the desk: one sweep, prints 50.00 then 49.50, trips a stop at 49.80 ==")
    engine = MatchingEngine()
    _seed(engine, "mia", "raj", "sam", "kai", "ivy")
    desk = StopOrderDesk(engine)
    engine.submit("mia", "ACME", Side.BUY, OrderType.LIMIT, 40, limit_price=Money(50_00))
    engine.submit("raj", "ACME", Side.BUY, OrderType.LIMIT, 60, limit_price=Money(49_50))
    engine.submit("ivy", "ACME", Side.BUY, OrderType.LIMIT, 200, limit_price=Money(49_00))
    stop = desk.park("kai", "ACME", Side.SELL, 30, stop_price=Money(49_80))
    print(f"  parked {stop}")
    assert desk.pending == (stop,)

    result = desk.submit("sam", "ACME", Side.SELL, OrderType.MARKET, 100)
    print(f"  path {[str(p) for p in result.path]}")
    for trade in result.own:
        print(f"  own      {trade}")
    for trade in result.cascade:
        print(f"  cascade  {trade}")
    assert result.own_quantity == 100, "the caller's own fill is exactly the 100 they sent"
    assert [(t.price, t.quantity) for t in result.own] == [
        (Money(50_00), 40),
        (Money(49_50), 60),
    ]
    assert result.triggered == (stop,) and stop.status is StopStatus.TRIGGERED
    assert [(t.price, t.quantity) for t in result.cascade] == [(Money(49_00), 30)]
    assert result.halted is False and desk.pending == ()
    assert stop.order is not None and stop.order.filled == 30

    print("\n== the delta: mixing own and cascade is what the old return type invited ==")
    assert sum(t.quantity for t in result.all_trades) == 130
    assert result.own_quantity == 100, "130 would have been the wrong answer to 'my fill'"
    print(f"  own {result.own_quantity}, cascade {sum(t.quantity for t in result.cascade)}")

    print("\n== money is exact ==")
    sam = engine.portfolio("sam")
    expected_sam = Money(1_000_000_00) + Money(50_00) * 40 + Money(49_50) * 60
    assert sam.cash == expected_sam and sam.cash == Money(1_004_970_00)
    assert sam.position("ACME").quantity == 900
    kai = engine.portfolio("kai")
    assert kai.cash == Money(1_000_000_00) + Money(49_00) * 30
    assert kai.cash == Money(1_001_470_00), "30 shares sold at 49.00, to the cent"
    print(f"  sam cash {sam.cash}, kai cash {kai.cash}")
    assert kai.realised_pnl == Money(0), "kai sold at exactly the 49.00 average cost"

    # ------------------------------------------------------------------
    print("\n== a stop-limit that triggers but does not cross becomes resting liquidity ==")
    engine2 = MatchingEngine()
    _seed(engine2, "mia", "raj", "sam", "kai")
    desk2 = StopOrderDesk(engine2)
    engine2.submit("mia", "ACME", Side.BUY, OrderType.LIMIT, 50, limit_price=Money(50_00))
    protected = desk2.park(
        "kai", "ACME", Side.SELL, 40, stop_price=Money(50_00), limit_price=Money(49_90)
    )
    result2 = desk2.submit("sam", "ACME", Side.SELL, OrderType.MARKET, 50)
    book2 = engine2.book("ACME")
    print(f"  {protected} triggered, book asks {[(str(p), q) for p, q in book2.depth(Side.SELL)]}")
    assert result2.triggered == (protected,)
    assert result2.cascade == (), "nothing crossed 49.90; it rested instead of selling at any price"
    assert book2.depth(Side.SELL) == [(Money(49_90), 40)]
    assert protected.order is not None and protected.order.filled == 0
    assert engine2.portfolio("kai").cash == Money(1_000_000_00), "resting costs nothing"

    print("\n== and the stop-market version in the same book sells into nothing ==")
    engine3 = MatchingEngine()
    _seed(engine3, "mia", "sam", "kai")
    desk3 = StopOrderDesk(engine3)
    engine3.submit("mia", "ACME", Side.BUY, OrderType.LIMIT, 50, limit_price=Money(50_00))
    naked = desk3.park("kai", "ACME", Side.SELL, 40, stop_price=Money(50_00))
    result3 = desk3.submit("sam", "ACME", Side.SELL, OrderType.MARKET, 50)
    assert result3.triggered == (naked,)
    assert result3.cascade == (), "the book was emptied by the sweep; a market order never rests"
    assert naked.order is not None and naked.order.filled == 0
    assert engine3.book("ACME").depth(Side.SELL) == [], "the stop-market left nothing behind"
    print("  stop-market: 0 filled, nothing resting; stop-limit: 0 filled, 40 resting at 49.90")

    # ------------------------------------------------------------------
    print("\n== a cascade: one stop's prints trip the next one down ==")
    engine4 = MatchingEngine()
    _seed(engine4, "mia", "raj", "ivy", "sam", "kai", "lou")
    desk4 = StopOrderDesk(engine4)
    for price, size, who in (
        (Money(50_00), 40, "mia"),
        (Money(49_00), 40, "raj"),
        (Money(48_00), 200, "ivy"),
    ):
        engine4.submit(who, "ACME", Side.BUY, OrderType.LIMIT, size, limit_price=price)
    high = desk4.park("kai", "ACME", Side.SELL, 40, stop_price=Money(49_50))
    low = desk4.park("lou", "ACME", Side.SELL, 25, stop_price=Money(48_50))
    result4 = desk4.submit("sam", "ACME", Side.SELL, OrderType.MARKET, 60)
    print(f"  path {[str(p) for p in result4.path]}")
    print(f"  triggered in order: {[s.id for s in result4.triggered]}")
    assert result4.own_quantity == 60 and result4.own[0].price == Money(50_00)
    assert result4.triggered == (high, low), "the 49.50 stop fired first and dragged in the 48.50"
    assert [(t.price, t.quantity) for t in result4.cascade] == [
        (Money(49_00), 20),
        (Money(48_00), 20),
        (Money(48_00), 25),
    ]
    assert result4.halted is False and desk4.pending == ()
    assert engine4.portfolio("lou").cash == Money(1_000_000_00) + Money(48_00) * 25
    assert engine4.portfolio("lou").cash == Money(1_001_200_00)

    print("\n== but only after the outer sweep finished: the book never moved under a plan ==")
    book4 = engine4.book("ACME")
    assert book4.depth(Side.BUY) == [(Money(48_00), 155)], "200 - 20 - 25 left at 48.00"
    assert book4.depth(Side.SELL) == []
    assert book4.best_price(Side.SELL) is None
    print(f"  bids {[(str(p), q) for p, q in book4.depth(Side.BUY)]}")

    # ------------------------------------------------------------------
    print("\n== the bound: a cascade that will not settle is halted, not recursed ==")
    engine5 = MatchingEngine()
    _seed(engine5, "mia", "raj", "ivy", "eve", "sam", "a", "b", "c")
    desk5 = StopOrderDesk(engine5, max_cascade_rounds=2)
    for price, size, who in (
        (Money(50_00), 20, "mia"),
        (Money(49_00), 20, "raj"),
        (Money(48_00), 20, "ivy"),
        (Money(47_00), 200, "eve"),
    ):
        engine5.submit(who, "ACME", Side.BUY, OrderType.LIMIT, size, limit_price=price)
    rungs = [
        desk5.park("a", "ACME", Side.SELL, 20, stop_price=Money(49_50)),
        desk5.park("b", "ACME", Side.SELL, 20, stop_price=Money(48_50)),
        desk5.park("c", "ACME", Side.SELL, 20, stop_price=Money(47_50)),
    ]
    result5 = desk5.submit("sam", "ACME", Side.SELL, OrderType.MARKET, 40)
    print(f"  triggered {[s.id for s in result5.triggered]}, halted {result5.halted}")
    print(f"  {desk5.halts[-1]}")
    assert result5.halted is True
    assert result5.triggered == (rungs[0], rungs[1]), "two rounds, two rungs"
    assert desk5.pending == (rungs[2],), "the third rung is parked and visible, not lost"
    assert rungs[2].status is StopStatus.PARKED and rungs[2].order is None
    assert desk5.halts == [
        "ACME: cascade halted after 2 rounds with 1 stop(s) still trippable"
    ]

    print("\n== cancelling a stop, and failing to cancel one that already went ==")
    assert desk5.cancel_stop(rungs[2].id).status is StopStatus.CANCELLED
    assert desk5.pending == ()
    for stop_id, expected in ((rungs[2].id, "cancelled"), (rungs[0].id, "triggered")):
        try:
            desk5.cancel_stop(stop_id)
            raise AssertionError(f"{stop_id} must not be cancellable twice")
        except StopDeskError as exc:
            print(f"  {exc}")
            assert expected in str(exc)

    print("\n== a stop-limit that could never fill is refused at park time ==")
    try:
        desk5.park("a", "ACME", Side.SELL, 10, stop_price=Money(40_00), limit_price=Money(45_00))
        raise AssertionError("an unfillable stop-limit must be refused")
    except StopDeskError as exc:
        print(f"  {exc}")

    print("\n== conservation across every engine ==")
    for label, eng, traders in (
        ("desk", engine, ("mia", "raj", "sam", "kai", "ivy")),
        ("cascade", engine4, ("mia", "raj", "ivy", "sam", "kai", "lou")),
        ("halted", engine5, ("mia", "raj", "ivy", "eve", "sam", "a", "b", "c")),
    ):
        cash = sum(eng.portfolio(t).cash.minor for t in traders)
        shares = sum(eng.portfolio(t).position("ACME").quantity for t in traders)
        resting_bids = sum(q for _, q in eng.book("ACME").depth(Side.BUY))
        assert cash == len(traders) * 1_000_000_00, f"{label}: cash was created"
        assert shares == len(traders) * 1_000, f"{label}: shares were created"
        print(f"  {label}: cash {Money(cash)}, shares {shares}, bids resting {resting_bids}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
