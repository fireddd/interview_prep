"""
==============================================================================
DAY 16: LOW LATENCY SCHEDULING
==============================================================================
Operating Systems Learning Path - Phase 2: CPU Scheduling
Target: HFT Firm Interviews (HRT, Jane Street, Jump Trading, Citadel)

Topics Covered:
    - Busy polling vs blocking I/O: why HFT spins instead of sleeping
    - Tickless kernel (CONFIG_NO_HZ_FULL): adaptive ticks, jitter elimination
    - Timer interrupt elimination: why periodic ticks cause latency spikes
    - RCU callback offloading (rcu_nocbs): moving kernel work off hot cores
    - Full isolation stack: isolcpus + nohz_full + rcu_nocbs + irqaffinity

=============================================================================
SECTION 1: BUSY POLLING -- SPINNING INSTEAD OF BLOCKING
=============================================================================

In traditional I/O, a thread calls read()/poll() and BLOCKS. The kernel
sleeps the thread, handles the IRQ when data arrives, wakes the thread.
Two context switches (~1-3us each) + interrupt handling = 3-10us total.

  BLOCKING I/O vs BUSY POLLING:
  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    BLOCKING:                    BUSY POLLING:
    Thread    Kernel   NIC       Thread       NIC
      |         |       |          |            |
      |--poll-->|       |          |--spin-->>  |
      | [SLEEP] |       |          |--spin-->>  |
      |         |<-IRQ--|          |--spin-->>  | pkt arrives
      |         |-wake->|          | process    |
      |<-return-|       |          |            |
      | process |       |       Time: ~100-500ns
      Time: ~3-10us

  The spinning thread NEVER sleeps. It checks the NIC ring buffer (or
  memory-mapped region) continuously. No kernel, no context switch.
  TRADEOFF: Burns 100% of a CPU core. In HFT, cores are cheap;
  microseconds are not.

Kernel bypass (DPDK, ef_vi) goes further: NIC DMAs directly into
userspace memory. Thread polls a lockfree ring buffer. Zero kernel
transitions. Latency: ~50-200ns.

=============================================================================
SECTION 2: TICKLESS KERNEL (CONFIG_NO_HZ_FULL)
=============================================================================

Linux has a periodic timer interrupt ("tick") at CONFIG_HZ frequency
(250 or 1000 Hz). It updates jiffies, accounts CPU time (vruntime),
triggers load balancing, expires timers, and advances RCU. EVERY tick
interrupts whatever is running -- even if your trading thread is the
ONLY thing on the core:

  WITH PERIODIC TICKS (CONFIG_HZ=1000, 1ms interval):
  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
   Time -->
   Trading thread: ====X====X====X====X====X====X====X====
                        |    |    |    |    |    |    |
                        tick tick tick tick tick tick tick
                        ~1us ~1us ~1us ~1us ~1us ~1us ~1us

   Each tick (X):
     1. Save thread registers (user -> kernel transition)
     2. Run tick handler (update timers, accounting, RCU)
     3. Restore thread registers (kernel -> user transition)
     Total: ~0.5-2us per tick

   Impact: 1000 ticks/sec x 1us = 1ms of jitter per second!
   More critically: any individual tick can hit during a hot path.

Linux has three tick modes:

  1. CONFIG_HZ_PERIODIC (legacy)
     Tick fires at fixed intervals regardless. Always N ticks/sec.

  2. CONFIG_NO_HZ_IDLE (default since ~2.6.21)
     Tick stops when the CPU is IDLE (no runnable tasks). Saves power.
     But tick still fires at full rate when ANY task is running.
     This helps laptops, not HFT.

  3. CONFIG_NO_HZ_FULL (adaptive-ticks, since 3.10)
     Tick stops when the CPU has EXACTLY ONE runnable task.
     If there's only one task, there's nothing to preempt or balance,
     so the tick is unnecessary. The task runs uninterrupted.

  TICKLESS TIMELINE (CONFIG_NO_HZ_FULL on isolated core):
  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
   Time -->
   Trading thread: =========================================
                   ^                                        ^
                   last tick                          no more ticks!

   Zero kernel interruptions from the tick. Only hardware IRQs
   (NIC, IPI) can interrupt, and those are steered via irqaffinity.

Boot parameter: nohz_full=2,3,4,5 -- stops ticks on cores 2-5 when
only one task is runnable. Core 0 must keep ticking for timekeeping.

=============================================================================
SECTION 3: TIMER INTERRUPT JITTER -- WHY PERIODIC TICKS HURT
=============================================================================

Each tick interrupt: APIC fires -> pipeline drains (~5-20ns) -> save
state -> switch to kernel stack -> run tick handler (jiffies, vruntime,
timers, RCU) -> check reschedule -> IRET back to user. Cost: 500ns-3us.

The problem is VARIANCE, not average. Most ticks cost ~500ns but some
trigger timer expiry cascades costing 3-5us. This unpredictability is
what makes ticks poisonous for latency-critical code.

  JITTER DISTRIBUTION FROM TIMER TICKS:
  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
   Latency  |
   3us+     |    *              *                  *
   2us      |  * * *     *   * * *    *          * *
   1us      | ******* ******** ******* ******* *****
   500ns    |*******************************************
            +-------------------------------------------> Time

With nohz_full, this distribution DISAPPEARS for isolated cores.

=============================================================================
SECTION 4: RCU CALLBACK OFFLOADING (rcu_nocbs)
=============================================================================

RCU (Read-Copy-Update) is a kernel synchronization mechanism: readers
access shared data lock-free, writers schedule CALLBACKs to free old
versions after a grace period. Problem: callbacks run in softirq on
whatever CPU freed the data. If your trading core made syscalls that
triggered RCU frees, the callbacks execute ON YOUR CORE.

  WITHOUT rcu_nocbs:                   WITH rcu_nocbs=2,3:
  Trading Core (CPU 2):               Trading Core (CPU 2):
  ===[RCU CB]====[RCU CB]====         ========================
       1-10us of jitter each           zero callbacks!

                                       Housekeeping Core (CPU 0):
                                       ==[RCU CB]==[RCU CB]==
                                       handles CBs for CPUs 2,3

Boot: rcu_nocbs=2,3,4,5 -- creates kernel threads (rcuog/N) on
housekeeping cores to process RCU callbacks for isolated cores.

=============================================================================
SECTION 5: THE FULL HFT ISOLATION STACK
=============================================================================

The real power is in COMBINING all mechanisms. Full boot parameters:

  isolcpus=2,3,4,5 nohz_full=2,3,4,5 rcu_nocbs=2,3,4,5
  irqaffinity=0,1 nmi_watchdog=0 nosoftlockup nowatchdog
  processor.max_cstate=0 idle=poll intel_pstate=disable
  transparent_hugepage=never skew_tick=1

  CAVEAT: idle=poll pins every core at max power/heat even when idle and
  can trigger thermal throttling that INCREASES jitter. Prefer bounding
  wake latency (processor.max_cstate=1 / intel_idle.max_cstate=1, or
  per-core PM-QoS via /dev/cpu_dma_latency) unless you have measured that
  your cooling/power can sustain full-time polling.

  FULL STACK ISOLATION:
  ~~~~~~~~~~~~~~~~~~~~~
                    Housekeeping          Isolated (Trading)
                    Cores 0,1             Cores 2,3,4,5
                    +-----------+         +--------------+
   Timer ticks:     | YES (1kHz)|         | NO (nohz)    |
   Scheduler:       | active    |         | NO balancing |
   IRQs:            | ALL here  |         | NONE         |
   RCU callbacks:   | ALL here  |         | NONE         |
   Watchdogs:       | ALL here  |         | NONE         |
                    +-----------+         +--------------+

Userspace: taskset -c 2 chrt -f 90 ./trading_engine
Plus: mlockall(), pre-fault stack, CPU governor=performance.
Result: consistent sub-microsecond latency with near-zero jitter.

=============================================================================
INTERVIEW Q&A
=============================================================================

Q: Why does HFT use busy polling instead of blocking I/O, and what is
   the cost?
A: Blocking I/O involves putting the thread to sleep and waking it up
   when data arrives, incurring two context switches (~1-3us each) plus
   interrupt handling (~1-3us). Total overhead is 3-10us. Busy polling
   spins in a tight loop checking for data, seeing new packets within
   100-500ns of arrival -- 10-100x faster. The cost is burning an entire
   CPU core at 100% utilization while waiting. In HFT, dedicated cores
   are cheap (a $5000 server has 20+ cores) while microseconds determine
   P&L. With kernel bypass (DPDK, ef_vi), the thread polls a userspace
   ring buffer with zero kernel transitions, achieving ~50-200ns latency.

Q: What is CONFIG_NO_HZ_FULL and why is it critical for HFT?
A: CONFIG_NO_HZ_FULL (adaptive-ticks) stops the periodic timer tick on
   CPUs that have exactly one runnable task. Normally the tick fires
   250-1000 times per second, each time interrupting userspace for
   0.5-2us to do timekeeping, scheduler accounting, and RCU processing.
   For an isolated trading core with a single pinned thread, these ticks
   are pure waste -- there's nothing to preempt or balance. nohz_full
   eliminates this source of jitter entirely. You enable it via the
   kernel boot parameter nohz_full=2,3 on the cores you want tickless.
   At least one core must remain in periodic tick mode for timekeeping.

Q: What is rcu_nocbs and why is it needed on latency-critical cores?
A: RCU (Read-Copy-Update) callbacks free old kernel data structures after
   a grace period. By default, these callbacks execute in softirq context
   on the CPU where the data was freed. Even with nohz_full, if a trading
   thread makes occasional syscalls that trigger RCU frees, those callbacks
   run on the trading core, causing 1-10us latency spikes. rcu_nocbs=2,3
   offloads all RCU callback processing for cores 2,3 to dedicated kernel
   threads on housekeeping cores. This eliminates the last major source of
   kernel-induced jitter on isolated cores.

Q: Walk me through the full kernel isolation stack for a trading core.
A: Five mechanisms combined: (1) isolcpus removes the core from scheduler
   load-balancing. (2) nohz_full stops the timer tick. (3) rcu_nocbs
   offloads RCU callback work. (4) irqaffinity steers all IRQs away.
   (5) nmi_watchdog=0 + nosoftlockup eliminate periodic NMI/timer checks.
   Userspace adds SCHED_FIFO priority, CPU pinning, mlockall to prevent
   page faults, and stack pre-faulting. Result: zero kernel interference.

Q: What's the difference between CONFIG_NO_HZ_IDLE and CONFIG_NO_HZ_FULL?
A: CONFIG_NO_HZ_IDLE (the default) stops the tick only when the CPU has NO
   runnable tasks (completely idle). It saves power on idle cores but still
   ticks at full rate when any task is running. CONFIG_NO_HZ_FULL stops the
   tick when the CPU has exactly ONE runnable task, since with only one task
   there's nothing to preempt or time-slice. NO_HZ_IDLE helps laptops and
   servers save power; NO_HZ_FULL helps latency-critical applications avoid
   timer interrupt jitter. NO_HZ_FULL requires more careful kernel support
   because accounting, timers, and RCU must be handled differently when
   there's no periodic tick to drive them.

Q: How do you verify that a core is truly isolated from OS interference?
A: (1) Check /proc/cmdline for isolcpus, nohz_full, rcu_nocbs. (2) Read
   /proc/interrupts before/after a test to confirm zero IRQs on isolated
   cores. (3) Use ftrace or perf to trace scheduler events -- should see
   no context switches. (4) Run cyclictest; a properly isolated core shows
   <1us max jitter vs 10-100us without isolation. (5) Check /sys/devices/
   system/cpu/nohz_full for tickless confirmation.

==============================================================================
"""

