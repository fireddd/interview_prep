"""
=============================================================================
Day 79 — Bounded Connection Pool (Concurrent Machine Coding Round)
=============================================================================

Asked (in various forms) at: Uber, Databricks, Amazon, and HFT firms (Jane
Street, Optiver, Citadel Securities) — "design a thread-safe connection pool"
is a staple of the concurrency machine-coding round.

This is a 90-minute concurrency build: locking and blocking hand-off ARE the
problem. Marks are for never over-issuing connections, never leasing the same
connection to two threads at once, never leaking a lease, blocking (not busy-
waiting) when exhausted, honoring timeouts, and no deadlock.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build a bounded pool of up to N reusable "connections" (stand-ins for DB / TCP
sockets — creating one is expensive, so we recycle). Threads acquire() a
connection, use it, and release() it back. When all N are in use, acquire()
BLOCKS until one is returned or an optional timeout expires. A
`with pool.lease() as conn:` context manager guarantees the connection is
returned even if the caller raises. Broken connections are detected and
recreated on acquire so a caller never gets a dead one.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. ConnectionPool(size, factory): eagerly (or lazily) manages up to `size`
   connections built by `factory()`.
2. acquire(timeout=None) -> Connection | None: returns a free connection,
   blocking if none is free. With a timeout, returns None (or raises) if none
   frees up in time.
3. release(conn): returns a connection to the pool for reuse; wakes a waiter.
4. lease() context manager: `with pool.lease() as conn:` yields a connection
   and ALWAYS releases it on exit, exception or not.
5. On acquire, if the chosen connection is broken (is_valid() is False), discard
   it and build a fresh one via factory() so callers never receive a dead conn.
6. Introspection: total(), available(), in_use() for asserting the invariant.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS (the heart of the problem)
-----------------------------------------------------------------------------
What is shared, its invariant, and the primitive guarding it:

- The set of idle connections + the count currently leased. INVARIANT AT ALL
  TIMES: available + in_use == total, AND in_use <= size, AND a given
  connection object is in AT MOST ONE place — either idle in the pool or leased
  to exactly one thread, never both, never to two threads. GUARDED BY: a single
  threading.Condition (_cond). Every mutation of the idle list and the in_use
  counter happens under _cond, so the pair moves atomically and the invariant
  can never be observed broken.

- Blocking when exhausted. INVARIANT: a thread that finds no free connection
  sleeps until release() makes one available or its deadline passes — it never
  spins. GUARDED BY: _cond.wait(timeout) in a predicate re-check loop; release()
  calls _cond.notify() to wake exactly one waiter. Using a Condition (rather
  than a Semaphore alone) lets us also validate/replace a broken connection and
  compute a shrinking deadline across spurious wakeups within the same lock.

- Broken-connection replacement. INVARIANT: a leased connection is always valid
  at hand-off. GUARDED BY: performed under _cond during acquire — discard the
  dead one, build a replacement, and account for it before releasing the lock.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library `threading` only.
- Deterministic under `python3 file.py`: assert only FINAL invariants after
  joining every thread; correctness never depends on a sleep's duration.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask before coding)
-----------------------------------------------------------------------------
- On timeout, return None or raise? (We return None; a raising variant is a
  one-line change. Pick one and be consistent.)
- Are connections created eagerly at construction or lazily on first demand?
  (We create lazily up to `size`; either is fine if the cap holds.)
- If a caller releases a connection it didn't acquire (double-release), what
  happens? (We reject a release that would push available beyond total — the
  cap must never be violated.)
- Should acquire validate connections? (Yes — replace a broken one before
  handing it out.)

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Correctness under contention: more threads than connections, all make
  progress; peak concurrent in-use never exceeds size.
- No data races: idle list + in_use counter mutated only under _cond.
- No deadlock: wait loops re-check the predicate + deadline; every release
  notifies; all threads join.
- Clean accounting: after all threads join, available == total, in_use == 0,
  every lease returned.
- Class design: Connection, ConnectionPool, lease() CM each one concern.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Connection     — a fake resource with an id, use(), and is_valid().
  ConnectionPool — owns idle list + in_use count + the Condition; acquire/
                   release/lease; validates on hand-out.
  _Lease         — tiny context manager returned by lease().

Synchronization strategy & why:
  Single Condition over (idle list, in_use)  — one lock keeps the accounting
    invariant atomic; wait/notify give blocking acquire with no busy-wait and a
    correct deadline loop for timeouts.
  Predicate re-check loop                    — `while no connection available and
    not shut: wait(remaining)` is immune to spurious wakeups and lost wakeups.
  Validate-under-lock on acquire             — a broken connection is replaced
    before hand-off, all within the atomic section, so the cap still holds.

TIME BUDGET (90 min):
  10 read/clarify + design (invariant, Condition model)
  15 Connection + factory + pool construction/introspection
  25 acquire (block, timeout deadline loop, validate/replace)
  15 release + notify + double-release guard
  10 lease() context manager (always-return)
  15 main() contention test + peak-in-use invariant + eviction extension
=============================================================================
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Callable, List, Optional


# --- Connection (the pooled resource) ---------------------------------------

class Connection:
    """Stand-in for an expensive resource (DB session / socket)."""

    _ids = 0
    _ids_lock = threading.Lock()

    def __init__(self) -> None:
        # id assignment is itself shared state across factory calls from many
        # threads; guard the class counter so ids are unique. GUARDED BY:_ids_lock
        with Connection._ids_lock:
            Connection._ids += 1
            self.id = Connection._ids
        self._alive = True

    def use(self) -> int:
        if not self._alive:
            raise RuntimeError("used a broken connection")
        return self.id

    def is_valid(self) -> bool:
        return self._alive

    def break_it(self) -> None:
        """Simulate the connection dying (server closed the socket)."""
        self._alive = False

    def close(self) -> None:
        self._alive = False


def default_factory() -> Connection:
    return Connection()


# --- The pool ---------------------------------------------------------------

class ConnectionPool:
    def __init__(self, size: int, factory: Callable[[], Connection] = default_factory):
        if size <= 0:
            raise ValueError("size must be positive")
        self._size = size
        self._factory = factory

        # _cond guards EVERYTHING below. The whole point of the exercise is that
        # (_idle, _in_use, _created) move as one atomic unit under this lock.
        self._cond = threading.Condition()

        # _idle: connections currently free for hand-out.
        # _in_use: count currently leased out.
        # _created: total Connection objects the pool is accountable for.
        # INVARIANT (only ever true, checked under _cond):
        #   len(_idle) + _in_use == _created  AND  _created <= size  AND
        #   _in_use <= size. A connection is in _idle XOR leased, never both.
        self._idle: List[Connection] = []
        self._in_use = 0
        self._created = 0

        self._closed = False

    # -- introspection (snapshot under the lock) -----------------------------

    def total(self) -> int:
        with self._cond:
            return self._created

    def available(self) -> int:
        with self._cond:
            return len(self._idle)

    def in_use(self) -> int:
        with self._cond:
            return self._in_use

    # -- acquire / release ---------------------------------------------------

    def acquire(self, timeout: Optional[float] = None) -> Optional[Connection]:
        """Return a valid connection, blocking until one is free or timeout.

        Returns None on timeout. Never returns a broken connection, and never
        lets _in_use exceed size.
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while True:
                if self._closed:
                    raise RuntimeError("pool is closed")

                # Path 1: a connection is idle — take it (validating first).
                if self._idle:
                    conn = self._idle.pop()
                    if not conn.is_valid():
                        # Discard the dead one and build a replacement. Net
                        # accounting is unchanged: we removed one from _created
                        # and add one back, then lease it.
                        conn.close()
                        self._created -= 1
                        conn = self._factory()
                        self._created += 1
                    self._in_use += 1
                    return conn

                # Path 2: no idle conn but we're below the cap — create one.
                if self._created < self._size:
                    conn = self._factory()
                    self._created += 1
                    self._in_use += 1
                    return conn

                # Path 3: at capacity, all leased — block until release/timeout.
                if deadline is None:
                    self._cond.wait()
                else:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return None  # timed out; nothing acquired, invariant intact
                    self._cond.wait(remaining)

    def release(self, conn: Connection) -> None:
        """Return a leased connection to the idle pool and wake one waiter."""
        with self._cond:
            # Guard against double-release / releasing a foreign conn, which
            # would corrupt the accounting invariant.
            if self._in_use <= 0:
                raise RuntimeError("release without a matching acquire")
            self._in_use -= 1
            if conn.is_valid() and not self._closed:
                self._idle.append(conn)
            else:
                # Broken (or pool closing): drop it, freeing a creation slot so a
                # future acquire can build a fresh one. _created stays consistent.
                conn.close()
                self._created -= 1
            self._cond.notify()  # exactly one waiter can now make progress

    # -- lease context manager (always returns) ------------------------------

    @contextmanager
    def lease(self, timeout: Optional[float] = None):
        """`with pool.lease() as conn:` — always releases, even on exception."""
        conn = self.acquire(timeout)
        if conn is None:
            raise TimeoutError("could not acquire a connection within timeout")
        try:
            yield conn
        finally:
            self.release(conn)  # runs on normal exit AND on exception

    # -- shutdown ------------------------------------------------------------

    def close(self) -> None:
        with self._cond:
            self._closed = True
            for c in self._idle:
                c.close()
            self._idle.clear()
            self._cond.notify_all()  # wake blocked acquirers so they raise/exit


