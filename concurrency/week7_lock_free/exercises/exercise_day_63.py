"""
Exercise -- Day 63: Concurrent Data Structures

Build three concurrent primitives used in high-performance systems:
1. Striped Hash Map  -- lock-per-stripe dictionary for parallel bucket access.
2. Sharded Counter   -- thread-distributed counter that minimises contention.
3. Benchmark harness -- measure throughput (ops/sec) under contention.

* Answer the 5 quiz questions, complete the 3 exercises (search for TODO).
* Run:  python exercise_day_45.py
"""

import threading, time, os
from typing import Any, Optional

# ---------------------------------------------------------------------------
# QUIZ SECTION
# ---------------------------------------------------------------------------
# Q1. In a striped hash map with S stripes, which lock protects key k?
#     A) Lock number k % len(buckets)
#     B) Lock number hash(k) % S
#     C) A single global lock shared by all stripes
#     D) Lock number k % S
#
# Q2. Main advantage of a sharded counter over a single lock-protected int?
#     A) Uses less memory          B) Eliminates all synchronisation
#     C) Reduces lock contention   D) Reads are always linearisable
#
# Q3. Which metric best captures scalability as thread count grows?
#     A) Wall-clock time                B) Aggregate throughput (ops/sec)
#     C) Latency of a single operation  D) Number of context switches
#
# Q4. When a striped hash map resizes, what must happen to the stripe locks?
#     A) Nothing                                B) All stripes acquired first
#     C) Only the triggering stripe is acquired  D) Atomic swap, no locking
#
# Q5. 8 shards, 8 threads, 125k increments each. Final value?
#     A) 125 000   B) 1 000 000   C) 8 000 000   D) Non-deterministic
#
# QUIZ ANSWERS
# Q1: B -- hash(k) % S selects the stripe that owns that key's bucket.
# Q2: C -- Writes spread across shards so threads rarely compete.
# Q3: B -- Throughput shows how well parallelism is exploited.
# Q4: B -- All locks must be held so no thread sees a half-migrated array.
# Q5: B -- Each shard is locked; no increment is lost. Total = 1 000 000.

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# EXERCISE 1 -- Striped Hash Map
# ---------------------------------------------------------------------------
# Create StripedHashMap(num_stripes=16) with put/get/remove.
# Each method acquires only the stripe lock for hash(key) % num_stripes.
# Buckets store (key, value) pairs in a list.

def exercise_1_striped_hash_map():
    pass  # TODO: implement StripedHashMap class, then demonstrate usage

# ---------------------------------------------------------------------------
# EXERCISE 2 -- Sharded Counter
# ---------------------------------------------------------------------------
# ShardedCounter(num_shards=cpu_count) with increment(amount=1) and value().
# Shard picked by threading.get_ident() % num_shards.

def exercise_2_sharded_counter():
    pass  # TODO: implement ShardedCounter class, then demonstrate usage

# ---------------------------------------------------------------------------
# EXERCISE 3 -- Benchmark Harness
# ---------------------------------------------------------------------------
# benchmark(target_fn, num_threads, ops_per_thread) -> (elapsed, ops_per_sec)
# Compare SingleLockDict vs StripedHashMap (4 threads, 50k ops each).

