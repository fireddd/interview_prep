"""
Day 57: Kernel Bypass -- AF_XDP & io_uring
==========================================

Modern high-frequency trading demands the absolute lowest latency possible.
Traditional networking goes through the full kernel stack: NIC -> driver ->
softirq -> socket buffer -> copy to userspace. Each layer adds microseconds.

Kernel bypass technologies skip parts of (or the entire) kernel network stack,
delivering packets directly to userspace with minimal overhead.

This day covers three key technologies:
  1. AF_XDP -- XDP sockets for fast packet I/O
  2. io_uring -- async I/O with shared ring buffers
  3. DPDK -- full kernel bypass (for comparison)

=============================================================================
AF_XDP (eXpress Data Path Sockets)
=============================================================================

AF_XDP is a Linux socket type (address family) that provides raw packet I/O
with near-DPDK performance while remaining in the kernel ecosystem.

How it works:
  1. An XDP (eBPF) program runs at the NIC driver level
  2. The XDP program redirects selected packets to an AF_XDP socket
  3. Packets land in shared memory (UMEM) -- zero-copy possible
  4. Userspace reads packets directly from UMEM via ring buffers

Architecture:

    ┌──────────────────────────────────────────────────────────┐
    │                    USERSPACE                              │
    │                                                          │
    │   ┌──────────┐    ┌──────────────────────────────────┐   │
    │   │  App     │    │          UMEM                     │   │
    │   │  Logic   │◄──►│  ┌──────┬──────┬──────┬──────┐   │   │
    │   └────┬─────┘    │  │Frame │Frame │Frame │Frame │   │   │
    │        │          │  │  0   │  1   │  2   │  3   │   │   │
    │        ▼          │  └──────┴──────┴──────┴──────┘   │   │
    │   ┌──────────────────────────────────────────────┐   │   │
    │   │            Ring Buffers                       │   │   │
    │   │  ┌────────┐ ┌────────┐ ┌─────┐ ┌──────────┐ │   │   │
    │   │  │  Fill   │ │  Comp  │ │ RX  │ │    TX    │ │   │   │
    │   │  │  Ring   │ │  Ring  │ │Ring │ │   Ring   │ │   │   │
    │   │  └────┬───┘ └───┬────┘ └──┬──┘ └────┬─────┘ │   │   │
    │   └───────┼─────────┼─────────┼──────────┼───────┘   │   │
    └───────────┼─────────┼─────────┼──────────┼───────────┘
    ─ ─ ─ ─ ─ ─┼─ ─ ─ ─ ┼─ ─ ─ ─ ┼─ ─ ─ ─ ─┼─ ─ ─ ─ ─ ─
    ┌───────────┼─────────┼─────────┼──────────┼───────────┐
    │           ▼         ▼         ▼          ▼    KERNEL │
    │   ┌──────────────────────────────────────────────┐   │
    │   │               XDP Program (eBPF)             │   │
    │   │  action = XDP_REDIRECT to AF_XDP socket      │   │
    │   └──────────────────┬───────────────────────────┘   │
    │                      │                               │
    │   ┌──────────────────▼───────────────────────────┐   │
    │   │              NIC Driver                       │   │
    │   └──────────────────┬───────────────────────────┘   │
    └──────────────────────┼───────────────────────────────┘
                           │
                    ┌──────▼──────┐
                    │     NIC     │
                    └─────────────┘

The Four Ring Buffers:
  ┌─────────────────────────────────────────────────────────────┐
  │                                                             │
  │  FILL RING (User -> Kernel)                                 │
  │  "Here are empty UMEM frames the kernel can fill with       │
  │   incoming packets"                                         │
  │  [addr_0] [addr_1] [addr_2] [addr_3] ...                   │
  │                                                             │
  │  RX RING (Kernel -> User)                                   │
  │  "These UMEM frames now contain received packets"           │
  │  [addr+len] [addr+len] [addr+len] ...                       │
  │                                                             │
  │  TX RING (User -> Kernel)                                   │
  │  "Please transmit the packets in these UMEM frames"         │
  │  [addr+len] [addr+len] [addr+len] ...                       │
  │                                                             │
  │  COMPLETION RING (Kernel -> User)                           │
  │  "These TX frames have been sent, you can reuse them"       │
  │  [addr] [addr] [addr] ...                                   │
  │                                                             │
  └─────────────────────────────────────────────────────────────┘

=============================================================================
io_uring
=============================================================================

io_uring is a Linux async I/O interface using two shared ring buffers
between kernel and userspace. No syscall needed to submit or reap I/O.

Architecture:
    ┌──────────────────────────────────────────────────────────┐
    │                    USERSPACE                              │
    │                                                          │
    │   ┌──────────┐                                           │
    │   │   App    │                                           │
    │   │  Thread  │                                           │
    │   └─┬──────┬─┘                                           │
    │     │      │                                             │
    │     │      │  ┌────────────────────────────────┐         │
    │     │      └─►│ Submission Queue (SQ)          │         │
    │     │         │ [SQE][SQE][SQE][SQE]...        │         │
    │     │         │  op=READ  op=WRITE  op=RECV    │         │
    │     │         └──────────────┬─────────────────┘         │
    │     │                       │ (shared memory,            │
    │     │                       │  no syscall to submit)     │
    │     │  ┌────────────────────▼─────────────────┐          │
    │     └──┤ Completion Queue (CQ)                │          │
    │        │ [CQE][CQE][CQE][CQE]...             │          │
    │        │  result=OK  result=42bytes            │          │
    │        └──────────────────────────────────────┘          │
    └──────────────────────────────────────────────────────────┘

    Key advantage: batch multiple I/O operations, reap multiple
    completions, all without per-operation syscall overhead.

=============================================================================
Comparison: DPDK vs AF_XDP vs io_uring
=============================================================================

    ┌───────────────┬──────────────┬──────────────┬──────────────┐
    │   Feature     │    DPDK      │   AF_XDP     │   io_uring   │
    ├───────────────┼──────────────┼──────────────┼──────────────┤
    │ Bypass level  │ Full kernel  │ Partial      │ Syscall      │
    │               │ bypass       │ bypass       │ batching     │
    ├───────────────┼──────────────┼──────────────┼──────────────┤
    │ Latency       │ ~1-2 us      │ ~2-5 us      │ ~5-10 us     │
    ├───────────────┼──────────────┼──────────────┼──────────────┤
    │ Kernel        │ None (PMD)   │ XDP hook     │ Full stack   │
    │ involvement   │              │ only         │ (batched)    │
    ├───────────────┼──────────────┼──────────────┼──────────────┤
    │ NIC support   │ Specific     │ Any XDP-     │ Any NIC      │
    │               │ NICs only    │ capable NIC  │              │
    ├───────────────┼──────────────┼──────────────┼──────────────┤
    │ Kernel tools  │ No (no       │ Yes (tc,     │ Yes (full    │
    │ (tcpdump etc) │ kernel stack)│ partial)     │ stack)       │
    ├───────────────┼──────────────┼──────────────┼──────────────┤
    │ Dedicated     │ Yes (poll    │ Optional     │ No           │
    │ CPU core      │ mode)        │              │              │
    ├───────────────┼──────────────┼──────────────┼──────────────┤
    │ Complexity    │ Very high    │ Medium       │ Low-medium   │
    ├───────────────┼──────────────┼──────────────┼──────────────┤
    │ HFT use case  │ Market data  │ Selective    │ General      │
    │               │ feed handler │ fast-path    │ async I/O    │
    └───────────────┴──────────────┴──────────────┴──────────────┘

INTERVIEW QUESTIONS & ANSWERS
=============================

Q1: Why would an HFT firm choose AF_XDP over DPDK?
A1: AF_XDP keeps partial kernel integration -- you retain kernel tools like
    tcpdump and tc for debugging, don't need dedicated cores for poll-mode
    drivers, and can selectively bypass only for specific traffic via XDP
    filters. DPDK takes over the entire NIC. AF_XDP gives 80% of the
    performance for 30% of the operational complexity.

Q2: How does io_uring reduce syscall overhead for networking?
A2: io_uring uses shared memory ring buffers. The app writes submission queue
    entries (SQEs) into shared memory and the kernel reads them directly.
    Completions appear in the completion queue (CQ) without a syscall.
    With SQPOLL mode, a kernel thread polls the SQ, eliminating even the
    io_uring_enter() syscall. This amortizes syscall cost across many I/O ops.

Q3: Explain the four AF_XDP ring buffers and their roles.
A3: Fill Ring: userspace provides empty UMEM frame addresses for the kernel
    to place incoming packets into. RX Ring: kernel tells userspace which
    frames now contain received packets (with length). TX Ring: userspace
    tells kernel which frames contain packets to transmit. Completion Ring:
    kernel tells userspace which TX frames have been sent and can be reused.

Q4: When should an HFT system use XDP for packet filtering?
A4: XDP runs at the NIC driver level, before the kernel allocates an sk_buff.
    It can DROP unwanted multicast groups or REDIRECT specific feeds to
    AF_XDP sockets at line rate. This is ideal for market data: filter the
    specific instruments you trade at the earliest possible point, before
    any kernel overhead. Non-matching traffic can pass to the normal stack.

Q5: What is UMEM and why does it enable zero-copy?
A5: UMEM is a contiguous memory region registered with the kernel, divided
    into equal-sized frames. Both kernel and userspace map the same physical
    pages. The NIC DMA engine writes directly into UMEM frames, and userspace
    reads from the same memory -- no memcpy needed. The rings exchange frame
    descriptors (addresses), not data.

KEY TAKEAWAYS FOR HFT
=====================
- AF_XDP: best balance of performance vs. operational complexity
- io_uring: reduces syscall overhead, good for general async I/O
- DPDK: maximum performance but highest operational burden
- Zero-copy via shared memory (UMEM) eliminates memcpy costs
- Ring buffers are the universal primitive for kernel bypass
"""

