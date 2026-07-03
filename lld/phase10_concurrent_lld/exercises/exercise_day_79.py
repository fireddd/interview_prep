"""
Machine Coding Exercise — Day 79: Bounded Connection Pool
Time limit: 90 minutes

Asked (in various forms) at: Uber, Databricks, Amazon, and HFT firms (Jane
Street, Optiver, Citadel Securities). Usual phrasing: "design a thread-safe
connection pool."

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a bounded pool of up to N reusable "connections". Threads acquire one, use
it, release it. When all N are leased, acquire() BLOCKS until one frees up or an
optional timeout expires (return None). A `with pool.lease() as conn:` context
manager always returns the connection, even on exception. A broken connection is
detected and replaced on acquire.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. ConnectionPool(size, factory) manages up to `size` connections.
2. acquire(timeout=None) -> Connection | None: blocks when exhausted; returns
   None on timeout.
3. release(conn) returns a connection and wakes a waiter.
4. lease() context manager always releases, exception or not.
5. On acquire, replace a connection whose is_valid() is False.
6. total() / available() / in_use() for asserting the invariant.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- INVARIANT AT ALL TIMES: available + in_use == total, in_use <= size, and a
  connection is leased to AT MOST one thread. Guard the idle list AND the in_use
  count with a SINGLE threading.Condition so they move atomically.
- When exhausted, acquire() blocks in a predicate loop `while nothing free:
  cond.wait(remaining)`; release() calls cond.notify(). No busy-waiting; the
  shrinking `remaining` implements the timeout deadline across wakeups.
- Validate under the lock on acquire and replace a broken connection so a caller
  never receives a dead one and the cap still holds.

-----------------------------------------------------------------------------
EXTENSION (after the core works)
-----------------------------------------------------------------------------
Add a max-lifetime / idle-eviction: stamp each connection on creation and, on
acquire, discard-and-recreate one older than max_lifetime seconds.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Correctness under contention (peak in-use <= size) | no data races (idle + in_use
under one lock) | no deadlock (predicate+deadline loop; every release notifies;
all join) | clean accounting (in_use==0, available==total after join) | class
design (Connection / ConnectionPool / lease each one concern).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why guard the idle list AND the in_use counter with ONE Condition instead of
    two separate locks?
Q2. Why is acquire() written as `while nothing-free: cond.wait(remaining)`
    rather than `if nothing-free: cond.wait()`?
Q3. How does a single `remaining = deadline - now()` recomputed each loop
    implement a correct timeout even across multiple (including spurious)
    wakeups?
Q4. Why MUST lease() release the connection in a `finally` block?
Q5. Why validate/replace a broken connection under the lock during acquire
    rather than letting the caller discover it and re-acquire?

--- ANSWERS ---
A1. The invariant "available + in_use == total, in_use <= size" spans both
    fields; only if they mutate under the same lock can the pair move atomically
    so the invariant is never observably broken. Two locks create a window where
    a thread sees, say, in_use decremented but the connection not yet re-added
    (or vice versa) and over-issues.
A2. wait() can wake spuriously, and another thread may grab the freed connection
    first; the loop re-checks the predicate so we only take a connection when one
    is genuinely available — immune to spurious and lost wakeups.
A3. The absolute deadline is fixed once; each iteration waits only the time still
    left. A spurious wake just re-enters the loop, recomputes a smaller
    remaining, and waits again; when remaining <= 0 we return None. Total wall
    time waited never exceeds the original timeout.
A4. The caller may raise while holding the connection; without a finally the
    lease leaks, in_use is never decremented, and the pool permanently loses
    capacity (eventually deadlocking every future acquirer). finally runs on both
    the normal and exception paths.
A5. So a caller never receives a dead connection and the size cap is preserved:
    discarding frees a creation slot and building the replacement under the lock
    keeps `created` accurate. Pushing it to the caller duplicates the retry logic
    everywhere and risks accounting drift.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Callable, List, Optional


class Connection:
    def __init__(self) -> None:
        # TODO(you): assign a unique id (guard the shared counter), mark alive
        raise NotImplementedError

    def use(self) -> int:
        raise NotImplementedError

    def is_valid(self) -> bool:
        raise NotImplementedError


class ConnectionPool:
    def __init__(self, size: int, factory: Optional[Callable[[], Connection]] = None):
        # TODO(you): Condition, idle list, in_use + created counters, cap
        raise NotImplementedError

    def acquire(self, timeout: Optional[float] = None) -> Optional[Connection]:
        # TODO(you): block in a predicate+deadline loop; validate/replace; count
        raise NotImplementedError

    def release(self, conn: Connection) -> None:
        # TODO(you): decrement in_use, re-pool if valid, notify one waiter
        raise NotImplementedError

    @contextmanager
    def lease(self, timeout: Optional[float] = None):
        # TODO(you): acquire, yield, release in finally
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefConn:
    _ids = 0
    _ids_lock = threading.Lock()

    def __init__(self) -> None:
        with _RefConn._ids_lock:
            _RefConn._ids += 1
            self.id = _RefConn._ids
        self._alive = True

    def use(self) -> int:
        if not self._alive:
            raise RuntimeError("broken connection used")
        return self.id

    def is_valid(self) -> bool:
        return self._alive

    def break_it(self) -> None:
        self._alive = False

    def close(self) -> None:
        self._alive = False


def _ref_factory() -> _RefConn:
    return _RefConn()


class _RefPool:
    def __init__(self, size: int, factory: Callable[[], _RefConn] = _ref_factory):
        if size <= 0:
            raise ValueError("size must be positive")
        self._size = size
        self._factory = factory
        self._cond = threading.Condition()
        self._idle: List[_RefConn] = []   # guarded by _cond
        self._in_use = 0                  # guarded by _cond
        self._created = 0                 # guarded by _cond
        self._closed = False

    def total(self) -> int:
        with self._cond:
            return self._created

    def available(self) -> int:
        with self._cond:
            return len(self._idle)

    def in_use(self) -> int:
        with self._cond:
            return self._in_use

    def acquire(self, timeout: Optional[float] = None) -> Optional[_RefConn]:
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while True:
                if self._closed:
                    raise RuntimeError("pool closed")
                if self._idle:
                    conn = self._idle.pop()
                    if not conn.is_valid():
                        conn.close()
                        self._created -= 1
                        conn = self._factory()
                        self._created += 1
                    self._in_use += 1
                    return conn
                if self._created < self._size:
                    conn = self._factory()
                    self._created += 1
                    self._in_use += 1
                    return conn
                if deadline is None:
                    self._cond.wait()
                else:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return None
                    self._cond.wait(remaining)

    def release(self, conn: _RefConn) -> None:
        with self._cond:
            if self._in_use <= 0:
                raise RuntimeError("release without acquire")
            self._in_use -= 1
            if conn.is_valid() and not self._closed:
                self._idle.append(conn)
            else:
                conn.close()
                self._created -= 1
            self._cond.notify()

    @contextmanager
    def lease(self, timeout: Optional[float] = None):
        conn = self.acquire(timeout)
        if conn is None:
            raise TimeoutError("acquire timed out")
        try:
            yield conn
        finally:
            self.release(conn)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    SIZE = 4
    pool = _RefPool(SIZE)

    live = 0
    peak = 0
    live_lock = threading.Lock()
    leases_done = 0
    done_lock = threading.Lock()
    occupied: set = set()
    occ_lock = threading.Lock()
    double_issue = threading.Event()

    N_THREADS = 16
    LEASES_EACH = 8

    def worker():
        nonlocal live, peak, leases_done
        for _ in range(LEASES_EACH):
            with pool.lease(timeout=5.0) as conn:
                cid = conn.use()
                with occ_lock:
                    if cid in occupied:
                        double_issue.set()
                    occupied.add(cid)
                with live_lock:
                    live += 1
                    if live > peak:
                        peak = live
                time.sleep(0.001)
                with live_lock:
                    live -= 1
                with occ_lock:
                    occupied.discard(cid)
            with done_lock:
                leases_done += 1

    threads = [threading.Thread(target=worker) for _ in range(N_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # INVARIANTS after all threads finished
    assert not double_issue.is_set(), "connection leased to two threads at once"
    assert peak <= SIZE, f"over-issued: peak {peak} > {SIZE}"
    assert peak >= 1
    assert leases_done == N_THREADS * LEASES_EACH, "a lease was lost"
    assert pool.in_use() == 0, "leaked lease"
    assert pool.available() == pool.total()
    assert pool.total() <= SIZE
    assert pool.available() + pool.in_use() == pool.total()

    # timeout path
    small = _RefPool(1)
    held = small.acquire()
    assert held is not None
    t0 = time.monotonic()
    assert small.acquire(timeout=0.05) is None
    assert time.monotonic() - t0 >= 0.05
    small.release(held)
    assert small.acquire(timeout=0.05) is not None

    # broken-connection replacement
    rep = _RefPool(1)
    c = rep.acquire()
    old = c.id
    c.break_it()
    rep.release(c)
    fresh = rep.acquire()
    assert fresh.is_valid() and fresh.id != old
    rep.release(fresh)

    # lease() releases on exception
    guard = _RefPool(1)
    try:
        with guard.lease() as conn:
            conn.use()
            raise ValueError("boom")
    except ValueError:
        pass
    assert guard.acquire(timeout=0.5) is not None, "lease leaked on exception"


if __name__ == "__main__":
    tests()
    print("All tests passed.")
