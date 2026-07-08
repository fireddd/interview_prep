"""
Day 67: Real-Time Linux -- Bounded Worst-Case Latency for HFT

=============================================================================
SECTION 1: WHAT "REAL-TIME" ACTUALLY MEANS
=============================================================================

Real-time does NOT mean "fast." It means PREDICTABLE. Specifically:
    - Bounded worst-case latency (deterministic)
    - Every operation completes within a known time bound
    - A missed deadline is a system failure

    Hard Real-Time:  Miss a deadline = catastrophic failure
                     (flight control, pacemakers, nuclear reactors)

    Firm Real-Time:  Miss a deadline = result is worthless but system survives
                     (HFT: a late trade signal is worse than no signal)

    Soft Real-Time:  Miss a deadline = degraded quality
                     (video playback, audio processing)

HFT firms care about WORST CASE, not average:
    Stock kernel:    avg ~5us,  worst case ~1-10ms  (200x spike!)
    RT kernel:       avg ~5us,  worst case ~10-50us (10x spike)

    The average doesn't matter if your worst case blows through a
    market microstructure window. One 10ms stall = missed fill.

=============================================================================
SECTION 2: PREEMPT_RT PATCH -- Making Linux Fully Preemptible
=============================================================================

Standard Linux has three preemption levels:

    CONFIG_PREEMPT_NONE:     No preemption (server default)
        Kernel code runs until it voluntarily yields
        Longest latency, highest throughput

    CONFIG_PREEMPT_VOLUNTARY: Explicit preemption points
        Adds might_sleep() checks at key locations
        Better latency, slight throughput cost

    CONFIG_PREEMPT:          Full kernel preemption (desktop default)
        Preemptible except in critical sections (spinlocks, IRQ handlers)
        Good latency, ~2-5% throughput cost

    CONFIG_PREEMPT_RT:       Fully preemptible kernel (PREEMPT_RT patch)
        EVERYTHING is preemptible, including former spinlock regions
        Best worst-case latency, ~5-10% throughput cost

What PREEMPT_RT changes:

    ┌──────────────────────────────────────────────────────────────────┐
    │                STANDARD KERNEL vs PREEMPT_RT                    │
    ├──────────────────────────────┬───────────────────────────────────┤
    │      Standard Kernel         │        PREEMPT_RT Kernel         │
    ├──────────────────────────────┼───────────────────────────────────┤
    │ spinlock_t = busy-wait       │ spinlock_t = rt_mutex (sleeps!)  │
    │   - Disables preemption      │   - Fully preemptible            │
    │   - Other tasks must wait    │   - Higher-prio task can preempt │
    │                              │                                  │
    │ IRQ handlers run in          │ IRQ handlers run as kernel       │
    │ hard interrupt context       │ threads (can be preempted!)      │
    │   - Can't be preempted       │   - Schedulable, prioritizable   │
    │   - Can't sleep              │   - Can sleep (use real mutexes) │
    │                              │                                  │
    │ Softirqs run with            │ Softirqs run as threads          │
    │ preemption disabled          │   - ksoftirqd is preemptible     │
    │                              │                                  │
    │ No priority inheritance      │ Full priority inheritance        │
    │ on spinlocks                 │ on rt_mutexes                    │
    └──────────────────────────────┴───────────────────────────────────┘

=============================================================================
SECTION 3: INTERRUPT LATENCY -- Standard vs RT Kernel
=============================================================================

Standard kernel -- hardware IRQ can be delayed by spinlocks:

    Time ──────────────────────────────────────────────────────────►

    CPU 0:  ┌──────────────────────────┐
            │  Kernel code holding     │     IRQ arrives here
            │  spinlock (preemption    │          │
            │  disabled)               │          ▼
            │                          │     ┌─────────┐
            │  ...keeps running...     │     │ BLOCKED │  ← Can't run!
            │  ...for potentially ms   │     │ waiting │    Spinlock
            │                          │     │         │    disables
            └──────────────────────────┘     │         │    preemption
                                             └────┬────┘
                                                  │ Finally runs
                                                  ▼
                                             ┌─────────┐
                                             │ IRQ     │
                                             │ handler │
                                             └─────────┘
                   ◄──── latency: 100us-10ms ────►

    PREEMPT_RT kernel -- IRQ handler is a thread, spinlocks are mutexes:

    CPU 0:  ┌──────────────┐
            │ Kernel code  │  IRQ arrives
            │ holding      │      │
            │ rt_mutex     │      ▼
            │ (preemptible)│  ┌──────────────┐
            └──┬───────────┘  │ IRQ thread   │  ← Preempts immediately!
               │ preempted    │ (high prio)  │    rt_mutex allows it
               │              │ runs handler │
               ▼              └──────┬───────┘
            ┌──────────────┐         │ done
            │ Resumes      │ ◄───────┘
            │ kernel code  │
            └──────────────┘
               ◄── latency: 5-50us ──►

=============================================================================
SECTION 4: PRIORITY INVERSION AND PRIORITY INHERITANCE
=============================================================================

Priority Inversion -- the classic real-time bug (Mars Pathfinder, 1997):

    Three tasks: H (high prio), M (medium prio), L (low prio)
    L holds a lock that H needs.

    Without Priority Inheritance:
    ┌───────────────────────────────────────────────────────────────┐
    │ Time ──────────────────────────────────────────────────►      │
    │                                                               │
    │ L:  ████████████  [holds lock]                                │
    │                   │                                           │
    │ H:        ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░  BLOCKED!       │
    │           wants lock ↑    ↑                                   │
    │                      │    │ M runs because it's higher        │
    │ M:                   │  ██████████████████████  prio than L   │
    │                      │  ↑                                     │
    │                      │  M preempts L! L can't release lock!   │
    │                      │                                        │
    │ INVERSION: H waits for M (unbounded!) even though H > M      │
    └───────────────────────────────────────────────────────────────┘

    With Priority Inheritance:
    ┌───────────────────────────────────────────────────────────────┐
    │ Time ──────────────────────────────────────────────────►      │
    │                                                               │
    │ L:  ████████████  [holds lock]                                │
    │                   │                                           │
    │ H:        ░░░░░░  │ blocked, wants lock                      │
    │           │       │                                           │
    │           │ Kernel boosts L to H's priority!                  │
    │           │       │                                           │
    │ L(boosted):       ████  [finishes, releases lock]             │
    │                       │                                       │
    │ H:                    ████████████████  runs immediately!     │
    │                                                               │
    │ M:                                    ████████  runs after H  │
    │                                                               │
    │ BOUNDED: H waits only for L's critical section, not M        │
    └───────────────────────────────────────────────────────────────┘

=============================================================================
SECTION 5: SCHEDULING POLICIES
=============================================================================

Linux scheduling policies (higher number = higher priority class):

    ┌────────────────────────────────────────────────────────────────┐
    │  Policy          │ Priority │ Behavior                        │
    ├──────────────────┼──────────┼─────────────────────────────────┤
    │  SCHED_DEADLINE  │ Highest  │ Earliest Deadline First (EDF)   │
    │                  │          │ Task specifies runtime, period, │
    │                  │          │ deadline. Kernel guarantees it.  │
    ├──────────────────┼──────────┼─────────────────────────────────┤
    │  SCHED_FIFO      │ 1-99     │ Fixed priority, NO time slice.  │
    │                  │          │ Runs until: blocks, yields, or  │
    │                  │          │ higher-prio task arrives.        │
    │                  │          │ HFT default for hot-path threads │
    ├──────────────────┼──────────┼─────────────────────────────────┤
    │  SCHED_RR        │ 1-99     │ Like FIFO but round-robin among │
    │                  │          │ same-priority tasks (100ms       │
    │                  │          │ default timeslice).              │
    ├──────────────────┼──────────┼─────────────────────────────────┤
    │  SCHED_OTHER     │ 0        │ CFS (default). Nice-based.      │
    │  (SCHED_NORMAL)  │          │ Fair sharing, dynamic priority.  │
    │                  │          │ Not suitable for RT workloads.   │
    ├──────────────────┼──────────┼─────────────────────────────────┤
    │  SCHED_BATCH     │ 0        │ Like OTHER but batch-optimized. │
    │  SCHED_IDLE      │ 0        │ Only runs when nothing else can.│
    └──────────────────┴──────────┴─────────────────────────────────┘

    SCHED_FIFO for HFT:
        - Pin trading thread to isolated CPU core
        - Set SCHED_FIFO priority 90+ (below watchdog at 99)
        - Thread never gets preempted by non-RT tasks
        - Guaranteed to run as long as no higher-prio RT task exists

=============================================================================
SECTION 6: cyclictest -- Measuring Worst-Case Latency
=============================================================================

cyclictest is THE standard tool for RT latency measurement.

    How it works:
    ┌──────────────────────────────────────────────────────────────┐
    │                                                              │
    │  1. Set timer to fire at T+interval                          │
    │  2. Sleep (nanosleep / clock_nanosleep)                      │
    │  3. Wake up at T+interval+jitter                             │
    │  4. Latency = actual_wakeup - expected_wakeup                │
    │  5. Record in histogram, repeat                              │
    │                                                              │
    │  Timer ──► Sleep ──► Wake ──► Measure ──► Record ──► Repeat  │
    │                        │                                     │
    │              Expected  │  Actual                              │
    │              wakeup    │  wakeup                              │
    │                ▼       │    ▼                                 │
    │  ──────────────┼───────┼────┼──────────► time                │
    │                │◄──────────►│                                 │
    │                   LATENCY                                    │
    │              (this is what we measure)                        │
    │                                                              │
    └──────────────────────────────────────────────────────────────┘

    Typical cyclictest invocation:
        cyclictest -m -S -p 90 -i 1000 -l 1000000

        -m      Lock memory (mlockall)
        -S      Standard SMP test (one thread per CPU)
        -p 90   SCHED_FIFO priority 90
        -i 1000 Interval: 1000us (1ms)
        -l 1000000  Loop count: 1 million iterations

    Results on stock kernel:
        Min:  2us   Avg: 5us   Max: 1,200us  (1.2ms worst case!)

    Results on PREEMPT_RT kernel (tuned):
        Min:  2us   Avg: 5us   Max: 28us     (bounded!)

=============================================================================
SECTION 7: KEY KERNEL CONFIG OPTIONS
=============================================================================

    CONFIG_PREEMPT_RT          Enable full RT preemption
    CONFIG_NO_HZ_FULL          Tickless kernel for isolated CPUs
                               (no timer interrupts on idle cores)
    CONFIG_RCU_NOCB_CPU        Offload RCU callbacks from isolated CPUs
    CONFIG_IRQ_FORCED_THREADING Force all IRQ handlers to be threaded
    CONFIG_CPU_ISOLATION        CPU isolation support (isolcpus=)
    CONFIG_HIGH_RES_TIMERS     High-resolution timer support

    RT Throttling:
        /proc/sys/kernel/sched_rt_runtime_us = 950000  (default)
        /proc/sys/kernel/sched_rt_period_us  = 1000000

        Meaning: RT tasks can use 950ms per 1000ms (95%).
        The 5% headroom prevents an RT bug from starving the system.
        HFT systems often set rt_runtime_us = -1 (disable throttling)
        because they WANT the RT task to monopolize the CPU.

=============================================================================
SECTION 8: INTERVIEW Q&A
=============================================================================

INTERVIEW: Q: "What does PREEMPT_RT do and why do HFT firms use it?"
A: PREEMPT_RT transforms the Linux kernel to be fully preemptible.
   Three key changes: (1) spinlocks become rt_mutexes that allow
   sleeping and preemption, (2) interrupt handlers run as schedulable
   kernel threads instead of hard IRQ context, (3) priority inheritance
   is built into the locking primitives. The result: worst-case latency
   drops from 1-10ms to 10-50us. HFT firms use it because they need
   bounded worst-case latency -- a single 10ms stall can mean a missed
   fill worth millions. The average doesn't matter; the tail does.

INTERVIEW: Q: "Explain priority inversion and how priority inheritance
              solves it."
A: Priority inversion occurs when a high-priority task H is blocked
   waiting for a lock held by low-priority task L, while medium-priority
   task M runs and preempts L. Now H is effectively waiting for M, even
   though H has higher priority -- the priority relationship is inverted.
   This is unbounded: M could run for arbitrary time. Priority inheritance
   solves this by temporarily boosting L's priority to match H's when H
   blocks on L's lock. This prevents M from preempting L, so L finishes
   its critical section quickly, releases the lock, and H can run. The
   wait is now bounded by L's critical section length, not by M's runtime.
   Real example: Mars Pathfinder 1997 -- priority inversion caused system
   resets until engineers uploaded a priority inheritance fix.

INTERVIEW: Q: "What is the difference between SCHED_FIFO and
              SCHED_DEADLINE?"
A: SCHED_FIFO: fixed static priority (1-99). Highest priority task runs
   until it blocks, yields, or is preempted by an even higher priority
   task. No time slicing -- a runnable SCHED_FIFO task starves all lower
   priority tasks. Simple, predictable, used by most HFT firms.
   SCHED_DEADLINE: based on Earliest Deadline First (EDF). Each task
   specifies a runtime budget, period, and deadline. The kernel guarantees
   the task gets its runtime within each period. SCHED_DEADLINE tasks
   always preempt SCHED_FIFO tasks. It provides stronger guarantees
   (admission control prevents overcommit) but is more complex to
   configure. In HFT, SCHED_FIFO is preferred for its simplicity when
   you control the entire machine and can manually partition work.

INTERVIEW: Q: "How do you measure worst-case latency on a Linux system?"
A: cyclictest is the standard tool. It runs a tight loop: set a timer,
   sleep, measure the difference between expected and actual wakeup time.
   Run it for hours under load to capture worst-case events. Key flags:
   -p 90 (SCHED_FIFO priority), -m (mlockall to prevent page faults),
   -S (one thread per CPU). What matters is the MAX value, not the average.
   On a tuned PREEMPT_RT system, MAX should be under 50us. On stock
   kernel, MAX can hit 1-10ms. Also use: ftrace for tracing latency
   sources, hwlatdetect for hardware-induced latencies (SMI interrupts),
   and stress-ng or hackbench to generate background load during testing.
"""

