#!/usr/bin/env python3
"""
Exercise -- Day 64: Huge Pages in Practice
============================================
Phase 8: Low Latency

Focus: TLB coverage math, page table walk depth, THP vs explicit huge pages,
       HugeTLB reservation, internal fragmentation, virtual address bit field
       breakdown. Core knowledge for HFT systems where TLB misses on the hot
       path translate directly to added microseconds of latency.

Prerequisites: os, time, math, struct, random, array

Instructions:
  1. Read each quiz question and try to answer before checking the answer.
  2. Implement each exercise function (exercise_1 through exercise_5).
  3. Compare your output with the provided solutions.
  4. Run: python exercise_day_64.py          (all solutions)
         python exercise_day_64.py <N>       (single exercise)
"""

import os
import sys
import time
import math
import struct
import random
import array
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ QUESTIONS
# =============================================================================

QUIZ = """
+======================================================================+
|           DAY 64 QUIZ: HUGE PAGES IN PRACTICE                        |
+======================================================================+

Q1. A system has a 1536-entry STLB. How many 2MB huge pages are needed
    to cover a 1 GB working set, and what fraction of the STLB does
    this consume?

    A) 256 pages, using 256/1536 = 16.7% of the STLB
    B) 512 pages, using 512/1536 = 33.3% of the STLB
    C) 1024 pages, using 1024/1536 = 66.7% of the STLB
    D) 1536 pages, using 100% of the STLB

Q2. Why do HFT firms disable Transparent Huge Pages (THP) even though
    huge pages reduce TLB misses?

    A) THP uses more physical memory than explicit huge pages
    B) THP's khugepaged background compaction thread causes
       unpredictable stalls of 10-100ms when it runs, which is
       catastrophic for microsecond-level latency requirements
    C) THP only works with 1GB pages, which waste too much memory
    D) THP requires root privileges that trading processes lack

Q3. How many levels of page table walk are required for a 4KB page
    versus a 2MB huge page on x86-64?

    A) 4KB: 3 levels, 2MB: 2 levels
    B) 4KB: 4 levels, 2MB: 4 levels (same)
    C) 4KB: 4 levels (PML4->PDPT->PD->PT), 2MB: 3 levels
       (PML4->PDPT->PD) -- saving ~5ns per avoided level
    D) 4KB: 5 levels, 2MB: 3 levels

Q4. A process allocates 100 KB using a single 2MB huge page.
    How much memory is wasted due to internal fragmentation?

    A) 100 KB
    B) 1948 KB (1.9 MB)
    C) 2048 KB (2 MB)
    D) 0 KB -- the OS reclaims unused portions

Q5. How does MAP_HUGETLB differ from THP in terms of determinism
    for latency-sensitive applications?

    A) They are identical -- both provide the same latency guarantees
    B) MAP_HUGETLB pages are allocated upfront at mmap time from a
       pre-reserved pool, so there is no runtime compaction or
       defragmentation. THP may trigger khugepaged at any time,
       causing unpredictable multi-millisecond stalls
    C) THP is more deterministic because the kernel optimizes
       placement automatically
    D) MAP_HUGETLB is slower because it requires system calls
"""

# =============================================================================
# QUIZ ANSWERS
# =============================================================================

QUIZ_ANSWERS = """
+======================================================================+
|           DAY 64 QUIZ ANSWERS                                        |
+======================================================================+

A1: (B) 512 pages, using 512/1536 = 33.3% of the STLB

    1 GB / 2 MB = 512 pages. With 1536 STLB entries, 512 entries
    covers the entire 1 GB working set using only 33.3% of the TLB.
    Compare: with 4KB pages you would need 262,144 entries -- far
    exceeding the 1536-entry STLB, so you'd thrash constantly.
    TLB coverage: 4KB * 1536 = 6 MB vs 2MB * 1536 = 3 GB.

A2: (B) khugepaged compaction stalls of 10-100ms

    THP works by having the khugepaged kernel thread scan memory
    in the background, looking for opportunities to collapse
    contiguous 4KB pages into 2MB pages. When it runs, it must
    acquire locks, migrate pages, and update page tables -- causing
    stalls of 10-100ms. In HFT, where the entire order-to-trade
    pipeline must complete in single-digit microseconds, a 10ms
    stall is 10,000x the budget. HFT firms use explicit huge pages
    via MAP_HUGETLB / hugetlbfs and disable THP entirely:
      echo never > /sys/kernel/mm/transparent_hugepage/enabled

A3: (C) 4KB: 4 levels, 2MB: 3 levels (saving ~5ns per level)

    x86-64 virtual address translation for 4KB pages walks:
      PML4 (bits 47:39) -> PDPT (bits 38:30) -> PD (bits 29:21)
      -> PT (bits 20:12) -> Offset (bits 11:0)
    For 2MB pages, the PD entry directly maps the page, eliminating
    the PT level. The 21-bit offset (bits 20:0) covers the full
    2MB. For 1GB pages, the PDPT entry maps directly, needing only
    2 levels. Each level costs ~5ns (memory access), so:
      4KB: ~20ns, 2MB: ~15ns, 1GB: ~10ns per miss.

A4: (B) 1948 KB (1.9 MB)

    A 2MB page = 2048 KB. If only 100 KB is used, 2048 - 100 =
    1948 KB is wasted. This is internal fragmentation -- the
    allocation unit is larger than the request. Huge pages cannot
    be partially reclaimed. This is why huge pages are best for
    large, long-lived allocations (ring buffers, order books,
    shared memory regions), not small transient allocations.

A5: (B) MAP_HUGETLB is deterministic; THP is not

    MAP_HUGETLB allocates from a pre-reserved pool configured via
    /proc/sys/vm/nr_hugepages. Pages are allocated at mmap() time,
    not lazily. If the pool is exhausted, mmap fails immediately
    (deterministic failure). THP, by contrast, may succeed initially
    with 4KB pages and then trigger background compaction via
    khugepaged at unpredictable times. For HFT: reserve huge pages
    at boot, allocate with MAP_HUGETLB, and disable THP entirely.
"""

