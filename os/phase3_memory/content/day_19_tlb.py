#!/usr/bin/env python3
"""
Day 19: TLB (Translation Lookaside Buffer)

=============================================================================
THEORY: THE TRANSLATION LOOKASIDE BUFFER
=============================================================================

The TLB is the CPU's cache for page table entries. Without it, every memory
access would require 4 extra memory reads (on x86-64) just to walk the page
table. The TLB makes virtual memory practical.

PURPOSE
-------
Every instruction that touches memory needs address translation. At 3GHz
with 1-2 memory ops per instruction, that's 3-6 billion translations per
second. A 4-level page walk takes ~20ns (all cached) to ~100ns (cache miss).
Without TLB: memory bandwidth would drop by 5x or worse.

TLB STRUCTURE
-------------

    +-------------------------------------------------+
    |                    TLB                           |
    |  +----+--------+--------+-----+------+------+   |
    |  |ASID|  VPN   |  PFN   | Perm| Valid|Global|   |
    |  +----+--------+--------+-----+------+------+   |
    |  | 01 |0x7FF12 |0xABCD0 | RW  |  1   |  0   |   |
    |  | 01 |0x7FF13 |0x12340 | RO  |  1   |  0   |   |
    |  | 00 |0xFF100 |0x00100 | RW  |  1   |  1   |  <- kernel (global)
    |  | 02 |0x7FF12 |0x55550 | RW  |  1   |  0   |  <- diff process!
    |  |    |  ...   |  ...   | ... | ...  | ...  |   |
    |  +----+--------+--------+-----+------+------+   |
    +-------------------------------------------------+

    - Fully associative (L1 DTLB) or set-associative (L2 TLB)
    - Looked up in PARALLEL with the cache tag check

TLB HIERARCHY (typical modern x86-64):
----------------------------------------

    +------------------+----------+----------+-------------+
    | Level            | Entries  | Latency  | Associativity|
    +------------------+----------+----------+-------------+
    | L1 ITLB (4KB)   | 64-128   | 1 cycle  | 8-way       |
    | L1 DTLB (4KB)   | 64-72    | 1 cycle  | 4-way       |
    | L1 DTLB (2MB)   | 32       | 1 cycle  | 4-way       |
    | L2 STLB (4KB)   | 1024-2048| 7 cycles | 8-way       |
    | L2 STLB (2MB/1G)| 1024     | 7 cycles | 8-way       |
    +------------------+----------+----------+-------------+

TLB LOOKUP FLOW:
-----------------

    CPU generates Virtual Address
             |
             v
    +------------------+
    | Check L1 DTLB    |  ~1 cycle
    +------------------+
        |           |
      HIT         MISS
        |           |
        v           v
    Translate   +------------------+
    to PA       | Check L2 STLB    |  ~7 cycles
        |       +------------------+
        v           |           |
    Access        HIT         MISS
    Cache           |           |
                    v           v
                Translate   +------------------+
                to PA       | Page Table Walk  |  20-100+ cycles
                    |       | (4 mem accesses) |
                    v       +------------------+
                Access            |
                Cache             v
                            Insert into TLB
                            + translate

TLB FLUSH EVENTS:
------------------
1. Context switch (load new CR3) -- flushes all non-global entries
2. Page table modification (munmap, mprotect) -- targeted flush (INVLPG)
3. IPI-based shootdown -- flush TLB on other cores (expensive!)
4. Full flush -- writing to CR3 or INVPCID

PCID (Process Context Identifier) / ASID:
-------------------------------------------
- Problem: Context switch flushes TLB -> first instructions after switch
  all miss, causing a burst of page walks ("TLB cold start")
- Solution: Tag TLB entries with a 12-bit PCID (4096 possible IDs)
- CR3 load with PCID: only entries with a different PCID are invisible,
  no flush needed
- If the process was recently running, its TLB entries are still warm
- Intel introduced PCIDs; ARM uses ASIDs (similar concept)
- Kernel page-table isolation (KPTI/Meltdown mitigation) benefits heavily

TLB MISS COST:
---------------
    TLB L1 hit:      ~1 cycle    (~0.3ns at 3GHz)
    TLB L2 hit:      ~7 cycles   (~2.3ns)
    TLB miss (cached walk): ~20 cycles (~7ns)
    TLB miss (walk hits L2): ~60 cycles (~20ns)
    TLB miss (walk hits L3): ~150 cycles (~50ns)
    TLB miss (walk hits RAM): ~300 cycles (~100ns)

    In HFT: a single TLB miss in the hot path = 20-100ns added latency.
    At 10us target tick-to-trade, that's 0.2-1% of your budget PER MISS.

HFT RELEVANCE
--------------
- Huge pages (2MB): each TLB entry covers 512x more memory
  - 64 DTLB entries x 4KB = 256KB coverage (easily exceeded)
  - 32 DTLB entries x 2MB = 64MB coverage (typically sufficient)
- 1GB pages for very large datasets (market data, order books)
- Pre-fault all memory at startup to avoid runtime page faults
- Pin processes to cores to avoid cross-core TLB shootdowns
- Avoid memory layouts that cause TLB thrashing (many sparse pages)

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "What is a TLB and why is it critical for performance?"
A1: The TLB is a small, fast cache inside the CPU that stores recent virtual-
    to-physical address translations. Without it, every memory access would
    require a 4-level page table walk (4 extra memory accesses, 20-100ns).
    The TLB typically has 64-72 entries at L1 (1-cycle access) and 1024-2048
    at L2 (7 cycles). It's critical because memory access is the bottleneck
    in most programs -- if 99% of accesses hit the TLB, the 4-level page
    table cost is amortized away. In HFT, even a 0.1% TLB miss rate in the
    hot path can add microseconds of latency.

Q2: "When does the TLB get flushed? How can you avoid it?"
A2: TLB flushes occur on: (1) Context switch -- loading a new CR3 flushes
    all non-global entries. Mitigation: PCID/ASID tags let entries survive
    across switches. (2) Page table changes (munmap, mprotect) -- the OS
    issues INVLPG for specific addresses. (3) Cross-core shootdowns via IPI
    when one core changes a shared mapping. Avoidance strategies: pin threads
    to cores (no migration = no CR3 switch), use huge pages (fewer entries
    to refill), keep working set small, use PCID-aware kernel.

Q3: "How do huge pages help TLB performance?"
A3: With 4KB pages, a 64-entry L1 DTLB covers only 256KB. A typical HFT
    order book or market data structure easily exceeds this, causing constant
    TLB misses. With 2MB huge pages, the same 32-entry TLB covers 64MB --
    a 256x improvement in coverage. With 1GB pages, even a single TLB entry
    covers the entire working set. Additionally, huge pages reduce page table
    depth (2MB = 3 levels, 1GB = 2 levels), making TLB misses cheaper to
    resolve. The trade-off is internal fragmentation and reduced flexibility.

=============================================================================
"""

