"""
Exercise -- Day 68: Distributed Locking

Implement three distributed-locking primitives used in real systems:
1. DistributedLock   -- acquire/release with timeout and automatic expiry.
2. Fencing tokens    -- monotonically increasing tokens prevent stale holders.
3. Lock extension    -- renew a held lock so long-running work stays protected.

* Answer the 5 quiz questions, complete the 3 exercises (search for TODO).
* Run:  python exercise_day_47.py
"""

import threading, time, itertools, uuid
from typing import Optional

# ---------------------------------------------------------------------------
# QUIZ SECTION
# ---------------------------------------------------------------------------
# Q1. What does the Redis SETNX command do?
#     A) Sets a key unconditionally   B) Sets a key only if it does not exist
#     C) Sets a key and schedules deletion  D) Sets a key if value matches
#
# Q2. Why must a distributed lock have an expiry (TTL)?
#     A) To reduce memory on the lock server
#     B) To release the lock if the holder crashes or hangs
#     C) To allow multiple clients to hold the lock simultaneously
#     D) To make acquisition faster by skipping contention checks
#
# Q3. What problem do fencing tokens solve?
#     A) Speed up lock acquisition under high contention
#     B) Prevent a stale former holder from writing after a new holder acquires
#     C) Encrypt traffic between client and lock server
#     D) Eliminate the need for lock expiry
#
# Q4. Lock acquired at T=0 with 10s TTL. extend(8) called at T=7. Expiry?
#     A) T=10   B) T=15   C) T=17   D) T=18
#
# Q5. Which property is NOT required for a correct distributed lock?
#     A) Mutual exclusion   B) Deadlock freedom
#     C) Fairness (FIFO)    D) Fault tolerance
#
# ANSWERS: Q1:B  Q2:B  Q3:B  Q4:B  Q5:C

# ---------------------------------------------------------------------------
# SHARED LOCK STORE (provided -- do not modify)
# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

class LockStore:
    """Simulates a shared key-value store (like Redis) for lock state."""
    def __init__(self):
        self._mu = threading.Lock()
        self._data: dict[str, tuple[str, float]] = {}  # key -> (owner, deadline)

    def setnx(self, key: str, owner: str, ttl: float) -> bool:
        with self._mu:
            if key in self._data:
                if time.monotonic() < self._data[key][1]:
                    return False
            self._data[key] = (owner, time.monotonic() + ttl)
            return True

    def delete_if_owner(self, key: str, owner: str) -> bool:
        with self._mu:
            if key in self._data and self._data[key][0] == owner:
                del self._data[key]
                return True
            return False

    def extend_if_owner(self, key: str, owner: str, ttl: float) -> bool:
        with self._mu:
            if key in self._data and self._data[key][0] == owner:
                self._data[key] = (owner, time.monotonic() + ttl)
                return True
            return False

# ---------------------------------------------------------------------------
# EXERCISE 1 -- Distributed Lock
# ---------------------------------------------------------------------------
# Implement DistributedLock(store, name, ttl) with acquire(timeout), release().
#   - acquire: spin-wait up to *timeout* seconds trying SETNX.
#   - release: delete the key only if the stored value matches this holder.

def exercise_1_distributed_lock():
    pass  # TODO: implement DistributedLock class and demonstrate with threads

# ---------------------------------------------------------------------------
# EXERCISE 2 -- Fencing Tokens
# ---------------------------------------------------------------------------
# FencedLock.acquire(timeout) -> (bool, int token).  Token increases globally.
# FencedResource.write(token, value) accepts only if token >= max seen so far.

def exercise_2_fencing_tokens():
    pass  # TODO: implement FencedLock and FencedResource, then demonstrate

# ---------------------------------------------------------------------------
# EXERCISE 3 -- Lock Extension
# ---------------------------------------------------------------------------
# ExtendableLock adds extend(new_ttl) to keep a lock alive beyond its TTL.
# Write long_task() that extends after each step of a multi-step operation.

