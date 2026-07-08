#!/usr/bin/env python3
"""
Day 20: Page Faults - The Hidden Cost of Memory Access

=============================================================================
THEORY: PAGE FAULTS IN VIRTUAL MEMORY
=============================================================================

When a process accesses a virtual address, the CPU's Memory Management Unit
(MMU) translates it to a physical address via the page table. If the mapping
is missing or invalid, the CPU raises a PAGE FAULT -- a trap into the kernel.

There are two kinds of page faults:

  MINOR PAGE FAULT (soft fault)
  ─────────────────────────────
  The data IS already in physical memory, but the page table entry (PTE)
  is not set up for this process. The kernel just needs to update the PTE.

  Common causes:
  - First access to an mmap'd region (demand paging)
  - Shared library pages already loaded by another process
  - CoW pages that haven't been written to yet

  Cost: ~1-10 microseconds (no disk I/O, just kernel bookkeeping)

  MAJOR PAGE FAULT (hard fault)
  ─────────────────────────────
  The data is NOT in physical memory. It must be loaded from disk.

  Common causes:
  - Page was swapped out to swap space
  - File-backed mapping not yet read from disk
  - Executable code pages on first access

  Cost: ~1-10 MILLISECONDS (disk I/O required -- 1000x worse than minor)


PAGE FAULT HANDLER FLOW
========================

  Process accesses virtual address 0x7fff1234
       |
       v
  ┌──────────────────┐
  │  MMU checks TLB  │──── TLB hit ──> Physical address (fast path)
  └────────┬─────────┘
           │ TLB miss
           v
  ┌──────────────────┐
  │ Walk page table  │──── PTE valid ──> Load TLB, retry (still fast)
  └────────┬─────────┘
           │ PTE invalid / not present
           v
  ┌──────────────────┐
  │  PAGE FAULT TRAP │  CPU switches to kernel mode
  └────────┬─────────┘
           v
  ┌──────────────────────────────────┐
  │  Kernel page fault handler       │
  │  1. Find VMA for faulting addr   │
  │  2. Check permissions (r/w/x)   │
  │  3. If no VMA -> SIGSEGV        │
  └────────┬─────────────────────────┘
           │
     ┌─────┴──────┐
     │             │
  MINOR          MAJOR
     │             │
  Allocate      Read from disk
  frame,        (swap or file),
  zero-fill     allocate frame,
  or share      copy data in
     │             │
     └─────┬───────┘
           v
  ┌──────────────────┐
  │ Update PTE,      │
  │ flush TLB entry, │
  │ return to user   │
  └──────────────────┘


DEMAND PAGING
=============
When you call mmap() or malloc(), the kernel does NOT allocate physical
frames immediately. It just creates a Virtual Memory Area (VMA) descriptor.
Physical pages are allocated one at a time, on first access. This is
"demand paging" -- the kernel is lazy by design.

  malloc(1 GB)
     │
     v
  Kernel: "Sure, here's 1 GB of virtual addresses" (instant, ~0 cost)
  Physical RAM used: 0 bytes

  First access to page at offset 0:
     -> minor page fault -> allocate 1 physical page (4 KB)

  First access to page at offset 4096:
     -> minor page fault -> allocate 1 physical page (4 KB)

  ... and so on. You only pay for what you touch.


COPY-ON-WRITE (CoW)
====================
When fork() creates a child process, the kernel does NOT copy all parent
memory. Instead, both parent and child share the same physical pages, with
PTEs marked read-only.

  Before fork():
  ┌─────────────┐
  │  Parent PTE  │───> Physical Page (R/W)
  └─────────────┘

  After fork():
  ┌─────────────┐
  │  Parent PTE  │──┐
  └─────────────┘   │──> Physical Page (now R/O in both PTEs)
  ┌─────────────┐   │
  │  Child PTE   │──┘
  └─────────────┘

  Parent writes to page:
  1. CPU sees PTE is read-only -> page fault
  2. Kernel sees this is a CoW page
  3. Kernel allocates NEW physical page
  4. Copies contents from original
  5. Updates parent PTE to point to new page (R/W)
  6. If child is sole remaining user, child PTE becomes R/W too


PRE-FAULTING: AVOIDING RUNTIME PAGE FAULTS
===========================================
In HFT, page faults on the hot path are unacceptable. A single major fault
costs milliseconds -- an eternity when your latency budget is microseconds.

Techniques to pre-fault memory:
- MAP_POPULATE:   mmap flag that pre-faults all pages at mmap time
- mlock/mlockall: Lock pages in RAM (prevents swap-out AND forces allocation)
- memset/memcpy:  Touch every page during initialization (manual pre-fault)
- madvise:        MADV_WILLNEED hints kernel to prefetch pages

  Startup (cold path):                  Hot path (trading):
  ┌──────────────────┐                  ┌──────────────────┐
  │ mmap + mlock     │                  │ Read/write to    │
  │ Pre-touch all    │ ─── no faults ─> │ pre-faulted      │
  │ pages            │                  │ memory           │
  └──────────────────┘                  └──────────────────┘


=============================================================================
INTERVIEW Q&A
=============================================================================

Q: What's the difference between a major and minor page fault?
A: A MINOR fault means the data is already in physical memory but the
   page table entry isn't set up -- the kernel just updates the PTE
   (~1-10 us). A MAJOR fault means the data must be loaded from disk
   (swap or file) -- this costs ~1-10 ms, roughly 1000x more expensive.
   In HFT, even minor faults are avoided on hot paths via pre-faulting.

Q: Explain copy-on-write and when it triggers.
A: After fork(), parent and child share physical pages marked read-only.
   A write attempt triggers a page fault. The kernel then copies the page
   to a new frame and updates the writing process's PTE. This makes fork()
   O(page_table_size) instead of O(memory_size). CoW is why fork()+exec()
   is efficient -- the child rarely writes to parent memory before exec().

Q: How do you pre-fault memory and why would you in HFT?
A: Use mmap with MAP_POPULATE to fault in all pages at map time, mlock()
   to pin pages in RAM (also forces allocation), or manually touch every
   page with memset. This moves all page faults to the initialization
   phase so the hot trading path never takes a fault. Even a minor fault
   costs 1-10 us, which is unacceptable when your tick-to-trade budget
   is under 5 us.

Q: What is demand paging?
A: The kernel allocates physical memory lazily -- virtual addresses are
   assigned immediately (cheap), but physical frames are only allocated
   on first access via page faults. This means malloc(1GB) uses ~0 RAM
   until you actually touch the pages. It's efficient for sparse access
   but introduces latency jitter for HFT systems.

=============================================================================
"""