import os
import sys
import time
import mmap
import struct
import ctypes
import platform
import random
import array


# Page size constants
PAGE_4K = 4096
PAGE_2M = 2 * 1024 * 1024
PAGE_1G = 1024 * 1024 * 1024


def demo_1_tlb_stride_effects():
    """
    Demo 1: Measure the effect of memory access stride on performance.

    Accessing memory with stride=4KB touches a new page each time (each access
    may TLB-miss). Accessing with stride=64B (cache line) stays within fewer
    pages (more TLB hits). The difference reveals TLB miss overhead.
    """
    print("=" * 70)
    print("DEMO 1: TLB Effects via Stride-Based Memory Access")
    print("=" * 70)

    # Allocate a large buffer (64MB to exceed L2 TLB capacity)
    buf_size = 64 * 1024 * 1024  # 64MB
    num_accesses = 100_000

    # Use mmap for page-aligned allocation
    buf = mmap.mmap(-1, buf_size, access=mmap.ACCESS_WRITE)
    # Pre-fault all pages
    for i in range(0, buf_size, PAGE_4K):
        buf[i] = 0x42

    strides = [
        (64,     "64B (cache line - same page reuse)"),
        (512,    "512B (8 accesses per page)"),
        (4096,   "4KB (one access per page - every access = new page)"),
        (8192,   "8KB (skip pages)"),
        (65536,  "64KB (16 pages apart)"),
        (2097152, "2MB (huge page boundary)"),
    ]

    print(f"\n  Buffer size: {buf_size // (1024*1024)}MB")
    print(f"  Accesses per test: {num_accesses:,}")
    print(f"  {'Stride':<50s} {'Time (ms)':>10s} {'ns/access':>10s}")
    print("  " + "-" * 72)

    results = []
    for stride, label in strides:
        max_offset = buf_size - 1
        positions = []
        pos = 0
        for _ in range(num_accesses):
            positions.append(pos % max_offset)
            pos = (pos + stride) % max_offset

        # Warmup
        for p in positions[:1000]:
            _ = buf[p]

        # Timed run
        start = time.perf_counter_ns()
        for p in positions:
            _ = buf[p]
        elapsed_ns = time.perf_counter_ns() - start

        elapsed_ms = elapsed_ns / 1_000_000
        per_access = elapsed_ns / num_accesses
        results.append((label, elapsed_ms, per_access))

        print(f"  {label:<50s} {elapsed_ms:>10.2f} {per_access:>10.1f}")

    print()

    if len(results) >= 3:
        baseline = results[0][2]  # 64B stride
        page_stride = results[2][2]  # 4KB stride
        overhead = page_stride - baseline
        print(f"  Estimated TLB miss overhead: ~{overhead:.0f}ns per access")
        print(f"  (4KB stride ns/access - 64B stride ns/access)")
        print()
        print("  NOTE: Python overhead dominates these measurements. In C/C++,")
        print("  the difference would be more pronounced (10-100ns per TLB miss).")
        print("  The RELATIVE difference still demonstrates the TLB effect.")

    buf.close()
    print()


