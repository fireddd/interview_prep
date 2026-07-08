"""
==============================================================================
DAY 14: CPU AFFINITY AND ISOLATION
==============================================================================
Operating Systems Learning Path - Phase 2: CPU Scheduling
Target: HFT Firm Interviews (HRT, Jane Street, Jump Trading, Citadel)

Topics Covered:
  - CPU affinity (soft vs hard)
  - sched_setaffinity / sched_getaffinity system calls
  - CPU masks and taskset command
  - cpusets and cgroups for CPU isolation
  - Kernel boot parameter isolcpus=
  - nohz_full and rcu_nocbs for jitter reduction
  - NUMA topology and affinity interaction
  - HFT core pinning patterns

==============================================================================
SECTION 1: CPU AFFINITY OVERVIEW
==============================================================================

CPU affinity determines which CPU cores a process or thread is eligible to
run on. The OS scheduler normally decides which core to use, but affinity
lets you restrict or guide that decision.

Two types of affinity:

  SOFT AFFINITY (default):
    - The scheduler PREFERS to keep a process on the same core it last ran
      on (to benefit from warm caches), but MAY migrate it to another core
      if that core is idle or for load balancing.
    - All modern OS implement soft affinity by default.
    - The Linux scheduler tracks the "last CPU" of each task and applies a
      migration cost heuristic before moving it.

  HARD AFFINITY (explicit):
    - The process CANNOT run on cores outside its affinity mask.
    - Set via sched_setaffinity() syscall, taskset command, or cgroup cpuset.
    - The scheduler will NEVER place the process on a non-affinity core,
      even if affinity cores are overloaded and others are idle.
    - This is what HFT firms use for deterministic core assignment.

  SOFT AFFINITY (default behavior):

    Core 0       Core 1       Core 2       Core 3
    +--------+   +--------+   +--------+   +--------+
    | Proc A |   |        |   |        |   |        |
    | (warm  |   | (idle) |   | (idle) |   | (idle) |
    | cache) |   |        |   |        |   |        |
    +--------+   +--------+   +--------+   +--------+
         |
         v  Scheduler may migrate A to Core 1 for load balancing
    +--------+   +--------+   +--------+   +--------+
    |        |   | Proc A |   |        |   |        |
    | (idle) |   | (cold  |   | (idle) |   | (idle) |
    |        |   | cache) |   |        |   |        |
    +--------+   +--------+   +--------+   +--------+

  HARD AFFINITY (mask = 0x01 = Core 0 only):

    Core 0       Core 1       Core 2       Core 3
    +--------+   +--------+   +--------+   +--------+
    | Proc A |   |        |   |        |   |        |
    | PINNED |   |  XXXXX |   |  XXXXX |   |  XXXXX |
    | here   |   | (never)|   | (never)|   | (never)|
    +--------+   +--------+   +--------+   +--------+
         ^
         +-- A can ONLY run here, regardless of load

Why CPU affinity matters:
  - Cache warmth: L1/L2 caches are per-core. Migration = cold cache = stall.
  - Determinism: pinned process has predictable, repeatable latency.
  - Isolation: prevents interference from other processes on the same core.
  - NUMA locality: keeps process near its memory (see Section 5).

INTERVIEW: Q: What is CPU affinity and why is it important for HFT?
           A: CPU affinity restricts which cores a process can run on. Soft
              affinity is the scheduler's preference to keep a process on
              its last core (for cache warmth); hard affinity is an explicit
              mask that the scheduler cannot violate. HFT uses hard affinity
              to pin latency-critical threads to dedicated, isolated cores.
              This eliminates cache migration penalties (10-100+ us per
              migration), ensures deterministic latency, and when combined
              with isolcpus prevents ANY other process from running on those
              cores. Without pinning, the OS may migrate a trading thread
              mid-computation, causing a cold-cache spike on the hot path.

==============================================================================
SECTION 2: SETTING AFFINITY
==============================================================================

System calls:
  - sched_setaffinity(pid, cpusetsize, mask): set which CPUs pid can run on
  - sched_getaffinity(pid, cpusetsize, mask): get current affinity mask
  - pid=0 means "current process"

Python (Linux only):
  - os.sched_setaffinity(pid, {cpu_set}): set affinity to a set of CPU IDs
  - os.sched_getaffinity(pid): returns set of CPUs the process can run on

Command line:
  - taskset -c 2,3 ./myprogram        # run myprogram on cores 2 and 3
  - taskset -p -c 2,3 <pid>           # change running process affinity
  - taskset -c 2 -p <pid>             # pin to single core

CPU mask encoding:

  The affinity mask is a bitmask where bit N = CPU N.

    Mask    Binary       CPUs allowed
    ----    --------     ------------
    0x01    00000001     CPU 0
    0x03    00000011     CPU 0, 1
    0x05    00000101     CPU 0, 2
    0x0F    00001111     CPU 0, 1, 2, 3
    0xFF    11111111     CPU 0-7

  Example: mask 0x05

    Bit:  7  6  5  4  3  2  1  0
          0  0  0  0  0  1  0  1
                         ^     ^
                         |     +-- CPU 0: YES
                         +-------- CPU 2: YES

          All other CPUs: NO

INTERVIEW: Q: How do you pin a process to a specific core in code?
           A: On Linux, use sched_setaffinity(). In Python:
              os.sched_setaffinity(0, {3})  # pin current process to core 3
              In C: CPU_ZERO(&mask); CPU_SET(3, &mask);
              sched_setaffinity(0, sizeof(mask), &mask);
              From the command line: taskset -c 3 ./program
              In an HFT system, you typically pin at thread creation time
              using pthread_setaffinity_np() so the thread never runs on
              the wrong core, even briefly.

==============================================================================
SECTION 3: CPUSETS AND CGROUPS
==============================================================================

Cgroups provide a more powerful CPU isolation mechanism than simple affinity:

  CPUSET CGROUP CONTROLLER:
    - Assigns a set of CPUs and memory nodes to a group of processes.
    - Can make CPU assignments EXCLUSIVE -- no other cgroup can use those CPUs.
    - Processes in the cgroup are automatically affinity-masked to those CPUs.

  Cgroup v1 setup (typical):
    mkdir /sys/fs/cgroup/cpuset/trading
    echo 2-3 > /sys/fs/cgroup/cpuset/trading/cpuset.cpus
    echo 0   > /sys/fs/cgroup/cpuset/trading/cpuset.mems
    echo 1   > /sys/fs/cgroup/cpuset/trading/cpuset.cpu_exclusive
    echo <pid> > /sys/fs/cgroup/cpuset/trading/tasks

  Cgroup v2 setup:
    echo "+cpuset" > /sys/fs/cgroup/cgroup.subtree_control
    mkdir /sys/fs/cgroup/trading
    echo "2-3" > /sys/fs/cgroup/trading/cpuset.cpus
    echo "root" > /sys/fs/cgroup/trading/cpuset.cpus.partition
    echo <pid> > /sys/fs/cgroup/trading/cgroup.procs

  cpu_exclusive flag:
    - When set, no OTHER cpuset cgroup can include these CPUs.
    - Guarantees that ONLY processes in this cgroup run on these cores.
    - Stronger than isolcpus for multi-tenant isolation.

==============================================================================
SECTION 4: CPU ISOLATION (isolcpus)
==============================================================================

The isolcpus kernel boot parameter removes specified CPUs from the general
scheduler domain. The OS will NOT schedule any process on these CPUs unless
explicitly assigned via sched_setaffinity() or cpuset.

  Kernel command line:
    isolcpus=2-5          # isolate cores 2, 3, 4, 5
    nohz_full=2-5         # disable timer ticks on isolated cores
    rcu_nocbs=2-5         # offload RCU callbacks from isolated cores

  What each parameter does:

  isolcpus=N-M:
    - Removes CPUs N through M from the scheduler's general scheduling
      domain. No normal process will be scheduled there.
    - Only processes explicitly pinned (via taskset, sched_setaffinity,
      or cpuset) will run on these CPUs.
    - System daemons, kernel threads, etc. are confined to non-isolated CPUs.

  nohz_full=N-M (adaptive-ticks / tickless):
    - Disables the periodic timer interrupt (tick) on these CPUs when only
      one runnable task is present.
    - The normal kernel tick (250 Hz or 1000 Hz) causes an interrupt every
      1-4 ms even when the CPU is busy -- this interrupts your hot path.
    - With nohz_full, the tick is suppressed, eliminating this source of
      jitter entirely.
    - Requirement: must also have isolcpus or the CPU must have exactly 1
      runnable task for the tick to be suppressed.

  rcu_nocbs=N-M (RCU callback offloading):
    - Read-Copy-Update (RCU) is a kernel synchronization mechanism that
      periodically executes callbacks on each CPU.
    - These callbacks can cause latency spikes of 10-50+ microseconds.
    - rcu_nocbs offloads these callbacks to dedicated kernel threads on
      non-isolated CPUs, preventing them from running on hot-path cores.

INTERVIEW: Q: What's the difference between taskset and isolcpus?
           A: taskset sets the CPU affinity of a specific process -- it tells
              the scheduler "this process can only run on these cores." But
              OTHER processes can still be scheduled on those same cores.
              isolcpus is a kernel boot parameter that removes cores from the
              scheduler entirely -- NO process runs there unless explicitly
              pinned. taskset is per-process; isolcpus is system-wide.
              In HFT, you use BOTH: isolcpus to clear the cores, then taskset
              (or sched_setaffinity) to pin your trading thread there. This
              guarantees the trading thread is the ONLY thing running on that
              core.

INTERVIEW: Q: What does nohz_full do and why is it used with isolcpus?
           A: nohz_full enables adaptive-ticks mode on specified CPUs,
              suppressing the periodic timer interrupt when only one task is
              running. The normal kernel tick (every 1-4ms) causes an
              interrupt that preempts your thread, pollutes caches, and adds
              1-5us of jitter per tick. With nohz_full on an isolated core
              running a single pinned thread, the tick is completely
              eliminated. Combined with rcu_nocbs (which offloads RCU
              callbacks), this creates a near-zero-interrupt environment
              where the trading thread runs uninterrupted for milliseconds
              or even seconds at a time.

==============================================================================
SECTION 5: NUMA AND AFFINITY
==============================================================================

NUMA (Non-Uniform Memory Access) means that memory access latency depends
on which CPU is accessing which memory region. Each CPU socket has "local"
memory that it can access fast, and "remote" memory on other sockets that
is slower.

  Typical NUMA topology (2-socket server):

    +---------------------------+     +---------------------------+
    |       NUMA Node 0         |     |       NUMA Node 1         |
    |                           |     |                           |
    |  Core 0  Core 1  Core 2  |     |  Core 4  Core 5  Core 6  |
    |  Core 3                   |     |  Core 7                   |
    |                           |     |                           |
    |  +---------------------+  |     |  +---------------------+  |
    |  |   Local Memory      |  |     |  |   Local Memory      |  |
    |  |   (DDR4 channels)   |  |     |  |   (DDR4 channels)   |  |
    |  +---------------------+  |     |  +---------------------+  |
    +-------------|-------------+     +-------------|-------------+
                  |                                 |
                  +----- QPI / UPI Interconnect ----+
                         (higher latency path)

  Access latencies (typical):
    - Local memory access:  ~80 ns
    - Remote memory access: ~130 ns (1.5-2x penalty)

  Why this matters for CPU affinity:
    - If you pin a process to Core 0 (NUMA node 0) but its memory is
      allocated on NUMA node 1, EVERY memory access crosses the interconnect.
    - This adds 50-100% latency to memory operations.
    - Correct approach: pin process AND memory to the same NUMA node.
    - Use numactl --cpunodebind=0 --membind=0 ./program

INTERVIEW: Q: What happens if you pin a process to a core on a different
              NUMA node than its memory?
           A: Every memory access must traverse the inter-socket interconnect
              (QPI/UPI), adding approximately 50-100% latency penalty. For
              example, local memory access might take 80ns while remote access
              takes 130ns. In HFT, this can turn a 1-2us operation into a
              2-3us operation. The fix is to use numactl --membind or
              set_mempolicy() to ensure memory allocation is local to the
              core's NUMA node. Always verify with numastat that your process
              is not generating remote NUMA accesses.

==============================================================================
SECTION 6: HFT PERSPECTIVE
==============================================================================

Core pinning is a day-1 optimization at every HFT firm. The standard setup:

  TYPICAL HFT SERVER CONFIGURATION:

    Kernel boot params:
      isolcpus=2-7 nohz_full=2-7 rcu_nocbs=2-7

    CPU Assignment:
      Core 0-1: OS, kernel threads, monitoring, logging (housekeeping)
      Core 2:   Market data handler (receives, parses, normalizes)
      Core 3:   Strategy engine (signal computation, alpha generation)
      Core 4:   Order manager / order sender (OMS, FIX/binary protocol)
      Core 5:   Risk engine (pre-trade risk checks)
      Core 6:   Spare / secondary strategy
      Core 7:   Spare / recovery

    Each trading thread:
      - Pinned to its dedicated core via sched_setaffinity()
      - Running with SCHED_FIFO real-time policy (priority 90+)
      - On an isolated core (isolcpus) with no tick (nohz_full)
      - Memory allocated on same NUMA node (numactl --membind)
      - IRQs steered away (echo <mask> > /proc/irq/N/smp_affinity)
      - Busy-polling for network data (no sleep, no block, no yield)

  THE "DEDICATED CORE" PATTERN:
    - One core, one thread, one job.
    - The thread NEVER sleeps, blocks, or yields.
    - No other process, kernel thread, or interrupt runs on that core.
    - The result: deterministic, sub-microsecond latency with near-zero
      jitter.

  Why you NEVER share a core between hot-path components:
    - Sharing = context switches = cache pollution = latency spikes.
    - Even 2 threads on one core means the scheduler must timeslice.
    - With SCHED_FIFO and a single thread per core, there is no scheduling
      decision to make: the thread runs until it blocks (which it never does
      because it busy-polls).

  Combined stack for minimum latency:
    isolcpus + SCHED_FIFO + nohz_full + rcu_nocbs + IRQ affinity
    = deterministic sub-microsecond latency with < 1us jitter at p99.99

==============================================================================
"""