import os
import sys
import time
import platform
import threading
import struct
import ctypes
import subprocess
from collections import defaultdict

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates real-time Linux concepts using Python's threading
# and time.sleep. In production, you would use a PREEMPT_RT patched kernel,
# SCHED_FIFO via sched_setscheduler syscall, and cyclictest in C instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ---------------------------------------------------------------------------
# Helper: detect OS capabilities
# ---------------------------------------------------------------------------

IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"


def _has_sched_setscheduler():
    """Check if we have the os.sched_setscheduler function (Linux + Python 3.3+)."""
    return hasattr(os, "sched_setscheduler")


# ---------------------------------------------------------------------------
# Demo 1: Scheduling Policies
# ---------------------------------------------------------------------------

def demo_1_scheduling_policies():
    """
    Show available scheduling policies, get/set policy for current process
    (SCHED_OTHER vs SCHED_FIFO), and explain each policy.

    On Linux: uses os.sched_getscheduler() / os.sched_setscheduler()
    On macOS: displays info but cannot change policies (no POSIX sched API)
    """
    print("=" * 60)
    print("DEMO 1: Scheduling Policies")
    print("=" * 60)
    print()

    # Define policy info (these constants match Linux values)
    policies = {
        "SCHED_OTHER":    {"value": 0, "desc": "CFS default, nice-based, fair sharing"},
        "SCHED_FIFO":     {"value": 1, "desc": "Fixed priority, no timeslice, runs until yield/block"},
        "SCHED_RR":       {"value": 2, "desc": "Round-robin among same-priority, 100ms timeslice"},
        "SCHED_BATCH":    {"value": 3, "desc": "Batch processing, throughput-optimized"},
        "SCHED_IDLE":     {"value": 5, "desc": "Lowest priority, runs only when nothing else can"},
        "SCHED_DEADLINE": {"value": 6, "desc": "EDF: earliest deadline first, strongest guarantees"},
    }

    print("  Available Linux scheduling policies:")
    print("  " + "-" * 56)
    for name, info in policies.items():
        marker = ""
        if name == "SCHED_FIFO":
            marker = " <-- HFT hot-path"
        elif name == "SCHED_OTHER":
            marker = " <-- default"
        print(f"    {name:<17} (value={info['value']})  {info['desc']}{marker}")
    print()

    if _has_sched_setscheduler():
        pid = os.getpid()
        current_policy = os.sched_getscheduler(pid)
        policy_names = {v["value"]: k for k, v in policies.items()}
        current_name = policy_names.get(current_policy, f"UNKNOWN({current_policy})")

        print(f"  Current process PID:    {pid}")
        print(f"  Current policy:         {current_name} (value={current_policy})")

        # Get current priority
        param = os.sched_getparam(pid)
        print(f"  Current priority:       {param.sched_priority}")
        print()

        # Try to get priority range for SCHED_FIFO
        try:
            fifo_min = os.sched_get_priority_min(os.SCHED_FIFO)
            fifo_max = os.sched_get_priority_max(os.SCHED_FIFO)
            print(f"  SCHED_FIFO priority range: {fifo_min} - {fifo_max}")
            print(f"    HFT typically uses:      80-95 (below watchdog at 99)")
        except (OSError, AttributeError):
            pass

        # Try to set SCHED_FIFO (requires root)
        print()
        print("  Attempting to set SCHED_FIFO (requires root/CAP_SYS_NICE)...")
        try:
            os.sched_setscheduler(pid, os.SCHED_FIFO, os.sched_param(50))
            new_policy = os.sched_getscheduler(pid)
            new_name = policy_names.get(new_policy, f"UNKNOWN({new_policy})")
            print(f"  SUCCESS: Policy changed to {new_name}")
            new_param = os.sched_getparam(pid)
            print(f"  New priority: {new_param.sched_priority}")

            # Restore to SCHED_OTHER
            os.sched_setscheduler(pid, os.SCHED_OTHER, os.sched_param(0))
            print("  Restored to SCHED_OTHER.")
        except PermissionError:
            print("  EPERM: Need root or CAP_SYS_NICE capability.")
            print("  Run with: sudo python3 day_67_realtime_linux.py")
            print("  Or grant: sudo setcap cap_sys_nice+ep $(which python3)")
        except OSError as e:
            print(f"  OS Error: {e}")

    else:
        print("  [macOS/non-Linux] os.sched_setscheduler() not available.")
        print("  On macOS, scheduling is managed through Mach thread policies.")
        print("  The POSIX sched_* API is not exposed in Python on macOS.")
        print()
        print("  On a Linux system, you would see:")
        print("    Current policy: SCHED_OTHER (value=0)")
        print("    Current priority: 0")
        print("    SCHED_FIFO range: 1-99")

    print()
    print("  HFT SETUP (Linux with root):")
    print("    os.sched_setscheduler(pid, SCHED_FIFO, sched_param(90))")
    print("    Pin to isolated core:  os.sched_setaffinity(pid, {3})")
    print("    Lock memory:           libc.mlockall(MCL_CURRENT | MCL_FUTURE)")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Priority Inversion Simulation