# =============================================================================
# EXERCISE 1: TLB Coverage Calculator
# =============================================================================

"""
Exercise 1: TLB Coverage Calculator
-------------------------------------
Write a function that takes:
  - working_set_bytes: total memory the application actively touches
  - page_size: page size in bytes (4096, 2097152, or 1073741824)
  - tlb_entries: number of TLB entries available (e.g. 1536 for STLB)
  - accesses_per_sec: number of memory accesses per second

Returns a dict with:
  - pages_needed: number of pages to cover the working set
  - pages_covered: min(pages_needed, tlb_entries)
  - coverage_pct: percentage of working set covered by TLB
  - estimated_miss_rate: fraction of accesses that miss (1 - coverage_pct/100)
    assuming uniform random access pattern
  - walk_levels: page table walk depth for this page size
  - walk_cost_ns: cost of a single TLB miss (walk_levels * 5ns)
  - total_walk_overhead_us: estimated total walk overhead per second
    (miss_rate * accesses_per_sec * walk_cost_ns / 1000)
"""


def exercise_1(working_set_bytes, page_size, tlb_entries, accesses_per_sec):
    pass


# =============================================================================
# EXERCISE 2: Page Table Walk Simulator
# =============================================================================

"""
Exercise 2: Page Table Walk Simulator
---------------------------------------
Given a 48-bit virtual address, decompose it into page table index
fields for three page sizes: 4KB, 2MB, and 1GB.

For 4KB pages (4-level walk):
  PML4 index:   bits 47:39 (9 bits)
  PDPT index:   bits 38:30 (9 bits)
  PD index:     bits 29:21 (9 bits)
  PT index:     bits 20:12 (9 bits)
  Page offset:  bits 11:0  (12 bits)

For 2MB pages (3-level walk):
  PML4 index:   bits 47:39 (9 bits)
  PDPT index:   bits 38:30 (9 bits)
  PD index:     bits 29:21 (9 bits)
  Page offset:  bits 20:0  (21 bits)

For 1GB pages (2-level walk):
  PML4 index:   bits 47:39 (9 bits)
  PDPT index:   bits 38:30 (9 bits)
  Page offset:  bits 29:0  (30 bits)

Print each field with its bit range, decimal value, and hex value.
Show the walk steps and estimated cost.
"""


def exercise_2(virtual_address):
    pass


# =============================================================================
# EXERCISE 3: Huge Page Waste Calculator
# =============================================================================

"""
Exercise 3: Huge Page Waste Calculator
----------------------------------------
Given a list of allocation sizes (in bytes) and a page size, compute
the internal fragmentation for each allocation and the totals.

For each allocation:
  - pages_needed = ceil(alloc_size / page_size)
  - memory_used = pages_needed * page_size
  - wasted = memory_used - alloc_size

Return a dict with:
  - per_allocation: list of (alloc_size, pages_needed, memory_used, wasted)
  - total_pages: sum of all pages
  - total_memory: sum of all memory_used
  - total_wasted: sum of all wasted
  - waste_pct: total_wasted / total_memory * 100
  - recommendation: string advising whether huge pages help or hurt
"""


def exercise_3(allocation_sizes, page_size):
    pass


# =============================================================================
# EXERCISE 4: TLB Miss Cost Estimator
# =============================================================================

