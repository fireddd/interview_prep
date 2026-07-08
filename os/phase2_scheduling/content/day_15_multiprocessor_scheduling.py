"""
==============================================================================
DAY 15: MULTIPROCESSOR SCHEDULING
==============================================================================
Operating Systems Learning Path - Phase 2: CPU Scheduling
Target: HFT Firm Interviews (HRT, Jane Street, Jump Trading, Citadel)

Topics Covered:
    - Symmetric MultiProcessing (SMP) scheduling architecture
    - Per-CPU run queues and their design rationale
    - Load balancing strategies (push vs pull migration)
    - Scheduling domains (SMT, MC, NUMA)
    - Cache-aware scheduling and migration costs
    - Work-stealing schedulers
    - HFT implications: why migration is the enemy

=============================================================================
SECTION 1: SMP SCHEDULING OVERVIEW
=============================================================================

Symmetric MultiProcessing (SMP) is the architecture where two or more
identical CPUs share a single main memory and are controlled by a single
OS instance. Every CPU is "equal" -- any CPU can run any process, handle
any interrupt, and access any memory location.

Early multiprocessor schedulers used a SINGLE GLOBAL RUN QUEUE protected
by a single spinlock. This is simple but disastrous for scalability:

  SINGLE GLOBAL QUEUE (Linux < 2.4):

    CPU 0 --+
    CPU 1 --+--> [ Global Run Queue ]  <-- single lock (BKL)
    CPU 2 --+      P1 P2 P3 P4 P5
    CPU 3 --+

  Problems:
    1. LOCK CONTENTION: Every scheduling decision on every CPU must acquire
       the same lock. At 4+ CPUs the lock becomes a bottleneck. At 64 CPUs
       it's catastrophic -- CPUs spend more time spinning on the lock than
       doing useful work.

    2. CACHE DESTRUCTION: When CPU 0 pulls a task off the queue that was
       previously running on CPU 3, all of CPU 3's warm L1/L2 cache data
       for that task is useless. The task must re-warm caches on CPU 0.

    3. NO AFFINITY: The scheduler has no notion of which CPU a task "likes"
       to run on. Tasks bounce randomly across CPUs.

The solution, adopted by Linux 2.6 (O(1) scheduler, 2003) and continued
in CFS and EEVDF, is PER-CPU RUN QUEUES.

Key SMP scheduling challenges:
  - Load balancing: keep all CPUs busy (maximize throughput)
  - Cache affinity: keep tasks on the same CPU (minimize latency)
  - These goals CONFLICT. The scheduler must balance them.

=============================================================================
SECTION 2: PER-CPU RUN QUEUES
=============================================================================

Each CPU maintains its own run queue (struct rq in the Linux kernel). The
scheduler on each CPU picks the next task from its LOCAL queue only, using
its own spinlock.

  PER-CPU QUEUES (Linux 2.6+):

    CPU 0: [ rq_0 ] --> P1, P5, P9        (lock_0)
    CPU 1: [ rq_1 ] --> P2, P6            (lock_1)
    CPU 2: [ rq_2 ] --> P3, P7, P10, P11  (lock_2)
    CPU 3: [ rq_3 ] --> P4, P8            (lock_3)

  Benefits:
    1. NO LOCK CONTENTION for the common case (picking the next task on
       this CPU). Each CPU takes its own lock independently.
    2. CACHE AFFINITY by default: a task stays on the same CPU's queue
       unless explicitly migrated.
    3. O(1) or O(log n) scheduling per CPU, where n is the number of
       tasks on THAT queue, not the total system tasks.

  Drawback:
    - Queues can become IMBALANCED. CPU 2 above has 4 tasks while CPU 3
      has only 2. Without periodic rebalancing, some CPUs are overloaded
      while others idle.

  In Linux, struct rq contains:
    - cfs_rq: the CFS (Completely Fair Scheduler) red-black tree
    - rt_rq: the real-time run queue (SCHED_FIFO / SCHED_RR tasks)
    - dl_rq: the deadline run queue (SCHED_DEADLINE tasks)
    - curr: pointer to the currently running task
    - nr_running: total runnable tasks on this CPU
    - cpu_load[]: historical load averages for balancing decisions

=============================================================================
SECTION 3: LOAD BALANCING
=============================================================================

With per-CPU queues, the scheduler must periodically check for imbalances
and migrate tasks from overloaded CPUs to underloaded ones.

Linux uses two mechanisms:

  PULL MIGRATION (idle balancing):
    When a CPU goes idle (its rq is empty), it actively searches for the
    busiest CPU and pulls (steals) a task from it. This is the most
    common rebalancing trigger.

    CPU 0 (idle) --> scans other rqs --> finds CPU 2 (4 tasks)
                 --> migrates P11 from CPU 2 to CPU 0

  PUSH MIGRATION (periodic balancing):
    A kernel timer fires periodically (every 1-4ms on busy systems,
    longer on idle ones). The softirq handler checks load across CPUs
    and pushes tasks from the busiest to the least busy queue.

    Periodic timer on CPU 2 --> detects imbalance
    --> pushes P10 from rq_2 to rq_3

  Load balancing parameters:
    - sched_migration_cost_ns (default 500,000 ns = 0.5ms):
      If a task ran for less than this, it's considered "cache-hot"
      and won't be migrated. This protects recently-scheduled tasks.

    - sched_nr_migrate (default 32):
      Maximum number of tasks to move in one balancing pass.

    - Balance interval varies by scheduling domain level:
      SMT domain:  ~1ms  (cheap to balance hyperthreads)
      MC domain:   ~4ms  (moderate cost, same socket)
      NUMA domain: ~16ms (expensive, cross-socket)

  BEFORE BALANCING:           AFTER BALANCING:
    CPU 0: [    ]             CPU 0: [ P11 ]
    CPU 1: [ P2, P6 ]        CPU 1: [ P2, P6 ]
    CPU 2: [ P3, P7,         CPU 2: [ P3, P7 ]
             P10, P11 ]
    CPU 3: [ P4, P8 ]        CPU 3: [ P4, P8, P10 ]

=============================================================================
SECTION 4: SCHEDULING DOMAINS
=============================================================================

Modern CPUs have hierarchical topologies. A 2-socket server might look like:

  Socket 0 (NUMA Node 0)           Socket 1 (NUMA Node 1)
  +---------------------------+    +---------------------------+
  | Core 0    Core 1          |    | Core 4    Core 5          |
  | [T0][T1]  [T2][T3]       |    | [T8][T9]  [T10][T11]     |
  |                           |    |                           |
  | Core 2    Core 3          |    | Core 6    Core 7          |
  | [T4][T5]  [T6][T7]       |    | [T12][T13][T14][T15]     |
  |                           |    |                           |
  | [====== L3 Cache ======]  |    | [====== L3 Cache ======]  |
  +---------------------------+    +---------------------------+
           |                                |
           +--- QPI / UPI Interconnect -----+
           |                                |
      [ DRAM Node 0 ]               [ DRAM Node 1 ]

Linux models this as a hierarchy of SCHEDULING DOMAINS:

  Level 0 - SMT domain:   Threads sharing a physical core (T0 & T1).
                           Share L1, L2. Migration cost: near zero.
                           Balance interval: ~1ms.

  Level 1 - MC domain:    Cores sharing a socket/L3 cache.
  (Multi-Core)             (Core 0, 1, 2, 3 on Socket 0).
                           Share L3. Migration cost: moderate (lose L1/L2
                           but L3 stays warm).
                           Balance interval: ~4ms.

  Level 2 - NUMA domain:  Cores across sockets. No shared cache.
                           Migration cost: HIGH (lose all cache levels,
                           memory access latency 2-3x for remote NUMA node).
                           Balance interval: ~16ms.

The scheduler PREFERS to balance within the lowest (cheapest) domain first.
Only if that fails to resolve the imbalance does it escalate to the next
level. This means:
  - A task on an idle hyperthread will first try to steal from its sibling
    hyperthread (same core, nearly free).
  - If no work there, try other cores on the same socket (moderate cost).
  - Only as a last resort, steal from another socket (expensive).

=============================================================================
SECTION 5: CACHE-AWARE SCHEDULING
=============================================================================

The single biggest cost of task migration is CACHE POLLUTION. When a task
moves from CPU A to CPU B:

  - L1 cache (32-64KB, per-core): ENTIRELY COLD. Every instruction fetch
    and data access will miss. Cost: ~1ns per L1 hit becomes ~5ns per
    L2 access. Hundreds of misses = microseconds of penalty.

  - L2 cache (256KB-1MB, per-core): ENTIRELY COLD. Must re-fetch from L3
    or main memory. Cost per miss: ~10-20ns from L3, ~80-200ns from DRAM.

  - L3 cache (8-64MB, per-socket): Warm IF same socket, COLD if cross-
    socket. This is why same-socket migration is much cheaper than
    cross-socket.

  MIGRATION CACHE COST:

    Same-core (SMT sibling):
      L1: warm   L2: warm   L3: warm   Cost: ~0
      [============================================] nearly free

    Same-socket (different core):
      L1: COLD   L2: COLD   L3: warm   Cost: ~5-20us
      [XXXXXXXXXXXX|========================] moderate

    Cross-socket (NUMA):
      L1: COLD   L2: COLD   L3: COLD   Cost: ~20-50us+
      [XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX|====] severe

Linux tracks cache-hotness via sched_migration_cost_ns. A task is
considered "cache-hot" if it has been running on its current CPU for
less than this threshold (default 500us). Hot tasks are NOT migrated
during load balancing -- only cold tasks are moved.

For HFT, even a single "moderate" migration (5-20us) on a hot path
is unacceptable. A market data handler processing tick-to-trade in
<1us cannot afford a 20us cache warming penalty.

=============================================================================
SECTION 6: WORK STEALING
=============================================================================

Work stealing is an alternative to centralized periodic load balancing.
Instead of a timer-driven global check, each IDLE processor actively
searches for work to steal.

Algorithm (Blumofe & Leiserson, 1999):
  1. Each CPU has its own double-ended queue (deque) of tasks.
  2. CPUs push/pop tasks from the BOTTOM of their own deque (LIFO).
  3. When a CPU's deque is empty (it's idle), it picks a RANDOM other
     CPU and steals from the TOP of that CPU's deque (FIFO).

  CPU 0 (idle):    CPU 1:         CPU 2:         CPU 3:
  [  empty  ]      [ T5 ] top     [ T8 ] top     [ T12 ]
                   [ T6 ]         [ T9 ]         [ T13 ]
                   [ T7 ] bottom  [ T10] bottom  [ T14 ]

  CPU 0 steals T5 from CPU 1's top:

  CPU 0:           CPU 1:         CPU 2:         CPU 3:
  [ T5 ]           [ T6 ] top     [ T8 ] top     [ T12 ]
                   [ T7 ] bottom  [ T9 ]         [ T13 ]
                                  [ T10] bottom  [ T14 ]

Why steal from the TOP (oldest task)?
  - Oldest tasks are likely "cache-cold" (haven't run recently), so
    migrating them incurs less cache penalty.
  - In divide-and-conquer parallelism, top tasks represent larger
    subtrees (more work), giving the stealer more work to do before
    it needs to steal again.

Work stealing is used in:
  - Cilk / Intel TBB (Thread Building Blocks)
  - Go runtime (goroutine scheduling across OS threads)
  - Java ForkJoinPool
  - Tokio (Rust async runtime)
  - Linux CFS idle balancing is essentially work stealing

=============================================================================
SECTION 7: HFT PERSPECTIVE
=============================================================================

In high-frequency trading, the scheduler is the ENEMY. Every scheduling
decision that moves your critical thread is a latency spike.

KEY CONCERNS:

  1. MIGRATION = CACHE DEATH
     A market data handler processing UDP multicast has its working set
     (order book, symbol table, ring buffer) warm in L1/L2. If the
     scheduler migrates it to another core, you pay 5-50us of cold cache
     misses. In a tick-to-trade path targeting <1us, this is catastrophic.

  2. LOAD BALANCING = ENEMY OF DETERMINISM
     The periodic load balancer can move your pinned-but-not-isolated thread
     at any time. Even with CPU affinity set (sched_setaffinity), the
     balancer can still consider the task for migration if the affinity
     mask includes multiple CPUs.

  3. HFT MITIGATIONS:
     a) CPU PINNING: sched_setaffinity() with a single-CPU mask.
     b) ISOLCPUS: Boot parameter (isolcpus=2,3) that removes CPUs from
        the scheduler's general pool entirely. No balancing runs on them.
     c) SCHED_FIFO: Real-time policy. Your thread runs until it blocks
        or a higher-priority RT thread preempts it. No time-slicing.
     d) IRQ AFFINITY: Move all interrupts off the isolated cores so no
        IRQ handler pollutes caches.
     e) nohz_full: Disable the timer tick on isolated cores so there's
        zero kernel entry when only one task is running.

  4. THE PER-CPU QUEUE IS YOUR FRIEND
     With isolcpus + SCHED_FIFO + a single task per core, the per-CPU
     queue has exactly ONE entry. The scheduler decision is trivial:
     run this task. No lock contention, no balancing, no migration.
     The core belongs entirely to your trading thread.

  5. NUMA AWARENESS
     HFT systems pin threads to cores near the NIC's NUMA node. A
     network card on NUMA node 0 delivers packets to node 0's memory.
     A thread on node 1 accessing that packet pays 2-3x memory latency
     (~80ns local vs ~200ns remote on Intel Xeon).

=============================================================================
INTERVIEW Q&A
=============================================================================

Q: Why does Linux use per-CPU run queues instead of a single global queue?
A: A single global queue requires a single lock that all CPUs must contend
   for on every scheduling decision. This becomes a severe bottleneck at
   4+ CPUs, with CPUs spending significant time spinning. Per-CPU queues
   eliminate this contention entirely -- each CPU takes its own lock. As a
   bonus, per-CPU queues provide natural cache affinity since tasks stay on
   the same CPU by default. The tradeoff is that queues can become
   imbalanced, requiring periodic load balancing to redistribute work.

Q: What is a scheduling domain and why does it matter?
A: A scheduling domain is a hierarchical grouping of CPUs based on hardware
   topology. In Linux, SMT domains group hyperthreads on the same core, MC
   domains group cores on the same socket (sharing L3 cache), and NUMA
   domains group sockets. The scheduler balances load at the cheapest
   (lowest) domain level first, because migration cost increases at each
   level. This matters because migrating a task within the same socket
   (losing L1/L2 but keeping L3) is MUCH cheaper than migrating across
   sockets (losing all cache levels and paying NUMA latency).

Q: How does task migration affect cache performance?
A: Migration invalidates the task's warm cache state on the source CPU.
   L1/L2 caches are per-core, so ANY migration (even same-socket) causes
   complete L1/L2 cache misses for the task's working set. L3 is per-socket,
   so same-socket migration preserves L3 warmth while cross-socket migration
   loses it too. The re-warming cost is 5-20us for same-socket and 20-50us+
   for cross-socket. Linux uses sched_migration_cost_ns (default 500us) to
   avoid migrating "cache-hot" tasks that have run recently.

Q: What's the difference between push and pull migration?
A: Pull migration (idle balancing) happens when a CPU goes idle -- it
   actively searches for the busiest CPU and steals a task. This is reactive
   and efficient because it only runs when a CPU has nothing to do. Push
   migration (periodic balancing) is timer-driven -- a kernel softirq fires
   periodically, detects imbalance, and pushes tasks from overloaded CPUs to
   underloaded ones. Pull is more common and lighter-weight; push ensures
   balance even when no CPU is fully idle.

Q: Why do HFT systems disable load balancing for critical cores?
A: Load balancing can migrate a latency-critical thread to a different core,
   destroying its warm cache state and causing 5-50us of cold cache misses.
   For a tick-to-trade path targeting sub-microsecond latency, this is
   unacceptable. HFT systems use isolcpus to remove cores from the
   scheduler's balancing domain entirely, then pin one critical thread per
   isolated core with SCHED_FIFO. This guarantees zero migration, zero
   lock contention, and permanently warm caches. The tradeoff is reduced
   flexibility -- those cores are dedicated and can't help with other work.

Q: How does NUMA topology affect scheduling decisions in HFT?
A: NUMA (Non-Uniform Memory Access) means memory access latency depends on
   which socket the memory is physically attached to. Accessing local DRAM
   takes ~80ns while remote DRAM takes ~200ns (2-3x penalty). HFT systems
   pin critical threads to cores on the same NUMA node as the NIC that
   receives market data, ensuring packet data is in local memory. Cross-
   socket migration is doubly bad: you lose all cache AND subsequent memory
   accesses for the task's data become remote NUMA accesses.
"""