def demo_2_tlb_capacity_cliff():
    """
    Demo 2: Demonstrate TLB capacity effects.

    Access exactly N distinct pages in a loop. When N exceeds L1 DTLB entries
    (~64-72), access time should increase as TLB misses become common.
    When N exceeds L2 STLB (~1024-2048), it increases further.
    """
    print("=" * 70)
    print("DEMO 2: TLB Capacity Cliff")
    print("=" * 70)

    # Allocate enough memory
    max_pages = 4096
    buf_size = max_pages * PAGE_4K
    buf = mmap.mmap(-1, buf_size, access=mmap.ACCESS_WRITE)

    # Pre-fault
    for i in range(0, buf_size, PAGE_4K):
        buf[i] = 0x01

    # Test different numbers of pages
    page_counts = [4, 8, 16, 32, 48, 64, 96, 128, 256, 512, 1024, 2048, 4096]
    iterations = 50_000

    print(f"\n  Accessing N distinct pages, {iterations:,} total accesses each.")
    print(f"  L1 DTLB typically has 64-72 entries.")
    print(f"  L2 STLB typically has 1024-2048 entries.\n")
    print(f"  {'Pages':>8s} {'Coverage':>10s} {'Time (ms)':>10s} "
          f"{'ns/access':>10s} {'Relative':>10s}")
    print("  " + "-" * 52)

    base_time = None

    for n_pages in page_counts:
        # Build access pattern: cycle through N pages at stride = 4KB
        offsets = [(i * PAGE_4K) % buf_size for i in range(n_pages)]

        # Create access sequence
        accesses = []
        for i in range(iterations):
            accesses.append(offsets[i % n_pages])

        # Timed access
        start = time.perf_counter_ns()
        for off in accesses:
            _ = buf[off]
        elapsed = time.perf_counter_ns() - start

        elapsed_ms = elapsed / 1_000_000
        per_access = elapsed / iterations

        if base_time is None:
            base_time = per_access
        relative = per_access / base_time

        coverage = n_pages * 4
        if coverage >= 1024:
            cov_str = f"{coverage // 1024}MB"
        else:
            cov_str = f"{coverage}KB"

        marker = ""
        if n_pages == 64:
            marker = " <-- L1 DTLB typical capacity"
        elif n_pages == 1024:
            marker = " <-- L2 STLB typical threshold"

        print(f"  {n_pages:>8d} {cov_str:>10s} {elapsed_ms:>10.2f} "
              f"{per_access:>10.1f} {relative:>10.2f}x{marker}")

    buf.close()
    print()
    print("  Look for inflection points around 64 pages (L1 DTLB) and")
    print("  1024-2048 pages (L2 STLB). Python overhead masks the effect")
    print("  somewhat, but the trend should be visible.")
    print()


