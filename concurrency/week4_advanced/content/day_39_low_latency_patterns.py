"""
Day 39: Low-Latency Concurrency Patterns
==========================================

Optiver, HRT, Jump Trading, and IMC ask about these patterns in
interviews.  This day covers the OS-level and hardware-level
techniques that shave microseconds off latency in trading systems.

=============================================================================
1. HUGE PAGES
=============================================================================

    Normal page: 4 KiB.  Huge page: 2 MiB or 1 GiB.

    Why they matter:
      - The TLB (Translation Lookaside Buffer) caches page table entries.
      - A typical L1 TLB has ~64 entries.
      - With 4 KiB pages: 64 × 4 KiB = 256 KiB addressable without miss.
      - With 2 MiB pages: 64 × 2 MiB = 128 MiB addressable without miss.
      - That's a 512× improvement in TLB coverage.

    HRT's engineering blog specifically discusses huge pages for reducing
    TLB misses in hot paths.  A single TLB miss costs ~10-100 ns
    (page table walk through 4 levels).

    Linux:
      - Transparent Huge Pages (THP): kernel auto-promotes 4K→2M.
        /sys/kernel/mm/transparent_hugepage/enabled = [always] madvise never
      - Explicit: mmap with MAP_HUGETLB, or hugetlbfs mount.
      - madvise(addr, len, MADV_HUGEPAGE) to hint at promotion.

    Python:
      - mmap.mmap() does not expose MAP_HUGETLB directly.
      - ctypes + libc can call mmap/madvise with the right flags.
      - In practice, THP covers most Python workloads automatically.

=============================================================================
2. CPU AFFINITY / PINNING
=============================================================================

    By default, the OS scheduler can move a thread to any core.
    Migration means:
      - Cold L1/L2 cache on the new core.
      - TLB flush.
      - ~5-10 μs latency spike.

    CPU pinning locks a thread to a specific core:
      os.sched_setaffinity(pid, {core_id})  # Linux only

    Optiver's job descriptions specifically list CPU affinity tuning.

    Best practices:
      - Pin latency-critical threads to isolated cores.
      - Use isolcpus= kernel parameter to keep the OS scheduler
        off those cores entirely.
      - Pin related threads to the same NUMA node.

=============================================================================
3. NUMA (Non-Uniform Memory Access)
=============================================================================

    Multi-socket servers have NUMA topology:

        ┌──────────────┐    interconnect    ┌──────────────┐
        │  NUMA Node 0 │◄──────────────────►│  NUMA Node 1 │
        │  Cores 0-7   │                    │  Cores 8-15  │
        │  RAM 0-64GB  │                    │  RAM 64-128GB│
        └──────────────┘                    └──────────────┘

    LOCAL memory access:  ~80 ns
    REMOTE memory access: ~140 ns  (1.7× slower)

    If a thread on Core 0 accesses memory allocated by Core 12,
    it must cross the interconnect (QPI/UPI) -- slower.

    Rules:
      - Allocate memory on the same NUMA node as the thread that uses it.
      - Use numactl --cpunodebind=0 --membind=0 ./program
      - In Python: os.sched_setaffinity() for CPU, but no direct NUMA
        memory binding API.  Use ctypes to call libnuma if needed.

=============================================================================
4. SPIN LOCKS vs BLOCKING LOCKS
=============================================================================

    Blocking lock (threading.Lock):
      - Thread goes to sleep (context switch to kernel).
      - Woken up when lock is released (another context switch).
      - Cost: ~1-10 μs per lock/unlock cycle.
      - Good for: long critical sections, oversubscribed systems.

    Spin lock:
      - Thread busy-waits in a loop: while not acquired: pass
      - No context switch.  No kernel involvement.
      - Cost: ~10-100 ns per lock/unlock cycle (if uncontended).
      - Good for: short critical sections on dedicated cores.

    HFT preference: spin locks on pinned cores.  The thread owns the
    core, so busy-waiting doesn't waste resources.

    When to use each:
      Spin lock:  critical section < ~1 μs, dedicated cores, few threads
      Block lock: critical section > ~10 μs, shared cores, many threads

=============================================================================
5. CACHE WARMING / PREFETCHING
=============================================================================

    Before a latency-critical path executes, pre-load the data into
    the CPU cache:

      1. Read (touch) the data structures you'll need.
      2. The cache lines get loaded from DRAM → L3 → L1.
      3. When the hot path runs, it hits L1 instead of DRAM.

    Research shows ~90% latency reduction for pre-warmed caches.

    In C/C++: __builtin_prefetch(addr) or _mm_prefetch()
    In Python: simply iterate over the data before the hot path.

    Trading systems warm the cache during pre-market:
      - Walk the order book data structures.
      - Touch handler function code (instruction cache).
      - Pre-fault pages with mlock() to prevent page faults.

=============================================================================
6. TLB SHOOTDOWNS
=============================================================================

    When one core changes a page table mapping (munmap, mprotect, etc.),
    ALL other cores that might have cached that mapping must flush their
    TLB entries.  This is a TLB SHOOTDOWN:

      1. Core 0 calls munmap().
      2. Kernel sends an IPI (Inter-Processor Interrupt) to all cores.
      3. Each core stops, flushes TLB entries for that range, ACKs.
      4. Core 0 waits for all ACKs before continuing.

    Cost: 5-50 μs depending on core count.  During this time, ALL
    cores are stalled.

    In HFT: avoid munmap/mprotect in hot paths.  Pre-allocate memory.
    Use huge pages (fewer TLB entries → fewer shootdowns).

=============================================================================
7. C-STATES AND P-STATES (CPU POWER MANAGEMENT)
=============================================================================

    Modern CPUs save power by entering sleep states (C-states) and
    adjusting frequency (P-states).  Both are ENEMIES of low latency.

    C-STATES (idle states):
      C0: Active (running code).  No wake-up penalty.
      C1: Halt.  CPU clock stopped.  Wake-up: ~1 μs.
      C1E: Enhanced halt + voltage reduction.  Wake-up: ~10 μs.
      C6: Deep sleep.  Caches flushed, voltage near zero.  Wake-up: ~100 μs.

      Problem: if a core is in C6 and a packet arrives, it takes 100 μs
      just to WAKE UP -- before any processing starts.

      Fix: disable deep C-states in BIOS or via kernel:
        echo 0 > /dev/cpu_dma_latency  # keeps all cores in C0
        # Or: intel_idle.max_cstate=0 on kernel command line

    P-STATES (performance states / frequency scaling):
      P0: Maximum frequency (turbo boost).
      P1: Rated/base frequency.
      Pn: Lower frequencies for power savings.

      Problem: CPU frequency scaling adds jitter (~10-50 μs per transition).

      Fix: lock frequency to max:
        cpupower frequency-set -g performance
        # Or: intel_pstate=disable + acpi-cpufreq governor=performance

    INTERVIEW: "What are C-states and why disable them for HFT?"
    → Sleep states that save power but add wake-up latency (up to 100+ μs).
    HFT pins cores at C0 (always active) and P0 (max frequency).

=============================================================================
8. KERNEL BYPASS AND io_uring
=============================================================================

    The Linux kernel network stack adds ~5-10 μs per packet (syscall
    overhead, protocol processing, buffer copies, scheduler).  For HFT,
    that's unacceptable.

    DPDK (Data Plane Development Kit):
      - User-space drivers poll NIC directly (no kernel).
      - Packets go NIC → user-space memory via DMA, zero copy.
      - Latency: sub-microsecond per packet.
      - Trade-off: dedicates CPU cores to polling (100% busy).

    XDP (eXpress Data Path):
      - eBPF programs run INSIDE the kernel at the driver level.
      - Can filter/redirect packets before they reach the network stack.
      - Lower latency than the full kernel stack, but not as fast as DPDK.

    io_uring (Linux 5.1+):
      - Batches syscalls via a shared ring buffer between user and kernel.
      - One syscall can submit/complete dozens of I/O operations.
      - Reduces syscall overhead from ~300 ns each to amortized ~10 ns.
      - Supports: read, write, sendmsg, recvmsg, accept, connect, etc.
      - Python: uvloop uses io_uring on Linux for async I/O.

    INTERVIEW: "What is kernel bypass?" → Skip the kernel network stack
    entirely (DPDK) or partially (XDP).  Reduces packet latency from
    ~5-10 μs to <1 μs.  Trade-off: no kernel protection, busy-poll cores.

=============================================================================
9. LINUX PROFILING TOOLS FOR LATENCY
=============================================================================

    perf stat / perf record:
      - Hardware performance counters: cache misses, branch mispredictions,
        IPC (instructions per cycle), context switches.
      - perf stat -e cache-misses,context-switches ./my_program
      - perf record -g ./my_program → generates flame graph data.

    ftrace:
      - Kernel function tracer built into Linux.
      - Trace scheduling events, syscalls, IRQ handling.
      - echo function_graph > /sys/kernel/debug/tracing/current_tracer

    eBPF / bpftrace:
      - Programmable kernel tracing with near-zero overhead.
      - bpftrace -e 'tracepoint:sched:sched_switch { printf("..."); }'
      - Can trace: syscall latency, lock contention, network events,
        cache misses, page faults — all in production.
      - HFT firms use eBPF for always-on production monitoring.

    Python-specific: py-spy (covered in Day 52) for user-space profiling.
    Combine with perf for full-stack visibility (kernel + user).

    INTERVIEW: "How would you profile a latency spike in production?"
    → Start with perf stat for hardware counters, ftrace for scheduling,
    bpftrace for targeted tracing.  Combine with application-level
    profiling (py-spy, cProfile) for full-stack analysis.

=============================================================================
7. IRQ AFFINITY
=============================================================================

    Network interrupts (IRQs) can fire on any core by default.
    If an IRQ fires on your latency-critical core, it pauses your thread.

    Fix: steer IRQs to non-critical cores.
      echo 2 > /proc/irq/<IRQ>/smp_affinity  # only core 1

    Combined with CPU isolation (isolcpus=) and thread pinning,
    this ensures the critical core runs ONLY your trading thread.

=============================================================================
8. LATENCY PERCENTILES (p50 / p99 / p99.9)
=============================================================================

    In HFT, AVERAGE latency is nearly meaningless.  What matters is
    TAIL LATENCY: the worst-case times that affect real trading.

    Percentile   Meaning             HFT target (C++)
    ───────────  ──────────────────  ──────────────────
    p50 (median) Half of events      ~1-5 μs
    p99          99th percentile     ~10-50 μs
    p99.9        1 in 1000 events    ~100-500 μs
    p99.99       1 in 10000 events   ~1-5 ms

    WHY TAIL LATENCY MATTERS:
      - A trading system processes millions of events/day.
      - p99.9 = 1 in 1000 = thousands of slow events per day.
      - One slow event at the wrong time = missed trade = real money lost.
      - Clients experience the worst case, not the average.

    COMMON CAUSES OF TAIL LATENCY:
      1. GC pauses (Java/Python): stop-the-world collection.
      2. Page faults: first access to mmap'd memory.
      3. Context switches: thread preempted by OS scheduler.
      4. C-state wake-up: CPU in deep sleep → 100+ μs penalty.
      5. Lock contention: waiting for a busy lock.
      6. TLB misses: cache not warm for infrequently-accessed pages.
      7. Kernel interrupts (IRQ): network/disk interrupts on your core.

    INTERVIEW: "You improved median latency but p99 regressed. Hypotheses?"
    → (1) New code path causes GC pressure (more allocations → more pauses).
      (2) Lock contention: new lock or wider critical section.
      (3) Memory layout change: more TLB/cache misses under load.
      (4) Batching optimization: median improves but stragglers get worse.
      Always measure with histograms, not just averages.

    HOW TO MEASURE:
      - Record individual latencies in a ring buffer or histogram.
      - Use HDR Histogram (high dynamic range) for sub-microsecond bins.
      - In Python: statistics.quantiles(), numpy.percentile(), or
        manual sorted-array + index calculation.
      - In production: perf stat, bpftrace histograms, or Prometheus.

    FPGA ACCELERATION:
      Some firms (Jump Trading, Citadel, Virtu) use FPGAs for the
      hottest path: network packet → parse → match → response.
      FPGA latency: ~100-500 ns end-to-end (sub-microsecond).
      Software can't compete on raw speed, but FPGAs are harder to
      develop and debug.  Interview topic: know it exists, know the
      tradeoff (latency vs development complexity).
"""