import os
import sys
import time
import struct
import mmap
import threading
import multiprocessing
from collections import deque

# =============================================================================
# Demo 1: Ring Buffer Simulation (Producer-Consumer with Shared Circular Buffer)
# =============================================================================

def demo_1_ring_buffer_simulation():
    """Simulate a lock-free single-producer single-consumer ring buffer.

    This is the fundamental data structure behind AF_XDP and io_uring.
    Uses atomic-style index updates (producer owns write_idx, consumer owns read_idx).
    """

    class SPSCRingBuffer:
        """Single-producer single-consumer ring buffer (no locks needed)."""

        def __init__(self, capacity):
            # Capacity must be power of 2 for efficient modulo via bitmask
            assert capacity & (capacity - 1) == 0, "Capacity must be power of 2"
            self.capacity = capacity
            self.mask = capacity - 1
            self.buffer = [None] * capacity
            self.write_idx = 0  # Only modified by producer
            self.read_idx = 0   # Only modified by consumer

        def produce(self, item):
            """Producer writes an item. Returns False if full."""
            next_write = (self.write_idx + 1) & self.mask
            if next_write == self.read_idx:
                return False  # Full
            self.buffer[self.write_idx] = item
            self.write_idx = next_write  # Atomic store (in C: atomic_store_release)
            return True

        def consume(self):
            """Consumer reads an item. Returns None if empty."""
            if self.read_idx == self.write_idx:
                return None  # Empty
            item = self.buffer[self.read_idx]
            self.read_idx = (self.read_idx + 1) & self.mask  # Atomic store
            return item

        def size(self):
            return (self.write_idx - self.read_idx) & self.mask

    ring = SPSCRingBuffer(8)  # 8-slot ring

    print("  Ring buffer capacity: 8 slots")
    print()

    # Produce items
    for i in range(6):
        ok = ring.produce(f"pkt_{i}")
        print(f"  Produce pkt_{i}: {'OK' if ok else 'FULL'}  (size={ring.size()})")

    print()

    # Consume some
    for _ in range(3):
        item = ring.consume()
        print(f"  Consume: {item}  (size={ring.size()})")

    print()

    # Produce more (wrap around)
    for i in range(6, 10):
        ok = ring.produce(f"pkt_{i}")
        print(f"  Produce pkt_{i}: {'OK' if ok else 'FULL'}  (size={ring.size()})")

    print()

    # Drain remaining
    while True:
        item = ring.consume()
        if item is None:
            break
        print(f"  Consume: {item}  (size={ring.size()})")

    print()
    print("  Key insight: no locks needed for single-producer single-consumer!")
    print("  Producer only writes write_idx, consumer only writes read_idx.")


