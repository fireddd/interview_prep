#!/usr/bin/env python3
"""
Day 13: Context Switching
=========================

Topics Covered:
    - What a context switch is and when it occurs
    - Anatomy of a context switch (register save/restore, TLB flush)
    - Direct costs vs indirect costs (cache/TLB pollution)
    - Voluntary vs involuntary context switches
    - TLB flush and PCID optimization
    - HFT perspective: why context switches are the enemy

Prerequisites: Day 12 (Scheduling Algorithms)

=============================================================================
SECTION 1: WHAT IS A CONTEXT SWITCH?
=============================================================================

A context switch is the act of saving the state of the currently running
process and loading the saved state of the next process to run. It is the
mechanism by which the OS multiplexes a single CPU core among multiple
processes (or threads).

When does a context switch happen?

    1. Timer interrupt fires (time slice expired)
    2. System call that blocks (read(), recv(), sleep())
    3. Voluntary yield (sched_yield())
    4. Higher-priority process arrives (preemption)
    5. Process terminates (exit())

    Process A running                    Process B running
    +-----------------+                  +-----------------+
    | User code       |                  | User code       |
    | executing...    |                  | executing...    |
    +-----------------+                  +-----------------+
           |                                    ^
           v  timer interrupt / syscall         |
    +-----------------+                  +-----------------+
    | SAVE state of A |  --------->      | LOAD state of B |
    | to A's PCB      |  scheduler       | from B's PCB    |
    +-----------------+  picks B         +-----------------+

The PCB (Process Control Block) -- called task_struct in Linux -- holds
the saved state: registers, program counter, stack pointer, page table
base, open file descriptors, signal masks, and more.


INTERVIEW: Q: What is a context switch and when does it happen?
           A: A context switch saves the entire CPU state (registers, PC,
              stack pointer) of the current process into its PCB and loads
              the saved state of the next process. It happens on: (1) timer
              interrupt (involuntary preemption), (2) blocking syscall
              (voluntary), (3) explicit yield, (4) preemption by a
              higher-priority process. The kernel scheduler decides which
              process runs next.


=============================================================================
SECTION 2: ANATOMY OF A CONTEXT SWITCH
=============================================================================

Step-by-step, what happens during a context switch on x86-64:

    (1) Save CPU registers (RAX, RBX, RCX, ..., R15) to current PCB
    (2) Save program counter (RIP) and stack pointer (RSP)
    (3) Update process state: RUNNING -> READY (preempted) or BLOCKED
    (4) Call the scheduler to select the next process
    (5) Load new process's registers from its PCB
    (6) Load new page table base register (CR3 on x86)
    (7) Flush TLB (partial or full, depending on PCID support)
    (8) Resume execution at new process's saved RIP

    Detailed save/restore flow:

    Process A (running)              Kernel                Process B (ready)
    ==================              ======                ================
    |                |              |    |                |                |
    | RAX=0x42       |  ------>     | (1) Save A's regs  |                |
    | RBX=0xFF       |              |     to A's PCB     |                |
    | RIP=0x401000   |              | (2) Save A's RIP   |                |
    | RSP=0x7FFF100  |              | (3) A -> READY     |                |
    | CR3=0xA000     |              | (4) Pick B         |                |
    |                |              | (5) Load B's regs  |  <------       |
    |                |              | (6) Load CR3=0xB00 |  RAX=0x99     |
    |                |              | (7) Flush TLB      |  RBX=0x11     |
    |                |              | (8) JMP to B's RIP |  RIP=0x402000 |
    |                |              |    |                |  RSP=0x7FFE200|
    ==================              ======                ================

    Key registers saved/restored:
    - General purpose: RAX, RBX, RCX, RDX, RSI, RDI, RBP, R8-R15
    - Stack pointer: RSP
    - Instruction pointer: RIP (via return address on kernel stack)
    - Flags: RFLAGS
    - Segment registers: CS, DS, SS, ES, FS, GS
    - FPU/SSE/AVX state: XMM0-15, YMM0-15 (eagerly saved via XSAVE since kernel ~4.14; lazy CR0.TS method abandoned due to Spectre mitigations)
    - Page table base: CR3


=============================================================================
SECTION 3: CONTEXT SWITCH COSTS
=============================================================================

    DIRECT COSTS (the switch itself):
    +---------------------------------+------------------+
    | Operation                       | Approx Cost      |
    +---------------------------------+------------------+
    | Save/restore registers          | ~0.5-1 us        |
    | TLB flush                       | ~0.1-0.5 us      |
    | Pipeline flush                  | ~0.1 us          |
    | Scheduler decision              | ~0.1-0.5 us      |
    +---------------------------------+------------------+
    | TOTAL DIRECT                    | ~1-3 us          |
    +---------------------------------+------------------+

    INDIRECT COSTS (the aftermath -- often 10-100x larger!):
    +---------------------------------+------------------+
    | Effect                          | Approx Cost      |
    +---------------------------------+------------------+
    | L1 cache warming (~10 misses)   | ~1-5 us          |
    | L2 cache warming (~50 misses)   | ~5-20 us         |
    | L3 cache warming (if evicted)   | ~10-50 us        |
    | TLB refill (hundreds of misses) | ~5-30 us         |
    | Branch predictor retraining     | ~1-10 us         |
    +---------------------------------+------------------+
    | TOTAL INDIRECT                  | ~10-100 us       |
    +---------------------------------+------------------+

The indirect costs dominate because after the switch, all caches contain
the PREVIOUS process's data. The new process must re-fetch everything
from slower memory levels. This is "cache pollution."


INTERVIEW: Q: What are the direct and indirect costs of a context switch?
           A: Direct costs (~1-3us): saving/restoring registers, flushing
              the TLB, flushing the pipeline, and running the scheduler.
              Indirect costs (~10-100us): cache pollution -- L1/L2/L3
              caches now contain the previous process's data, so the new
              process suffers cache misses on every access until its
              working set is re-loaded. TLB misses compound this since
              every virtual->physical translation must be re-walked.
              Branch predictor state is also lost. The indirect costs
              typically dominate by 10-100x.

INTERVIEW: Q: Why is cache pollution from context switches often more
              expensive than the switch itself?
           A: The register save/restore takes ~1us, but afterward the CPU
              caches (L1/L2/L3) are filled with the previous process's
              data. The new process's working set must be re-fetched from
              main memory. An L3 miss costs ~50ns, and a process with a
              1MB working set might need thousands of cache lines refilled.
              TLB entries are also flushed, causing page table walks (~100ns
              each) for every memory access until the TLB warms up. In
              total, this "cold cache" penalty is 10-100us -- dwarfing the
              1us register save.


=============================================================================
SECTION 4: VOLUNTARY VS INVOLUNTARY SWITCHES
=============================================================================

    Voluntary context switch:
        The process ITSELF gives up the CPU by:
        - Calling a blocking syscall (read, recv, sleep, futex_wait)
        - Calling sched_yield()
        - Waiting on a mutex or condition variable

    Involuntary context switch:
        The KERNEL forces the switch because:
        - Timer interrupt fired (time slice expired)
        - A higher-priority process became runnable
        - The process exceeded its CPU quota (cgroups)

    Monitoring (Linux):
        $ cat /proc/[pid]/status | grep ctxt
        voluntary_ctxt_switches:    1042
        nonvoluntary_ctxt_switches: 17

    Monitoring (macOS):
        Use getrusage(RUSAGE_SELF):
        - ru_nvcsw:  voluntary context switches
        - ru_nivcsw: involuntary context switches

    What the ratio tells you:
    +-------------------+------------------+---------------------------+
    | Workload Type     | Vol >> Invol     | Invol >> Vol              |
    +-------------------+------------------+---------------------------+
    | I/O-bound process | High voluntary   | Low involuntary           |
    |                   | (blocks on I/O)  | (rarely preempted)        |
    +-------------------+------------------+---------------------------+
    | CPU-bound process | Low voluntary    | High involuntary          |
    |                   | (never blocks)   | (preempted by timer)      |
    +-------------------+------------------+---------------------------+

INTERVIEW: Q: What's the difference between voluntary and involuntary
              context switches?
           A: Voluntary switches occur when a process explicitly gives up
              the CPU -- calling a blocking syscall (read, recv, sleep) or
              sched_yield(). The process CHOSE to stop. Involuntary
              switches are forced by the kernel -- the timer interrupt
              fired (time slice expired) or a higher-priority process
              preempted it. In HFT, involuntary switches are the enemy:
              they mean something interrupted your latency-critical thread.
              Monitor via /proc/[pid]/status on Linux or getrusage() on
              both platforms.


=============================================================================
SECTION 5: TLB FLUSH AND PCID
=============================================================================

Why does a context switch flush the TLB?

    Each process has its own virtual address space (its own page tables).
    The TLB caches virtual->physical translations. If we switch to a
    different process without flushing, the TLB would return WRONG
    physical addresses (from the old process's page tables).

    Without PCID:
        Process A: VA 0x1000 -> PA 0x5000  (in TLB)
        Context switch to Process B
        Process B: VA 0x1000 -> PA 0x9000  (DIFFERENT mapping!)
        --> Must flush entire TLB to avoid using A's stale entries

    With PCID (Process Context Identifiers):
        TLB entries are TAGGED with a process ID (PCID, 12-bit, up to 4096)
        Process A: VA 0x1000 -> PA 0x5000  [PCID=1]
        Process B: VA 0x1000 -> PA 0x9000  [PCID=2]
        --> No flush needed! TLB checks PCID tag on lookup.
        --> Switching back to A finds its entries still cached.

    PCID support:
    - Available on Intel since Westmere (2010), AMD since Zen
    - Linux kernel support since 4.14 (2017)
    - Stored in CR3[11:0] on x86-64
    - Reduces context switch cost significantly on workloads with
      frequent switching

INTERVIEW: Q: How does PCID reduce context switch cost?
           A: Without PCID, every context switch must flush the entire TLB
              because the new process has different page tables. After the
              flush, every memory access causes a TLB miss and expensive
              page table walk. With PCID (Process Context Identifiers),
              each TLB entry is tagged with a 12-bit ID identifying which
              process it belongs to. On context switch, the CPU just
              changes the active PCID in CR3 -- no flush needed. When
              switching back to a previous process, its TLB entries may
              still be cached. This eliminates the TLB warm-up cost that
              dominates context switch overhead.


=============================================================================
SECTION 6: HFT PERSPECTIVE
=============================================================================

Every context switch is a latency disaster in HFT:

    Direct cost:    1-10 us of wasted time doing bookkeeping
    Cache pollution: L1/L2/L3 now contain wrong data
    TLB pollution:  Every memory access is a TLB miss
    Branch pred:    Predictor state is from the wrong program

    In a hot trading loop, ONE involuntary context switch can cause a
    100+ us latency spike while the cache warms back up.

    The HFT solution: eliminate context switches entirely.

    +---------------------------------------------+
    | HFT Context Switch Elimination Playbook     |
    +---------------------------------------------+
    | 1. isolcpus=2,3     -- Remove from scheduler|
    | 2. SCHED_FIFO       -- No time-slice preempt|
    | 3. CPU pinning       -- taskset/sched_setaff |
    | 4. No blocking calls -- busy-poll everything |
    | 5. No memory alloc   -- pre-allocate all     |
    | 6. No syscalls       -- mmap, DPDK, io_uring |
    | 7. nohz_full         -- No timer interrupts  |
    +---------------------------------------------+

    Result: Your trading thread gets a CPU core ALL TO ITSELF.
    Zero context switches. Zero cache pollution. Deterministic latency.

INTERVIEW: Q: How do you minimize context switches for a latency-sensitive
              thread?
           A: Pin the thread to an isolated core (isolcpus + taskset),
              set SCHED_FIFO priority so it is never preempted by normal
              processes, use nohz_full to eliminate timer tick interrupts,
              and avoid ALL blocking calls (use busy-polling for I/O,
              pre-allocate memory, minimize syscalls). The goal is that
              the thread never voluntarily or involuntarily yields the CPU.
              Monitor nonvoluntary_ctxt_switches in /proc/[pid]/status --
              it should be zero during steady-state operation.

=============================================================================
DEMOS BELOW
=============================================================================
"""

