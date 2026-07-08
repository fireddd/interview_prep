"""
Day 58: RDMA & InfiniBand
=========================

RDMA (Remote Direct Memory Access) allows one machine's NIC to read from or
write to another machine's memory WITHOUT involving the remote CPU at all.
This is the ultimate in low-latency networking -- sub-microsecond transfers
with zero CPU overhead on the remote side.

=============================================================================
How RDMA Works
=============================================================================

Traditional Networking:
    App A                                              App B
    ──────                                             ──────
    send()                                             recv()
      │                                                  ▲
      ▼                                                  │
    [Copy to kernel buffer]                    [Copy from kernel buffer]
      │                                                  ▲
      ▼                                                  │
    [TCP/IP stack processing]                  [TCP/IP stack processing]
      │                                                  ▲
      ▼                                                  │
    [NIC DMA from kernel buf] ───Network───► [NIC DMA to kernel buf]
      │                                                  │
      │         4 copies, 2 CPUs, full stack              │
      └──────────────────────────────────────────────────┘

RDMA (One-Sided Write):
    App A                                              App B
    ──────                                             ──────
    rdma_write()                                       (sleeping)
      │
      ▼                                            ┌───────────┐
    [Register memory region]                       │ Registered │
      │                                            │  Memory    │
      ▼                                            │  Region    │
    [NIC DMA read local buf] ──────Network────►    │   ┌───┐   │
                                   (RDMA)          │   │DMA│   │
                                                   │   │ ▼ │   │
                                                   │   │   │   │
                                                   └───┴───┴───┘
                                                   CPU B not involved!
      1 copy (DMA), 0 remote CPU, no stack

=============================================================================
RDMA Operations
=============================================================================

Two-Sided Operations (both sides participate):
  SEND/RECV: Like traditional sockets but bypassing kernel stack.
  - Receiver must pre-post receive buffers
  - Both CPUs involved (receiver calls ibv_post_recv)
  - Still faster than TCP because no kernel stack

One-Sided Operations (remote CPU NOT involved):
  RDMA READ:  Local NIC reads remote memory. Remote CPU unaware.
  RDMA WRITE: Local NIC writes remote memory. Remote CPU unaware.
  - Remote side only registers memory region + grants access
  - After setup, remote CPU can do other work or sleep
  - Lowest possible latency for data transfer

Atomic Operations:
  Compare-and-Swap, Fetch-and-Add on remote memory.
  - Implemented in NIC hardware
  - Enables distributed lock-free data structures

=============================================================================
RDMA Verbs API
=============================================================================

Key functions:
  ibv_open_device()    -- Open RDMA device
  ibv_alloc_pd()       -- Allocate Protection Domain
  ibv_reg_mr()         -- Register Memory Region (pin pages)
  ibv_create_cq()      -- Create Completion Queue
  ibv_create_qp()      -- Create Queue Pair (SQ + RQ)
  ibv_post_send()      -- Post send work request
  ibv_post_recv()      -- Post receive work request
  ibv_poll_cq()        -- Poll for completions

=============================================================================
Queue Pair (QP) Architecture
=============================================================================

    ┌─────────────────────────────────────────────────────────┐
    │                    Queue Pair (QP)                       │
    │                                                         │
    │   ┌─────────────────┐     ┌─────────────────────┐      │
    │   │   Send Queue     │     │   Receive Queue      │      │
    │   │   (SQ)           │     │   (RQ)                │      │
    │   │                  │     │                       │      │
    │   │  ┌────────────┐  │     │  ┌────────────────┐  │      │
    │   │  │ WR: SEND   │  │     │  │ WR: RECV buf   │  │      │
    │   │  │ WR: WRITE  │  │     │  │ WR: RECV buf   │  │      │
    │   │  │ WR: READ   │  │     │  │ WR: RECV buf   │  │      │
    │   │  └────────────┘  │     │  └────────────────┘  │      │
    │   └────────┬─────────┘     └──────────┬───────────┘      │
    │            │                          │                  │
    │            └──────────┬───────────────┘                  │
    │                       ▼                                  │
    │            ┌─────────────────────┐                       │
    │            │ Completion Queue    │                       │
    │            │ (CQ)               │                       │
    │            │                    │                       │
    │            │ ┌────────────────┐ │                       │
    │            │ │ CQE: SEND ok  │ │                       │
    │            │ │ CQE: RECV ok  │ │                       │
    │            │ │ CQE: WRITE ok │ │                       │
    │            │ └────────────────┘ │                       │
    │            └─────────────────────┘                       │
    └─────────────────────────────────────────────────────────┘

    WR = Work Request    CQE = Completion Queue Entry

=============================================================================
InfiniBand vs RoCE vs iWARP
=============================================================================

    ┌──────────────┬───────────────┬───────────────┬──────────────┐
    │   Feature    │  InfiniBand   │   RoCE v2     │    iWARP     │
    ├──────────────┼───────────────┼───────────────┼──────────────┤
    │ Network      │ Dedicated IB  │ Ethernet      │ Ethernet     │
    │ fabric       │ switches      │ (UDP/IP)      │ (TCP/IP)     │
    ├──────────────┼───────────────┼───────────────┼──────────────┤
    │ Latency      │ ~0.5-1 us     │ ~1-2 us       │ ~3-5 us      │
    ├──────────────┼───────────────┼───────────────┼──────────────┤
    │ Bandwidth    │ 200-400 Gbps  │ 100-400 Gbps  │ 10-100 Gbps  │
    │ (per port)   │ (HDR/NDR)     │               │              │
    ├──────────────┼───────────────┼───────────────┼──────────────┤
    │ Cost         │ Highest       │ Medium        │ Lower        │
    ├──────────────┼───────────────┼───────────────┼──────────────┤
    │ Routing      │ IB subnet     │ IP routable   │ IP routable  │
    │              │ manager       │               │              │
    ├──────────────┼───────────────┼───────────────┼──────────────┤
    │ Congestion   │ Credit-based  │ ECN/PFC       │ TCP-based    │
    │ control      │ flow control  │ (lossless)    │              │
    ├──────────────┼───────────────┼───────────────┼──────────────┤
    │ HFT usage    │ Exchange      │ Intra-DC      │ Rare         │
    │              │ co-location   │ communication │              │
    └──────────────┴───────────────┴───────────────┴──────────────┘

INTERVIEW QUESTIONS & ANSWERS
=============================

Q1: Why do HFT firms use RDMA for exchange co-location?
A1: At exchange co-location, every nanosecond matters. RDMA provides sub-
    microsecond latency because: (1) no kernel stack traversal, (2) no
    context switches, (3) NIC handles the protocol in hardware, (4) one-
    sided operations don't involve the remote CPU. For market data
    distribution within a co-lo rack, RDMA write can update a shared
    memory region across servers faster than any TCP-based approach.

Q2: Explain one-sided vs two-sided RDMA. When would you use each?
A2: Two-sided (SEND/RECV): Both sides participate. Receiver must pre-post
    buffers. Use for request-response patterns where both sides need to
    know about each message. One-sided (READ/WRITE): Remote CPU not
    involved. Use for: (a) publishing market data to many consumers
    (WRITE to each), (b) reading shared state from a remote server
    without interrupting it, (c) implementing distributed shared memory.
    One-sided is faster but requires careful memory management.

Q3: Why is memory registration important, and what is the overhead?
A3: Memory registration (ibv_reg_mr) pins physical pages so the NIC can
    DMA safely -- pages can't be swapped out while the NIC accesses them.
    This involves: (1) pinning pages in physical memory, (2) programming
    the NIC's translation table (virtual -> physical), (3) creating
    protection keys (rkey/lkey). The overhead is significant (milliseconds
    for large regions) so it's done at startup, not per-message. Memory
    registration is the #1 hidden cost that surprises RDMA newcomers.

Q4: How does RDMA achieve sub-microsecond latency?
A4: Multiple factors: (1) Zero kernel involvement for data path -- verbs
    go directly from userspace to NIC via memory-mapped doorbell registers,
    (2) NIC implements the transport protocol in hardware (no software
    TCP/IP stack), (3) DMA engine moves data without CPU copies, (4) For
    one-sided ops, remote CPU is not on the critical path at all. The
    total path is: app -> doorbell -> NIC -> wire -> remote NIC -> DMA.

Q5: What is a Queue Pair and why is it designed this way?
A5: A Queue Pair (QP) has a Send Queue and Receive Queue, connected to a
    Completion Queue. This design allows: (1) asynchronous operation --
    post work requests and continue without waiting, (2) batching --
    post multiple WRs before ringing the doorbell, (3) separation of
    concerns -- send and receive paths are independent, (4) hardware
    offload -- the NIC processes WRs directly from these queues. The CQ
    provides a single point to poll for all completions.

KEY TAKEAWAYS FOR HFT
=====================
- RDMA provides sub-microsecond latency by bypassing the kernel entirely
- One-sided operations (READ/WRITE) don't involve remote CPU at all
- Memory registration (pinning) is essential but has startup cost
- InfiniBand for lowest latency, RoCE for Ethernet compatibility
- Queue Pairs enable asynchronous, batched, hardware-offloaded I/O
- RDMA is standard for exchange co-location and intra-datacenter HFT
"""

