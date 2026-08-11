"""Extension 2 (Senior) — A lifetime ticket limit that survives concurrency and re-queueing.

The base limit is a commercial-sounding rule with two holes, and a bot finds both:

1. It counts *live holds only*. Buy four, confirm, re-join the queue, buy four more. The limit
   resets every time you pay, which is the opposite of what a ticket limit is for.
2. It is a check-then-act **outside** the section stripes:

       if self._holds.live_for(fan) + len(seat_ids) > self.TICKET_LIMIT:  # read
           raise TicketLimitError(...)
       ...                                                               # ...then write

   Eight parallel requests from one identity all read "0 held" and all pass. The seat map stays
   perfectly consistent — every seat has exactly one owner — and the fan still walks away with
   eight tickets. Correct locking on the wrong invariant.

This extension moves the limit into a `TicketQuota`: a per-fan counter whose check-and-increment is
one atomic operation, and whose entries are *lifetime* — a confirm keeps the seats counted forever,
while a release or an expiry gives them back. Because the limit is a contention control, it lives
next to the lock rather than in a pricing service.

Lock ordering: the quota lock is acquired and released *before* any section stripe, never while one
is held, so it cannot participate in a cycle. The cost is a window between reserving quota and
failing to get the seats, which is why every failure path releases the reservation.

Client contract delta: `hold` still raises `TicketLimitError`, but the count is now
"seats ever purchased + seats currently held" rather than "seats currently held", and the check is
authoritative under concurrency instead of advisory. Callers that legitimately need a bigger
allowance ask for a raised limit; they can no longer get one by paying and coming back.

    python3 problems/concert-ticket-booking/extension_2_lifetime_limit.py
"""
from __future__ import annotations

import threading
from typing import Sequence

from solution import (
    FifoAdmission,
    Hold,
    Order,
    SeatStatus,
    TicketExchange,
    TicketLimitError,
    build_venue,
)


class TicketQuota:
    """Per-identity seat counter with an atomic check-and-increment.

    `reserve` is the whole extension: the read and the write happen under one lock, so N parallel
    requests from one fan cannot all observe the same stale count. Everything else is bookkeeping.
    """

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._used: dict[str, int] = {}
        self._lock = threading.Lock()

    @property
    def limit(self) -> int:
        return self._limit

    def reserve(self, fan: str, count: int) -> bool:
        with self._lock:
            used = self._used.get(fan, 0)
            if used + count > self._limit:
                return False
            self._used[fan] = used + count
            return True

    def release(self, fan: str, count: int) -> None:
        with self._lock:
            self._used[fan] = max(0, self._used.get(fan, 0) - count)

    def used(self, fan: str) -> int:
        return self._used.get(fan, 0)