import os
import sys
import time
import mmap
import struct
import resource
import platform
import multiprocessing

PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")  # typically 4096


def get_page_faults():
    """Return (minor_faults, major_faults) for the current process."""
    usage = resource.getrusage(resource.RUSAGE_SELF)
    # ru_minflt = minor page faults (no I/O)
    # ru_majflt = major page faults (required I/O)
    return usage.ru_minflt, usage.ru_majflt


def demo_1_basic_page_fault_counting():
    """
    Demo 1: Trigger and Count Page Faults
    ======================================
    Use resource.getrusage() to measure page faults before and after
    touching memory. Shows that accessing new memory causes minor faults.
    """
    print("=" * 70)
    print("DEMO 1: Basic Page Fault Counting with getrusage()")
    print("=" * 70)

    min_before, maj_before = get_page_faults()
    print(f"\nBefore allocation:")
    print(f"  Minor faults: {min_before}")
    print(f"  Major faults: {maj_before}")

    # Allocate and touch memory using bytearray (forces page allocation)
    size = 10 * 1024 * 1024  # 10 MB
    print(f"\nAllocating and touching {size // (1024*1024)} MB via bytearray...")
    data = bytearray(size)
    # Touch every page to ensure faults happen
    for offset in range(0, size, PAGE_SIZE):
        data[offset] = 0xFF

    min_after, maj_after = get_page_faults()
    print(f"\nAfter allocation and access:")
    print(f"  Minor faults: {min_after}")
    print(f"  Major faults: {maj_after}")

    min_delta = min_after - min_before
    maj_delta = maj_after - maj_before
    expected_pages = size // PAGE_SIZE

    print(f"\nPage fault delta:")
    print(f"  Minor: +{min_delta} (expected ~{expected_pages} for {size // (1024*1024)} MB)")
    print(f"  Major: +{maj_delta} (should be ~0 for fresh allocation)")
    print(f"  Page size: {PAGE_SIZE} bytes")

    # Minor faults may exceed expected_pages due to internal allocations
    # by the Python runtime, but should be in the same ballpark
    if min_delta >= expected_pages * 0.5:
        print(f"\n  [OK] Got >= 50% of expected faults -- demand paging confirmed.")
    else:
        print(f"\n  [INFO] Fault count varies by OS/allocator strategy.")

    del data
    print()


