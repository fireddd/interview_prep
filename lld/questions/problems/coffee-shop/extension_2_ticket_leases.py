"""Extension 2 (Senior) — Ticket leases: dropped drinks and dead baristas.

The README's own failure list says it: "a barista thread that dies mid-drink loses that ticket
permanently — the order sits in IN_PROGRESS forever, and a real system needs a lease with a timeout
so an unfinished ticket returns to the queue". This adds that lease, and the remake from follow-up 5
falls out of the same machinery: a dropped drink is a lease the barista voluntarily gives up.

The hard part is not the timeout, it is what the timeout creates. Once a ticket can be handed to a
second barista, the first one is not dead — it is *slow*, and it will eventually come back and say
"done". If that completion is accepted, `Order.complete_one` runs twice for one drink, the
outstanding counter goes to -1 and the order either never reaches READY or reaches it twice and
`transition_to` raises on a worker thread. The lock inside `complete_one` does not help: both calls
are legitimate-looking, sequential, and correct in isolation. This is at-most-once delivery, and the
fix is the standard one — a fencing token. Every ticket carries an epoch; reclaiming or dropping it
bumps the epoch; `complete` is a compare-and-set on (sequence, epoch) under the broker's lock, and
the loser is told no. `Order.complete_one` is then reached exactly once per drink and every
invariant in the core file survives untouched.

Note what a remake does *not* need: the outstanding counter is never incremented. A dropped drink
was never completed, so the counter was never decremented, so the counter stays authoritative and
`Order` needs no new method. The shop eats the wasted milk; the customer's total does not move.

Composition: the broker sits between the existing `WorkQueue` and the baristas, so the till side
(`shop.place`) is completely unchanged. `Barista` is *subclassed*, not edited, because its `_make`
completes a ticket without carrying a fencing token — an override, and the reason is worth saying
out loud.

Client contract delta: `complete_one` is now reached at most once per ticket regardless of how many
baristas hold it, and a ticket may be worked twice (bounded waste, like the cancelled-ticket case
the core already accepts). New guarantee: an order whose barista dies still reaches READY, after at
most one lease period. Everything a till caller sees is unchanged.

    python3 problems/coffee-shop/extension_2_ticket_leases.py
"""
from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass
from decimal import Decimal

from solution import (
    Barista,
    Channel,
    CoffeeShop,
    Menu,
    MilkKind,
    Money,
    OrderState,
    Size,
    Ticket,
    WorkQueue,
    sum_money,
)


