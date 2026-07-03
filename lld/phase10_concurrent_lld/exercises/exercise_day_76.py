"""
Machine Coding Exercise — Day 76: Thread-Safe Bounded Blocking Queue
Time limit: 90 minutes

Asked (in various forms) at: Optiver, IMC, Uber, Amazon.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build `BoundedBlockingQueue(capacity)`: a fixed-capacity FIFO queue that hands
items from many producer threads to many consumer threads.
  - put(item)            blocks while the queue is FULL, then enqueues.
  - get()                blocks while the queue is EMPTY, then dequeues+returns.
  - put(item, timeout=t) returns True on success, False if still full after t.
  - get(timeout=t)       returns (True, item) on success, (False, None) on
                         timeout.
Implement the wait/notify YOURSELF with one mutex + two condition variables.
Do NOT wrap queue.Queue — that is the whole exercise.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. capacity fixed at construction (> 0); FIFO order.
2. put blocks while full; get blocks while empty; each is released by the
   counterpart operation.
3. optional timeout on both, reporting success/failure instead of hanging.
4. size()/__len__ for observability.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- INVARIANT 0 <= size <= capacity at all times; buffer + size touched ONLY
  under the lock.
- Every successful put() is get() exactly once — no loss, no duplication.
- One mutex; two Conditions on that mutex (_not_full for producers, _not_empty
  for consumers). Re-check predicates in a WHILE loop (spurious/stolen wakeups).
- No busy-wait; block on the condition. Always terminates (no deadlock).

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add close(): reject further put()s (raise QueueClosed) and wake EVERY blocked
waiter — producers get rejected, consumers drain remaining items then get
(False, None). Prove no thread is left stranded.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Correctness under contention (zero loss/dup) | no data races (lock discipline)
| no deadlock / no lost wakeups (while-loop predicate, opposite-side notify) |
class design (queue owns its lock+conditions) | cleanliness (with-lock, no spin).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why must the size check and the buffer mutation live under the SAME lock,
    in one critical section?
Q2. Why re-check the predicate in a `while` loop instead of an `if` after
    wait() returns?
Q3. Why two condition variables sharing one lock, rather than a single
    condition, or two separate locks?
Q4. When a put() succeeds, which condition do you notify, and why notify() one
    waiter rather than notify_all()?
Q5. On close(), why notify_all() on BOTH conditions?

--- ANSWERS ---
A1. Otherwise the check and the act race: two producers could each read
    size < capacity, then both append, blowing past capacity. One lock makes
    "test-then-act" atomic, preserving 0 <= size <= capacity.
A2. wait() can return without the predicate holding — a spurious wakeup, or
    another thread grabbed the freed slot/item first (a stolen wakeup). The
    while-loop simply parks the thread again; an `if` would proceed on a false
    premise (append into a full buffer / pop from empty).
A3. The emptiness test and the buffer mutation must be atomic together, so both
    conditions must share the ONE lock guarding the buffer. Two separate wait
    queues (full vs empty) let a producer wake a consumer specifically, instead
    of a single condition waking everyone (thundering herd) or two locks
    breaking atomicity.
A4. Notify _not_empty (the consumer side). One put creates exactly one item =
    one unit of progress, so waking a single consumer suffices; notify_all
    would wake many consumers to fight over one item (thundering herd).
A5. close() is a global state change that concerns every parked thread: each
    blocked producer must wake to see it is rejected, and each blocked consumer
    must wake to re-evaluate and leave once drained. Only notify_all guarantees
    none is stranded.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, Optional, Tuple


class QueueClosed(Exception):
    """Raised by put() after close()."""


class BoundedBlockingQueue:
    def __init__(self, capacity: int):
        # TODO(you): validate capacity; create one Lock, two Conditions on it,
        # the buffer (deque), and a closed flag.
        raise NotImplementedError

    def __len__(self) -> int:
        # TODO(you): return current size under the lock.
        raise NotImplementedError

    def put(self, item: Any, timeout: Optional[float] = None) -> bool:
        # TODO(you): block while full (while-loop predicate + optional deadline),
        # append, notify the consumer condition; True on success, False on
        # timeout, raise QueueClosed if closed.
        raise NotImplementedError

    def get(self, timeout: Optional[float] = None) -> Tuple[bool, Any]:
        # TODO(you): block while empty (while-loop + optional deadline), popleft,
        # notify the producer condition; (True, item) or (False, None) on
        # timeout/closed-and-drained.
        raise NotImplementedError

    def close(self) -> None:
        # TODO(you): set closed, notify_all on BOTH conditions.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefQueueClosed(Exception):
    pass


class _RefBoundedBlockingQueue:
    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._lock = threading.Lock()           # guards buffer + size + closed
        self._not_full = threading.Condition(self._lock)
        self._not_empty = threading.Condition(self._lock)
        self._buffer: deque[Any] = deque()      # INVARIANT 0<=len<=capacity
        self._closed = False

    def __len__(self) -> int:
        with self._lock:
            return len(self._buffer)

    def put(self, item: Any, timeout: Optional[float] = None) -> bool:
        with self._not_full:
            deadline = None if timeout is None else time.monotonic() + timeout
            while len(self._buffer) >= self._capacity and not self._closed:
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return False
                self._not_full.wait(remaining)
            if self._closed:
                raise _RefQueueClosed("put() on a closed queue")
            self._buffer.append(item)
            self._not_empty.notify()            # wake ONE consumer
            return True

    def get(self, timeout: Optional[float] = None) -> Tuple[bool, Any]:
        with self._not_empty:
            deadline = None if timeout is None else time.monotonic() + timeout
            while not self._buffer:
                if self._closed:
                    return (False, None)        # closed and drained
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return (False, None)
                self._not_empty.wait(remaining)
            item = self._buffer.popleft()
            self._not_full.notify()             # wake ONE producer
            return (True, item)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._not_full.notify_all()
            self._not_empty.notify_all()


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # ---- put blocks on full, released by a get (assert on outcome) --------
    q = _RefBoundedBlockingQueue(1)
    q.put("first")
    released = threading.Event()

    def slow_put() -> None:
        q.put("second")     # blocks until slot frees
        released.set()

    t = threading.Thread(target=slow_put)
    t.start()
    try:
        ok, item = q.get()
        assert ok and item == "first"
        t.join(timeout=5)
        assert released.is_set()
        ok, item = q.get()
        assert ok and item == "second"
        assert len(q) == 0
    finally:
        t.join()

    # ---- timeouts report failure, never hang ------------------------------
    full = _RefBoundedBlockingQueue(1)
    full.put("x")
    assert full.put("y", timeout=0.05) is False
    empty = _RefBoundedBlockingQueue(1)
    assert empty.get(timeout=0.05) == (False, None)

    # ---- N producers + M consumers: zero loss/dup on final state ----------
    n_prod, m_cons, per = 6, 4, 1000
    total = n_prod * per
    bq = _RefBoundedBlockingQueue(8)
    expected_sum = sum(p * per + i for p in range(n_prod) for i in range(per))
    counts = [0] * m_cons
    sums = [0] * m_cons
    POISON = object()

    def producer(pid: int) -> None:
        for i in range(per):
            bq.put(pid * per + i)

    def consumer(cid: int) -> None:
        while True:
            ok, item = bq.get()
            if not ok or item is POISON:
                return
            counts[cid] += 1
            sums[cid] += item

    prods = [threading.Thread(target=producer, args=(p,)) for p in range(n_prod)]
    cons = [threading.Thread(target=consumer, args=(c,)) for c in range(m_cons)]
    for th in prods + cons:
        th.start()
    try:
        for th in prods:
            th.join()
        for _ in range(m_cons):
            bq.put(POISON)
        for th in cons:
            th.join()
    finally:
        bq.close()
        for th in prods + cons:
            th.join()
    assert sum(counts) == total
    assert sum(sums) == expected_sum
    assert len(bq) == 0

    # ---- close() unblocks a blocked producer and consumer -----------------
    cq = _RefBoundedBlockingQueue(1)
    cq.put("x")
    rejected = threading.Event()

    def blocked_producer() -> None:
        try:
            cq.put("y")
        except _RefQueueClosed:
            rejected.set()

    eq = _RefBoundedBlockingQueue(1)
    woken = threading.Event()

    def blocked_consumer() -> None:
        ok, _ = eq.get()
        if not ok:
            woken.set()

    tp = threading.Thread(target=blocked_producer)
    tc = threading.Thread(target=blocked_consumer)
    tp.start()
    tc.start()
    try:
        cq.close()
        eq.close()
        tp.join(timeout=5)
        tc.join(timeout=5)
        assert rejected.is_set()
        assert woken.is_set()
    finally:
        tp.join()
        tc.join()


if __name__ == "__main__":
    tests()
    print("All tests passed.")