"""
Exercise 4: TLB Miss Cost Estimator
--------------------------------------
Simulate random memory accesses across working sets of different sizes.
For each working set size, estimate the TLB miss rate and total walk cost.

Parameters:
  - working_set_sizes: list of sizes in bytes to evaluate
  - page_size: page size in bytes
  - tlb_entries: number of TLB entries
  - num_accesses: number of simulated random accesses
  - walk_cost_ns: cost per page table walk level (default 5)

For each working set size:
  1. Generate num_accesses random addresses within [0, working_set_size)
  2. Track which pages are accessed; simulate a simple LRU/direct-mapped
     TLB by tracking the last tlb_entries distinct pages seen
  3. Count TLB hits and misses
  4. Compute miss rate and total overhead

Return results sorted by working set size.
"""


def exercise_4(working_set_sizes, page_size, tlb_entries, num_accesses=100000):
    pass


# =============================================================================
# EXERCISE 5: Huge Page Reservation Planner
# =============================================================================

"""
Exercise 5: Huge Page Reservation Planner
-------------------------------------------
Given a list of application memory requirements, recommend how many
2MB and 1GB huge pages to reserve and which allocations benefit most.

Input: list of dicts with:
  - name: allocation name (e.g. "order_book", "market_data_ring")
  - size_bytes: allocation size
  - lifetime: "persistent" or "transient"
  - access_pattern: "sequential", "random", or "mixed"

For each allocation, compute:
  - Whether it benefits from huge pages (large + persistent + random = best)
  - Waste with 2MB pages vs 1GB pages
  - A score (0-100) indicating benefit from huge pages

Output:
  - Per-allocation recommendation
  - Total 2MB pages to reserve
  - Total 1GB pages to reserve (only for very large allocations)
  - Suggested /proc/sys/vm/nr_hugepages value
  - Suggested kernel boot parameters
"""


def exercise_5(allocations):
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

PAGE_SIZE_NAMES = {
    4096: "4KB",
    2 * 1024 * 1024: "2MB",
    1024 * 1024 * 1024: "1GB",
}

WALK_DEPTHS = {
    4096: 4,
    2 * 1024 * 1024: 3,
    1024 * 1024 * 1024: 2,
}

NS_PER_WALK_LEVEL = 5


def solution_exercise_1():
    """TLB Coverage Calculator"""
    print("=" * 70)
    print("EXERCISE 1 SOLUTION: TLB Coverage Calculator")
    print("=" * 70)

    def tlb_coverage(working_set_bytes, page_size, tlb_entries, accesses_per_sec):
        pages_needed = math.ceil(working_set_bytes / page_size)
        pages_covered = min(pages_needed, tlb_entries)
        coverage_pct = (pages_covered / pages_needed) * 100 if pages_needed > 0 else 100.0

        # Miss rate under uniform random access: fraction of pages not in TLB
        miss_rate = max(0.0, 1.0 - (pages_covered / pages_needed)) if pages_needed > 0 else 0.0

        walk_levels = WALK_DEPTHS.get(page_size, 4)
        walk_cost_ns = walk_levels * NS_PER_WALK_LEVEL

        # Total overhead per second
        misses_per_sec = miss_rate * accesses_per_sec
        total_walk_overhead_ns = misses_per_sec * walk_cost_ns
        total_walk_overhead_us = total_walk_overhead_ns / 1000.0

        return {
            "pages_needed": pages_needed,
            "pages_covered": pages_covered,
            "coverage_pct": coverage_pct,
            "miss_rate": miss_rate,
            "walk_levels": walk_levels,
            "walk_cost_ns": walk_cost_ns,
            "total_walk_overhead_us": total_walk_overhead_us,
        }

    # Demo: compare page sizes for a 1GB working set
    working_set = 1 * 1024 * 1024 * 1024  # 1 GB
    tlb_entries = 1536
    accesses = 100_000_000  # 100M accesses/sec (typical HFT hot path)

    print(f"\nWorking set: {working_set / (1024**3):.1f} GB")
    print(f"TLB entries: {tlb_entries}")
    print(f"Access rate: {accesses:,}/sec")
    print()

    for ps in [4096, 2 * 1024 * 1024, 1024 * 1024 * 1024]:
        name = PAGE_SIZE_NAMES[ps]
        r = tlb_coverage(working_set, ps, tlb_entries, accesses)
        tlb_capacity = tlb_entries * ps
        print(f"  {name} pages:")
        print(f"    TLB capacity:       {tlb_capacity / (1024**2):.1f} MB "
              f"({tlb_capacity / (1024**3):.3f} GB)")
        print(f"    Pages needed:       {r['pages_needed']:,}")
        print(f"    Pages in TLB:       {r['pages_covered']:,}")
        print(f"    Coverage:           {r['coverage_pct']:.2f}%")
        print(f"    Miss rate:          {r['miss_rate']:.6f} "
              f"({r['miss_rate']*100:.4f}%)")
        print(f"    Walk depth:         {r['walk_levels']} levels "
              f"({r['walk_cost_ns']} ns/miss)")
        print(f"    Walk overhead/sec:  {r['total_walk_overhead_us']:,.1f} us "
              f"({r['total_walk_overhead_us']/1000:.2f} ms)")
        print()

    # Key insight
    print("  KEY INSIGHT:")
    print("  4KB pages: TLB covers only 6MB of the 1GB working set.")
    print("    => 99.4% miss rate => 99,414 us (99ms) of walk overhead/sec")
    print("  2MB pages: TLB covers 3GB, easily covering 1GB working set.")
    print("    => 0% miss rate => 0 us overhead")
    print("  This is why huge pages are non-negotiable for HFT.")
    print()