class ModelClock:
    """Injected clock: model seconds, moved by hand. No wall-clock anywhere in the assertions."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now
        self._lock = threading.Lock()

    def __call__(self) -> float:
        with self._lock:
            return self._now

    def advance(self, seconds: float) -> float:
        with self._lock:
            self._now += seconds
            return self._now


@dataclass(frozen=True, slots=True)
class Leased:
    """A ticket plus the fencing token that authorises finishing it."""

    ticket: Ticket
    epoch: int

    @property
    def sequence(self) -> int:
        return self.ticket.sequence


@dataclass
class _Lease:
    ticket: Ticket
    epoch: int
    holder: str
    expires_at: float


class LeaseBroker:
    """Hands tickets out on a lease and decides whose completion counts.

    Ticket identity is `ticket.sequence`, not the ticket object: a `Ticket` holds a `Beverage`
    whose `Recipe` carries dict fields, so it is not hashable — and the sequence number is already
    the total order the queue relies on.
    """

    def __init__(self, queue: WorkQueue, clock, lease_seconds: float) -> None:
        self._queue = queue
        self._clock = clock
        self._lease_seconds = lease_seconds
        self._lock = threading.Lock()
        self._epoch: dict[int, int] = {}
        self._leases: dict[int, _Lease] = {}
        self._done: set[int] = set()
        self.stale_rejections = 0
        self.reclaimed = 0
        self.remakes = 0
        self.duplicates_skipped = 0

    def take(self, holder: str) -> Leased | None:
        """Block for the next ticket and lease it. None once the queue is closed and drained."""
        while True:
            ticket = self._queue.take()
            if ticket is None:
                return None
            with self._lock:
                if ticket.sequence in self._done:
                    # Defensive: a requeued copy of a drink someone else already finished.
                    self.duplicates_skipped += 1
                    continue
                epoch = self._epoch.setdefault(ticket.sequence, 0)
                self._leases[ticket.sequence] = _Lease(
                    ticket, epoch, holder, self._clock() + self._lease_seconds
                )
                return Leased(ticket, epoch)

    def _valid(self, leased: Leased) -> bool:
        return (
            leased.sequence not in self._done
            and self._epoch.get(leased.sequence, 0) == leased.epoch
        )

    def complete(self, leased: Leased, at: float) -> bool:
        """Compare-and-set on (sequence, epoch). Exactly one holder of a ticket may win.

        `Order.complete_one` is called outside this lock deliberately: the CAS has already picked
        the single winner, and nesting the order's lock inside the broker's would give two lock
        orders in a system that currently has one.
        """
        with self._lock:
            if not self._valid(leased):
                self.stale_rejections += 1
                return False
            self._done.add(leased.sequence)
            self._leases.pop(leased.sequence, None)
            self._epoch[leased.sequence] = leased.epoch + 1
        leased.ticket.order.complete_one(at)
        return True

    def discard(self, leased: Leased) -> bool:
        """The order was cancelled: retire the ticket without touching the counter."""
        with self._lock:
            if not self._valid(leased):
                self.stale_rejections += 1
                return False
            self._done.add(leased.sequence)
            self._leases.pop(leased.sequence, None)
            self._epoch[leased.sequence] = leased.epoch + 1
            return True

    def drop(self, leased: Leased) -> bool:
        """Barista spilled it. Requeue for a remake; the old lease is dead from here on."""
        with self._lock:
            if not self._valid(leased):
                self.stale_rejections += 1
                return False
            self._epoch[leased.sequence] = leased.epoch + 1
            self._leases.pop(leased.sequence, None)
            self.remakes += 1
        self._queue.put(leased.ticket)
        return True

    def reclaim_expired(self, now: float) -> list[Ticket]:
        """Return every lease older than the timeout to the queue, invalidating its holder."""
        with self._lock:
            expired = [lease for lease in self._leases.values() if lease.expires_at <= now]
            for lease in expired:
                self._epoch[lease.ticket.sequence] = lease.epoch + 1
                self._leases.pop(lease.ticket.sequence, None)
                self.reclaimed += 1
        for lease in expired:
            self._queue.put(lease.ticket)
        return [lease.ticket for lease in expired]

    @property
    def outstanding_leases(self) -> int:
        with self._lock:
            return len(self._leases)


class LeasedBarista(Barista):
    """`Barista`, but completing through the broker so the fencing token travels with the work.

    Subclassed rather than reused as-is: the core `_make` calls `order.complete_one` directly and
    has nowhere to carry an epoch. Everything else — the thread, the stats, the cancelled-order
    check — is inherited.
    """

    def __init__(self, name: str, broker: LeaseBroker, clock, gate: threading.Event | None = None,
                 stalled: threading.Event | None = None) -> None:
        super().__init__(name, broker._queue, clock, pace=0.0)
        self._broker = broker
        self._gate = gate  # demo-only: lets the test hold a barista mid-drink, deterministically
        self._stalled = stalled
        self.rejected = 0

    def run(self) -> None:
        while True:
            leased = self._broker.take(self.name)
            if leased is None:
                return
            self._work(leased)

    def _work(self, leased: Leased) -> None:
        order = leased.ticket.order
        if order.state is OrderState.CANCELLED:
            self._broker.discard(leased)
            self.stats.discarded += 1
            return
        order.begin_preparation(self._clock())
        if self._gate is not None:
            if self._stalled is not None:
                self._stalled.set()
            self._gate.wait(5.0)  # the "dead" barista, held here while its lease expires
            self._gate = None
        if self._broker.complete(leased, self._clock()):
            self.stats.made += 1
            self.stats.seconds_worked += leased.ticket.beverage.prep_seconds()
        else:
            self.rejected += 1


def main() -> None:
    menu = Menu.standard()
    clock = ModelClock()
    rate = Decimal("0.0875")

    # --- phase 1: a dropped drink and a zombie completion, single-threaded ------------------
    shop = CoffeeShop(menu, tax_rate=rate, baristas=0, clock=clock)
    broker = LeaseBroker(shop.queue, clock, lease_seconds=45.0)

    latte = menu.order("Latte", Size.GRANDE).with_milk(MilkKind.OAT).build()
    drip = menu.order("Drip Coffee", Size.VENTI).build()
    order = shop.new_order("Priya", Channel.IN_STORE)
    order.add(latte, quantity=2).add(drip)
    before = order.total(rate)
    assert order.drink_count == 3
    assert order.subtotal == Money(5_25) * 2 + Money(3_05) == Money(13_55), order.subtotal
    assert before == Money(13_55) + Money(1_19) == Money(14_74), before

    shop.place(order)
    assert len(shop.queue) == 3

    # Barista picks up drink 1 and drops it on the floor.
    first = broker.take("clumsy")
    assert first is not None and first.epoch == 0
    order.begin_preparation(clock())  # what LeasedBarista._work does; phase 1 drives it by hand
    wasted = [first.ticket.beverage.cost()]
    assert broker.drop(first) is True
    assert len(shop.queue) == 3, "the remake goes straight back on the queue"
    print(f"dropped {first.ticket.beverage.description()} -> requeued for a remake")

    # The remake is a fresh lease with a bumped epoch, and it is the same drink, not a new charge.
    again = broker.take("steady")
    assert again is not None and again.sequence == first.sequence and again.epoch == 1
    assert broker.complete(again, clock()) is True
    assert order.state is OrderState.IN_PROGRESS

    # The clumsy barista comes back and claims the drink it dropped. Refused.
    assert broker.complete(first, clock()) is False
    assert broker.stale_rejections == 1

    # Drink 2: the barista holding it dies. The lease expires and the ticket returns.
    zombie = broker.take("doomed")
    assert zombie is not None
    clock.advance(60.0)
    returned = broker.reclaim_expired(clock())
    assert [t.sequence for t in returned] == [zombie.sequence], returned
    assert broker.reclaimed == 1 and broker.outstanding_leases == 0
    print(f"lease on ticket {zombie.sequence} expired after 45s -> back on the queue")

    rescued = broker.take("steady")
    assert rescued is not None and rescued.epoch == zombie.epoch + 1
    assert broker.complete(rescued, clock()) is True

    last = broker.take("steady")
    assert last is not None
    assert broker.complete(last, clock()) is True
    assert order.state is OrderState.READY, order.state

    # The zombie wakes up. Its completion would be the fourth for a three-drink order.
    assert broker.complete(zombie, clock()) is False
    assert broker.stale_rejections == 2
    assert order.state is OrderState.READY
    ready_events = [state for state, _at in order.history if state is OrderState.READY]
    assert len(ready_events) == 1, order.history
    print(f"two stale completions rejected; {order.id} reached READY exactly once")

    # Money: the remake is free to the customer and costs the shop exactly one grande oat latte.
    assert order.total(rate) == before == Money(14_74)
    assert sum_money(wasted) == Money(5_25), sum_money(wasted)
    print(f"customer total unchanged at {before}; wasted product {sum_money(wasted)}")

    # --- phase 2: the same race with real threads ------------------------------------------
    clock2 = ModelClock()
    shop2 = CoffeeShop(menu, tax_rate=rate, baristas=0, clock=clock2)
    broker2 = LeaseBroker(shop2.queue, clock2, lease_seconds=45.0)
    big = shop2.new_order("Ada", Channel.MOBILE)
    big.add(menu.order("Latte", Size.VENTI).with_shots(2).build(), quantity=4)
    shop2.place(big)
    assert big.drink_count == 4

    gate, stalled = threading.Event(), threading.Event()
    slow = LeasedBarista("slow", broker2, clock2, gate=gate, stalled=stalled)
    fast = LeasedBarista("fast", broker2, clock2)

    slow.start()
    assert stalled.wait(5.0), "the slow barista never picked up a ticket"
    assert broker2.outstanding_leases == 1

    clock2.advance(60.0)
    assert len(broker2.reclaim_expired(clock2())) == 1
    fast.start()
    shop2.queue.close()
    fast.join(timeout=5.0)
    assert not fast.is_alive()
    assert big.state is OrderState.READY, big.state
    assert fast.stats.made == 4, fast.stats.made

    gate.set()
    slow.join(timeout=5.0)
    assert not slow.is_alive()
    assert slow.stats.made == 0 and slow.rejected == 1, (slow.stats.made, slow.rejected)
    assert broker2.stale_rejections == 1
    assert big.state is OrderState.READY
    assert len([s for s, _ in big.history if s is OrderState.READY]) == 1, big.history
    print(f"threads: fast made {fast.stats.made}/4 including the reclaimed drink, "
          f"slow's stale completion refused, {big.id} READY once")

    # The counter never went negative: exactly drink_count completions were accepted.
    accepted = fast.stats.made + slow.stats.made
    assert accepted == big.drink_count == 4, (accepted, big.drink_count)

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