def demo_3_tlb_miss_cost_estimation():
    """
    Demo 3: Estimate TLB miss cost through comparative measurements.

    Compare sequential access (TLB-friendly) vs random page access
    (TLB-hostile) to estimate the per-miss cost.
    """
    print("=" * 70)
    print("DEMO 3: TLB Miss Cost Estimation")
    print("=" * 70)

    n_pages = 2048  # Well beyond L1/L2 TLB
    buf_size = n_pages * PAGE_4K
    iterations = 50_000

    buf = mmap.mmap(-1, buf_size, access=mmap.ACCESS_WRITE)
    # Pre-fault
    for i in range(0, buf_size, PAGE_4K):
        buf[i] = 0xFF

    # Pattern 1: Sequential (TLB-friendly, spatial locality)
    seq_offsets = [(i % n_pages) * PAGE_4K for i in range(iterations)]

    # Pattern 2: Random (TLB-hostile)
    rand_pages = list(range(n_pages))
    random.seed(42)
    random.shuffle(rand_pages)
    rand_offsets = [rand_pages[i % n_pages] * PAGE_4K for i in range(iterations)]

    # Pattern 3: Hot set -- only touch 32 pages (fits in L1 TLB)
    hot_pages = list(range(32))
    hot_offsets = [hot_pages[i % 32] * PAGE_4K for i in range(iterations)]

    patterns = [
        ("Hot 32 pages (fits L1 TLB)", hot_offsets),
        ("Sequential 2048 pages",      seq_offsets),
        ("Random 2048 pages",          rand_offsets),
    ]

    print(f"\n  {iterations:,} memory accesses across {n_pages} pages ({n_pages * 4 // 1024}MB)")
    print()
    print(f"  {'Pattern':<35s} {'Time (ms)':>10s} {'ns/access':>10s}")
    print("  " + "-" * 58)

    times = []
    for name, offsets in patterns:
        # Warmup
        for off in offsets[:2000]:
            _ = buf[off]

        start = time.perf_counter_ns()
        for off in offsets:
            _ = buf[off]
        elapsed = time.perf_counter_ns() - start

        elapsed_ms = elapsed / 1_000_000
        per_access = elapsed / iterations
        times.append(per_access)

        print(f"  {name:<35s} {elapsed_ms:>10.2f} {per_access:>10.1f}")

    print()
    if len(times) == 3:
        overhead = times[2] - times[0]
        print(f"  Estimated per-access TLB miss overhead: ~{overhead:.0f}ns")
        print(f"  (Random access - Hot set access)")
        print()
        print("  In native C code, TLB miss costs are typically:")
        print("    - L1 DTLB miss, L2 STLB hit:  ~7ns")
        print("    - L2 STLB miss, walk cached:   ~20ns")
        print("    - Full page walk to RAM:        ~100ns")

    buf.close()
    print()