# =============================================================================
# Demo 2: Simulate AF_XDP Fill/Completion Ring Semantics
# =============================================================================

def demo_2_af_xdp_rings():
    """Simulate the AF_XDP four-ring architecture.

    Models the lifecycle of UMEM frames flowing through:
    Fill Ring -> Kernel -> RX Ring -> App -> Fill Ring (recycle)
    App -> TX Ring -> Kernel -> Completion Ring -> App (recycle)
    """

    UMEM_FRAME_COUNT = 8
    FRAME_SIZE = 2048

    # Simulated UMEM: list of frame buffers
    umem = [bytearray(FRAME_SIZE) for _ in range(UMEM_FRAME_COUNT)]

    # The four rings (modeled as deques)
    fill_ring = deque()        # User -> Kernel: empty frames for RX
    rx_ring = deque()          # Kernel -> User: received packets
    tx_ring = deque()          # User -> Kernel: packets to transmit
    completion_ring = deque()  # Kernel -> User: transmitted frames

    # Free frame pool
    free_frames = list(range(UMEM_FRAME_COUNT))

    print("  === AF_XDP Four-Ring Simulation ===")
    print(f"  UMEM: {UMEM_FRAME_COUNT} frames x {FRAME_SIZE} bytes")
    print()

    # Step 1: Userspace fills the fill ring with empty frames
    print("  Step 1: Userspace provides empty frames to fill ring")
    for _ in range(4):
        frame_addr = free_frames.pop(0)
        fill_ring.append(frame_addr)
        print(f"    Fill ring <- frame {frame_addr}")

    print(f"    Fill ring: {list(fill_ring)}")
    print()

    # Step 2: Kernel receives packets, moves frames from fill to RX
    print("  Step 2: Kernel receives packets (NIC DMA into UMEM frames)")
    packets = [b"MARKET_DATA_AAPL", b"MARKET_DATA_GOOG", b"ORDER_ACK_001"]
    for pkt in packets:
        if fill_ring:
            frame_addr = fill_ring.popleft()
            # Simulate DMA write into UMEM frame
            umem[frame_addr][:len(pkt)] = pkt
            rx_ring.append((frame_addr, len(pkt)))
            print(f"    RX ring <- frame {frame_addr} ({len(pkt)} bytes: {pkt.decode()})")

    print(f"    RX ring: {[(f, l) for f, l in rx_ring]}")
    print()

    # Step 3: Userspace processes received packets
    print("  Step 3: Userspace processes packets from RX ring")
    while rx_ring:
        frame_addr, length = rx_ring.popleft()
        data = bytes(umem[frame_addr][:length])
        print(f"    Processing frame {frame_addr}: {data.decode()}")
        # Recycle: put frame back on fill ring
        fill_ring.append(frame_addr)
        print(f"    Recycled frame {frame_addr} -> fill ring")

    print()

    # Step 4: Userspace sends packets via TX ring
    print("  Step 4: Userspace transmits packets via TX ring")
    responses = [b"ORDER_NEW_AAPL_100", b"ORDER_NEW_GOOG_50"]
    for resp in responses:
        frame_addr = free_frames.pop(0)
        umem[frame_addr][:len(resp)] = resp
        tx_ring.append((frame_addr, len(resp)))
        print(f"    TX ring <- frame {frame_addr} ({resp.decode()})")

    print()

    # Step 5: Kernel transmits and returns frames via completion ring
    print("  Step 5: Kernel transmits packets, completion ring returns frames")
    while tx_ring:
        frame_addr, length = tx_ring.popleft()
        completion_ring.append(frame_addr)
        print(f"    Transmitted frame {frame_addr}, completion ring <- {frame_addr}")

    # Userspace reclaims completed frames
    while completion_ring:
        frame_addr = completion_ring.popleft()
        free_frames.append(frame_addr)
        print(f"    Reclaimed frame {frame_addr} -> free pool")

    print()
    print(f"  Final free frames: {free_frames}")
    print("  Zero-copy: data never copied, only frame addresses exchanged!")


