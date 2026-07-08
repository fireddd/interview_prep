"""
==============================================================================
DAY 9: SCHEDULING FUNDAMENTALS
==============================================================================
Operating Systems Learning Path - Phase 2: CPU Scheduling
Target: HFT Firm Interviews (HRT, Jane Street, Jump Trading, Citadel)

==============================================================================
1. WHAT IS CPU SCHEDULING
==============================================================================

CPU scheduling is the mechanism by which the OS decides which ready process
(or thread) gets to execute on a CPU core next. In a multiprogrammed system,
multiple processes compete for a finite number of CPU cores, so the scheduler
must arbitrate access.

Two key components:

  SCHEDULER (Long-term / Short-term)
    - The policy module that DECIDES which process runs next.
    - Long-term scheduler: controls degree of multiprogramming (which
      processes are admitted to the ready queue). Rarely relevant on modern
      desktop/server OS but matters in embedded/RTOS.
    - Short-term scheduler (CPU scheduler): selects among ready processes
      the one that gets the CPU next. Runs very frequently (every few ms).

  DISPATCHER
    - The mechanism module that PERFORMS the context switch.
    - Saves the state (registers, PC, stack pointer) of the current process.
    - Loads the state of the selected process.
    - Switches to user mode and jumps to the proper location.
    - Dispatch latency = time the dispatcher takes to stop one process and
      start another. This is pure overhead -- typically 1-10 microseconds
      on modern hardware, but can spike with cache/TLB pollution.

  Conceptual flow:

    Process A running
         |
         v
    [Timer interrupt / syscall / I/O completion]
         |
         v
    Kernel mode entered
         |
         v
    SCHEDULER: pick next process (e.g., Process B)
         |
         v
    DISPATCHER: save A's state, load B's state
         |
         v
    Process B running

==============================================================================
2. PREEMPTIVE VS COOPERATIVE SCHEDULING
==============================================================================

COOPERATIVE (Non-preemptive) scheduling:
  - A running process keeps the CPU until it VOLUNTARILY yields, blocks on
    I/O, or terminates.
  - Used in: Classic Mac OS (pre-OS X), Windows 3.1, some embedded RTOS,
    coroutine/green-thread runtimes (asyncio, Go goroutines at yield points).
  - Advantage: no involuntary context switches, simpler kernel.
  - Disadvantage: a misbehaving process can starve all others; no guaranteed
    responsiveness.

PREEMPTIVE scheduling:
  - The OS can forcibly remove a running process via a hardware timer
    interrupt (the "tick"), even if the process has not yielded.
  - Used in: All modern general-purpose OS (Linux, macOS, Windows NT+).
  - Advantage: guarantees fairness and responsiveness; prevents starvation.
  - Disadvantage: introduces involuntary context switches that pollute
    caches, TLBs, and branch predictors -- a major concern for HFT.

  COOPERATIVE TIMELINE:
  +-----------+-------------------+--------+-----------+
  |  Proc A   |      Proc B       | Proc C |  Proc A   |
  |  (runs    |  (A yields,       | (B     |  (C       |
  |  until    |   B starts)       |  yields)|  yields)  |
  |  yield)   |                   |        |           |
  +-----------+-------------------+--------+-----------+
  t=0        t=5                 t=18     t=22        t=30
              ^                    ^        ^
              A yields             B yields C yields

  PREEMPTIVE TIMELINE (quantum = 4ms):
  +----+----+----+----+----+----+----+----+
  |  A |  B |  C |  A |  B |  C |  A |  B |
  +----+----+----+----+----+----+----+----+
  t=0  t=4  t=8  t=12 t=16 t=20 t=24 t=28
       ^    ^    ^    ^    ^    ^    ^
       Timer interrupts force context switches

Why modern OS use preemptive scheduling:
  - No single process can monopolize the CPU.
  - The system remains responsive even if a process enters an infinite loop.
  - Essential for multi-user systems and real-time guarantees.

==============================================================================
3. TIME SLICES AND QUANTUM
==============================================================================

A TIME QUANTUM (or time slice) is the maximum continuous CPU time a process
is allowed before the scheduler preempts it.

Typical values:
  - Linux CFS: targets 6ms "ideal" latency per runnable task (not a fixed
    quantum; the slice is computed as sched_latency / nr_running).
  - Linux EEVDF (6.6+): similar dynamic computation based on virtual
    deadlines and eligibility.
  - Windows: 15.6ms default tick (can be lowered to 0.5ms with
    timeBeginPeriod or NtSetTimerResolution).
  - macOS (XNU/Mach): 10ms default quantum for standard threads.
  - RTOS: can be as low as 100 microseconds.

Trade-off:

  SMALL QUANTUM (e.g., 1ms):
    + Better responsiveness (interactive tasks get CPU quickly)
    + Better fairness among many processes
    - More context switches -> more overhead (cache thrashing, dispatch cost)
    - Lower throughput for CPU-bound workloads

  LARGE QUANTUM (e.g., 100ms):
    + Fewer context switches -> higher throughput for CPU-bound tasks
    + Less dispatch overhead
    - Worse responsiveness (interactive lag)
    - Processes may appear to "stutter"

  Rule of thumb: quantum should be large compared to context switch time
  (typically 1-10 us), but small enough that interactive users don't
  notice delays. 1-10ms is the modern sweet spot.

==============================================================================
4. CPU-BOUND VS I/O-BOUND PROCESSES
==============================================================================

CPU-BOUND: spends most time computing, rarely blocks on I/O.
  Examples: matrix multiplication, video encoding, Monte Carlo simulation,
            HFT strategy backtesting, order book reconstruction.
  Burst pattern:
    CPU [========================================] I/O [=] CPU [====...

I/O-BOUND: spends most time waiting for I/O, short CPU bursts.
  Examples: web server, database with disk reads, interactive shell,
            market data feed handler (waiting on network).
  Burst pattern:
    CPU [==] I/O [===========] CPU [==] I/O [==========] CPU [==] ...

  CPU BURST vs I/O BURST PATTERN:
  ---------------------------------------------------------------
  CPU-bound process:
    |################|.|################|.|################|
     long CPU burst  IO  long CPU burst  IO  long CPU burst

  I/O-bound process:
    |##|.........|##|.........|##|.........|##|.........|##|
     CPU  I/O     CPU  I/O     CPU  I/O     CPU  I/O   CPU
  ---------------------------------------------------------------

How the scheduler should treat each:
  - I/O-bound processes should get HIGHER priority because they release
    the CPU quickly and keep I/O devices busy. Penalizing them causes I/O
    device underutilization.
  - CPU-bound processes should get LOWER priority but LONGER quanta.
  - Linux CFS achieves this implicitly: I/O-bound tasks accumulate less
    vruntime (virtual runtime) while sleeping, so they get prioritized
    when they wake up.

==============================================================================
5. SCHEDULING CRITERIA
==============================================================================

  THROUGHPUT = number of processes completed per unit time
    Formula: throughput = n_completed / total_time

  TURNAROUND TIME = total time from submission to completion
    Formula: turnaround = completion_time - arrival_time
    Includes: waiting time + execution time + I/O time

  WAITING TIME = total time spent in the ready queue (not executing)
    Formula: waiting = turnaround_time - burst_time
    (For multi-queue scenarios, sum of all ready-queue waits)

  RESPONSE TIME = time from submission to FIRST response (first CPU burst)
    Formula: response = first_run_time - arrival_time
    Critical for interactive and latency-sensitive systems.

  FAIRNESS = all comparable processes should receive equitable CPU time
    Jain's fairness index: J = (sum(xi))^2 / (n * sum(xi^2))
    Where xi is CPU time allocated to process i. J=1 is perfectly fair.

  Goals often conflict:
    - Maximizing throughput may hurt response time.
    - Perfect fairness may reduce throughput (too many context switches).
    - HFT cares most about response time and PREDICTABILITY of response time
      (low jitter), often at the expense of fairness.

==============================================================================
6. HFT PERSPECTIVE
==============================================================================

In HFT, every microsecond of latency can translate to missed fills or
adverse selection. Scheduling directly impacts tail latency:

  WHY PREEMPTION CAUSES LATENCY SPIKES:
    - Your hot-path thread (e.g., market data handler -> strategy ->
      order sender) gets preempted mid-computation.
    - Context switch evicts hot data from L1/L2 cache and TLB entries.
    - When your thread resumes, it faces a "cold" cache -- cache misses
      add 10-100+ microseconds of recovery time.
    - The preemption itself (save/restore registers, kernel bookkeeping)
      adds 1-10 microseconds.
    - Combined, a single preemption can cause a 50-200 microsecond spike
      on a path that normally takes 2-5 microseconds.

  WHAT HFT FIRMS DO:
    - CPU isolation (isolcpus, cpuset): dedicate cores exclusively to
      trading threads so the scheduler never puts other work there.
    - SCHED_FIFO / SCHED_RR: real-time scheduling policies where your
      thread runs until it blocks -- no preemption by normal tasks.
    - Tickless kernel (nohz_full): disable the timer tick on isolated
      cores so there are ZERO involuntary interrupts.
    - IRQ affinity: steer hardware interrupts away from trading cores.
    - Busy-polling: never block on I/O; spin-wait for network data to
      avoid the scheduler entirely.
    - The goal: make scheduling DETERMINISTIC. The trading thread runs
      uninterrupted until it explicitly yields.

==============================================================================
INTERVIEW Q&A
==============================================================================

Q: What's the difference between preemptive and cooperative scheduling?
A: In cooperative scheduling, a running process keeps the CPU until it
   voluntarily yields (via a syscall, yield, or termination). In preemptive
   scheduling, the OS uses a hardware timer interrupt to forcibly remove a
   running process after its time quantum expires. Modern OS all use
   preemptive scheduling because it prevents a single misbehaving process
   from monopolizing the CPU and guarantees responsiveness. However,
   cooperative scheduling still appears in user-space runtimes (asyncio,
   Go goroutines) and some embedded RTOS where determinism matters more
   than protection.

Q: How does time quantum size affect system performance?
A: A smaller quantum gives better responsiveness and fairness (each process
   gets the CPU more frequently), but increases context switch overhead --
   more cache/TLB pollution and more dispatch cycles. A larger quantum
   improves throughput for CPU-bound tasks (fewer interruptions) but
   degrades interactive responsiveness. Linux CFS uses a dynamic approach:
   the "ideal latency" (sysctl sched_latency_ns, default ~6ms) is divided
   by the number of runnable tasks, so each task's slice shrinks as load
   increases, with a floor (sched_min_granularity_ns, ~0.75ms) to bound
   context switch overhead.

Q: Why do HFT systems care about scheduling?
A: HFT systems need deterministic, sub-microsecond latency on critical
   paths. OS preemption causes latency spikes because: (1) the context
   switch itself costs 1-10us, (2) the evicted cache/TLB state costs
   10-100+ us to rebuild. A single preemption can turn a 3us hot path
   into a 150us cold path. HFT firms mitigate this with CPU isolation
   (isolcpus/cpusets), real-time scheduling (SCHED_FIFO), tickless
   kernels (nohz_full), and IRQ steering -- effectively bypassing the
   general-purpose scheduler for latency-critical threads.

Q: What's the difference between turnaround time and response time?
A: Turnaround time is the total elapsed time from process arrival to
   completion (turnaround = completion - arrival). It includes all
   waiting, execution, and I/O time. Response time is the elapsed time
   from arrival to the FIRST time the process gets the CPU (response =
   first_run - arrival). For interactive systems and HFT, response time
   is the more critical metric because users/traders care about how
   quickly the system REACTS, not just when it finishes. A process could
   have excellent response time but poor turnaround time if it has many
   I/O waits after its first CPU burst.

Q: What is dispatch latency and why does it matter?
A: Dispatch latency is the time the dispatcher takes to stop the
   currently running process (save its context) and start the next
   selected process (restore its context). It is pure overhead -- no
   useful work happens during dispatch. On modern hardware it is
   typically 1-10 microseconds, but can spike with large register
   files (AVX-512 state is ~2KB), NUMA memory access, or TLB shootdowns.
   In HFT, dispatch latency directly adds to worst-case latency of the
   trading hot path.

==============================================================================
"""