def demo_4_pcid_simulation():
    """
    Demo 4: Simulate PCID (Process Context Identifier) tagged TLB.

    Without PCID: context switch flushes all entries -> cold start.
    With PCID: entries are tagged with process ID -> survive switch.
    """
    print("=" * 70)
    print("DEMO 4: PCID/ASID Simulation - Tagged TLB Entries")
    print("=" * 70)

    class TLBEntry:
        """A single TLB entry."""
        __slots__ = ['asid', 'vpn', 'pfn', 'valid', 'permissions', 'global_']

        def __init__(self, asid, vpn, pfn, permissions='RW', global_=False):
            self.asid = asid
            self.vpn = vpn
            self.pfn = pfn
            self.valid = True
            self.permissions = permissions
            self.global_ = global_

        def __repr__(self):
            g = " G" if self.global_ else ""
            v = " " if self.valid else "X"
            return (f"[{v}] ASID={self.asid:>2d} VPN={self.vpn:#08x} -> "
                    f"PFN={self.pfn:#08x} {self.permissions}{g}")

    class TLBSimulator:
        """Simulate a TLB with optional PCID/ASID support."""

        def __init__(self, capacity=16, use_pcid=False):
            self.capacity = capacity
            self.use_pcid = use_pcid
            self.entries = []
            self.hits = 0
            self.misses = 0
            self.flushes = 0
            self.current_asid = 0

        def lookup(self, vpn):
            """Look up a VPN in the TLB. Returns (hit, pfn)."""
            for entry in self.entries:
                if not entry.valid:
                    continue
                if entry.vpn != vpn:
                    continue
                # Check ASID match (or global entry)
                if self.use_pcid:
                    if entry.global_ or entry.asid == self.current_asid:
                        self.hits += 1
                        return True, entry.pfn
                else:
                    self.hits += 1
                    return True, entry.pfn

            self.misses += 1
            return False, None

        def insert(self, vpn, pfn, permissions='RW', global_=False):
            """Insert a new TLB entry (evicting LRU if full)."""
            entry = TLBEntry(self.current_asid, vpn, pfn, permissions, global_)
            if len(self.entries) >= self.capacity:
                # Evict oldest non-global entry
                for i, e in enumerate(self.entries):
                    if not e.global_:
                        self.entries.pop(i)
                        break
                else:
                    self.entries.pop(0)
            self.entries.append(entry)

        def context_switch(self, new_asid):
            """Simulate a context switch to a different process."""
            old_asid = self.current_asid
            self.current_asid = new_asid

            if not self.use_pcid:
                # Without PCID: flush all non-global entries
                self.entries = [e for e in self.entries if e.global_]
                self.flushes += 1
            else:
                # With PCID: no flush needed, ASID tag handles it
                pass

        def stats(self):
            total = self.hits + self.misses
            rate = self.hits / total * 100 if total > 0 else 0
            return {"hits": self.hits, "misses": self.misses,
                    "hit_rate": rate, "flushes": self.flushes}

    # Simulate workload: two processes alternating, accessing overlapping VPNs
    def run_workload(tlb, label):
        # Process A (ASID 1): accesses pages 0x1000-0x1007
        # Process B (ASID 2): accesses pages 0x1000-0x1007 (same VPNs!)
        proc_a_pages = list(range(0x1000, 0x1008))
        proc_b_pages = list(range(0x1000, 0x1008))

        # Also install a "kernel" global entry
        tlb.current_asid = 0
        tlb.insert(0xFFFF0, 0x00100, 'RW', global_=True)

        # Phase 1: Process A runs, fills TLB
        tlb.context_switch(1)
        for vpn in proc_a_pages:
            hit, _ = tlb.lookup(vpn)
            if not hit:
                pfn = 0xA0000 + (vpn - 0x1000)
                tlb.insert(vpn, pfn)

        # Re-access (should all hit)
        for vpn in proc_a_pages:
            tlb.lookup(vpn)

        # Phase 2: Context switch to Process B
        tlb.context_switch(2)
        for vpn in proc_b_pages:
            hit, _ = tlb.lookup(vpn)
            if not hit:
                pfn = 0xB0000 + (vpn - 0x1000)
                tlb.insert(vpn, pfn)

        for vpn in proc_b_pages:
            tlb.lookup(vpn)

        # Phase 3: Switch back to Process A
        tlb.context_switch(1)
        for vpn in proc_a_pages:
            hit, _ = tlb.lookup(vpn)
            if not hit:
                # Re-populate after flush
                pfn = 0xA0000 + (vpn - 0x1000)
                tlb.insert(vpn, pfn)

        # Phase 4: Switch back to B again
        tlb.context_switch(2)
        for vpn in proc_b_pages:
            hit, _ = tlb.lookup(vpn)
            if not hit:
                pfn = 0xB0000 + (vpn - 0x1000)
                tlb.insert(vpn, pfn)

        # Kernel page should survive all switches
        tlb.lookup(0xFFFF0)

        return tlb.stats()

    print(f"\n  Simulating two processes alternating on a 16-entry TLB")
    print(f"  Each process accesses 8 pages, with 2 context switches.\n")

    # Without PCID
    tlb_no_pcid = TLBSimulator(capacity=16, use_pcid=False)
    stats_no = run_workload(tlb_no_pcid, "Without PCID")

    # With PCID
    tlb_pcid = TLBSimulator(capacity=16, use_pcid=True)
    stats_pcid = run_workload(tlb_pcid, "With PCID")

    print(f"  {'Metric':<25s} {'Without PCID':>15s} {'With PCID':>15s}")
    print("  " + "-" * 57)
    print(f"  {'TLB Hits':<25s} {stats_no['hits']:>15d} {stats_pcid['hits']:>15d}")
    print(f"  {'TLB Misses':<25s} {stats_no['misses']:>15d} {stats_pcid['misses']:>15d}")
    print(f"  {'Hit Rate':<25s} {stats_no['hit_rate']:>14.1f}% {stats_pcid['hit_rate']:>14.1f}%")
    print(f"  {'Full Flushes':<25s} {stats_no['flushes']:>15d} {stats_pcid['flushes']:>15d}")

    print()
    print("  WITHOUT PCID: Every context switch flushes the TLB. When Process A")
    print("  resumes, all its entries are gone -> 8 compulsory misses each time.")
    print()
    print("  WITH PCID: TLB entries tagged with ASID survive context switches.")
    print("  When Process A resumes, its entries are still present -> hits!")
    print("  The kernel global entry survives regardless (Global flag).")
    print()
    print("  IMPACT: In HFT, if your trading process shares a core with anything")
    print("  else, PCID saves ~2-8us per context switch worth of TLB refill cost.")
    print("  Better yet: pin the trading thread to a dedicated core (isolcpus).")
    print()


