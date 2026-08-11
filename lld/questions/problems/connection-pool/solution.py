"""Connection Pool: borrow and return scarce connections without leaking them.

Central abstraction: `ConnectionPool` bounds the number of live connections with a
counting semaphore, hands them out through a context manager, and keeps idle ones in a
LIFO stack. Two strategy seams carry the variation: `ConnectionFactory` (what a
connection actually is) and `ValidationPolicy` (when to health-check one). Idle
eviction, max lifetime and leak detection are the three maintenance behaviours that
separate a real pool from a list of sockets. Patterns: Object Pool, Strategy, Context
Manager (borrowing that cannot be forgotten), Value Object, injected clock.
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterator


# --------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------
class PoolError(Exception):
    """Base class for pool failures."""


class PoolExhaustedError(PoolError):
    """No permit became available within the caller's timeout."""


class PoolClosedError(PoolError):
    """The pool has been shut down; borrowing is no longer allowed."""


class ConnectionCreationError(PoolError):
    """The factory could not produce a connection."""


class NotBorrowedError(PoolError):
    """A connection was returned twice, or returned to a pool it did not come from."""


class ConnectionDeadError(PoolError):
    """A borrowed connection failed its health check and cannot be used."""


# --------------------------------------------------------------------------------------
# Connections and factories (seam #1)
# --------------------------------------------------------------------------------------
class Connection(ABC):
    """Whatever the pool is pooling. Sockets, channels, sessions — same contract."""

    @abstractmethod
    def is_valid(self) -> bool:
        """Cheap liveness probe, the equivalent of `SELECT 1`."""

    @abstractmethod
    def execute(self, statement: str) -> str: ...

    @abstractmethod
    def close(self) -> None: ...


class FakeConnection(Connection):
    """In-memory stand-in. `kill()` simulates the server hanging up while we were idle."""

    __slots__ = ("id", "_open", "_alive", "queries")

    def __init__(self, identifier: int) -> None:
        self.id = identifier
        self._open = True
        self._alive = True
        self.queries = 0

    def is_valid(self) -> bool:
        return self._open and self._alive

    def execute(self, statement: str) -> str:
        if not self.is_valid():
            raise ConnectionDeadError(f"connection {self.id} is not usable")
        self.queries += 1
        return f"conn-{self.id}:{statement}"

    def close(self) -> None:
        self._open = False

    def kill(self) -> None:
        """Server-side death: still 'open' locally, invalid on the next probe."""
        self._alive = False

    def __repr__(self) -> str:
        return f"<FakeConnection {self.id}>"


class ConnectionFactory(ABC):
    """Creates connections. The pool never constructs one itself."""

    name: str = "factory"

    @abstractmethod
    def create(self) -> Connection: ...


class FakeConnectionFactory(ConnectionFactory):
    """Always succeeds, hands out increasing ids so the demo can identify reuse."""

    name = "fake"

    def __init__(self) -> None:
        self.created = 0
        self._lock = threading.Lock()

    def create(self) -> Connection:
        with self._lock:  # the id counter is the only shared state
            self.created += 1
            identifier = self.created
        return FakeConnection(identifier)


class FlakyConnectionFactory(FakeConnectionFactory):
    """Fails the first `failures` attempts. Proves a failed create does not leak a permit."""

    name = "flaky"

    def __init__(self, failures: int = 1) -> None:
        super().__init__()
        self.remaining_failures = failures

    def create(self) -> Connection:
        with self._lock:
            if self.remaining_failures > 0:
                self.remaining_failures -= 1
                raise ConnectionCreationError("upstream refused the connection")
        return super().create()


# --------------------------------------------------------------------------------------
# Validation seam (seam #2)
# --------------------------------------------------------------------------------------
class Checkpoint(Enum):
    """Where in the lifecycle a validation decision is being made."""

    BORROW = "borrow"
    RETURN = "return"


class ValidationPolicy(ABC):
    """Decides when to spend a round trip proving a connection is still alive."""

    name: str = "validation"

    @abstractmethod
    def should_validate(self, pooled: "PooledConnection", now: float, at: Checkpoint) -> bool: ...


class NeverValidate(ValidationPolicy):
    """Fastest, and every caller eventually receives a dead connection. Right when the
    caller retries idempotent work anyway."""

    name = "never"

    def should_validate(self, pooled: "PooledConnection", now: float, at: Checkpoint) -> bool:
        return False