def demo_2_demand_paging():
    """
    Demo 2: Demand Paging -- Pages Allocated on Access, Not at mmap Time
    =====================================================================
    Create a large anonymous mmap region and show that faults only happen
    as we touch pages, not when the region is created.
    """
    print("=" * 70)
    print("DEMO 2: Demand Paging -- Lazy Allocation via mmap")
    print("=" * 70)

    region_size = 64 * 1024 * 1024  # 64 MB
    pages_total = region_size // PAGE_SIZE

    # Create anonymous mmap region (no physical memory yet)
    min_before, maj_before = get_page_faults()

    mm = mmap.mmap(-1, region_size, mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS,
                   mmap.PROT_READ | mmap.PROT_WRITE)

    min_after_mmap, _ = get_page_faults()
    faults_from_mmap = min_after_mmap - min_before

    print(f"\nmmap({region_size // (1024*1024)} MB) created.")
    print(f"  Faults from mmap() call itself: {faults_from_mmap}")
    print(f"  (Should be very small -- no physical pages allocated yet)")

    # Now touch pages incrementally and measure faults at each step
    steps = [1, 10, 100, 1000, pages_total]
    prev_faults = min_after_mmap

    print(f"\nTouching pages incrementally (total pages: {pages_total}):")
    print(f"  {'Pages touched':>15}  {'New faults':>12}  {'Cumulative faults':>18}")
    print(f"  {'-'*15}  {'-'*12}  {'-'*18}")

    for target in steps:
        if target > pages_total:
            target = pages_total
        # Touch pages up to target
        start_page = 0
        for i in range(start_page, target):
            offset = i * PAGE_SIZE
            mm[offset] = 0x42

        current_faults, _ = get_page_faults()
        new_faults = current_faults - prev_faults
        total_faults = current_faults - min_after_mmap
        prev_faults = current_faults

        print(f"  {target:>15,}  {new_faults:>12,}  {total_faults:>18,}")

    print(f"\n  Key insight: faults grow with pages touched, not region size.")
    print(f"  The OS allocated physical memory lazily, on demand.")

    mm.close()
    print()