def solution_exercise_2():
    """Page Table Walk Simulator"""
    print("=" * 70)
    print("EXERCISE 2 SOLUTION: Page Table Walk Simulator")
    print("=" * 70)

    def extract_bits(value, high, low):
        """Extract bits [high:low] inclusive from value."""
        mask = (1 << (high - low + 1)) - 1
        return (value >> low) & mask

    def walk_4kb(vaddr):
        """4-level walk for 4KB pages."""
        pml4   = extract_bits(vaddr, 47, 39)
        pdpt   = extract_bits(vaddr, 38, 30)
        pd     = extract_bits(vaddr, 29, 21)
        pt     = extract_bits(vaddr, 20, 12)
        offset = extract_bits(vaddr, 11, 0)
        return [
            ("PML4 index",  47, 39, pml4),
            ("PDPT index",  38, 30, pdpt),
            ("PD index",    29, 21, pd),
            ("PT index",    20, 12, pt),
            ("Page offset", 11,  0, offset),
        ]

    def walk_2mb(vaddr):
        """3-level walk for 2MB pages."""
        pml4   = extract_bits(vaddr, 47, 39)
        pdpt   = extract_bits(vaddr, 38, 30)
        pd     = extract_bits(vaddr, 29, 21)
        offset = extract_bits(vaddr, 20, 0)
        return [
            ("PML4 index",  47, 39, pml4),
            ("PDPT index",  38, 30, pdpt),
            ("PD index",    29, 21, pd),
            ("Page offset", 20,  0, offset),
        ]

    def walk_1gb(vaddr):
        """2-level walk for 1GB pages."""
        pml4   = extract_bits(vaddr, 47, 39)
        pdpt   = extract_bits(vaddr, 38, 30)
        offset = extract_bits(vaddr, 29, 0)
        return [
            ("PML4 index",  47, 39, pml4),
            ("PDPT index",  38, 30, pdpt),
            ("Page offset", 29,  0, offset),
        ]

    def simulate_walk(vaddr):
        print(f"\n  Virtual address: 0x{vaddr:012X} ({vaddr})")
        print(f"  Binary: {vaddr:048b}")
        print()

        for label, walk_fn, depth, page_size in [
            ("4KB pages (4-level walk)", walk_4kb, 4, "4KB"),
            ("2MB pages (3-level walk)", walk_2mb, 3, "2MB"),
            ("1GB pages (2-level walk)", walk_1gb, 2, "1GB"),
        ]:
            print(f"  --- {label} ---")
            fields = walk_fn(vaddr)
            for name, high, low, val in fields:
                width = high - low + 1
                is_walk_step = "offset" not in name.lower()
                marker = " <-- memory access (~5ns)" if is_walk_step else " <-- final byte"
                print(f"    {name:16s} [bits {high:2d}:{low:2d}] "
                      f"({width:2d} bits) = {val:5d} (0x{val:04X}){marker}")
            cost = depth * NS_PER_WALK_LEVEL
            print(f"    Walk cost: {depth} levels x {NS_PER_WALK_LEVEL}ns = {cost}ns")
            print()

    # Demo with several addresses
    test_addrs = [
        0x00007F4A3B2C1D0E,  # Typical userspace address
        0x0000000000601000,  # Typical .data segment
        0x00007FFE5C3B2A10,  # Typical stack address
    ]

    for addr in test_addrs:
        simulate_walk(addr)

    print("  KEY INSIGHT:")
    print("  Each eliminated walk level saves ~5ns on a TLB miss.")
    print("  For HFT with millions of accesses/sec, the difference between")
    print("  4-level and 3-level walks on frequent misses is significant.")
    print("  1GB pages eliminate 2 levels, but waste memory on small regions.")
    print()


