"""
Exercise -- Day 47: io_uring
==============================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_47.py
    4. Solutions are at the bottom -- try before peeking!

Note: io_uring is Linux-only (kernel 5.1+). All exercises are SIMULATIONS
of io_uring mechanics that run on any platform.

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: How does io_uring avoid syscall overhead on the submission path?
    A) It uses signals to notify the kernel of new submissions
    B) It shares memory-mapped ring buffers between user space and kernel
    C) It batches operations in a pipe and the kernel reads them
    D) It compiles I/O operations into eBPF programs

Q2: What advantage does io_uring have over epoll for I/O?
    A) epoll supports more file descriptor types
    B) epoll can handle both network and disk I/O natively
    C) io_uring performs the actual I/O, while epoll only reports readiness
    D) io_uring uses less kernel memory per operation

Q3: What do "fixed buffers" (registered buffers) achieve in io_uring?
    A) They pin DMA mappings once so the kernel skips per-I/O page table walks
    B) They allow buffers to be shared between multiple io_uring instances
    C) They store data in kernel memory to avoid user-space copies
    D) They compress data before writing to reduce I/O bandwidth

Q4: What is the tradeoff of SQPOLL mode in io_uring?
    A) It increases security by isolating I/O in a separate namespace
    B) It dedicates a kernel thread to poll the SQ, trading one CPU core
       for zero-syscall submission
    C) It reduces throughput but improves latency by disabling batching
    D) It requires root privileges and disables all other I/O mechanisms

Q5: How does an application correlate a completion (CQE) with the original
    submission (SQE)?
    A) The kernel returns the SQE index in the CQE flags field
    B) Completions arrive in the exact same order as submissions
    C) Each SQE has a user_data field that is copied verbatim into its CQE
    D) The application must match based on fd and offset fields

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  io_uring maps two ring buffers (SQ and CQ) into user space via mmap.
        The app writes SQEs directly into shared memory. In SQPOLL mode, a
        kernel thread picks them up with zero syscalls.

Q2 = C  epoll tells you an fd is "ready" -- you still need read()/write()
        syscalls. io_uring performs actual I/O asynchronously: submit a read
        SQE and get data back in the CQE, eliminating the two-step.

Q3 = A  Registering buffers pins them and creates persistent DMA mappings.
        Subsequent I/O references buffers by index, skipping the expensive
        per-I/O get_user_pages() / page table walk.

Q4 = B  SQPOLL creates a kernel thread that continuously polls the SQ. The
        app never calls io_uring_enter -- just writes SQEs to shared memory.
        Cost: one CPU core spinning. HFT trades a core for zero-syscall I/O.

Q5 = C  user_data (8 bytes) is an opaque token set by the app, copied into
        the CQE unchanged. Completions can arrive out of order, so user_data
        is the only reliable correlation mechanism.
"""

import time
import collections
import random
import threading
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Power-of-2 Ring Buffer Simulator
# =============================================================================
def exercise_1():
    """
    TODO: Implement a power-of-2 ring buffer simulating io_uring's SQ/CQ.

    Implement class RingBuffer with:
        - __init__(capacity): capacity must be power of 2, mask = capacity - 1
        - entries: list of capacity slots (initially None)
        - head, tail: both start at 0 (wrap naturally past capacity)
        - push(item) -> bool: write at (tail & mask), advance tail. False if full.
        - pop() -> item or None: read at (head & mask), advance head. None if empty.
        - __len__(): return tail - head
        - is_full/is_empty

    Test with capacity=8: push 8 (succeed), push 9th (fail), pop 4, push 4
    more (wrap), pop all remaining, verify FIFO order throughout.

    Return dict: capacity, mask, push_full_rejected, fifo_order_correct, wrap_correct
    """
    pass


# =============================================================================
# EXERCISE 2: SQE/CQE Simulation with user_data Correlation
# =============================================================================
def exercise_2():
    """
    TODO: Simulate io_uring submission and completion with user_data tracking.

    Define namedtuples:
        SQE(opcode, fd, offset, length, user_data)
        CQE(user_data, res, flags)

    Create 10 read SQEs (fd=3, offset=i*4096, length=4096, user_data=i).
    Process each into a CQE (res=length). Shuffle CQEs to simulate
    out-of-order completion. Correlate via user_data.

    Return dict: sqes_submitted, cqes_received, all_correlated,
                 out_of_order, all_successful
    """
    pass