class QuotaEnforcingExchange(TicketExchange):
    """`TicketExchange` with the ticket limit relocated from `hold`'s preamble into `TicketQuota`.

    A subclass rather than a wrapper, deliberately: the reservation has to sit *inside* the same
    call that takes the seats, and it has to be undone on every path out of that call — including
    the sweep that `confirm` runs internally. A decorator around the facade could reserve before
    `hold` and release after a failure, but it could not see holds that die inside `confirm`'s
    implicit sweep, and it would leak quota for every abandoned checkout.
    """

    TICKET_LIMIT = 1 << 30  # the base's non-atomic check is superseded, not merely retuned

    def __init__(self, *args, ticket_limit: int = 4, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._quota = TicketQuota(ticket_limit)

    @property
    def quota(self) -> TicketQuota:
        return self._quota

    def hold(self, fan: str, seat_ids: Sequence[str]) -> Hold:
        count = len(seat_ids)
        if not self._quota.reserve(fan, count):
            raise TicketLimitError(
                f"{fan} has used {self._quota.used(fan)} of {self._quota.limit} tickets"
            )
        try:
            return super().hold(fan, seat_ids)
        except BaseException:
            self._quota.release(fan, count)  # seats not taken, so the allowance comes back
            raise

    def release(self, hold_id: str) -> Hold:
        hold = super().release(hold_id)
        self._quota.release(hold.fan, len(hold.seat_ids))
        return hold

    def sweep(self) -> list[Hold]:
        dead = super().sweep()
        for hold in dead:
            self._quota.release(hold.fan, len(hold.seat_ids))
        return dead

    def confirm(self, hold_id: str) -> Order:
        # No quota movement: a confirmed seat stays counted for the life of the on-sale. That one
        # missing line is the difference between a limit and a speed bump.
        return super().confirm(hold_id)


def _race_one_round(limit: int, threads: int, clock) -> tuple[int, int]:
    """One bot, `threads` simultaneous single-seat requests. Returns (granted, seats held)."""
    exchange = QuotaEnforcingExchange(
        build_venue(), clock=clock, room_capacity=1, admission=FifoAdmission(), ticket_limit=limit
    )
    exchange.join_queue("bot")
    exchange.admit_next()

    seats = exchange.free_seats("FLOOR")[:threads]
    barrier = threading.Barrier(threads)
    granted: list[str] = []
    granted_lock = threading.Lock()

    def grab(seat_id: str) -> None:
        barrier.wait()
        try:
            exchange.hold("bot", [seat_id])
        except TicketLimitError:
            return
        with granted_lock:
            granted.append(seat_id)

    workers = [threading.Thread(target=grab, args=(s,)) for s in seats]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()

    held = sum(1 for s in exchange._seats.values() if s.status is SeatStatus.HELD)
    return len(granted), held


def main() -> None:
    now = [1_000.0]
    clock = lambda: now[0]  # noqa: E731 - injected clock, deterministic demo

    exchange = QuotaEnforcingExchange(
        build_venue(), clock=clock, room_capacity=4, session_ttl=10_000.0, ticket_limit=4
    )
    for fan in ("ana", "bo", "cy", "di"):
        exchange.join_queue(fan)
    exchange.admit_next()

    # 1. The limit now spans orders, not just live holds.
    first = exchange.hold("ana", ["FLOOR-A1", "FLOOR-A2"])
    order = exchange.confirm(first.hold_id)
    assert order.seat_ids == ("FLOOR-A1", "FLOOR-A2")
    assert exchange.quota.used("ana") == 2, exchange.quota.used("ana")
    print(f"ana bought {list(order.seat_ids)}; quota used 2/4")

    exchange.join_queue("ana")  # confirm gave up her room slot, so she re-queues
    exchange.admit_next()
    second = exchange.hold("ana", ["FLOOR-B1", "FLOOR-B2"])
    assert exchange.quota.used("ana") == 4
    try:
        exchange.hold("ana", ["STAND-C1"])
    except TicketLimitError as exc:
        print(f"re-queueing does not reset the limit: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a lifetime limit must survive a confirmed order")

    # 2. Abandoned seats return the allowance; sold seats never do.
    exchange.release(second.hold_id)
    assert exchange.quota.used("ana") == 2, "a voluntary release refunds quota"
    third = exchange.hold("ana", ["FLOOR-B1", "FLOOR-B2"])
    now[0] += 601.0
    dead = exchange.sweep()
    assert [h.hold_id for h in dead] == [third.hold_id]
    assert exchange.quota.used("ana") == 2, "an expired hold refunds quota too"
    print("release and expiry both refund; the two confirmed seats stay spent")

    # 3. A failed hold must not consume the allowance it optimistically reserved.
    exchange.join_queue("bo")
    exchange.admit_next()
    exchange.hold("bo", ["STAND-C1"])
    before = exchange.quota.used("cy")
    exchange.join_queue("cy")
    exchange.admit_next()
    try:
        exchange.hold("cy", ["STAND-C1", "STAND-C2"])
    except Exception as exc:
        print(f"cy loses the seat: {type(exc).__name__}")
    assert exchange.quota.used("cy") == before, "a rejected hold leaks no quota"

    # 4. The race the base class loses: one identity, eight simultaneous single-seat requests.
    for round_no in range(20):
        granted, held = _race_one_round(limit=4, threads=8, clock=clock)
        assert granted == 4, f"round {round_no}: {granted} holds granted against a limit of 4"
        assert held == 4, f"round {round_no}: {held} seats held against a limit of 4"
    print("20 rounds x 8 concurrent requests from one identity: exactly 4 granted every time")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