class ValidateOnBorrow(ValidationPolicy):
    """Safest: probe every checkout. Adds a round trip to every single borrow."""

    name = "on-borrow"

    def should_validate(self, pooled: "PooledConnection", now: float, at: Checkpoint) -> bool:
        return at is Checkpoint.BORROW


class ValidateIfIdleLongerThan(ValidationPolicy):
    """The pragmatic middle: only probe connections that sat long enough for a firewall
    or a server-side idle timeout to have killed them."""

    name = "idle-threshold"

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds

    def should_validate(self, pooled: "PooledConnection", now: float, at: Checkpoint) -> bool:
        return at is Checkpoint.BORROW and (now - pooled.idle_since) >= self.seconds


# --------------------------------------------------------------------------------------
# Book-keeping
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class PooledConnection:
    """The pool's record for one connection: who has it, since when, how old it is."""

    connection: Connection
    created_at: float
    idle_since: float
    borrowed_at: float | None = None
    borrower: str | None = None
    uses: int = 0

    def age(self, now: float) -> float:
        return now - self.created_at

    def idle_for(self, now: float) -> float:
        return now - self.idle_since

    def held_for(self, now: float) -> float:
        return 0.0 if self.borrowed_at is None else now - self.borrowed_at


@dataclass(slots=True)
class PoolStats:
    created: int = 0
    destroyed: int = 0
    borrowed: int = 0
    returned: int = 0
    timeouts: int = 0
    validation_failures: int = 0
    retired_by_age: int = 0
    evicted_idle: int = 0
    leaks_detected: int = 0
    peak_live: int = 0


@dataclass(frozen=True, slots=True)
class LeakReport:
    """One suspected leak: enough context to find the offending call site."""

    connection_id: int
    borrower: str
    held_for: float

    def summary(self) -> str:
        return f"conn {self.connection_id} held {self.held_for:.0f}s by {self.borrower}"