import os
import sys
import time
import struct
import mmap
import threading
import multiprocessing
from collections import deque, OrderedDict
from enum import Enum, auto

# =============================================================================
# Demo 1: Simulate RDMA Verb Semantics
# =============================================================================

def demo_1_rdma_verbs():
    """Simulate the RDMA verbs API with Python queues.

    Models: ibv_post_send, ibv_post_recv, ibv_poll_cq
    """

    class WROpcode(Enum):
        SEND = auto()
        RECV = auto()
        RDMA_READ = auto()
        RDMA_WRITE = auto()
        COMP_SWAP = auto()
        FETCH_ADD = auto()

    class WorkRequest:
        _id_counter = 0

        def __init__(self, opcode, local_addr, length, remote_addr=None, rkey=None):
            WorkRequest._id_counter += 1
            self.wr_id = WorkRequest._id_counter
            self.opcode = opcode
            self.local_addr = local_addr
            self.length = length
            self.remote_addr = remote_addr
            self.rkey = rkey

        def __repr__(self):
            return f"WR(id={self.wr_id}, op={self.opcode.name}, len={self.length})"

    class CompletionEntry:
        def __init__(self, wr_id, status, opcode, byte_len):
            self.wr_id = wr_id
            self.status = status  # "OK" or error string
            self.opcode = opcode
            self.byte_len = byte_len

        def __repr__(self):
            return f"CQE(wr_id={self.wr_id}, status={self.status}, op={self.opcode.name}, bytes={self.byte_len})"

    class QueuePair:
        """Simulated RDMA Queue Pair."""

        def __init__(self, qp_num, cq):
            self.qp_num = qp_num
            self.send_queue = deque()
            self.recv_queue = deque()
            self.cq = cq
            self.state = "INIT"

        def modify_to_rts(self):
            """Transition QP to Ready-To-Send state."""
            self.state = "INIT -> RTR -> RTS"

        def post_send(self, wr):
            """ibv_post_send: post a work request to the send queue."""
            self.send_queue.append(wr)
            return True

        def post_recv(self, wr):
            """ibv_post_recv: post a receive buffer."""
            wr.opcode = WROpcode.RECV
            self.recv_queue.append(wr)
            return True

        def process_sends(self, remote_memory=None):
            """Simulate NIC processing send queue (hardware does this)."""
            while self.send_queue:
                wr = self.send_queue.popleft()
                # Simulate the operation
                if wr.opcode == WROpcode.RDMA_WRITE and remote_memory is not None:
                    remote_memory[wr.remote_addr:wr.remote_addr + wr.length] = \
                        bytearray(wr.length)

                self.cq.append(CompletionEntry(
                    wr.wr_id, "OK", wr.opcode, wr.length
                ))

        def process_recvs(self, data_len):
            """Simulate receiving data into a posted recv buffer."""
            if self.recv_queue:
                wr = self.recv_queue.popleft()
                self.cq.append(CompletionEntry(
                    wr.wr_id, "OK", WROpcode.RECV, data_len
                ))
                return True
            return False

    # Create completion queue and queue pair
    cq = deque()
    qp = QueuePair(qp_num=1, cq=cq)
    qp.modify_to_rts()

    print("  === RDMA Verbs Simulation ===")
    print(f"  QP state transition: {qp.state}")
    print()

    # Post receive buffers (must be done before any data arrives)
    print("  ibv_post_recv: Pre-posting 3 receive buffers")
    for i in range(3):
        wr = WorkRequest(WROpcode.RECV, local_addr=0x1000 + i * 4096, length=4096)
        qp.post_recv(wr)
        print(f"    Posted: {wr}")
    print()

    # Post send work requests
    print("  ibv_post_send: Posting send operations")
    sends = [
        WorkRequest(WROpcode.SEND, local_addr=0x5000, length=128),
        WorkRequest(WROpcode.RDMA_WRITE, local_addr=0x6000, length=256,
                    remote_addr=0xA000, rkey=0x1234),
        WorkRequest(WROpcode.RDMA_READ, local_addr=0x7000, length=512,
                    remote_addr=0xB000, rkey=0x1234),
    ]
    for wr in sends:
        qp.post_send(wr)
        print(f"    Posted: {wr}")
    print()

    # Process (simulate NIC hardware)
    qp.process_sends()
    qp.process_recvs(data_len=64)
    qp.process_recvs(data_len=128)

    # Poll completion queue
    print("  ibv_poll_cq: Polling for completions")
    while cq:
        cqe = cq.popleft()
        print(f"    {cqe}")

    print()
    print("  Key: In real RDMA, the NIC hardware processes WRs from the queues.")
    print("  The CPU only posts WRs and polls CQ -- no data path involvement.")