# =============================================================================
# Demo 3: Simulate io_uring Submission/Completion Queue Pattern
# =============================================================================

def demo_3_io_uring_simulation():
    """Simulate the io_uring SQ/CQ pattern.

    Shows how batching multiple I/O operations reduces syscall overhead.
    """

    # io_uring operation types
    OP_READ = "IORING_OP_READ"
    OP_WRITE = "IORING_OP_WRITE"
    OP_RECV = "IORING_OP_RECV"
    OP_SEND = "IORING_OP_SEND"
    OP_ACCEPT = "IORING_OP_ACCEPT"

    class SQE:
        """Submission Queue Entry"""
        def __init__(self, opcode, fd, buf_addr, length, user_data):
            self.opcode = opcode
            self.fd = fd
            self.buf_addr = buf_addr
            self.length = length
            self.user_data = user_data  # Opaque tag returned in CQE

        def __repr__(self):
            return f"SQE(op={self.opcode}, fd={self.fd}, data={self.user_data})"

    class CQE:
        """Completion Queue Entry"""
        def __init__(self, user_data, result, flags=0):
            self.user_data = user_data
            self.result = result  # Bytes transferred or error
            self.flags = flags

        def __repr__(self):
            return f"CQE(data={self.user_data}, result={self.result})"

    class IoUringSimulator:
        def __init__(self, sq_size=32, cq_size=64):
            self.sq = deque(maxlen=sq_size)
            self.cq = deque(maxlen=cq_size)
            self.sq_size = sq_size
            self.cq_size = cq_size
            self.syscall_count = 0

        def prep_sqe(self, opcode, fd, buf_addr, length, user_data):
            """Prepare a submission queue entry (no syscall yet)."""
            sqe = SQE(opcode, fd, buf_addr, length, user_data)
            self.sq.append(sqe)
            return sqe

        def submit(self):
            """Submit all pending SQEs (one syscall for the whole batch)."""
            self.syscall_count += 1
            submitted = len(self.sq)
            while self.sq:
                sqe = self.sq.popleft()
                # Simulate kernel processing
                if sqe.opcode == OP_READ:
                    result = min(sqe.length, 1024)
                elif sqe.opcode == OP_WRITE:
                    result = sqe.length
                elif sqe.opcode == OP_RECV:
                    result = min(sqe.length, 512)
                elif sqe.opcode == OP_SEND:
                    result = sqe.length
                elif sqe.opcode == OP_ACCEPT:
                    result = 42  # New fd
                else:
                    result = -1
                self.cq.append(CQE(sqe.user_data, result))
            return submitted

        def reap_completions(self, count=None):
            """Reap completed operations from CQ."""
            results = []
            while self.cq and (count is None or len(results) < count):
                results.append(self.cq.popleft())
            return results

    ring = IoUringSimulator()

    print("  === io_uring Simulation ===")
    print()

    # Batch 1: Prepare multiple network operations
    print("  Batch 1: Prepare 4 operations (0 syscalls so far)")
    ring.prep_sqe(OP_ACCEPT, 3, 0, 0, "accept_conn")
    ring.prep_sqe(OP_RECV, 5, 0x1000, 4096, "recv_market_data")
    ring.prep_sqe(OP_RECV, 6, 0x2000, 4096, "recv_order_ack")
    ring.prep_sqe(OP_SEND, 7, 0x3000, 128, "send_order")
    print(f"    SQ depth: {len(ring.sq)} entries pending")

    # Submit all at once
    n = ring.submit()
    print(f"    Submitted {n} ops with 1 syscall (total syscalls: {ring.syscall_count})")
    print()

    # Reap completions
    print("  Reap completions:")
    completions = ring.reap_completions()
    for cqe in completions:
        print(f"    {cqe}")

    print()

    # Compare with traditional approach
    print("  Traditional approach: 4 ops = 4 syscalls (accept+recv+recv+send)")
    print(f"  io_uring approach:    4 ops = {ring.syscall_count} syscall")
    print()

    # Batch 2: More operations
    print("  Batch 2: Another round of 3 operations")
    ring.prep_sqe(OP_READ, 10, 0x4000, 8192, "read_config")
    ring.prep_sqe(OP_WRITE, 11, 0x5000, 256, "write_log")
    ring.prep_sqe(OP_RECV, 5, 0x6000, 4096, "recv_more_data")
    n = ring.submit()
    print(f"    Submitted {n} ops (total syscalls: {ring.syscall_count})")

    completions = ring.reap_completions()
    for cqe in completions:
        print(f"    {cqe}")

    print()
    print(f"  Total: 7 I/O operations completed with only {ring.syscall_count} syscalls")
    print("  With SQPOLL mode, even submit() wouldn't need a syscall!")


