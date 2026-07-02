"""
Exercise -- Bonus 02: "What Happens When" Deep Dives
=====================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_02.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: When malloc(16) is called in a program using glibc (>= 2.26), what
    is the FIRST place the allocator looks for a free chunk?
    A) The kernel's page allocator via brk()
    B) The thread-local tcache bin for the appropriate size class
    C) The arena's unsorted bin
    D) A memory-mapped region obtained via mmap()

Q2: During a TCP send(), at which layer is data segmented into
    MSS-sized chunks?
    A) The socket layer, before entering the kernel
    B) The IP layer, as part of IP fragmentation
    C) The TCP layer, which segments data based on the negotiated MSS
    D) The NIC driver, using TCP Segmentation Offload (TSO)

Q3: Which step in a context switch is MOST expensive on CPUs without
    PCID (Process-Context Identifier) support?
    A) Saving general-purpose registers (RAX-R15)
    B) Switching the kernel stack pointer
    C) Writing CR3 (page table base) which triggers a full TLB flush
    D) Saving the FPU state with XSAVE

Q4: In the Linux packet receive path, what is the purpose of NAPI
    (New API)?
    A) It replaces TCP with a faster protocol for local communication
    B) It switches from interrupt-driven to polling mode under high
       packet rates, processing packets in batches to reduce IRQ overhead
    C) It bypasses the kernel network stack entirely for HFT applications
    D) It pre-allocates socket buffers at boot time to avoid runtime
       allocation

Q5: Why do HFT firms prefer jemalloc or tcmalloc over glibc's
    ptmalloc2 for multi-threaded trading systems?
    A) jemalloc and tcmalloc support larger allocation sizes
    B) jemalloc and tcmalloc have finer-grained locking (per-size-class
       or lock-free thread caches) which reduces contention and latency
       spikes under concurrent allocation
    C) glibc ptmalloc2 cannot allocate memory larger than 1MB
    D) jemalloc and tcmalloc use less total memory in all cases

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  The tcache (thread cache) is checked first. It is per-thread
        and lock-free, providing O(1) allocation in ~5-10ns. Only on
        a tcache miss does the allocator fall through to arena bins,
        and only when those are exhausted does it call brk()/mmap().

Q2 = C  TCP segments data based on the MSS (Maximum Segment Size),
        typically 1460 bytes for standard Ethernet (1500 MTU - 20B IP
        - 20B TCP). IP fragmentation is a separate, less efficient
        mechanism. TSO offloads segmentation to the NIC but the logical
        decision happens at the TCP layer.

Q3 = C  Writing CR3 invalidates the entire TLB on CPUs without PCID.
        The subsequent TLB refill misses cost ~1000-5000 cycles as every
        memory access must walk the page table. PCID tags TLB entries
        with a process ID, avoiding the flush entirely.

Q4 = B  NAPI starts in interrupt mode. When the first packet arrives,
        the hard IRQ handler disables further interrupts and schedules
        a softIRQ poll loop. The poll loop processes up to 64 packets
        per batch, amortizing interrupt overhead. When the ring is
        empty, it re-enables interrupts. This prevents interrupt
        livelock under high packet rates.

Q5 = B  ptmalloc2 uses per-arena mutexes, causing threads to contend
        when allocating concurrently. jemalloc uses per-size-class locks
        (finer granularity) and tcmalloc uses per-thread caches with
        lock-free fast paths. Both reduce worst-case latency from
        ~10-100us (lock contention) to ~5-15ns (thread-local fast path).
"""

import ctypes
import ctypes.util
import os
import platform
import resource
import socket
import sys
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Trace malloc -- Order the Steps of malloc(16)
# =============================================================================

def exercise_1():
    """
    The steps of malloc(16) are listed below in WRONG order.
    TODO: Return a list of the step numbers in the CORRECT order.

    Steps (unordered):
      1. Kernel allocates physical page on first access (page fault)
      2. Allocator checks thread-local tcache for free chunk
      3. Allocator calls brk() to extend the heap
      4. Allocator checks arena bins (fastbin, smallbin, unsorted)
      5. Kernel creates virtual address mapping (VMA)
      6. Allocator splits a larger free chunk (top chunk)

    Correct order: tcache -> arena bins -> split chunk -> brk -> VMA -> page fault

    Return the ordered list, e.g., [2, 4, 6, 3, 5, 1].
    """
    # TODO: Put the step numbers in the correct order
    correct_order = []  # TODO: fill in
    pass