# =============================================================================
# Demo 2: Simulate One-Sided RDMA Read/Write
# =============================================================================

def demo_2_one_sided_rdma():
    """Simulate one-sided RDMA operations using shared memory.

    In real RDMA, the remote CPU is NOT involved in one-sided operations.
    We simulate this by having a "remote" memory region that the "local"
    side can read/write directly.
    """

    # Simulate remote server's registered memory region
    REGION_SIZE = 1024
    remote_memory = mmap.mmap(-1, REGION_SIZE)  # Anonymous mmap

    # Remote server "registers" memory and publishes rkey + address
    remote_info = {
        "rkey": 0xABCD,
        "base_addr": 0,
        "length": REGION_SIZE,
    }

    # Remote server pre-fills some data (e.g., market data)
    market_data = struct.pack("!d d d", 185.50, 185.52, 1000.0)  # bid, ask, volume
    remote_memory[:len(market_data)] = market_data

    print("  === One-Sided RDMA Simulation ===")
    print(f"  Remote memory region: {REGION_SIZE} bytes, rkey=0x{remote_info['rkey']:X}")
    print(f"  Pre-loaded market data: bid=185.50, ask=185.52, vol=1000")
    print()

    # --- RDMA READ (local reads from remote, remote CPU not involved) ---
    print("  [RDMA READ] Local side reads remote memory")
    print("    (Remote CPU is sleeping / doing other work)")

    # In real RDMA: ibv_post_send with IBV_WR_RDMA_READ
    # NIC fetches data from remote memory via RDMA protocol
    local_buffer = remote_memory[:len(market_data)]  # Simulates NIC DMA
    bid, ask, vol = struct.unpack("!d d d", local_buffer)
    print(f"    Read market data: bid={bid}, ask={ask}, volume={vol}")
    print()

    # --- RDMA WRITE (local writes to remote, remote CPU not involved) ---
    print("  [RDMA WRITE] Local side writes to remote memory")
    print("    (Remote CPU still not involved!)")

    # Write an order into the remote memory region
    order_offset = 256
    order_data = struct.pack("!4s d I c",
                             b"AAPL", 185.51, 100, b"B")  # symbol, price, qty, side
    remote_memory[order_offset:order_offset + len(order_data)] = order_data

    # Verify the write (remote side later reads its own memory)
    sym, price, qty, side = struct.unpack("!4s d I c",
        remote_memory[order_offset:order_offset + len(order_data)])
    print(f"    Wrote order: {sym.decode()} {side.decode()} {qty}@{price}")
    print()

    # --- Timing comparison ---
    print("  [Latency Comparison]")
    iterations = 100000

    # Simulate RDMA read latency (just memory access)
    start = time.perf_counter()
    for _ in range(iterations):
        _ = remote_memory[:24]
    rdma_time = time.perf_counter() - start

    # Simulate traditional copy (kernel buffer + userspace buffer)
    kernel_buf = bytearray(24)
    user_buf = bytearray(24)
    start = time.perf_counter()
    for _ in range(iterations):
        kernel_buf[:] = remote_memory[:24]  # NIC -> kernel
        user_buf[:] = kernel_buf[:]          # kernel -> user
    copy_time = time.perf_counter() - start

    print(f"    RDMA (1 copy):       {rdma_time/iterations*1e6:.3f} us/op")
    print(f"    Traditional (2 copies): {copy_time/iterations*1e6:.3f} us/op")
    print(f"    Speedup: {copy_time/rdma_time:.1f}x")

    remote_memory.close()

    print()
    print("  Key insight: One-sided RDMA ops bypass the remote CPU entirely.")
    print("  The NIC on the remote side handles DMA -- CPU can do other work.")