def demo_5_tlb_coverage_calculator():
    """
    Demo 5: Calculate TLB coverage for different page sizes and TLB configs.

    Shows why huge pages are critical for HFT workloads.
    """
    print("=" * 70)
    print("DEMO 5: TLB Coverage Calculator")
    print("=" * 70)

    configs = [
        # (name, entries, page_size_bytes)
        ("L1 DTLB (4KB pages)",   64,   PAGE_4K),
        ("L1 DTLB (2MB pages)",   32,   PAGE_2M),
        ("L1 DTLB (1GB pages)",   4,    PAGE_1G),
        ("L2 STLB (4KB pages)",   1536, PAGE_4K),
        ("L2 STLB (2MB pages)",   1024, PAGE_2M),
    ]

    print(f"\n  {'TLB Configuration':<30s} {'Entries':>8s} {'Page Size':>10s} "
          f"{'Coverage':>12s} {'Walk Depth':>12s}")
    print("  " + "-" * 75)

    for name, entries, page_size in configs:
        coverage = entries * page_size
        if coverage >= PAGE_1G:
            cov_str = f"{coverage / PAGE_1G:.0f} GB"
        elif coverage >= PAGE_2M:
            cov_str = f"{coverage / PAGE_2M:.0f} MB"
        elif coverage >= 1024:
            cov_str = f"{coverage // 1024} KB"
        else:
            cov_str = f"{coverage} B"

        if page_size == PAGE_4K:
            ps_str = "4 KB"
            walk = "4 levels"
        elif page_size == PAGE_2M:
            ps_str = "2 MB"
            walk = "3 levels"
        else:
            ps_str = "1 GB"
            walk = "2 levels"

        print(f"  {name:<30s} {entries:>8d} {ps_str:>10s} {cov_str:>12s} {walk:>12s}")

    # HFT workload analysis
    print()
    print("  " + "=" * 70)
    print("  HFT WORKLOAD ANALYSIS")
    print("  " + "=" * 70)

    workloads = [
        ("Order book (top-of-book)", 64 * 1024),          # 64KB
        ("Order book (full depth)",  2 * 1024 * 1024),    # 2MB
        ("Market data ring buffer",  16 * 1024 * 1024),   # 16MB
        ("Strategy state",          64 * 1024 * 1024),    # 64MB
        ("Historical tick data",    512 * 1024 * 1024),   # 512MB
        ("Full trading system",     2 * 1024 * 1024 * 1024),  # 2GB
    ]

    print(f"\n  {'Workload':<30s} {'Size':>10s} {'4KB pages':>12s} "
          f"{'2MB pages':>12s} {'TLB 4KB ok?':>12s} {'TLB 2MB ok?':>12s}")
    print("  " + "-" * 90)

    L1_DTLB_4K_ENTRIES = 64
    L1_DTLB_2M_ENTRIES = 32
    L1_COVERAGE_4K = L1_DTLB_4K_ENTRIES * PAGE_4K     # 256KB
    L1_COVERAGE_2M = L1_DTLB_2M_ENTRIES * PAGE_2M     # 64MB

    for name, size_bytes in workloads:
        pages_4k = (size_bytes + PAGE_4K - 1) // PAGE_4K
        pages_2m = (size_bytes + PAGE_2M - 1) // PAGE_2M

        if size_bytes >= PAGE_1G:
            sz = f"{size_bytes / PAGE_1G:.1f} GB"
        elif size_bytes >= PAGE_2M:
            sz = f"{size_bytes / PAGE_2M:.0f} MB"
        else:
            sz = f"{size_bytes // 1024} KB"

        fit_4k = "Yes" if size_bytes <= L1_COVERAGE_4K else "NO - misses!"
        fit_2m = "Yes" if size_bytes <= L1_COVERAGE_2M else "NO - misses!"

        print(f"  {name:<30s} {sz:>10s} {pages_4k:>12,d} "
              f"{pages_2m:>12,d} {fit_4k:>12s} {fit_2m:>12s}")

    print()

    # Coverage ratio comparison
    print("  Coverage multiplier from huge pages:")
    print(f"    2MB vs 4KB: {PAGE_2M // PAGE_4K}x more memory per TLB entry")
    print(f"    1GB vs 4KB: {PAGE_1G // PAGE_4K}x more memory per TLB entry")
    print(f"    1GB vs 2MB: {PAGE_1G // PAGE_2M}x more memory per TLB entry")
    print()

    # Walk cost comparison
    print("  Page walk cost comparison (memory accesses per TLB miss):")
    print(f"    4KB page: 4 levels (PML4->PDPT->PD->PT) = 4 memory reads")
    print(f"    2MB page: 3 levels (PML4->PDPT->PD)     = 3 memory reads")
    print(f"    1GB page: 2 levels (PML4->PDPT)          = 2 memory reads")
    print()
    print("  Combined benefit of 2MB huge pages:")
    print("    1. 512x more coverage per entry (fewer TLB misses)")
    print("    2. 25% fewer memory accesses per miss (3 vs 4 levels)")
    print("    3. Fewer page table pages needed (less memory overhead)")
    print("    4. Guaranteed contiguous physical memory (better prefetching)")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