import os
import sys
import time
import math
import signal
import platform
import threading
import multiprocessing
from collections import namedtuple


# ---------------------------------------------------------------------------
# DEMO 1: Cooperative vs Preemptive Scheduling Simulation
# ---------------------------------------------------------------------------

def demo_1():
    """Simulate cooperative vs preemptive scheduling with threads."""
    print("=" * 60)
    print("DEMO 1: COOPERATIVE VS PREEMPTIVE SCHEDULING SIMULATION")
    print("=" * 60)

    results_coop = []
    results_preempt = []

    def cpu_work(duration_ms):
        """Burn CPU for approximately duration_ms milliseconds."""
        end = time.perf_counter() + duration_ms / 1000.0
        total = 0
        while time.perf_counter() < end:
            total += 1
        return total

    # --- Cooperative simulation ---
    # Threads voluntarily yield (sleep) after small chunks.
    def cooperative_task(task_id, total_work_ms, yield_interval_ms, log):
        start = time.perf_counter()
        remaining = total_work_ms
        while remaining > 0:
            chunk = min(yield_interval_ms, remaining)
            cpu_work(chunk)
            remaining -= chunk
            if remaining > 0:
                time.sleep(0.0001)  # Voluntary yield
        elapsed = (time.perf_counter() - start) * 1000
        log.append((task_id, elapsed))

    # --- Preemptive simulation ---
    # Threads run their full burst without yielding; the OS preempts them
    # naturally via its scheduler.
    def preemptive_task(task_id, total_work_ms, log):
        start = time.perf_counter()
        cpu_work(total_work_ms)
        elapsed = (time.perf_counter() - start) * 1000
        log.append((task_id, elapsed))

    tasks_work_ms = [30, 20, 25]  # Work per task in ms
    yield_interval = 5  # Cooperative yield every 5ms

    print(f"\n  Simulating {len(tasks_work_ms)} tasks with work = {tasks_work_ms} ms")
    print(f"  Cooperative yield interval: {yield_interval} ms")

    # Run cooperative
    coop_start = time.perf_counter()
    threads = []
    for i, w in enumerate(tasks_work_ms):
        t = threading.Thread(target=cooperative_task,
                             args=(i, w, yield_interval, results_coop))
        threads.append(t)
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    coop_total = (time.perf_counter() - coop_start) * 1000

    # Run preemptive (OS-scheduled threads, no voluntary yields)
    preempt_start = time.perf_counter()
    threads = []
    for i, w in enumerate(tasks_work_ms):
        t = threading.Thread(target=preemptive_task,
                             args=(i, w, results_preempt))
        threads.append(t)
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    preempt_total = (time.perf_counter() - preempt_start) * 1000

    print("\n  Cooperative scheduling results:")
    for tid, elapsed in sorted(results_coop):
        print(f"    Task {tid}: {elapsed:8.2f} ms (includes yield overhead)")
    print(f"    Wall-clock total: {coop_total:.2f} ms")

    print("\n  Preemptive scheduling results (OS-managed):")
    for tid, elapsed in sorted(results_preempt):
        print(f"    Task {tid}: {elapsed:8.2f} ms (no voluntary yields)")
    print(f"    Wall-clock total: {preempt_total:.2f} ms")

    print("\n  Observation: Cooperative scheduling adds yield overhead but")
    print("  gives the application control over context switch points.")
    print("  Preemptive scheduling lets threads run uninterrupted but the")
    print("  OS decides when to switch -- less predictable per-thread timing.")
    print()