def solution_exercise_3():
    """Huge Page Waste Calculator"""
    print("=" * 70)
    print("EXERCISE 3 SOLUTION: Huge Page Waste Calculator")
    print("=" * 70)

    def calc_waste(allocation_sizes, page_size):
        per_allocation = []
        total_pages = 0
        total_memory = 0
        total_wasted = 0
        total_requested = 0

        for alloc_size in allocation_sizes:
            pages = math.ceil(alloc_size / page_size)
            mem_used = pages * page_size
            wasted = mem_used - alloc_size
            per_allocation.append((alloc_size, pages, mem_used, wasted))
            total_pages += pages
            total_memory += mem_used
            total_wasted += wasted
            total_requested += alloc_size

        waste_pct = (total_wasted / total_memory * 100) if total_memory > 0 else 0.0

        if waste_pct > 50:
            recommendation = ("POOR FIT: Over 50% waste. These allocations are "
                              "too small for this page size. Use smaller pages "
                              "or consolidate allocations into larger regions.")
        elif waste_pct > 25:
            recommendation = ("MARGINAL: 25-50% waste. Consider padding allocations "
                              "to page boundaries or using a mix of page sizes.")
        elif waste_pct > 10:
            recommendation = ("ACCEPTABLE: 10-25% waste. Huge pages likely provide "
                              "net benefit despite fragmentation overhead.")
        else:
            recommendation = ("EXCELLENT: Under 10% waste. These allocations align "
                              "well with the page size. Use huge pages.")

        return {
            "per_allocation": per_allocation,
            "total_pages": total_pages,
            "total_memory": total_memory,
            "total_requested": total_requested,
            "total_wasted": total_wasted,
            "waste_pct": waste_pct,
            "recommendation": recommendation,
        }

    ps_name = PAGE_SIZE_NAMES
    page_2mb = 2 * 1024 * 1024

    # Scenario 1: Well-sized allocations (HFT-typical)
    hft_allocs = [
        64 * 1024 * 1024,    # 64 MB order book
        128 * 1024 * 1024,   # 128 MB market data ring buffer
        32 * 1024 * 1024,    # 32 MB strategy state
        256 * 1024 * 1024,   # 256 MB historical data cache
    ]
    alloc_names_hft = ["Order book (64MB)", "Market data ring (128MB)",
                       "Strategy state (32MB)", "History cache (256MB)"]

    print(f"\n  Scenario 1: HFT-typical large allocations with 2MB pages")
    print(f"  {'Allocation':<30s} {'Size':>12s} {'Pages':>6s} "
          f"{'Used':>12s} {'Wasted':>12s} {'Waste%':>7s}")
    print(f"  {'-'*79}")
    r = calc_waste(hft_allocs, page_2mb)
    for i, (alloc_sz, pages, mem_used, wasted) in enumerate(r["per_allocation"]):
        wpct = (wasted / mem_used * 100) if mem_used > 0 else 0
        print(f"  {alloc_names_hft[i]:<30s} {alloc_sz/1024**2:>9.1f} MB "
              f"{pages:>6d} {mem_used/1024**2:>9.1f} MB "
              f"{wasted/1024**2:>9.3f} MB {wpct:>6.2f}%")
    print(f"  {'-'*79}")
    print(f"  {'TOTAL':<30s} {r['total_requested']/1024**2:>9.1f} MB "
          f"{r['total_pages']:>6d} {r['total_memory']/1024**2:>9.1f} MB "
          f"{r['total_wasted']/1024**2:>9.3f} MB {r['waste_pct']:>6.2f}%")
    print(f"  Recommendation: {r['recommendation']}")
    print()

    # Scenario 2: Poorly-sized small allocations
    small_allocs = [
        100 * 1024,     # 100 KB
        50 * 1024,      # 50 KB
        300 * 1024,     # 300 KB
        8 * 1024,       # 8 KB
        1024,           # 1 KB
    ]
    alloc_names_small = ["Config (100KB)", "Logging buf (50KB)",
                         "Temp buffer (300KB)", "Counters (8KB)",
                         "Flags (1KB)"]

    print(f"  Scenario 2: Small allocations with 2MB pages (bad fit)")
    print(f"  {'Allocation':<30s} {'Size':>12s} {'Pages':>6s} "
          f"{'Used':>12s} {'Wasted':>12s} {'Waste%':>7s}")
    print(f"  {'-'*79}")
    r2 = calc_waste(small_allocs, page_2mb)
    for i, (alloc_sz, pages, mem_used, wasted) in enumerate(r2["per_allocation"]):
        wpct = (wasted / mem_used * 100) if mem_used > 0 else 0
        print(f"  {alloc_names_small[i]:<30s} {alloc_sz/1024:>9.1f} KB "
              f"{pages:>6d} {mem_used/1024**2:>9.1f} MB "
              f"{wasted/1024**2:>9.3f} MB {wpct:>6.2f}%")
    print(f"  {'-'*79}")
    print(f"  {'TOTAL':<30s} {r2['total_requested']/1024:>9.1f} KB "
          f"{r2['total_pages']:>6d} {r2['total_memory']/1024**2:>9.1f} MB "
          f"{r2['total_wasted']/1024**2:>9.3f} MB {r2['waste_pct']:>6.2f}%")
    print(f"  Recommendation: {r2['recommendation']}")
    print()

    print("  KEY INSIGHT:")
    print("  Huge pages shine for large, page-aligned allocations.")
    print("  Using 2MB pages for 1KB allocations wastes 99.95% of memory.")
    print("  HFT practice: pool small allocations into a single huge-page-backed")
    print("  arena, so the huge page is fully utilized.")
    print()