import threading
import time
import os
import sys
import ctypes
import struct


# ---------------------------------------------------------------------------
# Demo 1: CPU affinity and cache effects
# ---------------------------------------------------------------------------

def demo_cpu_affinity():
    """Demonstrate CPU affinity APIs and measure migration cost."""

    print("=" * 65)
    print("DEMO 1: CPU Affinity -- Pinning Threads to Cores")
    print("=" * 65)

    cpu_count = os.cpu_count() or 1
    print(f"  Available CPUs: {cpu_count}")

    has_affinity = hasattr(os, 'sched_setaffinity')

    if has_affinity:
        current = os.sched_getaffinity(0)
        print(f"  Current affinity mask: {current}")

        # Pin to core 0
        os.sched_setaffinity(0, {0})
        pinned = os.sched_getaffinity(0)
        print(f"  After pinning to core 0: {pinned}")

        # Benchmark with pinning
        iterations = 1_000_000
        t0 = time.perf_counter()
        total = 0
        for i in range(iterations):
            total += i
        pinned_time = time.perf_counter() - t0

        # Restore and benchmark without pinning
        os.sched_setaffinity(0, current)
        t0 = time.perf_counter()
        total = 0
        for i in range(iterations):
            total += i
        unpinned_time = time.perf_counter() - t0

        print(f"  Pinned to core 0:  {pinned_time:.4f}s")
        print(f"  All cores allowed: {unpinned_time:.4f}s")
    else:
        print(f"  os.sched_setaffinity not available on {sys.platform}")
        print(f"  (Linux only -- macOS uses Mach thread policies)")

    print(f"""
  WHY PIN: When a thread migrates between cores, it loses its L1/L2
  cache contents and TLB entries.  Re-warming costs ~5-10 μs.  For
  HFT, this is unacceptable in the hot path.

  INTERVIEW: "How do you ensure a latency-critical thread stays on
  one core?" → os.sched_setaffinity() + isolcpus= kernel parameter
  + IRQ affinity to steer interrupts away from that core.
""")