# ---------------------------------------------------------------------------
# DEMO 2: Effect of Time Quantum Size on Throughput
# ---------------------------------------------------------------------------

def demo_2():
    """Measure effect of different simulated time quantum sizes on throughput."""
    print("=" * 60)
    print("DEMO 2: TIME QUANTUM SIZE vs THROUGHPUT (SIMULATION)")
    print("=" * 60)

    Process = namedtuple("Process", ["pid", "burst"])

    def simulate_round_robin(processes, quantum_ms, context_switch_ms=0.5):
        """Simulate round-robin scheduling with given quantum.
        Returns (total_time, num_context_switches, throughput).
        """
        queue = [(p.pid, p.burst) for p in processes]
        time_elapsed = 0.0
        switches = 0
        completed = 0
        total_procs = len(queue)

        while queue:
            pid, remaining = queue.pop(0)
            run_time = min(quantum_ms, remaining)
            time_elapsed += run_time
            remaining -= run_time

            if remaining > 0:
                # Context switch overhead
                time_elapsed += context_switch_ms
                switches += 1
                queue.append((pid, remaining))
            else:
                completed += 1
                if queue:  # Switch to next if there are more
                    time_elapsed += context_switch_ms
                    switches += 1

        throughput = (total_procs / time_elapsed) * 1000  # procs per second
        return time_elapsed, switches, throughput

    processes = [
        Process(0, 20),
        Process(1, 35),
        Process(2, 15),
        Process(3, 40),
        Process(4, 10),
    ]

    quanta = [1, 2, 5, 10, 20, 50, 100]
    ctx_switch_cost = 0.5  # ms

    print(f"\n  Processes: {[(p.pid, f'{p.burst}ms') for p in processes]}")
    print(f"  Context switch cost: {ctx_switch_cost} ms")
    print(f"\n  {'Quantum':>8s}  {'Total Time':>10s}  {'Switches':>8s}  {'Throughput':>12s}")
    print(f"  {'(ms)':>8s}  {'(ms)':>10s}  {'':>8s}  {'(proc/sec)':>12s}")
    print("  " + "-" * 44)

    for q in quanta:
        total, switches, tp = simulate_round_robin(processes, q, ctx_switch_cost)
        print(f"  {q:>8d}  {total:>10.1f}  {switches:>8d}  {tp:>12.1f}")

    print("\n  Observation: Smaller quanta cause more context switches and")
    print("  overhead, reducing throughput. Larger quanta approach FCFS")
    print("  behavior (fewer switches, higher throughput, worse fairness).")
    print("  The sweet spot balances responsiveness against overhead.")
    print()