# =============================================================================
# Demo 3: Compare Message Passing vs Shared Memory Approaches
# =============================================================================

def demo_3_message_passing_vs_shared_memory():
    """Compare two-sided (message passing) vs one-sided (shared memory) latency.

    Two-sided: both CPUs must coordinate (like SEND/RECV)
    One-sided: only one CPU active (like RDMA READ/WRITE)
    """

    NUM_OPS = 100000
    DATA_SIZE = 64  # Typical market data update

    print("  === Message Passing vs Shared Memory ===")
    print(f"  Operations: {NUM_OPS}, data size: {DATA_SIZE} bytes")
    print()

    # --- Two-sided: Simulate SEND/RECV with pipes ---
    print("  [Two-Sided: SEND/RECV (pipe simulation)]")
    r_fd, w_fd = os.pipe()
    data = b"X" * DATA_SIZE

    start = time.perf_counter()
    for _ in range(NUM_OPS):
        os.write(w_fd, data)        # SEND
        _ = os.read(r_fd, DATA_SIZE) # RECV (both CPUs involved)
    two_sided_time = time.perf_counter() - start

    os.close(r_fd)
    os.close(w_fd)

    print(f"    Total time: {two_sided_time:.4f}s")
    print(f"    Per-op: {two_sided_time/NUM_OPS*1e6:.2f} us")
    print()

    # --- One-sided: Simulate RDMA WRITE with shared memory ---
    print("  [One-Sided: RDMA WRITE (shared memory)]")
    shared = mmap.mmap(-1, DATA_SIZE * 2)
    data_bytes = b"Y" * DATA_SIZE

    start = time.perf_counter()
    for _ in range(NUM_OPS):
        shared[:DATA_SIZE] = data_bytes  # RDMA WRITE (only writer CPU active)
        # Reader CPU does NOT need to participate in the write
    one_sided_time = time.perf_counter() - start

    shared.close()

    print(f"    Total time: {one_sided_time:.4f}s")
    print(f"    Per-op: {one_sided_time/NUM_OPS*1e6:.2f} us")
    print()

    print(f"  One-sided is {two_sided_time/one_sided_time:.1f}x faster than two-sided")
    print()
    print("  In real RDMA:")
    print("    Two-sided SEND/RECV: ~1-2 us (both CPUs coordinate)")
    print("    One-sided WRITE:     ~0.5-1 us (remote CPU free)")
    print("    One-sided READ:      ~1-2 us (extra round trip to fetch)")


