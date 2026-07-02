"""
Exercise -- Day 32: Prefetching
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_32.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Which hardware prefetching mechanism detects sequential memory access
    and speculatively loads upcoming cache lines?
    A) TLB prefetcher
    B) Stream buffer / stride prefetcher
    C) Branch predictor
    D) Write-back buffer

Q2: On x86-64, what does the _mm_prefetch(addr, _MM_HINT_T0) intrinsic do?
    A) Locks the cache line so no other core can access it
    B) Evicts the cache line from all cache levels
    C) Issues a hint to bring data into L1 (and all higher caches)
    D) Bypasses the cache and reads directly from DRAM

Q3: What happens when the software prefetch distance is set TOO SMALL
    relative to the memory latency?
    A) The prefetched data arrives too early and gets evicted before use
    B) The data is not in cache by the time it is needed (prefetch too late)
    C) The CPU pipeline stalls due to excessive TLB flushes
    D) The compiler refuses to emit the prefetch instruction

Q4: In which scenario does hardware prefetching typically HURT performance?
    A) Sequential scan of a large contiguous array
    B) Random pointer chasing through a large linked list
    C) Streaming read of a matrix stored in row-major order
    D) Iterating through a flat array of structs in order

Q5: What is the primary purpose of a stream buffer in a hardware prefetcher?
    A) To buffer disk I/O requests before they reach the page cache
    B) To hold prefetched cache lines from a detected sequential stream
        until the CPU actually demands them
    C) To compress data before storing it in L3 cache
    D) To reorder store instructions for write-combining

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Stream buffers and stride prefetchers detect sequential or strided
        access patterns and speculatively fetch upcoming cache lines into
        the cache hierarchy before the CPU demands them.

Q2 = C  _MM_HINT_T0 is the "temporal" hint that brings data into L1 and
        all higher cache levels. T1 targets L2+, T2 targets L3+, and NTA
        (non-temporal) suggests the data will not be reused soon.

Q3 = B  If the prefetch distance is too small, the prefetch instruction
        fires too close to the actual load. The data has not yet arrived
        from DRAM by the time the CPU needs it, resulting in a partial
        (or full) cache miss stall. The prefetch distance must cover
        the memory latency.

Q4 = B  Random pointer chasing defeats the hardware prefetcher because
        there is no predictable stride or sequential pattern. Every
        prefetched line is likely wrong, wasting memory bandwidth and
        polluting the cache with useless data.

Q5 = B  Stream buffers sit alongside the cache and hold cache lines that
        the prefetcher has speculatively fetched from a detected stream.
        When the CPU issues a demand access that hits a stream buffer
        entry, the data is promoted into the cache with minimal latency.
"""

import os
import sys
import time
import struct
import random
import array
import platform
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


CACHE_LINE_SIZE = 64  # bytes on x86-64 and Apple Silicon


# =============================================================================
# EXERCISE 1: Sequential vs Random Access -- Prefetcher Effectiveness
# =============================================================================
def exercise_1(sizes_mb=None, iterations=3):
    """
    TODO: Benchmark sequential vs random access patterns for different
    array sizes to demonstrate how hardware prefetching helps sequential
    access but cannot help random access.

    Steps:
        1. For each size in sizes_mb (default [1, 4, 16, 64]):
           a. Create a bytearray of that size.
           b. Sequential read: iterate through the array reading every
              CACHE_LINE_SIZE-th byte. Time this.
           c. Random read: generate a pre-shuffled list of indices
              (every CACHE_LINE_SIZE-th position), then access in that
              random order. Time this.
        2. Average over `iterations` runs.
        3. Return a list of dicts with keys:
           "size_mb", "sequential_ns_per_access", "random_ns_per_access", "ratio"
        4. Print a formatted comparison table.

    The ratio (random / sequential) shows the prefetcher's contribution:
    for large arrays that exceed L3, sequential should still be fast
    (prefetcher keeps up) while random access stalls on DRAM latency.
    """
    pass