def demo_3_copy_on_write_fork():
    """
    Demo 3: Copy-on-Write with fork()
    ==================================
    Fork a child process. Both share pages until the child writes,
    triggering CoW page faults in the child.
    """
    print("=" * 70)
    print("DEMO 3: Copy-on-Write (CoW) with fork()")
    print("=" * 70)

    # Pre-allocate and touch memory in parent
    data_size = 8 * 1024 * 1024  # 8 MB
    data = bytearray(data_size)
    for offset in range(0, data_size, PAGE_SIZE):
        data[offset] = 0xAA

    print(f"\nParent: allocated and touched {data_size // (1024*1024)} MB")
    expected_pages = data_size // PAGE_SIZE

    # Use a pipe to communicate between parent and child
    read_fd, write_fd = os.pipe()

    pid = os.fork()

    if pid == 0:
        # Child process
        os.close(read_fd)

        min_before, maj_before = get_page_faults()

        # Read-only access -- should NOT trigger CoW faults
        checksum = 0
        for offset in range(0, data_size, PAGE_SIZE):
            checksum += data[offset]

        min_after_read, _ = get_page_faults()
        read_faults = min_after_read - min_before

        # Now WRITE to every page -- this triggers CoW
        min_before_write, _ = get_page_faults()
        for offset in range(0, data_size, PAGE_SIZE):
            data[offset] = 0xBB

        min_after_write, _ = get_page_faults()
        write_faults = min_after_write - min_before_write

        # Send results back to parent
        result = struct.pack("iii", read_faults, write_faults, expected_pages)
        os.write(write_fd, result)
        os.close(write_fd)
        os._exit(0)
    else:
        # Parent process
        os.close(write_fd)

        # Wait for child to finish
        result_data = os.read(read_fd, 12)
        os.close(read_fd)
        os.waitpid(pid, 0)

        if len(result_data) == 12:
            read_faults, write_faults, exp = struct.unpack("iii", result_data)
            print(f"\nChild process results:")
            print(f"  Pages in region:               {exp:>8,}")
            print(f"  Faults from READ-only access:  {read_faults:>8,}")
            print(f"  Faults from WRITE access:      {write_faults:>8,}")
            print(f"\n  Key insight: Read-only access shares parent pages (few faults).")
            print(f"  Writing triggers CoW -- kernel copies each page on first write.")
            if write_faults > read_faults:
                print(f"  [OK] Write faults >> read faults: CoW confirmed!")
        else:
            print("  [ERROR] Could not read child results.")

    print()