# =============================================================================
# EXERCISE 2: TCP send() Path -- Identify Layers and Buffers
# =============================================================================

def exercise_2():
    """
    Create a TCP socket pair over loopback. For each of the following,
    print the value:
      a) SO_SNDBUF size (send buffer)
      b) SO_RCVBUF size (receive buffer)
      c) Whether TCP_NODELAY is enabled
      d) Time to send 1000 bytes through the connection

    TODO:
      1. Create server socket, bind to loopback, listen
      2. Connect client socket
      3. Accept connection
      4. Query and print SO_SNDBUF, SO_RCVBUF, TCP_NODELAY
      5. Measure send + recv round-trip for 1000 bytes
    """
    # TODO: implement the socket pair and measurements
    pass


# =============================================================================
# EXERCISE 3: Context Switch -- Measure and Analyze Cost
# =============================================================================

def exercise_3():
    """
    Measure context switch overhead using pipe ping-pong.

    TODO:
      1. Create two pipes (r1,w1) and (r2,w2)
      2. Fork a child process
      3. Child: read from r1, write to w2 (repeat N times)
      4. Parent: write to w1, read from r2 (repeat N times)
      5. Each round-trip = 2 context switches
      6. Compute and print ns per context switch

    Use N=5000 iterations.
    Print: total time, number of context switches, ns per switch.
    """
    # TODO: implement pipe ping-pong context switch measurement
    pass


# =============================================================================
# EXERCISE 4: Packet Receive -- Order Steps from NIC to Userspace
# =============================================================================

def exercise_4():
    """
    The steps of packet reception are listed below in WRONG order.
    TODO: Return a list of the step numbers in the CORRECT order.

    Steps (unordered):
      1. TCP layer: 4-tuple socket lookup, sequence validation
      2. Hard IRQ handler: disable interrupts, schedule NAPI
      3. copy_to_user: kernel buffer to userspace
      4. NIC writes packet to ring buffer via DMA
      5. NAPI poll loop: process packets in batch, alloc sk_buff
      6. IP layer: validate header, route lookup
      7. Wake blocked process (if in recv/epoll_wait)
      8. Socket receive buffer: enqueue data
      9. Ethernet layer: strip L2 header, determine protocol

    Correct order: NIC DMA -> hard IRQ -> NAPI -> Ethernet -> IP -> TCP
                   -> socket buf -> wake process -> copy_to_user

    Return the ordered list.
    """
    # TODO: Put the step numbers in the correct order
    correct_order = []  # TODO: fill in
    pass


# =============================================================================
# EXERCISE 5: HFT Bottleneck Analysis
# =============================================================================

def exercise_5():
    """
    Given the following HFT scenario, identify which "what happens when"
    bottleneck is the PRIMARY problem and explain why.

    Scenario: A trading system has a tick-to-trade target of 3 microseconds.
    Profiling reveals:
      - Memory allocations on the hot path: 2 malloc calls per trade
      - Using kernel TCP stack (not kernel bypass)
      - Trading threads share cores with logging threads
      - Using interrupt-driven packet reception

    TODO:
      1. For each bottleneck, estimate the latency cost (in us)
      2. Sum the total estimated latency
      3. Identify which single change would have the BIGGEST impact
      4. Print your analysis

    Fill in the dictionary below with your estimates.
    """
    bottlenecks = {
        "malloc_per_trade_us": 0.0,       # TODO: estimate cost of 2 mallocs
        "kernel_tcp_send_us": 0.0,         # TODO: estimate kernel TCP send
        "context_switch_risk_us": 0.0,     # TODO: estimate context switch cost
        "interrupt_recv_us": 0.0,          # TODO: estimate interrupt-driven recv
    }
    total_us = 0.0  # TODO: sum all bottlenecks
    biggest_bottleneck = ""  # TODO: which one to fix first?
    biggest_fix = ""  # TODO: what is the fix?

    # TODO: Print your analysis
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Solution: Order the malloc(16) steps correctly."""
    print("--- Solution 1: malloc(16) Step Order ---\n")

    correct_order = [2, 4, 6, 3, 5, 1]

    step_descriptions = {
        1: "Kernel allocates physical page on first access (page fault)",
        2: "Allocator checks thread-local tcache for free chunk",
        3: "Allocator calls brk() to extend the heap",
        4: "Allocator checks arena bins (fastbin, smallbin, unsorted)",
        5: "Kernel creates virtual address mapping (VMA)",
        6: "Allocator splits a larger free chunk (top chunk)",
    }

    print("  Correct order of malloc(16) steps:")
    for i, step_num in enumerate(correct_order, 1):
        print(f"    {i}. [Step {step_num}] {step_descriptions[step_num]}")

    print("""
  Explanation:
    - tcache is checked FIRST (per-thread, no locks, ~5-10ns)
    - On tcache miss, arena bins are searched (fastbin for small sizes)
    - If no free chunk fits, a larger chunk is split
    - Only if arena is exhausted, brk() extends the heap (syscall)
    - brk() creates virtual mapping but NO physical page yet
    - Physical page allocated on first write (demand paging)
    - HFT: pre-allocate everything so steps 3-6 never happen on hot path
