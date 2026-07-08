"""
=============================================================================
Day 76 — Thread-Safe Bounded Blocking Queue (Concurrent Machine Coding Round)
=============================================================================

Asked (in various forms) at: Optiver, IMC, Uber, Amazon.

This is THE canonical concurrency LLD. It is a 90-minute machine-coding round
where the *locking* is the whole point: you must build a fixed-capacity queue
that safely hands items from N producer threads to M consumer threads, blocking
producers when it is full and consumers when it is empty — and you must wire the
wait/notify yourself with a mutex + condition variables, NOT lean on
`queue.Queue`.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Implement `BoundedBlockingQueue(capacity)` supporting:
  - put(item)            : block while the queue is FULL, then enqueue.
  - get()                : block while the queue is EMPTY, then dequeue+return.
  - put(item, timeout=t) : block at most t seconds; return True on success,
                           False if it timed out still full.
  - get(timeout=t)       : block at most t seconds; return (True, item) on
                           success, (False, None) on timeout.
It must be safe under many concurrent producers and consumers, lose no items,
duplicate no items, and never deadlock.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Fixed capacity fixed at construction (capacity > 0).
2. put() blocks the calling thread while size == capacity; wakes and enqueues
   as soon as space appears.
3. get() blocks the calling thread while size == 0; wakes and dequeues as soon
   as an item appears.
4. Optional timeout on both put() and get(), reporting success/failure rather
   than blocking forever.
5. FIFO order for items (a queue, not a stack).
6. size() / __len__ for observability.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- INVARIANT: at all observable moments, 0 <= size <= capacity. No producer ever
  writes into a full buffer; no consumer ever reads from an empty buffer.
- CONSERVATION: every item that is successfully put() is get() exactly once —
  no loss, no duplication — across any interleaving of threads.
- SHARED STATE and its guard:
    * `_buffer` (the deque) and its implied `size` are BOTH guarded by the
      single mutex `_lock`. Never touched outside `with self._lock`.
    * two Conditions share that one lock:
        `_not_full`  — producers wait on it; signalled after a get() frees a slot.
        `_not_empty` — consumers wait on it; signalled after a put() adds an item.
  Using ONE lock for both conditions is what makes the size checks and the
  buffer mutation a single atomic critical section.
- Waiters MUST re-check the predicate in a `while` loop (guard against spurious
  wakeups and the lost-wakeup / thundering-herd races), never a bare `if`.
- No busy-waiting / spin loops; block on the condition, releasing the lock.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only (`threading`, `collections`).
- Do NOT wrap `queue.Queue` — implement the wait/notify by hand; that is the
  skill under test.
- No input(); runs unattended; deterministic final-state assertions only.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- One lock with two conditions, or two locks? (One lock: the emptiness and the
  buffer mutation must be atomic together, so they share a lock.)
- notify() one waiter or notify_all()? (notify() the *opposite* side's
  condition — a put wakes one consumer, a get wakes one producer — which is
  enough and avoids a thundering herd. On close() we notify_all.)
- Should put() into a full queue with timeout=0 fail immediately? (Yes: a
  non-positive timeout means "try once, don't block".)
- What happens to blocked threads when the queue is closed? (They wake up and
  see the closed flag; producers get a rejection, consumers drain remaining
  items then get a sentinel/failure.)

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Correctness under contention: N producers + M consumers move a known total
  with zero loss/dup (asserted on final counts).
- No data races: buffer + size only ever touched under the lock.
- No deadlock / no lost wakeups: while-loop predicate re-check; opposite-side
  notify; program always terminates.
- Class design: queue owns its lock+conditions; callers never see them.
- Cleanliness: `with lock` everywhere, no spin loops, no dead code.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  BoundedBlockingQueue — owns `_buffer` (deque), `_capacity`, one `_lock`,
                         and two Conditions built on that lock: `_not_full`,
                         `_not_empty`.

Synchronization strategy & why:
  A single mutex serializes every read/write of the buffer, so the size test
  and the enqueue/dequeue happen atomically — the classic monitor pattern.
  Two condition variables let the two *reasons* to wait (full vs empty) each
  have their own wait queue, so a producer waking a consumer never wakes
  another producer. Predicates are re-checked in `while` loops so a spurious
  or stolen wakeup just goes back to sleep — this is what defeats lost wakeups.

Why not queue.Queue: it already does all this; the interview is to prove you
can build the monitor yourself.

TIME BUDGET (90 min):
  10 read/clarify + design the monitor
  25 put/get blocking (mutex + two conditions + while-loop predicates)
  20 timeouts (Condition.wait(timeout) + deadline bookkeeping)
  15 close()/drain() live extension (wake all waiters, reject further puts)
  20 main(): N producers + M consumers, conservation asserts, timeout tests
=============================================================================
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, Optional, Tuple


class QueueClosed(Exception):
    """Raised by put() (and get() on an empty+closed queue) after close()."""


class BoundedBlockingQueue:
    """A fixed-capacity FIFO queue that blocks producers when full and
    consumers when empty, using one mutex and two condition variables."""

    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity

        # _lock guards EVERYTHING below. _buffer and its length (the "size")
        # are only ever read or mutated while holding _lock.
        self._lock = threading.Lock()

        # Two conditions share the one lock. Producers park on _not_full;
        # consumers park on _not_empty. Sharing the lock is what makes
        # "test the size AND mutate the buffer" a single atomic step.
        self._not_full = threading.Condition(self._lock)
        self._not_empty = threading.Condition(self._lock)

        # INVARIANT: 0 <= len(_buffer) <= _capacity at every point where the
        # lock is not held. Guarded by _lock.
        self._buffer: deque[Any] = deque()

        # Guarded by _lock. Once True, no further puts are accepted; blocked
        # waiters are woken so they can observe it.
        self._closed = False

    # -- observability -------------------------------------------------------

    def __len__(self) -> int:
        with self._lock:
            return len(self._buffer)

    def size(self) -> int:
        return len(self)

    @property
    def capacity(self) -> int:
        return self._capacity

    # -- producer side -------------------------------------------------------

    def put(self, item: Any, timeout: Optional[float] = None) -> bool:
        """Enqueue item, blocking while full. Returns True on success, False on
        timeout. Raises QueueClosed if the queue is (or becomes) closed."""
        with self._not_full:  # acquires _lock
            deadline = None if timeout is None else time.monotonic() + timeout
            # WHILE (not if): re-check after every wakeup to defeat spurious
            # and stolen wakeups — the slot we were woken for may be gone.
            while len(self._buffer) >= self._capacity and not self._closed:
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return False  # timed out still full
                self._not_full.wait(remaining)
            if self._closed:
                raise QueueClosed("put() on a closed queue")
            self._buffer.append(item)
            # A slot became occupied: wake exactly one waiting consumer.
            self._not_empty.notify()
            return True

    # -- consumer side -------------------------------------------------------

    def get(self, timeout: Optional[float] = None) -> Tuple[bool, Any]:
        """Dequeue and return (True, item), blocking while empty. Returns
        (False, None) on timeout. After close(), drains remaining items, then
        returns (False, None) once empty (never blocks on a closed queue)."""
        with self._not_empty:  # acquires _lock
            deadline = None if timeout is None else time.monotonic() + timeout
            while not self._buffer:
                if self._closed:
                    return (False, None)  # closed and drained
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return (False, None)  # timed out still empty
                self._not_empty.wait(remaining)
            item = self._buffer.popleft()
            # A slot was freed: wake exactly one waiting producer.
            self._not_full.notify()
            return (True, item)

    # -- live extension: close()/drain() ------------------------------------

    def close(self) -> None:
        """Reject further puts and wake ALL blocked waiters so none is stranded.
        Consumers may still drain already-enqueued items."""
        with self._lock:
            self._closed = True
            # notify_all on BOTH conditions: every parked producer must learn it
            # is rejected, every parked consumer must re-evaluate and leave.
            self._not_full.notify_all()
            self._not_empty.notify_all()


# --- Demo -------------------------------------------------------------------

def _run_producers_consumers() -> None:
    """N producers each push ITEMS_PER items; M consumers drain until they see
    a per-consumer number of poison pills. Assert conservation on final state."""
    capacity = 8
    n_producers = 6
    m_consumers = 4
    items_per = 1000
    total = n_producers * items_per

    q = BoundedBlockingQueue(capacity)

    produced_sum = 0
    for p in range(n_producers):
        for i in range(items_per):
            produced_sum += (p * items_per + i)

    # Consumers accumulate into per-thread locals, merged after join — so the
    # merge itself needs no lock (each thread owns its dict slot).
    consumed_counts = [0] * m_consumers
    consumed_sums = [0] * m_consumers
    POISON = object()

    def producer(pid: int) -> None:
        for i in range(items_per):
            q.put(pid * items_per + i)

    def consumer(cid: int) -> None:
        while True:
            ok, item = q.get()
            if not ok:
                return
            if item is POISON:
                return
            consumed_counts[cid] += 1
            consumed_sums[cid] += item

    producers = [threading.Thread(target=producer, args=(p,))
                 for p in range(n_producers)]
    consumers = [threading.Thread(target=consumer, args=(c,))
                 for c in range(m_consumers)]

    for t in producers + consumers:
        t.start()
    try:
        # Wait for all producers to finish, THEN inject one poison per consumer
        # so each consumer terminates after the real items are drained.
        for t in producers:
            t.join()
        for _ in range(m_consumers):
            q.put(POISON)
        for t in consumers:
            t.join()
    finally:
        # Even if something above raised, make sure no thread is left blocked.
        q.close()
        for t in producers + consumers:
            t.join()

    # ---- FINAL-STATE INVARIANTS (hold under any interleaving) -----------
    assert sum(consumed_counts) == total, (
        f"item count mismatch: {sum(consumed_counts)} != {total}")
    assert sum(consumed_sums) == produced_sum, (
        "item value sum mismatch: some item lost or duplicated")
    assert len(q) == 0, f"queue not empty at end: size={len(q)}"
    print(f"[ok] {n_producers} producers x {items_per} -> "
          f"{m_consumers} consumers: {total} items, zero loss/dup")


def _test_blocking_full_and_empty() -> None:
    """put() must block on a full queue and get() on an empty one; the
    counterpart operation unblocks it. We assert on outcomes, not timing."""
    q = BoundedBlockingQueue(capacity=1)
    q.put("first")  # queue now full
    assert len(q) == 1

    unblocked = threading.Event()

    def slow_put() -> None:
        q.put("second")   # must block until the consumer frees a slot
        unblocked.set()

    t = threading.Thread(target=slow_put)
    t.start()
    try:
        # Consuming frees the slot, which must release the blocked producer.
        ok, item = q.get()
        assert ok and item == "first"
        t.join(timeout=5)
        assert unblocked.is_set(), "producer stayed blocked after slot freed"
        ok, item = q.get()
        assert ok and item == "second"
        assert len(q) == 0
    finally:
        t.join()
    print("[ok] put blocks on full, released by a get")


def _test_timeouts() -> None:
    """Timeout paths report failure instead of blocking forever."""
    full = BoundedBlockingQueue(capacity=1)
    full.put("x")
    assert full.put("y", timeout=0.05) is False   # still full -> timeout
    assert len(full) == 1

    empty = BoundedBlockingQueue(capacity=1)
    ok, item = empty.get(timeout=0.05)            # still empty -> timeout
    assert ok is False and item is None
    print("[ok] put/get timeouts report failure, never hang")


def _test_close_unblocks_waiters() -> None:
    """close() must wake every blocked waiter: a producer blocked on full gets
    QueueClosed; a consumer blocked on empty gets (False, None)."""
    # Producer blocked on a full queue.
    full = BoundedBlockingQueue(capacity=1)
    full.put("x")
    prod_rejected = threading.Event()

    def blocked_producer() -> None:
        try:
            full.put("y")            # blocks: queue is full
        except QueueClosed:
            prod_rejected.set()

    tp = threading.Thread(target=blocked_producer)
    tp.start()
    # Consumer blocked on an empty queue.
    empty = BoundedBlockingQueue(capacity=1)
    cons_woken = threading.Event()

    def blocked_consumer() -> None:
        ok, _ = empty.get()          # blocks: queue is empty
        if not ok:
            cons_woken.set()

    tc = threading.Thread(target=blocked_consumer)
    tc.start()
    try:
        full.close()
        empty.close()
        tp.join(timeout=5)
        tc.join(timeout=5)
        assert prod_rejected.is_set(), "producer not woken/rejected by close()"
        assert cons_woken.is_set(), "consumer not woken by close()"
        # Further puts on a closed queue are rejected.
        try:
            full.put("z")
            raise AssertionError("put on closed queue should raise")
        except QueueClosed:
            pass
    finally:
        tp.join()
        tc.join()
    print("[ok] close() unblocks all waiters and rejects further puts")


def main() -> None:
    _test_blocking_full_and_empty()
    _test_timeouts()
    _run_producers_consumers()
    _test_close_unblocks_waiters()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - One mutex, two conditions is the monitor pattern for a bounded queue. The
#   single lock makes "check the size AND mutate the buffer" one atomic step;
#   the two conditions give producers and consumers separate wait queues so a
#   producer's notify wakes a consumer, never a sibling producer.
# - ALWAYS re-check the predicate in a `while`, never an `if`. A woken thread
#   may find the condition already stolen by another thread (or woken
#   spuriously); the while-loop just parks it again — this is what kills the
#   lost-wakeup and thundering-herd bugs.
# - notify() the OPPOSITE side (put -> _not_empty, get -> _not_full) and only
#   one waiter, since each op creates exactly one unit of progress. Use
#   notify_all only for a state change that concerns everyone, like close().
# - Timeouts are a deadline the loop recomputes each pass; Condition.wait(t)
#   returns early on notify or after t, and the loop decides success/failure —
#   never a busy spin.
# - Test the INVARIANT on final state after joining: total consumed == total
#   produced, value-sum matches, queue empty. Those hold under every
#   interleaving; timing/order does not, so never assert on it.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: Condition objects — wait/notify — the primitive that makes
#   a bounded blocking queue work —
#   https://docs.python.org/3/library/threading.html#condition-objects
# - Python docs: queue module — the stdlib thread-safe bounded queue your
#   build mirrors —
#   https://docs.python.org/3/library/queue.html
# =============================================================================
