"""
Exercise Day 26: Swapping & OOM (Out-Of-Memory)
=================================================

Swapping extends physical memory by moving infrequently used pages to disk.
The OOM killer is the kernel's last resort when memory is truly exhausted.

For HFT systems, swapping is the enemy: a single page fault to disk can
add milliseconds of latency to a microsecond-critical path. HFT firms use
mlock(), huge pages, and careful memory budgeting to avoid swapping entirely.

Topics covered:
- Page replacement algorithms (LRU, FIFO, Clock, Optimal)
- Swap configuration and monitoring
- OOM killer scoring and tuning
- mlock() and memory pinning
- Working set estimation
"""

import os
import sys
import time
import random
import platform
import subprocess
from collections import OrderedDict, deque, defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS (answers at bottom)
# ============================================================

# Q1: On Linux, what does vm.swappiness=0 mean?
# a) Swapping is completely disabled
# b) The kernel will avoid swapping as much as possible, only swapping
#    under extreme memory pressure
# c) All memory is immediately swapped to disk
# d) Only anonymous pages are swapped

# Q2: How does the Linux OOM killer select which process to kill?
# a) It kills the oldest process
# b) It kills the process with the highest PID
# c) It assigns an oom_score based on memory usage, age, and oom_score_adj,
#    then kills the highest-scoring process
# d) It kills all processes equally

# Q3: What is the difference between a swap partition and a swap file?
# a) Swap partitions are faster because they bypass the filesystem layer
# b) Swap files are faster because they use filesystem caching
# c) There is no performance difference in modern kernels
# d) Swap partitions support encryption but swap files do not

# Q4: What does setting oom_score_adj=-1000 do for a process?
# a) Increases the process's OOM score by 1000 points
# b) Makes the process completely immune to the OOM killer
# c) Kills the process immediately
# d) Limits the process to 1000 MB of memory

# Q5: What does mlock() do and why do HFT systems use it?
# a) Locks a mutex for thread synchronization
# b) Locks memory pages in RAM preventing them from being swapped out,
#    ensuring deterministic access latency
# c) Locks a file to prevent other processes from reading it
# d) Locks the memory allocator to prevent fragmentation

# ============================================================
# CODING EXERCISES
# ============================================================

# Exercise 1: Page Replacement Algorithms
# Implement LRU, FIFO, and Clock page replacement algorithms.
# Given a reference string and frame count, compute page fault rates
# for each algorithm and compare them.
def exercise_1():
    """Implement LRU, FIFO, and Clock page replacement algorithms."""
    pass


# Exercise 2: Optimal (Belady's) Page Replacement
# Implement the Optimal page replacement algorithm that replaces the
# page that will not be used for the longest time. Compare with LRU.
def exercise_2():
    """Implement Optimal page replacement and compare with LRU."""
    pass


# Exercise 3: OOM Score Calculator
# Build an OOM score calculator that mimics Linux's oom_badness().
# Given process RSS, total memory, oom_score_adj, compute the score.
def exercise_3():
    """Calculate OOM scores for processes."""
    pass


# Exercise 4: Swap Monitor
# Write a swap monitor that reads /proc/swaps and /proc/meminfo (Linux)
# or sysctl/vm_stat (macOS) to display swap usage and memory pressure.
def exercise_4():
    """Monitor swap usage and memory statistics."""
    pass


