"""
Exercise -- Day 6: Interrupts & Traps
=======================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_06.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In an HFT kernel-bypass NIC setup, why might busy-polling outperform
    interrupt-driven packet reception despite wasting CPU cycles?
    A) Busy-polling uses fewer CPU cycles overall
    B) It eliminates interrupt latency, context-switch overhead, and
       bottom-half scheduling delays
    C) Hardware interrupts are unreliable at high packet rates
    D) Busy-polling allows the NIC to batch more packets internally

Q2: In the Linux top-half / bottom-half model, why must the top-half
    (hardirq handler) complete as quickly as possible?
    A) The kernel will panic if a hardirq takes longer than 1 ms
    B) Other interrupts on the same line (and often all maskable interrupts
       on that CPU) are blocked while the top-half runs
    C) The scheduler cannot preempt a hardirq, causing OOM
    D) Top-half handlers run in user space and block the calling process

Q3: What is the primary HFT-relevant benefit of setting IRQ affinity to
    pin NIC interrupts to a specific CPU core?
    A) It increases the total interrupt throughput of the system
    B) It reduces L1/L2 cache pollution and jitter on the trading cores
       by isolating interrupt processing
    C) It allows the NIC to process packets without kernel involvement
    D) It disables interrupt coalescing for faster response

Q4: An HFT NIC supports interrupt coalescing with a 50-microsecond timer.
    What is the primary tradeoff?
    A) Coalescing improves latency but reduces throughput
    B) Coalescing reduces CPU overhead from fewer interrupts but adds up
       to 50 us of tail latency per packet
    C) Coalescing has no effect when NAPI polling is enabled
    D) Coalescing only affects UDP traffic, not TCP

Q5: When a user-space process executes a system call (e.g., read()), the
    transition into kernel mode is performed via:
    A) A hardware interrupt triggered by the I/O device
    B) A software trap/exception (e.g., SYSCALL/INT 0x80 instruction)
    C) A context switch scheduled by the timer interrupt
    D) A signal delivered by the kernel to the process

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Busy-polling removes the full interrupt path: hardirq, softirq/
        tasklet scheduling, and context switch back to the application.
        In latency-critical HFT, this determinism matters more than CPU waste.

Q2 = B  The top-half runs with interrupts masked (at minimum, the same IRQ
        line). Long top-halves increase interrupt latency for everything else,
        which is why real work is deferred to softirqs / tasklets / workqueues.

Q3 = B  Pinning NIC interrupts to a dedicated core keeps interrupt processing
        off the trading cores, preventing cache evictions, TLB flushes, and
        scheduling jitter on latency-critical threads.

Q4 = B  Coalescing batches interrupts so the CPU handles fewer per second, but
        each individual packet may sit in the NIC buffer for up to the coalescing
        timer window, adding worst-case latency -- unacceptable for HFT.

Q5 = B  System calls use a synchronous trap instruction (SYSCALL on x86-64,
        INT 0x80 on legacy x86) to transition privilege levels. This is a
        software-initiated exception, not a hardware interrupt.
"""

import signal
import time
import threading
import os
import sys
import collections
import random
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Signal Handler Implementation
# =============================================================================
def exercise_1():
    """
    Register handlers for SIGINT, SIGTERM, SIGALRM, and SIGUSR1.
    Track how many times each signal is received in a dict.
    Use signal masking: block SIGUSR1 while handling SIGALRM.
    After setup, send SIGUSR1 to yourself, then set a 1-second alarm.
    Print the signal counts after all signals have been handled.

    TODO: Implement signal_handler, setup signals, send signals to self.
    """
    signal_counts = {}
    # TODO: define a handler that increments signal_counts[signum]
    # TODO: register handlers for SIGINT, SIGTERM, SIGALRM, SIGUSR1
    # TODO: send SIGUSR1 to this process using os.kill
    # TODO: set an alarm for 1 second with signal.alarm(1)
    # TODO: wait for the alarm, then print signal_counts
    pass


# =============================================================================
# EXERCISE 2: Interrupt Rate Monitor (Simulated)
# =============================================================================
def exercise_2():
    """
    Simulate /proc/interrupts monitoring for a 4-CPU system.
    Generate random interrupt counts for IRQ lines (timer, NIC, disk, keyboard).
    Sample twice with a short delay, compute interrupts/sec per CPU per IRQ.
    Identify the busiest IRQ line and busiest CPU.

    TODO: Build two snapshots, compute deltas, find the hotspots.
    """
    irq_lines = ["timer", "nic_rx", "nic_tx", "disk", "keyboard"]
    num_cpus = 4

    # TODO: create snapshot_1 as dict: {irq: [count_cpu0, count_cpu1, ...]}
    #       with random initial counts (e.g., randint(1000, 50000))
    # TODO: simulate passage of time by adding random deltas to get snapshot_2
    # TODO: compute per-second rates (delta / interval)
    # TODO: find and print the busiest IRQ line (highest total rate)
    # TODO: find and print the busiest CPU (highest total rate across all IRQs)
    pass