#
# 1. The TLB is THE critical cache for performance. Every memory access needs
#    address translation, and a TLB miss costs 20-100ns (4 memory accesses
#    for a page walk). With 64 L1 DTLB entries and 4KB pages, you can only
#    cover 256KB before misses start.
#
# 2. Huge pages (2MB) are the single biggest TLB optimization: 512x more
#    coverage per entry, 25% cheaper miss resolution. For HFT, this is
#    mandatory for any data structure accessed in the hot path.
#
# 3. TLB flushes on context switches are expensive (all entries cold). PCID
#    mitigates this by tagging entries with a process ID. For HFT: avoid the
#    problem entirely by pinning trading threads to isolated cores.
#
# 4. Access patterns matter: sequential access is TLB-friendly (each page
#    gets many accesses before eviction). Random access across many pages
#    causes thrashing. Design data structures for spatial locality.
#
# 5. Know your numbers: L1 DTLB = 64-72 entries, ~1 cycle. L2 STLB =
#    1024-2048 entries, ~7 cycles. Miss = 20-100+ cycles. In HFT with
#    10us tick-to-trade, you can afford at most ~100-500 TLB misses in
#    the critical path.
# =============================================================================


if __name__ == "__main__":
    print()
    print("DAY 19: TLB - TRANSLATION LOOKASIDE BUFFER")
    print("=" * 70)
    print()

    demos = [
        ("1", "TLB Stride Effects", demo_1_tlb_stride_effects),
        ("2", "TLB Capacity Cliff", demo_2_tlb_capacity_cliff),
        ("3", "TLB Miss Cost Estimation", demo_3_tlb_miss_cost_estimation),
        ("4", "PCID Simulation", demo_4_pcid_simulation),
        ("5", "TLB Coverage Calculator", demo_5_tlb_coverage_calculator),
    ]

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        for num, name, func in demos:
            if choice == num:
                func()
                break
        else:
            print(f"Unknown demo: {choice}. Choose 1-5.")
    else:
        for num, name, func in demos:
            func()
            print("-" * 70)
            print()

    print("Day 19 complete. TLB mastery is essential for HFT latency optimization.")

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, "Paging: Faster Translations (TLBs)" -- TLB structure, hit/miss
#   handling, coverage, and context-switch flushing (ASIDs).
#   https://pages.cs.wisc.edu/~remzi/OSTEP/vm-tlbs.pdf
# - Ulrich Drepper, "What Every Programmer Should Know About Memory",
#   Part 4 (Virtual Memory) -- page-walk cost and translation caching.
#   https://www.akkadia.org/drepper/cpumemory.pdf
# =============================================================================