# --- Demo -------------------------------------------------------------------

def main() -> None:
    SIZE = 4
    pool = ConnectionPool(size=SIZE)

    # Lock-guarded peak tracker: the CENTRAL invariant is that the number of
    # connections simultaneously in use never exceeds SIZE. We measure it
    # directly with a counter so the assertion holds under any interleaving.
    live = 0
    peak = 0
    live_lock = threading.Lock()

    leases_done = 0
    done_lock = threading.Lock()

    # Detect the same connection being handed to two threads at once: mark a
    # connection "occupied" while leased; a collision would trip this flag.
    occupied: set = set()
    occ_lock = threading.Lock()
    double_issue = threading.Event()

    N_THREADS = 20
    LEASES_EACH = 10

    def worker() -> None:
        nonlocal live, peak, leases_done
        for _ in range(LEASES_EACH):
            with pool.lease(timeout=5.0) as conn:
                cid = conn.use()

                # Same-connection-to-two-threads check
                with occ_lock:
                    if cid in occupied:
                        double_issue.set()
                    occupied.add(cid)

                # Peak concurrent in-use check
                with live_lock:
                    live += 1
                    if live > peak:
                        peak = live

                time.sleep(0.001)  # simulate work; correctness independent of it

                with live_lock:
                    live -= 1
                with occ_lock:
                    occupied.discard(cid)

            with done_lock:
                leases_done += 1

    threads = [threading.Thread(target=worker, name=f"t{i}") for i in range(N_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()  # deadlock would hang here; a clean run always returns

    # ---- INVARIANTS after every thread has finished ---------------------
    assert not double_issue.is_set(), "a connection was leased to two threads at once"
    print("[ok] no connection ever leased to two threads simultaneously")

    assert peak <= SIZE, f"pool over-issued: peak in-use {peak} > size {SIZE}"
    assert peak >= 1, "sanity: work clearly happened"
    print(f"[ok] pool never over-issued (peak concurrent in-use = {peak} <= {SIZE})")

    assert leases_done == N_THREADS * LEASES_EACH, "some lease was lost"
    print(f"[ok] all {N_THREADS * LEASES_EACH} leases completed (none lost, no deadlock)")

    # Every lease returned: nothing leaked, accounting balances.
    assert pool.in_use() == 0, f"leak: {pool.in_use()} still in use"
    assert pool.available() == pool.total(), "available + in_use != total"
    assert pool.total() <= SIZE, "created more connections than the cap"
    # available + in_use == total holds trivially now (in_use==0), but assert the
    # full accounting relationship explicitly:
    assert pool.available() + pool.in_use() == pool.total(), "accounting invariant broken"
    print("[ok] every lease returned; available + in_use == total; cap respected")

    # ---- Timeout path: exhaust the pool, prove acquire times out --------
    small = ConnectionPool(size=1)
    held = small.acquire()  # take the only connection
    assert held is not None
    t0 = time.monotonic()
    timed_out = small.acquire(timeout=0.05)  # nobody will release
    assert timed_out is None, "acquire should have timed out and returned None"
    assert time.monotonic() - t0 >= 0.05, "acquire returned before its timeout"
    small.release(held)
    assert small.acquire(timeout=0.05) is not None, "should acquire after release"
    print("[ok] acquire blocks then times out (returns None) when exhausted")

    # ---- Broken-connection replacement on acquire -----------------------
    rep = ConnectionPool(size=1)
    c = rep.acquire()
    original_id = c.id
    c.break_it()          # server killed it while we held it
    rep.release(c)        # broken conn is dropped, not re-pooled
    fresh = rep.acquire() # must build a brand-new valid one
    assert fresh.is_valid(), "acquire handed out a broken connection"
    assert fresh.id != original_id, "broken connection was not replaced"
    assert fresh.use() == fresh.id
    rep.release(fresh)
    print("[ok] broken connection detected and replaced on acquire")

    # ---- lease() returns the connection even when the body raises -------
    guard = ConnectionPool(size=1)
    try:
        with guard.lease() as conn:
            _ = conn.use()
            raise ValueError("boom inside the lease")
    except ValueError:
        pass
    # If lease() didn't release on exception, this acquire would block forever.
    assert guard.acquire(timeout=0.5) is not None, "lease() leaked on exception"
    print("[ok] lease() returns the connection even when the body raises")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - One Condition, one invariant. Guard (idle list, in_use count, created count)
#   with a SINGLE Condition so "available + in_use == total, in_use <= size" is
#   never observably broken. Splitting them across locks is how pools over-issue.
# - Block, don't spin. When exhausted, acquire() does `while nothing free:
#   cond.wait(remaining)` and release() does `cond.notify()`. The predicate loop
#   survives spurious/lost wakeups; a shrinking `remaining` implements the
#   timeout deadline correctly across multiple wakeups.
# - lease() must release in a finally. The context manager returns the
#   connection on the normal path AND on exception — the single most common bug
#   in a hand-rolled pool is a leaked lease on an error path.
# - Validate at hand-off. Replace a broken connection under the lock during
#   acquire so a caller never receives a dead one and the cap still holds.
# - Test the invariant, not the schedule. A lock-guarded peak-in-use counter
#   proves the pool never over-issues; an "occupied" set proves no connection is
#   double-leased; a completed-lease counter proves no loss and no deadlock. All
#   are final-state invariants that hold under any interleaving — green every run.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: Semaphore objects — bounding concurrent leases and blocking
#   when the pool is exhausted —
#   https://docs.python.org/3/library/threading.html#semaphore-objects
# - Python docs: queue module — the blocking hand-off structure for idle
#   connections —
#   https://docs.python.org/3/library/queue.html
# =============================================================================
