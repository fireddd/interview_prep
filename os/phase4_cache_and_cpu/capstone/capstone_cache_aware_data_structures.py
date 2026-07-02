#!/usr/bin/env python3
"""
Cache-Aware Data Structures Capstone
=====================================

Theory Overview
---------------
Modern CPUs access main memory through a hierarchy of caches (L1 ~ 1ns,
L2 ~ 4ns, L3 ~ 12ns, DRAM ~ 60-100ns).  When the CPU loads a byte it
actually fetches an entire *cache line* (typically 64 bytes).  Data
structures that keep related data contiguous and access it sequentially
benefit from *spatial locality*; those that scatter data across the heap
(pointer-chasing) suffer constant cache misses.

This module benchmarks three key-value store designs:

1. **Naive / cache-hostile** -- hash map with separate chaining via
   Python-level linked-list nodes.  Every node is its own allocation;
   following the chain requires dereferencing pointers that may land
   anywhere in memory.

2. **Cache-friendly** -- open-addressing hash map with linear probing.
   Keys and values live in contiguous ctypes arrays.  On collision the
   probe walks *adjacent* slots, staying inside the same cache line(s).

3. **Cache-friendly sequential** -- sorted ctypes array with binary search.
   Memory is contiguous (good), but binary search jumps to the middle,
   then a quarter, then an eighth -- touching cache lines that are far
   apart until the search narrows. (Note: "cache-oblivious" is a specific
   algorithmic concept referring to van Emde Boas layout; this is not that.)

Expected results
~~~~~~~~~~~~~~~~
* Linear-probing lookups should be fastest for random-access workloads
  because collisions resolve within nearby memory.
* Separate chaining should be slowest due to pointer chasing.
* Binary-search sorted array sits in between: contiguous storage helps,
  but the access pattern during search is non-sequential.
* Sequential-key access should outperform random-key access across all
  implementations because the prefetcher can anticipate the pattern.

HFT Relevance
~~~~~~~~~~~~~
Order-book engines, symbol-lookup tables, and message parsers in
latency-sensitive trading systems are designed around cache-line
alignment and sequential access.  Understanding *why* linear probing
beats chaining is essential knowledge for systems interviews at HFT
firms like Jane Street, Citadel Securities, and Two Sigma.

Platform: macOS / Linux (stdlib only, no external deps).
"""

from __future__ import annotations

import ctypes
import random
import sys
import time
from typing import Optional

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
EMPTY = -1          # sentinel: slot is unused
DELETED = -2        # sentinel: slot was deleted (tombstone)
DEFAULT_CAP = 1 << 16  # 65536 -- must be power-of-two for masking


# ===================================================================
# 1. Naive: Separate-Chaining Hash Map (cache-hostile)
# ===================================================================
class _ChainNode:
    """Single node in a singly-linked chain."""
    __slots__ = ("key", "value", "nxt")

    def __init__(self, key: int, value: int, nxt: Optional["_ChainNode"] = None):
        self.key = key
        self.value = value
        self.nxt = nxt


class NaiveChainingMap:
    """Hash map using separate chaining -- one heap allocation per entry."""

    def __init__(self, capacity: int = DEFAULT_CAP):
        self.capacity = capacity
        self.buckets: list[Optional[_ChainNode]] = [None] * capacity

    def _idx(self, key: int) -> int:
        return key % self.capacity

    def insert(self, key: int, value: int) -> None:
        idx = self._idx(key)
        node = self.buckets[idx]
        while node is not None:
            if node.key == key:
                node.value = value
                return
            node = node.nxt
        self.buckets[idx] = _ChainNode(key, value, self.buckets[idx])

    def lookup(self, key: int) -> Optional[int]:
        node = self.buckets[self._idx(key)]
        while node is not None:
            if node.key == key:
                return node.value
            node = node.nxt
        return None

    def delete(self, key: int) -> bool:
        idx = self._idx(key)
        prev, node = None, self.buckets[idx]
        while node is not None:
            if node.key == key:
                if prev is None:
                    self.buckets[idx] = node.nxt
                else:
                    prev.nxt = node.nxt
                return True
            prev, node = node, node.nxt
        return False


# ===================================================================
# 2. Cache-Friendly: Open-Addressing with Linear Probing (ctypes)
# ===================================================================
class LinearProbingMap:
    """Open-addressing hash map backed by contiguous ctypes arrays."""

    def __init__(self, capacity: int = DEFAULT_CAP):
        self.capacity = capacity
        self.mask = capacity - 1  # works when capacity is power-of-two
        self.keys = (ctypes.c_longlong * capacity)()
        self.vals = (ctypes.c_longlong * capacity)()
        # Mark every slot empty
        for i in range(capacity):
            self.keys[i] = EMPTY

    def insert(self, key: int, value: int) -> None:
        idx = key & self.mask
        cap = self.capacity
        for _ in range(cap):
            k = self.keys[idx]
            if k == EMPTY or k == DELETED:
                self.keys[idx] = key
                self.vals[idx] = value
                return
            if k == key:
                self.vals[idx] = value
                return
            idx = (idx + 1) & self.mask

    def lookup(self, key: int) -> Optional[int]:
        idx = key & self.mask
        cap = self.capacity
        for _ in range(cap):
            k = self.keys[idx]
            if k == EMPTY:
                return None
            if k == key:
                return self.vals[idx]
            idx = (idx + 1) & self.mask
        return None

    def delete(self, key: int) -> bool:
        idx = key & self.mask
        cap = self.capacity
        for _ in range(cap):
            k = self.keys[idx]
            if k == EMPTY:
                return False
            if k == key:
                self.keys[idx] = DELETED
                return True
            idx = (idx + 1) & self.mask
        return False