# =============================================================================
# Demo 4: Compare Architecture Tradeoffs (DPDK vs AF_XDP vs io_uring)
# =============================================================================

def demo_4_architecture_comparison():
    """Structured comparison of kernel bypass technologies for HFT."""

    technologies = {
        "DPDK": {
            "bypass_level": "Full kernel bypass (Poll Mode Driver)",
            "typical_latency_us": 1.5,
            "cpu_overhead": "Dedicated core(s) spinning at 100%",
            "nic_requirement": "DPDK-supported NIC (Mellanox, Intel)",
            "kernel_tools": False,
            "zero_copy": True,
            "complexity": "Very High",
            "best_for": "Market data feed handlers, tick-to-trade",
            "drawbacks": [
                "NIC removed from kernel -- no tcpdump, no iptables",
                "Requires dedicated CPU cores (wasted if idle)",
                "Custom driver per NIC vendor",
                "Harder to debug and monitor",
            ],
        },
        "AF_XDP": {
            "bypass_level": "Partial bypass (XDP hook + UMEM)",
            "typical_latency_us": 3.0,
            "cpu_overhead": "Can use poll or interrupt mode",
            "nic_requirement": "Any NIC with XDP support",
            "kernel_tools": True,
            "zero_copy": True,
            "complexity": "Medium",
            "best_for": "Selective fast-path for specific traffic",
            "drawbacks": [
                "Slightly higher latency than DPDK",
                "Zero-copy mode not supported on all drivers",
                "XDP program complexity (eBPF)",
                "Linux only (5.4+)",
            ],
        },
        "io_uring": {
            "bypass_level": "Syscall batching (still uses kernel stack)",
            "typical_latency_us": 7.0,
            "cpu_overhead": "Low (optional SQPOLL for busy-polling)",
            "nic_requirement": "Any NIC",
            "kernel_tools": True,
            "zero_copy": True,
            "complexity": "Low-Medium",
            "best_for": "General async I/O, file + network combined",
            "drawbacks": [
                "Still traverses full kernel network stack",
                "Higher latency than true bypass",
                "Feature set still evolving",
                "Linux only (5.1+, zero-copy send via IORING_OP_SEND_ZC since 6.0)",
            ],
        },
    }

    print("  === Kernel Bypass Technology Comparison ===")
    print()

    for name, info in technologies.items():
        print(f"  [{name}]")
        print(f"    Bypass:     {info['bypass_level']}")
        print(f"    Latency:    ~{info['typical_latency_us']} us")
        print(f"    CPU:        {info['cpu_overhead']}")
        print(f"    NIC:        {info['nic_requirement']}")
        print(f"    Zero-copy:  {'Yes' if info['zero_copy'] else 'No'}")
        print(f"    Complexity: {info['complexity']}")
        print(f"    Best for:   {info['best_for']}")
        print(f"    Drawbacks:")
        for d in info['drawbacks']:
            print(f"      - {d}")
        print()

    # Decision matrix
    print("  === HFT Decision Matrix ===")
    print()
    print("  Scenario                              Recommendation")
    print("  " + "-" * 60)
    print("  Ultra-low latency market data          DPDK")
    print("  Fast path for subset of traffic        AF_XDP")
    print("  High-throughput order gateway           AF_XDP or DPDK")
    print("  General server with many connections    io_uring")
    print("  Risk/analytics (latency flexible)      io_uring")
    print("  Need kernel debugging tools            AF_XDP or io_uring")
    print("  Minimize CPU waste                     AF_XDP or io_uring")


