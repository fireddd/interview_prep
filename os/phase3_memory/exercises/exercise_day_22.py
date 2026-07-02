"""
Exercise Day 22: Huge Pages

Topics: TLB coverage, 4KB vs 2MB vs 1GB page sizes, Transparent Huge Pages (THP),
khugepaged, MAP_HUGETLB, huge page monitoring, and latency implications for HFT.

Understanding huge pages is critical for HFT systems where TLB misses on large
working sets can add microseconds of jitter to hot paths.
"""

import time
import math
import mmap
import os
import sys
import struct
import ctypes
import platform
import random
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS (answers at bottom)
# ============================================================

# Q1: How many standard 4KB pages fit in a single 2MB huge page?
# a) 256
# b) 512
# c) 1024
# d) 2048

# Q2: With a TLB that has 1024 entries, what is the total memory coverage
#     using 4KB pages vs 2MB pages vs 1GB pages?
# a) 4MB vs 2GB vs 1TB
# b) 4KB vs 2MB vs 1GB
# c) 1MB vs 512MB vs 256GB
# d) 4MB vs 1GB vs 512GB

# Q3: What does the khugepaged kernel daemon do?
# a) It defragments physical memory to create contiguous 2MB regions and
#    collapses small pages into transparent huge pages in the background
# b) It monitors TLB miss rates and adjusts page sizes dynamically
# c) It pre-faults all mapped pages into physical memory
# d) It evicts huge pages when memory pressure is high

# Q4: When can Transparent Huge Pages (THP) cause latency spikes?
# a) Only during process startup
# b) During compaction/defragmentation by khugepaged, which can stall
#    allocations or cause page faults to block while memory is reorganized
# c) Only when the system runs out of memory entirely
# d) THP never causes latency spikes; it is always beneficial

# Q5: On Linux, how can you check the number of available and used huge pages?
# a) cat /proc/meminfo | grep -i huge
# b) free -h --huge
# c) vmstat --hugepages
# d) top -H


# ============================================================
# CODING EXERCISES
# ============================================================

# Exercise 1: TLB Coverage Calculator
# ------------------------------------
# Write a function that calculates TLB coverage for different configurations.
# Given: number of TLB entries, list of page sizes (4KB, 2MB, 1GB).
# Output: coverage in bytes and human-readable format for each page size.
# Also compute the coverage improvement factor relative to 4KB pages.

def exercise_1():
    """Calculate TLB coverage for various page sizes."""
    pass


# Exercise 2: TLB Miss Rate Simulator
# -------------------------------------
# Simulate TLB behavior for a program with a given working set size.
# Model a fully-associative TLB with LRU eviction.
# Generate a memory access pattern (sequential + random), then simulate
# TLB lookups and count hits vs misses for 4KB pages and 2MB pages.
# Report the miss rate for each page size.

def exercise_2():
    """Simulate TLB miss rates for 4KB vs 2MB pages."""
    pass


# Exercise 3: Huge Page Allocation Wrapper
# -----------------------------------------
# Write a function that attempts to allocate memory using mmap with
# MAP_HUGETLB flag (Linux only). On macOS or if huge pages are not
# available, fall back gracefully to regular mmap allocation.
# Return the mapped region and whether huge pages were actually used.

def exercise_3():
    """Allocate memory with MAP_HUGETLB, with graceful fallback."""
    pass


# Exercise 4: Huge Page Stats Monitor
# -------------------------------------
# Write a tool that reads /proc/meminfo on Linux (or simulates it on macOS)
# and extracts huge page statistics:
#   - HugePages_Total, HugePages_Free, HugePages_Rsvd, HugePages_Surp
#   - Hugepagesize
# Calculate utilization percentage and warn if free pages are low.

def exercise_4():
    """Monitor huge page statistics from /proc/meminfo."""
    pass


# Exercise 5: Memory Access Latency with Stride Patterns
# --------------------------------------------------------
# Benchmark memory access latency using different stride patterns:
#   - Small stride (64 bytes) -- stays within same page, good TLB reuse
#   - Page stride (4096 bytes) -- crosses page boundaries every access
#   - Huge page stride (2MB) -- crosses huge page boundaries
# Allocate a large buffer and time sequential reads at each stride.
# This demonstrates how TLB coverage affects access latency.