# ===================================================================
# 3. Cache-Friendly Sequential: Sorted Array with Binary Search (ctypes)
# ===================================================================
class SortedArrayMap:
    """Sorted contiguous array using binary search for lookups."""

    def __init__(self, capacity: int = DEFAULT_CAP):
        self.capacity = capacity
        self.keys = (ctypes.c_longlong * capacity)()
        self.vals = (ctypes.c_longlong * capacity)()
        self.size = 0

    def _bisect(self, key: int) -> int:
        lo, hi = 0, self.size
        while lo < hi:
            mid = (lo + hi) >> 1
            if self.keys[mid] < key:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def insert(self, key: int, value: int) -> None:
        pos = self._bisect(key)
        if pos < self.size and self.keys[pos] == key:
            self.vals[pos] = value
            return
        # Shift right to make room
        i = self.size
        while i > pos:
            self.keys[i] = self.keys[i - 1]
            self.vals[i] = self.vals[i - 1]
            i -= 1
        self.keys[pos] = key
        self.vals[pos] = value
        self.size += 1

    def lookup(self, key: int) -> Optional[int]:
        pos = self._bisect(key)
        if pos < self.size and self.keys[pos] == key:
            return self.vals[pos]
        return None

    def delete(self, key: int) -> bool:
        pos = self._bisect(key)
        if pos >= self.size or self.keys[pos] != key:
            return False
        # Shift left
        i = pos
        while i < self.size - 1:
            self.keys[i] = self.keys[i + 1]
            self.vals[i] = self.vals[i + 1]
            i += 1
        self.size -= 1
        return True


# ===================================================================
# Benchmarking Harness
# ===================================================================

def _time_ns() -> int:
    """High-resolution monotonic time in nanoseconds."""
    return time.monotonic_ns()


def bench_insert(store, keys: list[int]) -> float:
    """Insert all keys (value = key*10). Returns ops/sec."""
    n = len(keys)
    start = _time_ns()
    for k in keys:
        store.insert(k, k * 10)
    elapsed = (_time_ns() - start) / 1e9
    return n / elapsed if elapsed > 0 else float("inf")


def bench_lookup(store, keys: list[int]) -> float:
    """Look up all keys. Returns ops/sec."""
    n = len(keys)
    start = _time_ns()
    for k in keys:
        store.lookup(k)
    elapsed = (_time_ns() - start) / 1e9
    return n / elapsed if elapsed > 0 else float("inf")


def bench_mixed_lookup(store, hit_keys: list[int], miss_keys: list[int]) -> float:
    """50/50 hit/miss lookup workload. Returns ops/sec."""
    workload: list[int] = []
    n = min(len(hit_keys), len(miss_keys))
    for i in range(n):
        workload.append(hit_keys[i])
        workload.append(miss_keys[i])
    total = len(workload)
    start = _time_ns()
    for k in workload:
        store.lookup(k)
    elapsed = (_time_ns() - start) / 1e9
    return total / elapsed if elapsed > 0 else float("inf")


def fmt(ops: float) -> str:
    if ops >= 1e6:
        return f"{ops / 1e6:8.2f}M"
    if ops >= 1e3:
        return f"{ops / 1e3:8.1f}K"
    return f"{ops:8.0f} "


# ===================================================================
# Main
# ===================================================================