# =============================================================================
# Demo 5: Measure Shared Memory vs Copy-Based IPC Performance
# =============================================================================

def demo_5_shared_memory_vs_copy():
    """Compare shared memory (mmap) vs copy-based (pipe) IPC.

    This demonstrates why zero-copy (UMEM, shared rings) matters.
    """

    MSG_SIZE = 4096
    NUM_MESSAGES = 50000
    test_data = b"M" * MSG_SIZE

    print("  === Shared Memory vs Copy-Based IPC ===")
    print(f"  Message size: {MSG_SIZE} bytes")
    print(f"  Messages: {NUM_MESSAGES}")
    print()

    # Method 1: Copy-based using pipe
    print("  [Method 1: Pipe (copy-based)]")
    r_fd, w_fd = os.pipe()

    start = time.perf_counter()
    for i in range(NUM_MESSAGES):
        os.write(w_fd, test_data)
        _ = os.read(r_fd, MSG_SIZE)
    pipe_time = time.perf_counter() - start

    os.close(r_fd)
    os.close(w_fd)

    pipe_throughput = (NUM_MESSAGES * MSG_SIZE) / pipe_time / 1e6
    print(f"    Time: {pipe_time:.4f}s")
    print(f"    Throughput: {pipe_throughput:.1f} MB/s")
    print(f"    Per-message: {pipe_time/NUM_MESSAGES*1e6:.2f} us")
    print()

    # Method 2: Shared memory using mmap
    print("  [Method 2: Shared Memory (mmap, simulating zero-copy)]")

    # Create anonymous mmap (shared memory region like UMEM)
    shared_buf = mmap.mmap(-1, MSG_SIZE * 2)  # Double buffer

    write_offset = 0
    read_offset = 0

    start = time.perf_counter()
    for i in range(NUM_MESSAGES):
        # "Producer" writes to shared memory (like NIC DMA into UMEM)
        shared_buf[write_offset:write_offset + MSG_SIZE] = test_data
        # "Consumer" reads from same memory (zero-copy -- same pages)
        _ = shared_buf[read_offset:read_offset + MSG_SIZE]
    mmap_time = time.perf_counter() - start

    shared_buf.close()

    mmap_throughput = (NUM_MESSAGES * MSG_SIZE) / mmap_time / 1e6
    print(f"    Time: {mmap_time:.4f}s")
    print(f"    Throughput: {mmap_throughput:.1f} MB/s")
    print(f"    Per-message: {mmap_time/NUM_MESSAGES*1e6:.2f} us")
    print()

    speedup = pipe_time / mmap_time if mmap_time > 0 else float('inf')
    print(f"  Shared memory speedup: {speedup:.1f}x faster")
    print()
    print("  Why this matters for AF_XDP:")
    print("    - UMEM is shared memory between kernel and userspace")
    print("    - NIC DMA writes directly into UMEM frames")
    print("    - Userspace reads from the SAME physical pages")
    print("    - Only frame descriptors (addresses) travel through rings")
    print("    - No memcpy of packet data at any point")


CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

// AF_XDP socket setup (libbpf + libxdp)
#include <xdp/xsk.h>
#include <bpf/libbpf.h>

// 1. Allocate UMEM (shared memory for zero-copy)
void *umem_area = mmap(NULL, UMEM_SIZE, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS | MAP_HUGETLB, -1, 0);
struct xsk_umem *umem;
xsk_umem__create(&umem, umem_area, UMEM_SIZE, &fill_ring, &comp_ring, NULL);

// 2. Create AF_XDP socket bound to NIC queue
struct xsk_socket *xsk;
struct xsk_socket_config cfg = {
    .rx_size = 4096,
    .tx_size = 4096,
    .bind_flags = XDP_ZEROCOPY,  // zero-copy mode
};
xsk_socket__create(&xsk, "eth0", /*queue=*/0, umem, &rx_ring, &tx_ring, &cfg);

// 3. Populate fill ring (give kernel frames to DMA into)
uint32_t idx;
xsk_ring_prod__reserve(&fill_ring, BATCH_SIZE, &idx);
for (int i = 0; i < BATCH_SIZE; i++)
    *xsk_ring_prod__fill_addr(&fill_ring, idx + i) = i * FRAME_SIZE;
xsk_ring_prod__submit(&fill_ring, BATCH_SIZE);