import os
import sys
import time
import threading
import multiprocessing
import platform
import resource
import collections
import struct

IS_LINUX = platform.system() == 'Linux'
IS_MACOS = platform.system() == 'Darwin'


# ===========================================================================
# DEMO 1: Measure context switch time via pipe ping-pong
# ===========================================================================

def demo_1_pipe_pingpong_context_switch():
    """
    Measure context switch time using pipe ping-pong between two processes.

    Method: Parent writes a byte to pipe, child reads it and writes back.
    The round-trip time includes two context switches (parent->child and
    child->parent), so we divide by 2 for an estimate of one switch.

    Uses multiprocessing for cross-platform compatibility.
    """
    print("DEMO 1: Pipe Ping-Pong Context Switch Measurement")
    print("-" * 40)

    iterations = 10000
    print(f"    Running {iterations} ping-pong iterations between two processes...")

    # Create two pipes: parent->child and child->parent
    parent_to_child_r, parent_to_child_w = os.pipe()
    child_to_parent_r, child_to_parent_w = os.pipe()

    def child_worker(p2c_r, c2p_w, n_iters):
        """Child: read a byte, write a byte back."""
        for _ in range(n_iters):
            os.read(p2c_r, 1)
            os.write(c2p_w, b'\x00')
        os.close(p2c_r)
        os.close(c2p_w)

    # Spawn child process
    child = multiprocessing.Process(
        target=child_worker,
        args=(parent_to_child_r, child_to_parent_w, iterations)
    )
    child.start()

    # Close child's ends in the parent
    os.close(parent_to_child_r)
    os.close(child_to_parent_w)

    # Warm up
    for _ in range(100):
        os.write(parent_to_child_w, b'\x00')
        os.read(child_to_parent_r, 1)

    # Measure
    latencies = []
    for _ in range(iterations - 100):
        t0 = time.monotonic_ns()
        os.write(parent_to_child_w, b'\x00')
        os.read(child_to_parent_r, 1)
        t1 = time.monotonic_ns()
        latencies.append(t1 - t0)

    os.close(parent_to_child_w)
    os.close(child_to_parent_r)
    child.join(timeout=5)

    # Each round trip = 2 context switches, so divide by 2
    switch_times = [lat / 2 for lat in latencies]
    switch_times.sort()

    n = len(switch_times)
    min_ns = switch_times[0]
    median_ns = switch_times[n // 2]
    mean_ns = sum(switch_times) / n
    p99_ns = switch_times[int(n * 0.99)]
    max_ns = switch_times[-1]

    print(f"\n    Context Switch Time Estimates (nanoseconds):")
    print(f"    {'Min':>10}: {min_ns:>10,.0f} ns  ({min_ns/1000:.1f} us)")
    print(f"    {'Median':>10}: {median_ns:>10,.0f} ns  ({median_ns/1000:.1f} us)")
    print(f"    {'Mean':>10}: {mean_ns:>10,.0f} ns  ({mean_ns/1000:.1f} us)")
    print(f"    {'P99':>10}: {p99_ns:>10,.0f} ns  ({p99_ns/1000:.1f} us)")
    print(f"    {'Max':>10}: {max_ns:>10,.0f} ns  ({max_ns/1000:.1f} us)")

    print(f"\n    Note: This includes pipe I/O overhead, so actual context")
    print(f"    switch time is somewhat lower. But the relative magnitudes")
    print(f"    and tail latency patterns are representative.")


# ===========================================================================
# DEMO 2: Read context switch counts from the OS
# ===========================================================================

def demo_2_context_switch_counts():
    """
    Read and display context switch counts.

    On Linux: /proc/[pid]/status (voluntary_ctxt_switches, nonvoluntary_ctxt_switches)
    On macOS: resource.getrusage() (ru_nvcsw, ru_nivcsw)
    """
    print("DEMO 2: Context Switch Counts")
    print("-" * 40)

    def get_switch_counts():
        """Get voluntary and involuntary context switch counts."""
        if IS_LINUX:
            try:
                with open(f"/proc/{os.getpid()}/status", "r") as f:
                    vol = invol = 0
                    for line in f:
                        if line.startswith("voluntary_ctxt_switches:"):
                            vol = int(line.split(":")[1].strip())
                        elif line.startswith("nonvoluntary_ctxt_switches:"):
                            invol = int(line.split(":")[1].strip())
                    return vol, invol
            except (FileNotFoundError, ValueError):
                pass
        # macOS or fallback
        usage = resource.getrusage(resource.RUSAGE_SELF)
        return usage.ru_nvcsw, usage.ru_nivcsw

    # Snapshot before I/O work
    vol_before, invol_before = get_switch_counts()
    print(f"    BEFORE I/O work:")
    print(f"      Voluntary context switches:   {vol_before:>8}")
    print(f"      Involuntary context switches:  {invol_before:>8}")

    # Do some I/O work to trigger voluntary context switches
    print(f"\n    Doing I/O work (file reads, sleeps)...")
    for i in range(50):
        time.sleep(0.001)  # 1ms sleep = voluntary yield
    # Also do some file I/O
    for i in range(100):
        try:
            with open(os.devnull, "r") as f:
                f.read()
        except OSError:
            pass

    vol_after, invol_after = get_switch_counts()
    print(f"\n    AFTER I/O work:")
    print(f"      Voluntary context switches:   {vol_after:>8}  (+{vol_after - vol_before})")
    print(f"      Involuntary context switches:  {invol_after:>8}  (+{invol_after - invol_before})")

    print(f"\n    The voluntary count increased because sleep() and file I/O")
    print(f"    cause the process to block, triggering voluntary context switches.")

    if IS_LINUX:
        print(f"\n    Source: /proc/{os.getpid()}/status")
    else:
        print(f"\n    Source: resource.getrusage(RUSAGE_SELF)")


# ===========================================================================
# DEMO 3: Cache pollution effect demonstration
# ===========================================================================

def demo_3_cache_pollution_effect():
    """
    Demonstrate the cache pollution cost of context switches.

    Warm the cache with one array, then simulate 'pollution' by touching
    a different large array (like another process's working set), then
    time how long it takes to re-access the original array.
    """
    print("DEMO 3: Cache Pollution Effect")
    print("-" * 40)

    # Size chosen to exceed L1 (typically 32-64KB) and fit in L2/L3
    array_size = 1024 * 1024  # 1MB
    trials = 5

    print(f"    Array size: {array_size // 1024} KB")
    print(f"    Trials: {trials}")
    print()

    # Our "process A" working set
    array_a = bytearray(array_size)
    # Our "process B" working set (the polluter)
    array_b = bytearray(array_size)

    def sum_array(arr):
        """Touch every cache line in the array (64-byte stride)."""
        total = 0
        for i in range(0, len(arr), 64):
            total += arr[i]
        return total

    warm_times = []
    cold_times = []

    for trial in range(trials):
        # Step 1: Warm cache with array_a
        sum_array(array_a)

        # Step 2: Time access to array_a (cache is warm)
        t0 = time.monotonic_ns()
        sum_array(array_a)
        t1 = time.monotonic_ns()
        warm_time = t1 - t0

        # Step 3: Pollute cache by touching array_b (simulates context switch)
        sum_array(array_b)

        # Step 4: Time access to array_a again (cache is cold/polluted)
        t2 = time.monotonic_ns()
        sum_array(array_a)
        t3 = time.monotonic_ns()
        cold_time = t3 - t2

        warm_times.append(warm_time)
        cold_times.append(cold_time)

    avg_warm = sum(warm_times) / len(warm_times)
    avg_cold = sum(cold_times) / len(cold_times)
    slowdown = avg_cold / avg_warm if avg_warm > 0 else 0

    print(f"    {'Trial':>6} | {'Cache Warm':>14} | {'Cache Cold':>14} | {'Slowdown':>10}")
    print(f"    {'-'*6}-+-{'-'*14}-+-{'-'*14}-+-{'-'*10}")
    for i in range(trials):
        ratio = cold_times[i] / warm_times[i] if warm_times[i] > 0 else 0
        print(f"    {i+1:>6} | {warm_times[i]/1000:>11.1f} us | "
              f"{cold_times[i]/1000:>11.1f} us | {ratio:>9.2f}x")

    print(f"\n    Average warm: {avg_warm/1000:>10.1f} us")
    print(f"    Average cold: {avg_cold/1000:>10.1f} us")
    print(f"    Slowdown:     {slowdown:>10.2f}x")

    print(f"\n    This demonstrates why indirect context switch costs dominate.")
    print(f"    The 'cold cache' penalty after another process pollutes the")
    print(f"    cache can be many times larger than the switch itself.")


# ===========================================================================
# DEMO 4: Voluntary vs involuntary switch rates by workload type
# ===========================================================================

def demo_4_voluntary_vs_involuntary():
    """
    Compare voluntary vs involuntary context switch rates for
    CPU-bound vs I/O-bound workloads.
    """
    print("DEMO 4: Voluntary vs Involuntary by Workload Type")
    print("-" * 40)

    duration = 1.0  # seconds to run each workload

    def cpu_bound_worker(result_dict, name):
        """CPU-bound: burn cycles, never block."""
        usage_before = resource.getrusage(resource.RUSAGE_SELF)
        deadline = time.monotonic() + duration
        count = 0
        while time.monotonic() < deadline:
            # Pure computation, no syscalls
            count += 1
            _ = count * count
        usage_after = resource.getrusage(resource.RUSAGE_SELF)
        result_dict[name] = {
            'voluntary': usage_after.ru_nvcsw - usage_before.ru_nvcsw,
            'involuntary': usage_after.ru_nivcsw - usage_before.ru_nivcsw,
            'work_units': count,
        }

    def io_bound_worker(result_dict, name):
        """I/O-bound: frequently block on sleep/file I/O."""
        usage_before = resource.getrusage(resource.RUSAGE_SELF)
        deadline = time.monotonic() + duration
        count = 0
        while time.monotonic() < deadline:
            time.sleep(0.001)  # 1ms sleep = voluntary yield
            count += 1
        usage_after = resource.getrusage(resource.RUSAGE_SELF)
        result_dict[name] = {
            'voluntary': usage_after.ru_nvcsw - usage_before.ru_nvcsw,
            'involuntary': usage_after.ru_nivcsw - usage_before.ru_nivcsw,
            'work_units': count,
        }

    # Use multiprocessing Manager for shared results
    manager = multiprocessing.Manager()
    results = manager.dict()

    print(f"    Running CPU-bound and I/O-bound workers for {duration}s each...\n")

    # Run CPU-bound worker
    cpu_proc = multiprocessing.Process(
        target=cpu_bound_worker, args=(results, 'cpu_bound')
    )
    cpu_proc.start()
    cpu_proc.join(timeout=duration + 5)

    # Run I/O-bound worker
    io_proc = multiprocessing.Process(
        target=io_bound_worker, args=(results, 'io_bound')
    )
    io_proc.start()
    io_proc.join(timeout=duration + 5)

    print(f"    {'Workload':>12} | {'Voluntary':>12} | {'Involuntary':>12} | {'Ratio (V/I)':>12}")
    print(f"    {'-'*12}-+-{'-'*12}-+-{'-'*12}-+-{'-'*12}")

    for label in ['cpu_bound', 'io_bound']:
        if label in results:
            r = results[label]
            vol = r['voluntary']
            invol = r['involuntary']
            ratio = f"{vol/invol:.1f}" if invol > 0 else "inf"
            display = label.replace('_', '-')
            print(f"    {display:>12} | {vol:>12} | {invol:>12} | {ratio:>12}")
        else:
            print(f"    {label:>12} | {'(no data)':>12} | {'(no data)':>12} |")

    print(f"\n    CPU-bound: mostly INVOLUNTARY switches (timer preemption).")
    print(f"    I/O-bound: mostly VOLUNTARY switches (blocking on sleep/IO).")
    print(f"    In HFT, high involuntary counts on your trading thread means")
    print(f"    something is preempting it -- investigate immediately.")


# ===========================================================================
# DEMO 5: Thread vs process context switch cost
# ===========================================================================

def demo_5_thread_vs_process_switch():
    """
    Compare thread context switch (same address space, no TLB flush)
    vs process context switch (different address space, TLB flush).
    """
    print("DEMO 5: Thread vs Process Context Switch Cost")
    print("-" * 40)

    iterations = 5000

    # ----- Thread switch measurement (pipe ping-pong between threads) -----
    print(f"    Measuring thread switch cost ({iterations} iterations)...")

    thread_r1, thread_w1 = os.pipe()  # main -> child thread
    thread_r2, thread_w2 = os.pipe()  # child thread -> main

    thread_ready = threading.Event()
    thread_stop = threading.Event()

    def thread_worker():
        """Thread child: read a byte, write a byte back."""
        thread_ready.set()
        while not thread_stop.is_set():
            try:
                data = os.read(thread_r1, 1)
                if not data:
                    break
                os.write(thread_w2, b'\x00')
            except OSError:
                break

    worker = threading.Thread(target=thread_worker, daemon=True)
    worker.start()
    thread_ready.wait(timeout=2)

    # Warm up
    for _ in range(100):
        os.write(thread_w1, b'\x00')
        os.read(thread_r2, 1)

    thread_latencies = []
    for _ in range(iterations):
        t0 = time.monotonic_ns()
        os.write(thread_w1, b'\x00')
        os.read(thread_r2, 1)
        t1 = time.monotonic_ns()
        thread_latencies.append((t1 - t0) / 2)  # divide by 2 for one switch

    thread_stop.set()
    os.close(thread_w1)
    os.close(thread_r2)
    worker.join(timeout=2)
    try:
        os.close(thread_r1)
        os.close(thread_w2)
    except OSError:
        pass

    # ----- Process switch measurement (pipe ping-pong between processes) -----
    print(f"    Measuring process switch cost ({iterations} iterations)...")

    proc_p2c_r, proc_p2c_w = os.pipe()
    proc_c2p_r, proc_c2p_w = os.pipe()

    def proc_worker(p2c_r, c2p_w, n_iters):
        """Process child: read a byte, write a byte back."""
        for _ in range(n_iters + 100):  # +100 for warmup
            try:
                data = os.read(p2c_r, 1)
                if not data:
                    break
                os.write(c2p_w, b'\x00')
            except OSError:
                break
        os.close(p2c_r)
        os.close(c2p_w)

    child = multiprocessing.Process(
        target=proc_worker,
        args=(proc_p2c_r, proc_c2p_w, iterations)
    )
    child.start()
    os.close(proc_p2c_r)
    os.close(proc_c2p_w)

    # Warm up
    for _ in range(100):
        os.write(proc_p2c_w, b'\x00')
        os.read(proc_c2p_r, 1)

    proc_latencies = []
    for _ in range(iterations):
        t0 = time.monotonic_ns()
        os.write(proc_p2c_w, b'\x00')
        os.read(proc_c2p_r, 1)
        t1 = time.monotonic_ns()
        proc_latencies.append((t1 - t0) / 2)

    os.close(proc_p2c_w)
    os.close(proc_c2p_r)
    child.join(timeout=5)

    # ----- Compare results -----
    thread_latencies.sort()
    proc_latencies.sort()

    def stats(data):
        n = len(data)
        return {
            'min': data[0],
            'median': data[n // 2],
            'mean': sum(data) / n,
            'p99': data[int(n * 0.99)],
            'max': data[-1],
        }

    ts = stats(thread_latencies)
    ps = stats(proc_latencies)

    print(f"\n    {'Metric':>10} | {'Thread Switch':>15} | {'Process Switch':>15} | {'Ratio':>8}")
    print(f"    {'-'*10}-+-{'-'*15}-+-{'-'*15}-+-{'-'*8}")
    for metric in ['min', 'median', 'mean', 'p99', 'max']:
        t_val = ts[metric]
        p_val = ps[metric]
        ratio = p_val / t_val if t_val > 0 else 0
        print(f"    {metric:>10} | {t_val/1000:>12.1f} us | {p_val/1000:>12.1f} us | {ratio:>7.2f}x")

    print(f"\n    Thread switches are faster because they share the same address")
    print(f"    space -- no TLB flush, no CR3 reload, shared page tables.")
    print(f"    Process switches require loading a new CR3 and (without PCID)")
    print(f"    flushing the entire TLB.")


# ===========================================================================
# MAIN
# ===========================================================================

if __name__ == "__main__":
    # Guard for multiprocessing on macOS
    multiprocessing.set_start_method('spawn', force=True)

    print("\n" + "=" * 60)
    print("  DAY 13: CONTEXT SWITCHING")
    print("=" * 60 + "\n")

    print(f"  Platform: {platform.system()} {platform.release()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  PID:      {os.getpid()}")
    print(f"  CPUs:     {os.cpu_count()}")
    print()

    demos = [
        ("1. Pipe Ping-Pong Context Switch", demo_1_pipe_pingpong_context_switch),
        ("2. Context Switch Counts", demo_2_context_switch_counts),
        ("3. Cache Pollution Effect", demo_3_cache_pollution_effect),
        ("4. Voluntary vs Involuntary", demo_4_voluntary_vs_involuntary),
        ("5. Thread vs Process Switch", demo_5_thread_vs_process_switch),
    ]

    for i, (name, func) in enumerate(demos):
        if i > 0:
            print("=" * 60)
        try:
            func()
        except Exception as e:
            print(f"\n  [ERROR] {name}: {e}")
            import traceback
            traceback.print_exc()
        print()

    # -------------------------------------------------------------------
    # KEY TAKEAWAYS
    # -------------------------------------------------------------------
    print("=" * 60)
    print("  KEY TAKEAWAYS")
    print("=" * 60)

    takeaways = [
        "Context switch = save current process state + load next process\n"
        "    state. Takes 1-10us direct cost.",

        "Indirect costs (cache/TLB pollution) are typically 10-100x\n"
        "    larger than direct costs.",

        "Voluntary switches happen when a process blocks (I/O, sleep,\n"
        "    yield). Involuntary happen on timer interrupt or preemption.",

        "TLB flush on context switch is expensive; PCID on modern x86\n"
        "    CPUs mitigates this with tagged TLB entries.",

        "Thread switches within the same process are cheaper than process\n"
        "    switches (no TLB flush, shared address space).",

        "In HFT: pin critical threads to isolated cores (isolcpus +\n"
        "    SCHED_FIFO) to eliminate context switches entirely.",

        "Monitor /proc/[pid]/status context switch counters to detect\n"
        "    unexpected scheduling interference.",
    ]

    for i, takeaway in enumerate(takeaways, 1):
        print(f"\n  {i}. {takeaway}")

    print("\n" + "=" * 60)
    print("  Next: Day 14 -- Multiprocessor Scheduling")
    print("=" * 60)


# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, Ch. 6 "Mechanism: Limited Direct Execution" — how the kernel
#   saves/restores register state to switch between processes.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-mechanisms.pdf
# - Li, Ding & Shen, "Quantifying the Cost of a Context Switch" (2007) —
#   measures the indirect cache/TLB pollution cost beyond the direct
#   register save/restore.
#   https://www.usenix.org/legacy/events/expcs07/papers/2-li.pdf
# =============================================================================
