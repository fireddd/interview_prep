#!/usr/bin/env python3
"""
Exercise -- Day 67: Real-Time Linux
=====================================
Phase 8: Low Latency Systems

Focus: PREEMPT_RT patches, priority inversion and inheritance, RT scheduling
       policies (SCHED_FIFO, SCHED_RR, SCHED_DEADLINE), cyclictest methodology,
       RT throttling, kernel config for deterministic latency.
       Real-time = bounded worst-case latency, NOT "fast."

Instructions:
    1. Read each quiz question and try to answer before checking.
    2. Fill in the TODO sections in each exercise function.
    3. Run this file to see the solutions: python exercise_day_67.py

Prerequisites: time, os, threading, math, random, subprocess, platform (stdlib only)
"""

import time
import os
import threading
import math
import random
import subprocess
import platform
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ QUESTIONS
# =============================================================================

QUIZ = """
+======================================================================+
|             DAY 67 QUIZ: REAL-TIME LINUX                             |
+======================================================================+

Q1. What are the three main changes PREEMPT_RT makes to the kernel?
    A) Replaces scheduler with microkernel scheduler, disables interrupts
    B) Spinlocks become sleeping rt_mutexes, IRQ handlers become
       preemptible kernel threads, priority inheritance built into locks
    C) Switches to microkernel, adds RT glibc extensions, replaces CFS
    D) Patches NIC for kernel bypass, pins IRQs to one core

Q2. H/M/L threads: L holds mutex, H blocks on it, M is CPU-bound.
    What happens without PI, and how does PI fix it?
    A) H preempts L immediately; PI not needed
    B) Without PI: M preempts L (M>L), L cannot release mutex, H blocked
       behind M (priority inversion). With PI: L boosted to H's priority,
       M cannot preempt L, L finishes and releases mutex promptly
    C) Kernel detects deadlock and kills L; PI merges H and L
    D) H waits for timeslice; PI lets H steal lock via CAS

Q3. How do SCHED_FIFO and SCHED_DEADLINE differ?
    A) FIFO: fixed priority 1-99, runs until yield/block. DEADLINE: EDF
       scheduling with runtime budget per period, nearest deadline first
    B) Identical except DEADLINE has nanosecond precision
    C) FIFO is kernel-only, DEADLINE is userspace-only
    D) FIFO is soft RT, DEADLINE guarantees zero missed deadlines

Q4. What does cyclictest measure and what does MAX tell you?
    A) Throughput in ops/sec; MAX is peak throughput
    B) Interrupt latency only; MAX is longest masked interval
    C) Wakeup latency (expected vs actual wakeup of periodic RT thread).
       MAX = worst-case. Stock kernel ~1-10ms, RT kernel ~10-50us
    D) Context-switch time; MAX is worst switch observed

Q5. Why does RT throttling exist and why do HFT firms disable it?
    A) Limits RT CPU time (950ms/1000ms default) to prevent starving
       system. HFT disables (runtime=-1) on isolated cores with
       hardware watchdogs since critical path must never be throttled
    B) Slows RT tasks to reduce power; HFT disables for energy savings
    C) Adds artificial jitter for fairness; HFT wants determinism
    D) Limits number of RT threads; HFT runs hundreds of them
"""

QUIZ_ANSWERS = """
+======================================================================+
|                        QUIZ ANSWERS                                  |
+======================================================================+

Q1: B -- 1) Spinlocks become rt_mutexes (sleeping, preemptible); only
    raw_spinlock_t remains as true spin lock. 2) Hard IRQ handlers
    become kernel threads with configurable priorities. 3) All
    rt_mutexes get automatic priority inheritance.

Q2: B -- Mars Pathfinder bug. M preempts L, L never releases mutex,
    H (highest prio) is stuck behind M (medium). With PI: kernel
    boosts L to H's priority, M cannot preempt, L finishes quickly.

Q3: A -- SCHED_FIFO: static prio 1-99, no timeslice, runs till
    block/yield/preempt. SCHED_DEADLINE: EDF with admission control,
    each task gets (runtime, deadline, period). Higher prio than FIFO.

Q4: C -- Creates SCHED_FIFO thread calling clock_nanosleep()
    periodically. MAX = worst-case scheduling latency observed.
    Stock kernel: 1-10ms. RT kernel tuned: 10-50us. MAX matters, not avg.

Q5: A -- sched_rt_runtime_us=950000 reserves 50ms/s for SCHED_OTHER
    (sshd, monitoring). HFT disables: isolated cores eliminate
    starvation risk, IPMI/BMC provide external recovery.
"""