def exercise_5():
    """Benchmark memory access latency at different stride sizes."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Quiz Answers:
# Q1: b) 512.  2MB / 4KB = 2,097,152 / 4,096 = 512 pages.
#
# Q2: a) 4MB vs 2GB vs 1TB.
#     1024 * 4KB = 4MB; 1024 * 2MB = 2GB; 1024 * 1GB = 1TB.
#     Huge pages dramatically increase the amount of memory reachable
#     through the TLB without a miss.
#
# Q3: a) khugepaged runs in the background, scanning for opportunities to
#     collapse contiguous runs of 4KB pages into 2MB huge pages. It also
#     triggers memory compaction to create contiguous physical regions.
#
# Q4: b) khugepaged's compaction can stall memory allocations. Page faults
#     may block while the kernel reorganizes memory. Additionally, a single
#     4KB page within a 2MB THP region being swapped or copy-on-written
#     can force the entire 2MB page to be split or copied, causing a
#     latency spike. HFT systems often disable THP and use explicit
#     hugetlbfs allocations instead.
#
# Q5: a) cat /proc/meminfo | grep -i huge. This shows HugePages_Total,
#     HugePages_Free, HugePages_Rsvd, HugePages_Surp, and Hugepagesize.
#     You can also check /sys/kernel/mm/hugepages/ for per-size info.


# --- Exercise 1 Solution ---

def solution_1():
    """Calculate TLB coverage for various page size configurations."""
    KB = 1024
    MB = 1024 * KB
    GB = 1024 * MB

    page_sizes = [
        ("4 KB", 4 * KB),
        ("2 MB", 2 * MB),
        ("1 GB", 1 * GB),
    ]

    tlb_entries_list = [64, 512, 1024, 1536]

    def human_size(n):
        if n >= GB:
            return f"{n / GB:.1f} GB"
        elif n >= MB:
            return f"{n / MB:.1f} MB"
        elif n >= KB:
            return f"{n / KB:.1f} KB"
        return f"{n} B"

    print(f"  {'TLB Entries':>12s}", end="")
    for name, _ in page_sizes:
        print(f"  {name:>12s}", end="")
    print()
    print("  " + "-" * 52)

    for tlb_entries in tlb_entries_list:
        print(f"  {tlb_entries:>12d}", end="")
        base_coverage = tlb_entries * page_sizes[0][1]  # 4KB baseline
        for name, ps in page_sizes:
            coverage = tlb_entries * ps
            factor = coverage / base_coverage
            cov_str = human_size(coverage)
            if factor > 1:
                print(f"  {cov_str:>7s} ({factor:4.0f}x)", end="")
            else:
                print(f"  {cov_str:>7s} (  1x)", end="")
        print()

    print()
    print("  Key insight: 1024 TLB entries with 2MB pages cover 2 GB,")
    print("  enough for most HFT application working sets without TLB misses.")


# --- Exercise 2 Solution ---

class TLBSimulator:
    """Simulates a fully-associative TLB with LRU eviction."""

    def __init__(self, num_entries, page_size):
        self.num_entries = num_entries
        self.page_size = page_size
        self.entries = []  # list of page numbers, most-recently-used at end
        self.hits = 0
        self.misses = 0

    def access(self, address):
        page_num = address // self.page_size
        if page_num in self.entries:
            self.hits += 1
            self.entries.remove(page_num)
            self.entries.append(page_num)
        else:
            self.misses += 1
            if len(self.entries) >= self.num_entries:
                self.entries.pop(0)  # evict LRU
            self.entries.append(page_num)

    def miss_rate(self):
        total = self.hits + self.misses
        return self.misses / total if total > 0 else 0.0


def solution_2():
    """Simulate TLB miss rates for 4KB vs 2MB pages."""
    KB = 1024
    MB = 1024 * KB
    tlb_entries = 64
    working_set = 8 * MB
    num_accesses = 50_000

    # Generate access pattern: 70% sequential, 30% random within working set
    random.seed(42)
    accesses = []
    pos = 0
    stride = 256  # access every 256 bytes (cache-line-ish)
    for _ in range(num_accesses):
        if random.random() < 0.7:
            pos = (pos + stride) % working_set
        else:
            pos = random.randint(0, working_set - 1)
        accesses.append(pos)

    for page_name, page_size in [("4 KB", 4 * KB), ("2 MB", 2 * MB)]:
        tlb = TLBSimulator(tlb_entries, page_size)
        for addr in accesses:
            tlb.access(addr)
        unique_pages = len(set(a // page_size for a in accesses))
        print(f"  Page size: {page_name}")
        print(f"    TLB entries: {tlb_entries}, Unique pages touched: {unique_pages}")
        print(f"    Hits: {tlb.hits:,}, Misses: {tlb.misses:,}")
        print(f"    Miss rate: {tlb.miss_rate() * 100:.2f}%")
        tlb_coverage_mb = tlb_entries * page_size / MB
        print(f"    TLB coverage: {tlb_coverage_mb:.1f} MB "
              f"({'covers' if tlb_coverage_mb >= working_set / MB else 'does NOT cover'}"
              f" {working_set // MB} MB working set)")
        print()


# --- Exercise 3 Solution ---

def solution_3():
    """Attempt huge page allocation with graceful fallback."""
    size = 2 * 1024 * 1024  # 2 MB
    is_linux = platform.system() == "Linux"

    used_hugepages = False
    region = None

    if is_linux:
        # MAP_HUGETLB = 0x40000
        MAP_HUGETLB = 0x40000
        try:
            region = mmap.mmap(
                -1, size,
                mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS | MAP_HUGETLB,
                mmap.PROT_READ | mmap.PROT_WRITE,
            )
            used_hugepages = True
            print(f"  Allocated {size // (1024*1024)} MB using MAP_HUGETLB")
        except OSError as e:
            print(f"  MAP_HUGETLB failed ({e}), falling back to regular mmap")

    if region is None:
        # Fallback: regular anonymous mmap
        region = mmap.mmap(-1, size, access=mmap.ACCESS_WRITE)
        print(f"  Allocated {size // (1024*1024)} MB using regular mmap"
              f" ({'macOS fallback' if not is_linux else 'huge pages unavailable'})")

    # Verify the region is usable
    region[0:8] = b'\xDE\xAD\xBE\xEF' * 2
    readback = region[0:8]
    assert readback == b'\xDE\xAD\xBE\xEF' * 2, "Verification failed"
    print(f"  Verification: wrote and read back 8 bytes successfully")
    print(f"  Huge pages used: {used_hugepages}")

    region.close()


# --- Exercise 4 Solution ---

SIMULATED_MEMINFO = """MemTotal:       16384000 kB
MemFree:         8192000 kB
HugePages_Total:     128
HugePages_Free:       32
HugePages_Rsvd:       16
HugePages_Surp:        0
Hugepagesize:       2048 kB
DirectMap4k:      524288 kB
DirectMap2M:     8388608 kB
DirectMap1G:     8388608 kB
"""


def parse_hugepage_stats(meminfo_text):
    """Parse huge page stats from /proc/meminfo content."""
    stats = {}
    keys_of_interest = {
        "HugePages_Total", "HugePages_Free", "HugePages_Rsvd",
        "HugePages_Surp", "Hugepagesize",
    }
    for line in meminfo_text.strip().split("\n"):
        parts = line.split(":")
        if len(parts) != 2:
            continue
        key = parts[0].strip()
        if key in keys_of_interest:
            val_parts = parts[1].strip().split()
            value = int(val_parts[0])
            unit = val_parts[1] if len(val_parts) > 1 else ""
            stats[key] = (value, unit)
    return stats


def solution_4():
    """Monitor huge page statistics."""
    is_linux = platform.system() == "Linux"
    meminfo_text = None

    if is_linux:
        try:
            with open("/proc/meminfo", "r") as f:
                meminfo_text = f.read()
            print("  Reading from /proc/meminfo (live system)")
        except (FileNotFoundError, PermissionError):
            pass

    if meminfo_text is None:
        meminfo_text = SIMULATED_MEMINFO
        print("  Using simulated /proc/meminfo (not on Linux or no access)")

    stats = parse_hugepage_stats(meminfo_text)
    if not stats:
        print("  No huge page information found.")
        return

    total = stats.get("HugePages_Total", (0, ""))[0]
    free = stats.get("HugePages_Free", (0, ""))[0]
    rsvd = stats.get("HugePages_Rsvd", (0, ""))[0]
    surp = stats.get("HugePages_Surp", (0, ""))[0]
    pagesize_kb = stats.get("Hugepagesize", (2048, "kB"))[0]

    in_use = total - free
    utilization = (in_use / total * 100) if total > 0 else 0.0
    total_mb = total * pagesize_kb / 1024
    free_mb = free * pagesize_kb / 1024

    print(f"  Hugepage size:     {pagesize_kb} KB ({pagesize_kb // 1024} MB)")
    print(f"  Total pages:       {total} ({total_mb:.0f} MB)")
    print(f"  Free pages:        {free} ({free_mb:.0f} MB)")
    print(f"  Reserved pages:    {rsvd}")
    print(f"  Surplus pages:     {surp}")
    print(f"  In use:            {in_use} ({utilization:.1f}%)")

    # Warnings
    if total == 0:
        print("  WARNING: No huge pages configured. Configure via:")
        print("    echo 128 > /proc/sys/vm/nr_hugepages")
    elif free <= total * 0.1:
        print(f"  WARNING: Only {free} free huge pages ({free_mb:.0f} MB) remaining!")
        print("    Consider increasing nr_hugepages.")
    else:
        print("  Status: OK")


# --- Exercise 5 Solution ---

def solution_5():
    """Benchmark memory access latency with different stride patterns."""
    KB = 1024
    MB = 1024 * KB

    buffer_size = 32 * MB
    buf = bytearray(buffer_size)

    # Initialize buffer with some data to ensure pages are faulted in
    for i in range(0, buffer_size, 4096):
        buf[i] = 0xAA

    strides = [
        ("64 B (within-page)", 64),
        ("4 KB (page boundary)", 4 * KB),
        ("2 MB (huge page boundary)", 2 * MB),
    ]

    num_accesses = 100_000

    for label, stride in strides:
        # Pre-compute access offsets (wrap around buffer)
        offsets = []
        pos = 0
        for _ in range(num_accesses):
            offsets.append(pos)
            pos = (pos + stride) % buffer_size

        # Time the accesses
        total = 0
        start = time.perf_counter_ns()
        for off in offsets:
            total += buf[off]  # read access
        elapsed_ns = time.perf_counter_ns() - start

        avg_ns = elapsed_ns / num_accesses
        unique_pages_4k = len(set(o // (4 * KB) for o in offsets))
        unique_pages_2m = len(set(o // (2 * MB) for o in offsets))

        print(f"  Stride {label}:")
        print(f"    {num_accesses:,} accesses, avg latency: {avg_ns:.1f} ns/access")
        print(f"    Unique 4KB pages touched: {unique_pages_4k:,}")
        print(f"    Unique 2MB regions touched: {unique_pages_2m}")
        print()

    print("  Note: Python overhead dominates; in C/Rust the difference between")
    print("  stride patterns would be much more pronounced due to real TLB misses.")
    print("  The pattern demonstrates the principle: larger strides touch more")
    print("  pages and would cause more TLB misses in native code.")


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 22: Huge Pages")
    print("=" * 60)

    print("\n--- Exercise 1: TLB Coverage Calculator ---")
    solution_1()

    print("\n--- Exercise 2: TLB Miss Rate Simulator ---")
    solution_2()

    print("\n--- Exercise 3: Huge Page Allocation ---")
    solution_3()

    print("\n--- Exercise 4: Huge Page Stats Monitor ---")
    solution_4()

    print("\n--- Exercise 5: Memory Access Latency with Stride Patterns ---")
    solution_5()
