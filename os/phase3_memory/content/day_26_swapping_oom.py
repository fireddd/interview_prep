#!/usr/bin/env python3
"""
Day 26 - Swapping and OOM (Out of Memory)
===========================================

When physical RAM is exhausted, the kernel must decide which pages to
evict (swap out) and how to handle the case when even swap is full.

CORE CONCEPTS
-------------

1. Swap Space

   Swap is disk-backed extension of physical RAM.

   Physical RAM (fast)          Swap Space (slow)
   +------------------+        +------------------+
   | Active pages     |        | Evicted pages    |
   | (in use)         | -----> | (not recently    |
   |                  | swap   |  accessed)       |
   |                  | out    |                  |
   |                  | <----- |                  |
   +------------------+ swap   +------------------+
                        in

   Two forms:
   - Swap partition: dedicated disk partition (faster, fixed size)
   - Swap file: regular file on a filesystem (flexible, slightly slower)

   Swap in:  page fault on swapped-out page -> load from swap to RAM
   Swap out: kernel selects a page to evict -> write to swap space

2. Page Replacement Algorithms

   a) Optimal (Belady's Algorithm):
      Replace the page that will not be used for the longest time.
      Theoretical optimum - impossible to implement (requires future
      knowledge). Used as a benchmark for other algorithms.

   b) FIFO (First In, First Out):
      Replace the oldest page. Simple but poor: a frequently used page
      that was loaded early gets evicted. Suffers from Belady's anomaly
      (more frames can increase page faults).

   c) LRU (Least Recently Used):
      Replace the page that has not been accessed for the longest time.
      Good approximation of optimal. Expensive to implement exactly
      (requires timestamp per access or a linked list reordering).

   d) Clock Algorithm (Second Chance):
      Circular list of pages, each with a reference bit.

      Clock hand
         |
         v
      +---+---+---+---+---+---+---+---+
      | 1 | 0 | 1 | 1 | 0 | 1 | 0 | 1 |  reference bits
      +---+---+---+---+---+---+---+---+

      On page fault:
      - Advance hand. If reference bit = 1, clear it (second chance).
      - If reference bit = 0, evict this page.
      Approximates LRU with O(1) overhead per page.

   e) Linux's Approximation (Active/Inactive Lists):
      Two LRU lists:
      - Active list:   recently accessed pages (hot)
      - Inactive list: candidates for eviction (cold)

      New pages -> inactive list
      Accessed again -> promoted to active list
      Active list too large -> demoted to inactive list
      Eviction: take from tail of inactive list

      +--Active List--+     +--Inactive List--+
      | Hot pages     |     | Cold pages      |
      | (recently     | --> | (eviction       |
      |  accessed)    |     |  candidates)    | --> EVICT
      +---------------+     +-----------------+

3. swappiness (/proc/sys/vm/swappiness)

   Controls the kernel's tendency to swap:
   - 0:   Avoid swapping, prefer reclaiming page cache
   - 60:  Default balance
   - 100: Aggressively swap anonymous pages

   Lower swappiness = prefer keeping process memory, evict file cache.
   Higher swappiness = more willing to swap process pages.

4. OOM (Out of Memory) Killer

   When: All RAM exhausted + all swap full + no reclaimable cache.
   The kernel must kill a process to free memory.

   OOM Score Calculation (/proc/[pid]/oom_score):
   - Base score proportional to process memory usage (RSS)
   - Higher score = more likely to be killed
   - Adjusted by oom_score_adj (-1000 to +1000)
     - -1000: never kill (OOM-immune)
     - 0:     default
     - +1000: always kill first

   Selection: kernel picks process with highest effective OOM score.
   Sends SIGKILL (not catchable). Process is terminated immediately.

   /proc/[pid]/oom_score:     current score (read-only)
   /proc/[pid]/oom_score_adj: adjustment (-1000 to 1000, writable by root)

5. Memory Cgroups (cgroups v1 and v2)

   Limit memory per group of processes:
   - memory.max (v2) / memory.limit_in_bytes (v1): hard limit
   - memory.high (v2): throttle threshold (slow down, don't kill)
   - When a cgroup exceeds its limit, OOM killer targets within that
     cgroup only (not system-wide)

6. PSI (Pressure Stall Information) - /proc/pressure/memory

   Quantifies memory pressure:
   - some: % of time at least one task stalled on memory
   - full: % of time ALL tasks stalled on memory
   Format: some avg10=0.00 avg60=0.00 avg300=0.00 total=0

   PSI lets you detect memory pressure BEFORE OOM kills occur.


HFT RELEVANCE
--------------
- SWAP = CATASTROPHIC for HFT. Any swap activity adds milliseconds
  of latency to memory access (vs nanoseconds for RAM).
- Always disable swap on trading servers:
    swapoff -a              (disable all swap)
    vm.swappiness=0         (sysctl setting)
- mlock() / mlockall(): lock critical memory pages in RAM, preventing
  the kernel from ever swapping them out.
- MCL_CURRENT | MCL_FUTURE: lock all current and future allocations.
- Monitor /proc/pressure/memory for early warning of memory issues.
- Use memory cgroups to prevent non-critical processes from consuming
  RAM needed by the trading engine.
- Pre-allocate all memory at startup; avoid dynamic allocation during
  trading hours.


INTERVIEW Q&A
-------------

Q: "Why do HFT systems disable swap?"
A: Swap moves pages from RAM (access time ~100ns) to disk (access time
   ~10ms for SSD, ~10ms for NVMe best case). That is a 100,000x latency
   increase. A single page fault to swap during order processing could
   add milliseconds of latency, causing missed fills and adverse
   selection. HFT systems disable swap entirely (swapoff -a), set
   vm.swappiness=0, and use mlock/mlockall to guarantee all critical
   memory stays resident in RAM. They also pre-allocate memory at
   startup and avoid dynamic allocation during trading.

Q: "Explain the OOM killer - how does it choose which process to kill?"
A: When the system is completely out of memory (RAM + swap exhausted),
   the OOM killer activates. It scores each process based on its
   resident set size (RSS) - processes using more memory get higher
   scores. The score is adjusted by oom_score_adj (-1000 to +1000).
   Critical processes (like init, or a trading engine) can be set to
   -1000 to be OOM-immune. The process with the highest effective
   score gets SIGKILL. Within a memory cgroup, the OOM killer only
   considers processes in that cgroup.

Q: "What page replacement algorithm does Linux use?"
A: Linux uses a modified LRU with two lists: active and inactive. New
   pages go to the inactive list. If accessed again (second reference),
   they are promoted to the active list. When memory is needed, pages
   are evicted from the tail of the inactive list. If the active list
   grows too large, pages at its tail are demoted to the inactive list.
   This approximates true LRU without the overhead of updating a
   timestamp on every memory access. The reference bit (accessed bit
   in the PTE) is used by the kernel's page reclaim scanner (kswapd)
   to detect recently-accessed pages.
"""