# ---------------------------------------------------------------------------

def demo_2_priority_inversion():
    """
    Simulate priority inversion with three threads:
    - Low priority:  Holds a lock and does work
    - Medium priority: CPU-bound, preempts Low
    - High priority: Needs the lock that Low holds

    Demonstrates: H is blocked by L, but M preempts L, so H
    effectively waits for M -- priority inversion!

    Then shows how priority inheritance (conceptual) fixes it.
    """
    print("=" * 60)
    print("DEMO 2: Priority Inversion Simulation")
    print("=" * 60)
    print()

    lock = threading.Lock()
    events = []  # Collect (timestamp, thread, event) tuples
    start_time = time.perf_counter()
    barrier = threading.Barrier(3)  # Synchronize thread start

    def timestamp():
        return time.perf_counter() - start_time

    def low_priority_task():
        """Acquires lock, does slow work. Can be preempted by Medium."""
        barrier.wait()
        lock.acquire()
        events.append((timestamp(), "LOW ", "acquired lock"))

        # Simulate work while holding the lock
        # In real scenario, M preempts L here because L has low priority
        deadline = time.perf_counter() + 0.05  # 50ms of work
        while time.perf_counter() < deadline:
            pass  # Simulate CPU work

        events.append((timestamp(), "LOW ", "releasing lock"))
        lock.release()
        events.append((timestamp(), "LOW ", "done"))

    def medium_priority_task():
        """CPU-bound work. In a real RT system, this preempts Low."""
        barrier.wait()
        # Small delay to ensure Low has the lock
        time.sleep(0.005)

        events.append((timestamp(), "MED ", "started CPU-bound work"))
        # Simulate CPU-bound work that preempts Low
        # In real RT: Medium (higher prio than Low) would preempt Low
        # This extends the time Low holds the lock!
        deadline = time.perf_counter() + 0.04  # 40ms of work
        while time.perf_counter() < deadline:
            pass  # Burn CPU

        events.append((timestamp(), "MED ", "finished CPU work"))

    def high_priority_task():
        """Needs the lock. Blocked until Low releases it."""
        barrier.wait()
        # Small delay to ensure Low has the lock
        time.sleep(0.010)

        events.append((timestamp(), "HIGH", "wants lock -- BLOCKED"))
        wait_start = time.perf_counter()
        lock.acquire()
        wait_time = time.perf_counter() - wait_start
        events.append((timestamp(), "HIGH", f"got lock after {wait_time*1000:.1f}ms"))
        lock.release()
        events.append((timestamp(), "HIGH", "done"))

    # --- Run the scenario ---
    print("  Scenario: Priority Inversion (without inheritance)")
    print("  " + "-" * 56)
    print("  LOW  = holds lock, does slow work")
    print("  MED  = CPU-bound, preempts LOW (no lock needed)")
    print("  HIGH = needs the lock that LOW holds")
    print()

    threads = [
        threading.Thread(target=low_priority_task, name="Low"),
        threading.Thread(target=medium_priority_task, name="Med"),
        threading.Thread(target=high_priority_task, name="High"),
    ]

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Sort and display events
    events.sort(key=lambda x: x[0])
    print("  Timeline:")
    for ts, thread, event in events:
        print(f"    [{ts*1000:7.1f}ms] {thread}: {event}")

    print()
    print("  Analysis:")
    print("    HIGH had to wait not just for LOW's critical section,")
    print("    but also for MEDIUM's CPU work (which preempted LOW).")
    print("    This is PRIORITY INVERSION: HIGH effectively waits for MEDIUM.")
    print()
    print("  With priority inheritance (PREEMPT_RT / FUTEX_LOCK_PI):")
    print("    When HIGH blocks on LOW's lock, kernel boosts LOW to HIGH's")
    print("    priority. Now MEDIUM cannot preempt LOW. LOW finishes its")
    print("    critical section quickly, releases the lock, and HIGH runs.")
    print("    Wait time is bounded by LOW's critical section length ONLY.")
    print()