import os
import sys
import time
import platform
import threading
import multiprocessing
import subprocess
import statistics
from collections import defaultdict

IS_LINUX = platform.system() == 'Linux'
IS_MACOS = platform.system() == 'Darwin'


# =============================================================================
def demo_1_get_set_affinity():
    """Get and set CPU affinity (Linux) or display CPU info (macOS)."""
    print("DEMO 1: GET AND SET CPU AFFINITY")
    print("-" * 40)

    cpu_count = os.cpu_count()
    mp_count = multiprocessing.cpu_count()
    print(f"\n  os.cpu_count():              {cpu_count}")
    print(f"  multiprocessing.cpu_count(): {mp_count}")
    print(f"  Platform: {platform.system()} {platform.machine()}")

    if IS_LINUX:
        # Get current affinity
        current_affinity = os.sched_getaffinity(0)
        print(f"\n  Current CPU affinity: {sorted(current_affinity)}")
        print(f"  Affinity mask: 0x{sum(1 << c for c in current_affinity):02X}")

        # Try to pin to CPU 0
        try:
            original = os.sched_getaffinity(0)
            os.sched_setaffinity(0, {0})
            after_pin = os.sched_getaffinity(0)
            print(f"\n  After pinning to CPU 0: {sorted(after_pin)}")

            # Pin to CPU 0 and 2
            os.sched_setaffinity(0, {0, 2})
            after_multi = os.sched_getaffinity(0)
            print(f"  After pinning to CPU 0,2: {sorted(after_multi)}")

            # Restore original affinity
            os.sched_setaffinity(0, original)
            restored = os.sched_getaffinity(0)
            print(f"  Restored affinity:        {sorted(restored)}")
        except PermissionError:
            print("\n  Permission denied setting affinity (may need root)")
        except OSError as e:
            print(f"\n  OS error setting affinity: {e}")

        # Show affinity mask calculation
        print("\n  CPU mask examples:")
        for cpus in [{0}, {0, 1}, {0, 2}, {0, 1, 2, 3}]:
            mask = sum(1 << c for c in cpus)
            width = min(cpu_count or 8, 8)
            binary = format(mask, f'0{width}b')
            print(f"    CPUs {str(sorted(cpus)):>12s} -> mask 0x{mask:02X} = {binary}")

    elif IS_MACOS:
        print("\n  macOS does not expose sched_setaffinity() to userspace.")
        print("  macOS uses Mach thread affinity tags via thread_policy_set()")
        print("  with THREAD_AFFINITY_POLICY, which provides HINTS to the")
        print("  scheduler but does NOT guarantee hard pinning.")
        print("\n  Conceptual macOS API (C):")
        print("    thread_affinity_policy_data_t policy = { affinity_tag };")
        print("    thread_policy_set(mach_thread_self(),")
        print("                     THREAD_AFFINITY_POLICY,")
        print("                     &policy, 1);")
        print("\n  For true CPU isolation on macOS, you cannot achieve the")
        print("  same level as Linux isolcpus. Production HFT systems run")
        print("  on Linux exclusively.")

        # Show what we can detect on macOS
        print(f"\n  Logical CPUs available:  {cpu_count}")
        try:
            result = subprocess.run(['sysctl', '-n', 'hw.physicalcpu'],
                                    capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                physical = result.stdout.strip()
                print(f"  Physical CPU cores:      {physical}")
        except (subprocess.SubprocessError, FileNotFoundError):
            pass

        # Show what affinity mask WOULD look like
        print("\n  CPU mask examples (conceptual -- not settable on macOS):")
        for cpus in [{0}, {0, 1}, {0, 2}, {0, 1, 2, 3}]:
            mask = sum(1 << c for c in cpus)
            width = min(cpu_count or 8, 8)
            binary = format(mask, f'0{width}b')
            print(f"    CPUs {str(sorted(cpus)):>12s} -> mask 0x{mask:02X} = {binary}")

    else:
        print(f"\n  Platform {platform.system()} - affinity API not demonstrated")

    print()


# =============================================================================
def demo_2_pinning_latency_consistency():
    """Measure effect of CPU pinning on latency consistency."""
    print("DEMO 2: CPU PINNING AND LATENCY CONSISTENCY")
    print("-" * 40)

    iterations = 50000

    def measure_jitter(label):
        """Run a tight loop and measure iteration-to-iteration timing."""
        latencies = []
        prev = time.perf_counter_ns()
        for _ in range(iterations):
            # Small deterministic work unit
            s = 0
            for j in range(10):
                s += j * j
            now = time.perf_counter_ns()
            latencies.append(now - prev)
            prev = now

        # Skip warmup iterations
        latencies = latencies[1000:]

        mean_val = statistics.mean(latencies)
        stddev_val = statistics.stdev(latencies)
        sorted_lat = sorted(latencies)
        p50 = sorted_lat[len(sorted_lat) // 2]
        p99 = sorted_lat[int(len(sorted_lat) * 0.99)]
        p999 = sorted_lat[int(len(sorted_lat) * 0.999)]
        max_lat = sorted_lat[-1]
        min_lat = sorted_lat[0]

        print(f"\n  {label}:")
        print(f"    Iterations:       {len(latencies)}")
        print(f"    Mean:             {mean_val:.0f} ns")
        print(f"    Stddev:           {stddev_val:.0f} ns")
        print(f"    P50:              {p50} ns")
        print(f"    P99:              {p99} ns")
        print(f"    P99.9:            {p999} ns")
        print(f"    Max:              {max_lat} ns")
        print(f"    Jitter (max-min): {max_lat - min_lat} ns")

        return latencies

    print(f"\n  Running {iterations} iterations of tight loop timing...")
    print(f"  Using time.perf_counter_ns() for nanosecond precision.")

    if IS_LINUX:
        # Run without pinning (default affinity)
        lat_unpinned = measure_jitter("Without CPU pinning (default affinity)")

        # Pin to core 0 and run again
        try:
            original = os.sched_getaffinity(0)
            os.sched_setaffinity(0, {0})
            lat_pinned = measure_jitter("With CPU pinning (core 0 only)")
            os.sched_setaffinity(0, original)

            # Compare jitter metrics
            std_unpinned = statistics.stdev(lat_unpinned)
            std_pinned = statistics.stdev(lat_pinned)
            p99_unpinned = sorted(lat_unpinned)[int(len(lat_unpinned) * 0.99)]
            p99_pinned = sorted(lat_pinned)[int(len(lat_pinned) * 0.99)]
            improvement = ((std_unpinned - std_pinned) / std_unpinned * 100
                           if std_unpinned > 0 else 0)
            print(f"\n  Comparison:")
            print(f"    Stddev reduction:  {improvement:.1f}%")
            print(f"    Stddev:  {std_unpinned:.0f} ns -> {std_pinned:.0f} ns")
            print(f"    P99:     {p99_unpinned} ns -> {p99_pinned} ns")
            if improvement > 0:
                print(f"    Pinning reduced jitter by {improvement:.1f}%")
            else:
                print(f"    Pinning did not reduce jitter (system may be lightly loaded)")
        except (PermissionError, OSError) as e:
            print(f"\n  Could not set affinity: {e}")
            print("  Running single measurement without pinning comparison.")
    else:
        # macOS / other: just show baseline jitter
        lat_baseline = measure_jitter("Baseline (no pinning available on this platform)")

        print("\n  On Linux with isolcpus + CPU pinning, you would expect:")
        print("    - 50-90% reduction in stddev (jitter)")
        print("    - P99.9 much closer to median")
        print("    - Max latency spikes greatly reduced")
        print("  macOS cannot demonstrate this improvement because it lacks")
        print("  sched_setaffinity() and isolcpus kernel parameter.")

    print()


# =============================================================================
def demo_3_cpu_migration_detection():
    """Detect CPU migrations during process execution."""
    print("DEMO 3: CPU MIGRATION DETECTION")
    print("-" * 40)

    if IS_LINUX:
        def get_current_cpu():
            """Read current CPU from /proc/self/stat (field 39, 0-indexed 38)."""
            try:
                with open('/proc/self/stat', 'r') as f:
                    fields = f.read().split()
                    # Field 39 (0-indexed: 38) is the processor number
                    return int(fields[38])
            except (IOError, IndexError, ValueError):
                return -1

        print("\n  Reading current CPU from /proc/self/stat (field 39)...")
        print("  Running 10000 iterations with compute between reads...\n")

        migrations = 0
        samples = []
        cpu_histogram = defaultdict(int)
        last_cpu = get_current_cpu()
        cpu_histogram[last_cpu] += 1

        for i in range(10000):
            # Do some work to give scheduler a reason to consider migration
            s = sum(range(100))
            current_cpu = get_current_cpu()
            cpu_histogram[current_cpu] += 1
            if current_cpu != last_cpu and last_cpu >= 0:
                migrations += 1
                if len(samples) < 10:
                    samples.append((i, last_cpu, current_cpu))
            last_cpu = current_cpu

        print(f"  Total migrations detected: {migrations} / 10000 iterations")
        if samples:
            print(f"\n  First migrations (up to 10):")
            for iteration, from_cpu, to_cpu in samples:
                print(f"    Iteration {iteration:>5d}: CPU {from_cpu} -> CPU {to_cpu}")
        else:
            print("  No migrations detected (process stayed on same core).")
            print("  This is common on lightly loaded systems -- soft affinity")
            print("  keeps the process on its last core when there is no pressure.")

        print(f"\n  CPU usage histogram:")
        for cpu_id in sorted(cpu_histogram.keys()):
            count = cpu_histogram[cpu_id]
            bar = '#' * min(count // 100, 40)
            print(f"    CPU {cpu_id:>2d}: {count:>5d} samples {bar}")

        print(f"\n  Final CPU: {get_current_cpu()}")

    elif IS_MACOS:
        print("\n  macOS does not expose per-process CPU assignment via /proc.")
        print("  CPU migration detection requires dtrace or Instruments.")
        print("\n  Conceptual approach on macOS:")
        print("    dtrace -n 'sched:::on-cpu /pid == $target/ { printf(\"%d\", cpu); }'")
        print("    Or use Instruments.app -> System Trace template")
        print("\n  Demonstrating thread distribution to show migration concept:")

        def worker(thread_id, result_dict, iterations):
            """CPU-bound worker that would be migrated by the scheduler."""
            total = 0
            timestamps = []
            for i in range(iterations):
                total += i * i
                if i % 10000 == 0:
                    timestamps.append(time.perf_counter_ns())
            result_dict[thread_id] = {
                'total': total,
                'timestamps': timestamps,
            }

        results = {}
        threads = []
        n_threads = min(4, os.cpu_count() or 4)
        work_per_thread = 100000

        print(f"\n  Launching {n_threads} CPU-bound threads ({work_per_thread} iterations each)...")
        start = time.perf_counter()
        for i in range(n_threads):
            t = threading.Thread(target=worker, args=(i, results, work_per_thread))
            threads.append(t)
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        print(f"  All threads completed in {elapsed*1000:.1f} ms")
        print(f"\n  Without CPU pinning, the OS freely migrated these threads")
        print(f"  between {os.cpu_count()} available cores for load balancing.")
        print(f"  Each migration flushes L1/L2 cache and costs 10-100+ us.")

    else:
        print(f"  Platform {platform.system()} - migration detection not supported")

    print("\n  HFT takeaway: Without pinning, the OS may migrate your thread")
    print("  dozens to hundreds of times per second. Each migration invalidates")
    print("  per-core L1/L2 caches and can cause 10-100+ us of cache rebuild")
    print("  latency on the hot path. Use taskset + isolcpus to prevent this.")
    print()


# =============================================================================
def demo_4_numa_topology_awareness():
    """Display NUMA topology and demonstrate awareness concepts."""
    print("DEMO 4: NUMA TOPOLOGY AWARENESS")
    print("-" * 40)

    if IS_LINUX:
        # Read NUMA topology from sysfs
        print("\n  Reading NUMA topology from /sys/devices/system/node/...")

        try:
            nodes = []
            node_dir = '/sys/devices/system/node'
            if os.path.exists(node_dir):
                for entry in sorted(os.listdir(node_dir)):
                    if entry.startswith('node') and entry[4:].isdigit():
                        node_id = int(entry[4:])
                        cpulist_path = os.path.join(node_dir, entry, 'cpulist')
                        try:
                            with open(cpulist_path) as f:
                                cpulist = f.read().strip()
                            nodes.append((node_id, cpulist))
                        except IOError:
                            pass

                if nodes:
                    print(f"\n  NUMA Nodes found: {len(nodes)}")
                    for node_id, cpulist in nodes:
                        print(f"    Node {node_id}: CPUs [{cpulist}]")

                        # Try to read memory info
                        meminfo_path = f'{node_dir}/node{node_id}/meminfo'
                        try:
                            with open(meminfo_path) as f:
                                for line in f:
                                    if 'MemTotal' in line:
                                        parts = line.split()
                                        mem_kb = int(parts[3])
                                        print(f"             Memory: {mem_kb // 1024} MB")
                                        break
                        except (IOError, IndexError, ValueError):
                            pass

                    # Try to read NUMA distances
                    distance_path = f'{node_dir}/node0/distance'
                    try:
                        with open(distance_path) as f:
                            distances = f.read().strip()
                        print(f"\n  NUMA distance matrix (from node 0): {distances}")
                        print("  (10 = local, higher = remote, ratio indicates penalty)")
                    except IOError:
                        pass
                else:
                    print("  Single NUMA node detected (UMA system)")
            else:
                print("  /sys/devices/system/node not found")
        except (PermissionError, OSError) as e:
            print(f"  Error reading NUMA info: {e}")

        # Check numactl availability
        try:
            result = subprocess.run(['numactl', '--hardware'],
                                    capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print("\n  numactl --hardware output:")
                for line in result.stdout.strip().split('\n')[:12]:
                    print(f"    {line}")
        except (subprocess.SubprocessError, FileNotFoundError):
            print("\n  numactl not installed (install: apt install numactl)")

    elif IS_MACOS:
        print("\n  macOS NUMA / memory topology:")

        sysctl_keys = [
            ('hw.packages', 'CPU packages (sockets)'),
            ('hw.physicalcpu', 'Physical CPU cores'),
            ('hw.logicalcpu', 'Logical CPU cores'),
            ('hw.ncpu', 'Total CPUs (online)'),
            ('hw.memsize', 'Total memory'),
            ('hw.cachelinesize', 'Cache line size'),
        ]

        for key, desc in sysctl_keys:
            try:
                result = subprocess.run(['sysctl', '-n', key],
                                        capture_output=True, text=True, timeout=5)
                value = result.stdout.strip()
                if result.returncode == 0 and value:
                    if key == 'hw.memsize' and value.isdigit():
                        gb = int(value) / (1024 ** 3)
                        value = f"{gb:.1f} GB"
                    elif key == 'hw.cachelinesize' and value.isdigit():
                        value = f"{value} bytes"
                    print(f"    {desc:.<40s} {value}")
            except (subprocess.SubprocessError, FileNotFoundError, ValueError):
                pass

        print("\n  macOS / Apple Silicon note:")
        print("    Apple Silicon uses Unified Memory Architecture (UMA) -- all")
        print("    cores share the same memory with uniform access latency.")
        print("    There are no NUMA nodes. Intel Macs with a single socket")
        print("    are also UMA. NUMA only applies to multi-socket servers.")

        print("\n  On Linux NUMA servers (typical in HFT):")
        print("    - 2-socket server: 2 NUMA nodes, each with local DDR4")
        print("    - Local access ~80ns, remote access ~130ns (1.6x penalty)")
        print("    - Pin command: numactl --cpunodebind=0 --membind=0 ./engine")
        print("    - Verify with: numastat -p <pid>")

    print("\n  NUMA-aware pinning checklist for HFT:")
    print("    1. Identify topology:  numactl --hardware")
    print("    2. Pin CPU to node:    taskset -c 2-5 ./engine")
    print("    3. Pin memory to node: numactl --membind=0 ./engine")
    print("    4. Verify placement:   numastat -p <pid>")
    print("    5. Pin NIC IRQs:       same NUMA node as trading cores")
    print("    6. Pin hugepages:      echo N > /sys/devices/system/node/node0/hugepages/...")
    print()


# =============================================================================
def demo_5_cpu_topology_display():
    """Display detailed CPU topology information."""
    print("DEMO 5: CPU TOPOLOGY DISPLAY")
    print("-" * 40)

    print(f"\n  System:   {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  PID:      {os.getpid()}")

    if IS_LINUX:
        # Read from /proc/cpuinfo
        print("\n  --- From /proc/cpuinfo ---")
        try:
            with open('/proc/cpuinfo', 'r') as f:
                cpuinfo = f.read()

            # Parse processor entries
            processors = []
            current = {}
            for line in cpuinfo.split('\n'):
                if line.strip() == '':
                    if current:
                        processors.append(current)
                        current = {}
                elif ':' in line:
                    key, _, value = line.partition(':')
                    current[key.strip()] = value.strip()
            if current:
                processors.append(current)

            if processors:
                model = processors[0].get('model name', 'Unknown')
                print(f"  CPU Model:       {model}")

                physical_ids = set()
                core_ids = set()
                for p in processors:
                    phys = p.get('physical id', '0')
                    core = p.get('core id', p.get('processor', '0'))
                    physical_ids.add(phys)
                    core_ids.add((phys, core))

                logical_count = len(processors)
                physical_cores = len(core_ids)
                sockets = len(physical_ids)
                ht_enabled = logical_count > physical_cores

                print(f"  Sockets:         {sockets}")
                print(f"  Physical cores:  {physical_cores}")
                print(f"  Logical cores:   {logical_count}")
                print(f"  Hyperthreading:  {'YES' if ht_enabled else 'NO'}")
                if ht_enabled:
                    print(f"  Threads/core:    {logical_count // max(physical_cores, 1)}")

        except FileNotFoundError:
            print("  /proc/cpuinfo not available")

        # Cache topology from sysfs
        print("\n  --- Cache Topology (from sysfs) ---")
        try:
            cpu0_cache = '/sys/devices/system/cpu/cpu0/cache'
            if os.path.exists(cpu0_cache):
                for idx in range(10):
                    index_dir = os.path.join(cpu0_cache, f'index{idx}')
                    if not os.path.exists(index_dir):
                        break
                    level = type_ = size = shared = 'N/A'
                    try:
                        with open(os.path.join(index_dir, 'level')) as f:
                            level = f.read().strip()
                        with open(os.path.join(index_dir, 'type')) as f:
                            type_ = f.read().strip()
                        with open(os.path.join(index_dir, 'size')) as f:
                            size = f.read().strip()
                        with open(os.path.join(index_dir, 'shared_cpu_list')) as f:
                            shared = f.read().strip()
                    except IOError:
                        pass
                    print(f"    L{level} {type_:.<15s} {size:>8s}  shared by CPUs: [{shared}]")
            else:
                print("  Cache sysfs not available")
        except (PermissionError, OSError):
            pass

        # Hyperthreading siblings
        print("\n  --- Hyperthreading Siblings ---")
        siblings_found = False
        try:
            max_display = min(os.cpu_count() or 0, 16)
            for cpu_id in range(max_display):
                sibling_path = (f'/sys/devices/system/cpu/cpu{cpu_id}'
                                f'/topology/thread_siblings_list')
                if os.path.exists(sibling_path):
                    with open(sibling_path) as f:
                        siblings = f.read().strip()
                    if ',' in siblings or '-' in siblings:
                        siblings_found = True
                        print(f"    CPU {cpu_id:>2d}: HT siblings = [{siblings}]")
            if not siblings_found:
                print("    No hyperthreading detected (each core has 1 thread)")
        except (IOError, PermissionError):
            pass

    elif IS_MACOS:
        print("\n  --- CPU Topology (via sysctl) ---")

        sysctl_keys = [
            ('machdep.cpu.brand_string', 'CPU Model'),
            ('hw.packages', 'Sockets/Packages'),
            ('hw.physicalcpu', 'Physical Cores'),
            ('hw.logicalcpu', 'Logical Cores'),
            ('hw.ncpu', 'Total CPUs'),
            ('hw.l1dcachesize', 'L1 Data Cache'),
            ('hw.l1icachesize', 'L1 Instruction Cache'),
            ('hw.l2cachesize', 'L2 Cache'),
            ('hw.l3cachesize', 'L3 Cache'),
            ('hw.cachelinesize', 'Cache Line Size'),
        ]

        for key, desc in sysctl_keys:
            try:
                result = subprocess.run(['sysctl', '-n', key],
                                        capture_output=True, text=True, timeout=5)
                value = result.stdout.strip()
                if result.returncode == 0 and value:
                    # Format cache sizes for readability
                    if 'cachesize' in key and value.isdigit():
                        size_bytes = int(value)
                        if size_bytes >= 1024 * 1024:
                            value = f"{size_bytes // (1024*1024)} MB"
                        elif size_bytes >= 1024:
                            value = f"{size_bytes // 1024} KB"
                        else:
                            value = f"{size_bytes} B"
                    elif key == 'hw.cachelinesize' and value.isdigit():
                        value = f"{value} bytes"
                    print(f"    {desc:.<30s} {value}")
            except (subprocess.SubprocessError, FileNotFoundError):
                pass

        # Check for hyperthreading on macOS
        try:
            phys_result = subprocess.run(['sysctl', '-n', 'hw.physicalcpu'],
                                         capture_output=True, text=True, timeout=5)
            logi_result = subprocess.run(['sysctl', '-n', 'hw.logicalcpu'],
                                         capture_output=True, text=True, timeout=5)
            p = int(phys_result.stdout.strip())
            l = int(logi_result.stdout.strip())
            ht = l > p
            print(f"\n    Hyperthreading:............ {'YES' if ht else 'NO'}")
            if ht:
                print(f"    Threads per core:.......... {l // p}")
                print(f"\n    WARNING: HT siblings share execution resources (ALUs,")
                print(f"    cache lines, branch predictors). Never run two latency-")
                print(f"    critical threads on the same physical core.")
            else:
                print(f"    (Apple Silicon does not use hyperthreading)")
        except (subprocess.SubprocessError, ValueError):
            pass

    else:
        print(f"\n  Platform {platform.system()} - topology display not implemented")
        print(f"  os.cpu_count() = {os.cpu_count()}")

    print("\n  Topology knowledge is essential for HFT core assignment:")
    print("    - Know which cores are HT siblings (never co-schedule on them)")
    print("    - Know which cores share L3 cache (shared = potential contention)")
    print("    - Know NUMA node membership (pin to same node as memory + NIC)")
    print("    - Know which cores handle NIC interrupts (avoid those for trading)")
    print("    - Verify with: lscpu, lstopo (hwloc), /proc/cpuinfo, sysfs")
    print()


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 14: CPU AFFINITY AND ISOLATION")
    print("=" * 60 + "\n")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  PID:      {os.getpid()}")
    print(f"  CPUs:     {os.cpu_count()}")
    print()

    demo_1_get_set_affinity()
    print("=" * 60)
    demo_2_pinning_latency_consistency()
    print("=" * 60)
    demo_3_cpu_migration_detection()
    print("=" * 60)
    demo_4_numa_topology_awareness()
    print("=" * 60)
    demo_5_cpu_topology_display()

    print("=" * 60)
    print("  KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. CPU affinity restricts which cores a process can run on.
     Hard affinity = mandatory; soft affinity = hint to scheduler.

  2. On Linux: os.sched_setaffinity(pid, {cpu_set}) or taskset command.
     macOS lacks direct CPU pinning API.

  3. isolcpus kernel parameter removes cores from general scheduling -
     only explicitly pinned processes run there.

  4. nohz_full eliminates timer interrupts on isolated cores; rcu_nocbs
     offloads RCU callbacks. Together they minimize jitter.

  5. NUMA-aware pinning is critical: accessing memory on a remote NUMA
     node adds 50-100% latency penalty.

  6. HFT standard practice: isolcpus + SCHED_FIFO + CPU pinning +
     nohz_full = deterministic sub-microsecond latency.

  7. Always verify your topology: hyperthreading siblings share execution
     resources and should not both run latency-critical threads.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - sched_setaffinity(2) — pinning threads to CPUs via affinity masks.
#   https://man7.org/linux/man-pages/man2/sched_setaffinity.2.html
# - cpuset(7) — cpusets/cgroups for partitioning CPUs among task groups.
#   https://man7.org/linux/man-pages/man7/cpuset.7.html
# - Kernel docs, "The kernel's command-line parameters" — isolcpus,
#   nohz_full, rcu_nocbs, irqaffinity (the low-latency isolation stack).
#   https://docs.kernel.org/admin-guide/kernel-parameters.html
# =============================================================================