# Exercise 5: Working Set Size Estimator
# Implement the working set model: track page accesses over a sliding
# window and estimate the working set size at each time step.
def exercise_5():
    """Estimate working set size using page access tracking."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Quiz Answers:
# Q1: b) The kernel will avoid swapping as much as possible, only swapping
#     under extreme memory pressure. swappiness=0 does NOT fully disable
#     swap; the kernel can still swap under severe pressure. To truly
#     disable, use `swapoff -a`.
#
# Q2: c) The OOM killer assigns an oom_score based on memory usage, age,
#     and oom_score_adj, then kills the highest-scoring process. The score
#     is primarily based on RSS as a proportion of total memory, adjusted
#     by oom_score_adj (-1000 to +1000).
#
# Q3: a) Swap partitions are faster because they bypass the filesystem
#     layer. Direct block device access avoids filesystem overhead, though
#     modern kernels have narrowed this gap significantly. Swap files
#     offer easier resizing.
#
# Q4: b) Makes the process completely immune to the OOM killer. An
#     oom_score_adj of -1000 guarantees oom_score=0, which means the
#     OOM killer will never select this process. Used for critical
#     system processes.
#
# Q5: b) Locks memory pages in RAM preventing them from being swapped out.
#     HFT systems use mlock()/mlockall() to ensure all memory accesses
#     hit RAM, not disk. A single swap-in takes milliseconds, which is
#     catastrophic for microsecond-sensitive trading.


# Exercise 1 Solution:
def solution_1():
    """Implement LRU, FIFO, and Clock page replacement algorithms."""

    def fifo_replace(reference_string, num_frames):
        """FIFO: replace the page that has been in memory the longest."""
        frames = deque(maxlen=num_frames)
        frame_set = set()
        faults = 0
        history = []

        for page in reference_string:
            if page not in frame_set:
                faults += 1
                if len(frames) == num_frames:
                    evicted = frames.popleft()
                    frame_set.remove(evicted)
                frames.append(page)
                frame_set.add(page)
                history.append((page, "FAULT", list(frames)))
            else:
                history.append((page, "HIT", list(frames)))

        return faults, history

    def lru_replace(reference_string, num_frames):
        """LRU: replace the least recently used page."""
        frames = OrderedDict()
        faults = 0
        history = []

        for page in reference_string:
            if page in frames:
                frames.move_to_end(page)
                history.append((page, "HIT", list(frames.keys())))
            else:
                faults += 1
                if len(frames) >= num_frames:
                    evicted = next(iter(frames))
                    del frames[evicted]
                frames[page] = True
                history.append((page, "FAULT", list(frames.keys())))

        return faults, history

    def clock_replace(reference_string, num_frames):
        """Clock (Second Chance): circular buffer with reference bits."""
        frames = [None] * num_frames
        ref_bits = [0] * num_frames
        frame_set = {}  # page -> index
        hand = 0
        faults = 0
        history = []

        for page in reference_string:
            if page in frame_set:
                ref_bits[frame_set[page]] = 1
                history.append((page, "HIT",
                               [(frames[i], ref_bits[i]) for i in range(num_frames)
                                if frames[i] is not None]))
            else:
                faults += 1
                while True:
                    if frames[hand] is None:
                        # Empty slot
                        frames[hand] = page
                        ref_bits[hand] = 1
                        frame_set[page] = hand
                        hand = (hand + 1) % num_frames
                        break
                    elif ref_bits[hand] == 0:
                        # Evict this page
                        old = frames[hand]
                        del frame_set[old]
                        frames[hand] = page
                        ref_bits[hand] = 1
                        frame_set[page] = hand
                        hand = (hand + 1) % num_frames
                        break
                    else:
                        # Give second chance
                        ref_bits[hand] = 0
                        hand = (hand + 1) % num_frames

                history.append((page, "FAULT",
                               [(frames[i], ref_bits[i]) for i in range(num_frames)
                                if frames[i] is not None]))

        return faults, history

    # Test with a reference string
    reference_string = [7, 0, 1, 2, 0, 3, 0, 4, 2, 3, 0, 3, 2, 1, 2, 0, 1, 7, 0, 1]
    num_frames = 3

    print("Page Replacement Algorithm Comparison")
    print(f"Reference string: {reference_string}")
    print(f"Number of frames: {num_frames}")
    print(f"Total references: {len(reference_string)}")
    print()

    algorithms = [
        ("FIFO", fifo_replace),
        ("LRU", lru_replace),
        ("Clock", clock_replace),
    ]

    for name, func in algorithms:
        faults, history = func(reference_string, num_frames)
        fault_rate = faults / len(reference_string) * 100
        print(f"{name}:")
        print(f"  Page faults: {faults}/{len(reference_string)} "
              f"({fault_rate:.1f}% fault rate)")
        # Show first 10 steps
        for i, (page, status, state) in enumerate(history[:10]):
            print(f"    Step {i+1}: page={page} {status:5s} frames={state}")
        if len(history) > 10:
            print(f"    ... ({len(history) - 10} more steps)")
        print()


# Exercise 2 Solution:
def solution_2():
    """Implement Optimal page replacement and compare with LRU."""

    def optimal_replace(reference_string, num_frames):
        """Optimal (Belady's): replace the page not used for longest time."""
        frames = set()
        frame_list = []
        faults = 0
        history = []

        for i, page in enumerate(reference_string):
            if page in frames:
                history.append((page, "HIT", sorted(frames)))
            else:
                faults += 1
                if len(frames) >= num_frames:
                    # Find page with farthest next use
                    farthest = -1
                    victim = None
                    for f in frames:
                        try:
                            next_use = reference_string[i+1:].index(f)
                        except ValueError:
                            next_use = float("inf")
                        if next_use > farthest:
                            farthest = next_use
                            victim = f
                    frames.remove(victim)

                frames.add(page)
                history.append((page, "FAULT", sorted(frames)))

        return faults, history

    def lru_replace(reference_string, num_frames):
        """LRU for comparison."""
        frames = OrderedDict()
        faults = 0

        for page in reference_string:
            if page in frames:
                frames.move_to_end(page)
            else:
                faults += 1
                if len(frames) >= num_frames:
                    frames.popitem(last=False)
                frames[page] = True

        return faults

    # Generate different workloads
    workloads = {
        "Sequential": list(range(8)) * 3,
        "Locality": [1,2,3,1,2,3,1,2,4,5,4,5,4,5,6,7,6,7,6,7],
        "Random": [random.randint(0, 9) for _ in range(30)],
        "Worst-case LRU": [0,1,2,3,0,1,2,3,0,1,2,3] * 2,
        "Thrashing": list(range(5)) * 6,
    }

    num_frames = 3
    print("Optimal vs LRU Page Replacement")
    print(f"Frames: {num_frames}")
    print("=" * 65)
    print(f"{'Workload':<20s} {'OPT faults':>10s} {'LRU faults':>10s} "
          f"{'Difference':>10s} {'LRU/OPT':>10s}")
    print("-" * 65)

    for name, ref_str in workloads.items():
        opt_faults, opt_history = optimal_replace(ref_str, num_frames)
        lru_faults = lru_replace(ref_str, num_frames)
        diff = lru_faults - opt_faults
        ratio = lru_faults / opt_faults if opt_faults > 0 else float("inf")

        print(f"{name:<20s} {opt_faults:>10d} {lru_faults:>10d} "
              f"{diff:>+10d} {ratio:>10.2f}x")

    print()
    print("Notes:")
    print("  - Optimal is a theoretical lower bound (requires future knowledge)")
    print("  - LRU is typically within 10-20% of Optimal for real workloads")
    print("  - The gap widens for adversarial patterns")
    print("  - Belady's anomaly: FIFO can get MORE faults with MORE frames")

    # Demonstrate Belady's anomaly with FIFO
    print("\n--- Belady's Anomaly (FIFO) ---")
    belady_ref = [1,2,3,4,1,2,5,1,2,3,4,5]

    for nf in [3, 4]:
        frames = deque(maxlen=nf)
        frame_set = set()
        faults = 0
        for page in belady_ref:
            if page not in frame_set:
                faults += 1
                if len(frames) == nf:
                    evicted = frames.popleft()
                    frame_set.remove(evicted)
                frames.append(page)
                frame_set.add(page)
        print(f"  FIFO with {nf} frames: {faults} faults "
              f"{'<-- MORE faults with MORE frames!' if nf == 4 else ''}")


# Exercise 3 Solution:
def solution_3():
    """Calculate OOM scores for processes."""

    def calculate_oom_score(rss_kb, total_mem_kb, oom_score_adj=0):
        """
        Simplified version of Linux's oom_badness() calculation.

        The kernel computes:
          points = (process RSS / total memory) * 1000
          points += oom_score_adj

        oom_score_adj ranges from -1000 to +1000.
        A score of -1000 makes a process immune.
        A score of +1000 makes it the most likely to be killed.
        """
        if oom_score_adj == -1000:
            return 0  # Immune to OOM killer

        # Base score: proportion of total memory (0-1000 scale)
        points = int((rss_kb / total_mem_kb) * 1000)

        # Apply adjustment
        points += oom_score_adj

        # Clamp to valid range
        points = max(0, min(points, 1000))

        return points

    # Simulated system: 32 GB total RAM
    total_mem_kb = 32 * 1024 * 1024  # 32 GB in KB

    processes = [
        {"name": "trading_engine", "pid": 1001, "rss_mb": 8192,
         "oom_score_adj": -1000, "description": "Core trading (protected)"},
        {"name": "market_data", "pid": 1002, "rss_mb": 4096,
         "oom_score_adj": -500, "description": "Market data feed"},
        {"name": "risk_engine", "pid": 1003, "rss_mb": 2048,
         "oom_score_adj": -500, "description": "Risk management"},
        {"name": "strategy_backtest", "pid": 1004, "rss_mb": 12288,
         "oom_score_adj": 0, "description": "Backtest runner"},
        {"name": "log_collector", "pid": 1005, "rss_mb": 1024,
         "oom_score_adj": 300, "description": "Logging (expendable)"},
        {"name": "monitoring", "pid": 1006, "rss_mb": 512,
         "oom_score_adj": 500, "description": "Monitoring (first to go)"},
        {"name": "data_export", "pid": 1007, "rss_mb": 6144,
         "oom_score_adj": 100, "description": "Batch data export"},
        {"name": "ssh_daemon", "pid": 1008, "rss_mb": 64,
         "oom_score_adj": -200, "description": "SSH access"},
    ]

    print("OOM Score Calculator")
    print(f"Total system memory: {total_mem_kb // 1024 // 1024} GB")
    print("=" * 85)
    print(f"{'Process':<20s} {'PID':>5s} {'RSS':>8s} {'adj':>6s} "
          f"{'Score':>6s} {'Kill Order':>10s}")
    print("-" * 85)

    scored = []
    for proc in processes:
        rss_kb = proc["rss_mb"] * 1024
        score = calculate_oom_score(rss_kb, total_mem_kb, proc["oom_score_adj"])
        scored.append((score, proc))

    # Sort by score descending (highest score killed first)
    scored.sort(key=lambda x: x[0], reverse=True)

    for kill_order, (score, proc) in enumerate(scored, 1):
        rss_str = f"{proc['rss_mb']}MB"
        immune = " (IMMUNE)" if proc["oom_score_adj"] == -1000 else ""
        order_str = f"#{kill_order}" if score > 0 else "NEVER"
        print(f"{proc['name']:<20s} {proc['pid']:>5d} {rss_str:>8s} "
              f"{proc['oom_score_adj']:>+6d} {score:>6d} {order_str:>10s}"
              f"{immune}")

    print()
    print("HFT OOM Prevention Strategy:")
    print("  1. Set oom_score_adj=-1000 for critical trading processes")
    print("  2. Set oom_score_adj>0 for expendable processes (logging, monitoring)")
    print("  3. Use mlockall() to prevent critical memory from being swapped")
    print("  4. Reserve memory headroom (never use >80% of physical RAM)")
    print("  5. Monitor /proc/meminfo and alert before OOM pressure builds")


# Exercise 4 Solution:
def solution_4():
    """Monitor swap usage and memory statistics."""
    system = platform.system()

    print("Swap & Memory Monitor")
    print(f"Platform: {system}")
    print("=" * 60)

    if system == "Linux":
        # Read /proc/meminfo
        meminfo = {}
        try:
            with open("/proc/meminfo") as f:
                for line in f:
                    parts = line.split(":")
                    if len(parts) == 2:
                        key = parts[0].strip()
                        val = parts[1].strip().split()[0]
                        meminfo[key] = int(val)

            total_mb = meminfo.get("MemTotal", 0) // 1024
            free_mb = meminfo.get("MemFree", 0) // 1024
            available_mb = meminfo.get("MemAvailable", 0) // 1024
            buffers_mb = meminfo.get("Buffers", 0) // 1024
            cached_mb = meminfo.get("Cached", 0) // 1024
            swap_total_mb = meminfo.get("SwapTotal", 0) // 1024
            swap_free_mb = meminfo.get("SwapFree", 0) // 1024
            swap_used_mb = swap_total_mb - swap_free_mb

            print(f"\nMemory:")
            print(f"  Total:     {total_mb:>8d} MB")
            print(f"  Free:      {free_mb:>8d} MB")
            print(f"  Available: {available_mb:>8d} MB")
            print(f"  Buffers:   {buffers_mb:>8d} MB")
            print(f"  Cached:    {cached_mb:>8d} MB")
            print(f"\nSwap:")
            print(f"  Total:     {swap_total_mb:>8d} MB")
            print(f"  Used:      {swap_used_mb:>8d} MB")
            print(f"  Free:      {swap_free_mb:>8d} MB")

            if swap_total_mb > 0:
                usage_pct = swap_used_mb / swap_total_mb * 100
                print(f"  Usage:     {usage_pct:>7.1f}%")
                if usage_pct > 50:
                    print("  WARNING: High swap usage - system under memory pressure!")
            else:
                print("  (No swap configured)")
        except FileNotFoundError:
            print("  /proc/meminfo not found (not Linux)")

        # Read /proc/swaps
        try:
            with open("/proc/swaps") as f:
                print(f"\nSwap Devices:")
                for line in f:
                    print(f"  {line.rstrip()}")
        except FileNotFoundError:
            pass

    elif system == "Darwin":
        # macOS: use sysctl and vm_stat
        try:
            result = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True, text=True, timeout=5
            )
            total_bytes = int(result.stdout.strip())
            total_mb = total_bytes // (1024 * 1024)

            result = subprocess.run(
                ["vm_stat"],
                capture_output=True, text=True, timeout=5
            )
            vm_lines = result.stdout.strip().split("\n")

            # Parse vm_stat output
            vm_stats = {}
            page_size = 4096  # default
            for line in vm_lines:
                if "page size" in line:
                    parts = line.split()
                    for p in parts:
                        if p.isdigit():
                            page_size = int(p)
                elif ":" in line:
                    key, val = line.rsplit(":", 1)
                    val = val.strip().rstrip(".")
                    try:
                        vm_stats[key.strip()] = int(val)
                    except ValueError:
                        pass

            free_pages = vm_stats.get("Pages free", 0)
            active_pages = vm_stats.get("Pages active", 0)
            inactive_pages = vm_stats.get("Pages inactive", 0)
            wired_pages = vm_stats.get("Pages wired down", 0)
            compressed_pages = vm_stats.get("Pages stored in compressor", 0)
            swapins = vm_stats.get("Swapins", 0)
            swapouts = vm_stats.get("Swapouts", 0)
            pageins = vm_stats.get("Pageins", 0)
            pageouts = vm_stats.get("Pageouts", 0)

            free_mb = (free_pages * page_size) // (1024 * 1024)
            active_mb = (active_pages * page_size) // (1024 * 1024)
            inactive_mb = (inactive_pages * page_size) // (1024 * 1024)
            wired_mb = (wired_pages * page_size) // (1024 * 1024)
            compressed_mb = (compressed_pages * page_size) // (1024 * 1024)

            print(f"\nMemory (page size: {page_size} bytes):")
            print(f"  Total:      {total_mb:>8d} MB")
            print(f"  Free:       {free_mb:>8d} MB")
            print(f"  Active:     {active_mb:>8d} MB")
            print(f"  Inactive:   {inactive_mb:>8d} MB")
            print(f"  Wired:      {wired_mb:>8d} MB")
            print(f"  Compressed: {compressed_mb:>8d} MB")
            print(f"\nSwap activity:")
            print(f"  Swap ins:   {swapins:>8d} pages")
            print(f"  Swap outs:  {swapouts:>8d} pages")
            print(f"  Page ins:   {pageins:>8d}")
            print(f"  Page outs:  {pageouts:>8d}")

            # Check for swap files
            result = subprocess.run(
                ["sysctl", "-n", "vm.swapusage"],
                capture_output=True, text=True, timeout=5
            )
            if result.stdout.strip():
                print(f"\nSwap usage: {result.stdout.strip()}")

        except Exception as e:
            print(f"  Error reading macOS memory info: {e}")

    else:
        print(f"  Platform {system} not specifically supported")
        print(f"  Python reports {os.cpu_count()} CPUs")

    print("\n--- HFT Memory Checklist ---")
    print("  [ ] Swap disabled or minimized (swappiness=0)")
    print("  [ ] Critical processes use mlockall(MCL_CURRENT|MCL_FUTURE)")
    print("  [ ] Memory usage stays below 80% of physical RAM")
    print("  [ ] OOM score adjusted for critical processes")
    print("  [ ] Huge pages configured for large allocations")