import collections
import multiprocessing
import os
import platform
import queue
import random
import statistics
import subprocess
import sys
import threading
import time

IS_LINUX = platform.system() == 'Linux'
IS_MACOS = platform.system() == 'Darwin'


# ---------------------------------------------------------------------------
# DEMO 1: Per-CPU Process Distribution
# ---------------------------------------------------------------------------

def _worker_cpu_info(result_queue, worker_id, duration=0.05):
    """Worker function that reports which CPU it runs on."""
    cpu_id = -1

    if IS_LINUX:
        try:
            cpu_id = os.sched_getaffinity(0)
            # Do some work so the OS actually schedules us
            total = 0
            end_time = time.time() + duration
            while time.time() < end_time:
                total += sum(range(1000))
            # Read actual CPU from /proc/self/stat (field 39, 0-indexed 38)
            with open('/proc/self/stat', 'r') as f:
                fields = f.read().split()
                cpu_id = int(fields[38])
        except Exception:
            cpu_id = -1
    elif IS_MACOS:
        # macOS doesn't expose current CPU easily from userspace.
        # We do actual work so the OS schedules us, then report PID
        # as a proxy (we'll show distribution by PID modulo cpu_count).
        total = 0
        end_time = time.time() + duration
        while time.time() < end_time:
            total += sum(range(1000))
        # Use thread-level timing as a fingerprint
        cpu_id = os.getpid() % multiprocessing.cpu_count()

    result_queue.put((worker_id, cpu_id, os.getpid()))


