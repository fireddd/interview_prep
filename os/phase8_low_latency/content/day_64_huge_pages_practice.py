#!/usr/bin/env python3
"""
===============================================================================
 DAY 64 : HUGE PAGES IN PRACTICE -- TLB COVERAGE FOR LOW-LATENCY SYSTEMS
===============================================================================

SECTION 1: WHY 4KB PAGES ARE A BOTTLENECK
=============================================================================

Every virtual memory access requires a virtual-to-physical translation.  The
CPU first checks the TLB (Translation Lookaside Buffer) -- a small, fast,
fully-associative cache of recent page table entries.

On a TLB miss, the CPU must perform a PAGE TABLE WALK -- traversing 4 levels
of page table structures in memory.  Each level is a memory load, and those
loads can themselves miss the data cache.

  Virtual Address (48 bits used on x86-64)
  ┌───────┬───────┬───────┬───────┬──────────────┐
  │ PML4  │  PDP  │  PD   │  PT   │ Page Offset  │
  │ 9 bits│ 9 bits│ 9 bits│ 9 bits│   12 bits    │
  └───┬───┴───┬───┴───┬───┴───┬───┴──────┬───────┘
      │       │       │       │          │
      v       v       v       v          v
   Level 4  Level 3  Level 2  Level 1   Byte within
   (PML4)   (PDPT)   (PD)    (PT)      4 KB page

  4-LEVEL WALK: 4 memory loads x ~5 ns each = ~20 ns penalty
  (Worse if page table entries are not in L1/L2 cache)

For a hot-path trading loop touching a 1 GB working set:
  - With 4 KB pages: 1 GB / 4 KB = 262,144 page table entries needed
  - A typical L1 DTLB has only 64 entries, L2 STLB has ~1536 entries
  - Coverage: 1536 x 4 KB = 6 MB  (covers 0.6% of working set!)
  - Result: constant TLB misses, constant page table walks


SECTION 2: HUGE PAGE SIZES ON x86-64
=============================================================================

x86-64 supports three page sizes:

  ┌──────────────────────────────────────────────────────────────────┐
  │  Page Size    Offset Bits   Walk Depth   Typical Use            │
  ├──────────────────────────────────────────────────────────────────┤
  │  4 KB         12 bits       4 levels     Default for all memory │
  │  2 MB         21 bits       3 levels     "Large pages"          │
  │  1 GB         30 bits       2 levels     "Gigantic pages"       │
  └──────────────────────────────────────────────────────────────────┘

With 2 MB pages, the Page Table (PT) level is eliminated -- the Page
Directory entry points directly to the 2 MB physical frame:

  4 KB page walk (4 levels):       2 MB page walk (3 levels):
  ┌──────┐                         ┌──────┐
  │ PML4 │ ─> memory load          │ PML4 │ ─> memory load
  └──┬───┘                         └──┬───┘
     v                                v
  ┌──────┐                         ┌──────┐
  │ PDPT │ ─> memory load          │ PDPT │ ─> memory load
  └──┬───┘                         └──┬───┘
     v                                v
  ┌──────┐                         ┌──────┐
  │  PD  │ ─> memory load          │  PD  │ ─> DONE (PS bit set)
  └──┬───┘                         └──────┘    points to 2 MB frame
     v                                │
  ┌──────┐                            │  One fewer memory load
  │  PT  │ ─> memory load             │  = 5 ns saved per miss
  └──────┘                            │
     │                                │
  4 loads, ~20 ns                  3 loads, ~15 ns

With 1 GB pages, both PD and PT levels are eliminated: only 2 loads.


SECTION 3: TLB COVERAGE MATH
=============================================================================

The dramatic benefit of huge pages is not just fewer walk levels -- it is
the massive increase in TLB COVERAGE.

  Typical x86-64 TLB configuration (Intel Skylake / Ice Lake):
    L1 DTLB:   64 entries for 4KB,  32 entries for 2MB/1GB
    L2 STLB: 1536 entries for 4KB, 1536 entries for 2MB (shared)

  ┌───────────────────────────────────────────────────────────────┐
  │ Page Size  │ STLB Entries │ Coverage      │ Improvement       │
  ├────────────┼──────────────┼───────────────┼───────────────────┤
  │  4 KB      │    1,536     │    6 MB       │ baseline          │
  │  2 MB      │    1,536     │ 3,072 MB (3G) │ 512x more coverage│
  │  1 GB      │       16     │   16 GB       │ 2,666x baseline   │
  └───────────────────────────────────────────────────────────────┘

  For HFT with a 1 GB order book working set:
    4 KB pages:  6 MB coverage   -> ~99.4% TLB miss rate (catastrophic)
    2 MB pages:  3 GB coverage   -> 0% TLB miss rate (fully covered)

  Each avoided TLB miss saves ~20 ns of page table walk.
  Over millions of memory accesses per second, this adds up to
  milliseconds of cumulative savings -- decisive in HFT.


SECTION 4: RESERVING HUGE PAGES (LINUX)
=============================================================================

Linux provides two mechanisms for huge pages:

  1. HugeTLB (explicit huge pages):
     - Reserve at boot or runtime via /proc/sys/vm/nr_hugepages
     - Mount hugetlbfs for file-backed huge page mappings
     - Use mmap() with MAP_HUGETLB flag for anonymous mappings
     - Pages are pre-allocated from contiguous physical memory
     - DETERMINISTIC: no background compaction, no latency surprises

  2. Transparent Huge Pages (THP):
     - Kernel automatically promotes 4KB pages to 2MB when possible
     - Controlled via /sys/kernel/mm/transparent_hugepage/enabled
     - khugepaged daemon scans and compacts memory in the background
     - UNPREDICTABLE: compaction causes latency spikes of 10-100 ms

  Configuration commands (Linux):
    # Reserve 1024 x 2MB = 2 GB of huge pages
    echo 1024 > /proc/sys/vm/nr_hugepages

    # Or at boot via kernel parameter:
    hugepages=1024

    # Mount hugetlbfs:
    mount -t hugetlbfs none /mnt/hugepages

    # Disable THP (recommended for HFT):
    echo never > /sys/kernel/mm/transparent_hugepage/enabled

  macOS (Darwin):
    - Supports "superpages" via VM_FLAGS_SUPERPAGE_SIZE_2MB
    - Use mmap() with MAP_ANON and the superpage flag
    - No THP equivalent -- all superpage use is explicit
    - Limited compared to Linux; mainly used for large allocations


SECTION 5: THP vs EXPLICIT HUGE PAGES
=============================================================================

  ┌─────────────────────┬──────────────────────┬─────────────────────┐
  │                     │ THP (Transparent)    │ Explicit (HugeTLB)  │
  ├─────────────────────┼──────────────────────┼─────────────────────┤
  │ Setup               │ Automatic, no code   │ Manual reservation  │
  │                     │ changes needed        │ + mmap flags        │
  ├─────────────────────┼──────────────────────┼─────────────────────┤
  │ Compaction          │ khugepaged runs in   │ None -- pages are   │
  │                     │ background, causes   │ pre-allocated at    │
  │                     │ 10-100 ms spikes     │ boot/reserve time   │
  ├─────────────────────┼──────────────────────┼─────────────────────┤
  │ Determinism         │ Non-deterministic:   │ Fully deterministic │
  │                     │ promotion/demotion   │ once reserved       │
  │                     │ happens at any time  │                     │
  ├─────────────────────┼──────────────────────┼─────────────────────┤
  │ Fragmentation       │ May fail to promote  │ Reserved contiguous │
  │                     │ under memory pressure│ memory guaranteed   │
  ├─────────────────────┼──────────────────────┼─────────────────────┤
  │ HFT recommendation  │ DISABLE (never)      │ USE (always)        │
  └─────────────────────┴──────────────────────┴─────────────────────┘

  Why HFT firms disable THP:
  - khugepaged compaction daemon holds mmap_sem, blocking all mmap/munmap
  - Compaction can stall a thread for 10-100 ms while it moves pages
  - Page splitting (demotion) under memory pressure causes jitter
  - These events are NON-DETERMINISTIC and cannot be predicted or avoided
  - Even a single 10 ms stall during trading is catastrophic


=============================================================================
INTERVIEW Q&A  (targeting HRT / Jane Street / Jump Trading)
=============================================================================

Q: Why do HFT systems use huge pages?
A: Two reasons.  First, TLB coverage: a typical L2 TLB with 1536 entries
   covers only 6 MB with 4 KB pages, but 3 GB with 2 MB pages.  HFT systems
   with large order books (hundreds of MB to GB) would suffer constant TLB
   misses with 4 KB pages, each costing ~20 ns for a 4-level page table walk.
   Second, page table walk depth: 2 MB pages eliminate one level (3 instead
   of 4), and 1 GB pages eliminate two levels (2 instead of 4), so even on a
   TLB miss the translation is faster.

Q: What's the difference between THP and explicit huge pages?
A: THP is an automatic kernel mechanism that promotes 4 KB pages to 2 MB
   pages transparently. It uses the khugepaged daemon to scan and compact
   memory in the background.  Explicit huge pages (HugeTLB) require manual
   reservation via /proc/sys/vm/nr_hugepages and use of MAP_HUGETLB in mmap.
   The key difference is determinism: THP's background compaction can cause
   10-100 ms latency spikes at unpredictable times, while explicit huge pages
   are pre-allocated and never compacted.

Q: Why do HFT firms disable THP in production?
A: THP's khugepaged daemon performs memory compaction (moving pages to create
   contiguous 2 MB regions) and holds mmap_sem during this operation.  This
   can stall application threads for 10-100 ms -- an eternity in HFT where
   the latency budget is single-digit microseconds.  Compaction is triggered
   unpredictably based on memory fragmentation.  Additionally, under memory
   pressure, THP may split huge pages back to 4 KB (demotion), causing
   sudden TLB coverage loss.  HFT firms use explicit huge pages instead,
   which provide the same TLB benefits without any background kernel activity.

Q: How does TLB coverage affect latency?
A: The TLB caches virtual-to-physical translations.  When a translation is
   not in the TLB (a TLB miss), the CPU must walk the page table -- 4 memory
   loads for 4 KB pages (~20 ns), 3 for 2 MB pages (~15 ns).  With 4 KB
   pages and 1536 TLB entries, only 6 MB of address space is covered.  Any
   working set larger than 6 MB will experience frequent TLB misses.  With
   2 MB pages, the same 1536 entries cover 3 GB, effectively eliminating TLB
   misses for most HFT workloads.  The latency impact is cumulative: millions
   of accesses per second x 20 ns per miss = milliseconds of added latency.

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
import math

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates huge page behavior and TLB pressure using Python
# arrays and mmap. In production C/C++, you would use mmap with
# MAP_HUGETLB and MAP_HUGE_2MB flags for real huge page allocation instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================

# ---------------------------------------------------------------------------
#  Constants and helpers
# ---------------------------------------------------------------------------

PAGE_SIZE_4KB = 4096
PAGE_SIZE_2MB = 2 * 1024 * 1024
PAGE_SIZE_1GB = 1024 * 1024 * 1024

# Common TLB sizes (Intel Skylake / Ice Lake representative values)
L1_DTLB_4KB_ENTRIES = 64
L1_DTLB_2MB_ENTRIES = 32
L2_STLB_4KB_ENTRIES = 1536
L2_STLB_2MB_ENTRIES = 1536
L2_STLB_1GB_ENTRIES = 16


def banner(title: str) -> None:
    """Print a section banner."""
    width = 72
    print("\n" + "=" * width)
    print(f"  {title}")
    print("=" * width + "\n")


def is_linux() -> bool:
    return platform.system() == "Linux"


def is_macos() -> bool:
    return platform.system() == "Darwin"


def format_bytes(nbytes: int) -> str:
    """Human-readable byte size."""
    if nbytes >= PAGE_SIZE_1GB:
        return f"{nbytes / PAGE_SIZE_1GB:.1f} GB"
    elif nbytes >= PAGE_SIZE_2MB:
        return f"{nbytes / PAGE_SIZE_2MB:.1f} MB"
    elif nbytes >= 1024:
        return f"{nbytes / 1024:.1f} KB"
    return f"{nbytes} B"


def percentile(data: list, pct: int) -> float:
    """Compute the pct-th percentile of a sorted list."""
    if not data:
        return 0.0
    sorted_data = sorted(data)
    idx = int(len(sorted_data) * pct / 100)
    idx = min(idx, len(sorted_data) - 1)
    return sorted_data[idx]


# ===========================================================================
#  DEMO 1: TLB Coverage Math
# ===========================================================================

def demo_1_tlb_math():
    """
    Calculate and display TLB coverage with different page sizes.

    Shows the dramatic improvement in address space coverage when moving
    from 4 KB to 2 MB or 1 GB pages, using real TLB entry counts from
    modern Intel processors.
    """
    banner("DEMO 1: TLB Coverage Math -- Why Page Size Matters")

    configs = [
        ("4 KB pages",  PAGE_SIZE_4KB, L1_DTLB_4KB_ENTRIES, L2_STLB_4KB_ENTRIES),
        ("2 MB pages",  PAGE_SIZE_2MB, L1_DTLB_2MB_ENTRIES, L2_STLB_2MB_ENTRIES),
        ("1 GB pages",  PAGE_SIZE_1GB, 4,                   L2_STLB_1GB_ENTRIES),
    ]

    print("  TLB coverage by page size (Intel Skylake / Ice Lake):\n")
    print(f"  {'Config':<14} {'Page Size':>10} {'L1 DTLB':>10} {'L1 Coverage':>14}"
          f" {'L2 STLB':>10} {'L2 Coverage':>14}")
    print(f"  {'-'*14} {'-'*10} {'-'*10} {'-'*14} {'-'*10} {'-'*14}")

    for label, pg_size, l1_entries, l2_entries in configs:
        l1_cov = l1_entries * pg_size
        l2_cov = l2_entries * pg_size
        print(f"  {label:<14} {format_bytes(pg_size):>10} {l1_entries:>10,}"
              f" {format_bytes(l1_cov):>14} {l2_entries:>10,}"
              f" {format_bytes(l2_cov):>14}")

    # Show the improvement ratios
    base_l2_cov = L2_STLB_4KB_ENTRIES * PAGE_SIZE_4KB
    hp_l2_cov = L2_STLB_2MB_ENTRIES * PAGE_SIZE_2MB
    gp_l2_cov = L2_STLB_1GB_ENTRIES * PAGE_SIZE_1GB

    print(f"\n  Coverage improvement over 4 KB baseline ({format_bytes(base_l2_cov)} L2):")
    print(f"    2 MB pages: {hp_l2_cov / base_l2_cov:.0f}x  "
          f"({format_bytes(base_l2_cov)} -> {format_bytes(hp_l2_cov)})")
    print(f"    1 GB pages: {gp_l2_cov / base_l2_cov:.0f}x  "
          f"({format_bytes(base_l2_cov)} -> {format_bytes(gp_l2_cov)})")

    # Scenario: 1 GB order book working set
    ws = PAGE_SIZE_1GB
    print(f"\n  Scenario: {format_bytes(ws)} order book working set")
    print(f"    With 4 KB pages: {ws // PAGE_SIZE_4KB:>10,} PTEs needed, "
          f"TLB covers {base_l2_cov * 100 / ws:.1f}% -> constant misses")
    print(f"    With 2 MB pages: {ws // PAGE_SIZE_2MB:>10,} PTEs needed, "
          f"TLB covers {min(hp_l2_cov * 100 / ws, 100):.0f}%+ -> near-zero misses")
    print(f"    With 1 GB pages: {ws // PAGE_SIZE_1GB:>10,} PTEs needed, "
          f"TLB covers 100% -> zero misses")

    # Estimated latency impact
    accesses_per_sec = 10_000_000  # 10 million memory accesses/sec (typical)
    walk_cost_ns = 20
    miss_rate_4k = max(0, 1.0 - (base_l2_cov / ws))
    miss_rate_2m = max(0, 1.0 - (hp_l2_cov / ws))

    wasted_ns_4k = accesses_per_sec * miss_rate_4k * walk_cost_ns
    wasted_ns_2m = accesses_per_sec * miss_rate_2m * walk_cost_ns

    print(f"\n  Estimated page walk overhead at {accesses_per_sec/1e6:.0f}M accesses/sec:")
    print(f"    4 KB pages: ~{wasted_ns_4k / 1e6:.1f} ms/sec wasted on page walks")
    print(f"    2 MB pages: ~{wasted_ns_2m / 1e6:.1f} ms/sec wasted on page walks")
    print(f"    Savings:    ~{(wasted_ns_4k - wasted_ns_2m) / 1e6:.1f} ms/sec recovered")


# ===========================================================================
#  DEMO 2: Page Table Walk Depth Visualization
# ===========================================================================

def demo_2_page_table_depth():
    """
    Visualize the page table walk structure for 4 KB vs 2 MB vs 1 GB pages.

    Shows how larger pages eliminate page table levels, reducing the number
    of memory loads required on each TLB miss.
    """
    banner("DEMO 2: Page Table Walk Depth -- 4KB vs 2MB vs 1GB")

    # Demonstrate virtual address breakdown for each page size
    example_addr = 0x00007FFF_12345678

    print(f"  Example virtual address: 0x{example_addr:016X}\n")

    # 4 KB page breakdown: 9+9+9+9+12 = 48 bits
    offset_4k = example_addr & 0xFFF
    pt_idx    = (example_addr >> 12) & 0x1FF
    pd_idx    = (example_addr >> 21) & 0x1FF
    pdpt_idx  = (example_addr >> 30) & 0x1FF
    pml4_idx  = (example_addr >> 39) & 0x1FF

    print("  4 KB page (4-level walk):")
    print(f"    PML4 index:     {pml4_idx:>5} (bits 47:39)")
    print(f"    PDPT index:     {pdpt_idx:>5} (bits 38:30)")
    print(f"    PD index:       {pd_idx:>5} (bits 29:21)")
    print(f"    PT index:       {pt_idx:>5} (bits 20:12)")
    print(f"    Page offset:  0x{offset_4k:03X}   (bits 11:0, 12-bit)")
    print(f"    Walk: PML4 -> PDPT -> PD -> PT -> 4KB frame")
    print(f"    Cost: 4 memory loads on TLB miss (~20 ns)\n")

    # 2 MB page breakdown: 9+9+9+21 = 48 bits
    offset_2m = example_addr & 0x1FFFFF
    pd_idx_2m = (example_addr >> 21) & 0x1FF
    pdpt_idx_2m = (example_addr >> 30) & 0x1FF
    pml4_idx_2m = (example_addr >> 39) & 0x1FF

    print("  2 MB page (3-level walk):")
    print(f"    PML4 index:     {pml4_idx_2m:>5} (bits 47:39)")
    print(f"    PDPT index:     {pdpt_idx_2m:>5} (bits 38:30)")
    print(f"    PD index:       {pd_idx_2m:>5} (bits 29:21)")
    print(f"    Page offset: 0x{offset_2m:05X}   (bits 20:0, 21-bit)")
    print(f"    Walk: PML4 -> PDPT -> PD[PS=1] -> 2MB frame")
    print(f"    Cost: 3 memory loads on TLB miss (~15 ns)")
    print(f"    Savings: 1 level eliminated, ~5 ns faster per miss\n")

    # 1 GB page breakdown: 9+9+30 = 48 bits
    offset_1g = example_addr & 0x3FFFFFFF
    pdpt_idx_1g = (example_addr >> 30) & 0x1FF
    pml4_idx_1g = (example_addr >> 39) & 0x1FF

    print("  1 GB page (2-level walk):")
    print(f"    PML4 index:     {pml4_idx_1g:>5} (bits 47:39)")
    print(f"    PDPT index:     {pdpt_idx_1g:>5} (bits 38:30)")
    print(f"    Page offset: 0x{offset_1g:08X}   (bits 29:0, 30-bit)")
    print(f"    Walk: PML4 -> PDPT[PS=1] -> 1GB frame")
    print(f"    Cost: 2 memory loads on TLB miss (~10 ns)")
    print(f"    Savings: 2 levels eliminated, ~10 ns faster per miss\n")

    # Summary comparison
    print("  Walk depth comparison:")
    print("  ┌────────────┬───────────┬─────────────┬──────────────────────┐")
    print("  │ Page Size  │ Levels    │ ~Cost/miss  │ Levels walked        │")
    print("  ├────────────┼───────────┼─────────────┼──────────────────────┤")
    print("  │  4 KB      │  4        │  ~20 ns     │ PML4,PDPT,PD,PT     │")
    print("  │  2 MB      │  3        │  ~15 ns     │ PML4,PDPT,PD        │")
    print("  │  1 GB      │  2        │  ~10 ns     │ PML4,PDPT           │")
    print("  └────────────┴───────────┴─────────────┴──────────────────────┘")

    # Internal fragmentation caveat
    print("\n  Caveat -- internal fragmentation:")
    print("    2 MB page used for a 100 KB allocation -> 1.9 MB wasted")
    print("    1 GB page used for a 10 MB allocation -> ~1014 MB wasted")
    print("    Huge pages are only worthwhile for LARGE, LONG-LIVED allocations")
    print("    (order books, pre-allocated buffers, ring buffers).")


# ===========================================================================
#  DEMO 3: Check Huge Page Configuration
# ===========================================================================

def demo_3_check_hugepage_status():
    """
    Read and display the current huge page configuration from the OS.

    Linux: reads /proc/meminfo and /sys/kernel/mm/hugepages/
    macOS: describes superpage support and queries VM settings
    """
    banner("DEMO 3: Current Huge Page Configuration")

    if is_linux():
        _check_hugepages_linux()
    elif is_macos():
        _check_hugepages_macos()
    else:
        print(f"  Unsupported platform: {platform.system()}")
        print("  This demo requires Linux or macOS.")


def _check_hugepages_linux():
    """Read huge page status from /proc/meminfo and sysfs."""
    # Parse /proc/meminfo for HugePages entries
    print("  /proc/meminfo huge page entries:\n")
    hugepage_keys = [
        "HugePages_Total", "HugePages_Free", "HugePages_Rsvd",
        "HugePages_Surp", "Hugepagesize", "Hugetlb",
    ]

    try:
        with open("/proc/meminfo", "r") as f:
            meminfo = f.read()
        found_any = False
        for line in meminfo.splitlines():
            for key in hugepage_keys:
                if line.startswith(key):
                    print(f"    {line.strip()}")
                    found_any = True
        if not found_any:
            print("    (no HugePages entries found)")
    except FileNotFoundError:
        print("    /proc/meminfo not available")
    except PermissionError:
        print("    /proc/meminfo: permission denied")

    # Check sysfs for available huge page sizes
    print("\n  /sys/kernel/mm/hugepages/ (available sizes):\n")
    hugepages_dir = "/sys/kernel/mm/hugepages"
    try:
        if os.path.isdir(hugepages_dir):
            for entry in sorted(os.listdir(hugepages_dir)):
                entry_path = os.path.join(hugepages_dir, entry)
                if os.path.isdir(entry_path):
                    # Read nr_hugepages and free_hugepages
                    nr_path = os.path.join(entry_path, "nr_hugepages")
                    free_path = os.path.join(entry_path, "free_hugepages")
                    try:
                        with open(nr_path) as f:
                            nr = f.read().strip()
                        with open(free_path) as f:
                            free = f.read().strip()
                        print(f"    {entry}: total={nr}, free={free}")
                    except (FileNotFoundError, PermissionError):
                        print(f"    {entry}: (could not read)")
        else:
            print(f"    {hugepages_dir} not found")
    except PermissionError:
        print(f"    {hugepages_dir}: permission denied")

    # Check THP status
    print("\n  Transparent Huge Pages (THP) status:\n")
    thp_enabled_path = "/sys/kernel/mm/transparent_hugepage/enabled"
    thp_defrag_path = "/sys/kernel/mm/transparent_hugepage/defrag"
    for label, path in [("enabled", thp_enabled_path), ("defrag", thp_defrag_path)]:
        try:
            with open(path) as f:
                value = f.read().strip()
            # Active option is shown in [brackets]
            print(f"    {label}: {value}")
        except FileNotFoundError:
            print(f"    {label}: (not available -- THP may not be compiled in)")
        except PermissionError:
            print(f"    {label}: (permission denied)")

    print("\n  HFT recommendation:")
    print("    echo never > /sys/kernel/mm/transparent_hugepage/enabled")
    print("    echo never > /sys/kernel/mm/transparent_hugepage/defrag")
    print("    Reserve explicit huge pages instead: echo N > /proc/sys/vm/nr_hugepages")


def _check_hugepages_macos():
    """Describe macOS superpage support."""
    import subprocess

    print("  macOS does not use Linux-style huge pages.")
    print("  Instead, it supports 'superpages' for large allocations.\n")

    # Query page size
    page_size = os.sysconf("SC_PAGE_SIZE")
    print(f"  Default page size: {page_size} bytes ({format_bytes(page_size)})")

    # Try to get VM stats
    try:
        result = subprocess.run(
            ["vm_stat"], capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            print(f"\n  vm_stat output (selected lines):\n")
            for line in result.stdout.splitlines():
                lower = line.lower()
                if any(kw in lower for kw in [
                    "page size", "free", "active", "inactive",
                    "wired", "compressor", "reusable"
                ]):
                    print(f"    {line.strip()}")
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    # Superpage support info
    print("\n  macOS superpage support:")
    print("    - 2 MB superpages available on x86_64 Macs")
    print("    - Apple Silicon uses 16 KB default pages (ARM64)")
    print("    - Use VM_FLAGS_SUPERPAGE_SIZE_2MB with mach_vm_allocate()")
    print("    - mmap() with MAP_ANON can request superpages via fd hint")
    print("    - No THP equivalent -- all superpage use is explicit")

    # Check if running on Apple Silicon vs Intel
    machine = platform.machine()
    if machine == "arm64":
        print(f"\n  Running on Apple Silicon ({machine}):")
        print("    Default page size is 16 KB (not 4 KB)")
        print("    L1 DTLB: ~256 entries -> 4 MB coverage with 16 KB pages")
        print("    Larger default page partially mitigates TLB pressure")
    else:
        print(f"\n  Running on Intel ({machine}):")
        print("    Default page size is 4 KB")
        print("    Superpage support via VM_FLAGS_SUPERPAGE_SIZE_2MB")


# ===========================================================================
#  DEMO 4: mmap with Huge Pages
# ===========================================================================

def demo_4_mmap_hugepage():
    """
    Demonstrate allocating memory with huge page backing via mmap.

    Linux: uses MAP_HUGETLB flag (requires huge pages to be reserved).
    macOS: attempts superpage allocation via MAP_ANON.
    Falls back gracefully if huge pages are not available.
    """
    banner("DEMO 4: Allocating Memory with Huge Pages via mmap")

    alloc_size = 2 * 1024 * 1024  # 2 MB -- one huge page

    if is_linux():
        _mmap_hugepage_linux(alloc_size)
    elif is_macos():
        _mmap_hugepage_macos(alloc_size)
    else:
        print(f"  Unsupported platform: {platform.system()}")

    # Also demonstrate regular mmap for comparison
    print("\n  For comparison, standard 4 KB page mmap:\n")
    try:
        mm = mmap.mmap(-1, alloc_size)
        # Touch every 4 KB page
        pages_touched = 0
        for offset in range(0, alloc_size, PAGE_SIZE_4KB):
            mm[offset] = 0x42
            pages_touched += 1
        print(f"    Allocated {format_bytes(alloc_size)} with standard pages")
        print(f"    Touched {pages_touched} x 4 KB pages")
        print(f"    TLB entries needed: {pages_touched}")
        print(f"    With huge pages: only 1 TLB entry for the same region")
        mm.close()
    except Exception as e:
        print(f"    Standard mmap failed: {e}")


def _mmap_hugepage_linux(size: int):
    """Attempt to mmap with MAP_HUGETLB on Linux."""
    # MAP_HUGETLB = 0x40000
    MAP_HUGETLB = 0x40000
    MAP_HUGE_2MB = 21 << 26  # MAP_HUGE_SHIFT = 26, log2(2MB) = 21

    print("  Attempting mmap with MAP_HUGETLB (2 MB huge page)...\n")

    try:
        # Use ctypes to call mmap with MAP_HUGETLB since Python's mmap
        # module doesn't expose this flag
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.mmap.restype = ctypes.c_void_p
        libc.mmap.argtypes = [
            ctypes.c_void_p,  # addr
            ctypes.c_size_t,  # length
            ctypes.c_int,     # prot
            ctypes.c_int,     # flags
            ctypes.c_int,     # fd
            ctypes.c_long,    # offset
        ]

        PROT_READ = 0x1
        PROT_WRITE = 0x2
        MAP_PRIVATE = 0x02
        MAP_ANONYMOUS = 0x20

        flags = MAP_PRIVATE | MAP_ANONYMOUS | MAP_HUGETLB | MAP_HUGE_2MB

        addr = libc.mmap(None, size, PROT_READ | PROT_WRITE, flags, -1, 0)

        MAP_FAILED = ctypes.c_void_p(-1).value
        if addr == MAP_FAILED or addr is None:
            errno = ctypes.get_errno()
            print(f"    MAP_HUGETLB mmap failed (errno={errno})")
            if errno == 12:  # ENOMEM
                print("    Reason: no huge pages reserved.")
                print("    To reserve: echo 10 > /proc/sys/vm/nr_hugepages")
            elif errno == 1:  # EPERM
                print("    Reason: insufficient privileges.")
                print("    Try: sudo sysctl vm.nr_hugepages=10")
            else:
                print(f"    Check 'cat /proc/meminfo | grep HugePages'")
        else:
            print(f"    Success! Allocated {format_bytes(size)} with MAP_HUGETLB")
            print(f"    Address: 0x{addr:X}")

            # Touch the page
            buf = (ctypes.c_char * size).from_address(addr)
            buf[0] = b'\x42'
            buf[size - 1] = b'\x42'
            print(f"    Touched first and last byte -- no page fault issues")
            print(f"    This 2 MB region uses 1 TLB entry instead of 512")

            # Unmap
            libc.munmap(addr, size)
            print(f"    Unmapped successfully")

    except OSError as e:
        print(f"    Failed to load libc or call mmap: {e}")
        print("    This is expected if huge pages are not configured.")
    except Exception as e:
        print(f"    Unexpected error: {e}")

    print("\n  To enable huge pages on Linux:")
    print("    1. Reserve pages:  echo 512 > /proc/sys/vm/nr_hugepages")
    print("    2. Verify:         grep HugePages /proc/meminfo")
    print("    3. For boot-time:  add 'hugepages=512' to kernel cmdline")
    print("    4. For 1GB pages:  add 'hugepagesz=1G hugepages=4' to cmdline")


def _mmap_hugepage_macos(size: int):
    """Attempt superpage allocation on macOS."""
    # On macOS, we can try using mach_vm_allocate with VM_FLAGS_SUPERPAGE_SIZE_2MB
    # through ctypes, or simply demonstrate the concept since Python's mmap
    # module doesn't directly support superpages.

    print("  macOS superpage allocation:\n")

    # VM_FLAGS_SUPERPAGE_SIZE_2MB = 0x40000 (same bit as MAP_HUGETLB on Linux,
    # but macOS uses it via mach_vm_allocate, not mmap)
    print("    Python's mmap module does not directly expose superpage flags.")
    print("    In C/C++ on macOS, superpages are allocated via:\n")
    print("      #include <mach/mach_vm.h>")
    print("      mach_vm_address_t addr = 0;")
    print("      kern_return_t kr = mach_vm_allocate(")
    print("          mach_task_self(),")
    print("          &addr,")
    print("          2 * 1024 * 1024,  // 2 MB")
    print("          VM_FLAGS_ANYWHERE | VM_FLAGS_SUPERPAGE_SIZE_2MB);")

    # Demonstrate standard mmap to show the concept
    print("\n    Demonstrating standard anonymous mmap for comparison:")
    try:
        mm = mmap.mmap(-1, size)
        mm[0] = 0x42
        mm[size - 1] = 0x42
        print(f"      Allocated {format_bytes(size)} via standard mmap")
        print(f"      With 4 KB pages: {size // PAGE_SIZE_4KB} TLB entries needed")
        if platform.machine() == "arm64":
            arm_page = 16384  # 16 KB on Apple Silicon
            print(f"      With 16 KB pages (Apple Silicon): {size // arm_page} TLB entries")
        print(f"      With 2 MB superpage: 1 TLB entry needed")
        mm.close()
    except Exception as e:
        print(f"      mmap failed: {e}")

    print("\n    In HFT on macOS (rare -- most use Linux):")
    print("      - Use mach_vm_allocate with VM_FLAGS_SUPERPAGE_SIZE_2MB")
    print("      - Apple Silicon's 16 KB default pages reduce TLB pressure")
    print("      - Production HFT systems almost always run on Linux")


# ===========================================================================
#  DEMO 5: Memory Access Benchmark -- TLB Pressure Effects
# ===========================================================================

def demo_5_memory_access_benchmark():
    """
    Benchmark random access patterns on arrays of different sizes to
    demonstrate TLB pressure effects.

    When the working set exceeds TLB coverage (~6 MB with 4KB pages),
    random accesses become measurably slower due to TLB misses triggering
    page table walks.
    """
    banner("DEMO 5: Memory Access Benchmark -- TLB Pressure Effects")

    print("  Benchmarking random memory access at different working set sizes.")
    print("  As working set grows beyond TLB coverage (~6 MB for 4KB pages),")
    print("  access time increases due to TLB misses.\n")

    # Working set sizes to test: below TLB coverage, near it, and beyond
    sizes_mb = [1, 4, 8, 16, 64, 256]
    num_accesses = 500_000
    results = []

    print(f"  {'Working Set':>14} {'Accesses':>10} {'Total (ms)':>12}"
          f" {'Per Access (ns)':>16} {'vs 1MB':>8}")
    print(f"  {'-'*14} {'-'*10} {'-'*12} {'-'*16} {'-'*8}")

    baseline_ns = None

    for size_mb in sizes_mb:
        size_bytes = size_mb * 1024 * 1024

        # Use a bytearray as our working set -- it forces real page allocation
        try:
            data = bytearray(size_bytes)
        except MemoryError:
            print(f"  {size_mb:>10} MB  (skipped -- insufficient memory)")
            continue

        # Pre-touch all pages to eliminate page fault noise
        for offset in range(0, size_bytes, PAGE_SIZE_4KB):
            data[offset] = 0xFF

        # Generate random access indices (page-aligned to stress TLB)
        # Access at page boundaries to maximize TLB entries used
        num_pages = size_bytes // PAGE_SIZE_4KB
        indices = [random.randint(0, num_pages - 1) * PAGE_SIZE_4KB
                   for _ in range(num_accesses)]

        # Warm up
        for idx in indices[:1000]:
            _ = data[idx]

        # Timed random access
        start = time.perf_counter_ns()
        for idx in indices:
            _ = data[idx]
        elapsed_ns = time.perf_counter_ns() - start

        elapsed_ms = elapsed_ns / 1e6
        per_access_ns = elapsed_ns / num_accesses

        if baseline_ns is None:
            baseline_ns = per_access_ns
            ratio_str = "1.00x"
        else:
            ratio = per_access_ns / baseline_ns
            ratio_str = f"{ratio:.2f}x"

        results.append((size_mb, per_access_ns))

        print(f"  {size_mb:>10} MB {num_accesses:>10,} {elapsed_ms:>12.2f}"
              f" {per_access_ns:>16.1f} {ratio_str:>8}")

        del data

    # Analysis
    print(f"\n  Analysis:")
    print(f"    TLB coverage with 4 KB pages and 1536 STLB entries: ~6 MB")

    if len(results) >= 2:
        small_ns = results[0][1]
        large_ns = results[-1][1]
        overhead = large_ns - small_ns
        if overhead > 0:
            print(f"    Smallest WS ({results[0][0]} MB): {small_ns:.1f} ns/access")
            print(f"    Largest WS ({results[-1][0]} MB):  {large_ns:.1f} ns/access")
            print(f"    Overhead from TLB + cache pressure: ~{overhead:.1f} ns/access")
        else:
            print(f"    Results may be noisy -- Python overhead dominates")
            print(f"    In C/C++, the difference would be 5-20x more pronounced")

    print(f"\n  Note: Python's interpreter overhead (~50-100 ns per bytecode op)")
    print(f"  masks some of the hardware-level TLB effects. In a C program,")
    print(f"  the difference between 1 MB and 256 MB random access is stark:")
    print(f"    1 MB (fits in L2 + TLB):  ~4-7 ns/access")
    print(f"    256 MB (exceeds TLB):    ~50-100 ns/access (10-20x slower)")
    print(f"  This is exactly the penalty that huge pages eliminate.")


# ===========================================================================
#  KEY TAKEAWAYS
# ===========================================================================

def print_takeaways():
    """Print the key takeaways for huge pages in practice."""
    banner("KEY TAKEAWAYS")
    takeaways = [
        "4 KB pages with 1536 TLB entries cover only 6 MB of address space.\n"
        "    Any working set beyond 6 MB suffers constant TLB misses, each\n"
        "    costing ~20 ns for a 4-level page table walk.",

        "2 MB huge pages cover 3 GB with the same 1536 TLB entries -- a\n"
        "    512x improvement. This effectively eliminates TLB misses for\n"
        "    most HFT working sets (order books, ring buffers, market data).",

        "Huge pages also reduce page table walk depth: 3 levels for 2 MB\n"
        "    pages, 2 levels for 1 GB pages. Even on a TLB miss, the\n"
        "    translation completes faster.",

        "ALWAYS use explicit huge pages (HugeTLB) in production, NEVER THP.\n"
        "    THP's khugepaged compaction daemon causes unpredictable latency\n"
        "    spikes of 10-100 ms. Disable THP: echo never > enabled.",

        "Reserve huge pages at boot time for best results. Late reservation\n"
        "    may fail due to memory fragmentation. Use kernel cmdline:\n"
        "    hugepages=1024 (for 2 MB) or hugepagesz=1G hugepages=4 (for 1 GB).",

        "Huge pages are only beneficial for LARGE, LONG-LIVED allocations.\n"
        "    A 2 MB page for a 4 KB allocation wastes 99.8% of the page.\n"
        "    Use them for order books, pre-allocated buffers, and shared memory.",

        "The production recipe for HFT huge page setup:\n"
        "    1. Disable THP entirely\n"
        "    2. Reserve explicit huge pages at boot\n"
        "    3. Use mmap + MAP_HUGETLB (or hugetlbfs) for critical allocations\n"
        "    4. mlock() the pages to prevent any swap-out\n"
        "    5. Pre-fault all pages during initialization",
    ]

    for i, t in enumerate(takeaways, 1):
        print(f"  {i}. {t}\n")


# ===========================================================================
#  MAIN
# ===========================================================================

def main():
    print(__doc__)

    demo_1_tlb_math()
    demo_2_page_table_depth()
    demo_3_check_hugepage_status()
    demo_4_mmap_hugepage()
    demo_5_memory_access_benchmark()

    print_takeaways()


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "HugeTLB Pages" — explicit 2M/1G pages: nr_hugepages,
#   hugetlbfs, MAP_HUGETLB, and per-NUMA-node reservation.
#   https://docs.kernel.org/admin-guide/mm/hugetlbpage.html
# - Kernel docs, "Transparent Hugepage Support" — THP modes (always/
#   madvise/never) and why HFT hot paths set THP=never.
#   https://docs.kernel.org/admin-guide/mm/transhuge.html
# - Ulrich Drepper, "What Every Programmer Should Know About Memory" (2007) —
#   TLB coverage and page-walk cost, the reason huge pages help.
#   https://www.akkadia.org/drepper/cpumemory.pdf
# =============================================================================