def demo_4_prefaulting_memory():
    """
    Demo 4: Pre-faulting Memory with MAP_POPULATE and mlock
    ========================================================
    Compare page fault counts between lazy allocation and pre-faulted
    allocation. Shows how HFT systems eliminate runtime faults.
    """
    print("=" * 70)
    print("DEMO 4: Pre-faulting Memory (MAP_POPULATE / mlock)")
    print("=" * 70)

    region_size = 16 * 1024 * 1024  # 16 MB
    expected_pages = region_size // PAGE_SIZE

    # Method 1: Normal mmap (lazy, demand-paged)
    print(f"\nMethod 1: Normal mmap (lazy allocation)...")
    min_before, _ = get_page_faults()
    mm_lazy = mmap.mmap(-1, region_size, mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS,
                        mmap.PROT_READ | mmap.PROT_WRITE)
    min_after_mmap, _ = get_page_faults()
    faults_lazy_mmap = min_after_mmap - min_before

    # Touch all pages
    for offset in range(0, region_size, PAGE_SIZE):
        mm_lazy[offset] = 0x42
    min_after_touch, _ = get_page_faults()
    faults_lazy_touch = min_after_touch - min_after_mmap

    print(f"  Faults from mmap():     {faults_lazy_mmap:>8,}")
    print(f"  Faults from touching:   {faults_lazy_touch:>8,}")
    print(f"  Total:                  {faults_lazy_mmap + faults_lazy_touch:>8,}")
    mm_lazy.close()

    # Method 2: MAP_POPULATE (pre-faults pages at mmap time)
    has_populate = hasattr(mmap, 'MAP_POPULATE')
    if has_populate:
        print(f"\nMethod 2: mmap with MAP_POPULATE (pre-faulted)...")
        min_before, _ = get_page_faults()
        mm_pop = mmap.mmap(-1, region_size,
                           mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS | mmap.MAP_POPULATE,
                           mmap.PROT_READ | mmap.PROT_WRITE)
        min_after_mmap, _ = get_page_faults()
        faults_populate_mmap = min_after_mmap - min_before

        # Touch all pages -- should NOT cause additional faults
        for offset in range(0, region_size, PAGE_SIZE):
            mm_pop[offset] = 0x42
        min_after_touch, _ = get_page_faults()
        faults_populate_touch = min_after_touch - min_after_mmap

        print(f"  Faults from mmap():     {faults_populate_mmap:>8,}")
        print(f"  Faults from touching:   {faults_populate_touch:>8,}")
        print(f"  Total:                  {faults_populate_mmap + faults_populate_touch:>8,}")
        print(f"\n  Key insight: MAP_POPULATE moves faults to mmap() time.")
        print(f"  The hot path (touching) sees zero/minimal faults.")
        mm_pop.close()
    else:
        print(f"\nMethod 2: MAP_POPULATE not available on {platform.system()}.")
        print(f"  MAP_POPULATE is Linux-specific.")

    # Method 3: Manual pre-fault with memset-equivalent
    print(f"\nMethod 3: Manual pre-fault (touch during init)...")
    min_before, _ = get_page_faults()
    mm_manual = mmap.mmap(-1, region_size, mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS,
                          mmap.PROT_READ | mmap.PROT_WRITE)

    # Pre-fault by touching every page during initialization
    for offset in range(0, region_size, PAGE_SIZE):
        mm_manual[offset] = 0x00  # init-phase touch
    min_after_init, _ = get_page_faults()
    faults_init = min_after_init - min_before

    # Now "hot path" access -- should see no faults
    min_before_hot, _ = get_page_faults()
    for offset in range(0, region_size, PAGE_SIZE):
        mm_manual[offset] = 0xFF  # hot-path touch
    min_after_hot, _ = get_page_faults()
    faults_hot = min_after_hot - min_before_hot

    print(f"  Faults during init:     {faults_init:>8,} (acceptable)")
    print(f"  Faults during hot path: {faults_hot:>8,} (should be ~0)")
    mm_manual.close()

    # Method 4: mlock (Linux/macOS)
    print(f"\nMethod 4: mlock (pin pages in RAM)...")
    import ctypes
    import ctypes.util
    libc_name = ctypes.util.find_library("c")
    if libc_name:
        libc = ctypes.CDLL(libc_name, use_errno=True)
        mm_lock = mmap.mmap(-1, region_size, mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS,
                            mmap.PROT_READ | mmap.PROT_WRITE)

        # Get the buffer address via ctypes
        buf = (ctypes.c_char * region_size).from_buffer(mm_lock)
        addr = ctypes.addressof(buf)

        min_before, _ = get_page_faults()
        ret = libc.mlock(ctypes.c_void_p(addr), ctypes.c_size_t(region_size))
        min_after, _ = get_page_faults()
        faults_mlock = min_after - min_before

        if ret == 0:
            print(f"  mlock() succeeded.")
            print(f"  Faults from mlock():    {faults_mlock:>8,}")
            print(f"  mlock forces allocation AND pins pages (no swap-out).")
            libc.munlock(ctypes.c_void_p(addr), ctypes.c_size_t(region_size))
        else:
            errno = ctypes.get_errno()
            print(f"  mlock() failed (errno={errno}) -- may need elevated privileges.")
            print(f"  Try: ulimit -l unlimited, or run as root.")

        mm_lock.close()
    else:
        print(f"  Could not find libc for mlock.")

    print(f"\n  HFT best practice: Pre-fault ALL memory at startup.")
    print(f"  Use MAP_POPULATE + mlock + manual touch for belt-and-suspenders.")
    print()