def demo_1_percpu_distribution():
    """Show how the OS distributes processes across CPUs."""
    print("=" * 60)
    print("  DEMO 1: Per-CPU Process Distribution")
    print("=" * 60)

    cpu_count = multiprocessing.cpu_count()
    num_workers = cpu_count * 3  # Spawn 3x CPUs worth of workers
    result_q = multiprocessing.Queue()

    print(f"\n  CPUs available: {cpu_count}")
    print(f"  Spawning {num_workers} worker processes...")

    processes = []
    for i in range(num_workers):
        p = multiprocessing.Process(
            target=_worker_cpu_info,
            args=(result_q, i, 0.05)
        )
        processes.append(p)

    # Start all workers
    start = time.time()
    for p in processes:
        p.start()

    # Collect results
    results = []
    for _ in range(num_workers):
        try:
            results.append(result_q.get(timeout=10))
        except Exception:
            pass

    for p in processes:
        p.join(timeout=5)

    elapsed = time.time() - start

    # Analyze distribution
    cpu_distribution = collections.Counter()
    for worker_id, cpu_id, pid in results:
        cpu_distribution[cpu_id] += 1

    print(f"\n  All {len(results)} workers completed in {elapsed:.3f}s")
    print(f"\n  CPU Distribution of Workers:")

    if IS_LINUX:
        print("  (Actual CPU from /proc/self/stat)")
    else:
        print("  (Simulated via PID distribution -- macOS lacks per-process")
        print("   CPU reporting from userspace)")

    max_count = max(cpu_distribution.values()) if cpu_distribution else 1
    for cpu_id in sorted(cpu_distribution.keys()):
        count = cpu_distribution[cpu_id]
        bar = "#" * int(30 * count / max_count)
        print(f"    CPU {cpu_id:>2d}: {count:>3d} workers  {bar}")

    print(f"\n  Observation: The OS scheduler distributes processes across")
    print(f"  available CPUs using per-CPU run queues. Each CPU picks from")
    print(f"  its own queue, naturally spreading the load.")

    if IS_LINUX:
        # Show affinity info
        try:
            affinity = os.sched_getaffinity(0)
            print(f"\n  Current process affinity mask: {sorted(affinity)}")
            print(f"  (All {len(affinity)} CPUs available for scheduling)")
        except Exception:
            pass
    print()