def exercise_3_lock_extension():
    pass  # TODO: implement ExtendableLock with extend(), run long_task

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Distributed Lock with acquire timeout and expiry."""
    class DistributedLock:
        def __init__(self, store: LockStore, name: str, ttl: float = 5.0):
            self._store, self._name, self._ttl = store, name, ttl
            self._owner = uuid.uuid4().hex
        def acquire(self, timeout: float = 5.0) -> bool:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if self._store.setnx(self._name, self._owner, self._ttl):
                    return True
                time.sleep(0.01)
            return False
        def release(self) -> bool:
            return self._store.delete_if_owner(self._name, self._owner)

    store, results, barrier = LockStore(), [], threading.Barrier(4)
    def worker(wid):
        lock = DistributedLock(store, "resource-1", ttl=2.0)
        barrier.wait()
        if lock.acquire(timeout=3.0):
            results.append(f"w{wid} acquired")
            time.sleep(0.05)
            lock.release()
            results.append(f"w{wid} released")
        else:
            results.append(f"w{wid} timed-out")

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in ts: t.start()
    for t in ts: t.join()
    print("[Solution 1] DistributedLock")
    for r in results:
        print(f"  {r}")
    print(f"  Total acquired: {sum(1 for r in results if 'acquired' in r)}")

def solution_2():
    """Fencing tokens prevent stale lock holders from writing."""
    class FencedLock:
        _counter = itertools.count(1)
        def __init__(self, store: LockStore, name: str, ttl: float = 5.0):
            self._store, self._name, self._ttl = store, name, ttl
            self._owner = uuid.uuid4().hex
        def acquire(self, timeout: float = 5.0) -> tuple[bool, int]:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if self._store.setnx(self._name, self._owner, self._ttl):
                    return True, next(FencedLock._counter)
                time.sleep(0.01)
            return False, -1
        def release(self) -> bool:
            return self._store.delete_if_owner(self._name, self._owner)

    class FencedResource:
        def __init__(self):
            self._mu = threading.Lock()
            self._max_token, self._value = 0, None
            self.accepted: list[tuple[int, str]] = []
            self.rejected: list[tuple[int, str]] = []
        def write(self, token: int, value: str) -> bool:
            with self._mu:
                if token >= self._max_token:
                    self._max_token, self._value = token, value
                    self.accepted.append((token, value))
                    return True
                self.rejected.append((token, value))
                return False

    store, resource = LockStore(), FencedResource()
    lock_a = FencedLock(store, "res", ttl=0.15)
    _, token_a = lock_a.acquire()
    time.sleep(0.2)  # let lock A expire
    lock_b = FencedLock(store, "res", ttl=2.0)
    _, token_b = lock_b.acquire()
    resource.write(token_b, "B-data")       # newer token -- accepted
    resource.write(token_a, "A-stale-data") # stale token -- rejected
    lock_b.release()
    print(f"\n[Solution 2] Fencing Tokens")
    print(f"  Token A={token_a}, Token B={token_b}")
    print(f"  Accepted: {resource.accepted}")
    print(f"  Rejected: {resource.rejected}")
    print(f"  Stale write blocked: {len(resource.rejected) == 1}")

def solution_3():
    """Lock extension keeps the lock alive during long work."""
    class ExtendableLock:
        def __init__(self, store: LockStore, name: str, ttl: float = 1.0):
            self._store, self._name, self._ttl = store, name, ttl
            self._owner = uuid.uuid4().hex
        def acquire(self, timeout: float = 5.0) -> bool:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if self._store.setnx(self._name, self._owner, self._ttl):
                    return True
                time.sleep(0.01)
            return False
        def release(self) -> bool:
            return self._store.delete_if_owner(self._name, self._owner)
        def extend(self, new_ttl: float) -> bool:
            return self._store.extend_if_owner(self._name, self._owner, new_ttl)

    def long_task(store, tid, steps, step_dur, ttl):
        log = []
        lock = ExtendableLock(store, "long-resource", ttl=ttl)
        if not lock.acquire(timeout=5.0):
            log.append(f"task-{tid}: failed to acquire"); return log
        log.append(f"task-{tid}: acquired (ttl={ttl}s)")
        try:
            for s in range(steps):
                time.sleep(step_dur)
                ok = lock.extend(ttl)
                log.append(f"task-{tid}: step {s+1}/{steps} "
                           f"{'extended' if ok else 'extend-FAILED'}")
        finally:
            lock.release()
            log.append(f"task-{tid}: released")
        return log

    store = LockStore()
    # 5 steps x 0.25s = 1.25s total, but TTL is only 0.6s -- needs extension
    print(f"\n[Solution 3] Lock Extension")
    for entry in long_task(store, 1, steps=5, step_dur=0.25, ttl=0.6):
        print(f"  {entry}")
    for entry in long_task(store, 2, steps=2, step_dur=0.1, ttl=0.6):
        print(f"  {entry}")
    print("  Both tasks completed -- lock stayed valid via extension.")

if __name__ == "__main__":
    solution_1()
    solution_2()
    solution_3()
