"""Extension 2 (Senior) — Priority lanes with a reserved headroom.

A nightly report generator and a liveness probe are asking the same pool for connections. The
report is happy to wait; the probe has a 200 ms budget and a failure marks the instance unhealthy
and takes it out of the load balancer. With one flat semaphore the batch job wins by volume, and
you get paged because a healthy host declared itself dead.

The fix is a second, smaller gate in front of the pool: low-priority callers must first take a
*lane* permit, and there are only `max_size - reserved` of those. High-priority callers go
straight at the pool. The reserve is therefore not a queue-jumping trick — it is capacity that
low-priority traffic is structurally unable to consume, so the probe never has to out-wait
anybody.

The hard part is not the second semaphore, it is that the lane permit now has exactly the same
release-on-every-path obligation the pool permit has, and one more failure mode: the underlying
borrow can time out or the factory can throw *after* the lane permit was taken. Miss that and the
low-priority lane bleeds capacity until batch work stops running entirely — the pool's own
defining bug, reproduced one layer up.

Client contract delta: `borrow` gains a `priority`. `PoolExhaustedError` now has a second cause —
"the low-priority lane is full" — which a caller can hit while connections are demonstrably idle.
That is the point, and it is documented rather than surprising. Everything a caller previously
relied on (exclusive ownership, timeout, release obligation) is unchanged.

    python3 problems/connection-pool/extension_2_priority_reserve.py
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from enum import Enum
from typing import Iterator

from solution import (
    Connection,
    ConnectionCreationError,
    ConnectionPool,
    FakeClock,
    FakeConnectionFactory,
    FlakyConnectionFactory,
    NotBorrowedError,
    PoolExhaustedError,
)


class Priority(Enum):
    HIGH = "high"  # health checks, user-facing reads, anything with a deadline
    LOW = "low"  # batch, reporting, backfills


class TieredPool:
    """Admission control in front of a `ConnectionPool`. Composition, not a subclass.

    Wrapping rather than subclassing is deliberate: the size invariant stays entirely inside the
    pool, and this class can only ever make callers *less* likely to get a connection. A wrapper
    that could hand out more connections than `max_size` would be a rewrite pretending to be an
    extension.
    """

    def __init__(self, pool: ConnectionPool, *, reserved: int) -> None:
        max_size = pool._max_size  # the pool publishes no accessor; a real one should
        if not 0 < reserved < max_size:
            raise ValueError(f"reserved must be in 1..{max_size - 1}, got {reserved}")
        self._pool = pool
        self.reserved = reserved
        self.lane_size = max_size - reserved
        self._lane = threading.Semaphore(self.lane_size)
        self._lock = threading.Lock()
        self._lane_holders: set[int] = set()  # id(connection) for borrows holding a lane permit
        self.lane_timeouts = 0
        self.peak_low_in_use = 0  # watermark: the invariant this whole class exists to hold

    # -- borrow / release ---------------------------------------------------------------
    def borrow(
        self,
        timeout: float = 5.0,
        *,
        priority: Priority = Priority.HIGH,
        borrower: str | None = None,
    ) -> Connection:
        if priority is Priority.HIGH:
            return self._pool.borrow(timeout, borrower=borrower)

        deadline = time.monotonic() + timeout
        if not self._lane.acquire(timeout=timeout):
            with self._lock:
                self.lane_timeouts += 1
            raise PoolExhaustedError(
                f"low-priority lane full ({self.lane_size} of "
                f"{self.lane_size + self.reserved} permits); {self.reserved} reserved for HIGH"
            )
        try:
            # Whatever is left of the caller's budget, not a fresh one: a LOW caller asking for
            # 50 ms must not be able to wait 100 ms by queueing twice.
            remaining = max(0.0, deadline - time.monotonic())
            connection = self._pool.borrow(remaining, borrower=borrower)
        except BaseException:
            self._lane.release()  # timeout, creation failure, closed pool — all of them
            raise
        with self._lock:
            self._lane_holders.add(id(connection))
            self.peak_low_in_use = max(self.peak_low_in_use, len(self._lane_holders))
        return connection

    def release(self, connection: Connection, *, broken: bool = False) -> None:
        """Pool permit first, lane permit only if the pool accepted the return.

        Order matters: a double release must raise `NotBorrowedError` *without* minting a lane
        permit, or two LOW callers end up sharing one lane slot forever.
        """
        self._pool.release(connection, broken=broken)
        with self._lock:
            held_lane = id(connection) in self._lane_holders
            self._lane_holders.discard(id(connection))
        if held_lane:
            self._lane.release()

    @contextmanager
    def connection(
        self,
        timeout: float = 5.0,
        *,
        priority: Priority = Priority.HIGH,
        borrower: str | None = None,
    ) -> Iterator[Connection]:
        conn = self.borrow(timeout, priority=priority, borrower=borrower)
        failed = False
        try:
            yield conn
        except BaseException:
            failed = True
            raise
        finally:
            self.release(conn, broken=failed)


def main() -> None:
    pool = ConnectionPool(FakeConnectionFactory(), max_size=3, clock=FakeClock())
    tiered = TieredPool(pool, reserved=1)
    print(f"max_size=3 reserved={tiered.reserved} low-priority lane={tiered.lane_size}")

    # -- the reserve is capacity LOW cannot reach ---------------------------------------
    batch = [tiered.borrow(0.05, priority=Priority.LOW, borrower=f"batch-{i}") for i in range(2)]
    assert pool.in_use_count == 2, pool.in_use_count
    try:
        tiered.borrow(0.05, priority=Priority.LOW, borrower="batch-3")
        raise AssertionError("the third batch borrow must be refused")
    except PoolExhaustedError as exc:
        print(f"  LOW refused with a connection still free: {exc}")
    assert tiered.lane_timeouts == 1 and pool.stats.timeouts == 0, "refused by the lane, not the pool"
    assert pool.in_use_count == 2, "the reserved connection was never handed out"

    probe = tiered.borrow(0.05, priority=Priority.HIGH, borrower="health-check")
    assert pool.in_use_count == 3, pool.in_use_count
    assert probe.execute("SELECT 1") == "conn-3:SELECT 1", "the reserve is a real connection"
    print(f"  HIGH got the reserved connection: in_use={pool.in_use_count}")

    # A reserve is not an unlimited lane: HIGH is still bounded by max_size.
    try:
        tiered.borrow(0.05, priority=Priority.HIGH, borrower="health-check-2")
        raise AssertionError("HIGH is still capped by max_size")
    except PoolExhaustedError:
        print("  a second HIGH still hits the pool ceiling — reserved is a floor, not a bypass")
    assert pool.stats.timeouts == 1, pool.stats.timeouts

    tiered.release(probe)
    tiered.release(batch.pop())
    retry = tiered.borrow(0.05, priority=Priority.LOW, borrower="batch-3")
    print("  after a LOW release, the lane permit is back and batch-3 proceeds")
    tiered.release(retry)
    tiered.release(batch.pop())
    assert pool.in_use_count == 0 and pool.idle_count == 3, (pool.in_use_count, pool.idle_count)

    # -- double release must not mint a lane permit -------------------------------------
    conn = tiered.borrow(0.05, priority=Priority.LOW)
    tiered.release(conn)
    try:
        tiered.release(conn)
        raise AssertionError("double release must raise")
    except NotBorrowedError:
        pass
    filled = [tiered.borrow(0.05, priority=Priority.LOW) for _ in range(2)]
    try:
        tiered.borrow(0.02, priority=Priority.LOW)
        raise AssertionError("the lane must still be exactly 2 wide after a double release")
    except PoolExhaustedError:
        print("  double release raised and did NOT widen the lane")
    for c in filled:
        tiered.release(c)
    pool.close()

    # -- a failed create must give the lane permit back ---------------------------------
    flaky = ConnectionPool(FlakyConnectionFactory(failures=1), max_size=2, clock=FakeClock())
    flaky_tiered = TieredPool(flaky, reserved=1)  # lane of 1
    try:
        flaky_tiered.borrow(0.05, priority=Priority.LOW)
        raise AssertionError("the flaky factory must fail the first create")
    except ConnectionCreationError:
        pass
    recovered = flaky_tiered.borrow(0.05, priority=Priority.LOW)
    assert flaky.in_use_count == 1, flaky.in_use_count
    print("  a creation failure returned both the pool permit and the lane permit")
    flaky_tiered.release(recovered)
    flaky.close()

    # -- the actual guarantee, under contention -----------------------------------------
    conc = ConnectionPool(FakeConnectionFactory(), max_size=3, min_idle=1, clock=FakeClock())
    ct = TieredPool(conc, reserved=1)
    errors: list[BaseException] = []
    probe_latencies: list[float] = []
    probe_failures = 0
    stop = threading.Event()

    def batch_worker(index: int) -> None:
        try:
            while not stop.is_set():
                try:
                    with ct.connection(0.5, priority=Priority.LOW, borrower=f"batch-{index}") as c:
                        c.execute("SELECT huge")
                        time.sleep(0.002)  # long enough to genuinely occupy the lane
                except PoolExhaustedError:
                    pass  # batch work sheds load; that is what LOW means
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    def health_check() -> None:
        nonlocal probe_failures
        try:
            for _ in range(20):
                started = time.monotonic()
                try:
                    with ct.connection(0.2, priority=Priority.HIGH, borrower="probe") as c:
                        c.execute("SELECT 1")
                    probe_latencies.append(time.monotonic() - started)
                except PoolExhaustedError:
                    probe_failures += 1
                time.sleep(0.001)
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    batchers = [threading.Thread(target=batch_worker, args=(i,)) for i in range(8)]
    for t in batchers:
        t.start()
    probe_thread = threading.Thread(target=health_check)
    probe_thread.start()
    probe_thread.join()
    stop.set()
    for t in batchers:
        t.join()

    assert not errors, f"workers raised: {errors}"
    assert probe_failures == 0, f"the health check was starved {probe_failures} times"
    assert len(probe_latencies) == 20, len(probe_latencies)
    assert conc.stats.peak_live <= 3, conc.stats.peak_live
    assert conc.in_use_count == 0, "every borrow was returned"
    assert ct.peak_low_in_use == 2, f"the lane should saturate at 2, saw {ct.peak_low_in_use}"
    print(
        f"  8 batch threads + 1 probe: probe failures={probe_failures}, "
        f"worst probe wait={max(probe_latencies) * 1000:.1f}ms, "
        f"peak LOW connections={ct.peak_low_in_use} (lane={ct.lane_size}), "
        f"peak_live={conc.stats.peak_live}"
    )
    conc.close()

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