import multiprocessing
import os
import platform
import random
import statistics
import subprocess
import sys
import threading
import time

IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"
NUM_CPUS = multiprocessing.cpu_count()


# ---------------------------------------------------------------------------
# DEMO 1: Busy Polling vs Blocking I/O Comparison
# ---------------------------------------------------------------------------

def demo_1():
    """Measure latency difference between spin-wait and sleep-based polling."""
    print("=" * 70)
    print("  DEMO 1: Busy Polling vs Blocking I/O Comparison")
    print("=" * 70)
    print()
    print("  Simulating data arrival with a shared flag.")
    print("  Comparing spin-wait (busy poll) vs sleep-based polling.")
    print()

    iterations = 200
    data_ready = threading.Event()
    arrival_time = [0.0]

    def _producer():
        """Set flag after a random short delay."""
        time.sleep(random.uniform(0.0001, 0.001))
        arrival_time[0] = time.perf_counter_ns()
        data_ready.set()

    def _run_test(wait_fn):
        """Run iterations with given wait function, return latencies."""
        latencies = []
        for _ in range(iterations):
            data_ready.clear()
            t = threading.Thread(target=_producer)
            t.start()
            wait_fn()
            detect_time = time.perf_counter_ns()
            latencies.append(detect_time - arrival_time[0])
            t.join()
        return latencies

    # Busy poll: spin until the event is set
    def _spin_wait():
        while not data_ready.is_set():
            pass
    spin_latencies = _run_test(_spin_wait)

    # Sleep-based poll: check periodically (100us interval)
    def _sleep_wait():
        while not data_ready.is_set():
            time.sleep(0.0001)
    sleep_latencies = _run_test(_sleep_wait)

    # Blocking wait: kernel-level event wait
    block_latencies = _run_test(data_ready.wait)

    # Report
    def _report(name, latencies_ns):
        lat_us = [l / 1000.0 for l in latencies_ns]
        lat_us.sort()
        p50 = lat_us[len(lat_us) // 2]
        p99 = lat_us[int(len(lat_us) * 0.99)]
        return p50, p99, min(lat_us), max(lat_us), statistics.mean(lat_us)

    print(f"  {'Method':<22} {'P50':>8} {'P99':>8} {'Min':>8} {'Max':>8} {'Mean':>8}")
    print(f"  {'-'*22} {'-'*8} {'-'*8} {'-'*8} {'-'*8} {'-'*8}")

    for name, lats in [("Busy Poll (spin)", spin_latencies),
                       ("Sleep Poll (100us)", sleep_latencies),
                       ("Blocking (Event.wait)", block_latencies)]:
        p50, p99, mn, mx, mean = _report(name, lats)
        print(f"  {name:<22} {p50:>7.1f}us {p99:>7.1f}us {mn:>7.1f}us {mx:>7.1f}us {mean:>7.1f}us")

    print()
    spin_mean = statistics.mean(spin_latencies)
    block_mean = statistics.mean(block_latencies)
    if spin_mean > 0:
        ratio = block_mean / spin_mean
        print(f"  Blocking is ~{ratio:.1f}x slower than busy polling (mean)")
    print()
    print("  KEY INSIGHT: Busy poll sees data within ns of arrival. Sleep poll")
    print("  adds up to one interval. Blocking adds kernel wake-up overhead.")
    print("  HFT burns entire cores to achieve spin-wait latency.")
    print()


# ---------------------------------------------------------------------------
# DEMO 2: Timer Tick Jitter Measurement
# ---------------------------------------------------------------------------

def demo_2():
    """Detect scheduling jitter from timer interrupts in a tight loop."""
    print("=" * 70)
    print("  DEMO 2: Timer Tick Jitter Measurement")
    print("=" * 70)
    print()
    print("  Running a tight loop and measuring iteration-to-iteration jitter.")
    print("  Spikes indicate OS interruptions (timer ticks, IRQs, scheduling).")
    print()

    sample_count = 50000
    timestamps = []

    # Tight measurement loop
    for _ in range(sample_count):
        timestamps.append(time.perf_counter_ns())

    # Compute deltas
    deltas_ns = []
    for i in range(1, len(timestamps)):
        deltas_ns.append(timestamps[i] - timestamps[i - 1])

    deltas_ns.sort()
    median_ns = deltas_ns[len(deltas_ns) // 2]
    p99_ns = deltas_ns[int(len(deltas_ns) * 0.99)]
    p999_ns = deltas_ns[int(len(deltas_ns) * 0.999)]
    max_ns = deltas_ns[-1]

    # Threshold: anything > 5x median is a "jitter spike"
    threshold = median_ns * 5
    spikes = [d for d in deltas_ns if d > threshold]

    print(f"  Samples:     {sample_count}")
    print(f"  Median delta: {median_ns} ns")
    print(f"  P99 delta:    {p99_ns} ns ({p99_ns / median_ns:.1f}x median)")
    print(f"  P99.9 delta:  {p999_ns} ns ({p999_ns / median_ns:.1f}x median)")
    print(f"  Max delta:    {max_ns} ns ({max_ns / median_ns:.1f}x median)")
    print(f"  Jitter spikes (>{threshold}ns): {len(spikes)} "
          f"({100.0 * len(spikes) / len(deltas_ns):.3f}%)")
    print()

    # Histogram of delta distribution
    boundaries = [100, 500, 1000, 5000, 10000, 50000, 100000]
    labels = ["<100ns", "<500ns", "<1us", "<5us", "<10us", "<50us", "<100us", ">=100us"]
    counts = [0] * (len(boundaries) + 1)
    for d in deltas_ns:
        placed = False
        for j, b in enumerate(boundaries):
            if d < b:
                counts[j] += 1
                placed = True
                break
        if not placed:
            counts[-1] += 1

    max_bar = max(counts) if max(counts) > 0 else 1
    print("  Delta Distribution:")
    for label, count in zip(labels, counts):
        bar = "#" * int(40 * count / max_bar)
        print(f"    {label:>8}: {bar:<40} {count:>6} ({100.0*count/len(deltas_ns):>5.1f}%)")
    print()

    print("  Spikes >1us = timer ticks/preemption. >10us = context switches/IRQs.")
    print("  With nohz_full + isolcpus on Linux, spikes above 1us should vanish.")
    print()


# ---------------------------------------------------------------------------
# DEMO 3: Simulating Tickless vs Ticked Behavior
# ---------------------------------------------------------------------------

def demo_3():
    """Compare jitter with and without simulated periodic interruptions."""
    print("=" * 70)
    print("  DEMO 3: Simulated Tick vs Tickless Behavior")
    print("=" * 70)
    print()
    print("  Comparing a tight loop running uninterrupted vs one periodically")
    print("  interrupted by a background 'tick' thread (simulating timer IRQs).")
    print()

    work_duration = 0.5  # seconds
    tick_interval = 0.001  # 1ms simulated tick

    stop_flag = threading.Event()
    tick_count = [0]
    shared_lock = threading.Lock()

    def _tick_thread():
        """Simulate periodic timer tick by briefly acquiring a shared lock."""
        while not stop_flag.is_set():
            time.sleep(tick_interval)
            # Simulate tick work: acquire lock briefly, do busywork
            with shared_lock:
                _dummy = sum(range(200))
            tick_count[0] += 1

    # --- Run WITHOUT ticks (tickless) ---
    tickless_deltas = []
    end_time = time.perf_counter() + work_duration
    last_ts = time.perf_counter_ns()
    while time.perf_counter() < end_time:
        with shared_lock:
            now = time.perf_counter_ns()
            tickless_deltas.append(now - last_ts)
            last_ts = now

    # --- Run WITH simulated ticks ---
    stop_flag.clear()
    tick_count[0] = 0
    tick_thread = threading.Thread(target=_tick_thread, daemon=True)
    tick_thread.start()

    ticked_deltas = []
    end_time = time.perf_counter() + work_duration
    last_ts = time.perf_counter_ns()
    while time.perf_counter() < end_time:
        with shared_lock:
            now = time.perf_counter_ns()
            ticked_deltas.append(now - last_ts)
            last_ts = now

    stop_flag.set()
    tick_thread.join(timeout=2)

    # Analyze
    def _stats(deltas):
        deltas.sort()
        n = len(deltas)
        if n == 0:
            return 0, 0, 0, 0, 0
        return (deltas[n // 2],
                deltas[int(n * 0.99)],
                deltas[int(n * 0.999)] if n >= 1000 else deltas[-1],
                deltas[-1],
                sum(deltas) // n)

    tl_med, tl_p99, tl_p999, tl_max, tl_mean = _stats(tickless_deltas)
    tk_med, tk_p99, tk_p999, tk_max, tk_mean = _stats(ticked_deltas)

    print(f"  {'Metric':<16} {'Tickless':>12} {'With Ticks':>12} {'Ratio':>8}")
    print(f"  {'-'*16} {'-'*12} {'-'*12} {'-'*8}")
    for label, tl_val, tk_val in [
        ("Median (ns)", tl_med, tk_med),
        ("P99 (ns)", tl_p99, tk_p99),
        ("P99.9 (ns)", tl_p999, tk_p999),
        ("Max (ns)", tl_max, tk_max),
        ("Mean (ns)", tl_mean, tk_mean),
    ]:
        ratio = tk_val / tl_val if tl_val > 0 else 0
        print(f"  {label:<16} {tl_val:>12,} {tk_val:>12,} {ratio:>7.1f}x")

    print(f"\n  Simulated ticks fired: {tick_count[0]}")
    print(f"  Tickless iterations:  {len(tickless_deltas):,}")
    print(f"  Ticked iterations:    {len(ticked_deltas):,}")

    # Count spikes
    spike_threshold = tl_med * 10
    tl_spikes = sum(1 for d in tickless_deltas if d > spike_threshold)
    tk_spikes = sum(1 for d in ticked_deltas if d > spike_threshold)
    print(f"\n  Spikes (>{spike_threshold}ns): tickless={tl_spikes}, "
          f"ticked={tk_spikes}")
    print()
    print("  INSIGHT: Periodic interruptions inflate tail latency.")
    print("  nohz_full removes this jitter source for isolated cores.")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: RCU Callback Overhead Simulation
# ---------------------------------------------------------------------------

def demo_4():
    """Simulate how background kernel work (RCU callbacks) creates jitter."""
    print("=" * 70)
    print("  DEMO 4: RCU Callback Overhead Simulation")
    print("=" * 70)
    print()
    print("  Simulating RCU-like deferred callbacks that periodically execute")
    print("  on a 'trading' thread's core, causing latency spikes.")
    print()

    iterations = 20000
    rcu_probability = 0.002  # ~0.2% of iterations trigger a 'callback'
    rcu_work_us = 5  # microseconds of simulated RCU work

    # --- Run without RCU callbacks ---
    clean_latencies = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        # Simulate trading work (tight computation)
        _dummy = sum(range(100))
        elapsed = time.perf_counter_ns() - start
        clean_latencies.append(elapsed)

    # --- Run with simulated RCU callbacks ---
    rcu_latencies = []
    rcu_hit_count = 0
    for i in range(iterations):
        start = time.perf_counter_ns()
        # Simulate trading work
        _dummy = sum(range(100))
        # Simulate occasional RCU callback burst
        if random.random() < rcu_probability:
            rcu_hit_count += 1
            # Simulate RCU work: busy-spin for rcu_work_us microseconds
            rcu_end = time.perf_counter_ns() + rcu_work_us * 1000
            while time.perf_counter_ns() < rcu_end:
                pass
        elapsed = time.perf_counter_ns() - start
        rcu_latencies.append(elapsed)

    # Analyze
    clean_latencies.sort()
    rcu_latencies.sort()
    n = len(clean_latencies)

    print(f"  {'Metric':<14} {'No RCU':>12} {'With RCU':>12}")
    print(f"  {'-'*14} {'-'*12} {'-'*12}")

    for label, idx_fn in [("Median", lambda x: x[len(x)//2]),
                          ("P99", lambda x: x[int(len(x)*0.99)]),
                          ("P99.9", lambda x: x[int(len(x)*0.999)] if len(x) >= 1000 else x[-1]),
                          ("Max", lambda x: x[-1]),
                          ("Mean", lambda x: sum(x)//len(x))]:
        c_val = idx_fn(clean_latencies)
        r_val = idx_fn(rcu_latencies)
        print(f"  {label:<14} {c_val:>10,}ns {r_val:>10,}ns")

    print(f"\n  RCU callbacks fired: {rcu_hit_count} / {iterations} iterations")
    print(f"  Simulated RCU work per callback: ~{rcu_work_us}us")

    # Show how RCU creates tail latency
    clean_p99 = clean_latencies[int(n * 0.99)]
    rcu_above_clean_p99 = sum(1 for l in rcu_latencies if l > clean_p99)
    print(f"\n  Iterations exceeding clean P99 ({clean_p99}ns):")
    print(f"    Clean run:    {sum(1 for l in clean_latencies if l > clean_p99)}")
    print(f"    With RCU:     {rcu_above_clean_p99}")
    print()
    print("  INSIGHT: Even rare RCU callbacks (~0.2%) create significant tail")
    print("  latency. rcu_nocbs offloads this to housekeeping cores.")
    print()


# ---------------------------------------------------------------------------
# DEMO 5: Full Isolation Stack Checker
# ---------------------------------------------------------------------------

def demo_5():
    """Check kernel boot parameters for HFT isolation (graceful on macOS)."""
    print("=" * 70)
    print("  DEMO 5: Full Isolation Stack Checker")
    print("=" * 70)
    print()

    if IS_LINUX:
        _demo_5_linux()
    elif IS_MACOS:
        _demo_5_macos()
    else:
        print(f"  Unsupported platform: {platform.system()}")
        print()


def _demo_5_linux():
    """Linux-specific isolation checker using /proc and /sys."""
    # Read kernel command line
    cmdline = ""
    try:
        with open("/proc/cmdline", "r") as f:
            cmdline = f.read().strip()
    except (OSError, IOError) as e:
        print(f"  Cannot read /proc/cmdline: {e}")
        return

    print(f"  Kernel command line:")
    # Print wrapped
    words = cmdline.split()
    line = "    "
    for w in words:
        if len(line) + len(w) > 68:
            print(line)
            line = "    "
        line += w + " "
    if line.strip():
        print(line)
    print()

    # Check isolation parameters
    checks = [
        ("isolcpus", "Scheduler isolation (no load balancing)"),
        ("nohz_full", "Tickless mode (no timer interrupts)"),
        ("rcu_nocbs", "RCU callback offloading"),
        ("irqaffinity", "IRQ steering to housekeeping cores"),
        ("nmi_watchdog=0", "NMI watchdog disabled"),
        ("nosoftlockup", "Softlockup detector disabled"),
        ("nowatchdog", "All watchdogs disabled"),
        ("processor.max_cstate=0", "CPU C-states disabled"),
        ("idle=poll", "Kernel idle loop busy-polls"),
        ("intel_pstate=disable", "Intel P-state scaling disabled"),
        ("transparent_hugepage=never", "THP compaction disabled"),
        ("skew_tick=1", "Tick skewing enabled"),
    ]

    found_count = 0
    print(f"  {'Parameter':<30} {'Status':<8} {'Purpose'}")
    print(f"  {'-'*30} {'-'*8} {'-'*38}")
    for param, purpose in checks:
        present = param in cmdline
        status = "YES" if present else "no"
        marker = "[+]" if present else "[-]"
        print(f"  {param:<30} {marker} {status:<4} {purpose}")
        if present:
            found_count += 1

    print(f"\n  Score: {found_count}/{len(checks)} isolation parameters set")

    if found_count == 0:
        print("  This kernel is NOT configured for low-latency trading.")
    elif found_count < 4:
        print("  Partial isolation. Missing critical parameters.")
    elif found_count < 8:
        print("  Good isolation but some parameters missing.")
    else:
        print("  Excellent isolation configuration for HFT!")

    # Show isolated CPU sets
    for param_name in ["isolcpus", "nohz_full", "rcu_nocbs"]:
        for word in words:
            if word.startswith(param_name + "="):
                print(f"\n  {param_name} cores: {word.split('=', 1)[1]}")
                break

    # Check /proc/interrupts for interrupt counts
    try:
        with open("/proc/interrupts", "r") as f:
            lines = f.readlines()
        header = lines[0].split()
        n_cpus = min(4, len(header))
        totals = [0] * n_cpus
        for line in lines[1:]:
            parts = line.split()
            for c in range(min(n_cpus, len(parts) - 1)):
                try:
                    totals[c] += int(parts[c + 1])
                except ValueError:
                    pass
        print("\n  Interrupt distribution:")
        for c in range(n_cpus):
            print(f"    CPU {c}: {totals[c]:>12,} interrupts")
    except (OSError, IOError):
        pass
    print()


def _demo_5_macos():
    """macOS-specific info (no /proc, limited isolation support)."""
    print("  macOS does not support Linux-style kernel isolation parameters.")
    print("  Showing available system information instead.")
    print()

    print(f"  Platform:     {platform.system()} {platform.release()}")
    print(f"  Architecture: {platform.machine()}")
    print(f"  CPU count:    {NUM_CPUS}")
    print()

    # Relevant sysctl values
    sysctl_keys = [
        "hw.physicalcpu", "hw.logicalcpu", "hw.l1dcachesize",
        "hw.l2cachesize", "hw.l3cachesize", "kern.clockrate",
    ]
    print("  Relevant sysctl values:")
    for key in sysctl_keys:
        try:
            result = subprocess.run(
                ["sysctl", "-n", key],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0 and result.stdout.strip():
                val = result.stdout.strip()
                try:
                    num = int(val)
                    val = f"{num:,}"
                except ValueError:
                    pass
                print(f"    {key:<22} = {val}")
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            pass

    print()
    print("  macOS LIMITATIONS for low-latency:")
    print("  - No isolcpus / nohz_full / rcu_nocbs (Linux-only)")
    print("  - No SCHED_FIFO available to unprivileged processes")
    print("  - For HFT production, Linux is the standard platform")
    print()
    print("  REFERENCE: Full Linux isolation boot parameters for HFT:")
    print('    isolcpus=2-5 nohz_full=2-5 rcu_nocbs=2-5 irqaffinity=0,1')
    print('    nmi_watchdog=0 nosoftlockup processor.max_cstate=0 idle=poll')
    print()


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 70)
    print("     DAY 16: LOW LATENCY SCHEDULING")
    print("=" * 70)
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  PID:      {os.getpid()}")
    print(f"  CPUs:     {NUM_CPUS}")
    print()

    demos = [
        ("Demo 1: Busy Polling vs Blocking I/O", demo_1),
        ("Demo 2: Timer Tick Jitter Measurement", demo_2),
        ("Demo 3: Simulated Tick vs Tickless", demo_3),
        ("Demo 4: RCU Callback Overhead Simulation", demo_4),
        ("Demo 5: Full Isolation Stack Checker", demo_5),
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
  1. BUSY POLLING: HFT spins instead of blocking. Burns a CPU core
     but achieves 50-500ns data detection vs 3-10us with blocking I/O.
     Combined with kernel bypass (DPDK, ef_vi), zero kernel transitions.

  2. TICKLESS KERNEL: CONFIG_NO_HZ_FULL stops timer ticks on cores with
     a single runnable task. Eliminates 500ns-2us jitter every 1-4ms.
     At least one core must keep ticking for timekeeping.

  3. TIMER JITTER: Periodic ticks cause unpredictable latency spikes.
     The variance matters more than the average -- a single 3us spike
     during a hot path can cost millions in missed opportunities.

  4. RCU OFFLOADING: rcu_nocbs moves RCU callback work off isolated
     cores. Even rare callbacks (0.2% of iterations) create tail
     latency spikes of 1-10us that are unacceptable in HFT.

  5. FULL ISOLATION STACK: The winning combination is:
     isolcpus + nohz_full + rcu_nocbs + irqaffinity + nmi_watchdog=0
     Plus userspace: SCHED_FIFO + CPU pinning + mlockall + pre-fault.
     Result: your thread owns the core with zero OS interference.

  6. VERIFY ISOLATION: Always measure! Use /proc/interrupts,
     /proc/cmdline, ftrace, and custom jitter tests to confirm that
     isolated cores truly have zero kernel interference.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "NAPI" (see the "Busy polling" section) — spinning to
#   check for packets before the IRQ fires, trading CPU for latency.
#   https://docs.kernel.org/networking/napi.html
# - Kernel docs, "NO_HZ: Reducing Scheduling-Clock Ticks" — tickless /
#   adaptive ticks for jitter elimination on isolated cores.
#   https://docs.kernel.org/timers/no_hz.html
# - Kernel docs, "The kernel's command-line parameters" — isolcpus,
#   nohz_full, rcu_nocbs, irqaffinity (the full core-isolation stack).
#   https://docs.kernel.org/admin-guide/kernel-parameters.html
# =============================================================================