# ---------------------------------------------------------------------------
# DEMO 3: CPU-Bound vs I/O-Bound Process Behavior
# ---------------------------------------------------------------------------

def demo_3():
    """Demonstrate CPU-bound vs I/O-bound process behavior."""
    print("=" * 60)
    print("DEMO 3: CPU-BOUND VS I/O-BOUND PROCESS BEHAVIOR")
    print("=" * 60)

    def cpu_bound_work(duration_sec=0.3):
        """Pure CPU work: compute prime sieve."""
        start = time.perf_counter()
        # Sieve of Eratosthenes as busy work
        limit = 50000
        sieve = [True] * (limit + 1)
        sieve[0] = sieve[1] = False
        for i in range(2, int(limit**0.5) + 1):
            if sieve[i]:
                for j in range(i * i, limit + 1, i):
                    sieve[j] = False
        primes = sum(sieve)
        elapsed = time.perf_counter() - start
        return elapsed, primes

    def io_bound_work(num_io_ops=10, io_duration_sec=0.02, cpu_burst_sec=0.005):
        """Simulate I/O-bound: short CPU bursts interspersed with I/O waits."""
        start = time.perf_counter()
        cpu_total = 0.0
        io_total = 0.0
        for _ in range(num_io_ops):
            # Short CPU burst
            cpu_start = time.perf_counter()
            s = 0
            end_cpu = cpu_start + cpu_burst_sec
            while time.perf_counter() < end_cpu:
                s += 1
            cpu_total += time.perf_counter() - cpu_start

            # Simulated I/O wait (sleep)
            io_start = time.perf_counter()
            time.sleep(io_duration_sec)
            io_total += time.perf_counter() - io_start

        elapsed = time.perf_counter() - start
        return elapsed, cpu_total, io_total

    print("\n  Running CPU-bound task (prime sieve)...")
    cpu_elapsed, primes = cpu_bound_work()
    print(f"    Elapsed: {cpu_elapsed*1000:.2f} ms")
    print(f"    Primes found: {primes}")
    print(f"    CPU utilization: ~100% (no I/O waits)")

    print("\n  Running I/O-bound task (10 I/O ops with short CPU bursts)...")
    io_elapsed, cpu_time, io_time = io_bound_work()
    cpu_pct = (cpu_time / io_elapsed) * 100 if io_elapsed > 0 else 0
    io_pct = (io_time / io_elapsed) * 100 if io_elapsed > 0 else 0
    print(f"    Elapsed:  {io_elapsed*1000:.2f} ms")
    print(f"    CPU time: {cpu_time*1000:.2f} ms ({cpu_pct:.1f}%)")
    print(f"    I/O time: {io_time*1000:.2f} ms ({io_pct:.1f}%)")

    print("\n  Comparison:")
    print(f"    CPU-bound task: {cpu_elapsed*1000:.2f} ms, ~100% CPU utilization")
    print(f"    I/O-bound task: {io_elapsed*1000:.2f} ms, ~{cpu_pct:.0f}% CPU utilization")
    print("\n  Key insight: I/O-bound processes waste CPU time waiting. A good")
    print("  scheduler prioritizes I/O-bound tasks (they release the CPU fast)")
    print("  while giving CPU-bound tasks longer uninterrupted slices.")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Scheduling Metrics (FCFS Example)