# =============================================================================
# EXERCISE 3: Batched Submission Syscall Comparison
# =============================================================================
def exercise_3():
    """
    TODO: Compare syscall counts for N=1000 ops, batch_size=32:

    Blocking I/O:       syscalls = N
    epoll:              syscalls = N + ceil(N/batch_size)
    io_uring (batched): syscalls = ceil(N/batch_size)
    io_uring SQPOLL:    syscalls = ceil(N/(batch_size*4))  (occasional reaps)

    Return dict: N, batch_size, blocking_syscalls, epoll_syscalls,
                 iouring_syscalls, sqpoll_syscalls,
                 iouring_reduction_vs_blocking (percentage float)
    """
    pass


# =============================================================================
# EXERCISE 4: Syscall Overhead Calculator
# =============================================================================
def exercise_4():
    """
    TODO: Model I/O latency for each model given N=10000 ops.

    Constants (nanoseconds):
        syscall_overhead=200, io_latency=800, sqpoll_poll_ns=50, batch_size=32

    Blocking:  N * (syscall_overhead + io_latency)
    epoll:     N * (syscall_overhead + io_latency) + ceil(N/batch) * syscall_overhead
    io_uring:  ceil(N/batch) * syscall_overhead + N * io_latency
    SQPOLL:    N * (sqpoll_poll_ns + io_latency)

    Return dict: N, blocking_us, epoll_us, iouring_us, sqpoll_us,
                 sqpoll_speedup_vs_blocking (ratio float)
    """
    pass


# =============================================================================
# EXERCISE 5: SQPOLL Simulation
# =============================================================================
def exercise_5():
    """
    TODO: Simulate syscall vs polling submission for 100 operations.

    Model A (syscall): each submission sleeps 0.0002s (200us context switch).
    Model B (SQPOLL): user thread writes to shared list (no sleep), a poller
    thread drains items with sleep(0.00001) per poll iteration.

    Measure user-thread wall-clock time for both.

    Return dict: syscall_total_ms, sqpoll_total_ms, ops_submitted,
                 speedup (ratio), sqpoll_cpu_tradeoff ("one dedicated core")
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Power-of-2 ring buffer simulating io_uring SQ/CQ rings."""

    class RingBuffer:
        def __init__(self, capacity):
            assert capacity > 0 and (capacity & (capacity - 1)) == 0
            self.capacity = capacity
            self.mask = capacity - 1
            self.entries = [None] * capacity
            self.head = self.tail = 0

        def __len__(self):
            return self.tail - self.head

        def is_full(self):
            return len(self) == self.capacity

        def is_empty(self):
            return self.head == self.tail

        def push(self, item):
            if self.is_full():
                return False
            self.entries[self.tail & self.mask] = item
            self.tail += 1
            return True

        def pop(self):
            if self.is_empty():
                return None
            item = self.entries[self.head & self.mask]
            self.head += 1
            return item

    ring = RingBuffer(8)
    for i in range(8):
        assert ring.push(f"sqe_{i}")
    push_full_rejected = not ring.push("overflow")

    popped_first = [ring.pop() for _ in range(4)]
    fifo_ok = popped_first == [f"sqe_{i}" for i in range(4)]

    for i in range(8, 12):
        assert ring.push(f"sqe_{i}")

    popped_rest = []
    while not ring.is_empty():
        popped_rest.append(ring.pop())
    expected = [f"sqe_{i}" for i in range(4, 8)] + [f"sqe_{i}" for i in range(8, 12)]
    wrap_correct = popped_rest == expected

    result = {"capacity": 8, "mask": 7, "push_full_rejected": push_full_rejected,
              "fifo_order_correct": fifo_ok and wrap_correct, "wrap_correct": wrap_correct}
    print(f"  Ring Buffer: cap=8 mask=0b111 full_rejected={push_full_rejected} "
          f"fifo={fifo_ok} wrap={wrap_correct}")
    return result


def solution_2():
    """SQE/CQE simulation with user_data correlation."""
    SQE = collections.namedtuple("SQE", ["opcode", "fd", "offset", "length", "user_data"])
    CQE = collections.namedtuple("CQE", ["user_data", "res", "flags"])

    sqes = [SQE("READ", 3, i * 4096, 4096, i) for i in range(10)]
    cqes = [CQE(sqe.user_data, sqe.length, 0) for sqe in sqes]
    original_order = [c.user_data for c in cqes]
    random.shuffle(cqes)
    shuffled_order = [c.user_data for c in cqes]

    sqe_map = {s.user_data: s for s in sqes}
    all_correlated = all(c.user_data in sqe_map for c in cqes)
    all_successful = all(c.res == 4096 for c in cqes)
    out_of_order = original_order != shuffled_order

    result = {"sqes_submitted": 10, "cqes_received": 10, "all_correlated": all_correlated,
              "out_of_order": out_of_order, "all_successful": all_successful}
    print(f"  SQE/CQE: submitted=10 received=10 correlated={all_correlated} "
          f"ooo={out_of_order} ok={all_successful}")
    print(f"    Completion order: {shuffled_order}")
    return result


