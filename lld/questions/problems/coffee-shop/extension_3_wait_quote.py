"""Extension 3 (Staff) — "About four minutes": quoting a wait the queue is allowed to break.

The till wants to tell the customer when their drink will be ready. The code for that is three
lines — the README's own follow-up 3 gives it away: sum `prep_seconds` over the tickets ahead and
divide by the number of baristas. The work is deciding what the number *means* once it is said out
loud to a human being.

**The tension.** `shop.place` documents, in the client contract, that it **does not guarantee
ordering**: "tickets are served by the queue policy, so a mobile order placed second may be made
first". A wait quote is a claim about a queue that is explicitly allowed to reorder itself after the
claim is made. The two cannot both be unconditional. Three ways out:

1. Freeze the queue behind a quoted order — the quote becomes a guarantee, and `QueuePolicy`, the
   whole point of the design, becomes decoration. Rejected.
2. Quote anyway and treat the number as marketing. Rejected: under `MobileFirstPolicy` the error is
   not just non-zero, it is *unbounded* — the same starvation the README already names, now with a
   number attached to it that the customer will hold you to.
3. Quote a *prediction with a stated error bound*, and make the estimator refuse to issue one when
   the policy in force cannot support the bound.

This file takes (3). The bound is one drink: at the instant your last drink starts, every barista
has been busy since you ordered, and at most m-1 of them can be finishing something that jumped in
front of you — so `actual <= quote + longest_drink`. That bound holds only if the queue is
**arrival-monotone**: work queued after your quote cannot start before work queued before it.
`FifoPolicy` is. `MobileFirstPolicy` and `ShortestDrinkFirstPolicy` are not, and the demo shows the
bound failing under mobile-first by more than a drink's worth — which is the argument for refusing
to quote rather than for a bigger safety margin.

The new contract sentence: *the quote is a prediction, not a promise; it is accurate to within one
drink's preparation, and when it is not, the miss is worth 0.50 off* — a bounded, priced apology
rather than an unbounded lie. `WaitQuoter.quote` raises `UnquotableQueueError` under a policy whose
bound it cannot stand behind, and the till falls back to "we'll call your name".

Client contract delta: one addition, `quote(order) -> Quote`, whose guarantee is explicitly
probabilistic-in-the-worst-case rather than exact, and which **raises rather than answers** for
non-arrival-monotone policies. Nothing else moves: money stays exact, the state machine still runs
(the simulator drives the real `begin_preparation` / `complete_one`), and `QueuePolicy` keeps its
freedom to reorder.

    python3 problems/coffee-shop/extension_3_wait_quote.py
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from decimal import Decimal

from solution import (
    Beverage,
    Channel,
    FifoPolicy,
    Menu,
    MilkKind,
    MobileFirstPolicy,
    Money,
    Order,
    OrderState,
    QueuePolicy,
    ShopError,
    ShortestDrinkFirstPolicy,
    Size,
    Ticket,
    ZERO,
    sum_money,
)

LATE_CREDIT = Money(50)  # what a broken quote costs the shop, in exact minor units


class UnquotableQueueError(ShopError):
    """The policy in force can reorder around a quote, so no bound can be stood behind."""


def is_arrival_monotone(policy: QueuePolicy) -> bool:
    """Can work queued *after* a quote start before work queued before it?

    A property of the policy's key, not of any one ticket: FIFO keys on the sequence number alone,
    so a later ticket always sorts later. Mobile-first and shortest-first both key on something a
    future arrival can beat, which is exactly what makes a quote issued now unfalsifiable later.
    """
    return isinstance(policy, FifoPolicy)


@dataclass(frozen=True, slots=True)
class Quote:
    """What the customer is told, and what the shop is standing behind."""

    order_id: str
    issued_at: int
    seconds: int
    bound_seconds: int

    @property
    def earliest(self) -> int:
        """The optimistic end: the backlog packing perfectly across every barista."""
        return self.issued_at + self.seconds

    @property
    def promised_by(self) -> int:
        """The number said out loud. The top of the window, because that is the half a customer
        holds you to — quoting the optimistic end and hoping is how a prediction becomes a lie."""
        return self.earliest + self.bound_seconds

    @property
    def honoured_until(self) -> int:
        """The last instant the shop still calls this quote kept. Past it, a credit is owed."""
        return self.promised_by

    def __str__(self) -> str:
        low, high = self.seconds, self.seconds + self.bound_seconds
        return f"{low // 60}m{low % 60:02d}s to {high // 60}m{high % 60:02d}s"


class WaitQuoter:
    """Turns the live backlog into a number to say to a person.

    Integer seconds throughout, rounded *up*: an estimate that is wrong long is a customer waiting
    with a coffee in front of them, and an estimate that is wrong short is a customer standing at
    the bar. The asymmetry is the reason for `ceil` and it is a business decision, not a numeric one.
    """

    def __init__(self, policy: QueuePolicy, baristas: int, longest_drink_seconds: int) -> None:
        if baristas <= 0:
            raise ShopError("cannot quote a wait with no baristas")
        self._policy = policy
        self._baristas = baristas
        self._bound = longest_drink_seconds

    def quote(self, order: Order, backlog_seconds: int, at: int, force: bool = False) -> Quote:
        if not is_arrival_monotone(self._policy) and not force:
            raise UnquotableQueueError(
                f"{self._policy.name} lets later tickets jump the queue; no bound can be quoted"
            )
        own = sum(item.beverage.prep_seconds() * item.quantity for item in order.items)
        longest_own = max(item.beverage.prep_seconds() for item in order.items)
        shared = -(-(backlog_seconds + own) // self._baristas)  # ceil, integers only
        return Quote(order.id, at, max(longest_own, shared), self._bound)


# A deterministic bar: model time is data, exactly as the core file treats prep_seconds.
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Arrival:
    at: int
    order: Order


class SimulatedBar:
    """List-scheduling over the real `WorkQueue` ordering rules, single-threaded and exact.

    The real bar is threads; a promise has to be checked against *when things actually happened*,
    and threads cannot tell you that reproducibly. So the same policy keys drive a discrete-event
    schedule instead: m baristas, tickets picked by `policy.key`, model seconds accumulated rather
    than slept — the identical trade the core file makes, pushed one step further.
    """

    def __init__(self, policy: QueuePolicy, baristas: int, quoter: WaitQuoter) -> None:
        self._policy = policy
        self._m = baristas
        self._quoter = quoter
        self._sequence = itertools.count(1)
        self._arrivals: list[Arrival] = []
        self.quotes: dict[str, Quote] = {}
        self.completed_at: dict[str, int] = {}

    def expect(self, order: Order, at: int) -> None:
        self._arrivals.append(Arrival(at, order))

    def run(self, force_quotes: bool = False) -> dict[str, int]:
        arrivals = sorted(self._arrivals, key=lambda a: a.at)
        pending: list[tuple[tuple[int, ...], int, Ticket]] = []
        in_flight: list[tuple[int, Ticket]] = []
        idle = self._m
        now = 0

        while arrivals or pending or in_flight:
            for finish, ticket in [x for x in in_flight if x[0] <= now]:
                in_flight.remove((finish, ticket))
                idle += 1
                ticket.order.complete_one(now)
                self.completed_at[ticket.order.id] = now

            while arrivals and arrivals[0].at <= now:
                arrival = arrivals.pop(0)
                backlog = self._backlog(pending, in_flight, now)
                try:
                    quote = self._quoter.quote(arrival.order, backlog, now, force=force_quotes)
                    self.quotes[arrival.order.id] = quote
                except UnquotableQueueError:
                    pass  # the till says "we'll call your name" and promises nothing
                arrival.order.place(now)
                for item in arrival.order.items:
                    for _ in range(item.quantity):
                        ticket = Ticket(next(self._sequence), arrival.order, item.beverage)
                        pending.append((self._policy.key(ticket), ticket.sequence, ticket))

            while idle and pending:
                pending.sort()
                _key, _seq, ticket = pending.pop(0)
                ticket.order.begin_preparation(now)
                in_flight.append((now + ticket.beverage.prep_seconds(), ticket))
                idle -= 1

            upcoming = [a.at for a in arrivals] + [finish for finish, _t in in_flight]
            if not upcoming:
                break
            now = min(upcoming)

        return dict(self.completed_at)

    @staticmethod
    def _backlog(
        pending: list[tuple[tuple[int, ...], int, Ticket]],
        in_flight: list[tuple[int, Ticket]],
        now: int,
    ) -> int:
        """Work the bar still owes everyone already in the system. The queue knows both halves."""
        waiting = sum(t.beverage.prep_seconds() for _k, _s, t in pending)
        return waiting + sum(max(0, finish - now) for finish, _t in in_flight)


def build_order(menu: Menu, order_id: str, customer: str, channel: Channel, drinks: int) -> Order:
    order = Order(order_id, customer, channel)
    order.add(menu.order("Latte", Size.GRANDE).with_milk(MilkKind.OAT).build(), quantity=drinks)
    if drinks > 1:
        order.add(menu.order("Drip Coffee", Size.TALL).build())
    return order


def longest_drink(menu: Menu) -> int:
    """The bound is a property of the menu: the longest single drink the shop makes."""
    worst: Beverage = menu.order("Latte", Size.VENTI).with_milk(MilkKind.OAT).with_shots(2).build()
    return worst.prep_seconds()


def report(bar: SimulatedBar, orders: list[Order]) -> tuple[int, Money, int]:
    """Return (worst overshoot past the bound, credits owed, orders quoted)."""
    worst = 0
    credits: list[Money] = []
    for order in orders:
        quote = bar.quotes.get(order.id)
        if quote is None:
            continue
        actual = bar.completed_at[order.id]
        overshoot = actual - quote.honoured_until
        worst = max(worst, overshoot)
        if overshoot > 0:
            credits.append(LATE_CREDIT)
    return worst, sum_money(credits), len(bar.quotes)


def main() -> None:
    menu = Menu.standard()
    bound = longest_drink(menu)
    baristas = 3
    print(f"bound = longest drink on the menu = {bound}s; {baristas} baristas")

    # --- 1. FIFO: the quote is a prediction, and the prediction holds within one drink ---------
    policy = FifoPolicy()
    assert is_arrival_monotone(policy)
    bar = SimulatedBar(policy, baristas, WaitQuoter(policy, baristas, bound))
    fifo_orders = [
        build_order(menu, f"ORD-{i:02d}", f"cust-{i:02d}",
                    Channel.MOBILE if i % 3 == 0 else Channel.IN_STORE, 1 + i % 3)
        for i in range(12)
    ]
    for i, order in enumerate(fifo_orders):
        bar.expect(order, at=i * 30)
    bar.run()

    assert all(o.state is OrderState.READY for o in fifo_orders), [str(o) for o in fifo_orders]
    worst, credits, quoted = report(bar, fifo_orders)
    first = fifo_orders[0]
    print(f"\n{first.id}: quoted {bar.quotes[first.id]}, actually ready at "
          f"{bar.completed_at[first.id]}s")
    print(f"12 orders quoted, worst miss past the +/-{bound}s bound: {worst}s, credits {credits}")
    assert quoted == 12
    assert worst <= 0, f"FIFO must keep every quote inside the bound, missed by {worst}s"
    assert credits == ZERO, credits

    # The window is real in both directions. Its low end is a true floor — the backlog cannot pack
    # better than perfectly — and its high end is beaten most of the time, which is what stops the
    # bound being padding. A quote nobody ever beats is a quote nobody believes.
    floor_errors = [bar.completed_at[o.id] - bar.quotes[o.id].earliest for o in fifo_orders]
    early = [o.id for o in fifo_orders if bar.completed_at[o.id] < bar.quotes[o.id].promised_by]
    assert min(floor_errors) >= 0, "the low end of the window must be a genuine floor"
    assert max(floor_errors) > 0, "if nothing ever queues the scenario is not loading the bar"
    assert max(floor_errors) <= bound, max(floor_errors)
    assert len(early) >= len(fifo_orders) // 2, early
    print(f"inside the window by {min(floor_errors)}s .. {max(floor_errors)}s past its floor; "
          f"{len(early)}/{len(fifo_orders)} orders beat the number they were told")

    # --- 2. Mobile-first: the estimator refuses, because the bound is not its to give ----------
    jumper = MobileFirstPolicy()
    assert not is_arrival_monotone(jumper) and not is_arrival_monotone(ShortestDrinkFirstPolicy())
    refusing = WaitQuoter(jumper, baristas, bound)
    walkin = build_order(menu, "ORD-90", "Sam", Channel.IN_STORE, 2)
    try:
        refusing.quote(walkin, backlog_seconds=600, at=0)
        raise AssertionError("a jumpable queue must not be quoted")
    except UnquotableQueueError as exc:
        print(f"\nrefused: {exc}")
    print('till fallback: "we\'ll call your name" — no number, no credit, no lie')

    # --- 3. And this is what quoting anyway would have cost --------------------------------
    # Same shop, same arrivals, quotes forced. In-store customers are quoted first, then a wave of
    # mobile pre-orders lands behind them and is served in front of them.
    forced = SimulatedBar(jumper, baristas, WaitQuoter(jumper, baristas, bound))
    unlucky = [build_order(menu, f"WALK-{i:02d}", f"walk-{i:02d}", Channel.IN_STORE, 3)
               for i in range(4)]
    wave = [build_order(menu, f"APP-{i:02d}", f"app-{i:02d}", Channel.MOBILE, 2)
            for i in range(8)]
    for i, order in enumerate(unlucky):
        forced.expect(order, at=i * 10)
    for i, order in enumerate(wave):
        forced.expect(order, at=60 + i * 5)
    forced.run(force_quotes=True)

    assert all(o.state is OrderState.READY for o in unlucky + wave)
    worst_forced, credits_forced, quoted_forced = report(forced, unlucky + wave)
    late = [o.id for o in unlucky + wave
            if forced.completed_at[o.id] > forced.quotes[o.id].honoured_until]
    print(f"\nforced under {jumper.name}: {quoted_forced} quotes, {len(late)} broken by more "
          f"than the bound (worst {worst_forced}s late), credits {credits_forced}")
    assert quoted_forced == 12
    assert worst_forced > bound, worst_forced
    assert len(late) >= 1 and credits_forced == LATE_CREDIT * len(late)
    assert credits_forced.is_positive
    assert all(cid.startswith("WALK-") for cid in late), late  # the walk-ins pay for the policy

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