# =============================================================================
# Demo 4: Queue Pair Simulator with Send/Receive/Completion Queues
# =============================================================================

def demo_4_queue_pair_simulator():
    """Full Queue Pair lifecycle: create, connect, exchange data, tear down."""

    class QPState(Enum):
        RESET = auto()
        INIT = auto()
        RTR = auto()   # Ready To Receive
        RTS = auto()   # Ready To Send
        ERROR = auto()

    class MemoryRegion:
        """Simulated registered memory region."""

        _key_counter = 0

        def __init__(self, buffer, access_flags):
            MemoryRegion._key_counter += 1
            self.lkey = MemoryRegion._key_counter
            self.rkey = MemoryRegion._key_counter + 1000
            self.buffer = buffer
            self.access_flags = access_flags
            self.addr = id(buffer)  # Simulated virtual address

        def __repr__(self):
            return f"MR(lkey={self.lkey}, rkey={self.rkey}, size={len(self.buffer)})"

    class FullQueuePair:
        """Complete QP with state machine and flow control."""

        def __init__(self, qp_num):
            self.qp_num = qp_num
            self.state = QPState.RESET
            self.sq = deque()
            self.rq = deque()
            self.cq = deque()
            self.sq_depth = 0
            self.rq_depth = 0
            self.max_sq = 256
            self.max_rq = 256
            self.remote_qp = None
            self.stats = {"sends": 0, "recvs": 0, "rdma_writes": 0, "rdma_reads": 0}

        def modify_state(self, new_state):
            """State transitions must follow: RESET -> INIT -> RTR -> RTS"""
            valid = {
                QPState.RESET: QPState.INIT,
                QPState.INIT: QPState.RTR,
                QPState.RTR: QPState.RTS,
            }
            if valid.get(self.state) == new_state:
                old = self.state
                self.state = new_state
                return True
            return False

        def connect(self, remote_qp):
            """Simulate QP connection (exchange QP info via out-of-band)."""
            self.remote_qp = remote_qp

        def post_send_wr(self, opcode, data, remote_addr=None):
            if self.state != QPState.RTS:
                return False, "QP not in RTS state"
            if self.sq_depth >= self.max_sq:
                return False, "SQ full"

            self.sq.append({"opcode": opcode, "data": data, "remote_addr": remote_addr})
            self.sq_depth += 1
            return True, "Posted"

        def post_recv_wr(self, buffer_size=4096):
            if self.state not in (QPState.RTR, QPState.RTS):
                return False
            if self.rq_depth >= self.max_rq:
                return False

            self.rq.append({"buffer": bytearray(buffer_size), "size": buffer_size})
            self.rq_depth += 1
            return True

        def process(self):
            """Simulate NIC processing work requests."""
            completions = []

            while self.sq:
                wr = self.sq.popleft()
                self.sq_depth -= 1

                if wr["opcode"] == "SEND" and self.remote_qp:
                    # Deliver to remote's receive queue
                    if self.remote_qp.rq:
                        recv_wr = self.remote_qp.rq.popleft()
                        self.remote_qp.rq_depth -= 1
                        recv_wr["buffer"][:len(wr["data"])] = wr["data"]
                        self.remote_qp.cq.append({
                            "type": "RECV", "bytes": len(wr["data"]),
                            "status": "OK"
                        })
                        self.remote_qp.stats["recvs"] += 1
                    completions.append({
                        "type": "SEND", "bytes": len(wr["data"]),
                        "status": "OK"
                    })
                    self.stats["sends"] += 1

                elif wr["opcode"] == "RDMA_WRITE":
                    completions.append({
                        "type": "RDMA_WRITE", "bytes": len(wr["data"]),
                        "status": "OK"
                    })
                    self.stats["rdma_writes"] += 1

                elif wr["opcode"] == "RDMA_READ":
                    completions.append({
                        "type": "RDMA_READ", "bytes": wr.get("remote_addr", 0),
                        "status": "OK"
                    })
                    self.stats["rdma_reads"] += 1

            self.cq.extend(completions)
            return completions

        def poll_cq(self, max_entries=16):
            results = []
            while self.cq and len(results) < max_entries:
                results.append(self.cq.popleft())
            return results

    print("  === Queue Pair Lifecycle Simulation ===")
    print()

    # Create two QPs (one per side)
    qp_a = FullQueuePair(qp_num=1)
    qp_b = FullQueuePair(qp_num=2)

    # State transitions
    print("  Step 1: QP State Transitions")
    for qp, name in [(qp_a, "QP_A"), (qp_b, "QP_B")]:
        for state in [QPState.INIT, QPState.RTR, QPState.RTS]:
            ok = qp.modify_state(state)
            print(f"    {name}: -> {state.name}: {'OK' if ok else 'FAILED'}")
    print()

    # Connect QPs
    print("  Step 2: Connect QPs (exchange info via out-of-band channel)")
    qp_a.connect(qp_b)
    qp_b.connect(qp_a)
    print(f"    QP_A (qp_num={qp_a.qp_num}) <--> QP_B (qp_num={qp_b.qp_num})")
    print()

    # Post receive buffers on B
    print("  Step 3: QP_B pre-posts receive buffers")
    for _ in range(3):
        qp_b.post_recv_wr(4096)
    print(f"    Posted {qp_b.rq_depth} recv buffers")
    print()

    # A sends messages to B
    print("  Step 4: QP_A sends messages (two-sided)")
    messages = [b"ORDER_NEW_AAPL", b"ORDER_CANCEL_42", b"HEARTBEAT"]
    for msg in messages:
        ok, status = qp_a.post_send_wr("SEND", msg)
        print(f"    Post SEND '{msg.decode()}': {status}")

    # Process
    qp_a.process()
    print()

    # Poll completions on both sides
    print("  Step 5: Poll completions")
    print("    QP_A completions (sends):")
    for cqe in qp_a.poll_cq():
        print(f"      {cqe}")
    print("    QP_B completions (receives):")
    for cqe in qp_b.poll_cq():
        print(f"      {cqe}")
    print()

    # RDMA operations
    print("  Step 6: One-sided RDMA operations")
    qp_a.post_send_wr("RDMA_WRITE", b"MARKET_UPDATE_XYZ", remote_addr=0x10000)
    qp_a.post_send_wr("RDMA_READ", b"", remote_addr=256)
    qp_a.process()

    print("    QP_A completions (RDMA ops, remote CPU not involved):")
    for cqe in qp_a.poll_cq():
        print(f"      {cqe}")
    print()

    # Stats
    print("  Step 7: QP Statistics")
    for qp, name in [(qp_a, "QP_A"), (qp_b, "QP_B")]:
        print(f"    {name}: {dict(qp.stats)}")