# --------------------------------------------------------------------------------------
# The pool
# --------------------------------------------------------------------------------------
class ConnectionPool:
    """Bounded pool with health checks, idle eviction and leak detection.

    Two synchronisation primitives, doing different jobs:

    * `_permits` is a counting semaphore sized to `max_size`. It is the *admission
      control*: a caller that cannot get a permit within its timeout is rejected rather
      than queued forever, which is what turns a database outage into fast failures
      instead of a thread pile-up. Blocking on a semaphore is also what makes waiting
      callers wake in roughly FIFO order rather than spinning.
    * `_lock` guards the idle stack and the bookkeeping dicts. It is held only for
      pointer moves, never across a network call — validation and close happen outside
      it, because holding a lock across I/O is how a slow database becomes a hung process.
    """

    def __init__(
        self,
        factory: ConnectionFactory,
        *,
        max_size: int = 10,
        min_idle: int = 0,
        max_idle_time: float = 60.0,
        max_lifetime: float = 3600.0,
        leak_threshold: float = 30.0,
        validation: ValidationPolicy | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_size <= 0 or min_idle < 0 or min_idle > max_size:
            raise PoolError(f"invalid sizing: min_idle={min_idle} max_size={max_size}")
        self._factory = factory
        self._max_size = max_size
        self._min_idle = min_idle
        self._max_idle_time = max_idle_time
        self._max_lifetime = max_lifetime
        self._leak_threshold = leak_threshold
        self._validation = validation or ValidateIfIdleLongerThan(30.0)
        self._clock = clock
        self._permits = threading.Semaphore(max_size)
        self._lock = threading.Lock()
        self._idle: list[PooledConnection] = []  # LIFO: the warmest connection first
        self._in_use: dict[int, PooledConnection] = {}
        self._closed = False
        self.stats = PoolStats()
        self._warm_up()

    # -- lifecycle ---------------------------------------------------------------------
    def _warm_up(self) -> None:
        for _ in range(self._min_idle):
            if not self._permits.acquire(blocking=False):
                break
            try:
                pooled = self._create()
            except PoolError:
                self._permits.release()
                raise
            with self._lock:
                self._idle.append(pooled)
            self._permits.release()

    def _create(self) -> PooledConnection:
        now = self._clock()
        connection = self._factory.create()
        with self._lock:
            self.stats.created += 1
        return PooledConnection(connection, created_at=now, idle_since=now)

    def _destroy(self, pooled: PooledConnection) -> None:
        """Close outside the lock; only the counter update needs it."""
        try:
            pooled.connection.close()
        finally:
            with self._lock:
                self.stats.destroyed += 1

    # -- borrow / return ---------------------------------------------------------------
    def borrow(self, timeout: float = 5.0, *, borrower: str | None = None) -> Connection:
        """Acquire a permit, then find or make a connection. Never both at once.

        Every early exit after the permit is acquired must release it. That is the single
        most common bug in a hand-written pool: an exception between acquire and the
        bookkeeping silently shrinks the pool until it deadlocks at zero.
        """
        if self._closed:
            raise PoolClosedError("pool is closed")
        if not self._permits.acquire(timeout=timeout):
            with self._lock:
                self.stats.timeouts += 1
            raise PoolExhaustedError(
                f"no connection available within {timeout}s (max_size={self._max_size})"
            )
        try:
            pooled = self._acquire_usable()
        except BaseException:
            self._permits.release()  # give the permit back or the pool bleeds capacity
            raise
        now = self._clock()
        pooled.borrowed_at = now
        pooled.borrower = borrower or threading.current_thread().name
        pooled.uses += 1
        with self._lock:
            self._in_use[id(pooled.connection)] = pooled
            self.stats.borrowed += 1
            live = len(self._in_use) + len(self._idle)
            self.stats.peak_live = max(self.stats.peak_live, live)
        return pooled.connection

    def _acquire_usable(self) -> PooledConnection:
        """Pop idle candidates until one passes validation, else create a fresh one."""
        while True:
            with self._lock:
                pooled = self._idle.pop() if self._idle else None
            if pooled is None:
                return self._create()
            now = self._clock()
            too_old = pooled.age(now) >= self._max_lifetime
            must_check = self._validation.should_validate(pooled, now, Checkpoint.BORROW)
            if too_old:
                with self._lock:
                    self.stats.retired_by_age += 1
                self._destroy(pooled)
                continue
            if must_check and not pooled.connection.is_valid():
                with self._lock:
                    self.stats.validation_failures += 1
                self._destroy(pooled)
                continue
            return pooled

    def release(self, connection: Connection, *, broken: bool = False) -> None:
        """Return a connection. `broken=True` retires it instead of pooling it."""
        with self._lock:
            pooled = self._in_use.pop(id(connection), None)
            if pooled is None:
                raise NotBorrowedError(f"{connection!r} was not borrowed from this pool")
            self.stats.returned += 1
        now = self._clock()
        pooled.borrowed_at = None
        pooled.borrower = None
        pooled.idle_since = now
        discard = broken or self._closed or not pooled.connection.is_valid()
        if discard:
            self._destroy(pooled)
        else:
            with self._lock:
                self._idle.append(pooled)
        self._permits.release()

    @contextmanager
    def connection(self, timeout: float = 5.0, *, borrower: str | None = None) -> Iterator[Connection]:
        """The API callers should actually use: returning is not optional any more.

        A pool whose only interface is borrow/release will leak, because somebody will
        write an early return. The context manager makes the correct thing automatic and
        marks the connection broken if the body raised.
        """
        conn = self.borrow(timeout, borrower=borrower)
        failed = False
        try:
            yield conn
        except BaseException:
            failed = True
            raise
        finally:
            self.release(conn, broken=failed)

    # -- maintenance -------------------------------------------------------------------
    def evict_idle(self) -> int:
        """Close connections that have been idle too long, keeping `min_idle` warm.

        Called by a housekeeping thread in production. Kept explicit here so the demo is
        deterministic and so the policy is visible rather than buried in a timer.
        """
        now = self._clock()
        doomed: list[PooledConnection] = []
        with self._lock:
            survivors: list[PooledConnection] = []
            removable = len(self._idle) - self._min_idle  # the floor, decided up front
            for pooled in self._idle:
                stale = pooled.idle_for(now) >= self._max_idle_time
                aged_out = pooled.age(now) >= self._max_lifetime
                if (stale or aged_out) and removable > 0:
                    doomed.append(pooled)
                    removable -= 1
                else:
                    survivors.append(pooled)
            self._idle = survivors
            self.stats.evicted_idle += len(doomed)
        for pooled in doomed:
            self._destroy(pooled)
        return len(doomed)

    def detect_leaks(self, *, reclaim: bool = False) -> list[LeakReport]:
        """Connections held longer than the threshold are almost certainly leaked.

        A pool cannot know whether a caller is slow or has forgotten to return; the
        threshold is a heuristic and the default action is to report, not to reclaim.
        Reclaiming is available because a leaked connection never comes back on its own,
        and a pool at zero permits is an outage.
        """
        now = self._clock()
        with self._lock:
            suspects = [
                pooled
                for pooled in self._in_use.values()
                if pooled.held_for(now) >= self._leak_threshold
            ]
            reports = [
                LeakReport(
                    getattr(p.connection, "id", -1), p.borrower or "unknown", p.held_for(now)
                )
                for p in suspects
            ]
            self.stats.leaks_detected += len(reports)
        if reclaim:
            for pooled in suspects:
                with self._lock:
                    removed = self._in_use.pop(id(pooled.connection), None)
                if removed is None:
                    # The borrower returned it between the snapshot and this line. Its own
                    # `release` already gave the permit back; releasing again would leave the
                    # pool holding more permits than `max_size` and quietly hand out an
                    # extra connection for the rest of the process's life.
                    continue
                self._destroy(removed)
                self._permits.release()
        return reports

    def close(self) -> None:
        """Shut down: close idle connections now, borrowed ones as they come back."""
        with self._lock:
            self._closed = True
            idle, self._idle = self._idle, []
        for pooled in idle:
            self._destroy(pooled)

    # -- introspection -----------------------------------------------------------------
    @property
    def idle_count(self) -> int:
        with self._lock:
            return len(self._idle)

    @property
    def in_use_count(self) -> int:
        with self._lock:
            return len(self._in_use)

    @property
    def live_count(self) -> int:
        with self._lock:
            return len(self._idle) + len(self._in_use)

    def __repr__(self) -> str:
        return f"<ConnectionPool idle={self.idle_count} in_use={self.in_use_count} max={self._max_size}>"


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
class FakeClock:
    """Controls age, idle and leak decisions. Semaphore timeouts still use real time."""

    __slots__ = ("now",)

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def demo() -> None:
    clock = FakeClock()
    factory = FakeConnectionFactory()
    pool = ConnectionPool(
        factory,
        max_size=3,
        min_idle=2,
        max_idle_time=60,
        max_lifetime=600,
        leak_threshold=30,
        validation=ValidateIfIdleLongerThan(10),
        clock=clock,
    )

    print("== Warm-up keeps min_idle connections ready ==")
    print(f"  {pool!r} created={factory.created}")
    assert pool.idle_count == 2 and factory.created == 2, "two connections pre-created"

    print("== Borrow, use, return through the context manager ==")
    with pool.connection() as conn:
        print(f"  borrowed {conn!r} -> {conn.execute('SELECT 1')}")
        assert pool.in_use_count == 1 and pool.idle_count == 1
    assert pool.in_use_count == 0 and pool.idle_count == 2, "returned automatically"

    with pool.connection() as again:
        assert again is conn, "LIFO hands back the warmest connection"
    print(f"  second borrow reused the same object (created still {factory.created})")

    print("== The bound is a semaphore: the fourth caller is rejected, not queued ==")
    held = [pool.borrow(timeout=0.05) for _ in range(3)]
    assert pool.live_count == 3 and factory.created == 3, "grew to max_size, no further"
    start = time.monotonic()
    try:
        pool.borrow(timeout=0.05)
    except PoolExhaustedError as exc:
        print(f"  PoolExhaustedError after {time.monotonic() - start:.2f}s: {exc}")
    for conn in held:
        pool.release(conn)
    assert pool.stats.timeouts == 1 and pool.idle_count == 3

    print("== Double release is an error, not a silently doubled permit ==")
    borrowed = pool.borrow()
    pool.release(borrowed)
    try:
        pool.release(borrowed)
    except NotBorrowedError as exc:
        print(f"  NotBorrowedError: {exc}")

    print("== Health check: a connection that died while idle is replaced ==")
    victim = pool.borrow()
    pool.release(victim)
    assert isinstance(victim, FakeConnection)
    victim.kill()  # the server hung up while it sat in the pool
    clock.advance(15)  # past the 10s idle threshold, so the policy probes it
    replacement = pool.borrow()
    print(
        f"  killed {victim!r}, borrow returned {replacement!r} "
        f"(validation_failures={pool.stats.validation_failures})"
    )
    assert replacement is not victim and pool.stats.validation_failures == 1
    assert replacement.execute("SELECT 1").startswith("conn-"), "replacement works"
    pool.release(replacement)

    print("== Idle eviction trims the pool back towards min_idle ==")
    burst = [pool.borrow() for _ in range(3)]
    for conn in burst:
        pool.release(conn)
    print(f"  after a burst: idle={pool.idle_count}")
    clock.advance(120)  # everything is now idle past max_idle_time
    evicted = pool.evict_idle()
    print(f"  evict_idle() closed {evicted}, idle={pool.idle_count} (min_idle={2})")
    assert pool.idle_count == 2, "eviction must not starve the pool below min_idle"

    print("== Max lifetime retires a connection even if it is healthy ==")
    clock.advance(1000)  # past max_lifetime for everything currently pooled
    fresh = pool.borrow()
    print(f"  borrowed {fresh!r} after retiring {pool.stats.retired_by_age} aged connections")
    assert pool.stats.retired_by_age >= 1, "aged connections are recycled on borrow"
    pool.release(fresh)

    print("== Leak detection names the borrower ==")
    leaked = pool.borrow(borrower="report-generator")
    clock.advance(45)  # past the 30s leak threshold
    reports = pool.detect_leaks()
    for report in reports:
        print(f"  leak: {report.summary()}")
    assert len(reports) == 1 and reports[0].borrower == "report-generator"
    reclaimed = pool.detect_leaks(reclaim=True)
    assert len(reclaimed) == 1 and pool.in_use_count == 0, "reclaim frees the permit"
    print(f"  reclaimed; in_use={pool.in_use_count} permits are back")
    del leaked

    print("== A failing factory must not eat the permit ==")
    flaky_pool = ConnectionPool(FlakyConnectionFactory(failures=1), max_size=1, clock=FakeClock())
    try:
        flaky_pool.borrow(timeout=0.05)
    except ConnectionCreationError as exc:
        print(f"  ConnectionCreationError: {exc}")
    with flaky_pool.connection(timeout=0.05) as recovered:
        print(f"  retry succeeded with {recovered!r} — the permit was returned")
    flaky_pool.close()

    print("== A failing caller returns the connection as broken ==")
    broken_pool = ConnectionPool(FakeConnectionFactory(), max_size=2, clock=FakeClock())
    try:
        with broken_pool.connection() as conn:
            raise RuntimeError("business logic blew up mid-transaction")
    except RuntimeError:
        pass
    print(f"  destroyed={broken_pool.stats.destroyed} idle={broken_pool.idle_count}")
    assert broken_pool.stats.destroyed == 1 and broken_pool.idle_count == 0, "not pooled back"

    print("== Concurrency: 12 threads, max_size 4, the bound holds ==")
    conc = ConnectionPool(FakeConnectionFactory(), max_size=4, min_idle=1, clock=FakeClock())
    errors: list[BaseException] = []
    completed = 0
    counter_lock = threading.Lock()

    def worker(index: int) -> None:
        nonlocal completed
        try:
            for i in range(15):
                with conc.connection(timeout=2.0, borrower=f"w{index}") as conn:
                    conn.execute(f"SELECT {i}")
                    time.sleep(0.001)  # hold it long enough for real contention
                with counter_lock:
                    completed += 1
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    assert completed == 180, f"expected 180 completed units of work, got {completed}"
    assert conc.stats.peak_live <= 4, f"pool exceeded max_size: {conc.stats.peak_live}"
    assert conc.stats.peak_live > 1, "the workload should genuinely contend"
    assert conc.in_use_count == 0, "every borrow was returned"
    print(
        f"  {completed} operations, peak_live={conc.stats.peak_live}, "
        f"created={conc.stats.created}, borrowed={conc.stats.borrowed}"
    )
    conc.close()
    pool.close()
    print("all assertions passed")


if __name__ == "__main__":
    demo()