# ---------------------------------------------------------------------------
# DEMO 2: Task Migration Observation
# ---------------------------------------------------------------------------

def demo_2_migration_observation():
    """Observe how the OS migrates a running process between CPUs."""
    print("=" * 60)
    print("  DEMO 2: Task Migration Observation")
    print("=" * 60)

    iterations = 500_000
    check_interval = 50_000  # Check CPU every N iterations
    migrations = 0
    cpu_history = []
    last_cpu = -1

    if IS_LINUX:
        print(f"\n  Running {iterations:,} iterations, checking CPU every"
              f" {check_interval:,}...")
        print("  (Reading current CPU from /proc/self/stat field 39)")

        for i in range(iterations):
            # Do some work
            _ = sum(range(100))

            if i % check_interval == 0:
                try:
                    with open('/proc/self/stat', 'r') as f:
                        fields = f.read().split()
                        current_cpu = int(fields[38])
                except Exception:
                    current_cpu = -1

                if last_cpu != -1 and current_cpu != last_cpu:
                    migrations += 1
                    cpu_history.append((i, last_cpu, current_cpu))
                last_cpu = current_cpu

        checks = iterations // check_interval
        print(f"\n  Total CPU checks: {checks}")
        print(f"  Migrations detected: {migrations}")

        if cpu_history:
            print(f"\n  Migration log (first 10):")
            for idx, (iteration, from_cpu, to_cpu) in enumerate(cpu_history[:10]):
                print(f"    Iter {iteration:>8,}: CPU {from_cpu} -> CPU {to_cpu}")
        else:
            print("  No migrations detected in this run.")
            print("  (Short runs on lightly loaded systems may not trigger migration)")

    else:
        # macOS: simulate migration observation conceptually
        print(f"\n  macOS does not expose per-thread CPU ID from userspace.")
        print(f"  Simulating migration observation conceptually...\n")

        # We'll use timing perturbations as a proxy for migration
        cpu_count = multiprocessing.cpu_count()
        simulated_cpu = 0
        sim_migrations = 0
        sim_history = []

        for i in range(iterations):
            _ = sum(range(100))

            if i % check_interval == 0:
                # On macOS, we measure timing perturbation as a migration proxy
                t0 = time.perf_counter_ns()
                _ = sum(range(500))
                elapsed_ns = time.perf_counter_ns() - t0

                # Large timing spike suggests possible migration (cache miss burst)
                if elapsed_ns > 50_000:  # > 50us suggests cold cache
                    new_cpu = (simulated_cpu + 1) % cpu_count
                    sim_migrations += 1
                    sim_history.append((i, simulated_cpu, new_cpu, elapsed_ns))
                    simulated_cpu = new_cpu

        checks = iterations // check_interval
        print(f"  Total timing checks: {checks}")
        print(f"  Suspected migrations (via timing spikes): {sim_migrations}")

        if sim_history:
            print(f"\n  Timing anomalies (first 10):")
            for idx, (iteration, from_cpu, to_cpu, ns) in enumerate(sim_history[:10]):
                print(f"    Iter {iteration:>8,}: {ns/1000:.1f}us spike"
                      f" (possible CPU {from_cpu} -> {to_cpu})")
        else:
            print("  No significant timing anomalies detected.")

    print(f"\n  Key insight: The OS migrates processes between CPUs to")
    print(f"  balance load. Each migration invalidates L1/L2 caches,")
    print(f"  causing 5-50us of cold cache misses on the new core.")
    print(f"  HFT systems use CPU pinning to prevent this entirely.")
    print()


