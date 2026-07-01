"""
Exercise -- Day 23: Thread-Safe LRU Cache
==========================================
An LRU (Least Recently Used) cache evicts the entry that has not been
accessed for the longest time once the cache reaches its capacity limit.
Python's collections.OrderedDict makes this straightforward -- but a
plain OrderedDict is NOT safe when multiple threads read and write
concurrently.  You will: (1) build a basic LRU cache, (2) add locking,
and (3) stress-test it under contention.

--- QUIZ (5 multiple-choice questions) ---

Q1. Why is a bare OrderedDict unsafe when shared across threads?
    a) OrderedDict is implemented in pure Python and is always slow
    b) The GIL guarantees safety, so it is actually fine
    c) Compound operations like "check then insert" are not atomic,
       leading to race conditions even with the GIL
    d) OrderedDict cannot be subclassed

Q2. Which threading primitive best protects an LRU cache?
    a) threading.Semaphore   b) threading.Lock (or RLock)
    c) threading.Barrier     d) threading.Timer

Q3. What does OrderedDict.move_to_end(key) do?
    a) Removes the key             b) Moves key to the end (most-recent)
    c) Sorts the dict              d) Raises KeyError unconditionally

Q4. In a thread-safe get(), why hold the lock for BOTH the lookup
    AND the move_to_end call?
    a) Because move_to_end is slow
    b) Another thread could evict the key between lookup and move
    c) Python requires it syntactically
    d) The GIL is released between bytecodes only on I/O

Q5. Main risk of per-key locking inside an LRU cache?
    a) It makes the cache faster
    b) Eviction inspects global ordering, so per-key locks cannot
       protect the eviction path safely
    c) Python does not support per-key locks
    d) It eliminates all contention

ANSWERS: Q1=c, Q2=b, Q3=b, Q4=b, Q5=b

--- EXERCISE 1 -- Basic LRU Cache (no thread safety) ---
Implement an LRU cache using OrderedDict.
    - __init__(capacity): set max entries   - get(key): return value or -1
    - put(key, value): insert/update; evict LRU entry if over capacity
"""

from collections import OrderedDict
import threading
import time
import random
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



class LRUCache:
    """A basic LRU cache -- NOT thread-safe."""

    def __init__(self, capacity: int):
        # TODO: store capacity and create an OrderedDict
        pass

    def get(self, key):
        # TODO: return value and mark as recently used, or return -1
        pass

    def put(self, key, value):
        # TODO: insert or update; evict oldest if over capacity
        pass


# --- EXERCISE 2 -- Thread-Safe LRU Cache ---
# Wrap the cache with a Lock so that get() and put() are atomic.


class ThreadSafeLRUCache:
    """An LRU cache safe for concurrent access from multiple threads."""

    def __init__(self, capacity: int):
        # TODO: create lock, capacity, and OrderedDict
        pass

    def get(self, key):
        # TODO: acquire lock, then lookup + move_to_end atomically
        pass

    def put(self, key, value):
        # TODO: acquire lock, then insert/update + eviction atomically
        pass

    def __len__(self):
        # TODO: return current size (also under lock)
        pass


# --- EXERCISE 3 -- Stress Test ---
# Spawn N writers + M readers that hammer the cache concurrently.
# Verify: cache size <= capacity, no exceptions raised.


def stress_test(capacity=50, num_writers=6, num_readers=6, ops=2000):
    # TODO:
    #   1. Create a ThreadSafeLRUCache with the given capacity.
    #   2. Launch writer threads that call put(random_key, random_value).
    #   3. Launch reader threads that call get(random_key).
    #   4. Join all threads, assert len(cache) <= capacity.
    pass


# =========================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =========================================================================

class LRUCacheSolution:
    """Basic LRU cache -- single-threaded only."""

    def __init__(self, capacity: int):
        self.capacity = capacity
        self.cache = OrderedDict()

    def get(self, key):
        if key not in self.cache:
            return -1
        self.cache.move_to_end(key)
        return self.cache[key]

    def put(self, key, value):
        if key in self.cache:
            self.cache.move_to_end(key)
        self.cache[key] = value
        if len(self.cache) > self.capacity:
            self.cache.popitem(last=False)


class ThreadSafeLRUCacheSolution:
    """Thread-safe LRU cache using a single lock."""

    def __init__(self, capacity: int):
        self.capacity = capacity
        self.cache = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key):
        with self.lock:
            if key not in self.cache:
                return -1
            self.cache.move_to_end(key)
            return self.cache[key]

    def put(self, key, value):
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
            self.cache[key] = value
            if len(self.cache) > self.capacity:
                self.cache.popitem(last=False)

    def __len__(self):
        with self.lock:
            return len(self.cache)


def stress_test_solution(
    capacity=50, num_writers=6, num_readers=6, ops=2000
):
    cache = ThreadSafeLRUCacheSolution(capacity)
    errors = []

    def writer():
        try:
            for _ in range(ops):
                k = random.randint(0, capacity * 4)
                cache.put(k, k * 10)
        except Exception as exc:
            errors.append(exc)

    def reader():
        try:
            for _ in range(ops):
                k = random.randint(0, capacity * 4)
                cache.get(k)
        except Exception as exc:
            errors.append(exc)

    threads = []
    for _ in range(num_writers):
        threads.append(threading.Thread(target=writer))
    for _ in range(num_readers):
        threads.append(threading.Thread(target=reader))

    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    assert not errors, f"Errors during stress test: {errors}"
    assert len(cache) <= capacity, (
        f"Cache size {len(cache)} exceeds capacity {capacity}"
    )
    total = (num_writers + num_readers) * ops
    print(f"Stress test PASSED -- {total} ops, "
          f"{num_writers + num_readers} threads, {elapsed:.3f}s")
    print(f"Final cache size: {len(cache)} / {capacity}")


# -------------------------------------------------------------------------
# Quick validation
# -------------------------------------------------------------------------
if __name__ == "__main__":
    c = LRUCacheSolution(2)
    c.put(1, 1); c.put(2, 2)
    assert c.get(1) == 1       # 1 is now most-recent
    c.put(3, 3)                # evicts key 2
    assert c.get(2) == -1
    c.put(4, 4)                # evicts key 1
    assert c.get(1) == -1
    assert c.get(3) == 3
    assert c.get(4) == 4
    print("Basic LRU cache:   OK")

    ts = ThreadSafeLRUCacheSolution(2)
    ts.put(1, 1); ts.put(2, 2)
    assert ts.get(1) == 1
    ts.put(3, 3)
    assert ts.get(2) == -1
    print("Thread-safe cache:  OK")

    stress_test_solution()