# Exercise 5 Solution:
def solution_5():
    """Estimate working set size using page access tracking."""

    class WorkingSetEstimator:
        """Tracks page accesses and estimates working set size."""

        def __init__(self, window_size):
            self.window_size = window_size
            self.access_history = deque()  # recent page accesses
            self.wss_over_time = []  # working set size at each step

        def access_page(self, page_id, timestamp):
            """Record a page access and update working set estimate."""
            self.access_history.append((page_id, timestamp))

            # Remove accesses outside the window
            window_start = timestamp - self.window_size
            while self.access_history and self.access_history[0][1] < window_start:
                self.access_history.popleft()

            # Working set = unique pages in the window
            unique_pages = set(p for p, _ in self.access_history)
            wss = len(unique_pages)
            self.wss_over_time.append((timestamp, wss))
            return wss

        def get_working_set(self):
            """Return the current working set (set of pages in window)."""
            return set(p for p, _ in self.access_history)

    # Simulate different access patterns
    print("Working Set Size Estimation")
    print("=" * 60)

    # Pattern 1: Stable working set (loop over same pages)
    print("\n--- Pattern 1: Stable working set (loop over 5 pages) ---")
    est1 = WorkingSetEstimator(window_size=20)
    pages_stable = [0, 1, 2, 3, 4] * 10
    for t, page in enumerate(pages_stable):
        wss = est1.access_page(page, t)
    print(f"  Final WSS: {wss} pages (window={est1.window_size})")
    print(f"  WSS history (last 10): "
          f"{[ws for _, ws in est1.wss_over_time[-10:]]}")

    # Pattern 2: Growing working set (sequential scan)
    print("\n--- Pattern 2: Growing working set (sequential scan) ---")
    est2 = WorkingSetEstimator(window_size=10)
    for t in range(30):
        page = t  # New page every step
        wss = est2.access_page(page, t)
    print(f"  Final WSS: {wss} pages (window={est2.window_size})")
    print(f"  WSS over time: {[ws for _, ws in est2.wss_over_time]}")
    print("  Note: WSS caps at window_size for sequential scans")

    # Pattern 3: Phase-based access (common in HFT)
    print("\n--- Pattern 3: Phase-based access (HFT-like) ---")
    est3 = WorkingSetEstimator(window_size=15)
    # Phase 1: Market data processing (pages 0-4)
    phase1 = [random.choice([0,1,2,3,4]) for _ in range(20)]
    # Phase 2: Strategy computation (pages 10-19)
    phase2 = [random.choice(list(range(10,20))) for _ in range(20)]
    # Phase 3: Order execution (pages 5-7)
    phase3 = [random.choice([5,6,7]) for _ in range(20)]

    all_accesses = phase1 + phase2 + phase3
    wss_record = []
    for t, page in enumerate(all_accesses):
        wss = est3.access_page(page, t)
        wss_record.append(wss)

    print(f"  Phase 1 (market data, pages 0-4):  "
          f"avg WSS = {sum(wss_record[:20])/20:.1f}")
    print(f"  Phase 2 (strategy, pages 10-19):   "
          f"avg WSS = {sum(wss_record[20:40])/20:.1f}")
    print(f"  Phase 3 (order exec, pages 5-7):   "
          f"avg WSS = {sum(wss_record[40:])/20:.1f}")

    # Pattern 4: Analyze WSS vs frame allocation
    print("\n--- WSS vs Frame Allocation Analysis ---")
    window_sizes = [5, 10, 20, 50]
    access_pattern = []
    # Simulate realistic pattern: hot set + occasional cold pages
    hot_pages = list(range(8))    # 8 hot pages
    cold_pages = list(range(8, 50))  # 42 cold pages
    for _ in range(200):
        if random.random() < 0.85:
            access_pattern.append(random.choice(hot_pages))
        else:
            access_pattern.append(random.choice(cold_pages))

    print(f"  Access pattern: {len(access_pattern)} accesses, "
          f"85% hot (8 pages), 15% cold (42 pages)")
    print(f"  {'Window':>8s} {'Avg WSS':>8s} {'Max WSS':>8s} {'Min WSS':>8s} "
          f"{'Recommended Frames':>20s}")
    print(f"  {'-'*52}")

    for ws in window_sizes:
        est = WorkingSetEstimator(window_size=ws)
        for t, page in enumerate(access_pattern):
            est.access_page(page, t)
        wss_values = [ws_val for _, ws_val in est.wss_over_time]
        avg_wss = sum(wss_values) / len(wss_values)
        max_wss = max(wss_values)
        min_wss = min(wss_values)
        # Recommend enough frames for 95th percentile WSS
        sorted_wss = sorted(wss_values)
        p95_idx = int(len(sorted_wss) * 0.95)
        p95_wss = sorted_wss[p95_idx]
        print(f"  {ws:>8d} {avg_wss:>8.1f} {max_wss:>8d} {min_wss:>8d} "
              f"{p95_wss:>20d}")

    print()
    print("Key insight: allocate frames >= p95 WSS to minimize page faults.")
    print("For HFT: pre-fault ALL pages at startup, use mlock(), and ensure")
    print("physical frames >= max WSS across all trading phases.")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 26: Swapping & OOM")
    print("=" * 60)
    print("\n--- Solution 1: Page Replacement Algorithms ---")
    solution_1()
    print("\n--- Solution 2: Optimal vs LRU ---")
    solution_2()
    print("\n--- Solution 3: OOM Score Calculator ---")
    solution_3()
    print("\n--- Solution 4: Swap Monitor ---")
    solution_4()
    print("\n--- Solution 5: Working Set Estimator ---")
    solution_5()