def solution_exercise_4():
    """TLB Miss Cost Estimator"""
    print("=" * 70)
    print("EXERCISE 4 SOLUTION: TLB Miss Cost Estimator")
    print("=" * 70)

    def estimate_tlb_cost(working_set_sizes, page_size, tlb_entries,
                          num_accesses=100000, walk_cost_per_level=5):
        walk_levels = WALK_DEPTHS.get(page_size, 4)
        walk_cost_ns = walk_levels * walk_cost_per_level
        results = []

        for ws_size in working_set_sizes:
            total_pages = math.ceil(ws_size / page_size)

            # Simulate random accesses with a direct-mapped TLB model
            # Track unique pages in a set limited to tlb_entries (FIFO eviction)
            tlb = set()
            tlb_order = []  # for FIFO eviction
            hits = 0
            misses = 0

            random.seed(42)  # reproducible results
            for _ in range(num_accesses):
                addr = random.randint(0, ws_size - 1)
                page_num = addr // page_size

                if page_num in tlb:
                    hits += 1
                else:
                    misses += 1
                    if len(tlb) >= tlb_entries:
                        # Evict oldest entry (FIFO)
                        evict = tlb_order.pop(0)
                        tlb.discard(evict)
                    tlb.add(page_num)
                    tlb_order.append(page_num)

            miss_rate = misses / num_accesses
            total_walk_ns = misses * walk_cost_ns
            total_walk_us = total_walk_ns / 1000.0

            # Analytical estimate for comparison
            analytical_miss_rate = max(0.0, 1.0 - min(1.0, tlb_entries / total_pages))

            results.append({
                "working_set": ws_size,
                "total_pages": total_pages,
                "hits": hits,
                "misses": misses,
                "miss_rate": miss_rate,
                "analytical_miss_rate": analytical_miss_rate,
                "walk_cost_ns": walk_cost_ns,
                "total_walk_ns": total_walk_ns,
                "total_walk_us": total_walk_us,
            })

        return results

    # Compare 4KB vs 2MB pages across working set sizes
    working_sets = [
        1 * 1024 * 1024,       # 1 MB
        4 * 1024 * 1024,       # 4 MB
        16 * 1024 * 1024,      # 16 MB
        64 * 1024 * 1024,      # 64 MB
        256 * 1024 * 1024,     # 256 MB
        1024 * 1024 * 1024,    # 1 GB
    ]
    tlb_entries = 1536
    num_acc = 50000  # keep runtime reasonable

    for ps in [4096, 2 * 1024 * 1024]:
        ps_label = PAGE_SIZE_NAMES[ps]
        tlb_cap = tlb_entries * ps
        print(f"\n  Page size: {ps_label}  |  TLB entries: {tlb_entries}  |  "
              f"TLB capacity: {tlb_cap / (1024**2):.0f} MB")
        print(f"  {'Working Set':>12s} {'Pages':>8s} {'Simulated':>10s} "
              f"{'Analytical':>10s} {'Walk Cost':>12s} {'Total Walk':>12s}")
        print(f"  {'':>12s} {'':>8s} {'Miss Rate':>10s} "
              f"{'Miss Rate':>10s} {'per Miss':>12s} {'(50K acc)':>12s}")
        print(f"  {'-'*72}")

        results = estimate_tlb_cost(working_sets, ps, tlb_entries, num_acc)
        for r in results:
            ws_label = f"{r['working_set'] / (1024**2):.0f} MB"
            if r['working_set'] >= 1024 * 1024 * 1024:
                ws_label = f"{r['working_set'] / (1024**3):.0f} GB"
            print(f"  {ws_label:>12s} {r['total_pages']:>8,d} "
                  f"{r['miss_rate']:>9.4f}% "  # note: this is a fraction, not %
                  f"{r['analytical_miss_rate']:>9.4f}% "
                  f"{r['walk_cost_ns']:>9d} ns "
                  f"{r['total_walk_us']:>9.1f} us")
        print()

    print("  KEY INSIGHT:")
    print("  With 4KB pages, TLB covers 6MB. Beyond that, miss rate climbs")
    print("  rapidly. A 1GB working set with 4KB pages has ~99.4% miss rate.")
    print("  With 2MB pages, TLB covers 3GB -- a 1GB working set fits entirely,")
    print("  giving near-zero miss rate. The walk cost difference is dramatic:")
    print("  potentially milliseconds of overhead per second eliminated.")
    print()


