"""
Machine Coding Exercise — Day 81: Read-Write Lock + Config Registry
Time limit: 90 minutes

Asked (in various forms) at: Google, Uber, Databricks, and HFT firms
(Optiver, IMC, Jane Street) for read-mostly config / market-data caches.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement a ReadWriteLock from scratch on a threading.Condition: many readers
may hold it at once (shared), or one writer alone (exclusive), never both. Give
it read_lock()/write_lock() context managers. Then build a ConfigRegistry (a
read-mostly key/value store) that uses it: reads share, writes are exclusive.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. ReadWriteLock: acquire_read/release_read, acquire_write/release_write, plus
   read_lock()/write_lock() context managers. Not reentrant (documented).
2. Concurrent readers; exclusive writer.
3. WRITER PREFERENCE to avoid writer starvation: once a writer is waiting, new
   readers block and queue behind it.
4. ConfigRegistry on top: get(key, default) / snapshot() take the read lock;
   set(key, value) / update(mapping) take the write lock. update() is atomic
   across keys (readers see all or none).

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- All lock bookkeeping (reader count, writer flag, waiting-writer count) is
  guarded by ONE Condition; wait in while-loops; notify_all on state changes.
- INVARIANTS: a writer never overlaps any reader or writer (mutual exclusion);
  readers see only committed whole values (no torn reads); a reader stream can't
  starve a waiting writer; program terminates.

-----------------------------------------------------------------------------
EXTENSION (after core works)
-----------------------------------------------------------------------------
Add try_acquire_write(timeout) that returns True if the write lock is acquired
within the timeout, else False (no hang). (Or sketch a read->write upgrade and
explain why a naive upgrade can self-deadlock.)

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Correctness under contention (last value wins, no torn reads) | no data races
(all _data via the RW-lock; bookkeeping under the Condition; while-predicates) |
NO DEADLOCK (single internal lock; notify_all; no starvation) | class design
(mechanism vs use split; context managers) | cleanliness.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why must a reader/writer wait in a `while predicate: cond.wait()` loop
    rather than a plain `if`?
Q2. What is writer starvation, and how does writer preference fix it? What does
    it cost?
Q3. Why does release (of the last reader, or of a writer) call notify_all
    instead of notify?
Q4. Why can this ReadWriteLock never deadlock, despite readers and writers both
    blocking?
Q5. Why does snapshot() copy the whole dict under the read lock instead of
    returning the live dict reference?

--- ANSWERS ---
A1. The predicate can be false again by the time the thread is scheduled after a
    notify (another thread won the race), and Condition permits spurious
    wakeups. A while re-checks the condition each wakeup; an `if` would proceed
    on a stale, no-longer-true condition — a race/correctness bug.
A2. Writer starvation: a continuous stream of overlapping readers keeps the lock
    in shared mode forever, so a writer never acquires it. Writer preference
    blocks NEW readers once a writer is waiting, so the active reader batch
    drains and the writer gets in — bounding its wait. Cost: slightly reduced
    read concurrency/throughput while writers are queued.
A3. Because both a waiting writer AND a batch of waiting readers may need to
    re-evaluate their predicates; notify would wake only one, possibly the wrong
    one (e.g. wake a reader that must still wait while the writer stays asleep),
    risking a stall. notify_all lets every waiter re-check and the correct
    one(s) proceed.
A4. It uses exactly ONE lock (inside the Condition); a single lock cannot form a
    lock-ordering cycle. Threads only block via cond.wait and are always
    notify_all'd when a reader leaves or a writer exits, guaranteeing progress.
A5. To give a consistent, immutable view. If it returned the live dict, a
    concurrent writer could mutate it after the read lock is released, and the
    caller would observe a torn/half-updated map. A copy under the read lock is
    frozen at a committed instant.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import random
import threading
from contextlib import contextmanager
from typing import Any, Optional


class ReadWriteLock:
    def __init__(self):
        # TODO(you): a Condition + reader count + writer-active flag +
        # waiting-writer count (all guarded by the Condition)
        raise NotImplementedError

    def acquire_read(self) -> None:
        # TODO(you): wait while a writer is active OR waiting; then readers += 1
        raise NotImplementedError

    def release_read(self) -> None:
        raise NotImplementedError

    def acquire_write(self) -> None:
        # TODO(you): waiting += 1; wait until no readers and no active writer;
        # set writer_active; decrement waiting
        raise NotImplementedError

    def release_write(self) -> None:
        raise NotImplementedError

    @contextmanager
    def read_lock(self):
        raise NotImplementedError

    @contextmanager
    def write_lock(self):
        raise NotImplementedError


class ConfigRegistry:
    def __init__(self, rwlock: Optional[ReadWriteLock] = None):
        # TODO(you): store the lock + an empty dict guarded by it
        raise NotImplementedError

    def get(self, key, default=None):
        raise NotImplementedError

    def snapshot(self):
        raise NotImplementedError

    def set(self, key, value):
        raise NotImplementedError

    def update(self, mapping):
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefRWLock:
    """Writer-preference read-write lock on one Condition."""

    def __init__(self):
        self._cond = threading.Condition()
        self._readers = 0
        self._writer_active = False
        self._writers_waiting = 0

    def acquire_read(self):
        with self._cond:
            while self._writer_active or self._writers_waiting > 0:
                self._cond.wait()
            self._readers += 1

    def release_read(self):
        with self._cond:
            self._readers -= 1
            if self._readers == 0:
                self._cond.notify_all()

    def acquire_write(self):
        with self._cond:
            self._writers_waiting += 1
            try:
                while self._readers > 0 or self._writer_active:
                    self._cond.wait()
                self._writer_active = True
            finally:
                self._writers_waiting -= 1

    def release_write(self):
        with self._cond:
            self._writer_active = False
            self._cond.notify_all()

    @contextmanager
    def read_lock(self):
        self.acquire_read()
        try:
            yield
        finally:
            self.release_read()

    @contextmanager
    def write_lock(self):
        self.acquire_write()
        try:
            yield
        finally:
            self.release_write()

    def try_acquire_write(self, timeout):
        with self._cond:
            self._writers_waiting += 1
            try:
                acquired = self._cond.wait_for(
                    lambda: not (self._readers > 0 or self._writer_active),
                    timeout=timeout)
                if acquired:
                    self._writer_active = True
                return acquired
            finally:
                self._writers_waiting -= 1
                if not self._writer_active:
                    self._cond.notify_all()


class _RefRegistry:
    def __init__(self, rwlock=None):
        self._lock = rwlock or _RefRWLock()
        self._data: dict[str, Any] = {}     # guarded by self._lock

    def get(self, key, default=None):
        with self._lock.read_lock():
            return self._data.get(key, default)

    def snapshot(self):
        with self._lock.read_lock():
            return dict(self._data)

    def set(self, key, value):
        with self._lock.write_lock():
            self._data[key] = value

    def update(self, mapping):
        with self._lock.write_lock():
            self._data.update(mapping)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # Single-thread sanity.
    r = _RefRegistry()
    r.set("k", 1)
    assert r.get("k") == 1
    assert r.get("nope", 9) == 9
    r.update({"a": 1, "b": 2})
    assert r.snapshot() == {"k": 1, "a": 1, "b": 2}

    # Concurrent readers + writer with a live mutual-exclusion monitor and a
    # torn-read check. Writer sets four keys to the same version atomically.
    violations = []

    class _Monitored(_RefRWLock):
        def acquire_read(self):
            super().acquire_read()
            with self._cond:
                if self._writer_active:
                    violations.append("reader saw writer")

        def acquire_write(self):
            super().acquire_write()
            with self._cond:
                if self._readers > 0:
                    violations.append("writer saw readers")

    lock = _Monitored()
    cfg = _RefRegistry(lock)
    cfg.update({"v": 0, "x": 0, "y": 0, "z": 0})

    num_writes, num_readers, reads_each = 500, 8, 3000
    torn = []
    barrier = threading.Barrier(1 + num_readers)

    def writer():
        barrier.wait()
        for version in range(1, num_writes + 1):
            cfg.update({"v": version, "x": version,
                        "y": version, "z": version})

    def reader():
        barrier.wait()
        for _ in range(reads_each):
            s = cfg.snapshot()
            if not (s["v"] == s["x"] == s["y"] == s["z"]):
                torn.append(str(s))

    ts = [threading.Thread(target=writer)]
    ts += [threading.Thread(target=reader) for _ in range(num_readers)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    assert not torn, f"torn reads: {torn[:3]}"
    assert not violations, f"mutual exclusion violated: {violations[:3]}"
    assert cfg.snapshot() == {"v": num_writes, "x": num_writes,
                              "y": num_writes, "z": num_writes}

    # No writer starvation: writer finishes under a reader flood.
    slock = _RefRWLock()
    scfg = _RefRegistry(slock)
    scfg.set("w", 0)
    stop = threading.Event()
    done = threading.Event()

    def flood():
        while not stop.is_set():
            scfg.get("w")

    def lone_writer():
        for i in range(1, 201):
            scfg.set("w", i)
        done.set()

    rs = [threading.Thread(target=flood) for _ in range(6)]
    w = threading.Thread(target=lone_writer)
    for t in rs:
        t.start()
    w.start()
    w.join()
    stop.set()
    for t in rs:
        t.join()
    assert done.is_set()
    assert scfg.get("w") == 200

    # EXTENSION: try_acquire_write(timeout).
    ext = _RefRWLock()
    ext.acquire_read()
    assert ext.try_acquire_write(timeout=0.05) is False   # reader held
    ext.release_read()
    assert ext.try_acquire_write(timeout=0.05) is True     # now free
    ext.release_write()


if __name__ == "__main__":
    tests()
    print("All tests passed.")
