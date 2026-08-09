"""Extension 3 (Staff) — A shutdown that is both graceful and bounded.

An operator is draining a host: rolling deploy, node cordon, autoscaler scale-in. The orchestrator
sends SIGTERM and will send SIGKILL 30 seconds later, so the process has a deadline whether it
wants one or not.

THE TENSION. `close()` is documented as graceful: "idle connections close immediately; borrowed
ones close as they come back." That promise, plus `borrow`'s promise that a connection is
"exclusively yours until released", means shutdown time is unbounded — it is whatever the slowest
borrower takes, and a genuinely leaked connection means *never*. Deployment wants the opposite: a
bound. The two requirements cannot both hold. Either a query gets killed mid-flight, or the drain
can hang past SIGKILL and every in-flight connection dies anyway, uncontrolled and unreported.

THE RESOLUTION, in three parts.

1. Graceful stays the default and stays exact. `drain(grace=T)` with no `force` never takes a
   connection away from anybody; if borrowers are still out at T it *says so* and returns them as
   a report. The existing contract is untouched unless the operator explicitly asks.
2. `force=True` renegotiates exactly one clause, narrowly: a connection is exclusively yours until
   you release it **or the pool is force-drained past its deadline**. This is not a new capability
   — `detect_leaks(reclaim=True)` already documents that "the borrower's reference becomes
   invalid". That footnote was a lever for an outage; here it becomes load-bearing, and the price
   is the same one the README already names: a yanked connection is closed under a running query,
   so the borrower sees `ConnectionDeadError` rather than silent corruption. Every forced reclaim
   is reported with its borrower, because a bounded drain that quietly kills a nightly report is
   worse than one that names it.
3. A borrower whose connection was reclaimed and who then does the right thing and calls
   `release()` must NOT be punished with `NotBorrowedError`. The pool took the connection; the
   caller broke nothing. Late returns are counted, not raised — misattributing a shutdown decision
   to application code is how people learn to wrap `release` in a bare `except`.

And a bug this makes visible: the base pool checks `self._closed` *before* the semaphore wait, so
a thread already parked in `_permits.acquire()` when `close()` lands can still be handed a
connection out of a closed pool. Draining also wakes those waiters instead of leaving them to burn
their full timeout — Python semaphores cannot be interrupted, so admission is re-checked on a
slice boundary and the wake-up latency is bounded by `wake_interval` (20 ms), which is a
deliberate, stated cost rather than an accident.

Client contract delta: `close()` unchanged. New `drain(*, grace, force=False) -> DrainResult`.
`borrow` may now raise `PoolClosedError` while blocked, not only on entry — strictly closer to
what "subsequent borrow raises" always meant. After a forced drain, `release` on a reclaimed
connection is a no-op that increments `late_returns`.

    python3 problems/connection-pool/extension_3_bounded_drain.py
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from solution import (
    Connection,
    ConnectionDeadError,
    ConnectionPool,
    FakeClock,
    FakeConnectionFactory,
    NotBorrowedError,
    PoolClosedError,
    PoolExhaustedError,
)


@dataclass(frozen=True, slots=True)
class StrandedBorrow:
    """One connection taken back from a borrower that ran past the drain deadline."""

    connection_id: int
    borrower: str
    held_for: float

    def summary(self) -> str:
        return f"conn {self.connection_id} taken from {self.borrower} after {self.held_for:.0f}s"


@dataclass(frozen=True, slots=True)
class DrainResult:
    graceful: bool  # True iff every borrower returned on its own before the deadline
    waited: float
    outstanding_at_deadline: int
    forced: tuple[StrandedBorrow, ...] = field(default=())


class DrainablePool(ConnectionPool):
    """Subclass, not a wrapper — deliberately.

    A wrapper cannot do this job: waking a waiter means reaching the semaphore it is parked on,
    and reclaiming a stranded borrow means editing `_in_use` and releasing that borrow's permit.
    Both are the pool's internals. The honest move is to subclass and say so, rather than to
    reimplement admission control outside the class and end up with two sources of truth about
    how many connections are live.
    """

    def __init__(self, *args, wake_interval: float = 0.02, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._wake_interval = wake_interval
        self._draining = False
        self._reclaimed: set[int] = set()
        self.late_returns = 0

    # -- admission ----------------------------------------------------------------------
    def borrow(self, timeout: float = 5.0, *, borrower: str | None = None) -> Connection:
        """Same contract, re-checked on a slice boundary so a drain can interrupt the wait."""
        deadline = time.monotonic() + timeout
        while True:
            if self._draining:
                raise PoolClosedError("pool is draining")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                with self._lock:
                    self.stats.timeouts += 1
                raise PoolExhaustedError(f"no connection available within {timeout}s")
            try:
                connection = super().borrow(min(self._wake_interval, remaining), borrower=borrower)
            except PoolExhaustedError:
                with self._lock:
                    self.stats.timeouts -= 1  # a slice expiring is not a caller timeout
                continue
            if self._draining:
                # The window the base pool leaves open: `_closed` is read before the semaphore
                # wait, so a thread already parked there can be handed a connection after the
                # pool was closed. Give it straight back and reject the caller.
                self.release(connection, broken=True)
                raise PoolClosedError("pool began draining while this borrow was waiting")
            return connection

    def release(self, connection: Connection, *, broken: bool = False) -> None:
        try:
            super().release(connection, broken=broken)
        except NotBorrowedError:
            with self._lock:
                stranded = id(connection) in self._reclaimed
                if stranded:
                    self.late_returns += 1
            if not stranded:
                raise  # a genuine double release is still a bug, and still loud

    # -- shutdown -----------------------------------------------------------------------
    def drain(self, *, grace: float, force: bool = False) -> DrainResult:
        """Stop admitting, wait up to `grace` seconds, then report or reclaim."""
        self._draining = True
        super().close()  # refuse new borrows, drop idle connections now
        started = time.monotonic()
        deadline = started + grace
        while self.in_use_count and time.monotonic() < deadline:
            time.sleep(0.002)
        waited = time.monotonic() - started
        outstanding = self.in_use_count
        if outstanding == 0:
            return DrainResult(graceful=True, waited=waited, outstanding_at_deadline=0)
        if not force:
            return DrainResult(graceful=False, waited=waited, outstanding_at_deadline=outstanding)
        return DrainResult(
            graceful=False,
            waited=waited,
            outstanding_at_deadline=outstanding,
            forced=self._reclaim_stranded(),
        )

    def _reclaim_stranded(self) -> tuple[StrandedBorrow, ...]:
        now = self._clock()
        with self._lock:
            stranded = list(self._in_use.values())
            self._in_use.clear()
            self._reclaimed.update(id(p.connection) for p in stranded)
        reports = tuple(
            StrandedBorrow(
                getattr(p.connection, "id", -1), p.borrower or "unknown", p.held_for(now)
            )
            for p in stranded
        )
        for pooled in stranded:
            self._destroy(pooled)
            self._permits.release()  # the permit must come back even though the caller did not
        return reports


def main() -> None:
    # -- 1. the graceful path is unchanged when the deadline is met ---------------------
    clock = FakeClock()
    quick = DrainablePool(FakeConnectionFactory(), max_size=2, min_idle=1, clock=clock)
    result_holder: dict[str, str] = {}

    def short_query() -> None:
        with quick.connection(borrower="checkout") as conn:
            time.sleep(0.03)
            result_holder["answer"] = conn.execute("SELECT 1")

    worker = threading.Thread(target=short_query)
    worker.start()
    time.sleep(0.005)
    graceful = quick.drain(grace=1.0)
    worker.join()
    assert graceful.graceful is True, graceful
    assert graceful.outstanding_at_deadline == 0 and graceful.forced == ()
    assert result_holder["answer"] == "conn-1:SELECT 1", result_holder
    assert quick.live_count == 0, quick.live_count
    print(f"graceful drain: waited {graceful.waited * 1000:.0f}ms, query finished intact")

    # -- 2. waiters are woken instead of burning their timeout --------------------------
    clock2 = FakeClock()
    pool = DrainablePool(FakeConnectionFactory(), max_size=2, clock=clock2)
    held = [pool.borrow(0.2, borrower="nightly-report") for _ in range(2)]
    assert pool.in_use_count == 2

    outcomes: list[tuple[str, float]] = []
    outcomes_lock = threading.Lock()

    def waiter(name: str) -> None:
        started = time.monotonic()
        try:
            conn = pool.borrow(5.0, borrower=name)  # a five second budget
            with outcomes_lock:
                outcomes.append((f"GOT-CONNECTION-{conn!r}", time.monotonic() - started))
        except PoolClosedError:
            with outcomes_lock:
                outcomes.append(("PoolClosedError", time.monotonic() - started))
        except PoolExhaustedError:
            with outcomes_lock:
                outcomes.append(("PoolExhaustedError", time.monotonic() - started))

    waiters = [threading.Thread(target=waiter, args=(f"w{i}",)) for i in range(3)]
    for t in waiters:
        t.start()
    time.sleep(0.05)  # everybody is now parked in borrow

    clock2.advance(30)  # the nightly report has held these for 30s of pool-clock time
    forced = pool.drain(grace=0.1, force=True)
    for t in waiters:
        t.join()

    assert len(outcomes) == 3, outcomes
    assert {kind for kind, _ in outcomes} == {"PoolClosedError"}, outcomes
    assert max(elapsed for _, elapsed in outcomes) < 1.0, outcomes
    print(
        f"3 waiters with a 5.0s budget released in {max(e for _, e in outcomes) * 1000:.0f}ms "
        f"with PoolClosedError — none was handed a connection from a closing pool"
    )

    # -- 3. what force actually costs ---------------------------------------------------
    assert forced.graceful is False and forced.outstanding_at_deadline == 2, forced
    assert len(forced.forced) == 2, forced.forced
    assert {s.borrower for s in forced.forced} == {"nightly-report"}, forced.forced
    assert {s.held_for for s in forced.forced} == {30.0}, forced.forced
    assert sorted(s.connection_id for s in forced.forced) == [1, 2], forced.forced
    for stranded in forced.forced:
        print(f"  forced: {stranded.summary()}")

    victim = held[0]
    try:
        victim.execute("SELECT 1")
        raise AssertionError("a reclaimed connection must not still work")
    except ConnectionDeadError as exc:
        print(f"  the borrower's reference is now invalid: {exc}")

    # The borrower did nothing wrong, so returning it is not an error.
    pool.release(victim)
    pool.release(held[1])
    assert pool.late_returns == 2, pool.late_returns
    assert pool.in_use_count == 0 and pool.live_count == 0
    print(f"  late returns counted, not raised: late_returns={pool.late_returns}")

    # A genuine double release is still loud — the tolerance is scoped to reclaimed ids.
    other = DrainablePool(FakeConnectionFactory(), max_size=1, clock=FakeClock())
    conn = other.borrow()
    other.release(conn)
    try:
        other.release(conn)
        raise AssertionError("double release must still raise")
    except NotBorrowedError:
        print("  a double release on a pool that never drained still raises NotBorrowedError")
    other.close()

    # -- 4. force is opt-in: without it, nothing is taken -------------------------------
    leaky = DrainablePool(FakeConnectionFactory(), max_size=2, clock=FakeClock())
    leaked = leaky.borrow(borrower="forgot-to-release")
    polite = leaky.drain(grace=0.05)
    assert polite.graceful is False and polite.outstanding_at_deadline == 1
    assert polite.forced == (), "a plain drain never yanks a connection"
    assert leaked.execute("SELECT 2") == "conn-1:SELECT 2", "the borrower is untouched"
    print(
        f"drain(force=False): outstanding={polite.outstanding_at_deadline}, forced=0, "
        f"and the borrower's connection still works"
    )
    escalated = leaky.drain(grace=0.0, force=True)
    assert len(escalated.forced) == 1 and escalated.forced[0].borrower == "forgot-to-release"
    assert leaky.live_count == 0, leaky.live_count
    print(f"  escalated: {escalated.forced[0].summary()}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
