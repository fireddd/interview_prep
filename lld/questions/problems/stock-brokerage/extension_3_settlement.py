"""
Extension 3 (Staff) — settlement: buying power, holdings and settled cash are three numbers.

What it adds
------------
A settlement layer with a deterministic, injected trading-day clock (T+1 by default), plus:

  * **Reservations.** Buying power is committed when an order is *submitted*, not when it fills,
    and released as fills land, on cancel, and on the residual of a partial fill. Shares work the
    same way: shares committed to an open sell are not deliverable to a second sell.
  * **Unsettled proceeds.** Selling credits buying power immediately and settled cash only on the
    settlement session. Debits do not wait — you can spend a sale's proceeds before they arrive,
    but you cannot withdraw them.
  * **Good-faith violation detection.** Buy with unsettled proceeds, sell before those proceeds
    settle, and you have sold something you never paid for. The ledger records it by name.
  * **`AccountStatement`**, which refuses to collapse to one number.

The tension
-----------
`Portfolio` exposes `cash: Money` and `market_value(marks) -> Money`. Both are a single `Money`,
and the type says nothing about *which* number it is. In `solution.py` that is not a bug, because
there is only one: cash moves the instant a fill is applied, so the money you have and the money
you may spend and the money you may withdraw are the same integer.

Settlement makes them three integers, permanently:

    settled cash     what has actually arrived; the only thing you may withdraw
    buying power     settled + unsettled proceeds - reservations; what you may trade with
    equity           cash of both kinds plus stock marked to a price you did not trade at

They are three answers to three different questions and the honest answer to "how much money do I
have" is "name the question". The obvious move — add `settled_cash` and `buying_power` next to
`cash` — is the wrong one. It leaves `Portfolio.cash` sitting there as the shortest, most
obvious, most wrong thing to reach for, and now there are three ways to be right and one way to
be quietly wrong. Handing a customer their unsettled proceeds as withdrawable cash is not a
rounding error; it is lending them money without a credit decision, and it is precisely how
brokerages end up funding trades against money that does not exist.

But the layer cannot delete `Portfolio.cash` either. `solution.py` is frozen, `Portfolio` is the
books of record, and existing callers — `MatchingEngine._settle` above all — depend on it.

The resolution
--------------
Split *authority* from *record*, and make the split checkable rather than merely documented.

  1. `Portfolio` keeps its exact current meaning and is never modified: it records **what
     happened**. `Portfolio.cash` is redefined in prose as *total cash on deposit, settled or
     not* — a true statement about the past and never a spendable number.
  2. `SettlementLedger` is the authority on **what may happen next**. Every risk decision goes
     through it. It never writes to `Portfolio`; the engine still does that.
  3. Because the two are separate, they can disagree — and a layer whose safety depends on
     everyone politely using the front door is not safe, it is lucky. So `reconcile()` is a real
     method with real teeth: it compares the ledger's own cash and share counts against
     `Portfolio` and raises `ReconciliationError` on any drift. `main()` deliberately submits an
     order behind the desk's back and asserts that reconciliation catches it.
  4. `AccountStatement` has no `cash`, no `total` and no `value`. Callers must name the number.
     This is the part of the client contract that genuinely breaks, and it breaks on purpose: a
     caller that used to write `portfolio.cash` gets a compile-time-shaped failure
     (`AttributeError`) rather than a plausible wrong number.

What this deliberately does not do: margin, interest, corporate actions, or a real calendar.
The clock is an injected integer session counter, so every assertion below is deterministic —
no sleeps, no wall clock, no RNG.

Client-contract delta
---------------------
  * New submit path. `SettledBrokerage.submit(...)` returns a `FillReport`, and may now *refuse*
    an order that `MatchingEngine.submit` would have accepted, raising `InsufficientBuyingPower`
    or `InsufficientDeliverableShares`. Rejection is pre-trade: nothing reaches the book.
  * A resting order now costs buying power while it rests. Two orders that were each individually
    affordable are no longer both submittable. This is a behaviour change for existing callers
    who move to this path, and it is the point of the extension.
  * `withdraw` exists and is the only operation gated on settled cash.
  * `statement(...)` replaces `portfolio.cash` / `portfolio.market_value(...)` as the reporting
    surface, and does not offer a single-number answer.
  * `reconcile()` must be called (or scheduled) by the operator; a settlement layer that is never
    reconciled is decoration.

Money is integer minor units throughout, including the settled/unsettled split, and every
assertion below is an exact `Money`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Sequence

from solution import (
    BrokerageError,
    MatchingEngine,
    Money,
    Order,
    OrderType,
    Portfolio,
    Side,
    Trade,
)

ZERO = Money(0)


# Errors
# -----------------------------------------------------------------------------


class SettlementError(BrokerageError):
    """Base for the settlement layer."""


class InsufficientBuyingPower(SettlementError):
    """The order would commit more cash than the account may trade with."""


class InsufficientDeliverableShares(SettlementError):
    """The shares are already committed to another open sell order."""


class InsufficientSettledCash(SettlementError):
    """A withdrawal against money that has not arrived."""


class ReconciliationError(SettlementError):
    """The ledger and the books of record disagree. Somebody went round the desk."""


# Clock
# -----------------------------------------------------------------------------


class SettlementClock:
    """An injected trading-day counter. Sessions, not seconds: no sleeps, no wall clock."""

    def __init__(self, session: int = 0) -> None:
        self.session = session

    def advance(self, sessions: int = 1) -> int:
        if sessions < 1:
            raise SettlementError("the clock only moves forward")
        self.session += sessions
        return self.session


# Ledger records
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PendingCredit:
    """Sale proceeds that exist for trading but not for withdrawal until `settles_on`."""

    amount: Money
    settles_on: int
    symbol: str


@dataclass(frozen=True, slots=True)
class UnsettledPurchase:
    """Shares bought with money that had not settled. Selling these early is free-riding."""

    symbol: str
    shares: int
    funded_until: int


@dataclass
class Reservation:
    """Buying power or shares committed to one open order."""

    order_id: str
    symbol: str
    side: Side
    cash: Money = ZERO
    shares: int = 0
    unit: Money | None = None  # reserved price per share; None for a market order


@dataclass(frozen=True, slots=True)
class AccountStatement:
    """Three numbers, named. There is deliberately no `cash`, `total` or `value` here."""

    owner: str
    session: int
    settled_cash: Money
    unsettled_proceeds: Money
    reserved_cash: Money
    buying_power: Money
    withdrawable: Money
    holdings: Mapping[str, int]
    deliverable: Mapping[str, int]
    equity: Money
    violations: tuple[str, ...]

    def __str__(self) -> str:
        return (
            f"{self.owner} @session {self.session}: settled {self.settled_cash}, "
            f"unsettled {self.unsettled_proceeds}, reserved {self.reserved_cash} | "
            f"buying power {self.buying_power}, withdrawable {self.withdrawable}, "
            f"equity {self.equity}"
        )


@dataclass(frozen=True, slots=True)
class FillReport:
    """What a gated submission did, and what it left committed."""

    order: Order
    trades: tuple[Trade, ...]
    reserved_cash: Money
    reserved_shares: int

    @property
    def filled(self) -> int:
        return self.order.filled


# The ledger
# -----------------------------------------------------------------------------


class SettlementLedger:
    """The authority on what an account may do next. Never writes to `Portfolio`."""

    def __init__(
        self, portfolio: Portfolio, clock: SettlementClock, *, settlement_days: int = 1
    ) -> None:
        self._portfolio = portfolio
        self._clock = clock
        self._days = settlement_days
        # `_settled` may go negative: that is the account owing the settlement system, and it is
        # exactly the signal that gets buried when everything is collapsed into one number.
        self._settled: Money = portfolio.cash
        self._pending: list[PendingCredit] = []
        self._unsettled_buys: list[UnsettledPurchase] = []
        self._reservations: dict[str, Reservation] = {}
        self._owned: dict[str, int] = {
            symbol: position.quantity for symbol, position in portfolio.positions.items()
        }
        self.violations: list[str] = []
        self.flows: list[tuple[int, str, Money]] = [(clock.session, "opening", portfolio.cash)]

    @property
    def owner(self) -> str:
        return self._portfolio.owner

    # -- maturation ------------------------------------------------------
    def mature(self) -> None:
        """Move everything the clock has reached into settled state. Idempotent."""
        now = self._clock.session
        due = [c for c in self._pending if c.settles_on <= now]
        for credit in due:
            self._settled = self._settled + credit.amount
            self._pending.remove(credit)
        self._unsettled_buys = [b for b in self._unsettled_buys if b.funded_until > now]

    # -- the three numbers ------------------------------------------------
    @property
    def settled_cash(self) -> Money:
        self.mature()
        return self._settled

    @property
    def unsettled_proceeds(self) -> Money:
        self.mature()
        return Money(sum(c.amount.minor for c in self._pending))

    @property
    def total_cash(self) -> Money:
        """The reconciliation target: this must always equal `Portfolio.cash`."""
        return self.settled_cash + self.unsettled_proceeds

    @property
    def reserved_cash(self) -> Money:
        return Money(sum(r.cash.minor for r in self._reservations.values()))

    @property
    def buying_power(self) -> Money:
        return self.total_cash - self.reserved_cash

    @property
    def withdrawable(self) -> Money:
        raw = self.settled_cash - self.reserved_cash
        return raw if raw.minor > 0 else ZERO

    def owned(self, symbol: str) -> int:
        return self._owned.get(symbol, 0)

    def committed_shares(self, symbol: str) -> int:
        return sum(
            r.shares
            for r in self._reservations.values()
            if r.symbol == symbol and r.side is Side.SELL
        )

    def deliverable(self, symbol: str) -> int:
        return self.owned(symbol) - self.committed_shares(symbol)

    # -- reservations -----------------------------------------------------
    def reserve_cash(
        self, order_id: str, symbol: str, amount: Money, unit: Money | None = None
    ) -> None:
        if amount > self.buying_power:
            raise InsufficientBuyingPower(
                f"{self.owner}: {amount} needed, buying power {self.buying_power}"
            )
        self._reservations[order_id] = Reservation(
            order_id, symbol, Side.BUY, cash=amount, unit=unit
        )

    def reserve_shares(self, order_id: str, symbol: str, shares: int) -> None:
        if shares > self.deliverable(symbol):
            raise InsufficientDeliverableShares(
                f"{self.owner}: {shares} {symbol} needed, "
                f"{self.deliverable(symbol)} deliverable "
                f"({self.owned(symbol)} owned, {self.committed_shares(symbol)} committed)"
            )
        self._reservations[order_id] = Reservation(order_id, symbol, Side.SELL, shares=shares)

    def adopt(self, order_id: str, held: Reservation) -> None:
        """Re-key a reservation made under a probe id onto the engine's real order id."""
        held.order_id = order_id
        self._reservations[order_id] = held

    def release(self, order_id: str) -> Reservation | None:
        return self._reservations.pop(order_id, None)

    def reservation(self, order_id: str) -> Reservation | None:
        return self._reservations.get(order_id)

    # -- posting fills ----------------------------------------------------
    def post_buy(self, order_id: str, symbol: str, shares: int, price: Money) -> None:
        """A purchase. The debit does not wait for settlement; the shares may be unsettled."""
        self.mature()
        cost = price * shares
        funded_by_unsettled = self._settled < cost
        self._settled = self._settled - cost
        self._owned[symbol] = self.owned(symbol) + shares
        self.flows.append((self._clock.session, f"buy {shares} {symbol}", ZERO - cost))
        if funded_by_unsettled and self._pending:
            latest = max(c.settles_on for c in self._pending)
            self._unsettled_buys.append(UnsettledPurchase(symbol, shares, latest))
        held = self._reservations.get(order_id)
        if held is not None:
            # Release what was *reserved* for these shares, not what they cost. A limit buy
            # reserved `limit * shares`; filling below the limit frees the difference at once.
            per_share = held.unit if held.unit is not None else price
            committed = per_share * shares
            spent = committed if committed < held.cash else held.cash
            held.cash = held.cash - spent

    def post_sell(self, order_id: str, symbol: str, shares: int, price: Money) -> None:
        """A sale. Proceeds are tradeable now and withdrawable on the settlement session."""
        self.mature()
        self._flag_free_riding(symbol, shares)
        proceeds = price * shares
        self._pending.append(
            PendingCredit(proceeds, self._clock.session + self._days, symbol)
        )
        self._owned[symbol] = self.owned(symbol) - shares
        self.flows.append((self._clock.session, f"sell {shares} {symbol}", proceeds))
        held = self._reservations.get(order_id)
        if held is not None:
            held.shares = max(0, held.shares - shares)

    def _flag_free_riding(self, symbol: str, shares: int) -> None:
        left = shares
        for purchase in list(self._unsettled_buys):
            if left == 0 or purchase.symbol != symbol:
                continue
            taken = min(left, purchase.shares)
            self.violations.append(
                f"good-faith violation: {self.owner} sold {taken} {symbol} bought with funds "
                f"that do not settle until session {purchase.funded_until}"
            )
            self._unsettled_buys.remove(purchase)
            if purchase.shares > taken:
                self._unsettled_buys.append(
                    UnsettledPurchase(symbol, purchase.shares - taken, purchase.funded_until)
                )
            left -= taken

    # -- withdrawal -------------------------------------------------------
    def withdraw(self, amount: Money) -> Money:
        if amount.minor <= 0:
            raise SettlementError("withdraw a positive amount")
        if amount > self.withdrawable:
            raise InsufficientSettledCash(
                f"{self.owner}: {amount} requested, {self.withdrawable} withdrawable "
                f"(buying power is {self.buying_power}, which is not yours to take)"
            )
        self._settled = self._settled - amount
        self._portfolio.cash = self._portfolio.cash - amount  # books of record follow
        self.flows.append((self._clock.session, "withdrawal", ZERO - amount))
        return amount

    # -- reporting --------------------------------------------------------
    def statement(self, marks: Mapping[str, Money] | None = None) -> AccountStatement:
        marks = marks or {}
        holdings = {s: q for s, q in self._owned.items() if q}
        equity = self.total_cash
        for symbol, quantity in holdings.items():
            equity = equity + marks.get(symbol, ZERO) * quantity
        return AccountStatement(
            owner=self.owner,
            session=self._clock.session,
            settled_cash=self.settled_cash,
            unsettled_proceeds=self.unsettled_proceeds,
            reserved_cash=self.reserved_cash,
            buying_power=self.buying_power,
            withdrawable=self.withdrawable,
            holdings=dict(holdings),
            deliverable={s: self.deliverable(s) for s in holdings},
            equity=equity,
            violations=tuple(self.violations),
        )

    def reconcile(self) -> None:
        """The ledger and the books of record must agree, or somebody went round the desk."""
        if self.total_cash != self._portfolio.cash:
            raise ReconciliationError(
                f"{self.owner}: ledger total cash {self.total_cash} != "
                f"portfolio cash {self._portfolio.cash}"
            )
        for symbol, position in self._portfolio.positions.items():
            if self.owned(symbol) != position.quantity:
                raise ReconciliationError(
                    f"{self.owner}: ledger holds {self.owned(symbol)} {symbol}, "
                    f"portfolio holds {position.quantity}"
                )


