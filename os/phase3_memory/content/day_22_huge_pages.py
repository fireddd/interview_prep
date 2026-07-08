#!/usr/bin/env python3
"""
==============================================================================
DAY 22: HUGE PAGES
==============================================================================
Operating Systems Learning Path - Phase 3: Memory Management
Target: HFT Firm Interviews (HRT, Jane Street, Jump Trading, Citadel)

=============================================================================
THEORY: HUGE PAGES AND TLB COVERAGE
=============================================================================

Standard x86-64 virtual memory uses 4KB pages. With only 64 L1 DTLB entries,
the CPU can cover just 256KB of address space before every access triggers a
multi-level page table walk (20-100ns penalty). Huge pages solve this by
mapping larger contiguous regions per TLB entry.

PAGE SIZE HIERARCHY
-------------------

    +----------+-------+------------------+----------------------------+
    | Page Size| Bits  | Page Table Depth | Typical Use                |
    +----------+-------+------------------+----------------------------+
    |   4 KB   |  12   | 4 levels (PML4 -> PDP -> PD -> PT)            |
    |   2 MB   |  21   | 3 levels (PML4 -> PDP -> PD, PD entry = leaf) |
    |   1 GB   |  30   | 2 levels (PML4 -> PDP, PDP entry = leaf)      |
    +----------+-------+------------------+----------------------------+

    4KB page: offset = bits [11:0],  PT index = bits [20:12]
    2MB page: offset = bits [20:0],  PD becomes the leaf level
    1GB page: offset = bits [29:0],  PDP becomes the leaf level

TLB COVERAGE COMPARISON
-----------------------

    With 64 L1 DTLB entries:

    4KB pages:   64 x 4KB   =   256 KB   (0.25 MB)
    2MB pages:   64 x 2MB   =   128 MB   (512x improvement!)
    1GB pages:   64 x 1GB   =    64 GB   (262,144x improvement!)

    Visualized:

    4KB coverage (256KB):
    [=]..............................................................
     ^-- your TLB covers this tiny sliver of a 256MB working set

    2MB coverage (128MB):
    [================================]..............................
     ^-- 128MB covered, most HFT hot paths fit here

    1GB coverage (64GB):
    [===============================================================]
     ^-- your entire application's memory fits in TLB

PAGE TABLE WALK DEPTH REDUCTION
-------------------------------

    4KB Page Walk (4 levels, ~20-100ns):

       CR3 ─► PML4[idx] ─► PDP[idx] ─► PD[idx] ─► PT[idx] ─► Physical
                 |             |           |           |
               Mem Rd #1    Mem Rd #2   Mem Rd #3   Mem Rd #4

    2MB Huge Page Walk (3 levels, ~15-75ns):

       CR3 ─► PML4[idx] ─► PDP[idx] ─► PD[idx] ─► Physical (PD = leaf)
                 |             |           |
               Mem Rd #1    Mem Rd #2   Mem Rd #3

    1GB Gigantic Page Walk (2 levels, ~10-50ns):

       CR3 ─► PML4[idx] ─► PDP[idx] ─► Physical (PDP = leaf)
                 |             |
               Mem Rd #1    Mem Rd #2

    Each eliminated level saves ~5-25ns per TLB miss.

=============================================================================
TRANSPARENT HUGE PAGES (THP)
=============================================================================

THP is the kernel's automatic huge page system. The khugepaged daemon runs in
the background scanning for opportunities to merge contiguous 4KB pages into
2MB huge pages.

HOW THP WORKS:
--------------
    1. Application allocates memory normally (4KB pages)
    2. khugepaged wakes up periodically (every 100ms by default)
    3. Scans process address space for 512 contiguous 4KB pages
       that can be collapsed into a single 2MB page
    4. If found: allocates a 2MB page, copies data, updates page table
    5. Application is unaware -- translation happens transparently

THP CONTROL:
    /sys/kernel/mm/transparent_hugepage/enabled
        [always]   - THP for all allocations
        [madvise]  - THP only for madvise(MADV_HUGEPAGE) regions
        [never]    - THP disabled

THP PITFALLS (critical for HFT!):
----------------------------------
    1. COMPACTION LATENCY SPIKES
       - When no contiguous 2MB region is available, the kernel triggers
         memory compaction (moving pages around to create contiguous space)
       - This can take 10-100+ MILLISECONDS -- catastrophic for HFT
       - Can happen on any allocation, unpredictably

    2. KHUGEPAGED CPU OVERHEAD
       - Daemon scans and copies memory continuously
       - Memcpy of 2MB blocks can pollute caches

    3. MEMORY BLOAT
       - Internal fragmentation: 1 byte allocated = 2MB consumed
       - RSS reporting becomes misleading

    4. PAGE FAULT LATENCY
       - Faulting in a 2MB page is slower than faulting a 4KB page
       - Zeroing 2MB takes ~5us vs ~10ns for 4KB

    HFT RECOMMENDATION: disable THP, use explicit HugeTLB pages instead.
        echo never > /sys/kernel/mm/transparent_hugepage/enabled

=============================================================================
EXPLICIT HUGETLB PAGES
=============================================================================

HugeTLB pages are pre-reserved at boot or runtime. They come from a dedicated
pool and are never subject to compaction or swapping -- exactly what HFT needs.

RESERVING AT BOOT (grub cmdline):
    hugepagesz=2M hugepages=1024    # Reserve 1024 x 2MB = 2GB
    hugepagesz=1G hugepages=4       # Reserve 4 x 1GB = 4GB

RUNTIME RESERVATION:
    echo 1024 > /proc/sys/vm/nr_hugepages       # Request 1024 2MB pages
    cat /proc/meminfo | grep -i huge             # Verify allocation

/proc/meminfo FIELDS:
    HugePages_Total:   1024     # Total reserved huge pages
    HugePages_Free:    1024     # Not yet mapped by any process
    HugePages_Rsvd:       0     # Committed but not yet faulted
    HugePages_Surp:       0     # Surplus above the persistent pool
    Hugepagesize:      2048 kB  # Default huge page size

HUGETLBFS:
    mount -t hugetlbfs nodev /mnt/huge           # Mount the filesystem
    # Applications can then mmap files on this filesystem to get huge pages

MMAP WITH MAP_HUGETLB:
    # Direct huge page allocation via mmap (no hugetlbfs mount needed)
    addr = mmap(NULL, size, PROT_READ|PROT_WRITE,
                MAP_PRIVATE|MAP_ANONYMOUS|MAP_HUGETLB, -1, 0);

    # Request specific size:
    MAP_HUGETLB | MAP_HUGE_2MB    (or MAP_HUGE_1GB)

    # If HugeTLB pool is exhausted, mmap fails with ENOMEM.
    # Unlike THP, failure is immediate and deterministic -- no latency spike.

=============================================================================
HFT PERSPECTIVE: WHY EVERY HFT FIRM USES HUGE PAGES
=============================================================================

1. DETERMINISTIC LATENCY
   - HugeTLB pages: allocated at boot, never compacted, never swapped
   - No compaction storms, no khugepaged interference
   - TLB misses are cheaper (3 levels instead of 4)

2. TLB COVERAGE FOR HOT DATA STRUCTURES
   - Order book: 10-50MB per instrument -- fits in 2MB huge pages
   - Market data ring buffers: 64-256MB -- covered by ~128 TLB entries
   - Strategy state: often <64MB -- fully TLB-resident with 2MB pages

3. DPDK AND KERNEL BYPASS
   - DPDK (Data Plane Development Kit) REQUIRES huge pages
   - NIC DMA buffers must be physically contiguous
   - DPDK allocates all packet buffers on HugeTLB pages
   - Typical DPDK setup: 4-8GB of 1GB huge pages

4. NUMA-AWARE HUGE PAGES
   - Reserve pages per NUMA node:
     echo 512 > /sys/devices/system/node/node0/hugepages/.../nr_hugepages
   - Ensures hot data stays on the local NUMA node

5. TYPICAL HFT BOOT CONFIG
   - default_hugepagesz=1G hugepagesz=1G hugepages=8
   - hugepagesz=2M hugepages=2048
   - transparent_hugepage=never
   - 8GB of 1GB pages for DPDK, 4GB of 2MB pages for application data

HUGE PAGE ALLOCATION FLOWCHART:
-------------------------------

    Boot/Runtime
         |
         v
    +-------------------+        +-------------------+
    | Reserve HugeTLB   | -----> | Pages carved from |
    | Pool              |        | contiguous RAM    |
    +-------------------+        +-------------------+
         |                              |
         v                              v
    /proc/sys/vm/nr_hugepages     Pool is pinned in RAM
         |                        (never swapped, never
         v                         moved by compaction)
    Application calls
    mmap(MAP_HUGETLB)
         |
         v
    +-------------------+
    | Allocate from pool| ─── Success: page mapped
    +-------------------+
         |
         v (pool empty)
    ENOMEM -- deterministic failure, no latency spike

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "What are huge pages and why do they matter for performance?"
A1: Huge pages are memory pages larger than the standard 4KB -- typically
    2MB or 1GB on x86-64. They matter because the TLB has a fixed number
    of entries (e.g., 64 in L1 DTLB). With 4KB pages, that covers only
    256KB. With 2MB pages, the same entries cover 128MB -- a 512x
    improvement. This drastically reduces TLB misses, each of which
    costs 20-100ns for a page table walk. For any application with a
    working set exceeding a few hundred KB, huge pages provide measurable
    speedup, often 5-30% for memory-intensive workloads.

Q2: "What is the difference between THP and HugeTLB pages? Which would
     you use in a latency-sensitive system?"
A2: THP (Transparent Huge Pages) is automatic -- the kernel's khugepaged
    daemon merges 4KB pages into 2MB pages behind the scenes. HugeTLB
    pages are explicitly reserved (at boot or runtime) and allocated via
    mmap(MAP_HUGETLB) or hugetlbfs. For latency-sensitive systems, always
    use HugeTLB. THP causes unpredictable latency spikes from memory
    compaction (10-100ms), khugepaged CPU overhead, and page fault latency
    for zeroing 2MB at a time. HugeTLB pages are pre-allocated and pinned,
    so allocation is O(1) from the pool, and failure is immediate ENOMEM
    rather than a blocking compaction storm.

Q3: "How do huge pages reduce page table walk cost?"
A3: On x86-64, a regular 4KB page requires a 4-level walk: PML4 -> PDP ->
    PD -> PT, each level being a memory read (4 total). A 2MB huge page
    eliminates the PT level -- the PD entry is the leaf, so only 3 reads.
    A 1GB page eliminates both PD and PT -- the PDP entry is the leaf,
    needing only 2 reads. Each eliminated level saves 5-25ns depending on
    cache state. Combined with the TLB coverage improvement, huge pages
    reduce both the frequency AND cost of TLB misses.

Q4: "DPDK requires huge pages. Why?"
A4: DPDK performs kernel bypass for network I/O, DMA-ing packets directly
    between the NIC and userspace memory. DMA requires physically
    contiguous memory regions, which huge pages guarantee. Additionally,
    DPDK pre-allocates large memory pools for packet buffers (mbufs),
    memory pools (mempools), and ring structures -- these must not be
    swapped or moved. HugeTLB pages are pinned in physical memory and
    are never subject to compaction or swap, making them ideal. Typical
    DPDK deployments reserve 4-8GB of 1GB huge pages at boot.

Q5: "How would you diagnose TLB-related performance issues?"
A5: Use hardware performance counters via perf:
      perf stat -e dtlb-load-misses,dtlb-store-misses,
                   dTLB-load-miss-walk-duration ./app
    A high dtlb-load-misses count relative to total loads indicates poor
    TLB coverage. Next, check if huge pages are in use:
      cat /proc/<pid>/smaps | grep -c 'AnonHugePages'
    If not, enable them. Also check the access pattern: if the application
    randomly accesses a large address range, even huge pages may not help
    -- consider restructuring data to improve spatial locality.

Q6: "What are the trade-offs of using 1GB pages vs 2MB pages?"
A6: 1GB pages provide maximum TLB coverage (64 entries = 64GB) and minimum
    walk depth (2 levels). However: (1) internal fragmentation is severe --
    allocating 1 byte wastes 1GB. (2) They must typically be reserved at
    boot because finding 1GB of contiguous physical memory at runtime is
    nearly impossible. (3) The reserved memory cannot be used for anything
    else. 2MB pages are a practical middle ground: 128MB coverage from 64
    entries, moderate fragmentation, and runtime reservation is feasible.
    HFT firms typically use 1GB for DPDK memory pools and 2MB for
    application working sets.

Q7: "How do huge pages interact with NUMA?"
A7: Huge pages should be reserved per NUMA node to ensure locality. If all
    huge pages are allocated on node 0 but the application runs on node 1,
    every access crosses the interconnect (adds ~40-80ns). Reserve via:
      echo N > /sys/devices/system/node/nodeX/hugepages/.../nr_hugepages
    Use numactl --membind=0 or mbind() to ensure mmap allocations come
    from the correct node. DPDK has explicit NUMA-aware huge page support
    built into its EAL (Environment Abstraction Layer).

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

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
PAGE_4K = 4096
PAGE_2M = 2 * 1024 * 1024      # 2,097,152
PAGE_1G = 1024 * 1024 * 1024    # 1,073,741,824

IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"


def demo_1():
    """
    Demo 1: TLB Coverage Calculator

    Compute how much virtual address space is covered for different page sizes
    and TLB entry counts. Shows why huge pages are transformational for TLB
    coverage.
    """
    print("=" * 70)
    print("DEMO 1: TLB Coverage Calculator")
    print("=" * 70)

    tlb_configs = [
        ("L1 DTLB (4KB entries)", 64, PAGE_4K),
        ("L1 DTLB (2MB entries)", 32, PAGE_2M),
        ("L1 DTLB (1GB entries)", 4, PAGE_1G),
        ("L2 STLB (4KB entries)", 1536, PAGE_4K),
        ("L2 STLB (2MB entries)", 1024, PAGE_2M),
    ]

    print(f"\n{'TLB Level':<30} {'Entries':>8} {'Page Size':>10} {'Coverage':>14} {'vs 4KB L1':>12}")
    print("-" * 78)

    baseline = 64 * PAGE_4K  # L1 DTLB with 4KB pages = 256KB

    for name, entries, page_size, in tlb_configs:
        coverage = entries * page_size
        improvement = coverage / baseline

        if coverage >= PAGE_1G:
            cov_str = f"{coverage / PAGE_1G:.1f} GB"
        elif coverage >= PAGE_2M:
            cov_str = f"{coverage / (1024*1024):.1f} MB"
        else:
            cov_str = f"{coverage / 1024:.1f} KB"

        page_str = {PAGE_4K: "4 KB", PAGE_2M: "2 MB", PAGE_1G: "1 GB"}[page_size]
        imp_str = f"{improvement:.0f}x" if improvement > 1 else "baseline"

        print(f"{name:<30} {entries:>8} {page_str:>10} {cov_str:>14} {imp_str:>12}")

    # Show what typical HFT data structures need
    print("\n--- HFT Working Set Coverage Analysis ---")
    hft_datasets = [
        ("Order book (1 instrument)", 2 * 1024 * 1024),       # 2MB
        ("Order book (500 instruments)", 500 * 2 * 1024 * 1024),  # 1GB
        ("Market data ring buffer", 128 * 1024 * 1024),       # 128MB
        ("Strategy state", 32 * 1024 * 1024),                 # 32MB
        ("DPDK packet pool", 2 * PAGE_1G),                    # 2GB
    ]

    print(f"\n{'Data Structure':<35} {'Size':>10} {'4KB pages':>12} {'2MB pages':>12} {'1GB pages':>10}")
    print("-" * 83)

    for name, size in hft_datasets:
        n_4k = math.ceil(size / PAGE_4K)
        n_2m = math.ceil(size / PAGE_2M)
        n_1g = math.ceil(size / PAGE_1G)
        size_str = f"{size / (1024*1024):.0f} MB" if size < PAGE_1G else f"{size / PAGE_1G:.0f} GB"
        print(f"{name:<35} {size_str:>10} {n_4k:>12,} {n_2m:>12,} {n_1g:>10,}")

    # TLB fit analysis
    print("\n--- Can it fit in L1 DTLB? ---")
    print(f"  L1 DTLB capacity: 64 entries (4KB) / 32 entries (2MB)")
    for name, size in hft_datasets:
        n_4k = math.ceil(size / PAGE_4K)
        n_2m = math.ceil(size / PAGE_2M)
        fits_4k = "YES" if n_4k <= 64 else f"NO (need {n_4k}, have 64)"
        fits_2m = "YES" if n_2m <= 32 else f"NO (need {n_2m}, have 32)"
        print(f"  {name:<35} 4KB: {fits_4k:<30} 2MB: {fits_2m}")

    print()


def demo_2():
    """
    Demo 2: Memory Access Pattern Comparison

    Allocate a large region with mmap and compare sequential vs random access
    times. Random access causes more TLB misses because it touches many
    different pages, while sequential access benefits from TLB spatial locality.
    """
    print("=" * 70)
    print("DEMO 2: Sequential vs Random Memory Access (TLB Effects)")
    print("=" * 70)

    # Allocate 32MB -- enough to exceed L1 DTLB coverage with 4KB pages
    buf_size = 32 * 1024 * 1024
    num_accesses = 200_000

    print(f"\nBuffer size: {buf_size // (1024*1024)} MB")
    print(f"Number of accesses: {num_accesses:,}")
    print(f"Pages in buffer (4KB): {buf_size // PAGE_4K:,}")
    print(f"L1 DTLB entries (4KB): ~64 -> covers {64 * PAGE_4K // 1024} KB of {buf_size // 1024} KB")

    buf = mmap.mmap(-1, buf_size, access=mmap.ACCESS_WRITE)

    # Pre-fault all pages
    for i in range(0, buf_size, PAGE_4K):
        buf[i] = 0x42

    # Sequential access with stride = 4KB (one access per page, sequential)
    sequential_offsets = [(i * PAGE_4K) % buf_size for i in range(num_accesses)]

    # Random access (random pages -- causes TLB thrashing)
    random.seed(42)
    num_pages = buf_size // PAGE_4K
    random_offsets = [random.randint(0, num_pages - 1) * PAGE_4K for _ in range(num_accesses)]

    # Stride-1 access (within same page -- maximum TLB reuse)
    cache_line_offsets = [(i * 64) % buf_size for i in range(num_accesses)]

    patterns = [
        ("Cache-line stride (64B)", cache_line_offsets,
         "stays within pages, high TLB hit rate"),
        ("Page stride (4KB seq)", sequential_offsets,
         "new page each access, sequential -> HW prefetch helps"),
        ("Random page access", random_offsets,
         "random pages -> maximum TLB misses"),
    ]

    results = []
    # Warm up
    for _ in range(2):
        for _, offsets, _ in patterns:
            s = 0
            for off in offsets[:1000]:
                s += buf[off]

    print(f"\n{'Pattern':<30} {'Time (ms)':>12} {'ns/access':>12} {'Rationale'}")
    print("-" * 90)

    for name, offsets, rationale in patterns:
        # Time the accesses
        start = time.perf_counter_ns()
        s = 0
        for off in offsets:
            s += buf[off]
        elapsed_ns = time.perf_counter_ns() - start

        elapsed_ms = elapsed_ns / 1_000_000
        ns_per = elapsed_ns / num_accesses
        results.append((name, elapsed_ms, ns_per))
        print(f"{name:<30} {elapsed_ms:>12.2f} {ns_per:>12.1f} {rationale}")

    if len(results) >= 3:
        ratio = results[2][2] / results[0][2]
        print(f"\nRandom/Sequential ratio: {ratio:.1f}x slower")
        print("(Higher ratio = more TLB miss overhead)")
        print("Note: Python overhead dominates, but the trend reflects real hardware behavior.")

    buf.close()
    print()


def demo_3():
    """
    Demo 3: Check Huge Page Statistics

    Read /proc/meminfo for huge page stats on Linux. On macOS, report that
    huge pages are managed differently (superpage support via VM subsystem).
    """
    print("=" * 70)
    print("DEMO 3: System Huge Page Statistics")
    print("=" * 70)

    if IS_LINUX:
        try:
            with open("/proc/meminfo", "r") as f:
                meminfo = f.read()

            print("\n--- /proc/meminfo huge page fields ---")
            huge_fields = {}
            for line in meminfo.splitlines():
                if "huge" in line.lower() or "Huge" in line:
                    key, _, value = line.partition(":")
                    value = value.strip()
                    huge_fields[key.strip()] = value
                    print(f"  {key.strip():<25} {value}")

            # Parse and interpret
            if "HugePages_Total" in huge_fields:
                total = int(huge_fields["HugePages_Total"].split()[0])
                free = int(huge_fields.get("HugePages_Free", "0").split()[0])
                rsvd = int(huge_fields.get("HugePages_Rsvd", "0").split()[0])
                surp = int(huge_fields.get("HugePages_Surp", "0").split()[0])
                size_kb = int(huge_fields.get("Hugepagesize", "2048 kB").split()[0])

                in_use = total - free + rsvd
                total_mb = total * size_kb / 1024

                print(f"\n--- Interpretation ---")
                print(f"  Page size:      {size_kb} KB ({size_kb / 1024:.0f} MB)")
                print(f"  Total pool:     {total} pages ({total_mb:.0f} MB)")
                print(f"  In use:         {in_use} pages")
                print(f"  Free:           {free} pages")
                print(f"  Reserved:       {rsvd} pages (committed but not faulted)")
                print(f"  Surplus:        {surp} pages (above persistent pool)")

                if total == 0:
                    print("\n  [!] No huge pages reserved. To reserve:")
                    print("      echo 512 > /proc/sys/vm/nr_hugepages")
                    print("      (or add 'hugepages=512' to kernel cmdline)")
            else:
                print("\n  [!] HugePages fields not found in meminfo.")

            # Check THP status
            thp_path = "/sys/kernel/mm/transparent_hugepage/enabled"
            if os.path.exists(thp_path):
                with open(thp_path) as f:
                    thp_status = f.read().strip()
                print(f"\n--- Transparent Huge Pages ---")
                print(f"  Status: {thp_status}")
                if "[always]" in thp_status:
                    print("  WARNING: THP is 'always' -- may cause latency spikes!")
                    print("  For HFT, set to 'never' or 'madvise'.")
                elif "[never]" in thp_status:
                    print("  Good: THP disabled (recommended for HFT).")
                elif "[madvise]" in thp_status:
                    print("  OK: THP only for madvise regions (acceptable for HFT).")

        except FileNotFoundError:
            print("\n  /proc/meminfo not found (expected on this platform).")
        except PermissionError:
            print("\n  Permission denied reading /proc/meminfo.")

    elif IS_MACOS:
        print("\n--- macOS Huge Page Support ---")
        print("  macOS uses 'superpages' (16KB base page on Apple Silicon, 4KB on Intel).")
        print("  The VM subsystem can automatically promote to superpages (2MB).")
        print("  There is no /proc/meminfo or HugeTLB equivalent.")
        print()
        print("  macOS huge page allocation:")
        print("    mmap with VM_FLAGS_SUPERPAGE_SIZE_2MB (Mach VM flag)")
        print("    Not available via standard POSIX mmap -- requires Mach VM API.")
        print()

        # Show page size
        try:
            page_size = os.sysconf("SC_PAGE_SIZE")
            print(f"  System page size: {page_size} bytes ({page_size // 1024} KB)")
        except (ValueError, OSError):
            pass

        # Show physical memory
        try:
            import subprocess
            result = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                mem_bytes = int(result.stdout.strip())
                print(f"  Physical memory:  {mem_bytes / PAGE_1G:.1f} GB")
                print(f"  Total 4KB pages:  {mem_bytes // PAGE_4K:,}")
                print(f"  Total 2MB pages:  {mem_bytes // PAGE_2M:,} (if all were huge)")
        except Exception:
            pass

    else:
        print(f"\n  Platform '{platform.system()}' -- huge page info not available.")

    print()


def demo_4():
    """
    Demo 4: Page Table Depth Comparison

    Demonstrate how huge pages reduce the number of page table levels
    that must be walked on a TLB miss. Simulate the virtual address
    decomposition for each page size.
    """
    print("=" * 70)
    print("DEMO 4: Page Table Walk Depth Comparison")
    print("=" * 70)

    # x86-64 virtual address decomposition
    # 48-bit virtual address (canonical form):
    #   [47:39] PML4 index   (9 bits)
    #   [38:30] PDP index    (9 bits)
    #   [29:21] PD index     (9 bits)
    #   [20:12] PT index     (9 bits)
    #   [11:0]  Page offset  (12 bits)

    test_addresses = [
        0x00007FFE_12345678,   # Typical userspace stack
        0x00005555_ABCD0000,   # Typical code segment
        0x00007F00_00001000,   # Library mapping
    ]

    for vaddr in test_addresses:
        print(f"\nVirtual Address: 0x{vaddr:016X}")
        print("-" * 60)

        # Extract fields (48-bit virtual address)
        pml4_idx = (vaddr >> 39) & 0x1FF
        pdp_idx  = (vaddr >> 30) & 0x1FF
        pd_idx   = (vaddr >> 21) & 0x1FF
        pt_idx   = (vaddr >> 12) & 0x1FF
        offset_4k = vaddr & 0xFFF
        offset_2m = vaddr & 0x1FFFFF
        offset_1g = vaddr & 0x3FFFFFFF

        # 4KB page: full 4-level walk
        print(f"\n  4KB Page (4-level walk):")
        print(f"    PML4[{pml4_idx:>3}] -> PDP[{pdp_idx:>3}] -> PD[{pd_idx:>3}] -> PT[{pt_idx:>3}] -> Offset[0x{offset_4k:03X}]")
        print(f"    Walk: 4 memory reads  |  Offset bits: 12  |  ~20-100ns")

        # 2MB page: 3-level walk (PD is leaf)
        print(f"\n  2MB Huge Page (3-level walk):")
        print(f"    PML4[{pml4_idx:>3}] -> PDP[{pdp_idx:>3}] -> PD[{pd_idx:>3}] -> Offset[0x{offset_2m:05X}]")
        print(f"    Walk: 3 memory reads  |  Offset bits: 21  |  ~15-75ns   |  SAVES 1 level")

        # 1GB page: 2-level walk (PDP is leaf)
        print(f"\n  1GB Gigantic Page (2-level walk):")
        print(f"    PML4[{pml4_idx:>3}] -> PDP[{pdp_idx:>3}] -> Offset[0x{offset_1g:08X}]")
        print(f"    Walk: 2 memory reads  |  Offset bits: 30  |  ~10-50ns   |  SAVES 2 levels")

    # Summary table
    print(f"\n{'':=<60}")
    print(f"{'Page Size':<12} {'Walk Levels':>12} {'Offset Bits':>12} {'Cost (ns)':>12} {'Saved':>10}")
    print(f"{'':=<60}")
    sizes = [
        ("4 KB",  4, 12, "20-100", "-"),
        ("2 MB",  3, 21, "15-75",  "1 level"),
        ("1 GB",  2, 30, "10-50",  "2 levels"),
    ]
    for name, levels, offset, cost, saved in sizes:
        print(f"{name:<12} {levels:>12} {offset:>12} {cost:>12} {saved:>10}")

    print(f"\nEach saved level = one fewer memory read = 5-25ns saved per TLB miss.")
    print(f"With thousands of TLB misses/second, this compounds significantly.")
    print()


def demo_5():
    """
    Demo 5: Memory Access Latency Measurement -- Stride Effects

    Stride through a large memory buffer at different intervals to observe
    TLB miss effects. Larger strides touch more pages per access, causing
    more TLB misses when the stride exceeds TLB coverage.
    """
    print("=" * 70)
    print("DEMO 5: Stride-Based Latency Measurement (TLB Miss Effects)")
    print("=" * 70)

    buf_size = 64 * 1024 * 1024  # 64MB
    buf = mmap.mmap(-1, buf_size, access=mmap.ACCESS_WRITE)

    # Pre-fault all pages
    for i in range(0, buf_size, PAGE_4K):
        buf[i] = 0xAA

    strides = [
        (64,       "64 B   (cache line -- same page, max TLB reuse)"),
        (512,      "512 B  (8 accesses per 4KB page)"),
        (4096,     "4 KB   (1 access per page -- every access = new TLB entry)"),
        (2 * 4096, "8 KB   (skip every other page)"),
        (8 * 4096, "32 KB  (1 access per 8 pages -- severe TLB pressure)"),
    ]

    num_accesses = 100_000

    print(f"\nBuffer: {buf_size // (1024*1024)} MB  |  Accesses per test: {num_accesses:,}")
    print(f"TLB coverage (4KB pages, 64 entries): {64 * 4} KB = 0.25 MB")
    print(f"TLB coverage (2MB pages, 32 entries): {32 * 2} MB = 64 MB")
    print()
    print(f"{'Stride':<55} {'Time (ms)':>10} {'ns/acc':>10} {'Pages':>10}")
    print("-" * 90)

    baseline_ns = None

    for stride, description in strides:
        # How many unique pages are touched?
        offsets = [(i * stride) % buf_size for i in range(num_accesses)]
        unique_pages = len(set(off // PAGE_4K for off in offsets))

        # Warmup
        s = 0
        for off in offsets[:2000]:
            s += buf[off]

        # Timed run (multiple iterations for stability)
        best_ns = float('inf')
        for _ in range(3):
            start = time.perf_counter_ns()
            s = 0
            for off in offsets:
                s += buf[off]
            elapsed = time.perf_counter_ns() - start
            best_ns = min(best_ns, elapsed)

        ms = best_ns / 1_000_000
        ns_per = best_ns / num_accesses
        if baseline_ns is None:
            baseline_ns = ns_per

        print(f"{description:<55} {ms:>10.2f} {ns_per:>10.1f} {unique_pages:>10,}")

    # Analysis
    print(f"\n--- Analysis ---")
    print(f"As stride increases, more unique pages are accessed per unit time.")
    print(f"When unique pages exceed TLB capacity (~64 for L1 DTLB), every")
    print(f"access triggers a TLB miss and a page table walk.")
    print()
    print(f"With 2MB huge pages, a 64MB buffer needs only {buf_size // PAGE_2M} TLB entries")
    print(f"(vs {buf_size // PAGE_4K:,} entries with 4KB pages).")
    print(f"This means the entire buffer fits in the L1 DTLB with huge pages,")
    print(f"eliminating ALL TLB misses regardless of stride.")
    print()

    # Show what MAP_HUGETLB would look like
    print(f"--- How to use huge pages for this buffer (Linux) ---")
    print(f"    MAP_HUGETLB = 0x40000; MAP_HUGE_2MB = 21 << 26")
    print(f"    buf = mmap.mmap(-1, {buf_size},")
    print(f"        flags=MAP_PRIVATE|MAP_ANONYMOUS|MAP_HUGETLB, prot=PROT_READ|PROT_WRITE)")
    print(f"    Requires: echo 32 > /proc/sys/vm/nr_hugepages")

    buf.close()
    print()


if __name__ == "__main__":
    print("=" * 70)
    print("     DAY 22: HUGE PAGES")
    print("     OS Learning Path - Phase 3: Memory Management")
    print("=" * 70)
    print()

    demos = [
        (demo_1, "TLB Coverage Calculator"),
        (demo_2, "Sequential vs Random Access Patterns"),
        (demo_3, "System Huge Page Statistics"),
        (demo_4, "Page Table Walk Depth Comparison"),
        (demo_5, "Stride-Based Latency Measurement"),
    ]

    for i, (fn, name) in enumerate(demos, 1):
        try:
            fn()
        except Exception as e:
            print(f"  [!] Demo {i} ({name}) failed: {e}")
            print()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. TLB COVERAGE IS THE BOTTLENECK
       - 64 DTLB entries x 4KB = 256KB coverage (easily exceeded)
       - 64 DTLB entries x 2MB = 128MB coverage (512x improvement)
       - Most HFT working sets fit in TLB with 2MB pages

    2. USE EXPLICIT HUGETLB, NOT THP
       - THP causes unpredictable latency spikes from compaction
       - HugeTLB pages are pre-allocated, pinned, never compacted
       - Failure is deterministic ENOMEM, not a 100ms stall

    3. HUGE PAGES REDUCE WALK DEPTH
       - 4KB: 4-level walk (4 memory reads per TLB miss)
       - 2MB: 3-level walk (saves 5-25ns per miss)
       - 1GB: 2-level walk (saves 10-50ns per miss)

    4. HFT STANDARD PRACTICE
       - Boot config: hugepagesz=1G hugepages=8 hugepagesz=2M hugepages=2048
       - Disable THP: transparent_hugepage=never
       - DPDK requires huge pages for DMA buffers
       - NUMA-aware reservation for local memory access

    5. MONITORING
       - /proc/meminfo: HugePages_Total, HugePages_Free
       - perf stat -e dTLB-load-misses,dTLB-store-misses
       - /proc/<pid>/smaps: AnonHugePages per VMA
    """)
    print("=" * 70)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "Transparent Hugepage Support" -- THP modes, khugepaged,
#   and madvise(MADV_HUGEPAGE).
#   https://docs.kernel.org/admin-guide/mm/transhuge.html
# - Kernel docs, "HugeTLB Pages" -- reserving explicit 2MB/1GB pages via
#   hugetlbfs and boot-time pools.
#   https://docs.kernel.org/admin-guide/mm/hugetlbpage.html
# - LWN, "Transparent huge pages in 2.6.38" -- the design and trade-offs of
#   automatic hugepage promotion.
#   https://lwn.net/Articles/423584/
# =============================================================================