# =============================================================================
# Demo 5: Memory Registration Concept
# =============================================================================

def demo_5_memory_registration():
    """Demonstrate why memory registration (pinning) matters for RDMA.

    Memory registration tells the NIC which virtual memory regions it can
    DMA to/from. This requires pinning pages so the OS doesn't swap them.
    """

    class MemoryRegistrationTable:
        """Simulates the NIC's memory translation and protection table."""

        def __init__(self):
            self.regions = OrderedDict()  # rkey -> region info
            self._next_key = 1
            self.total_pinned = 0
            self.page_size = 4096

        def register(self, buffer, access_flags):
            """ibv_reg_mr: Register a memory region.

            In real RDMA this:
            1. Pins physical pages (prevents swapping)
            2. Programs NIC's IOMMU / translation table
            3. Returns lkey (local) and rkey (remote) for access
            """
            start_time = time.perf_counter()

            size = len(buffer)
            num_pages = (size + self.page_size - 1) // self.page_size

            # Simulate page pinning overhead (proportional to region size)
            # Real cost: ~10us per page for small regions, amortized for large
            pinning_cost_us = num_pages * 0.01  # Simulated

            lkey = self._next_key
            rkey = self._next_key + 10000
            self._next_key += 1

            self.regions[lkey] = {
                "lkey": lkey,
                "rkey": rkey,
                "size": size,
                "num_pages": num_pages,
                "access": access_flags,
                "buffer_id": id(buffer),
                "pinned": True,
            }
            self.total_pinned += size

            elapsed = time.perf_counter() - start_time

            return {
                "lkey": lkey,
                "rkey": rkey,
                "pages_pinned": num_pages,
                "time_us": elapsed * 1e6,
            }

        def deregister(self, lkey):
            """ibv_dereg_mr: Deregister and unpin."""
            if lkey in self.regions:
                region = self.regions.pop(lkey)
                self.total_pinned -= region["size"]
                return True
            return False

        def validate_access(self, lkey, offset, length):
            """Check if a DMA access is valid (NIC does this in hardware)."""
            if lkey not in self.regions:
                return False, "Invalid lkey -- memory not registered"
            region = self.regions[lkey]
            if not region["pinned"]:
                return False, "Memory not pinned -- page fault!"
            if offset + length > region["size"]:
                return False, "Access out of bounds"
            return True, "OK"

        def summary(self):
            return {
                "num_regions": len(self.regions),
                "total_pinned_bytes": self.total_pinned,
                "total_pinned_MB": self.total_pinned / (1024 * 1024),
            }

    mrt = MemoryRegistrationTable()

    print("  === Memory Registration Simulation ===")
    print()

    # Register various memory regions
    print("  Registering memory regions (ibv_reg_mr):")
    regions = [
        ("Market data buffer", bytearray(64 * 1024), "LOCAL_WRITE|REMOTE_READ"),
        ("Order entry buffer", bytearray(4 * 1024), "LOCAL_WRITE|REMOTE_WRITE"),
        ("Response buffer", bytearray(16 * 1024), "LOCAL_READ|REMOTE_WRITE"),
        ("Large data region", bytearray(1024 * 1024), "LOCAL_WRITE|REMOTE_READ|REMOTE_WRITE"),
    ]

    registered = []
    for name, buf, access in regions:
        result = mrt.register(buf, access)
        registered.append(result)
        print(f"    {name}:")
        print(f"      Size: {len(buf):,} bytes, Pages pinned: {result['pages_pinned']}")
        print(f"      lkey={result['lkey']}, rkey={result['rkey']}")
        print(f"      Access: {access}")
    print()

    # Show total pinned memory
    summary = mrt.summary()
    print(f"  Total registered regions: {summary['num_regions']}")
    print(f"  Total pinned memory: {summary['total_pinned_bytes']:,} bytes ({summary['total_pinned_MB']:.2f} MB)")
    print()

    # Validate DMA access
    print("  Validating DMA access (NIC checks on every operation):")
    checks = [
        (1, 0, 1024, "Read 1KB from market data buffer"),
        (1, 60000, 8192, "Read 8KB at end of market data buffer"),
        (99, 0, 100, "Access with invalid lkey"),
        (2, 0, 256, "Write order to order entry buffer"),
    ]

    for lkey, offset, length, desc in checks:
        valid, msg = mrt.validate_access(lkey, offset, length)
        status = "PASS" if valid else "FAIL"
        print(f"    [{status}] {desc}: {msg}")
    print()

    # Deregister
    print("  Deregistering region (ibv_dereg_mr):")
    mrt.deregister(1)
    print(f"    Deregistered lkey=1")
    summary = mrt.summary()
    print(f"    Remaining pinned: {summary['total_pinned_bytes']:,} bytes")
    print()

    # Benchmark registration overhead
    print("  Registration overhead benchmark:")
    sizes = [4096, 64*1024, 1024*1024, 16*1024*1024]
    for size in sizes:
        buf = bytearray(size)
        start = time.perf_counter()
        for _ in range(100):
            result = mrt.register(buf, "LOCAL_WRITE")
            mrt.deregister(result["lkey"])
        elapsed = (time.perf_counter() - start) / 100
        print(f"    {size:>12,} bytes: {elapsed*1e6:>8.1f} us/registration")

    print()
    print("  Key takeaway: Register memory at startup, not per-message!")
    print("  Registration cost is O(pages) -- prohibitive for hot path.")
    print("  HFT systems pre-register all buffers during initialization.")


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  Day 58: RDMA & InfiniBand")
    print("=" * 70)

    print("\n[Demo 1: RDMA Verb Semantics (post_send, post_recv, poll_cq)]")
    demo_1_rdma_verbs()

    print("\n" + "-" * 70)
    print("\n[Demo 2: One-Sided RDMA Read/Write]")
    demo_2_one_sided_rdma()

    print("\n" + "-" * 70)
    print("\n[Demo 3: Message Passing vs Shared Memory]")
    demo_3_message_passing_vs_shared_memory()

    print("\n" + "-" * 70)
    print("\n[Demo 4: Queue Pair Simulator]")
    demo_4_queue_pair_simulator()

    print("\n" + "-" * 70)
    print("\n[Demo 5: Memory Registration (Why Pinned Memory Matters)]")
    demo_5_memory_registration()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - RDMA bypasses kernel entirely: NIC-to-NIC data transfer")
    print("  - One-sided ops (READ/WRITE) don't involve remote CPU at all")
    print("  - Queue Pairs: async, batched, hardware-offloaded I/O")
    print("  - Memory registration pins pages for safe NIC DMA access")
    print("  - InfiniBand: lowest latency; RoCE: Ethernet compatible")
    print("  - HFT co-location: RDMA standard for sub-microsecond IPC")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Kalia, Kaminsky & Andersen, "Design Guidelines for High Performance
#   RDMA Systems" (2016, USENIX ATC) — one-sided vs two-sided verbs, PCIe
#   transactions, and NIC-level tuning (paper + slides + video).
#   https://www.usenix.org/conference/atc16/technical-sessions/presentation/kalia
# - RDMAmojo (Dotan Barak) — "Which Queue Pair type to use" — a practical
#   libibverbs walkthrough of QP types (RC/UC/UD) and their tradeoffs —
#   https://www.rdmamojo.com/2013/06/01/which-queue-pair-type-to-use/
# =============================================================================
