"""
Exercise -- Day 57: Kernel Bypass -- AF_XDP & io_uring
=======================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_57.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In AF_XDP, what is the purpose of the Fill Ring?
    A) Kernel tells userspace which frames contain received packets
    B) Userspace provides empty UMEM frame addresses for the kernel to fill
    C) Userspace tells kernel which frames to transmit
    D) Kernel tells userspace which TX frames are done

Q2: What does UMEM provide in the AF_XDP architecture?
    A) A kernel-only buffer for packet processing
    B) A shared memory region between kernel and userspace for zero-copy
    C) An encrypted channel for secure packet delivery
    D) A compression buffer to reduce packet sizes

Q3: In io_uring, what advantage does SQPOLL mode provide?
    A) It encrypts submissions for security
    B) It compresses I/O data before submission
    C) A kernel thread polls the SQ, eliminating even the submit syscall
    D) It duplicates submissions for reliability

Q4: Which technology provides full kernel bypass with poll-mode drivers?
    A) io_uring
    B) AF_XDP
    C) epoll
    D) DPDK

Q5: What is the relationship between XDP and AF_XDP?
    A) They are completely unrelated technologies
    B) XDP replaces AF_XDP in newer kernels
    C) An XDP (eBPF) program runs at the driver level and redirects
       selected packets to AF_XDP sockets
    D) AF_XDP is the Windows implementation of XDP

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  The Fill Ring carries empty UMEM frame addresses from userspace to
        kernel. The kernel uses these frames to place incoming packets via DMA.

Q2 = B  UMEM is a contiguous shared memory region divided into equal frames.
        Both kernel and userspace map the same physical pages, enabling
        zero-copy packet delivery -- only frame descriptors move through rings.

Q3 = C  SQPOLL creates a kernel polling thread that continuously checks
        the submission queue. The app just writes SQEs to shared memory
        and the kernel picks them up without any syscall at all.

Q4 = D  DPDK uses Poll Mode Drivers (PMDs) that run entirely in userspace,
        bypassing the kernel network stack completely. The NIC is unbound
        from the kernel driver and managed by DPDK directly.

Q5 = C  XDP is the hook point in the NIC driver where an eBPF program runs.
        This program can DROP, PASS, or REDIRECT packets. When it REDIRECTs
        to an AF_XDP socket, the packet lands in UMEM for userspace access.
"""

import os
import sys
import time
import mmap
import threading
import struct
from collections import deque
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Implement a Lock-Free Ring Buffer (SPSC)
# =============================================================================
def exercise_1():
    """TODO: Implement a single-producer single-consumer lock-free ring buffer.

    Requirements:
    - Capacity must be power of 2 (use bitmask for modulo)
    - produce(item) returns True on success, False if full
    - consume() returns item or None if empty
    - No locks or mutexes -- only producer writes write_idx, only consumer
      writes read_idx
    - Track total items produced and consumed

    Test: produce 1000 items in one thread, consume in another, verify
    all items arrive in order.
    """
    pass


# =============================================================================
# EXERCISE 2: Simulate the AF_XDP 4-Ring Architecture
# =============================================================================
def exercise_2():
    """TODO: Build a simulation of the AF_XDP four-ring system.

    Requirements:
    - Create UMEM with N frames of configurable size
    - Implement fill_ring, rx_ring, tx_ring, completion_ring
    - userspace_provide_frames(): push frames to fill ring
    - kernel_receive_packet(data): take from fill ring, write to UMEM,
      push descriptor to RX ring
    - userspace_process_rx(): read from RX ring, return packet data,
      recycle frame
    - userspace_send(data): write to UMEM frame, push to TX ring
    - kernel_transmit(): take from TX ring, push frame addr to completion ring
    - Track frame lifecycle (how many times each frame is reused)
    """
    pass


# =============================================================================
# EXERCISE 3: Build an io_uring-Style Batch Submission System
# =============================================================================
def exercise_3():
    """TODO: Implement an io_uring-inspired batch I/O submission system.

    Requirements:
    - SQE: opcode, fd, buffer, length, user_data (opaque tag)
    - CQE: user_data, result (bytes transferred or error code)
    - prep_read(fd, buf, len, user_data) -- queue a read SQE
    - prep_write(fd, buf, len, user_data) -- queue a write SQE
    - submit() -- process all pending SQEs, return count (1 "syscall")
    - wait_completions(n) -- return up to n CQEs
    - Compare syscall count: batch mode vs one-at-a-time mode
    """
    pass