def demo_5_page_fault_latency():
    """
    Demo 5: Measure Page Fault Latency
    ====================================
    Time individual minor page faults to understand their cost.
    Each first-touch on a new page triggers a minor fault.
    """
    print("=" * 70)
    print("DEMO 5: Page Fault Latency Measurement")
    print("=" * 70)

    num_pages = 4096  # 4096 pages = 16 MB
    region_size = num_pages * PAGE_SIZE

    # Measure time to touch each page for the first time (minor faults)
    mm = mmap.mmap(-1, region_size, mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS,
                   mmap.PROT_READ | mmap.PROT_WRITE)

    min_before, _ = get_page_faults()

    latencies = []
    for i in range(num_pages):
        offset = i * PAGE_SIZE
        t_start = time.perf_counter_ns()
        mm[offset] = 0x42  # first touch -> minor fault
        t_end = time.perf_counter_ns()
        latencies.append(t_end - t_start)

    min_after, _ = get_page_faults()
    actual_faults = min_after - min_before

    # Now measure re-access (no faults)
    re_latencies = []
    for i in range(num_pages):
        offset = i * PAGE_SIZE
        t_start = time.perf_counter_ns()
        mm[offset] = 0x43  # re-access -> no fault
        t_end = time.perf_counter_ns()
        re_latencies.append(t_end - t_start)

    mm.close()

    # Statistics
    latencies.sort()
    re_latencies.sort()

    def percentile(data, p):
        idx = int(len(data) * p / 100)
        return data[min(idx, len(data) - 1)]

    print(f"\nFirst-touch latency (includes minor page fault):")
    print(f"  Pages touched:  {num_pages}")
    print(f"  Actual faults:  {actual_faults}")
    print(f"  Median:         {percentile(latencies, 50):>8,} ns")
    print(f"  P90:            {percentile(latencies, 90):>8,} ns")
    print(f"  P99:            {percentile(latencies, 99):>8,} ns")
    print(f"  Max:            {max(latencies):>8,} ns")
    print(f"  Mean:           {sum(latencies) // len(latencies):>8,} ns")

    print(f"\nRe-access latency (no fault, page already mapped):")
    print(f"  Median:         {percentile(re_latencies, 50):>8,} ns")
    print(f"  P90:            {percentile(re_latencies, 90):>8,} ns")
    print(f"  P99:            {percentile(re_latencies, 99):>8,} ns")
    print(f"  Max:            {max(re_latencies):>8,} ns")
    print(f"  Mean:           {sum(re_latencies) // len(re_latencies):>8,} ns")

    fault_overhead = (sum(latencies) // len(latencies)) - (sum(re_latencies) // len(re_latencies))
    print(f"\nEstimated minor fault overhead: ~{fault_overhead:,} ns per fault")
    print(f"  That's ~{fault_overhead / 1000:.1f} us -- well above HFT latency budgets.")
    print(f"  This is why pre-faulting is mandatory in low-latency systems.")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
#
# 1. PAGE FAULTS are the mechanism by which the OS implements demand paging.
#    They are CPU traps that transfer control to the kernel.
#
# 2. MINOR FAULTS (soft): page is in RAM but PTE not set up. Cost: ~1-10 us.
#    MAJOR FAULTS (hard): page must come from disk. Cost: ~1-10 ms.
#
# 3. DEMAND PAGING means malloc/mmap don't allocate physical memory.
#    Physical frames are allocated one page at a time, on first access.
#
# 4. COPY-ON-WRITE makes fork() efficient. Pages are shared read-only
#    between parent and child. A write triggers a CoW fault and page copy.
#
# 5. PRE-FAULTING is essential for HFT:
#    - MAP_POPULATE: fault pages at mmap time
#    - mlock/mlockall: pin pages in RAM, prevent swap
#    - Manual touch: iterate pages during initialization
#    All faults must happen BEFORE the hot path begins.
#
# 6. Even MINOR faults cost microseconds -- unacceptable when your
#    tick-to-trade latency budget is 1-5 us.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, "Beyond Physical Memory: Mechanisms" -- the present bit, the
#   page-fault handler, and the demand-paging control flow.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/vm-beyondphys.pdf
# - mlock(2) -- pin pages in RAM so the hot path never takes a fault.
#   https://man7.org/linux/man-pages/man2/mlock.2.html
# - madvise(2) -- MADV_WILLNEED to pre-fault a region; MADV_DONTNEED to
#   drop pages and force later demand faults.
#   https://man7.org/linux/man-pages/man2/madvise.2.html
# =============================================================================

if __name__ == "__main__":
    print("Day 20: Page Faults -- The Hidden Cost of Memory Access")
    print(f"Platform: {platform.system()} {platform.machine()}")
    print(f"Page size: {PAGE_SIZE} bytes")
    print()

    demo_1_basic_page_fault_counting()
    demo_2_demand_paging()
    demo_3_copy_on_write_fork()
    demo_4_prefaulting_memory()
    demo_5_page_fault_latency()

    print("=" * 70)
    print("All demos complete. Review output to understand page fault behavior.")
    print("=" * 70)