# The gated brokerage
# -----------------------------------------------------------------------------


@dataclass
class SettledBrokerage:
    """The only safe submit path. Composes a `MatchingEngine`; never subclasses it."""

    engine: MatchingEngine
    clock: SettlementClock
    settlement_days: int = 1
    ledgers: dict[str, SettlementLedger] = field(default_factory=dict)

    def open_account(
        self, owner: str, cash: Money, holdings: Mapping[str, tuple[int, Money]] = {}
    ) -> SettlementLedger:
        portfolio = self.engine.open_account(owner, cash, holdings)
        ledger = SettlementLedger(portfolio, self.clock, settlement_days=self.settlement_days)
        self.ledgers[owner] = ledger
        return ledger

    def ledger(self, owner: str) -> SettlementLedger:
        return self.ledgers[owner]

    # -- pre-trade sizing -------------------------------------------------
    def _worst_case_cost(
        self, symbol: str, quantity: int, type_: OrderType, limit_price: Money | None
    ) -> Money:
        if type_ is OrderType.LIMIT:
            assert limit_price is not None
            return limit_price * quantity  # fills are at or better than the limit
        # A market buy can only spend what is actually resting; the rest is cancelled.
        cost, left = ZERO, quantity
        for price, size in self.engine.book(symbol).depth(Side.SELL):
            if left == 0:
                break
            take = min(left, size)
            cost = cost + price * take
            left -= take
        return cost

    def submit(
        self,
        account: str,
        symbol: str,
        side: Side,
        type_: OrderType,
        quantity: int,
        *,
        limit_price: Money | None = None,
    ) -> FillReport:
        ledger = self.ledger(account)
        ledger.mature()

        # 1. Reserve first. A rejection happens before anything reaches the book.
        probe_id = f"probe:{account}:{symbol}:{len(ledger.flows)}"
        if side is Side.BUY:
            ledger.reserve_cash(
                probe_id,
                symbol,
                self._worst_case_cost(symbol, quantity, type_, limit_price),
                limit_price if type_ is OrderType.LIMIT else None,
            )
        else:
            ledger.reserve_shares(probe_id, symbol, quantity)

        # 2. Send, then re-key the reservation onto the real order id.
        order, trades = self.engine.submit(
            account, symbol, side, type_, quantity, limit_price=limit_price
        )
        held = ledger.release(probe_id)
        assert held is not None
        ledger.adopt(order.id, held)  # the same commitment, under the engine's id

        # 3. Post every fill to every ledger that owns a side of it, makers included.
        self._post(trades)

        # 4. A closed order keeps nothing; a resting one keeps the residual.
        self._settle_reservation(ledger, order)
        remaining = ledger.reservation(order.id)
        return FillReport(
            order,
            tuple(trades),
            remaining.cash if remaining else ZERO,
            remaining.shares if remaining else 0,
        )

    def _post(self, trades: Sequence[Trade]) -> None:
        for trade in trades:
            buyer = self.ledgers.get(trade.buyer)
            seller = self.ledgers.get(trade.seller)
            if buyer is not None:
                buyer.post_buy(trade.buy_order_id, trade.symbol, trade.quantity, trade.price)
            if seller is not None:
                seller.post_sell(trade.sell_order_id, trade.symbol, trade.quantity, trade.price)
            # A maker that has now finished releases whatever it still had committed.
            for side_ledger, order_id in ((buyer, trade.buy_order_id), (seller, trade.sell_order_id)):
                if side_ledger is None:
                    continue
                book_order = self._lookup(trade.symbol, order_id)
                if book_order is not None and not book_order.is_open:
                    side_ledger.release(order_id)

    def _lookup(self, symbol: str, order_id: str) -> Order | None:
        try:
            return self.engine.book(symbol).get(order_id)
        except BrokerageError:
            return None  # a taker that never rested is not in the book

    @staticmethod
    def _settle_reservation(ledger: SettlementLedger, order: Order) -> None:
        if order.is_open:
            return  # still working: the residual stays committed
        ledger.release(order.id)

    def cancel(self, account: str, symbol: str, order_id: str) -> Order:
        order = self.engine.cancel(symbol, order_id)
        self.ledger(account).release(order_id)
        return order

    def withdraw(self, account: str, amount: Money) -> Money:
        return self.ledger(account).withdraw(amount)

    def statement(self, account: str, marks: Mapping[str, Money] | None = None) -> AccountStatement:
        return self.ledger(account).statement(marks)

    def reconcile(self) -> None:
        for ledger in self.ledgers.values():
            ledger.reconcile()