def solution_exercise_5():
    """Huge Page Reservation Planner"""
    print("=" * 70)
    print("EXERCISE 5 SOLUTION: Huge Page Reservation Planner")
    print("=" * 70)

    PAGE_2MB = 2 * 1024 * 1024
    PAGE_1GB = 1024 * 1024 * 1024

    def plan_reservations(allocations):
        recommendations = []
        total_2mb_pages = 0
        total_1gb_pages = 0

        for alloc in allocations:
            name = alloc["name"]
            size = alloc["size_bytes"]
            lifetime = alloc.get("lifetime", "persistent")
            access = alloc.get("access_pattern", "random")

            # Score calculation (0-100):
            #   Size contribution: larger = better for huge pages
            #   Lifetime: persistent = +30, transient = +5
            #   Access pattern: random = +30 (most TLB pressure),
            #                   mixed = +20, sequential = +10
            score = 0

            # Size score (0-40): log-scaled, 2MB = 10, 1GB = 40
            if size >= PAGE_1GB:
                size_score = 40
            elif size >= 256 * 1024 * 1024:
                size_score = 35
            elif size >= 64 * 1024 * 1024:
                size_score = 30
            elif size >= 16 * 1024 * 1024:
                size_score = 25
            elif size >= PAGE_2MB:
                size_score = 15
            elif size >= 512 * 1024:
                size_score = 5
            else:
                size_score = 0
            score += size_score

            # Lifetime score
            if lifetime == "persistent":
                score += 30
            else:
                score += 5

            # Access pattern score
            access_scores = {"random": 30, "mixed": 20, "sequential": 10}
            score += access_scores.get(access, 15)

            # Determine page size recommendation
            pages_2mb = math.ceil(size / PAGE_2MB)
            waste_2mb = pages_2mb * PAGE_2MB - size
            waste_2mb_pct = (waste_2mb / (pages_2mb * PAGE_2MB)) * 100

            pages_1gb = math.ceil(size / PAGE_1GB)
            waste_1gb = pages_1gb * PAGE_1GB - size
            waste_1gb_pct = (waste_1gb / (pages_1gb * PAGE_1GB)) * 100

            use_1gb = (size >= PAGE_1GB // 2 and waste_1gb_pct < 50
                       and score >= 60)
            use_2mb = score >= 30 and waste_2mb_pct < 75
            use_hugepages = use_2mb or use_1gb

            if use_1gb:
                total_1gb_pages += pages_1gb
                page_rec = f"1GB pages x {pages_1gb}"
            elif use_2mb:
                total_2mb_pages += pages_2mb
                page_rec = f"2MB pages x {pages_2mb}"
            else:
                page_rec = "4KB pages (standard)"

            if not use_hugepages:
                reason = []
                if size < PAGE_2MB:
                    reason.append("too small (< 2MB)")
                if lifetime == "transient":
                    reason.append("transient lifetime")
                if waste_2mb_pct > 75:
                    reason.append(f"high waste ({waste_2mb_pct:.0f}%)")
                skip_reason = "; ".join(reason) if reason else "low score"
            else:
                skip_reason = None

            recommendations.append({
                "name": name,
                "size_bytes": size,
                "score": score,
                "recommendation": page_rec,
                "use_hugepages": use_hugepages,
                "skip_reason": skip_reason,
                "pages_2mb": pages_2mb if use_2mb and not use_1gb else 0,
                "pages_1gb": pages_1gb if use_1gb else 0,
                "waste_2mb_pct": waste_2mb_pct,
                "waste_1gb_pct": waste_1gb_pct,
            })

        # Sort by score descending (highest benefit first)
        recommendations.sort(key=lambda x: x["score"], reverse=True)

        return {
            "recommendations": recommendations,
            "total_2mb_pages": total_2mb_pages,
            "total_1gb_pages": total_1gb_pages,
        }

    # Demo: typical HFT system allocations
    allocations = [
        {"name": "order_book",
         "size_bytes": 128 * 1024 * 1024,
         "lifetime": "persistent",
         "access_pattern": "random"},
        {"name": "market_data_ring",
         "size_bytes": 256 * 1024 * 1024,
         "lifetime": "persistent",
         "access_pattern": "sequential"},
        {"name": "strategy_state",
         "size_bytes": 64 * 1024 * 1024,
         "lifetime": "persistent",
         "access_pattern": "mixed"},
        {"name": "historical_cache",
         "size_bytes": 2 * 1024 * 1024 * 1024,
         "lifetime": "persistent",
         "access_pattern": "random"},
        {"name": "temp_calc_buffer",
         "size_bytes": 512 * 1024,
         "lifetime": "transient",
         "access_pattern": "sequential"},
        {"name": "config_data",
         "size_bytes": 32 * 1024,
         "lifetime": "persistent",
         "access_pattern": "sequential"},
        {"name": "connection_pool",
         "size_bytes": 4 * 1024 * 1024,
         "lifetime": "persistent",
         "access_pattern": "random"},
    ]

    result = plan_reservations(allocations)

    print(f"\n  {'Allocation':<22s} {'Size':>10s} {'Score':>6s} "
          f"{'Recommendation':<20s} {'2MB Waste':>10s} {'1GB Waste':>10s}")
    print(f"  {'-'*80}")

    for rec in result["recommendations"]:
        size = rec["size_bytes"]
        if size >= 1024 * 1024 * 1024:
            size_str = f"{size / (1024**3):.1f} GB"
        elif size >= 1024 * 1024:
            size_str = f"{size / (1024**2):.0f} MB"
        else:
            size_str = f"{size / 1024:.0f} KB"

        marker = "*" if rec["use_hugepages"] else " "
        print(f"  {marker}{rec['name']:<21s} {size_str:>10s} {rec['score']:>5d} "
              f"{rec['recommendation']:<20s} "
              f"{rec['waste_2mb_pct']:>8.1f}% "
              f"{rec['waste_1gb_pct']:>8.1f}%")
        if rec["skip_reason"]:
            print(f"   {'':>21s} {'':>10s} {'':>5s}  "
                  f"Skip reason: {rec['skip_reason']}")

    print(f"\n  {'='*80}")
    print(f"  RESERVATION SUMMARY:")
    print(f"    2MB huge pages needed: {result['total_2mb_pages']}")
    print(f"    1GB huge pages needed: {result['total_1gb_pages']}")
    total_2mb_mem = result["total_2mb_pages"] * 2
    total_1gb_mem = result["total_1gb_pages"]
    print(f"    Total huge page memory: "
          f"{total_2mb_mem} MB (2MB pages) + "
          f"{total_1gb_mem} GB (1GB pages)")
    print()
    print(f"  KERNEL CONFIGURATION:")
    print(f"    # Reserve 2MB huge pages (add to /etc/sysctl.conf):")
    print(f"    vm.nr_hugepages = {result['total_2mb_pages']}")
    print()
    print(f"    # Boot parameters (add to GRUB_CMDLINE_LINUX):")
    params = [f"hugepagesz=2M hugepages={result['total_2mb_pages']}"]
    if result["total_1gb_pages"] > 0:
        params.append(f"hugepagesz=1G hugepages={result['total_1gb_pages']}")
    params.append("transparent_hugepage=never")
    for p in params:
        print(f"    {p}")
    print()
    print(f"    # Verify after boot:")
    print(f"    cat /proc/meminfo | grep -i huge")
    print(f"    cat /proc/sys/vm/nr_hugepages")
    print()
    print("  KEY INSIGHT:")
    print("  Not all allocations benefit from huge pages. The ideal candidate")
    print("  is large (>= 2MB), persistent, and randomly accessed. Small or")
    print("  transient allocations should stay on 4KB pages to avoid waste.")
    print("  Always disable THP and use explicit reservations for determinism.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print(QUIZ)
    print(QUIZ_ANSWERS)

    solutions = [
        ("Exercise 1: TLB Coverage Calculator", solution_exercise_1),
        ("Exercise 2: Page Table Walk Simulator", solution_exercise_2),
        ("Exercise 3: Huge Page Waste Calculator", solution_exercise_3),
        ("Exercise 4: TLB Miss Cost Estimator", solution_exercise_4),
        ("Exercise 5: Huge Page Reservation Planner", solution_exercise_5),
    ]

    if len(sys.argv) > 1:
        try:
            idx = int(sys.argv[1]) - 1
            if 0 <= idx < len(solutions):
                name, func = solutions[idx]
                print(f"\nRunning {name}...\n")
                func()
            else:
                print(f"Invalid exercise number. Use 1-{len(solutions)}")
        except ValueError:
            print("Usage: python exercise_day_64.py [exercise_number]")
    else:
        for name, func in solutions:
            print(f"\nRunning {name}...")
            func()