# =============================================================================
# EXERCISE 2: Prefetch-Friendly Linked List (Array-Based Simulation)
# =============================================================================
def exercise_2(num_elements=100_000):
    """
    TODO: Demonstrate how converting pointer-chasing to array-based
    traversal enables effective prefetching.

    Steps:
        1. Simulate a "linked list" as a shuffled permutation array:
              next_arr[i] = j means node i's next pointer goes to node j.
           Create a random permutation that forms a single cycle visiting
           all num_elements nodes.
        2. POINTER-CHASING traversal: follow the chain
              idx = next_arr[idx]
           for all elements. Time this.
        3. PREFETCH-FRIENDLY traversal:
           a. First, "flatten" the linked list by walking the chain once
              and recording the visit order into a flat array (order[]).
           b. Then traverse the flat order[] array sequentially to access
              data. Time this second traversal only (not the flattening).
        4. Return a dict with:
           "pointer_chase_ns", "flat_traversal_ns", "speedup"
        5. Print the comparison.

    This models the real-world technique of "linearizing" pointer-based
    structures for prefetch-friendly access (common in HFT order books).
    """
    pass


# =============================================================================
# EXERCISE 3: Stride Access Benchmark -- Prefetcher Limits
# =============================================================================
def exercise_3(array_size_mb=32, iterations=3):
    """
    TODO: Benchmark memory access at various stride sizes to find the
    point where the hardware prefetcher can no longer keep up.

    Steps:
        1. Allocate a bytearray of array_size_mb megabytes.
        2. For each stride in [1, 2, 4, 8, 16, 32, 64, 128] (in units
           of cache lines, i.e., stride_bytes = stride * CACHE_LINE_SIZE):
           a. Access every stride-th cache line across the entire array.
           b. Time the traversal (average over `iterations`).
           c. Compute ns per access and effective bandwidth (MB/s).
        3. Return a list of dicts:
           "stride_cachelines", "stride_bytes", "ns_per_access", "bandwidth_mbs"
        4. Print a table showing the results.

    Expected behavior: small strides (1-4 cache lines) should show the
    prefetcher keeping up. Beyond ~32 cache lines (2KB stride), many
    hardware prefetchers lose the pattern and performance degrades.
    """
    pass


# =============================================================================
# EXERCISE 4: Prefetch-Friendly B-Tree Node Layout
# =============================================================================
def exercise_4(num_keys=1_000_000, num_lookups=10_000):
    """
    TODO: Design and benchmark a cache-line-aware search tree vs a naive
    binary search tree simulation.

    Steps:
        1. SORTED ARRAY with binary search (baseline):
           - Store num_keys sorted integers in a list.
           - Perform num_lookups random searches using bisect.
           - Time the lookups.

        2. B-TREE STYLE with cache-line-sized nodes:
           - Build a flat array representing a B-tree where each node
             holds (CACHE_LINE_SIZE // 8 - 1) = 7 keys (using 8-byte ints).
           - Layout: Eytzinger (BFS) order so that a node and its children
             are nearby in memory.
           - For simplicity, implement a sorted-array-based "B-tree search"
             that searches in blocks of 7 keys at a time, narrowing the
             range each step (simulating B-tree descent).
           - Time the lookups.

        3. Return a dict with:
           "binary_search_ns", "btree_search_ns", "speedup"

    The B-tree layout should win because each "node visit" touches one
    cache line (7 keys fit in 56 bytes < 64 byte cache line), producing
    fewer cache misses than binary search's scattered accesses.
    """
    pass


# =============================================================================
# EXERCISE 5: Pointer Chasing vs Flat Array -- Prefetcher Behavior
# =============================================================================
def exercise_5(num_elements=500_000, iterations=3):
    """
    TODO: Directly compare linked-list-style pointer chasing against
    flat array traversal and explain prefetcher behavior.

    Steps:
        1. FLAT ARRAY SUM:
           - Create an array.array('q', ...) of num_elements random int64s.
           - Sum all elements sequentially. Time this.

        2. POINTER CHASING SUM:
           - Create a random cyclic permutation of indices (same technique
             as exercise 2).
           - Create a parallel data array with the same random int64 values.
           - "Chase" through the permutation, summing data[idx] at each
             step. Time this.

        3. Both should compute the same sum (verify this!).
        4. Average over `iterations` runs.
        5. Return a dict with:
           "flat_ns_per_element", "chase_ns_per_element", "ratio"
        6. Print a comparison and a brief explanation of WHY the flat
           version is faster (prefetcher can predict sequential pattern).
    """
    pass


# =====================================================================
# =====================================================================
# =====================================================================
#
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
#
# =====================================================================
# =====================================================================
# =====================================================================