""")


def solution_2():
    """Solution: TCP send path with socket inspection."""
    print("--- Solution 2: TCP send() Path Analysis ---\n")

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.listen(1)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    conn, _ = server.accept()

    # a) SO_SNDBUF
    sndbuf = client.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    print(f"  SO_SNDBUF (send buffer):  {sndbuf:>10,} bytes")

    # b) SO_RCVBUF
    rcvbuf = conn.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    print(f"  SO_RCVBUF (recv buffer):  {rcvbuf:>10,} bytes")

    # c) TCP_NODELAY
    nodelay = client.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
    print(f"  TCP_NODELAY:              {'ON' if nodelay else 'OFF'}")

    # Enable TCP_NODELAY (HFT standard)
    client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    # d) Measure send + recv for 1000 bytes
    payload = b"X" * 1000
    iterations = 5000

    # Warmup
    for _ in range(500):
        client.sendall(payload)
        conn.recv(len(payload))

    start = time.perf_counter_ns()
    for _ in range(iterations):
        client.sendall(payload)
        conn.recv(len(payload))
    elapsed = time.perf_counter_ns() - start

    ns_per_rt = elapsed // iterations
    print(f"\n  Send 1000B round-trip ({iterations} iters): {ns_per_rt:,} ns "
          f"({ns_per_rt/1000:.1f} us)")

    print("""
  Path: send() -> copy_from_user -> socket buf -> TCP segment (1 MSS)
        -> IP header -> Ethernet -> loopback driver -> IP -> TCP
        -> socket recv buf -> wake -> copy_to_user -> recv()
""")

    client.close()
    conn.close()
    server.close()


def solution_3():
    """Solution: Context switch measurement via pipe ping-pong."""
    print("--- Solution 3: Context Switch Measurement ---\n")

    N = 5000

    r1, w1 = os.pipe()
    r2, w2 = os.pipe()

    pid = os.fork()

    if pid == 0:
        # Child
        os.close(w1)
        os.close(r2)
        for _ in range(N):
            os.read(r1, 1)
            os.write(w2, b"y")
        os.close(r1)
        os.close(w2)
        os._exit(0)
    else:
        # Parent
        os.close(r1)
        os.close(w2)

        # Warmup
        for _ in range(50):
            os.write(w1, b"x")
            os.read(r2, 1)

        start = time.perf_counter_ns()
        for _ in range(N):
            os.write(w1, b"x")
            os.read(r2, 1)
        elapsed = time.perf_counter_ns() - start

        os.close(w1)
        os.close(r2)
        os.waitpid(pid, 0)

        total_switches = N * 2
        ns_per_switch = elapsed / total_switches

        print(f"  Iterations:         {N:,}")
        print(f"  Total ctx switches: {total_switches:,}")
        print(f"  Total time:         {elapsed / 1_000_000:.2f} ms")
        print(f"  Per context switch: {ns_per_switch:.0f} ns "
              f"({ns_per_switch / 1000:.2f} us)")
        print(f"""
  This measures the MINIMUM context switch cost (pipe forces a switch).
  Real-world cost is higher due to cache pollution and TLB refill.
  HFT target: ZERO context switches on the hot path (isolcpus + pinning).