import os
import sys
import time
import ctypes
import struct
import subprocess
import multiprocessing
import collections


def demo_swap_monitoring():
    """Demo 1: Monitor swap usage from /proc/swaps, /proc/meminfo or sysctl."""
    print("=" * 70)
    print("DEMO 1: Swap and Memory Usage Monitoring")
    print("=" * 70)

    is_linux = sys.platform.startswith("linux")
    is_macos = sys.platform == "darwin"

    if is_linux:
        # /proc/meminfo
        print("  Memory info from /proc/meminfo:")
        meminfo = {}
        with open("/proc/meminfo") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    key = parts[0].rstrip(":")
                    value = int(parts[1])  # in kB
                    meminfo[key] = value

        mem_keys = ["MemTotal", "MemFree", "MemAvailable", "Buffers",
                    "Cached", "SwapTotal", "SwapFree", "Active", "Inactive",
                    "Dirty", "Mlocked"]
        for key in mem_keys:
            if key in meminfo:
                val_mb = meminfo[key] / 1024
                print(f"    {key:20s}: {val_mb:>10.1f} MB")

        # Swap analysis
        swap_total = meminfo.get("SwapTotal", 0)
        swap_free = meminfo.get("SwapFree", 0)
        swap_used = swap_total - swap_free

        print(f"\n  Swap analysis:")
        print(f"    Total: {swap_total/1024:.1f} MB")
        print(f"    Used:  {swap_used/1024:.1f} MB")
        print(f"    Free:  {swap_free/1024:.1f} MB")
        if swap_total > 0:
            print(f"    Usage: {swap_used/swap_total*100:.1f}%")
        else:
            print(f"    Swap is DISABLED (good for HFT!)")

        # /proc/swaps
        swaps_path = "/proc/swaps"
        if os.path.exists(swaps_path):
            print(f"\n  Swap devices from /proc/swaps:")
            with open(swaps_path) as f:
                for line in f:
                    print(f"    {line.rstrip()}")

        # Swappiness
        swappiness_path = "/proc/sys/vm/swappiness"
        if os.path.exists(swappiness_path):
            with open(swappiness_path) as f:
                swappiness = int(f.read().strip())
            print(f"\n  vm.swappiness = {swappiness}")
            if swappiness == 0:
                print(f"    (Minimal swapping - good for HFT)")
            elif swappiness <= 10:
                print(f"    (Low swapping tendency)")
            elif swappiness == 60:
                print(f"    (Default - moderate swapping)")
            else:
                print(f"    (High swapping tendency)")

        # PSI (Pressure Stall Information)
        psi_path = "/proc/pressure/memory"
        if os.path.exists(psi_path):
            print(f"\n  Memory pressure (PSI):")
            with open(psi_path) as f:
                for line in f:
                    print(f"    {line.rstrip()}")

    elif is_macos:
        print("  macOS memory statistics:")

        try:
            # vm_stat
            result = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print(f"\n  vm_stat output:")
                page_size = 16384  # Default on Apple Silicon
                try:
                    ps_result = subprocess.run(["sysctl", "-n", "hw.pagesize"],
                                               capture_output=True, text=True, timeout=5)
                    if ps_result.returncode == 0:
                        page_size = int(ps_result.stdout.strip())
                except (ValueError, subprocess.TimeoutExpired):
                    pass

                for line in result.stdout.strip().split("\n"):
                    print(f"    {line}")
                    # Parse page counts
                    if "free" in line.lower() and ":" in line:
                        try:
                            count = int(line.split(":")[1].strip().rstrip("."))
                            print(f"      = {count * page_size / (1024**3):.2f} GB")
                        except ValueError:
                            pass
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        # Swap usage via sysctl
        try:
            result = subprocess.run(["sysctl", "vm.swapusage"],
                                    capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print(f"\n  {result.stdout.strip()}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        # Memory pressure
        try:
            result = subprocess.run(["memory_pressure"], capture_output=True,
                                    text=True, timeout=5)
            if result.returncode == 0:
                print(f"\n  Memory pressure:")
                for line in result.stdout.strip().split("\n")[:5]:
                    print(f"    {line}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
    else:
        print(f"  Platform {sys.platform} - limited memory info available")
        import resource
        usage = resource.getrusage(resource.RUSAGE_SELF)
        print(f"    Max RSS: {usage.ru_maxrss} KB")

    print()


def demo_page_replacement_algorithms():
    """Demo 2: Simulate page replacement algorithms: LRU, FIFO, Clock, Optimal."""
    print("=" * 70)
    print("DEMO 2: Page Replacement Algorithm Simulation")
    print("=" * 70)

    # Page reference string (simulating memory accesses)
    reference_string = [7, 0, 1, 2, 0, 3, 0, 4, 2, 3, 0, 3, 2, 1, 2, 0, 1, 7, 0, 1]
    num_frames = 3

    print(f"  Reference string: {reference_string}")
    print(f"  Number of frames: {num_frames}")

    def simulate_fifo(refs, frames):
        """FIFO page replacement."""
        memory = collections.deque(maxlen=frames)
        faults = 0
        history = []

        for page in refs:
            if page not in memory:
                faults += 1
                if len(memory) == frames:
                    evicted = memory.popleft()
                    history.append((page, "FAULT", f"evict {evicted}", list(memory) + [page]))
                else:
                    history.append((page, "FAULT", "load", list(memory) + [page]))
                memory.append(page)
            else:
                history.append((page, "HIT", "", list(memory)))

        return faults, history

    def simulate_lru(refs, frames):
        """LRU page replacement."""
        memory = collections.OrderedDict()
        faults = 0
        history = []

        for page in refs:
            if page in memory:
                # Move to end (most recently used)
                memory.move_to_end(page)
                history.append((page, "HIT", "", list(memory.keys())))
            else:
                faults += 1
                if len(memory) >= frames:
                    evicted = next(iter(memory))  # Least recently used
                    del memory[evicted]
                    history.append((page, "FAULT", f"evict {evicted}",
                                    list(memory.keys()) + [page]))
                else:
                    history.append((page, "FAULT", "load",
                                    list(memory.keys()) + [page]))
                memory[page] = True

        return faults, history

    def simulate_clock(refs, frames):
        """Clock (second-chance) algorithm."""
        memory = [None] * frames
        ref_bits = [0] * frames
        hand = 0
        count = 0
        faults = 0
        history = []

        for page in refs:
            # Check if page is already in memory
            found = False
            for i in range(frames):
                if memory[i] == page:
                    ref_bits[i] = 1  # Set reference bit
                    found = True
                    break

            if found:
                history.append((page, "HIT", "", [m for m in memory if m is not None]))
            else:
                faults += 1
                # Find a page to evict using clock algorithm
                while True:
                    if memory[hand] is None:
                        # Empty slot
                        break
                    if ref_bits[hand] == 0:
                        # Evict this page
                        break
                    # Second chance: clear reference bit
                    ref_bits[hand] = 0
                    hand = (hand + 1) % frames

                evicted = memory[hand]
                note = f"evict {evicted}" if evicted is not None else "load"
                memory[hand] = page
                ref_bits[hand] = 1
                hand = (hand + 1) % frames

                history.append((page, "FAULT", note,
                                [m for m in memory if m is not None]))

        return faults, history

    def simulate_optimal(refs, frames):
        """Optimal (Belady's) algorithm - uses future knowledge."""
        memory = []
        faults = 0
        history = []

        for idx, page in enumerate(refs):
            if page in memory:
                history.append((page, "HIT", "", list(memory)))
            else:
                faults += 1
                if len(memory) >= frames:
                    # Find page used farthest in the future
                    farthest = -1
                    evict_page = memory[0]
                    for m in memory:
                        try:
                            next_use = refs[idx + 1:].index(m)
                        except ValueError:
                            next_use = float('inf')
                        if next_use > farthest:
                            farthest = next_use
                            evict_page = m
                    memory.remove(evict_page)
                    history.append((page, "FAULT", f"evict {evict_page}",
                                    list(memory) + [page]))
                else:
                    history.append((page, "FAULT", "load",
                                    list(memory) + [page]))
                memory.append(page)

        return faults, history

    algorithms = [
        ("FIFO", simulate_fifo),
        ("LRU", simulate_lru),
        ("Clock", simulate_clock),
        ("Optimal", simulate_optimal),
    ]

    results = []
    for name, algo in algorithms:
        faults, history = algo(reference_string, num_frames)
        results.append((name, faults, history))

    for name, faults, history in results:
        hit_rate = (len(reference_string) - faults) / len(reference_string) * 100
        print(f"\n  --- {name} Algorithm ---")
        print(f"  Page faults: {faults}/{len(reference_string)}  "
              f"Hit rate: {hit_rate:.1f}%\n")

        # Show first 10 steps
        print(f"  {'Step':>4s}  {'Page':>4s}  {'Result':>6s}  {'Action':>12s}  {'Frames'}")
        for i, (page, result, action, frames) in enumerate(history[:12]):
            frames_str = str(frames)
            marker = "*" if result == "FAULT" else " "
            print(f"  {i+1:>4d}  {page:>4d}  {result:>6s}  {action:>12s}  {frames_str} {marker}")
        if len(history) > 12:
            print(f"  ... ({len(history) - 12} more steps)")

    # Summary comparison
    print(f"\n  {'Algorithm':>10s}  {'Faults':>7s}  {'Hit Rate':>10s}  {'vs Optimal':>12s}")
    print(f"  {'-'*10}  {'-'*7}  {'-'*10}  {'-'*12}")
    optimal_faults = results[-1][1]
    for name, faults, _ in results:
        hit_rate = (len(reference_string) - faults) / len(reference_string) * 100
        overhead = ((faults - optimal_faults) / optimal_faults * 100
                    if optimal_faults > 0 else 0)
        print(f"  {name:>10s}  {faults:>7d}  {hit_rate:>9.1f}%  {overhead:>+11.1f}%")

    print(f"""
  Notes:
  - Optimal is a theoretical lower bound (requires future knowledge)
  - LRU is the best practical algorithm; Linux approximates it
  - Clock approximates LRU with lower overhead (single reference bit)
  - FIFO is simple but suffers from Belady's anomaly
    """)


def demo_oom_scores():
    """Demo 3: Explore OOM scores for running processes."""
    print("=" * 70)
    print("DEMO 3: OOM (Out of Memory) Scores")
    print("=" * 70)

    is_linux = sys.platform.startswith("linux")

    if is_linux:
        print("  Process OOM scores (sorted by score, top 15):\n")
        print(f"  {'PID':>7s}  {'OOM Score':>10s}  {'Adj':>5s}  {'RSS (MB)':>10s}  {'Command'}")
        print(f"  {'-'*7}  {'-'*10}  {'-'*5}  {'-'*10}  {'-'*20}")

        processes = []
        for pid_str in os.listdir("/proc"):
            if not pid_str.isdigit():
                continue
            pid = int(pid_str)
            try:
                # OOM score
                with open(f"/proc/{pid}/oom_score") as f:
                    oom_score = int(f.read().strip())
                # OOM score adjustment
                with open(f"/proc/{pid}/oom_score_adj") as f:
                    oom_adj = int(f.read().strip())
                # RSS from statm (pages)
                with open(f"/proc/{pid}/statm") as f:
                    parts = f.read().split()
                    rss_pages = int(parts[1])
                    page_size = os.sysconf("SC_PAGE_SIZE")
                    rss_mb = rss_pages * page_size / (1024 * 1024)
                # Command
                with open(f"/proc/{pid}/comm") as f:
                    comm = f.read().strip()

                processes.append((oom_score, oom_adj, rss_mb, pid, comm))
            except (FileNotFoundError, PermissionError, IndexError, ValueError):
                continue

        # Sort by OOM score descending
        processes.sort(reverse=True)
        for oom_score, oom_adj, rss_mb, pid, comm in processes[:15]:
            adj_str = f"{oom_adj:+d}" if oom_adj != 0 else "0"
            print(f"  {pid:>7d}  {oom_score:>10d}  {adj_str:>5s}  {rss_mb:>10.1f}  {comm}")

        # Current process
        my_pid = os.getpid()
        try:
            with open(f"/proc/{my_pid}/oom_score") as f:
                my_score = f.read().strip()
            with open(f"/proc/{my_pid}/oom_score_adj") as f:
                my_adj = f.read().strip()
            print(f"\n  This process (PID {my_pid}):")
            print(f"    OOM score:     {my_score}")
            print(f"    OOM score_adj: {my_adj}")
        except (FileNotFoundError, PermissionError):
            pass

        print(f"""
  OOM Score semantics:
    - Range: 0 to ~1000 (proportional to memory usage)
    - oom_score_adj: -1000 (immune) to +1000 (kill first)
    - Effective score = base score + adjustment
    - Process with highest score gets SIGKILL

  HFT deployment:
    echo -1000 > /proc/<trading_pid>/oom_score_adj  # Never kill trading engine
    echo  500  > /proc/<logging_pid>/oom_score_adj   # Kill logging first
        """)

    else:
        print(f"  OOM scores are Linux-specific (/proc/[pid]/oom_score)")
        print(f"  Current platform: {sys.platform}\n")

        # Show current process memory usage
        import resource
        usage = resource.getrusage(resource.RUSAGE_SELF)
        print(f"  Current process resource usage:")
        print(f"    Max RSS: {usage.ru_maxrss} {'bytes' if sys.platform == 'darwin' else 'KB'}")
        if sys.platform == "darwin":
            print(f"    Max RSS: {usage.ru_maxrss / (1024*1024):.1f} MB")

        print(f"""
  macOS memory management:
    - macOS uses "memory pressure" instead of OOM killer
    - Compressed memory: pages compressed in RAM before swapping
    - Jetsam: macOS/iOS process priority system (similar to OOM killer)
    - Higher priority processes survive; lower priority killed first

  On Linux, OOM killer selection:
    1. Calculate base score from RSS / total RAM * 1000
    2. Add oom_score_adj (-1000 to +1000)
    3. Score of 0 means immune (e.g., init, oom_score_adj=-1000)
    4. Highest score gets SIGKILL (uncatchable)
    5. Within a cgroup, only cgroup members are candidates
        """)


def demo_memory_pressure():
    """Demo 4: Memory pressure monitoring."""
    print("=" * 70)
    print("DEMO 4: Memory Pressure Monitoring")
    print("=" * 70)

    is_linux = sys.platform.startswith("linux")

    if is_linux:
        psi_path = "/proc/pressure/memory"
        if os.path.exists(psi_path):
            print("  PSI (Pressure Stall Information) for memory:\n")
            with open(psi_path) as f:
                for line in f:
                    print(f"    {line.rstrip()}")

            print(f"""
  PSI format:
    some avg10=X.XX avg60=X.XX avg300=X.XX total=NNNN
    full avg10=X.XX avg60=X.XX avg300=X.XX total=NNNN

  'some': % time at least one task stalled on memory
  'full': % time ALL tasks stalled on memory
  avg10/60/300: 10s, 60s, 5min moving averages
  total: total stall time in microseconds

  Healthy system: all values near 0.00
  Warning: avg10 > 10 (some tasks stalling)
  Critical: full avg10 > 25 (all tasks stalling)
            """)
        else:
            print("  /proc/pressure/memory not available (requires kernel 4.20+)")

    # Simulate memory pressure detection
    print("  Simulating memory pressure detection:\n")

    def allocate_and_measure(target_mb):
        """Allocate memory and measure the time it takes."""
        start = time.perf_counter()
        blocks = []
        try:
            allocated = 0
            while allocated < target_mb:
                # Allocate 1MB blocks
                block = bytearray(1024 * 1024)
                # Touch every page to ensure physical allocation
                for i in range(0, len(block), 4096):
                    block[i] = 0xFF
                blocks.append(block)
                allocated += 1
        except MemoryError:
            pass
        elapsed = time.perf_counter() - start
        actual_mb = len(blocks)
        del blocks
        return actual_mb, elapsed

    # Measure allocation time for increasing sizes
    sizes = [10, 50, 100, 200]
    print(f"  {'Target MB':>10s}  {'Allocated':>10s}  {'Time (ms)':>12s}  {'Rate (MB/s)':>12s}")
    print(f"  {'-'*10}  {'-'*10}  {'-'*12}  {'-'*12}")

    for target in sizes:
        actual, elapsed = allocate_and_measure(target)
        rate = actual / elapsed if elapsed > 0 else 0
        print(f"  {target:>10d}  {actual:>10d}  {elapsed*1000:>12.1f}  {rate:>12.1f}")

    print(f"""
  Observations:
    - Allocation rate should be consistent when memory is available
    - If rate drops significantly, system is under memory pressure
    - On a memory-constrained system, you may see:
      a) Allocation slows (kernel reclaiming cache pages)
      b) Swap activity starts (iostat shows swap writes)
      c) Eventually MemoryError or OOM kill

  HFT monitoring:
    - Alert on any swap activity: watch /proc/vmstat (pgpgin/pgpgout)
    - Alert on PSI some > 0: any memory stalling is a problem
    - Log RSS of all processes every second
    - Set memory cgroup limits for non-trading processes
    """)


def demo_mlock_prevent_swap():
    """Demo 5: mlock to prevent swapping of critical memory."""
    print("=" * 70)
    print("DEMO 5: mlock() - Preventing Swap for Critical Memory")
    print("=" * 70)

    is_linux = sys.platform.startswith("linux")
    is_macos = sys.platform == "darwin"

    # Check mlock limits
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_MEMLOCK)
        if soft == resource.RLIM_INFINITY:
            soft_str = "unlimited"
        else:
            soft_str = f"{soft // 1024} KB"
        if hard == resource.RLIM_INFINITY:
            hard_str = "unlimited"
        else:
            hard_str = f"{hard // 1024} KB"
        print(f"  mlock limits:")
        print(f"    Soft limit: {soft_str}")
        print(f"    Hard limit: {hard_str}")
    except (ImportError, ValueError):
        print("  Could not query mlock limits")

    if not (is_linux or is_macos):
        print(f"  mlock demo not available on {sys.platform}")
        return

    libc = ctypes.CDLL(None)
    page_size = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096

    # Allocate some "critical" memory
    critical_size = 4 * page_size  # 4 pages
    critical_data = bytearray(critical_size)

    # Fill with "important" data
    for i in range(0, len(critical_data), 8):
        struct.pack_into("d", critical_data, i, 3.14159 * (i // 8))

    print(f"\n  Allocated {critical_size} bytes of 'critical' trading data")

    # Try to mlock using ctypes
    # Get the buffer address
    buf_type = ctypes.c_char * critical_size
    buf = buf_type.from_buffer(critical_data)
    addr = ctypes.addressof(buf)

    # Align to page boundary
    aligned_addr = addr & ~(page_size - 1)
    lock_size = critical_size + (addr - aligned_addr)

    libc.mlock.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    libc.mlock.restype = ctypes.c_int
    libc.munlock.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    libc.munlock.restype = ctypes.c_int

    ret = libc.mlock(aligned_addr, lock_size)
    if ret == 0:
        print(f"  mlock() SUCCESS - {lock_size} bytes locked in RAM")
        print(f"    Address range: 0x{aligned_addr:x} - 0x{aligned_addr + lock_size:x}")
        print(f"    These pages will NEVER be swapped out")

        # Show locked pages in /proc/self/status
        if is_linux:
            try:
                with open("/proc/self/status") as f:
                    for line in f:
                        if "VmLck" in line:
                            print(f"    {line.strip()}")
            except (FileNotFoundError, PermissionError):
                pass

        # Unlock
        libc.munlock(aligned_addr, lock_size)
        print(f"  munlock() - pages can now be swapped again")
    else:
        err = ctypes.get_errno()
        print(f"  mlock() FAILED (return {ret})")
        print(f"    Likely cause: RLIMIT_MEMLOCK too low")
        print(f"    Fix: ulimit -l unlimited  (as root)")
        print(f"    Or:  setcap cap_ipc_lock=ep <binary>")

    # Demonstrate mlockall concept
    print(f"""
  mlock() vs mlockall():

    mlock(addr, len):    Lock specific pages
    mlockall(flags):     Lock ALL pages of the process

    mlockall flags:
      MCL_CURRENT:   Lock all currently mapped pages
      MCL_FUTURE:    Lock all pages mapped in the future
      MCL_ONFAULT:   Lock pages when they are faulted in (Linux 4.4+)

    MCL_CURRENT | MCL_FUTURE = lock everything, now and forever
    This is what HFT systems use.

  HFT mlock checklist:
    1. At startup: mlockall(MCL_CURRENT | MCL_FUTURE)
    2. Pre-allocate ALL memory (order books, buffers, etc.)
    3. Touch every page (force allocation, avoid lazy faults)
    4. Verify with /proc/self/status VmLck == VmRSS
    5. Set RLIMIT_MEMLOCK to unlimited (/etc/security/limits.conf)
    6. Monitor VmLck to ensure it matches expectations
    """)

    # Show Python's memory usage
    import resource
    usage = resource.getrusage(resource.RUSAGE_SELF)
    if is_macos:
        rss_mb = usage.ru_maxrss / (1024 * 1024)
    else:
        rss_mb = usage.ru_maxrss / 1024
    print(f"  Current process max RSS: {rss_mb:.1f} MB")

    if is_linux:
        try:
            with open("/proc/self/status") as f:
                for line in f:
                    if any(k in line for k in ["VmRSS", "VmLck", "VmSize", "VmPeak"]):
                        print(f"    {line.strip()}")
        except (FileNotFoundError, PermissionError):
            pass

    print()


# ─────────────────────────────────────────────────────────────
# KEY TAKEAWAYS
# ─────────────────────────────────────────────────────────────
KEY_TAKEAWAYS = """
KEY TAKEAWAYS - Swapping and OOM
==================================

1. Swap extends RAM to disk but at 100,000x latency cost (100ns vs 10ms).
   HFT systems ALWAYS disable swap (swapoff -a, vm.swappiness=0).

2. Linux uses a two-list LRU approximation: active list (hot pages) and
   inactive list (eviction candidates). Pages are promoted on re-access
   and demoted when the active list grows too large.

3. The Clock algorithm approximates LRU with a circular buffer and
   reference bits. Lower overhead than true LRU, used in many OSes.

4. OOM killer activates when RAM + swap are exhausted. It scores
   processes by RSS and oom_score_adj, then sends SIGKILL to the
   highest scorer. Set trading engines to oom_score_adj=-1000.

5. mlock()/mlockall() pins pages in RAM, preventing swap-out.
   HFT systems call mlockall(MCL_CURRENT | MCL_FUTURE) at startup.

6. PSI (/proc/pressure/memory) provides early warning of memory
   pressure before OOM conditions develop. Monitor avg10 values.

7. Memory cgroups isolate memory usage per service, preventing
   non-critical processes from starving the trading engine.

8. Pre-allocate all memory at startup, touch every page, and avoid
   dynamic allocation during trading hours. This eliminates page
   faults and allocation latency from the hot path.
"""

if __name__ == "__main__":
    print(__doc__)
    demo_swap_monitoring()
    demo_page_replacement_algorithms()
    demo_oom_scores()
    demo_memory_pressure()
    demo_mlock_prevent_swap()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Mel Gorman, "Understanding the Linux VM Manager", Ch. 11 (Swap
#   Management) -- how pages are scanned, swapped out, and swapped in.
#   https://www.kernel.org/doc/gorman/html/understand/understand014.html
# - Mel Gorman, "Understanding the Linux VM Manager", Ch. 13 (Out Of
#   Memory Management) -- OOM victim selection and badness scoring.
#   https://www.kernel.org/doc/gorman/html/understand/understand016.html
# - Kernel docs, "Documentation for /proc/sys/vm" -- swappiness,
#   overcommit_memory, and oom_* tuning knobs.
#   https://docs.kernel.org/admin-guide/sysctl/vm.html
# =============================================================================