# ---------------------------------------------------------------------------
# DEMO 3: Migration Cost Measurement
# ---------------------------------------------------------------------------

def demo_3_migration_cost():
    """Measure the cost of losing cache locality (migration proxy)."""
    print("=" * 60)
    print("  DEMO 3: Migration Cost Measurement")
    print("=" * 60)

    # We simulate migration cost by measuring the difference between:
    # 1. Repeatedly accessing the SAME array (cache-warm)
    # 2. Switching to a DIFFERENT array (cache-cold, simulating migration)

    array_size = 256 * 1024  # 256K integers ~ 2MB (fits in L2)
    warmup_iters = 50
    measure_iters = 200
    stride = 64  # Access every 64th element to stress cache lines

    print(f"\n  Array size: {array_size:,} integers (~{array_size * 8 // 1024}KB)")
    print(f"  Stride: {stride} (one access per cache line)")
    print(f"  Warm iterations: {warmup_iters}, Measured iterations: {measure_iters}")

    # Create two arrays (simulating two different CPUs' cache contents)
    array_a = list(range(array_size))
    array_b = list(range(array_size, array_size * 2))

    # Warm cache: repeatedly access array_a
    print("\n  Phase 1: Warming cache on array A...")
    for _ in range(warmup_iters):
        total = 0
        for j in range(0, min(array_size, 4096), stride):
            total += array_a[j]

    # Measure warm access times
    warm_times = []
    for _ in range(measure_iters):
        t0 = time.perf_counter_ns()
        total = 0
        for j in range(0, min(array_size, 4096), stride):
            total += array_a[j]
        elapsed = time.perf_counter_ns() - t0
        warm_times.append(elapsed)

    # Simulate migration: switch to array_b (cold cache)
    print("  Phase 2: Simulating migration (switching to array B)...")
    cold_times = []
    warm_times_2 = []
    for iteration in range(measure_iters):
        # Cold access (array B -- not in cache)
        t0 = time.perf_counter_ns()
        total = 0
        for j in range(0, min(array_size, 4096), stride):
            total += array_b[j]
        elapsed_cold = time.perf_counter_ns() - t0
        cold_times.append(elapsed_cold)

        # Immediately re-access array A (still somewhat warm in L3)
        t0 = time.perf_counter_ns()
        total = 0
        for j in range(0, min(array_size, 4096), stride):
            total += array_a[j]
        elapsed_warm2 = time.perf_counter_ns() - t0
        warm_times_2.append(elapsed_warm2)

    avg_warm = statistics.mean(warm_times) / 1000  # Convert to us
    avg_cold = statistics.mean(cold_times) / 1000
    avg_warm2 = statistics.mean(warm_times_2) / 1000
    med_warm = statistics.median(warm_times) / 1000
    med_cold = statistics.median(cold_times) / 1000

    print(f"\n  Results:")
    print(f"  {'Access Pattern':<35s} {'Mean (us)':>10s} {'Median (us)':>12s}")
    print(f"  {'-'*35} {'-'*10} {'-'*12}")
    print(f"  {'Cache-warm (same array repeated)':<35s} {avg_warm:>10.2f} {med_warm:>12.2f}")
    print(f"  {'Cache-cold (different array)':<35s} {avg_cold:>10.2f} {med_cold:>12.2f}")
    print(f"  {'Re-access original array':<35s} {avg_warm2:>10.2f} {'':>12s}")

    if avg_warm > 0:
        penalty = (avg_cold - avg_warm) / avg_warm * 100
        print(f"\n  Cold-cache penalty: {penalty:+.1f}% slower")
    else:
        print(f"\n  Cold-cache penalty: (unable to compute)")

    print(f"\n  Interpretation: The cold-access penalty represents what")
    print(f"  happens when the OS migrates your process to a different")
    print(f"  core. Your working set (order book, symbol table, ring")
    print(f"  buffer) must be re-fetched from L3/DRAM into the new")
    print(f"  core's L1/L2. In real HFT systems this costs 5-50us.")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Work-Stealing Scheduler Simulation