# ---------------------------------------------------------------------------

def demo_4():
    """Calculate scheduling metrics for FCFS scheduling."""
    print("=" * 60)
    print("DEMO 4: SCHEDULING METRICS - FCFS EXAMPLE")
    print("=" * 60)

    Process = namedtuple("Process", ["pid", "arrival", "burst"])

    processes = [
        Process("P0", 0, 8),
        Process("P1", 1, 4),
        Process("P2", 2, 9),
        Process("P3", 3, 5),
        Process("P4", 5, 3),
    ]

    print("\n  Process Table:")
    print(f"    {'PID':>4s}  {'Arrival':>8s}  {'Burst':>6s}")
    print("    " + "-" * 22)
    for p in processes:
        print(f"    {p.pid:>4s}  {p.arrival:>8d}  {p.burst:>6d}")

    # FCFS: sort by arrival time (already sorted), run in order
    sorted_procs = sorted(processes, key=lambda p: p.arrival)

    current_time = 0
    results = []

    print("\n  FCFS Gantt Chart:")
    gantt_line = "    |"
    time_line = "    0"

    for p in sorted_procs:
        start_time = max(current_time, p.arrival)
        # Account for idle time
        if start_time > current_time:
            idle_len = start_time - current_time
            gantt_line += " idle " + "|"
            time_line += " " * 5 + str(start_time)

        completion_time = start_time + p.burst
        turnaround = completion_time - p.arrival
        waiting = turnaround - p.burst
        response = start_time - p.arrival

        label = f" {p.pid} "
        padding = max(0, p.burst * 2 - len(label))
        gantt_line += label + "-" * padding + "|"
        time_line += " " * (len(label) + padding - len(str(completion_time))) + str(completion_time)

        results.append({
            "pid": p.pid,
            "arrival": p.arrival,
            "burst": p.burst,
            "start": start_time,
            "completion": completion_time,
            "turnaround": turnaround,
            "waiting": waiting,
            "response": response,
        })

        current_time = completion_time

    print(gantt_line)
    print(time_line)

    print(f"\n  {'PID':>4s}  {'Arrival':>7s}  {'Burst':>5s}  {'Start':>5s}  "
          f"{'Compl':>5s}  {'Turn':>5s}  {'Wait':>5s}  {'Resp':>5s}")
    print("    " + "-" * 52)
    for r in results:
        print(f"    {r['pid']:>4s}  {r['arrival']:>5d}  {r['burst']:>5d}  "
              f"{r['start']:>5d}  {r['completion']:>5d}  {r['turnaround']:>5d}  "
              f"{r['waiting']:>5d}  {r['response']:>5d}")

    avg_turnaround = sum(r["turnaround"] for r in results) / len(results)
    avg_waiting = sum(r["waiting"] for r in results) / len(results)
    avg_response = sum(r["response"] for r in results) / len(results)
    total_time = results[-1]["completion"]
    throughput = len(results) / total_time

    print(f"\n  Average Turnaround Time: {avg_turnaround:.2f} time units")
    print(f"  Average Waiting Time:    {avg_waiting:.2f} time units")
    print(f"  Average Response Time:   {avg_response:.2f} time units")
    print(f"  Throughput:              {throughput:.4f} processes/time unit")

    # Jain's Fairness Index
    cpu_shares = [r["burst"] / r["turnaround"] for r in results]
    n = len(cpu_shares)
    jain = (sum(cpu_shares) ** 2) / (n * sum(x ** 2 for x in cpu_shares))
    print(f"  Jain's Fairness Index:   {jain:.4f} (1.0 = perfectly fair)")

    print("\n  Note: FCFS is simple but suffers from the 'convoy effect' --")
    print("  short jobs stuck behind long jobs get poor waiting/response times.")
    print()