""")


def solution_4():
    """Solution: Order the packet receive steps correctly."""
    print("--- Solution 4: Packet Receive Step Order ---\n")

    correct_order = [4, 2, 5, 9, 6, 1, 8, 7, 3]

    step_descriptions = {
        1: "TCP layer: 4-tuple socket lookup, sequence validation",
        2: "Hard IRQ handler: disable interrupts, schedule NAPI",
        3: "copy_to_user: kernel buffer to userspace",
        4: "NIC writes packet to ring buffer via DMA",
        5: "NAPI poll loop: process packets in batch, alloc sk_buff",
        6: "IP layer: validate header, route lookup",
        7: "Wake blocked process (if in recv/epoll_wait)",
        8: "Socket receive buffer: enqueue data",
        9: "Ethernet layer: strip L2 header, determine protocol",
    }

    print("  Correct order of packet receive steps:")
    for i, step_num in enumerate(correct_order, 1):
        print(f"    {i}. [Step {step_num}] {step_descriptions[step_num]}")

    print("""
  Explanation:
    NIC DMA (hardware) -> Hard IRQ (minimal, schedule NAPI) ->
    NAPI poll (batch process, alloc sk_buff) ->
    Ethernet (strip L2, classify) -> IP (validate, route) ->
    TCP (4-tuple match, seq check) -> Socket buffer (enqueue) ->
    Wake process (scheduler) -> copy_to_user (application reads)

  HFT shortcut: Kernel bypass (DPDK/ef_vi) replaces steps 2-9 with
  a single userspace poll of the NIC DMA ring. ~200ns vs ~10-20us.
""")


def solution_5():
    """Solution: HFT bottleneck analysis."""
    print("--- Solution 5: HFT Bottleneck Analysis ---\n")

    print("  Scenario: Tick-to-trade target = 3 us")
    print("  Profiled bottlenecks:\n")

    bottlenecks = {
        "malloc (2 calls/trade)":     ("~0.5-2 us", 1.0,
            "Pre-allocate object pools, never malloc on hot path"),
        "Kernel TCP send":            ("~5-15 us", 10.0,
            "Use kernel bypass (DPDK, ef_vi, OpenOnload)"),
        "Context switch risk":        ("~2-5 us", 3.0,
            "isolcpus + core pinning + SCHED_FIFO"),
        "Interrupt-driven recv":      ("~5-15 us", 10.0,
            "Busy-poll (SO_BUSY_POLL) or kernel bypass"),
    }

    total = 0
    print(f"  {'Bottleneck':<28} {'Est. Cost':>10} {'Fix':<40}")
    print(f"  {'-'*28} {'-'*10} {'-'*40}")
    for name, (cost_str, cost_us, fix) in bottlenecks.items():
        print(f"  {name:<28} {cost_str:>10} {fix:<40}")
        total += cost_us

    print(f"\n  Estimated total latency: ~{total:.0f} us")
    print(f"  Budget:                   3 us")
    print(f"  Over budget by:          ~{total - 3:.0f} us ({total/3:.0f}x over!)")

    print(f"""
  BIGGEST IMPACT: Replace kernel TCP with kernel bypass.
    - Eliminates ~10us from send path AND ~10us from recv path
    - Single change saves ~20us (the largest contributor)
    - Must also fix other bottlenecks, but network bypass is #1

  PRIORITY ORDER:
    1. Kernel bypass for network (saves ~20us send+recv)
    2. Core pinning + isolcpus (eliminates ~3us context switch risk)
    3. Pre-allocate memory pools (eliminates ~1us malloc overhead)
    4. All three together: ~0.5us total (well within 3us budget)

  LESSON: You cannot optimize your way to 3us tick-to-trade with
  the kernel TCP stack. Kernel bypass is not optional for HFT.
""")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- BONUS 02: 'WHAT HAPPENS WHEN' DEEP DIVES")
    print("=" * 60 + "\n")

    solutions = [
        ("1: malloc(16) Step Order",      solution_1),
        ("2: TCP send() Path Analysis",   solution_2),
        ("3: Context Switch Measurement", solution_3),
        ("4: Packet Receive Step Order",  solution_4),
        ("5: HFT Bottleneck Analysis",    solution_5),
    ]

    for label, fn in solutions:
        print("=" * 60)
        print(f"  Running Solution {label}")
        print("=" * 60 + "\n")
        try:
            fn()
        except Exception as e:
            print(f"  Error: {e}\n")