# ---------------------------------------------------------------------------

def demo_4_work_stealing():
    """Simulate a multi-queue work-stealing scheduler."""
    print("=" * 60)
    print("  DEMO 4: Work-Stealing Scheduler Simulation")
    print("=" * 60)

    num_cpus = 4
    total_tasks = 24
    random.seed(42)

    # Create per-CPU deques with uneven task distribution
    cpu_queues = [collections.deque() for _ in range(num_cpus)]

    # Distribute tasks unevenly (simulate real-world imbalance)
    # CPU 0 gets most tasks, CPU 3 gets almost none
    task_distribution = [10, 8, 5, 1]
    task_id = 0
    for cpu_idx, count in enumerate(task_distribution):
        for _ in range(count):
            # Each task has an ID and a "cost" (execution time in units)
            cost = random.randint(1, 5)
            cpu_queues[cpu_idx].append((task_id, cost))
            task_id += 1

    def print_queues(queues, step_label):
        print(f"\n  {step_label}:")
        for i, q in enumerate(queues):
            tasks_str = ", ".join(f"T{tid}({cost})" for tid, cost in q)
            bar = "#" * len(q)
            print(f"    CPU {i}: [{bar:<12s}] {len(q):>2d} tasks  {tasks_str}")

    print(f"\n  Simulating {num_cpus} CPUs with {sum(task_distribution)} tasks")
    print(f"  Initial distribution: {task_distribution}")

    print_queues(cpu_queues, "INITIAL STATE")

    # Simulate work-stealing rounds
    completed = collections.defaultdict(list)  # cpu -> [(task_id, cost)]
    steal_log = []
    round_num = 0
    max_rounds = 20

    while any(len(q) > 0 for q in cpu_queues) and round_num < max_rounds:
        round_num += 1

        # Each CPU processes one task from its own queue (if available)
        for cpu_idx in range(num_cpus):
            if cpu_queues[cpu_idx]:
                task = cpu_queues[cpu_idx].popleft()
                completed[cpu_idx].append(task)

        # Idle CPUs steal from the busiest queue
        for cpu_idx in range(num_cpus):
            if not cpu_queues[cpu_idx]:  # This CPU is idle
                # Find the busiest queue
                busiest_cpu = max(range(num_cpus),
                                  key=lambda c: len(cpu_queues[c]))
                if len(cpu_queues[busiest_cpu]) > 1:
                    # Steal from the TOP (oldest/largest task)
                    stolen_task = cpu_queues[busiest_cpu].popleft()
                    cpu_queues[cpu_idx].append(stolen_task)
                    steal_log.append(
                        (round_num, cpu_idx, busiest_cpu, stolen_task[0])
                    )

        if round_num <= 6 or not any(len(q) > 0 for q in cpu_queues):
            print_queues(cpu_queues, f"ROUND {round_num}")

    if round_num > 6:
        print(f"\n  ... (rounds 7-{round_num} omitted for brevity)")

    # Summary
    print(f"\n  EXECUTION SUMMARY:")
    print(f"  {'CPU':<8s} {'Tasks Completed':<18s} {'Task IDs'}")
    print(f"  {'-'*8} {'-'*18} {'-'*30}")
    for cpu_idx in range(num_cpus):
        tasks = completed[cpu_idx]
        task_ids = ", ".join(f"T{tid}" for tid, _ in tasks)
        print(f"  CPU {cpu_idx:<3d} {len(tasks):<18d} {task_ids}")

    print(f"\n  Total steals: {len(steal_log)}")
    if steal_log:
        print(f"  Steal log:")
        for round_n, thief, victim, task_id in steal_log[:10]:
            print(f"    Round {round_n}: CPU {thief} stole T{task_id}"
                  f" from CPU {victim}")

    # Calculate balance metrics
    tasks_per_cpu = [len(completed[i]) for i in range(num_cpus)]
    print(f"\n  Load balance result: {tasks_per_cpu}")
    print(f"  StdDev of tasks/CPU: {statistics.stdev(tasks_per_cpu):.2f}"
          f" (lower = better balanced)")
    print(f"  Without stealing, it would have been: {task_distribution}")
    print(f"  StdDev without stealing: {statistics.stdev(task_distribution):.2f}")

    print(f"\n  Key insight: Work stealing naturally balances load without")
    print(f"  a central coordinator. Idle CPUs pull work from busy ones,")
    print(f"  preferring to steal the oldest (coldest) tasks.")
    print()