def solution_1(sizes_mb=None, iterations=3):
    """Sequential vs random access to show prefetcher effectiveness."""
    if sizes_mb is None:
        sizes_mb = [1, 4, 16, 64]

    results = []

    for size_mb in sizes_mb:
        size_bytes = size_mb * 1024 * 1024
        data = bytearray(os.urandom(size_bytes))
        num_accesses = size_bytes // CACHE_LINE_SIZE

        # Build index lists
        sequential_indices = list(range(0, size_bytes, CACHE_LINE_SIZE))
        random_indices = sequential_indices[:]
        random.shuffle(random_indices)

        seq_total = 0
        rand_total = 0

        for _ in range(iterations):
            # Sequential access
            dummy = 0
            start = time.perf_counter_ns()
            for idx in sequential_indices:
                dummy += data[idx]
            seq_total += time.perf_counter_ns() - start

            # Random access
            dummy = 0
            start = time.perf_counter_ns()
            for idx in random_indices:
                dummy += data[idx]
            rand_total += time.perf_counter_ns() - start

        seq_ns = seq_total / (iterations * num_accesses)
        rand_ns = rand_total / (iterations * num_accesses)
        ratio = rand_ns / seq_ns if seq_ns > 0 else float("inf")

        results.append({
            "size_mb": size_mb,
            "sequential_ns_per_access": round(seq_ns, 1),
            "random_ns_per_access": round(rand_ns, 1),
            "ratio": round(ratio, 2),
        })

    # Print table
    print(f"  {'Size (MB)':>10} {'Sequential (ns)':>16} {'Random (ns)':>14} {'Ratio':>8}")
    print("  " + "-" * 52)
    for r in results:
        print(f"  {r['size_mb']:>10} {r['sequential_ns_per_access']:>16.1f} "
              f"{r['random_ns_per_access']:>14.1f} {r['ratio']:>8.2f}x")
    print()
    print("  Insight: As array size exceeds cache, sequential access remains")
    print("  fast (prefetcher keeps the pipeline fed) while random access")
    print("  stalls on DRAM latency (~60-100ns per access).")
    return results


def solution_2(num_elements=100_000):
    """Prefetch-friendly linked list via array-based flattening."""
    # Build a random cyclic permutation (single cycle through all elements)
    indices = list(range(num_elements))
    random.shuffle(indices)
    next_arr = array.array("i", [0] * num_elements)
    for i in range(num_elements):
        next_arr[indices[i]] = indices[(i + 1) % num_elements]

    # Some data to accumulate (prevents dead-code elimination)
    data = array.array("q", [random.randint(0, 1000) for _ in range(num_elements)])

    # --- Pointer chasing traversal ---
    start = time.perf_counter_ns()
    idx = 0
    chase_sum = 0
    for _ in range(num_elements):
        chase_sum += data[idx]
        idx = next_arr[idx]
    chase_ns = time.perf_counter_ns() - start

    # --- Flatten the list ---
    order = array.array("i", [0] * num_elements)
    idx = 0
    for i in range(num_elements):
        order[i] = idx
        idx = next_arr[idx]

    # --- Flat traversal (time only this part) ---
    start = time.perf_counter_ns()
    flat_sum = 0
    for i in range(num_elements):
        flat_sum += data[order[i]]
    flat_ns = time.perf_counter_ns() - start

    assert chase_sum == flat_sum, "Sums must match!"

    speedup = chase_ns / flat_ns if flat_ns > 0 else float("inf")
    result = {
        "pointer_chase_ns": chase_ns,
        "flat_traversal_ns": flat_ns,
        "speedup": round(speedup, 2),
    }

    print(f"  Pointer chasing:    {chase_ns:>14,} ns  "
          f"({chase_ns / num_elements:.1f} ns/elem)")
    print(f"  Flat traversal:     {flat_ns:>14,} ns  "
          f"({flat_ns / num_elements:.1f} ns/elem)")
    print(f"  Speedup:            {speedup:.2f}x")
    print()
    print("  Note: The flat order[] array is accessed sequentially, so the")
    print("  prefetcher can predict and pre-load upcoming indices. The data[]")
    print("  accesses are still scattered, but the index stream itself is")
    print("  prefetch-friendly, reducing one layer of cache misses.")
    return result