# =============================================================================
# EXERCISES (fill in the pass stubs)
# =============================================================================

# Ex1: Priority Inversion Simulator -- 3 threads (H/M/L), show timeline
#      without PI (M preempts L, H delayed) then with PI (L boosted).
def exercise_1():
    pass

# Ex2: cyclictest-style -- time.sleep() loop, measure jitter,
#      report min/avg/p99/max, print histogram.
def exercise_2():
    pass

# Ex3: Scheduling Policy Analyzer -- detect current policy/priority,
#      list all policies, show HFT configuration.
def exercise_3():
    pass

# Ex4: Preemption Latency -- Thread A signals B via Event, measure
#      set()-to-wakeup time, report distribution.
def exercise_4():
    pass

# Ex5: RT Readiness Checker -- check PREEMPT_RT, isolcpus, RT throttling,
#      THP, clock resolution. Score 0-100.
def exercise_5():
    pass

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Priority Inversion Simulator."""
    print("=" * 70)
    print("SOLUTION 1: Priority Inversion Simulator")
    print("=" * 70)
    lock = threading.Lock()
    timeline, tl_lock, clock = [], threading.Lock(), {"t": 0}

    def log(name, event, pri):
        with tl_lock:
            timeline.append((clock["t"], name, pri, event))

    barrier = threading.Barrier(3)

    def low():
        barrier.wait()
        log("L", "acquires lock", 10); lock.acquire()
        for _ in range(5):
            clock["t"] += 1; time.sleep(0.001)
            log("L", f"working (holding lock) t={clock['t']}", 10)
        lock.release(); log("L", "releases lock", 10)

    def mid():
        barrier.wait(); time.sleep(0.005)
        log("M", "wakes, CPU-bound, preempts L (M>L)", 50)
        for _ in range(6):
            clock["t"] += 1; time.sleep(0.001)
            log("M", f"running CPU-bound t={clock['t']}", 50)
        log("M", "finishes", 50)

    def high():
        barrier.wait(); time.sleep(0.003)
        log("H", "wakes, tries lock -- BLOCKED", 90)
        lock.acquire()
        log("H", "finally gets lock (delayed by M!)", 90)
        clock["t"] += 1; lock.release()

    print("\n--- WITHOUT Priority Inheritance ---\n")
    threads = [threading.Thread(target=f) for f in (low, mid, high)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)
    timeline.sort(key=lambda x: x[0])
    for tick, name, pri, event in timeline:
        m = " <<<" if "BLOCKED" in event or "delayed" in event else ""
        print(f"  {tick:3d} {name:>2}({pri:2d})  {event}{m}")
    print("\n  PROBLEM: H(90) blocked behind M(50) -- priority inversion!")

    print("\n--- WITH Priority Inheritance ---\n")
    for tick, name, pri, event in [
        (0, "L", 10, "acquires lock"),
        (2, "H", 90, "blocks on lock -> L boosted to pri 90"),
        (3, "L", 90, "working (BOOSTED, M cannot preempt)  <<<"),
        (4, "M", 50, "wakes, L(90)>M(50) -- M waits"),
        (5, "L", 90, "releases lock, drops to pri 10"),
        (6, "H", 90, "acquires lock immediately  <<<"),
        (7, "M", 50, "now runs CPU-bound"),
    ]:
        print(f"  {tick:3d} {name:>2}({pri:2d})  {event}")
    print("\n  FIX: L boosted to 90, M cannot preempt, H gets lock in ~3 ticks.\n")


def solution_2():
    """cyclictest-style wakeup latency measurement."""
    print("=" * 70)
    print("SOLUTION 2: cyclictest-Style Wakeup Latency")
    print("=" * 70)
    interval_s, iters = 0.001, 2000
    jitters = []
    print(f"\n  Target: {interval_s*1e6:.0f} us, {iters} iterations. Measuring...")
    for _ in range(iters):
        t0 = time.monotonic_ns()
        time.sleep(interval_s)
        jitters.append((time.monotonic_ns() - t0 - int(interval_s * 1e9)) / 1000.0)
    jitters.sort()
    n = len(jitters)
    stats = {"Min": jitters[0], "Avg": sum(jitters) / n, "p50": jitters[n // 2],
             "p90": jitters[int(n * 0.9)], "p99": jitters[int(n * 0.99)],
             "Max": jitters[-1]}
    print("\n  Wakeup Jitter (us):")
    for k, v in stats.items():
        print(f"    {k:>5}: {v:10.1f} us")
    # Histogram
    lo, hi, nbk = jitters[0], jitters[-1], 15
    bw = max((hi - lo) / nbk, 1.0)
    bkts = [0] * nbk
    for j in jitters:
        bkts[min(int((j - lo) / bw), nbk - 1)] += 1
    mx = max(bkts)
    print("\n  Histogram:")
    for i, c in enumerate(bkts):
        bar = "#" * int(c * 30 / mx) if mx else ""
        print(f"  {lo + i * bw:7.0f}-{lo + (i + 1) * bw:6.0f} us |{bar:<30s} {c:4d} ({100 * c / n:4.1f}%)")
    print(f"\n  KEY: MAX ({stats['Max']:.0f} us) matters for RT, not average.\n")


def solution_3():
    """Scheduling policy analyzer."""
    print("=" * 70)
    print("SOLUTION 3: Scheduling Policy Analyzer")
    print("=" * 70)
    policies = [
        ("SCHED_OTHER",    0, "0 (nice -20..+19)", "CFS fair share",       "Default"),
        ("SCHED_FIFO",     1, "1-99",              "None (run till yield)", "RT fixed ** HFT **"),
        ("SCHED_RR",       2, "1-99",              "~100ms round-robin",   "RT round-robin"),
        ("SCHED_BATCH",    3, "0",                 "Longer slices",        "Batch/throughput"),
        ("SCHED_IDLE",     5, "0",                 "Lowest, when idle",    "Background"),
        ("SCHED_DEADLINE", 6, "EDF (rt/dl/per)",   "Budget per period",    "Hard DL ** HFT **"),
    ]
    print(f"\n  PID {os.getpid()} scheduling info:")
    try:
        pol = os.sched_getscheduler(os.getpid())
        pri = os.sched_getparam(os.getpid()).sched_priority
        names = {0: "OTHER", 1: "FIFO", 2: "RR", 3: "BATCH", 5: "IDLE", 6: "DEADLINE"}
        print(f"  Policy: SCHED_{names.get(pol, '?')}, Priority: {pri}")
    except (AttributeError, OSError):
        print(f"  Not available on {platform.system()}")
    print(f"\n  {'Policy':<17s} {'Prio Range':<20s} {'Timeslice':<22s} Use")
    print(f"  {'-' * 17} {'-' * 20} {'-' * 22} {'-' * 18}")
    for name, _, pr, ts, use in policies:
        print(f"  {name:<17s} {pr:<20s} {ts:<22s} {use}")
    print("\n  HFT Config: SCHED_FIFO 90-99, isolcpus, RT throttle=-1,")
    print("  PREEMPT_RT kernel, nohz_full, rcu_nocbs on RT cores.\n")


def solution_4():
    """Preemption latency measurer."""
    print("=" * 70)
    print("SOLUTION 4: Preemption Latency Measurer")
    print("=" * 70)
    iters = 5000
    lats = []
    ev, ready, done, stop = (threading.Event() for _ in range(4))
    t2 = [0]

    def waiter():
        while not stop.is_set():
            ready.set(); ev.wait()
            t2[0] = time.monotonic_ns()
            ev.clear(); done.set()

    threading.Thread(target=waiter, daemon=True).start()
    print(f"\n  Measuring Event signal-to-wakeup, {iters} iterations...")
    for _ in range(iters):
        ready.wait(); ready.clear(); time.sleep(0.0001)
        t1 = time.monotonic_ns(); ev.set(); done.wait(); done.clear()
        lats.append((t2[0] - t1) / 1000.0)
    stop.set(); ev.set()
    lats.sort()
    n = len(lats)
    for k, v in [("Min", lats[0]), ("Avg", sum(lats) / n), ("p50", lats[n // 2]),
                 ("p99", lats[int(n * 0.99)]), ("Max", lats[-1])]:
        print(f"    {k:>5}: {v:10.1f} us")
    lo, hi, nbk = lats[0], lats[-1], 10
    bw = max((hi - lo) / nbk, 0.1)
    bkts = [0] * nbk
    for l in lats:
        bkts[min(int((l - lo) / bw), nbk - 1)] += 1
    mx = max(bkts)
    print("\n  Distribution:")
    for i, c in enumerate(bkts):
        bar = "#" * int(c * 25 / mx) if mx else ""
        print(f"  {lo + i * bw:7.1f}-{lo + (i + 1) * bw:6.1f} us |{bar:<25s} {c:5d} ({100 * c / n:4.1f}%)")
    print("\n  On RT kernel + isolated cores this distribution is much tighter.\n")


def solution_5():
    """RT readiness checker."""
    print("=" * 70)
    print("SOLUTION 5: RT Readiness Checker")
    print("=" * 70)
    score, mx_score, checks = 0, 0, []
    is_linux = platform.system() == "Linux"

    def chk(name, pts, ok, detail, fix=""):
        nonlocal score, mx_score
        mx_score += pts
        if ok:
            score += pts
        checks.append((name, ok, pts, detail, fix))

    # PREEMPT_RT
    rt = False
    if is_linux:
        try:
            with open("/proc/version") as f:
                rt = "PREEMPT_RT" in f.read()
        except Exception:
            pass
    chk("PREEMPT_RT", 25, rt, platform.release(), "CONFIG_PREEMPT_RT=y")

    # CPU isolation params
    cmdline = ""
    if is_linux:
        try:
            with open("/proc/cmdline") as f:
                cmdline = f.read()
        except Exception:
            pass
    for param, pts, label in [("isolcpus=", 15, "CPU Isolation"),
                              ("nohz_full=", 10, "Tickless"),
                              ("rcu_nocbs=", 5, "RCU Offload")]:
        chk(label, pts, param in cmdline, "found" if param in cmdline else "missing",
            f"Add {param}<cores>")

    # RT throttling
    rt_val = "N/A"
    if is_linux:
        try:
            with open("/proc/sys/kernel/sched_rt_runtime_us") as f:
                rt_val = f.read().strip()
        except Exception:
            pass
    chk("RT Throttle Off", 10, rt_val == "-1", f"runtime={rt_val}",
        "echo -1 > sched_rt_runtime_us")

    # THP
    thp_ok = False
    if is_linux:
        try:
            with open("/sys/kernel/mm/transparent_hugepage/enabled") as f:
                line = f.read()
            thp_ok = "[never]" in line or "[madvise]" in line
        except Exception:
            pass
    chk("THP Disabled", 10, thp_ok, "good" if thp_ok else "bad/unknown",
        "echo never > transparent_hugepage/enabled")

    # Clock resolution
    t1 = time.monotonic_ns()
    t2 = t1
    while t2 == t1:
        t2 = time.monotonic_ns()
    res = t2 - t1
    chk("Hi-Res Clock", 15, res < 1000, f"~{res} ns")

    # Sched API
    try:
        os.sched_getscheduler(os.getpid())
        chk("RT Sched API", 10, True, "available")
    except (AttributeError, OSError):
        chk("RT Sched API", 10, False, f"unavailable ({platform.system()})")

    print(f"\n  {'Check':<20s} {'':>4} {'Score':>7}  Detail")
    print(f"  {'-' * 20} {'-' * 4} {'-' * 7}  {'-' * 25}")
    for name, ok, pts, detail, fix in checks:
        st = "[OK]" if ok else "[!!]"
        print(f"  {name:<20s} {st:>4} {(pts if ok else 0):>3}/{pts:<3d}  {detail}")
        if not ok and fix:
            print(f"  {'':20s} {'':>4} {'':>7}  -> {fix}")
    pct = score * 100 // mx_score if mx_score else 0
    print(f"\n  RT READINESS: {score}/{mx_score} ({pct}%)")
    grade = next(g for t, g in [(80, "EXCELLENT"), (60, "GOOD"),
                                (30, "FAIR"), (0, "NOT RT READY")] if pct >= t)
    print(f"  Grade: {grade}")
    if not is_linux:
        print(f"  NOTE: {platform.system()} -- RT features require Linux + PREEMPT_RT.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 67: REAL-TIME LINUX -- Phase 8: Low Latency Systems")
    print("=" * 70)
    print(QUIZ)
    input("  Press Enter to see answers...")
    print(QUIZ_ANSWERS)
    input("  Press Enter to run solutions...")
    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()
    print("=" * 70)
    print("  DAY 67 COMPLETE -- Key Takeaways:")
    print("  1. Real-time = bounded worst-case, NOT fast average")
    print("  2. PREEMPT_RT: sleeping locks + threaded IRQs + priority inheritance")
    print("  3. Priority inversion solved by PI (boost L to H's priority)")
    print("  4. SCHED_FIFO for fixed prio, SCHED_DEADLINE for EDF")
    print("  5. cyclictest MAX latency is THE metric for RT")
    print("  6. RT throttling: safety net HFT disables on isolated cores")
    print("=" * 70)