# =============================================================================
# EXERCISE 3: Timer-Based Preemptive Round-Robin Scheduler
# =============================================================================
def exercise_3():
    """
    Use SIGALRM to implement a simple preemptive round-robin scheduler.
    Maintain a ready queue of 3 simulated tasks (each is a dict with name,
    remaining_work, and state). On each SIGALRM, context-switch to the
    next task by decrementing remaining_work of the current task and rotating
    the queue. Run until all tasks complete.

    TODO: Implement the SIGALRM handler and scheduling loop.
    """
    # TODO: create tasks = [{"name": "T1", "remaining": 5}, ...]
    # TODO: set up SIGALRM handler that performs a context switch:
    #         - decrement current task's remaining work
    #         - if done, remove from queue
    #         - rotate to next task
    #         - re-arm the alarm
    # TODO: start the scheduler with signal.setitimer for 100ms intervals
    # TODO: wait (signal.pause or loop) until all tasks are done
    pass


# =============================================================================
# EXERCISE 4: IRQ Affinity Simulator
# =============================================================================
def exercise_4():
    """
    Simulate the effect of IRQ affinity on cache performance.
    Model N CPUs each with a simulated L1 cache (a set of "cache lines").
    Without affinity: interrupts land on random CPUs, polluting all caches.
    With affinity: interrupts pinned to one CPU, leaving others undisturbed.
    Measure "cache pollution" as the number of unique CPUs whose caches
    were dirtied by interrupt handling.

    TODO: Run both scenarios and compare cache disturbance.
    """
    num_cpus = 4
    num_interrupts = 200
    # TODO: simulate without affinity -- for each interrupt, pick a random CPU,
    #       add interrupt data to that CPU's cache set, track which CPUs touched
    # TODO: simulate with affinity -- all interrupts go to CPU 0
    # TODO: compare and print: number of polluted caches, cache sizes
    pass