def main() -> None:
    platform = sys.platform
    print(f"Platform : {platform} ({sys.version.split()[0]})")
    print(f"Pointer  : {ctypes.sizeof(ctypes.c_void_p) * 8}-bit")
    print()

    # -- Workload parameters --
    N = 20_000          # number of keys (keep small for sorted-array O(n) insert)
    CAP = 1 << 16       # 65536 slots -- ~30% load factor
    LOOKUP_ITERS = 3    # repeat lookups for stable numbers

    base_keys = list(range(1, N + 1))  # 1..N  (avoid 0 which could collide with sentinels)
    random_keys = base_keys[:]
    random.shuffle(random_keys)
    sequential_keys = base_keys[:]
    miss_keys = list(range(N + 1, 2 * N + 1))
    random.shuffle(miss_keys)

    stores = {
        "Chaining (naive) ": lambda: NaiveChainingMap(CAP),
        "LinearProbe (friendly)": lambda: LinearProbingMap(CAP),
        "SortedArray (sequential)": lambda: SortedArrayMap(CAP),
    }

    # Collect results: {name: {metric: ops/sec}}
    results: dict[str, dict[str, float]] = {}

    for name, factory in stores.items():
        print(f"--- {name} ---")
        res: dict[str, float] = {}

        # Insert benchmark (random order)
        store = factory()
        res["insert"] = bench_insert(store, random_keys)
        print(f"  Insert          : {fmt(res['insert'])} ops/s")

        # Lookup: random key order
        best = 0.0
        for _ in range(LOOKUP_ITERS):
            ops = bench_lookup(store, random_keys)
            best = max(best, ops)
        res["lookup_rand"] = best
        print(f"  Lookup (random) : {fmt(res['lookup_rand'])} ops/s")

        # Lookup: sequential key order
        best = 0.0
        for _ in range(LOOKUP_ITERS):
            ops = bench_lookup(store, sequential_keys)
            best = max(best, ops)
        res["lookup_seq"] = best
        print(f"  Lookup (seq)    : {fmt(res['lookup_seq'])} ops/s")

        # Mixed hit/miss
        best = 0.0
        for _ in range(LOOKUP_ITERS):
            ops = bench_mixed_lookup(store, random_keys, miss_keys)
            best = max(best, ops)
        res["mixed"] = best
        print(f"  Mixed hit/miss  : {fmt(res['mixed'])} ops/s")

        results[name] = res
        print()

    # ---------------------------------------------------------------
    # Comparison table
    # ---------------------------------------------------------------
    header = f"{'Metric':<22}"
    for name in results:
        header += f" {name:>24}"
    sep = "-" * len(header)

    print("=" * len(header))
    print("COMPARISON TABLE  (ops/sec, higher is better)")
    print("=" * len(header))
    print(header)
    print(sep)

    metrics = [
        ("Insert", "insert"),
        ("Lookup (random)", "lookup_rand"),
        ("Lookup (sequential)", "lookup_seq"),
        ("Mixed hit/miss", "mixed"),
    ]

    for label, key in metrics:
        row = f"{label:<22}"
        vals = [results[n][key] for n in results]
        best_val = max(vals)
        for v in vals:
            marker = " *" if v == best_val else "  "
            row += f" {fmt(v):>22}{marker}"
        print(row)

    print(sep)
    print("  * = fastest in row")
    print()

    # ---------------------------------------------------------------
    # Sequential vs Random speedup
    # ---------------------------------------------------------------
    print("SEQUENTIAL vs RANDOM LOOKUP SPEEDUP")
    print(sep)
    for name in results:
        seq = results[name]["lookup_seq"]
        rnd = results[name]["lookup_rand"]
        ratio = seq / rnd if rnd > 0 else 0
        print(f"  {name}: {ratio:.2f}x")
    print()

    # ---------------------------------------------------------------
    # Summary / Explanation
    # ---------------------------------------------------------------
    print("=" * 70)
    print("CACHE BEHAVIOR ANALYSIS")
    print("=" * 70)
    print("""
*** HONESTY DISCLAIMER -- READ BEFORE QUOTING ANY NUMBER ABOVE ***
The benchmark above does NOT actually measure the hardware cache effects
described below. In CPython every element access goes through ~50-300ns of
interpreter + ctypes dispatch, which dwarfs the ~4ns-L1-vs-~60ns-DRAM cache
delta. Linear probing beats chaining here mainly because chaining allocates
Python node OBJECTS (heap + refcount + GC pressure), not because of cache
lines. The *reasoning* below is correct for a C/C++ implementation; the
Python timings are directional at best. To actually observe the hardware
effect, port these structures to C and measure with:
    perf stat -e L1-dcache-load-misses,LLC-load-misses ./a.out
    perf c2c record ./a.out    # for false sharing / cache-to-cache traffic
Never cite the Python throughput as evidence of cache behavior in an interview.

The theory (true for C/C++, approximated in this Python model):

1. Separate Chaining (cache-hostile)
   Each chain node is a separate Python object scattered on the heap.
   Following node.nxt causes a pointer dereference to an unpredictable
   address, almost guaranteeing an L1/L2 cache miss per hop.  This is
   the worst case for modern CPUs.

2. Linear Probing (cache-friendly)
   Keys and values sit in contiguous ctypes arrays.  When a collision
   occurs, the probe advances to the *next* slot -- which is likely
   already in the same 64-byte cache line fetched by the first access.
   In C this makes short-probe collision resolution nearly free from a
   cache perspective. (In this Python model the win instead comes from
   avoiding per-node object allocation -- see the disclaimer above.)

3. Sorted Array + Binary Search (cache-friendly sequential)
   The data itself is contiguous (good for prefetch), but binary search
   touches indices at powers-of-two distances: n/2, n/4, n/8 ...
   Each jump likely lands on a different cache line until the search
   narrows below ~8 elements.  Performance lands between the other two.

4. Sequential vs Random Access
   Sequential key access benefits from hardware prefetching: the CPU
   detects the stride pattern and loads the next cache line before the
   code asks for it.  Random access defeats the prefetcher entirely.
   The speedup ratio quantifies this effect.

Key takeaway for HFT interviews: prefer flat, contiguous data structures
with predictable access patterns.  Pointer-heavy designs (linked lists,
tree nodes with heap pointers) are the enemy of low-latency code.
""")


if __name__ == "__main__":
    main()