def solution_3(array_size_mb=32, iterations=3):
    """Stride access benchmark showing prefetcher limits."""
    size_bytes = array_size_mb * 1024 * 1024
    data = bytearray(os.urandom(size_bytes))

    strides = [1, 2, 4, 8, 16, 32, 64, 128]
    results = []

    for stride_cl in strides:
        stride_bytes = stride_cl * CACHE_LINE_SIZE
        # Number of accesses for one pass
        num_accesses = size_bytes // stride_bytes

        if num_accesses == 0:
            continue

        total_ns = 0
        for _ in range(iterations):
            dummy = 0
            start = time.perf_counter_ns()
            pos = 0
            for _ in range(num_accesses):
                dummy += data[pos]
                pos += stride_bytes
            total_ns += time.perf_counter_ns() - start

        ns_per_access = total_ns / (iterations * num_accesses)
        # Bandwidth: we "use" one cache line per access
        accesses_per_sec = 1e9 / ns_per_access if ns_per_access > 0 else 0
        bandwidth_mbs = (accesses_per_sec * CACHE_LINE_SIZE) / (1024 * 1024)

        results.append({
            "stride_cachelines": stride_cl,
            "stride_bytes": stride_bytes,
            "ns_per_access": round(ns_per_access, 1),
            "bandwidth_mbs": round(bandwidth_mbs, 1),
        })

    # Print table
    print(f"  {'Stride (CLs)':>13} {'Stride (B)':>11} {'ns/access':>11} {'BW (MB/s)':>11}")
    print("  " + "-" * 50)
    for r in results:
        print(f"  {r['stride_cachelines']:>13} {r['stride_bytes']:>11} "
              f"{r['ns_per_access']:>11.1f} {r['bandwidth_mbs']:>11.1f}")
    print()
    print("  Insight: The hardware prefetcher typically tracks strides up to")
    print("  about 2KB (32 cache lines). Beyond that, ns/access increases")
    print("  and bandwidth drops as the prefetcher can no longer predict")
    print("  the access pattern.")
    return results