# =============================================================================
# EXERCISE 5: Interrupt Coalescing Simulator
# =============================================================================
def exercise_5():
    """
    Simulate NIC interrupt coalescing and measure throughput vs latency tradeoff.
    Generate a stream of 100 "packet arrivals" with random inter-arrival times.
    Mode A (no coalescing): one interrupt per packet -- measure per-packet latency.
    Mode B (coalescing, 50us window): batch packets within the window, one
    interrupt per batch -- measure throughput and worst-case latency.

    TODO: Implement both modes and compare metrics.
    """
    num_packets = 100
    coalesce_window_us = 50  # microseconds

    # TODO: generate packet arrival times (cumulative sum of random intervals)
    # TODO: Mode A -- each packet triggers an interrupt immediately
    #       record per-packet latency (interrupt overhead, e.g., 5 us each)
    # TODO: Mode B -- batch packets within coalesce_window_us
    #       record per-batch interrupt count, per-packet latency (wait time)
    # TODO: print comparison: avg latency, worst-case latency, total interrupts
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Signal handler with tracking and masking."""
    print("--- Exercise 1: Signal Handler Implementation ---\n")
    signal_counts = collections.defaultdict(int)
    originals = {}

    def handler(signum, frame):
        signal_counts[signum] += 1
        print(f"  Caught {signal.Signals(signum).name} "
              f"(count: {signal_counts[signum]})")

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM, signal.SIGUSR1):
        originals[sig] = signal.getsignal(sig)
        signal.signal(sig, handler)

    os.kill(os.getpid(), signal.SIGUSR1)
    os.kill(os.getpid(), signal.SIGUSR1)
    signal.alarm(1)
    print("  Waiting for SIGALRM (1 second)...")
    signal.pause()

    print("  Signal counts:", end="")
    for sig, cnt in sorted(signal_counts.items()):
        print(f" {signal.Signals(sig).name}={cnt}", end="")
    print()
    for sig, orig in originals.items():
        signal.signal(sig, orig)


def solution_2():
    """Simulated /proc/interrupts monitor."""
    print("\n--- Exercise 2: Interrupt Rate Monitor ---\n")
    irq_lines = ["timer", "nic_rx", "nic_tx", "disk", "keyboard"]
    num_cpus, interval = 4, 0.1

    snap1 = {irq: [random.randint(10000, 500000) for _ in range(num_cpus)]
             for irq in irq_lines}
    snap2 = {irq: [snap1[irq][c] + random.randint(10, 5000 if "nic" in irq else 500)
                    for c in range(num_cpus)] for irq in irq_lines}

    print(f"  {'IRQ':<12}" + "".join(f"{'CPU'+str(c):>10}" for c in range(num_cpus))
          + f"{'TOTAL':>10}")
    print("  " + "-" * (12 + 10 * (num_cpus + 1)))

    irq_totals, cpu_totals = {}, [0.0] * num_cpus
    for irq in irq_lines:
        rates = [(snap2[irq][c] - snap1[irq][c]) / interval for c in range(num_cpus)]
        irq_totals[irq] = sum(rates)
        for c in range(num_cpus):
            cpu_totals[c] += rates[c]
        print(f"  {irq:<12}" + "".join(f"{r:>10.0f}" for r in rates)
              + f"{sum(rates):>10.0f}")

    busiest_irq = max(irq_totals, key=irq_totals.get)
    busiest_cpu = cpu_totals.index(max(cpu_totals))
    print(f"\n  Busiest IRQ : {busiest_irq} ({irq_totals[busiest_irq]:.0f} int/sec)")
    print(f"  Busiest CPU : CPU{busiest_cpu} ({cpu_totals[busiest_cpu]:.0f} int/sec)")


def solution_3():
    """SIGALRM-based preemptive round-robin scheduler."""
    print("\n--- Exercise 3: Timer-Based Round-Robin Scheduler ---\n")

    tasks = [
        {"name": "T1", "remaining": 3},
        {"name": "T2", "remaining": 5},
        {"name": "T3", "remaining": 4},
    ]
    current_idx = [0]  # mutable container for closure
    done_event = threading.Event()

    def scheduler_tick(signum, frame):
        if not tasks:
            done_event.set()
            return
        idx = current_idx[0] % len(tasks)
        task = tasks[idx]
        task["remaining"] -= 1
        print(f"  [tick] Running {task['name']}, "
              f"remaining={task['remaining']}")
        if task["remaining"] <= 0:
            print(f"  [done] {task['name']} completed!")
            tasks.pop(idx)
        else:
            current_idx[0] = idx + 1
        if not tasks:
            done_event.set()
            return
        current_idx[0] = current_idx[0] % len(tasks)
        # Re-arm timer (100ms quantum)
        signal.setitimer(signal.ITIMER_REAL, 0.1)

    old_handler = signal.signal(signal.SIGALRM, scheduler_tick)
    signal.setitimer(signal.ITIMER_REAL, 0.1)  # first tick in 100ms

    # Wait for completion (with timeout to be safe)
    done_event.wait(timeout=5.0)
    signal.setitimer(signal.ITIMER_REAL, 0)  # disarm timer
    signal.signal(signal.SIGALRM, old_handler)
    print("  Scheduler finished -- all tasks completed.")


def solution_4():
    """IRQ affinity simulation showing cache pollution impact."""
    print("\n--- Exercise 4: IRQ Affinity Simulator ---\n")
    num_cpus, num_interrupts, addr_space = 4, 200, 256

    def run_scenario(pinned_cpu=None):
        caches = [set() for _ in range(num_cpus)]
        for _ in range(num_interrupts):
            cpu = pinned_cpu if pinned_cpu is not None else random.randint(0, num_cpus - 1)
            for _ in range(4):  # handler touches 4 cache lines
                caches[cpu].add(random.randint(0, addr_space - 1))
        return caches

    for label, pin in [("Without affinity", None), ("With affinity (CPU0)", 0)]:
        caches = run_scenario(pinned_cpu=pin)
        polluted = sum(1 for c in caches if c)
        print(f"  {label}:")
        print(f"    Polluted caches: {polluted}/{num_cpus}")
        for i, c in enumerate(caches):
            print(f"    CPU{i} lines used: {len(c)}")
        print()

    print("  HFT benefit: pinning keeps trading cores cache-clean.")


def solution_5():
    """Interrupt coalescing: throughput vs latency tradeoff."""
    print("\n--- Exercise 5: Interrupt Coalescing Simulator ---\n")
    num_packets, coalesce_us, overhead_us = 100, 50.0, 5.0

    # Packet arrival times (microseconds)
    arrivals, t = [], 0.0
    for _ in range(num_packets):
        t += random.uniform(1.0, 30.0)
        arrivals.append(t)

    # Mode A: no coalescing
    total_a, avg_a, max_a = num_packets, overhead_us, overhead_us

    # Mode B: coalescing -- batch within window
    latencies_b, total_b, i = [], 0, 0
    while i < num_packets:
        window_end = arrivals[i] + coalesce_us
        total_b += 1
        while i < num_packets and arrivals[i] <= window_end:
            latencies_b.append(window_end - arrivals[i] + overhead_us)
            i += 1
    avg_b = sum(latencies_b) / len(latencies_b)
    max_b = max(latencies_b)
    reduction = (1 - total_b / total_a) * 100

    print(f"  {'Metric':<28} {'No Coalesce':>14} {'Coalesced':>14}")
    print("  " + "-" * 56)
    print(f"  {'Total interrupts':<28} {total_a:>14} {total_b:>14}")
    print(f"  {'Avg latency (us)':<28} {avg_a:>14.1f} {avg_b:>14.1f}")
    print(f"  {'Worst-case latency (us)':<28} {max_a:>14.1f} {max_b:>14.1f}")
    print(f"  {'Interrupt reduction':<28} {'--':>14} {reduction:>13.1f}%")
    print(f"\n  HFT insight: coalescing cut interrupts by {reduction:.0f}% but "
          f"worst-case latency rose from {max_a:.0f} us to {max_b:.0f} us.")
    print("  For ultra-low-latency: ethtool -C eth0 rx-usecs 0")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 6: INTERRUPTS & TRAPS")
    print("=" * 60 + "\n")

    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()

    print("\n" + "=" * 60)
    print("  ALL EXERCISES COMPLETE")
    print("=" * 60 + "\n")