def exercise_3_benchmark():
    pass  # TODO: implement benchmark harness and run comparison

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Striped Hash Map."""
    class StripedHashMap:
        def __init__(self, num_stripes=16):
            self._n = num_stripes
            self._locks = [threading.Lock() for _ in range(num_stripes)]
            self._buckets = [[] for _ in range(num_stripes)]

        def _idx(self, key):
            return hash(key) % self._n

        def put(self, key, value):
            i = self._idx(key)
            with self._locks[i]:
                for j, (k, _) in enumerate(self._buckets[i]):
                    if k == key:
                        self._buckets[i][j] = (key, value)
                        return
                self._buckets[i].append((key, value))

        def get(self, key) -> Optional[Any]:
            i = self._idx(key)
            with self._locks[i]:
                for k, v in self._buckets[i]:
                    if k == key:
                        return v
            return None

        def remove(self, key) -> bool:
            i = self._idx(key)
            with self._locks[i]:
                for j, (k, _) in enumerate(self._buckets[i]):
                    if k == key:
                        del self._buckets[i][j]
                        return True
            return False

    hmap = StripedHashMap(num_stripes=8)
    def writer(start, count):
        for i in range(start, start + count):
            hmap.put(f"key-{i}", i * 10)

    ts = [threading.Thread(target=writer, args=(t * 500, 500)) for t in range(4)]
    for t in ts: t.start()
    for t in ts: t.join()

    errors = sum(1 for i in range(2000) if hmap.get(f"key-{i}") != i * 10)
    print("[Solution 1] StripedHashMap")
    print(f"  2000 keys from 4 threads -- errors: {errors}")
    print(f"  get('key-42') = {hmap.get('key-42')}")
    hmap.remove("key-42")
    print(f"  After remove: get('key-42') = {hmap.get('key-42')}")

def solution_2():
    """Sharded Counter."""
    class ShardedCounter:
        def __init__(self, num_shards=None):
            self._n = num_shards or os.cpu_count() or 4
            self._shards = [{"lock": threading.Lock(), "count": 0}
                            for _ in range(self._n)]

        def increment(self, amount=1):
            s = self._shards[threading.get_ident() % self._n]
            with s["lock"]:
                s["count"] += amount

        def value(self):
            total = 0
            for s in self._shards:
                with s["lock"]:
                    total += s["count"]
            return total

    counter = ShardedCounter(num_shards=4)
    ops = 100_000
    def inc():
        for _ in range(ops):
            counter.increment()

    ts = [threading.Thread(target=inc) for _ in range(4)]
    for t in ts: t.start()
    for t in ts: t.join()

    expected = 4 * ops
    print(f"\n[Solution 2] ShardedCounter")
    print(f"  4 threads x {ops} increments")
    print(f"  Expected: {expected}  Actual: {counter.value()}  "
          f"OK: {expected == counter.value()}")

def solution_3():
    """Benchmark: single-lock dict vs striped hash map."""
    class SingleLockDict:
        def __init__(self):
            self._lock, self._data = threading.Lock(), {}
        def put(self, key, value):
            with self._lock:
                self._data[key] = value

    class StripedHashMap:
        def __init__(self, ns=16):
            self._n = ns
            self._locks = [threading.Lock() for _ in range(ns)]
            self._buckets = [[] for _ in range(ns)]
        def put(self, key, value):
            i = hash(key) % self._n
            with self._locks[i]:
                for j, (k, _) in enumerate(self._buckets[i]):
                    if k == key:
                        self._buckets[i][j] = (key, value)
                        return
                self._buckets[i].append((key, value))

    def benchmark(fn, n_threads, ops_per_thread):
        barrier = threading.Barrier(n_threads)
        def worker():
            barrier.wait()
            for i in range(ops_per_thread):
                fn(i)
        ts = [threading.Thread(target=worker) for _ in range(n_threads)]
        t0 = time.perf_counter()
        for t in ts: t.start()
        for t in ts: t.join()
        elapsed = time.perf_counter() - t0
        return elapsed, (n_threads * ops_per_thread) / elapsed

    nt, ops = 4, 50_000
    sl = SingleLockDict()
    sm = StripedHashMap(ns=16)
    e1, tp1 = benchmark(lambda i: sl.put(f"k{i}", i), nt, ops)
    e2, tp2 = benchmark(lambda i: sm.put(f"k{i}", i), nt, ops)

    print(f"\n[Solution 3] Benchmark -- {nt} threads x {ops:,} ops")
    print(f"  {'Structure':<22} {'Time (s)':>9} {'Ops/sec':>13}")
    print(f"  {'SingleLockDict':<22} {e1:>9.4f} {tp1:>13,.0f}")
    print(f"  {'StripedHashMap(16)':<22} {e2:>9.4f} {tp2:>13,.0f}")
    print(f"  Striped / Single ratio: {tp2 / tp1:.2f}x")

if __name__ == "__main__":
    solution_1()
    solution_2()
    solution_3()