def solution_4(num_keys=1_000_000, num_lookups=10_000):
    """Cache-line-aware search tree vs binary search."""
    import bisect

    # --- Sorted array with standard binary search ---
    sorted_keys = sorted(random.sample(range(num_keys * 10), num_keys))
    lookup_targets = [random.choice(sorted_keys) for _ in range(num_lookups)]

    start = time.perf_counter_ns()
    for target in lookup_targets:
        bisect.bisect_left(sorted_keys, target)
    binary_ns = time.perf_counter_ns() - start

    # --- B-tree style: block search in groups of KEYS_PER_NODE ---
    # Each "node" holds keys that fit in one cache line (8 bytes per int64)
    KEYS_PER_NODE = CACHE_LINE_SIZE // 8 - 1  # 7 keys, 1 slot for metadata

    def block_search(arr, target):
        """Search sorted array by examining blocks of KEYS_PER_NODE keys.
        Within each block, do a linear scan (fits in one cache line).
        Across blocks, do a binary-search-like narrowing."""
        lo, hi = 0, len(arr) - 1
        while lo <= hi:
            span = hi - lo + 1
            if span <= KEYS_PER_NODE:
                # Linear scan within one cache line
                for i in range(lo, hi + 1):
                    if arr[i] >= target:
                        return i
                return hi + 1

            # Pick a block-aligned midpoint and scan one block
            mid = lo + (span // 2)
            # Align to block boundary
            block_start = mid - (mid % KEYS_PER_NODE)
            block_end = min(block_start + KEYS_PER_NODE - 1, hi)

            # Scan the block
            if target <= arr[block_start]:
                hi = block_start - 1
            elif target > arr[block_end]:
                lo = block_end + 1
            else:
                # Target is within this block -- linear scan
                for i in range(block_start, block_end + 1):
                    if arr[i] >= target:
                        return i
                return block_end + 1
        return lo

    start = time.perf_counter_ns()
    for target in lookup_targets:
        block_search(sorted_keys, target)
    btree_ns = time.perf_counter_ns() - start

    binary_per = binary_ns / num_lookups
    btree_per = btree_ns / num_lookups
    speedup = binary_per / btree_per if btree_per > 0 else float("inf")

    result = {
        "binary_search_ns": round(binary_per, 1),
        "btree_search_ns": round(btree_per, 1),
        "speedup": round(speedup, 2),
    }

    print(f"  Binary search:      {binary_per:>10.1f} ns/lookup")
    print(f"  Block (B-tree) search: {btree_per:>7.1f} ns/lookup")
    print(f"  Speedup:            {speedup:.2f}x")
    print(f"  (keys={num_keys:,}, lookups={num_lookups:,}, "
          f"keys_per_node={KEYS_PER_NODE})")
    print()
    print("  Note: Python's bisect is C-optimized, so the pure-Python block")
    print("  search may not win here. In C/C++, the B-tree layout with")
    print("  cache-line-sized nodes produces ~2-3x fewer cache misses than")
    print("  binary search on large arrays, because each node visit touches")
    print("  exactly one cache line (7 comparisons per cache miss vs 1).")
    print("  The Eytzinger layout further improves this by mapping BFS order")
    print("  to a flat array for implicit child pointers.")
    return result


def solution_5(num_elements=500_000, iterations=3):
    """Pointer chasing vs flat array with prefetcher explanation."""
    # Build data
    data_values = array.array("q", [random.randint(-1000, 1000)
                                     for _ in range(num_elements)])

    # Build cyclic permutation for pointer chasing
    perm = list(range(num_elements))
    random.shuffle(perm)
    next_arr = array.array("i", [0] * num_elements)
    for i in range(num_elements):
        next_arr[perm[i]] = perm[(i + 1) % num_elements]

    flat_total_ns = 0
    chase_total_ns = 0

    for _ in range(iterations):
        # --- Flat sequential sum ---
        start = time.perf_counter_ns()
        flat_sum = 0
        for i in range(num_elements):
            flat_sum += data_values[i]
        flat_total_ns += time.perf_counter_ns() - start

        # --- Pointer chasing sum ---
        start = time.perf_counter_ns()
        chase_sum = 0
        idx = 0
        for _ in range(num_elements):
            chase_sum += data_values[idx]
            idx = next_arr[idx]
        chase_total_ns += time.perf_counter_ns() - start

    flat_ns = flat_total_ns / (iterations * num_elements)
    chase_ns = chase_total_ns / (iterations * num_elements)
    ratio = chase_ns / flat_ns if flat_ns > 0 else float("inf")

    result = {
        "flat_ns_per_element": round(flat_ns, 1),
        "chase_ns_per_element": round(chase_ns, 1),
        "ratio": round(ratio, 2),
    }

    print(f"  Flat sequential:    {flat_ns:>8.1f} ns/element")
    print(f"  Pointer chasing:    {chase_ns:>8.1f} ns/element")
    print(f"  Ratio (chase/flat): {ratio:.2f}x slower")
    print()
    print("  WHY THE FLAT VERSION WINS -- Prefetcher Behavior:")
    print("  -" * 30)
    print("  FLAT ARRAY: The hardware prefetcher detects a stride-1 pattern")
    print("  (consecutive 8-byte reads). It prefetches upcoming cache lines")
    print("  into L1/L2 BEFORE the CPU demands them, hiding DRAM latency.")
    print("  The access stream is perfectly predictable: addr, addr+8, addr+16...")
    print()
    print("  POINTER CHASING: The next address to read depends on the VALUE")
    print("  loaded from the current address: next = next_arr[current].")
    print("  The CPU cannot compute the next address until the current load")
    print("  completes. No stride pattern exists, so the hardware prefetcher")
    print("  is useless. Each access is a full cache miss (~60-100ns DRAM")
    print("  latency) serialized one after another.")
    print()
    print("  HFT RELEVANCE: This is why order book implementations prefer")
    print("  flat arrays or arena-allocated structures over pointer-heavy")
    print("  data structures like std::map (red-black tree). The prefetcher")
    print("  is one of the CPU's most powerful latency-hiding mechanisms,")
    print("  but only if your data layout cooperates.")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 32: PREFETCHING")
    print("=" * 60)

    print("\n--- Solution 1: Sequential vs Random Access ---")
    # Use smaller sizes for quick demo; increase for more dramatic results
    solution_1(sizes_mb=[1, 4, 16])

    print("\n--- Solution 2: Prefetch-Friendly Linked List ---")
    solution_2(num_elements=50_000)

    print("\n--- Solution 3: Stride Access Benchmark ---")
    solution_3(array_size_mb=16)

    print("\n--- Solution 4: Cache-Line-Aware Search ---")
    solution_4(num_keys=500_000, num_lookups=5_000)

    print("\n--- Solution 5: Pointer Chasing vs Flat Array ---")
    solution_5(num_elements=200_000, iterations=2)

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