# ---------------------------------------------------------------------------
# Demo 2: Spin lock vs blocking lock
# ---------------------------------------------------------------------------

class SpinLock:
    """A simple test-and-set spin lock."""

    def __init__(self):
        self._locked = False
        self._real_lock = threading.Lock()

    def acquire(self):
        while True:
            with self._real_lock:
                if not self._locked:
                    self._locked = True
                    return

    def release(self):
        with self._real_lock:
            self._locked = False

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *args):
        self.release()


def demo_spin_vs_blocking():
    """Compare spin lock and blocking lock performance."""

    print("=" * 65)
    print("DEMO 2: Spin Lock vs Blocking Lock")
    print("=" * 65)

    iterations = 50_000
    counter_spin = [0]
    counter_block = [0]

    spin = SpinLock()
    block = threading.Lock()

    def spin_worker():
        for _ in range(iterations):
            with spin:
                counter_spin[0] += 1

    def block_worker():
        for _ in range(iterations):
            with block:
                counter_block[0] += 1

    # Spin lock benchmark
    t0 = time.perf_counter()
    threads = [threading.Thread(target=spin_worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    spin_time = time.perf_counter() - t0

    # Blocking lock benchmark
    t0 = time.perf_counter()
    threads = [threading.Thread(target=block_worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    block_time = time.perf_counter() - t0

    print(f"  Iterations per thread: {iterations:,}")
    print(f"  Spin lock:     {spin_time:.3f}s  (counter={counter_spin[0]:,})")
    print(f"  Blocking lock: {block_time:.3f}s  (counter={counter_block[0]:,})")

    print(f"""
  In Python (with GIL), the blocking lock typically wins because
  spin-waiting burns GIL cycles.  In C/C++ on dedicated cores with
  short critical sections, spin locks are 10-100x faster because
  they avoid the ~1 μs context switch overhead.

  HFT PATTERN: Use spin locks for < 1 μs critical sections on
  pinned cores.  Use adaptive locks (spin briefly, then block) for
  everything else.
""")


# ---------------------------------------------------------------------------
# Demo 3: Huge pages and TLB coverage
# ---------------------------------------------------------------------------

def demo_huge_pages():
    """Explain huge page benefits with calculations."""

    print("=" * 65)
    print("DEMO 3: Huge Pages -- TLB Coverage Math")
    print("=" * 65)

    # TLB size estimates
    l1_tlb_entries = 64  # typical
    l2_tlb_entries = 1536  # typical on modern Intel

    page_4k = 4 * 1024
    page_2m = 2 * 1024 * 1024
    page_1g = 1 * 1024 * 1024 * 1024

    scenarios = [
        ("4 KiB pages", page_4k),
        ("2 MiB huge pages", page_2m),
        ("1 GiB huge pages", page_1g),
    ]

    print(f"  L1 dTLB entries: {l1_tlb_entries}")
    print(f"  L2 sTLB entries: {l2_tlb_entries}")
    print()

    for name, psize in scenarios:
        l1_coverage = l1_tlb_entries * psize
        l2_coverage = l2_tlb_entries * psize
        print(f"  {name}:")
        print(f"    L1 TLB covers: {l1_coverage / (1024**2):>10.1f} MiB")
        print(f"    L2 TLB covers: {l2_coverage / (1024**2):>10.1f} MiB")

    print(f"""
  With 4K pages, the L1 TLB covers only 256 KiB -- less than a
  typical L1 cache!  Any working set > 256 KiB will cause TLB misses.

  With 2M huge pages, L1 TLB covers 128 MiB -- enough for most
  hot-path data structures.  TLB misses essentially disappear.

  HOW TO ENABLE (Linux):
    # Check current status
    cat /sys/kernel/mm/transparent_hugepage/enabled

    # Enable THP for all allocations
    echo always > /sys/kernel/mm/transparent_hugepage/enabled

    # Or per-process with madvise:
    import ctypes, mmap
    # buf = mmap.mmap(-1, 2*1024*1024)  # anonymous 2MB mapping
    # libc.madvise(ctypes.c_void_p(id(buf)), len(buf), 14)  # MADV_HUGEPAGE=14

  INTERVIEW: "Why do HFT systems use huge pages?" → Reduce TLB misses.
  A TLB miss triggers a 4-level page table walk costing ~10-100 ns.
  With 2M pages, TLB covers 512x more address space.
""")


# ---------------------------------------------------------------------------
# Demo 4: Cache warming demonstration
# ---------------------------------------------------------------------------

def demo_cache_warming():
    """Show how pre-touching data reduces latency."""

    print("=" * 65)
    print("DEMO 4: Cache Warming -- Pre-Touch for Lower Latency")
    print("=" * 65)

    size = 4 * 1024 * 1024  # 4 MB -- bigger than L2, fits in L3
    data = bytearray(size)

    # Cold access (data may not be in cache)
    cold_times = []
    for trial in range(3):
        fresh_data = bytearray(size)  # new allocation, cache-cold
        t0 = time.perf_counter()
        total = 0
        for i in range(0, size, 64):
            total += fresh_data[i]
        cold_times.append(time.perf_counter() - t0)

    # Warm access (pre-touch first)
    warm_times = []
    for trial in range(3):
        fresh_data = bytearray(size)
        # WARM: read every cache line to pull into cache
        for i in range(0, size, 64):
            _ = fresh_data[i]
        # Now time the actual access
        t0 = time.perf_counter()
        total = 0
        for i in range(0, size, 64):
            total += fresh_data[i]
        warm_times.append(time.perf_counter() - t0)

    avg_cold = sum(cold_times) / len(cold_times)
    avg_warm = sum(warm_times) / len(warm_times)

    print(f"  Data size: {size // (1024*1024)} MiB")
    print(f"  Cold access (avg of 3): {avg_cold:.4f}s")
    print(f"  Warm access (avg of 3): {avg_warm:.4f}s")
    if avg_cold > 0:
        improvement = (1 - avg_warm / avg_cold) * 100
        print(f"  Improvement: {improvement:.0f}% faster after warming")

    print(f"""
  TRADING APPLICATION:
    Before market open, warm the cache by:
    1. Walking all order book data structures (data cache).
    2. Calling handler functions with dummy data (instruction cache).
    3. mlock() all pages to prevent page faults during trading.
    4. Pre-fault stack pages for all threads.

  This is why HFT systems have a "pre-market warm-up" phase.
""")


# ---------------------------------------------------------------------------
# Demo 5: TLB shootdown explanation
# ---------------------------------------------------------------------------

def demo_tlb_shootdown():
    """Explain TLB shootdowns and their impact."""

    print("=" * 65)
    print("DEMO 5: TLB Shootdowns -- The Hidden Latency Killer")
    print("=" * 65)

    print("""
  A TLB SHOOTDOWN happens when:
    1. Thread on Core 0 calls munmap(), mprotect(), or similar.
    2. The kernel must invalidate TLB entries on ALL cores that
       might have cached mappings for those pages.
    3. It sends an IPI (Inter-Processor Interrupt) to each core.
    4. Each core stops what it's doing, flushes TLB entries, ACKs.
    5. Core 0 waits for all ACKs before continuing.

  Timeline:
    Core 0: munmap() → send IPI → [wait 5-50 μs] → continue
    Core 1: [running] → IPI → flush TLB → ACK → [resume]
    Core 2: [running] → IPI → flush TLB → ACK → [resume]
    ...

  EVERY core is disrupted, not just the one calling munmap().

  WHAT TRIGGERS SHOOTDOWNS:
    - munmap() / mremap()
    - mprotect() changing permissions
    - fork() (CoW page table setup)
    - Transparent Huge Page compaction/splitting
    - Python's memory allocator returning pages to the OS

  HOW TO AVOID:
    - Pre-allocate all memory at startup, never free it.
    - Use huge pages (fewer entries → fewer shootdowns).
    - Use memory pools / arena allocators.
    - Avoid fork() in the hot path (use posix_spawn instead).
    - mlock() pages to prevent the kernel from reclaiming them.
""")

    # Demonstrate with a simple allocation/deallocation cycle
    import mmap

    alloc_sizes = [4096, 2 * 1024 * 1024, 16 * 1024 * 1024]

    for alloc_size in alloc_sizes:
        times = []
        for _ in range(5):
            buf = mmap.mmap(-1, alloc_size)
            t0 = time.perf_counter()
            buf.close()  # triggers munmap → potential TLB shootdown
            times.append(time.perf_counter() - t0)
        avg = sum(times) / len(times) * 1e6
        print(f"  munmap({alloc_size//1024:>6d} KiB): avg {avg:>8.1f} μs")

    print(f"""
  Larger unmaps tend to cause more TLB invalidations.  On a server
  with 64 cores, a single munmap can stall ALL cores for 50+ μs.

  INTERVIEW: "What is a TLB shootdown?" → When one core modifies
  page tables, it must IPI all other cores to flush their TLB.
  This is why HFT avoids dynamic memory allocation in hot paths.
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 39: LOW-LATENCY CONCURRENCY PATTERNS")
    print("*" * 65)
    print()

    demo_cpu_affinity()
    demo_spin_vs_blocking()
    demo_huge_pages()
    demo_cache_warming()
    demo_tlb_shootdown()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. HUGE PAGES: 2 MiB pages give 512× more TLB coverage.
       TLB miss = 10-100 ns page table walk.  Use THP or hugetlbfs.

    2. CPU PINNING: os.sched_setaffinity() + isolcpus= kernel param.
       Prevents migration, keeps cache warm.  Combine with IRQ affinity.

    3. NUMA: local memory ~80 ns, remote ~140 ns.  Allocate memory
       on the same NUMA node as the thread that uses it.

    4. SPIN LOCKS: 10-100 ns (no syscall) vs blocking: ~1-10 μs.
       Use spin locks for < 1 μs critical sections on dedicated cores.

    5. CACHE WARMING: pre-touch data before the hot path.  Walk data
       structures + call handlers with dummy data during pre-market.

    6. TLB SHOOTDOWNS: munmap/mprotect sends IPI to ALL cores.
       Pre-allocate everything, never free in the hot path.

    7. C-STATES / P-STATES: disable deep sleep states (C1E, C6) in
       BIOS to prevent wake-up latency spikes of 10-100+ μs.  Lock
       CPU frequency (P-state = max) to avoid scaling delays.

    8. KERNEL BYPASS: DPDK/XDP skip the kernel network stack entirely.
       io_uring batches syscalls to amortize kernel transitions.
       These are the backbone of sub-microsecond HFT networking.

    9. PROFILING: perf stat, bpftrace, ftrace for tracing hot paths.
       eBPF programs can instrument syscalls, scheduling, and network
       events with near-zero overhead.

    10. LATENCY PERCENTILES: p50 (median) is useless alone.  p99 and
        p99.9 measure tail latency that costs real money.  Common
        causes: GC pauses, page faults, context switches, C-state
        wake-up.  Always measure with histograms, not averages.

    11. THE HFT RECIPE: huge pages + CPU pinning + isolated cores +
        IRQ steering + memory pre-allocation + cache warming +
        C-state disable + kernel bypass = lowest possible latency.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux Kernel docs: HugeTLB Pages — huge pages and how they multiply TLB
#   coverage
#   https://docs.kernel.org/admin-guide/mm/hugetlbpage.html
# - Python docs: os.sched_setaffinity — pin a process to specific CPU cores
#   https://docs.python.org/3/library/os.html#os.sched_setaffinity
# - LMAX Disruptor — cache-friendly ring buffer for ultra-low-latency handoff
#   https://lmax-exchange.github.io/disruptor/disruptor.html
# =============================================================================