# ---------------------------------------------------------------------------
# Demo 3: cyclictest Simulation
# ---------------------------------------------------------------------------

def demo_3_cyclictest_simulation():
    """
    Simulate cyclictest-like measurement: tight loop measuring wake-up
    latency, then report a histogram of results.

    cyclictest measures: set a timer -> sleep -> measure actual vs expected
    wakeup time. The difference is the scheduling/wakeup latency.
    """
    print("=" * 60)
    print("DEMO 3: cyclictest-Style Latency Measurement")
    print("=" * 60)
    print()

    interval_us = 1000  # 1ms target interval
    iterations = 5000
    latencies_us = []

    print(f"  Measuring wakeup latency over {iterations} iterations...")
    print(f"  Target interval: {interval_us}us ({interval_us/1000:.1f}ms)")
    print(f"  (Simulates: cyclictest -i {interval_us} -l {iterations})")
    print()

    interval_s = interval_us / 1_000_000.0

    # Warmup -- let the scheduler settle
    for _ in range(100):
        expected = time.perf_counter() + interval_s
        time.sleep(interval_s)
        _ = time.perf_counter()

    # Actual measurement
    for i in range(iterations):
        expected_wakeup = time.perf_counter() + interval_s
        time.sleep(interval_s)
        actual_wakeup = time.perf_counter()
        latency_us = (actual_wakeup - expected_wakeup) * 1_000_000
        # Latency should be >= 0 (we always wake up late, never early)
        latencies_us.append(max(0, latency_us))

    # Statistics
    latencies_us.sort()
    min_lat = latencies_us[0]
    max_lat = latencies_us[-1]
    avg_lat = sum(latencies_us) / len(latencies_us)
    median_lat = latencies_us[len(latencies_us) // 2]
    p99_lat = latencies_us[int(len(latencies_us) * 0.99)]
    p999_lat = latencies_us[int(len(latencies_us) * 0.999)]

    print(f"  Results ({iterations} samples):")
    print(f"  " + "-" * 40)
    print(f"    Min:     {min_lat:8.1f} us")
    print(f"    Avg:     {avg_lat:8.1f} us")
    print(f"    Median:  {median_lat:8.1f} us")
    print(f"    P99:     {p99_lat:8.1f} us")
    print(f"    P99.9:   {p999_lat:8.1f} us")
    print(f"    Max:     {max_lat:8.1f} us")
    print()

    # Histogram
    # Define buckets (in microseconds)
    buckets = [0, 10, 25, 50, 100, 200, 500, 1000, 2000, 5000, 10000]
    bucket_counts = [0] * (len(buckets))  # last bucket is overflow

    for lat in latencies_us:
        placed = False
        for j in range(len(buckets) - 1):
            if lat < buckets[j + 1]:
                bucket_counts[j] += 1
                placed = True
                break
        if not placed:
            bucket_counts[-1] += 1

    print("  Latency Histogram:")
    print("  " + "-" * 50)
    max_count = max(bucket_counts) if max(bucket_counts) > 0 else 1
    for j in range(len(buckets)):
        if j < len(buckets) - 1:
            label = f"  {buckets[j]:>5}-{buckets[j+1]:>5}us"
        else:
            label = f"  {buckets[j]:>5}us+   "
        count = bucket_counts[j]
        bar_len = int(40 * count / max_count) if max_count > 0 else 0
        bar = "#" * bar_len
        pct = 100.0 * count / iterations
        if count > 0:
            print(f"  {label}: {bar:<40} {count:>5} ({pct:5.1f}%)")

    print()
    print("  Interpretation:")
    if max_lat > 1000:
        print(f"    MAX latency {max_lat:.0f}us -- this is a STOCK KERNEL result.")
        print(f"    On PREEMPT_RT with tuning, MAX should be < 50us.")
    elif max_lat > 100:
        print(f"    MAX latency {max_lat:.0f}us -- moderate, typical of desktop kernel.")
    else:
        print(f"    MAX latency {max_lat:.0f}us -- excellent! Either RT kernel or low load.")
    print(f"    HFT cares about MAX, not AVG. One {max_lat:.0f}us stall = missed fill.")
    print()
    print("  Note: Python's time.sleep() adds overhead vs C cyclictest.")
    print("  Real cyclictest uses clock_nanosleep() for nanosecond precision.")
    print()


# ---------------------------------------------------------------------------
# Demo 4: RT Kernel Detection and Configuration
# ---------------------------------------------------------------------------

def demo_4_rt_kernel_check():
    """
    Check if running on an RT kernel, display relevant kernel config,
    and check RT throttling settings.
    """
    print("=" * 60)
    print("DEMO 4: RT Kernel Detection & Configuration")
    print("=" * 60)
    print()

    # 1. Check kernel version for PREEMPT_RT
    uname = platform.uname()
    kernel_release = uname.release
    kernel_version = uname.version

    print(f"  System:          {uname.system}")
    print(f"  Kernel release:  {kernel_release}")
    print(f"  Kernel version:  {kernel_version}")
    print()

    is_rt = False
    if IS_LINUX:
        # Check for PREEMPT_RT in kernel version string
        if "PREEMPT_RT" in kernel_version or "PREEMPT_RT" in kernel_release:
            is_rt = True
            print("  >>> PREEMPT_RT DETECTED! This is a real-time kernel. <<<")
        elif "PREEMPT" in kernel_version:
            print("  CONFIG_PREEMPT detected (desktop preemption, NOT full RT).")
            print("  This gives better latency than PREEMPT_NONE but is not RT.")
        else:
            print("  Standard kernel (PREEMPT_NONE or PREEMPT_VOLUNTARY).")
            print("  Not suitable for hard real-time / HFT workloads.")
        print()

        # 2. Check /sys/kernel/realtime
        rt_file = "/sys/kernel/realtime"
        try:
            with open(rt_file) as f:
                rt_val = f.read().strip()
                print(f"  {rt_file}: {rt_val}")
                if rt_val == "1":
                    is_rt = True
                    print("  Confirmed: running on a real-time kernel.")
        except FileNotFoundError:
            print(f"  {rt_file}: not present (not an RT kernel or older kernel)")
        except PermissionError:
            print(f"  {rt_file}: permission denied")
        print()

        # 3. Check kernel config for RT options
        config_paths = [
            f"/boot/config-{kernel_release}",
            "/proc/config.gz",
        ]
        print("  Checking kernel config for RT-relevant options:")
        rt_configs = [
            "CONFIG_PREEMPT_RT",
            "CONFIG_PREEMPT_RT_FULL",
            "CONFIG_PREEMPT",
            "CONFIG_NO_HZ_FULL",
            "CONFIG_RCU_NOCB_CPU",
            "CONFIG_IRQ_FORCED_THREADING",
            "CONFIG_CPU_ISOLATION",
            "CONFIG_HIGH_RES_TIMERS",
        ]

        config_found = False
        for config_path in config_paths:
            try:
                if config_path.endswith(".gz"):
                    import gzip
                    with gzip.open(config_path, "rt") as f:
                        config_text = f.read()
                else:
                    with open(config_path) as f:
                        config_text = f.read()

                config_found = True
                print(f"  Config source: {config_path}")
                print()
                for opt in rt_configs:
                    # Search for CONFIG_X=y or # CONFIG_X is not set
                    found = False
                    for line in config_text.splitlines():
                        if line.startswith(opt + "="):
                            val = line.split("=", 1)[1]
                            status = "ENABLED" if val == "y" else f"={val}"
                            print(f"    {opt:<35} {status}")
                            found = True
                            break
                        elif f"# {opt} is not set" in line:
                            print(f"    {opt:<35} not set")
                            found = True
                            break
                    if not found:
                        print(f"    {opt:<35} (not found in config)")
                break  # Use first config found
            except (FileNotFoundError, PermissionError):
                continue

        if not config_found:
            print("    No kernel config found. Typical locations:")
            print(f"      /boot/config-{kernel_release}")
            print("      /proc/config.gz (needs CONFIG_IKCONFIG_PROC)")
        print()

        # 4. Check RT throttling
        print("  RT Throttling settings:")
        rt_runtime_path = "/proc/sys/kernel/sched_rt_runtime_us"
        rt_period_path = "/proc/sys/kernel/sched_rt_period_us"

        for path, name in [(rt_runtime_path, "rt_runtime_us"),
                           (rt_period_path, "rt_period_us")]:
            try:
                with open(path) as f:
                    val = f.read().strip()
                    print(f"    {name}: {val}")
                    if name == "rt_runtime_us":
                        if val == "-1":
                            print("      (Throttling DISABLED -- RT tasks can use 100% CPU)")
                        else:
                            runtime = int(val)
                            period_val = 1000000  # default
                            try:
                                with open(rt_period_path) as pf:
                                    period_val = int(pf.read().strip())
                            except (FileNotFoundError, ValueError):
                                pass
                            pct = 100.0 * runtime / period_val if period_val else 0
                            print(f"      (RT tasks can use {pct:.0f}% of CPU time)")
                            print(f"      HFT: set to -1 to disable, or leave for safety)")
            except FileNotFoundError:
                print(f"    {name}: not available (not Linux or no procfs)")
            except PermissionError:
                print(f"    {name}: permission denied")

    elif IS_MACOS:
        print("  macOS does not use the Linux scheduling model.")
        print("  macOS equivalents:")
        print("    - Thread QoS classes (UserInteractive, UserInitiated, etc.)")
        print("    - Mach thread policies (time constraint, precedence)")
        print("    - No PREEMPT_RT equivalent -- macOS is not a real-time OS")
        print()
        print("  Checking macOS kernel preemption:")
        try:
            result = subprocess.run(
                ["sysctl", "kern.version"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                print(f"    {result.stdout.strip()}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("    sysctl not available")

    else:
        print(f"  Platform {uname.system} -- unable to check RT configuration.")

    print()
    print("  HFT RT kernel setup checklist:")
    print("    1. Install PREEMPT_RT patched kernel")
    print("    2. Boot params: isolcpus=2,3 nohz_full=2,3 rcu_nocbs=2,3")
    print("    3. Set RT throttling: echo -1 > /proc/sys/kernel/sched_rt_runtime_us")
    print("    4. Disable irqbalance, pin IRQs away from trading cores")
    print("    5. Disable CPU frequency scaling: cpufreq governor = performance")
    print("    6. Disable C-states deeper than C1")
    print("    7. Validate with cyclictest under load")
    print()


# ---------------------------------------------------------------------------
# Demo 5: Preemption / Scheduling Latency Measurement
# ---------------------------------------------------------------------------

def demo_5_preemption_latency():
    """
    Measure preemption latency: how long a thread waits to be scheduled
    after being woken up by another thread.

    Thread A (waker):  signals Thread B at a precise time
    Thread B (waiter): measures time between signal and actual execution

    This measures the core scheduling latency -- how fast the kernel
    schedules a ready thread onto a CPU.
    """
    print("=" * 60)
    print("DEMO 5: Thread Scheduling / Preemption Latency")
    print("=" * 60)
    print()

    iterations = 2000
    latencies_us = []
    event = threading.Event()
    wakeup_time = [0.0]  # Shared timestamp from waker

    ready_event = threading.Event()  # Signal that waiter is ready

    def waiter_thread():
        """Wait for event, measure time since it was set."""
        for _ in range(iterations):
            ready_event.set()       # Tell waker we're ready
            event.wait()            # Block until woken
            actual = time.perf_counter()
            lat = (actual - wakeup_time[0]) * 1_000_000  # us
            latencies_us.append(max(0, lat))
            event.clear()

    def waker_thread():
        """Wake the waiter and record the exact wakeup time."""
        for _ in range(iterations):
            ready_event.wait()  # Wait until waiter is blocked
            ready_event.clear()
            time.sleep(0.0005)  # Small delay to ensure waiter is in wait()
            wakeup_time[0] = time.perf_counter()
            event.set()         # Wake the waiter
            time.sleep(0.0001)  # Give waiter time to process

    print(f"  Measuring thread wakeup latency over {iterations} iterations...")
    print(f"  (Time from event.set() to waiter actually running)")
    print()

    waiter = threading.Thread(target=waiter_thread)
    waker = threading.Thread(target=waker_thread)

    waiter.start()
    waker.start()
    waiter.join()
    waker.join()

    if not latencies_us:
        print("  No measurements collected.")
        return

    # Statistics
    latencies_us.sort()
    min_lat = latencies_us[0]
    max_lat = latencies_us[-1]
    avg_lat = sum(latencies_us) / len(latencies_us)
    p50 = latencies_us[len(latencies_us) // 2]
    p99 = latencies_us[int(len(latencies_us) * 0.99)]
    p999 = latencies_us[int(len(latencies_us) * 0.999)]

    print(f"  Thread Wakeup Latency ({len(latencies_us)} samples):")
    print(f"  " + "-" * 40)
    print(f"    Min:     {min_lat:8.1f} us")
    print(f"    Avg:     {avg_lat:8.1f} us")
    print(f"    P50:     {p50:8.1f} us")
    print(f"    P99:     {p99:8.1f} us")
    print(f"    P99.9:   {p999:8.1f} us")
    print(f"    Max:     {max_lat:8.1f} us")
    print()

    # Simple ASCII histogram (compact)
    buckets = [0, 5, 10, 25, 50, 100, 250, 500, 1000]
    bucket_counts = [0] * len(buckets)

    for lat in latencies_us:
        placed = False
        for j in range(len(buckets) - 1):
            if lat < buckets[j + 1]:
                bucket_counts[j] += 1
                placed = True
                break
        if not placed:
            bucket_counts[-1] += 1

    max_count = max(bucket_counts) if max(bucket_counts) > 0 else 1
    print("  Wakeup Latency Distribution:")
    for j in range(len(buckets)):
        if j < len(buckets) - 1:
            label = f"{buckets[j]:>5}-{buckets[j+1]:>5}us"
        else:
            label = f"{buckets[j]:>5}us+   "
        count = bucket_counts[j]
        bar_len = int(35 * count / max_count) if max_count > 0 else 0
        bar = "#" * bar_len
        if count > 0:
            print(f"    {label}: {bar:<35} {count:>5}")

    print()
    print("  What this measures:")
    print("    Scheduler latency: time from event.set() to waiter thread running.")
    print("    Includes: kernel wakeup, scheduler decision, context switch.")
    print("    Does NOT include: interrupt latency (handled in kernel).")
    print()
    print("  Expected ranges:")
    print("    PREEMPT_RT + isolated CPU:   5-20us (worst case)")
    print("    Stock kernel, idle system:   10-100us")
    print("    Stock kernel, loaded system: 100us-10ms (the problem!)")
    print()


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    """Print key takeaways from this module."""
    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. REAL-TIME means BOUNDED WORST-CASE, not faster average.
       A system with 5us avg and 10ms max is NOT real-time.
       A system with 10us avg and 50us max IS real-time.

    2. PREEMPT_RT transforms Linux: spinlocks become rt_mutexes,
       IRQ handlers become schedulable threads, everything is
       preemptible. Worst-case drops from ms to tens of us.

    3. PRIORITY INVERSION is the classic RT bug: high-prio task
       blocked by low-prio task that's preempted by medium-prio.
       Fix: priority inheritance (boost lock holder's priority).
       Real-world: Mars Pathfinder 1997.

    4. SCHED_FIFO is the HFT default: fixed priority, no timeslice,
       deterministic. Pin to isolated CPU, priority 80-95.
       SCHED_DEADLINE provides stronger guarantees via EDF but
       is more complex to configure.

    5. cyclictest measures what matters: WORST-CASE wakeup latency.
       Run for hours under load. MAX must be < 50us for RT.
       Average is irrelevant -- one outlier = one missed trade.

    6. RT KERNEL IS NECESSARY BUT NOT SUFFICIENT. Also need:
       - CPU isolation (isolcpus, nohz_full, rcu_nocbs)
       - IRQ affinity (pin away from trading cores)
       - mlockall() (prevent page faults)
       - Performance governor (no frequency scaling)
       - Disable deep C-states
       - RT throttling disabled or tuned

    7. COST OF RT: ~5-10% throughput loss. You trade throughput
       for determinism. HFT gladly makes this trade because
       one worst-case stall costs more than the throughput loss.
    """)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("*  Day 67: Real-Time Linux                                  *")
    print("*  Bounded Worst-Case Latency for HFT                      *")
    print("*" * 60)
    print()

    demo_1_scheduling_policies()
    demo_2_priority_inversion()
    demo_3_cyclictest_simulation()
    demo_4_rt_kernel_check()
    demo_5_preemption_latency()
    print_takeaways()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux Foundation Real-Time Linux project (PREEMPT_RT) — bounded
#   worst-case latency, cyclictest, and rt-tests.
#   https://wiki.linuxfoundation.org/realtime/start
# - Jonathan Corbet, "The Realtime Preemption End Game — for Real This
#   Time" (LWN, 2024) — how PREEMPT_RT finally reached the mainline kernel.
#   https://lwn.net/Articles/989212/
# - sched(7) — SCHED_FIFO / SCHED_RR / SCHED_DEADLINE policies and the
#   sched_rt_runtime_us throttle that protects the hot path.
#   https://man7.org/linux/man-pages/man7/sched.7.html
# =============================================================================