// 4. Poll-mode receive loop (no syscalls on fast path)
while (running) {
    uint32_t rcvd = xsk_ring_cons__peek(&rx_ring, BATCH_SIZE, &idx);
    for (uint32_t i = 0; i < rcvd; i++) {
        const struct xdp_desc *desc = xsk_ring_cons__rx_desc(&rx_ring, idx + i);
        uint8_t *pkt = xsk_umem__get_data(umem_area, desc->addr);  // zero-copy!
        process_packet(pkt, desc->len);
    }
    xsk_ring_cons__release(&rx_ring, rcvd);
    // Recycle frames back to fill ring for reuse
}

// KEY: xsk_umem__get_data returns a pointer into the DMA buffer.
// No memcpy. Kernel and userspace share the same physical pages.
// AF_XDP achieves ~2-5 Mpps per core (vs DPDK ~10-15 Mpps).
// Advantage over DPDK: works with existing kernel networking stack.
"""


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  Day 57: Kernel Bypass -- AF_XDP & io_uring")
    print("=" * 70)

    print("\n[Demo 1: Ring Buffer Simulation (SPSC)]")
    demo_1_ring_buffer_simulation()

    print("\n" + "-" * 70)
    print("\n[Demo 2: AF_XDP Four-Ring Architecture]")
    demo_2_af_xdp_rings()

    print("\n" + "-" * 70)
    print("\n[Demo 3: io_uring Submission/Completion Queues]")
    demo_3_io_uring_simulation()

    print("\n" + "-" * 70)
    print("\n[Demo 4: Architecture Comparison (DPDK vs AF_XDP vs io_uring)]")
    demo_4_architecture_comparison()

    print("\n" + "-" * 70)
    print("\n[Demo 5: Shared Memory vs Copy-Based IPC Performance]")
    demo_5_shared_memory_vs_copy()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - Ring buffers are THE primitive for high-perf kernel-user I/O")
    print("  - AF_XDP: XDP filter + UMEM zero-copy + 4 ring buffers")
    print("  - io_uring: batched syscalls via SQ/CQ shared memory rings")
    print("  - DPDK: full bypass, max performance, highest complexity")
    print("  - Zero-copy (shared memory) eliminates costly memcpy")
    print("  - Choose technology based on latency needs vs. complexity budget")
    print("=" * 70)
    print(CPP_REFERENCE)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Høiland-Jørgensen et al., "The eXpress Data Path: Fast Programmable
#   Packet Processing in the Operating System Kernel" (2018, ACM CoNEXT) —
#   the foundational XDP/AF_XDP design paper (PDF).
#   https://raw.githubusercontent.com/xdp-project/xdp-paper/main/xdp-the-express-data-path.pdf
# - Kernel docs, "AF_XDP" — the UMEM model, the four rings (FILL/RX/TX/
#   COMPLETION), and zero-copy vs copy modes.
#   https://docs.kernel.org/networking/af_xdp.html
# - Jonathan Corbet, "Accelerating Networking with AF_XDP" (LWN, 2018) —
#   how AF_XDP threads XDP redirect through to a userspace socket.
#   https://lwn.net/Articles/750845/
# - Jens Axboe, "Efficient IO with io_uring" (2019) — the SQ/CQ shared-ring
#   design behind the async I/O interface (PDF).
#   https://kernel.dk/io_uring.pdf
# =============================================================================