def solution_3():
    """Batched submission syscall comparison across I/O models."""
    N, batch_size = 1000, 32

    blocking = N
    epoll = N + math.ceil(N / batch_size)
    iouring = math.ceil(N / batch_size)
    sqpoll = math.ceil(N / (batch_size * 4))
    reduction = ((blocking - iouring) / blocking) * 100

    result = {"N": N, "batch_size": batch_size, "blocking_syscalls": blocking,
              "epoll_syscalls": epoll, "iouring_syscalls": iouring,
              "sqpoll_syscalls": sqpoll, "iouring_reduction_vs_blocking": round(reduction, 1)}
    print(f"  Syscall Comparison (N={N}, batch={batch_size}):")
    for name, val in [("Blocking", blocking), ("epoll", epoll),
                      ("io_uring", iouring), ("SQPOLL", sqpoll)]:
        print(f"    {name:<20} {val:>6} syscalls")
    print(f"    io_uring reduction vs blocking: {reduction:.1f}%")
    return result


def solution_4():
    """Syscall overhead calculator for I/O model latency comparison."""
    N, batch_size = 10000, 32
    syscall_ns, io_ns, poll_ns = 200, 800, 50

    blocking_ns = N * (syscall_ns + io_ns)
    enters = math.ceil(N / batch_size)
    epoll_ns_total = N * (syscall_ns + io_ns) + enters * syscall_ns
    iouring_ns = enters * syscall_ns + N * io_ns
    sqpoll_ns = N * (poll_ns + io_ns)

    result = {"N": N, "blocking_us": round(blocking_ns / 1000, 1),
              "epoll_us": round(epoll_ns_total / 1000, 1),
              "iouring_us": round(iouring_ns / 1000, 1),
              "sqpoll_us": round(sqpoll_ns / 1000, 1),
              "sqpoll_speedup_vs_blocking": round(blocking_ns / sqpoll_ns, 2)}
    print(f"  Latency Model (N={N}):")
    for name, ns in [("Blocking", blocking_ns), ("epoll", epoll_ns_total),
                     ("io_uring", iouring_ns), ("SQPOLL", sqpoll_ns)]:
        print(f"    {name:<20} {ns/1000:>10.1f} us  ({ns/N:.0f} ns/op)")
    print(f"    SQPOLL speedup: {blocking_ns / sqpoll_ns:.2f}x vs blocking")
    return result


def solution_5():
    """SQPOLL simulation -- polling vs syscall-based submission."""
    NUM_OPS, SYSCALL_DELAY, POLL_DELAY = 100, 0.0002, 0.00001

    # Model A: syscall per submission
    start = time.perf_counter()
    for _ in range(NUM_OPS):
        time.sleep(SYSCALL_DELAY)
    syscall_ms = (time.perf_counter() - start) * 1000

    # Model B: SQPOLL -- write to shared list, poller drains
    sq_ring, sq_lock, done = [], threading.Lock(), threading.Event()
    polled = []

    def poller():
        while not done.is_set():
            with sq_lock:
                while sq_ring:
                    polled.append(sq_ring.pop(0))
            time.sleep(POLL_DELAY)

    t = threading.Thread(target=poller, daemon=True)
    t.start()
    start = time.perf_counter()
    for i in range(NUM_OPS):
        with sq_lock:
            sq_ring.append(i)
    sqpoll_ms = (time.perf_counter() - start) * 1000
    time.sleep(0.01)
    done.set()
    t.join(timeout=1.0)

    speedup = syscall_ms / sqpoll_ms if sqpoll_ms > 0 else float('inf')
    result = {"syscall_total_ms": round(syscall_ms, 2), "sqpoll_total_ms": round(sqpoll_ms, 4),
              "ops_submitted": NUM_OPS, "speedup": round(speedup, 1),
              "sqpoll_cpu_tradeoff": "one dedicated core"}
    print(f"  SQPOLL Simulation ({NUM_OPS} ops):")
    print(f"    Syscall model: {syscall_ms:.2f} ms")
    print(f"    SQPOLL model:  {sqpoll_ms:.4f} ms")
    print(f"    Speedup:       {speedup:.1f}x (poller processed {len(polled)} items)")
    print(f"    Tradeoff:      one dedicated core for zero-syscall I/O")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 47: io_uring")
    print("=" * 60)

    print("\n--- Solution 1: Power-of-2 Ring Buffer ---")
    solution_1()

    print("\n--- Solution 2: SQE/CQE Simulation ---")
    solution_2()

    print("\n--- Solution 3: Batched Submission Syscall Comparison ---")
    solution_3()

    print("\n--- Solution 4: Syscall Overhead Calculator ---")
    solution_4()

    print("\n--- Solution 5: SQPOLL Simulation ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