# ---------------------------------------------------------------------------
# DEMO 5: CPU Topology Discovery
# ---------------------------------------------------------------------------

def demo_5_cpu_topology():
    """Discover and display the CPU topology of this machine."""
    print("=" * 60)
    print("  DEMO 5: CPU Topology Discovery")
    print("=" * 60)

    cpu_count = multiprocessing.cpu_count()
    print(f"\n  Logical CPUs (threads): {cpu_count}")

    if IS_LINUX:
        print("  Reading topology from /sys/devices/system/cpu/...\n")

        topology = {}  # cpu_id -> {core_id, package_id, siblings}
        for cpu_id in range(cpu_count):
            base = f"/sys/devices/system/cpu/cpu{cpu_id}/topology"
            info = {'cpu_id': cpu_id}
            try:
                with open(f"{base}/core_id", 'r') as f:
                    info['core_id'] = int(f.read().strip())
                with open(f"{base}/physical_package_id", 'r') as f:
                    info['package_id'] = int(f.read().strip())
                with open(f"{base}/thread_siblings_list", 'r') as f:
                    info['thread_siblings'] = f.read().strip()
                topology[cpu_id] = info
            except FileNotFoundError:
                # Might not have all files on all systems
                try:
                    with open(f"{base}/core_id", 'r') as f:
                        info['core_id'] = int(f.read().strip())
                    topology[cpu_id] = info
                except Exception:
                    pass

        if topology:
            # Group by package (socket)
            packages = collections.defaultdict(list)
            for cpu_id, info in topology.items():
                pkg = info.get('package_id', 0)
                packages[pkg].append(info)

            for pkg_id in sorted(packages.keys()):
                cpus_in_pkg = packages[pkg_id]
                print(f"  Socket {pkg_id}:")

                # Group by core
                cores = collections.defaultdict(list)
                for info in cpus_in_pkg:
                    core = info.get('core_id', info['cpu_id'])
                    cores[core].append(info['cpu_id'])

                for core_id in sorted(cores.keys()):
                    threads = sorted(cores[core_id])
                    sibling_str = ", ".join(f"T{t}" for t in threads)
                    smt = " (SMT)" if len(threads) > 1 else ""
                    print(f"    Core {core_id}: [{sibling_str}]{smt}")

                print()

            # Summary
            num_sockets = len(packages)
            cores_per_socket = len(set(
                info.get('core_id', 0) for info in topology.values()
            ))
            threads_per_core = cpu_count // max(cores_per_socket * num_sockets, 1)

            print(f"  Topology summary:")
            print(f"    Sockets:          {num_sockets}")
            print(f"    Cores per socket: {cores_per_socket}")
            print(f"    Threads per core: {threads_per_core}")
            print(f"    Total threads:    {cpu_count}")
        else:
            print("  Could not read topology files.")
            print(f"  CPU count from multiprocessing: {cpu_count}")

        # Try to read NUMA info
        try:
            numa_nodes = []
            for node_id in range(16):  # Check up to 16 NUMA nodes
                node_path = f"/sys/devices/system/node/node{node_id}/cpulist"
                if os.path.exists(node_path):
                    with open(node_path, 'r') as f:
                        cpulist = f.read().strip()
                    numa_nodes.append((node_id, cpulist))

            if numa_nodes:
                print(f"\n  NUMA topology:")
                for node_id, cpulist in numa_nodes:
                    print(f"    Node {node_id}: CPUs [{cpulist}]")

                if len(numa_nodes) > 1:
                    print(f"\n  WARNING: Multi-NUMA system detected!")
                    print(f"  Cross-node memory access has 2-3x latency penalty.")
                    print(f"  HFT threads should be pinned to the NIC's NUMA node.")
        except Exception:
            pass

    elif IS_MACOS:
        print("  Reading topology via sysctl...\n")

        sysctl_keys = [
            ('hw.physicalcpu', 'Physical CPUs (cores)'),
            ('hw.logicalcpu', 'Logical CPUs (threads)'),
            ('hw.ncpu', 'Total CPUs available'),
            ('hw.packages', 'CPU packages (sockets)'),
            ('hw.cachelinesize', 'Cache line size (bytes)'),
            ('hw.l1icachesize', 'L1 instruction cache'),
            ('hw.l1dcachesize', 'L1 data cache'),
            ('hw.l2cachesize', 'L2 cache'),
            ('hw.l3cachesize', 'L3 cache'),
            ('machdep.cpu.brand_string', 'CPU brand'),
            ('machdep.cpu.core_count', 'Core count'),
            ('machdep.cpu.thread_count', 'Thread count'),
        ]

        results = {}
        for key, label in sysctl_keys:
            try:
                output = subprocess.check_output(
                    ['sysctl', '-n', key],
                    stderr=subprocess.DEVNULL
                ).decode().strip()
                results[key] = output
                # Format cache sizes nicely
                if 'cachesize' in key and output.isdigit():
                    size = int(output)
                    if size >= 1024 * 1024:
                        output = f"{size // (1024*1024)} MB"
                    elif size >= 1024:
                        output = f"{size // 1024} KB"
                    else:
                        output = f"{size} B"
                print(f"  {label + ':':<30s} {output}")
            except (subprocess.CalledProcessError, FileNotFoundError):
                pass

        # Check for Apple Silicon specific topology
        try:
            output = subprocess.check_output(
                ['sysctl', '-n', 'hw.nperflevels'],
                stderr=subprocess.DEVNULL
            ).decode().strip()
            nlevels = int(output)
            if nlevels > 1:
                print(f"\n  Apple Silicon heterogeneous topology:")
                print(f"  Performance levels: {nlevels}")
                for level in range(nlevels):
                    try:
                        ncpus = subprocess.check_output(
                            ['sysctl', '-n', f'hw.perflevel{level}.logicalcpu'],
                            stderr=subprocess.DEVNULL
                        ).decode().strip()
                        name = subprocess.check_output(
                            ['sysctl', '-n', f'hw.perflevel{level}.name'],
                            stderr=subprocess.DEVNULL
                        ).decode().strip()
                        print(f"    Level {level} ({name}): {ncpus} threads")
                    except Exception:
                        pass
                print(f"\n  Note: Apple Silicon has P-cores (performance) and")
                print(f"  E-cores (efficiency). HFT workloads should pin to")
                print(f"  P-cores for consistent low-latency execution.")
        except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
            pass

        # Build a visual topology
        phys = int(results.get('hw.physicalcpu', cpu_count))
        logical = int(results.get('hw.logicalcpu', cpu_count))
        smt = logical > phys

        print(f"\n  Visual topology:")
        print(f"  +{'='*50}+")
        sockets = int(results.get('hw.packages', '1'))
        cores_per_socket = phys // max(sockets, 1)
        threads_per_core = logical // max(phys, 1)

        for s in range(sockets):
            print(f"  | Socket {s}{' '*41}|")
            cores_in_row = min(cores_per_socket, 4)
            rows = (cores_per_socket + cores_in_row - 1) // cores_in_row
            core_idx = s * cores_per_socket
            for row in range(rows):
                core_strs = []
                for c in range(cores_in_row):
                    if core_idx < (s + 1) * cores_per_socket:
                        if smt:
                            t0 = core_idx * threads_per_core
                            threads = ",".join(
                                f"T{t0+t}" for t in range(threads_per_core)
                            )
                            core_strs.append(f"C{core_idx}[{threads}]")
                        else:
                            core_strs.append(f"C{core_idx}[T{core_idx}]")
                        core_idx += 1
                line = "  ".join(f"{cs:<12s}" for cs in core_strs)
                print(f"  |   {line:<47s}|")
            print(f"  +{'='*50}+")

    else:
        print(f"  Unsupported platform: {platform.system()}")
        print(f"  CPU count from multiprocessing: {cpu_count}")

    # Scheduling domain explanation
    print(f"\n  Scheduling Domain Hierarchy (conceptual):")
    print(f"  Level 2 (NUMA):  [--- All Sockets ---]  Balance: ~16ms")
    print(f"  Level 1 (MC):    [-- Same Socket --]     Balance: ~4ms")
    print(f"  Level 0 (SMT):   [Same Core Threads]     Balance: ~1ms")
    print(f"\n  The scheduler balances at the cheapest level first.")
    print(f"  Migration within SMT is nearly free (shared L1/L2).")
    print(f"  Cross-socket migration (NUMA) is the most expensive.")
    print()


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 70)
    print("  DAY 15: MULTIPROCESSOR SCHEDULING")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print("=" * 70)

    demos = [
        ("Demo 1: Per-CPU Process Distribution", demo_1_percpu_distribution),
        ("Demo 2: Task Migration Observation", demo_2_migration_observation),
        ("Demo 3: Migration Cost Measurement", demo_3_migration_cost),
        ("Demo 4: Work-Stealing Scheduler", demo_4_work_stealing),
        ("Demo 5: CPU Topology Discovery", demo_5_cpu_topology),
    ]

    for i, (name, func) in enumerate(demos, 1):
        try:
            func()
        except Exception as e:
            print(f"\n  ERROR in {name}: {e}")
            import traceback
            traceback.print_exc()
            print()

    print("=" * 70)
    print("  KEY TAKEAWAYS FOR HFT INTERVIEWS")
    print("=" * 70)
    print("""
  1. PER-CPU QUEUES: Linux uses per-CPU run queues to avoid lock
     contention. A single global lock becomes a bottleneck at >4 CPUs.

  2. MIGRATION KILLS CACHES: Moving a thread between cores invalidates
     L1/L2 caches (~5-50us penalty). Same-socket migration preserves
     L3 but cross-socket (NUMA) is even worse.

  3. SCHEDULING DOMAINS: Linux balances load hierarchically --
     SMT > MC > NUMA. Cheaper to balance within a domain than across.

  4. WORK STEALING: Idle CPUs pull work from busy ones. Better than
     centralized balancing for dynamic workloads (used in Go, TBB).

  5. HFT PINNING: HFT systems pin critical threads to specific cores
     and DISABLE load balancing on those cores (isolcpus). This ensures
     zero migration and warm caches at all times.
""")


# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, Ch. 10 "Multiprocessor Scheduling" — per-CPU queues, cache
#   affinity, and load balancing across cores.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-sched-multi.pdf
# - Kernel docs, "Scheduler Domains" — how Linux models SMT/MC/NUMA
#   topology to bound load-balancing cost.
#   https://docs.kernel.org/scheduler/sched-domains.html
# =============================================================================