# =============================================================================
# EXERCISE 4: Compare Synchronous vs Asynchronous I/O Patterns
# =============================================================================
def exercise_4():
    """TODO: Benchmark synchronous vs asynchronous (batched) I/O patterns.

    Requirements:
    - Create a temporary file with known content
    - Synchronous: N sequential read() calls, each waiting for completion
    - Async (simulated): batch N read requests, process all completions
    - Measure and compare total time for both approaches
    - Show the syscall count difference
    - Handle cleanup of temporary files
    """
    pass


# =============================================================================
# EXERCISE 5: Design a Hybrid Networking Stack
# =============================================================================
def exercise_5():
    """TODO: Build a traffic classifier that routes packets to different
    networking stacks based on packet type.

    Requirements:
    - Define packet types: MARKET_DATA, ORDER, ADMIN, HEARTBEAT, LOGGING
    - For each type, assign a processing path:
        MARKET_DATA -> "AF_XDP" (needs low latency, high volume)
        ORDER -> "DPDK" (needs ultra-low latency)
        ADMIN -> "kernel" (not latency sensitive)
        HEARTBEAT -> "kernel" (simple, infrequent)
        LOGGING -> "io_uring" (async, batched writes)
    - Simulate processing N packets through the classifier
    - Report: packets per path, estimated latency per path, total latency
    - Show why hybrid is better than using one stack for everything
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝


def solution_1():
    """Lock-free SPSC ring buffer with threaded producer/consumer test."""

    class SPSCRingBuffer:
        def __init__(self, capacity):
            assert capacity > 0 and (capacity & (capacity - 1)) == 0
            self.capacity = capacity
            self.mask = capacity - 1
            self.buffer = [None] * capacity
            self.write_idx = 0
            self.read_idx = 0
            self.produced = 0
            self.consumed = 0

        def produce(self, item):
            next_w = (self.write_idx + 1) & self.mask
            if next_w == self.read_idx:
                return False
            self.buffer[self.write_idx] = item
            self.write_idx = next_w
            self.produced += 1
            return True

        def consume(self):
            if self.read_idx == self.write_idx:
                return None
            item = self.buffer[self.read_idx]
            self.read_idx = (self.read_idx + 1) & self.mask
            self.consumed += 1
            return item

    ring = SPSCRingBuffer(1024)
    results = []
    count = 1000

    def producer():
        i = 0
        while i < count:
            if ring.produce(i):
                i += 1
            else:
                time.sleep(0)  # yield

    def consumer():
        while len(results) < count:
            item = ring.consume()
            if item is not None:
                results.append(item)
            else:
                time.sleep(0)

    t_prod = threading.Thread(target=producer)
    t_cons = threading.Thread(target=consumer)

    start = time.perf_counter()
    t_prod.start()
    t_cons.start()
    t_prod.join()
    t_cons.join()
    elapsed = time.perf_counter() - start

    in_order = all(results[i] == i for i in range(count))
    print(f"  Produced: {ring.produced}, Consumed: {ring.consumed}")
    print(f"  All {count} items in order: {in_order}")
    print(f"  Time: {elapsed*1e6:.0f} us ({count/elapsed:.0f} ops/sec)")


def solution_2():
    """AF_XDP four-ring simulation with frame lifecycle tracking."""

    class AFXDPSimulator:
        def __init__(self, num_frames=16, frame_size=2048):
            self.num_frames = num_frames
            self.frame_size = frame_size
            self.umem = [bytearray(frame_size) for _ in range(num_frames)]
            self.fill_ring = deque()
            self.rx_ring = deque()
            self.tx_ring = deque()
            self.completion_ring = deque()
            self.free_pool = list(range(num_frames))
            self.frame_reuse_count = [0] * num_frames

        def userspace_provide_frames(self, count):
            provided = 0
            while self.free_pool and provided < count:
                addr = self.free_pool.pop(0)
                self.fill_ring.append(addr)
                provided += 1
            return provided

        def kernel_receive_packet(self, data):
            if not self.fill_ring:
                return False
            addr = self.fill_ring.popleft()
            length = min(len(data), self.frame_size)
            self.umem[addr][:length] = data[:length]
            self.rx_ring.append((addr, length))
            return True

        def userspace_process_rx(self):
            if not self.rx_ring:
                return None
            addr, length = self.rx_ring.popleft()
            data = bytes(self.umem[addr][:length])
            # Recycle frame
            self.fill_ring.append(addr)
            self.frame_reuse_count[addr] += 1
            return data

        def userspace_send(self, data):
            if not self.free_pool:
                return False
            addr = self.free_pool.pop(0)
            length = min(len(data), self.frame_size)
            self.umem[addr][:length] = data[:length]
            self.tx_ring.append((addr, length))
            return True

        def kernel_transmit(self):
            transmitted = 0
            while self.tx_ring:
                addr, length = self.tx_ring.popleft()
                self.completion_ring.append(addr)
                transmitted += 1
            return transmitted

        def userspace_reclaim_tx(self):
            reclaimed = 0
            while self.completion_ring:
                addr = self.completion_ring.popleft()
                self.free_pool.append(addr)
                self.frame_reuse_count[addr] += 1
                reclaimed += 1
            return reclaimed

    sim = AFXDPSimulator(num_frames=8)

    # Provide frames
    n = sim.userspace_provide_frames(4)
    print(f"  Provided {n} frames to fill ring")

    # Receive packets
    packets = [b"MKT_AAPL_185.50", b"MKT_GOOG_140.25", b"ORD_ACK_001"]
    for pkt in packets:
        sim.kernel_receive_packet(pkt)
    print(f"  Kernel received {len(packets)} packets")

    # Process RX
    while True:
        data = sim.userspace_process_rx()
        if data is None:
            break
        print(f"  Processed: {data.decode()}")

    # Send responses
    sim.userspace_send(b"ORDER_NEW_AAPL")
    sim.userspace_send(b"ORDER_NEW_GOOG")
    print(f"  Queued 2 TX packets")

    # Transmit and reclaim
    n = sim.kernel_transmit()
    r = sim.userspace_reclaim_tx()
    print(f"  Transmitted {n} packets, reclaimed {r} frames")

    # Show frame reuse
    reused = [(i, c) for i, c in enumerate(sim.frame_reuse_count) if c > 0]
    print(f"  Frame reuse: {reused}")


def solution_3():
    """io_uring batch submission system."""

    class IoUringBatch:
        def __init__(self):
            self.sq = deque()
            self.cq = deque()
            self.syscall_count = 0

        def prep_read(self, fd, buf_size, user_data):
            self.sq.append({"op": "READ", "fd": fd, "len": buf_size,
                            "user_data": user_data})

        def prep_write(self, fd, data, user_data):
            self.sq.append({"op": "WRITE", "fd": fd, "data": data,
                            "len": len(data), "user_data": user_data})

        def submit(self):
            self.syscall_count += 1
            count = len(self.sq)
            while self.sq:
                sqe = self.sq.popleft()
                if sqe["op"] == "READ":
                    result = sqe["len"]  # Simulated full read
                elif sqe["op"] == "WRITE":
                    result = sqe["len"]
                else:
                    result = -1
                self.cq.append({"user_data": sqe["user_data"],
                                "result": result})
            return count

        def wait_completions(self, n):
            results = []
            while self.cq and len(results) < n:
                results.append(self.cq.popleft())
            return results

    ring = IoUringBatch()
    num_ops = 10

    # Batch mode
    for i in range(num_ops):
        if i % 2 == 0:
            ring.prep_read(i, 4096, f"read_{i}")
        else:
            ring.prep_write(i, b"data", f"write_{i}")
    n = ring.submit()
    completions = ring.wait_completions(num_ops)

    print(f"  Batch mode: {num_ops} ops, {ring.syscall_count} syscall(s)")
    for c in completions[:3]:
        print(f"    {c}")
    print(f"    ... ({len(completions)} total completions)")

    # One-at-a-time mode
    ring2 = IoUringBatch()
    for i in range(num_ops):
        ring2.prep_read(i, 4096, f"op_{i}")
        ring2.submit()

    print(f"  One-at-a-time: {num_ops} ops, {ring2.syscall_count} syscalls")
    print(f"  Syscall reduction: {ring2.syscall_count}x -> {ring.syscall_count}x "
          f"({ring2.syscall_count / ring.syscall_count:.0f}x improvement)")


def solution_4():
    """Synchronous vs asynchronous I/O comparison."""

    import tempfile

    # Create temp file
    tmp_path = os.path.join(
        "/private/tmp/claude-501/-Users-dj-sj-os/d6756b8d-5bdc-4ed7-b13c-08579b9735ee/scratchpad",
        "io_test.bin"
    )
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)

    chunk_size = 4096
    num_chunks = 100
    data = b"D" * chunk_size

    with open(tmp_path, "wb") as f:
        for _ in range(num_chunks):
            f.write(data)

    # Synchronous: sequential reads
    sync_syscalls = 0
    start = time.perf_counter()
    with open(tmp_path, "rb") as f:
        for _ in range(num_chunks):
            _ = f.read(chunk_size)
            sync_syscalls += 1
    sync_time = time.perf_counter() - start

    # Async (simulated batch): read all at once
    async_syscalls = 0
    start = time.perf_counter()
    with open(tmp_path, "rb") as f:
        all_data = f.read()  # One syscall for all data
        async_syscalls += 1
        # Split into chunks in userspace
        chunks = [all_data[i:i+chunk_size]
                  for i in range(0, len(all_data), chunk_size)]
    async_time = time.perf_counter() - start

    print(f"  File: {num_chunks} x {chunk_size} bytes = {num_chunks * chunk_size:,} bytes")
    print(f"  Sync:  {sync_time*1e6:>8.0f} us, {sync_syscalls} syscalls")
    print(f"  Batch: {async_time*1e6:>8.0f} us, {async_syscalls} syscall")
    if async_time > 0:
        print(f"  Speedup: {sync_time/async_time:.1f}x")

    os.unlink(tmp_path)


def solution_5():
    """Hybrid networking stack traffic classifier."""

    import random

    PATHS = {
        "MARKET_DATA": {"stack": "AF_XDP",  "latency_us": 3.0},
        "ORDER":       {"stack": "DPDK",    "latency_us": 1.5},
        "ADMIN":       {"stack": "kernel",  "latency_us": 50.0},
        "HEARTBEAT":   {"stack": "kernel",  "latency_us": 50.0},
        "LOGGING":     {"stack": "io_uring","latency_us": 8.0},
    }

    # Generate random traffic
    random.seed(57)
    packet_types = list(PATHS.keys())
    weights = [40, 25, 5, 20, 10]  # Market data heaviest
    num_packets = 1000

    traffic = random.choices(packet_types, weights=weights, k=num_packets)

    # Classify and route
    stats = {pt: {"count": 0, "total_latency_us": 0} for pt in packet_types}
    for ptype in traffic:
        info = PATHS[ptype]
        stats[ptype]["count"] += 1
        stats[ptype]["total_latency_us"] += info["latency_us"]

    print(f"  Classified {num_packets} packets:")
    print(f"  {'Type':<14} {'Count':>6} {'Stack':<10} {'Lat/pkt':>8} {'Total lat':>10}")
    print(f"  {'-'*52}")

    total_hybrid = 0
    total_kernel_only = 0
    for ptype, s in stats.items():
        info = PATHS[ptype]
        total_hybrid += s["total_latency_us"]
        total_kernel_only += s["count"] * 50.0  # If everything went through kernel
        if s["count"] > 0:
            print(f"  {ptype:<14} {s['count']:>6} {info['stack']:<10} "
                  f"{info['latency_us']:>7.1f}us {s['total_latency_us']:>9.0f}us")

    print()
    print(f"  Hybrid total latency:      {total_hybrid:>10.0f} us")
    print(f"  Kernel-only total latency:  {total_kernel_only:>10.0f} us")
    print(f"  Improvement: {total_kernel_only/total_hybrid:.1f}x")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 57: KERNEL BYPASS -- AF_XDP & io_uring")
    print("=" * 60)

    print("\n--- Solution 1: Lock-Free SPSC Ring Buffer ---")
    solution_1()

    print("\n--- Solution 2: AF_XDP 4-Ring Simulation ---")
    solution_2()

    print("\n--- Solution 3: io_uring Batch Submission ---")
    solution_3()

    print("\n--- Solution 4: Sync vs Async I/O ---")
    solution_4()

    print("\n--- Solution 5: Hybrid Networking Stack ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