# Demo
# -----------------------------------------------------------------------------


def main() -> None:
    clock = SettlementClock(session=0)
    desk = SettledBrokerage(MatchingEngine(), clock, settlement_days=1)
    sam = desk.open_account("sam", Money(10_000_00), {"ACME": (200, Money(40_00))})
    desk.open_account("mkt", Money(1_000_000_00), {"ACME": (10_000, Money(40_00))})

    print("== resting liquidity from the market maker ==")
    desk.submit("mkt", "ACME", Side.SELL, OrderType.LIMIT, 400, limit_price=Money(50_00))
    desk.submit("mkt", "ACME", Side.BUY, OrderType.LIMIT, 400, limit_price=Money(49_00))
    assert desk.ledger("mkt").deliverable("ACME") == 10_000 - 400, "400 committed to an open sell"

    print("\n== money is exact: 50.10 twice is one price level, in binary it is two ==")
    assert 50.10 != 50.30 - 0.20, "float 50.10 is not float 50.10"
    assert Money(50_10) == Money(50_30) - Money(20)
    assert len({Money(50_10): 1, Money(50_30) - Money(20): 1}) == 1

    # ------------------------------------------------------------------
    print("\n== sam sells 100 ACME at 49.00: tradeable now, withdrawable at T+1 ==")
    report = desk.submit("sam", "ACME", Side.SELL, OrderType.MARKET, 100)
    assert report.filled == 100 and report.trades[0].price == Money(49_00)
    st = desk.statement("sam", {"ACME": Money(49_00)})
    print(f"  {st}")
    assert st.settled_cash == Money(10_000_00), "the proceeds have not arrived"
    assert st.unsettled_proceeds == Money(49_00) * 100 == Money(4_900_00)
    assert st.buying_power == Money(14_900_00), "but they can be traded with"
    assert st.withdrawable == Money(10_000_00), "and they cannot be taken out"
    assert st.holdings == {"ACME": 100} and st.deliverable == {"ACME": 100}
    assert st.equity == Money(14_900_00) + Money(49_00) * 100 == Money(19_800_00)
    assert len({st.settled_cash, st.buying_power, st.equity}) == 3, "three different numbers"

    print("\n== the statement will not answer 'how much money do I have' ==")
    for name in ("cash", "total", "value", "balance"):
        assert not hasattr(st, name), f"AccountStatement must not offer `{name}`"
    try:
        _ = st.cash  # type: ignore[attr-defined]
        raise AssertionError("the single-number shortcut must not exist")
    except AttributeError as exc:
        print(f"  {exc}")

    print("\n== withdrawing the buying power is refused ==")
    try:
        desk.withdraw("sam", Money(14_900_00))
        raise AssertionError("unsettled proceeds must not be withdrawable")
    except InsufficientSettledCash as exc:
        print(f"  {exc}")
    assert desk.ledger("sam").settled_cash == Money(10_000_00), "the refusal changed nothing"

    # ------------------------------------------------------------------
    print("\n== spending unsettled proceeds is allowed, and it is recorded ==")
    buy = desk.submit("sam", "ACME", Side.BUY, OrderType.LIMIT, 250, limit_price=Money(50_00))
    assert buy.filled == 250
    st = desk.statement("sam")
    print(f"  {st}")
    assert st.settled_cash == Money(10_000_00) - Money(50_00) * 250 == Money(-2_500_00)
    assert st.settled_cash.minor < 0, "settled cash went negative: sam owes the settlement system"
    assert st.withdrawable == ZERO, "nothing is withdrawable while settled cash is negative"
    assert st.buying_power == Money(2_400_00) == Money(-2_500_00) + Money(4_900_00)
    assert st.holdings == {"ACME": 350}
    assert desk.ledger("sam").violations == [], "buying with unsettled funds is not itself a sin"

    print("\n== selling those shares before the funds settle is the sin ==")
    desk.submit("sam", "ACME", Side.SELL, OrderType.LIMIT, 50, limit_price=Money(49_00))
    violations = desk.ledger("sam").violations
    print(f"  {violations[0]}")
    assert len(violations) == 1 and "good-faith violation" in violations[0]
    assert "session 1" in violations[0]

    print("\n== the clock advances one session and the proceeds arrive ==")
    assert clock.advance() == 1
    st = desk.statement("sam")
    print(f"  {st}")
    assert st.unsettled_proceeds == ZERO, "both T+1 sales have now settled"
    assert st.settled_cash == Money(-2_500_00) + Money(4_900_00) + Money(49_00) * 50
    assert st.settled_cash == Money(4_850_00)
    assert st.withdrawable == st.buying_power == Money(4_850_00), "settled: the split closes"
    taken = desk.withdraw("sam", Money(2_000_00))
    assert taken == Money(2_000_00)
    assert sam.settled_cash == Money(2_850_00) and sam.total_cash == Money(2_850_00)
    assert desk.statement("sam").withdrawable == Money(2_850_00)
    print(f"  withdrew {taken}, {desk.statement('sam').withdrawable} left withdrawable")
    desk.reconcile()

    # ------------------------------------------------------------------
    print("\n== reservations: a resting order costs buying power while it rests ==")
    clock.advance()
    desk2 = SettledBrokerage(MatchingEngine(), clock, settlement_days=1)
    ann = desk2.open_account("ann", Money(10_000_00))
    desk2.open_account("mm", Money(1_000_000_00), {"ACME": (10_000, Money(40_00))})
    desk2.submit("mm", "ACME", Side.SELL, OrderType.LIMIT, 100, limit_price=Money(60_00))

    resting = desk2.submit("ann", "ACME", Side.BUY, OrderType.LIMIT, 100, limit_price=Money(50_00))
    assert resting.filled == 0, "50.00 does not cross a 60.00 offer"
    assert resting.reserved_cash == Money(5_000_00), "committed while it works"
    assert ann.buying_power == Money(5_000_00) and ann.total_cash == Money(10_000_00)
    print(f"  cash {ann.total_cash}, reserved {ann.reserved_cash}, buying power {ann.buying_power}")

    print("\n== so the second, individually affordable, order is refused ==")
    try:
        desk2.submit("ann", "ACME", Side.BUY, OrderType.LIMIT, 100, limit_price=Money(50_10))
        raise AssertionError("two 5,000 orders on 10,000 of cash must not both fit")
    except InsufficientBuyingPower as exc:
        print(f"  {exc}")
    assert desk2.engine.book("ACME").depth(Side.BUY) == [(Money(50_00), 100)], "book untouched"

    print("\n== a partial fill converts part of the reservation and keeps the rest ==")
    desk2.submit("mm", "ACME", Side.SELL, OrderType.LIMIT, 40, limit_price=Money(49_00))
    assert ann.owned("ACME") == 40, "the resting bid was hit for 40 at its own price"
    assert ann.total_cash == Money(10_000_00) - Money(50_00) * 40 == Money(8_000_00)
    held = ann.reservation(resting.order.id)
    assert held is not None and held.cash == Money(5_000_00) - Money(50_00) * 40
    assert held.cash == Money(3_000_00), "exactly the 60 shares still working, at 50.00"
    assert ann.buying_power == Money(8_000_00) - Money(3_000_00) == Money(5_000_00)
    print(f"  filled 40 @ 50.00; still reserved {held.cash}, buying power {ann.buying_power}")

    print("\n== cancelling the residual releases it exactly ==")
    desk2.cancel("ann", "ACME", resting.order.id)
    assert ann.reservation(resting.order.id) is None
    assert ann.buying_power == Money(8_000_00) == ann.total_cash
    assert ann.withdrawable == Money(8_000_00), "the opening deposit was already settled"
    print(f"  buying power back to {ann.buying_power}")

    print("\n== price improvement is released with the fill, not held to the limit ==")
    desk2.submit("mm", "ACME", Side.SELL, OrderType.LIMIT, 60, limit_price=Money(55_00))
    improved = desk2.submit("ann", "ACME", Side.BUY, OrderType.LIMIT, 100, limit_price=Money(58_00))
    assert improved.filled == 60 and improved.trades[0].price == Money(55_00)
    assert ann.total_cash == Money(8_000_00) - Money(55_00) * 60 == Money(4_700_00)
    assert improved.reserved_cash == Money(5_800_00) - Money(58_00) * 60 == Money(2_320_00)
    assert improved.reserved_cash == Money(58_00) * 40, "exactly the 40 shares still working"
    assert ann.buying_power == Money(4_700_00) - Money(2_320_00) == Money(2_380_00)
    naive = Money(5_800_00) - Money(55_00) * 60  # release the cost, not the commitment
    assert naive == Money(2_500_00) and naive > improved.reserved_cash
    print(f"  reserved {improved.reserved_cash} (a cost-based release would strand {naive})")
    print(f"  buying power {ann.buying_power}: the 180.00 improvement is spendable at once")

    print("\n== shares are reserved the same way ==")
    assert ann.owned("ACME") == 100
    open_sell = desk2.submit(
        "ann", "ACME", Side.SELL, OrderType.LIMIT, 100, limit_price=Money(70_00)
    )
    assert open_sell.reserved_shares == 100
    assert ann.owned("ACME") == 100 and ann.deliverable("ACME") == 0
    try:
        desk2.submit("ann", "ACME", Side.SELL, OrderType.LIMIT, 100, limit_price=Money(71_00))
        raise AssertionError("the same 100 shares must not be sold twice")
    except InsufficientDeliverableShares as exc:
        print(f"  {exc}")

    # ------------------------------------------------------------------
    print("\n== reconciliation: the layer is only safe if going round it is detectable ==")
    desk2.reconcile()
    print("  clean")
    desk2.cancel("ann", "ACME", improved.order.id)  # clear ann's bid so she cannot self-trade
    desk2.submit("mm", "ACME", Side.BUY, OrderType.LIMIT, 10, limit_price=Money(45_00))
    ledger_cash_before = ann.total_cash
    desk2.engine.submit("ann", "ACME", Side.SELL, OrderType.MARKET, 10)  # straight to the engine
    assert ann.total_cash == ledger_cash_before, "the ledger never saw it"
    assert desk2.engine.portfolio("ann").cash == ledger_cash_before + Money(45_00) * 10
    try:
        desk2.reconcile()
        raise AssertionError("a back-door submit must be caught")
    except ReconciliationError as exc:
        print(f"  caught: {exc}")
        assert "ann" in str(exc) and "4700.00" in str(exc) and "5150.00" in str(exc)

    print("\n== cash is conserved across each desk, in the ledgers' own arithmetic ==")
    for label, brokerage, withdrawn in (("desk1", desk, Money(2_000_00)), ("desk2", desk2, ZERO)):
        total = ZERO
        for led in brokerage.ledgers.values():
            total = total + led.total_cash
        assert total + withdrawn == Money(1_010_000_00), f"{label}: {total} + {withdrawn}"
        print(f"  {label}: ledger cash {total} + withdrawn {withdrawn} == 1010000.00")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