# ---------------------------------------------------------------------------
# DEMO 5: Preemption Interrupting a Computation
# ---------------------------------------------------------------------------

def demo_5():
    """Show how preemption interrupts a CPU-bound task using threading."""
    print("=" * 60)
    print("DEMO 5: PREEMPTION INTERRUPTING A COMPUTATION")
    print("=" * 60)

    stop_event = threading.Event()
    preemption_log = []
    computation_results = {"iterations": 0, "preemptions": 0}

    def cpu_intensive_task(stop_ev, log, results):
        """A CPU-bound task that tracks when it gets preempted.
        We detect 'preemption' by measuring gaps in execution: if a tight
        loop iteration takes much longer than average, we were likely
        preempted by the OS.
        """
        iteration = 0
        gap_threshold_us = 500  # 500 microseconds = likely preemption
        last_time = time.perf_counter()

        while not stop_ev.is_set():
            # Do a small chunk of compute
            s = 0
            for _ in range(1000):
                s += 1

            now = time.perf_counter()
            gap_us = (now - last_time) * 1_000_000

            if gap_us > gap_threshold_us and iteration > 10:
                log.append((iteration, gap_us))
                results["preemptions"] += 1

            last_time = now
            iteration += 1

        results["iterations"] = iteration

    def preempt_timer(stop_ev, delay_sec=0.2):
        """Simulate a preemption by interrupting the computation thread."""
        time.sleep(delay_sec)
        stop_ev.set()

    print("\n  Running a CPU-intensive task for ~200ms while detecting")
    print("  OS preemption events (gaps > 500us in tight loop)...")
    print(f"  Platform: {platform.system()} {platform.machine()}")

    worker = threading.Thread(target=cpu_intensive_task,
                              args=(stop_event, preemption_log, computation_results))
    timer = threading.Thread(target=preempt_timer,
                             args=(stop_event, 0.2))

    worker.start()
    timer.start()
    worker.join()
    timer.join()

    print(f"\n  Total loop iterations: {computation_results['iterations']}")
    print(f"  Detected preemption-like gaps: {computation_results['preemptions']}")

    if preemption_log:
        print(f"\n  Top gaps detected (iteration, gap in microseconds):")
        sorted_gaps = sorted(preemption_log, key=lambda x: -x[1])[:10]
        for iteration, gap_us in sorted_gaps:
            marker = " <-- likely OS preemption" if gap_us > 1000 else ""
            print(f"    Iteration {iteration:>6d}: {gap_us:>10.1f} us{marker}")

        avg_gap = sum(g for _, g in preemption_log) / len(preemption_log)
        max_gap = max(g for _, g in preemption_log)
        print(f"\n  Avg gap during detected preemptions: {avg_gap:.1f} us")
        print(f"  Max gap (worst-case preemption):      {max_gap:.1f} us")
    else:
        print("\n  No significant gaps detected -- the OS may not have")
        print("  preempted during this short run, or gaps were below threshold.")

    print("\n  HFT Takeaway: These gaps are exactly why trading firms use")
    print("  isolcpus and SCHED_FIFO -- even a 500us preemption on a hot")
    print("  path can mean the difference between getting filled or not.")
    print("  In a real system, these gaps cause tail latency spikes.")
    print()


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 60)
    print("     DAY 9: SCHEDULING FUNDAMENTALS")
    print("=" * 60)
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  PID:      {os.getpid()}")
    print()

    demo_1()
    demo_2()
    demo_3()
    demo_4()
    demo_5()

    print("=" * 60)
    print("  KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. The SCHEDULER decides which process runs; the DISPATCHER performs
     the actual context switch. Both add overhead.

  2. PREEMPTIVE scheduling (timer-interrupt-driven) prevents starvation
     and ensures responsiveness. COOPERATIVE scheduling gives apps control
     but risks monopolization. All modern OS are preemptive.

  3. TIME QUANTUM is a tradeoff: small = responsive but high overhead;
     large = efficient but sluggish interactive feel. Linux CFS uses
     dynamic slices (~6ms target latency / nr_running tasks).

  4. I/O-BOUND processes should get higher priority (they release the CPU
     quickly). CPU-BOUND processes need longer slices but lower priority.

  5. Key metrics: TURNAROUND (arrival->completion), WAITING (time in ready
     queue), RESPONSE (arrival->first CPU burst). HFT cares most about
     response time and its VARIANCE (jitter).

  6. HFT SYSTEMS bypass the general-purpose scheduler using isolcpus,
     SCHED_FIFO, nohz_full, and IRQ affinity to achieve deterministic,
     uninterrupted execution on dedicated cores.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, Ch. 7 "Scheduling: Introduction" — FIFO/SJF/STCF/RR and the
#   turnaround-vs-response-time trade-off.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-sched.pdf
# - OSTEP, Ch. 8 "The Multi-Level Feedback Queue" — how real schedulers
#   approximate SJF without knowing burst lengths.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-sched-mlfq.pdf
# =============================================================================
