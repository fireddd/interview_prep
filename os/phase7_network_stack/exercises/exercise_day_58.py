"""
Exercise -- Day 58: RDMA & InfiniBand
=======================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_58.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In RDMA one-sided WRITE, which CPU(s) are involved in the data transfer?
    A) Both local and remote CPUs
    B) Only the local CPU (remote CPU is not involved)
    C) Only the remote CPU
    D) Neither CPU -- it is fully hardware-driven after setup

Q2: What is the purpose of memory registration (ibv_reg_mr) in RDMA?
    A) To encrypt memory regions for secure transfer
    B) To compress data before RDMA operations
    C) To pin physical pages and program the NIC's translation table
       so the NIC can DMA safely
    D) To allocate memory from the NIC's onboard RAM

Q3: What are the three components of an RDMA Queue Pair?
    A) Input Queue, Output Queue, Error Queue
    B) Send Queue, Receive Queue, Completion Queue
    C) Read Queue, Write Queue, Atomic Queue
    D) Request Queue, Response Queue, Notification Queue

Q4: Which RDMA transport runs over standard Ethernet infrastructure?
    A) InfiniBand
    B) Fibre Channel
    C) RoCE (RDMA over Converged Ethernet)
    D) ATM (Asynchronous Transfer Mode)

Q5: Why is RDMA preferred over TCP for HFT exchange co-location?
    A) RDMA supports larger packet sizes
    B) RDMA provides encryption that TCP lacks
    C) RDMA bypasses the kernel stack entirely, with NIC handling the
       protocol in hardware, achieving sub-microsecond latency
    D) RDMA uses less bandwidth than TCP

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  In RDMA one-sided WRITE, the local CPU posts the work request and
        the local NIC DMAs the data to the remote NIC, which writes it
        into the remote registered memory region. The remote CPU is
        completely uninvolved -- it can be sleeping or doing other work.

Q2 = C  ibv_reg_mr pins pages in physical memory so the OS cannot swap
        them out while the NIC performs DMA. It also programs the NIC's
        address translation table (virtual to physical) and creates
        protection keys (lkey for local, rkey for remote access).

Q3 = B  A Queue Pair consists of a Send Queue (for outgoing operations
        like SEND, RDMA_WRITE, RDMA_READ), a Receive Queue (for pre-
        posted receive buffers), and a Completion Queue (where the NIC
        reports operation completions).

Q4 = C  RoCE v2 encapsulates RDMA packets in UDP/IP, allowing RDMA over
        standard Ethernet switches. InfiniBand requires dedicated IB
        switches. iWARP also runs over Ethernet but uses TCP.

Q5 = C  RDMA eliminates the entire kernel network stack from the data
        path. The NIC implements the transport protocol in hardware,
        and one-sided operations don't even involve the remote CPU.
        This achieves sub-microsecond latency vs. 10+ us for TCP.
"""

import os
import sys
import time
import mmap
import struct
import threading
from collections import deque, OrderedDict
from enum import Enum, auto
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Implement a Queue Pair Simulator with Completion Queue
# =============================================================================
def exercise_1():
    """TODO: Build a complete Queue Pair simulator.

    Requirements:
    - Send Queue (SQ): holds work requests for outgoing operations
    - Receive Queue (RQ): holds pre-posted receive buffers
    - Completion Queue (CQ): shared between SQ and RQ completions
    - post_send(opcode, data): add to SQ
    - post_recv(buf_size): add to RQ
    - process(): simulate NIC processing SQ entries
    - poll_cq(max_entries): return completed operations
    - Support opcodes: SEND, RDMA_READ, RDMA_WRITE
    - Track statistics: ops posted, ops completed, bytes transferred
    """
    pass


# =============================================================================
# EXERCISE 2: Simulate One-Sided RDMA Read/Write with Shared Memory
# =============================================================================
def exercise_2():
    """TODO: Simulate RDMA one-sided operations.

    Requirements:
    - Create a "remote" memory region using mmap
    - register_memory(buffer, access_flags) -> returns rkey, lkey
    - rdma_write(rkey, remote_offset, local_data): write local data to remote
    - rdma_read(rkey, remote_offset, length): read from remote memory
    - Remote side should NOT call any functions during read/write
    - Verify data integrity after operations
    - Measure operation latency
    """
    pass


# =============================================================================
# EXERCISE 3: Compare Two-Sided vs One-Sided Operation Latency
# =============================================================================
def exercise_3():
    """TODO: Benchmark two-sided (SEND/RECV) vs one-sided (RDMA WRITE).

    Requirements:
    - Two-sided: use pipe (simulates both CPUs coordinating)
    - One-sided: use shared mmap (simulates only writer CPU active)
    - Run N iterations of each for fair comparison
    - Measure per-operation latency in microseconds
    - Show total and average times
    - Explain why one-sided is faster
    """
    pass


# =============================================================================
# EXERCISE 4: Build an RDMA Connection Manager (State Machine)
# =============================================================================
def exercise_4():
    """TODO: Implement the RDMA connection state machine.

    Requirements:
    - States: IDLE, ADDR_RESOLVED, ROUTE_RESOLVED, CONNECTED,
              DISCONNECTING, DISCONNECTED, ERROR
    - Valid transitions:
        IDLE -> ADDR_RESOLVED (resolve_addr)
        ADDR_RESOLVED -> ROUTE_RESOLVED (resolve_route)
        ROUTE_RESOLVED -> CONNECTED (connect)
        CONNECTED -> DISCONNECTING (disconnect)
        DISCONNECTING -> DISCONNECTED (disconnect_complete)
        Any -> ERROR (on error)
    - Log all state transitions with timestamps
    - Reject invalid transitions
    - Simulate a full connection lifecycle: connect, exchange data, disconnect
    """
    pass


# =============================================================================
# EXERCISE 5: Implement a Memory Registration Simulator
# =============================================================================
def exercise_5():
    """TODO: Build a memory registration manager.

    Requirements:
    - register(buffer, access_flags): pin pages, return MR with lkey/rkey
    - deregister(lkey): unpin and remove registration
    - validate(lkey, offset, length): check if access is valid
    - Track: total pinned memory, number of regions, pages per region
    - access_flags: LOCAL_READ, LOCAL_WRITE, REMOTE_READ, REMOTE_WRITE
    - Benchmark: measure registration time vs. region size
    - Show why registration should be done at startup, not per-message
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝


def solution_1():
    """Queue Pair simulator with completion queue."""

    class WROpcode(Enum):
        SEND = auto()
        RDMA_READ = auto()
        RDMA_WRITE = auto()

    class QueuePair:
        def __init__(self, max_sq=64, max_rq=64, max_cq=128):
            self.sq = deque()
            self.rq = deque()
            self.cq = deque()
            self.max_sq = max_sq
            self.max_rq = max_rq
            self.max_cq = max_cq
            self._wr_id = 0
            self.stats = {
                "posted_send": 0, "posted_recv": 0,
                "completed": 0, "bytes_tx": 0, "bytes_rx": 0,
            }

        def post_send(self, opcode, data=b""):
            if len(self.sq) >= self.max_sq:
                return None, "SQ full"
            self._wr_id += 1
            wr = {"wr_id": self._wr_id, "opcode": opcode,
                  "data": data, "length": len(data)}
            self.sq.append(wr)
            self.stats["posted_send"] += 1
            return self._wr_id, "OK"

        def post_recv(self, buf_size=4096):
            if len(self.rq) >= self.max_rq:
                return None, "RQ full"
            self._wr_id += 1
            wr = {"wr_id": self._wr_id, "buf": bytearray(buf_size),
                  "buf_size": buf_size}
            self.rq.append(wr)
            self.stats["posted_recv"] += 1
            return self._wr_id, "OK"

        def process(self, remote_qp=None):
            """Simulate NIC processing."""
            while self.sq:
                wr = self.sq.popleft()
                op = wr["opcode"]
                length = wr["length"]

                if op == WROpcode.SEND and remote_qp and remote_qp.rq:
                    recv_wr = remote_qp.rq.popleft()
                    recv_wr["buf"][:length] = wr["data"][:length]
                    remote_qp.cq.append({
                        "wr_id": recv_wr["wr_id"], "opcode": "RECV",
                        "status": "OK", "bytes": length})
                    remote_qp.stats["completed"] += 1
                    remote_qp.stats["bytes_rx"] += length

                self.cq.append({
                    "wr_id": wr["wr_id"], "opcode": op.name,
                    "status": "OK", "bytes": length})
                self.stats["completed"] += 1
                self.stats["bytes_tx"] += length

        def poll_cq(self, max_entries=16):
            results = []
            while self.cq and len(results) < max_entries:
                results.append(self.cq.popleft())
            return results

    # Create two connected QPs
    qp_a = QueuePair()
    qp_b = QueuePair()

    # Pre-post receives on B
    for _ in range(5):
        qp_b.post_recv(4096)
    print(f"  QP_B: pre-posted {qp_b.stats['posted_recv']} recv buffers")

    # A sends to B
    messages = [b"ORDER_1", b"ORDER_2", b"CANCEL_1"]
    for msg in messages:
        wr_id, status = qp_a.post_send(WROpcode.SEND, msg)
        print(f"  QP_A post_send: wr_id={wr_id} ({msg.decode()})")

    # RDMA ops (one-sided)
    qp_a.post_send(WROpcode.RDMA_WRITE, b"MARKET_UPDATE")
    qp_a.post_send(WROpcode.RDMA_READ)
    print(f"  QP_A posted RDMA_WRITE + RDMA_READ")

    # Process
    qp_a.process(remote_qp=qp_b)

    # Poll completions
    print("\n  QP_A completions:")
    for cqe in qp_a.poll_cq():
        print(f"    wr_id={cqe['wr_id']} op={cqe['opcode']} bytes={cqe['bytes']}")
    print("  QP_B completions:")
    for cqe in qp_b.poll_cq():
        print(f"    wr_id={cqe['wr_id']} op={cqe['opcode']} bytes={cqe['bytes']}")

    print(f"\n  QP_A stats: {dict(qp_a.stats)}")
    print(f"  QP_B stats: {dict(qp_b.stats)}")


def solution_2():
    """One-sided RDMA simulation with shared memory."""

    class RDMAMemoryRegion:
        _next_key = 100

        def __init__(self, size, access_flags):
            RDMAMemoryRegion._next_key += 1
            self.lkey = RDMAMemoryRegion._next_key
            self.rkey = RDMAMemoryRegion._next_key + 5000
            self.size = size
            self.buffer = mmap.mmap(-1, size)
            self.access = access_flags

    class RDMAEndpoint:
        def __init__(self):
            self.regions = {}

        def register_memory(self, size, access_flags):
            mr = RDMAMemoryRegion(size, access_flags)
            self.regions[mr.lkey] = mr
            return mr

        def get_region_by_rkey(self, rkey):
            for mr in self.regions.values():
                if mr.rkey == rkey:
                    return mr
            return None

    # Setup: remote registers memory
    remote = RDMAEndpoint()
    mr = remote.register_memory(4096, "REMOTE_READ|REMOTE_WRITE")
    print(f"  Remote registered MR: lkey={mr.lkey}, rkey={mr.rkey}, size={mr.size}")

    # Remote pre-populates data
    market_data = struct.pack("!4s d d I", b"AAPL", 185.50, 185.52, 5000)
    mr.buffer[:len(market_data)] = market_data
    print(f"  Remote populated: AAPL bid=185.50 ask=185.52 vol=5000")

    # Local performs RDMA READ (remote CPU not called)
    print("\n  [RDMA READ] Local reads remote memory (remote CPU idle)")
    target_mr = remote.get_region_by_rkey(mr.rkey)
    start = time.perf_counter()
    local_copy = bytes(target_mr.buffer[:len(market_data)])
    read_time = time.perf_counter() - start
    sym, bid, ask, vol = struct.unpack("!4s d d I", local_copy)
    print(f"    Got: {sym.decode()} bid={bid} ask={ask} vol={vol}")
    print(f"    Latency: {read_time*1e6:.3f} us")

    # Local performs RDMA WRITE (remote CPU not called)
    print("\n  [RDMA WRITE] Local writes to remote memory (remote CPU idle)")
    order = struct.pack("!4s c I d", b"GOOG", b"B", 100, 140.25)
    offset = 256
    start = time.perf_counter()
    target_mr.buffer[offset:offset + len(order)] = order
    write_time = time.perf_counter() - start
    print(f"    Wrote order at offset {offset}")
    print(f"    Latency: {write_time*1e6:.3f} us")

    # Verify (remote reads its own memory)
    sym, side, qty, price = struct.unpack(
        "!4s c I d", target_mr.buffer[offset:offset + len(order)])
    print(f"    Verify: {sym.decode()} {side.decode()} {qty}@{price}")

    # Benchmark
    print("\n  [Benchmark] 100K RDMA reads:")
    iterations = 100000
    start = time.perf_counter()
    for _ in range(iterations):
        _ = bytes(target_mr.buffer[:len(market_data)])
    elapsed = time.perf_counter() - start
    print(f"    {elapsed/iterations*1e6:.3f} us/read, {iterations/elapsed:.0f} reads/sec")

    mr.buffer.close()


def solution_3():
    """Two-sided vs one-sided latency comparison."""

    DATA_SIZE = 64
    NUM_OPS = 100000
    data = b"X" * DATA_SIZE

    # Two-sided (pipe -- both sides must coordinate)
    r_fd, w_fd = os.pipe()
    start = time.perf_counter()
    for _ in range(NUM_OPS):
        os.write(w_fd, data)
        _ = os.read(r_fd, DATA_SIZE)
    two_sided = time.perf_counter() - start
    os.close(r_fd)
    os.close(w_fd)

    # One-sided (mmap -- only writer active)
    shared = mmap.mmap(-1, DATA_SIZE * 2)
    start = time.perf_counter()
    for _ in range(NUM_OPS):
        shared[:DATA_SIZE] = data
    one_sided = time.perf_counter() - start
    shared.close()

    print(f"  Data size: {DATA_SIZE} bytes, iterations: {NUM_OPS:,}")
    print(f"  Two-sided (pipe):   {two_sided:.4f}s  ({two_sided/NUM_OPS*1e6:.2f} us/op)")
    print(f"  One-sided (mmap):   {one_sided:.4f}s  ({one_sided/NUM_OPS*1e6:.2f} us/op)")
    print(f"  Speedup: {two_sided/one_sided:.1f}x")
    print()
    print("  Why one-sided is faster:")
    print("    - No coordination between sender and receiver")
    print("    - No kernel transitions (pipe requires read+write syscalls)")
    print("    - In real RDMA: remote CPU completely uninvolved")


def solution_4():
    """RDMA Connection Manager state machine."""

    class CMState(Enum):
        IDLE = auto()
        ADDR_RESOLVED = auto()
        ROUTE_RESOLVED = auto()
        CONNECTED = auto()
        DISCONNECTING = auto()
        DISCONNECTED = auto()
        ERROR = auto()

    VALID_TRANSITIONS = {
        CMState.IDLE: {CMState.ADDR_RESOLVED},
        CMState.ADDR_RESOLVED: {CMState.ROUTE_RESOLVED, CMState.ERROR},
        CMState.ROUTE_RESOLVED: {CMState.CONNECTED, CMState.ERROR},
        CMState.CONNECTED: {CMState.DISCONNECTING, CMState.ERROR},
        CMState.DISCONNECTING: {CMState.DISCONNECTED, CMState.ERROR},
    }

    class RDMAConnectionManager:
        def __init__(self, name):
            self.name = name
            self.state = CMState.IDLE
            self.log = []
            self._log_transition("init", CMState.IDLE)

        def _log_transition(self, event, new_state):
            self.log.append({
                "time": time.perf_counter(),
                "event": event,
                "state": new_state.name,
            })

        def _transition(self, target, event):
            valid = VALID_TRANSITIONS.get(self.state, set())
            # Any state can go to ERROR
            if target == CMState.ERROR or target in valid:
                old = self.state
                self.state = target
                self._log_transition(event, target)
                return True, f"{old.name} -> {target.name}"
            return False, f"Invalid: {self.state.name} -> {target.name}"

        def resolve_addr(self, addr="10.0.0.1"):
            return self._transition(CMState.ADDR_RESOLVED,
                                    f"resolve_addr({addr})")

        def resolve_route(self):
            return self._transition(CMState.ROUTE_RESOLVED, "resolve_route")

        def connect(self):
            return self._transition(CMState.CONNECTED, "connect")

        def disconnect(self):
            return self._transition(CMState.DISCONNECTING, "disconnect")

        def disconnect_complete(self):
            return self._transition(CMState.DISCONNECTED, "disconnect_complete")

        def error(self, reason="unknown"):
            return self._transition(CMState.ERROR, f"error({reason})")

    cm = RDMAConnectionManager("HFT_Conn_1")

    # Full lifecycle
    print(f"  Connection: {cm.name}")
    steps = [
        ("resolve_addr", lambda: cm.resolve_addr("192.168.1.100")),
        ("resolve_route", lambda: cm.resolve_route()),
        ("connect", lambda: cm.connect()),
        ("disconnect", lambda: cm.disconnect()),
        ("disconnect_complete", lambda: cm.disconnect_complete()),
    ]

    for name, func in steps:
        ok, msg = func()
        print(f"    {name}: {msg} [{'OK' if ok else 'FAIL'}]")

    # Test invalid transition
    print()
    cm2 = RDMAConnectionManager("Bad_Conn")
    ok, msg = cm2.connect()  # Invalid from IDLE
    print(f"  Invalid transition test: {msg} [{'OK' if ok else 'REJECTED'}]")
    ok, msg = cm2.error("timeout")
    print(f"  Error from any state: {msg} [{'OK' if ok else 'FAIL'}]")

    # Show event log
    print(f"\n  Event log ({cm.name}):")
    t0 = cm.log[0]["time"]
    for entry in cm.log:
        elapsed = (entry["time"] - t0) * 1e6
        print(f"    +{elapsed:>8.1f}us  {entry['event']:<30} -> {entry['state']}")


def solution_5():
    """Memory registration simulator with pinning tracker."""

    class MemoryRegistrar:
        def __init__(self, page_size=4096):
            self.page_size = page_size
            self.regions = OrderedDict()
            self._next_key = 1
            self.total_pinned = 0

        def register(self, size, access_flags):
            lkey = self._next_key
            rkey = self._next_key + 10000
            self._next_key += 1

            num_pages = (size + self.page_size - 1) // self.page_size
            buffer = bytearray(size)

            self.regions[lkey] = {
                "lkey": lkey, "rkey": rkey,
                "size": size, "pages": num_pages,
                "access": access_flags, "buffer": buffer,
                "pinned": True,
            }
            self.total_pinned += size
            return lkey, rkey

        def deregister(self, lkey):
            if lkey in self.regions:
                self.total_pinned -= self.regions[lkey]["size"]
                del self.regions[lkey]
                return True
            return False

        def validate(self, lkey, offset, length):
            if lkey not in self.regions:
                return False, "Invalid lkey"
            r = self.regions[lkey]
            if not r["pinned"]:
                return False, "Not pinned"
            if offset + length > r["size"]:
                return False, "Out of bounds"
            if "REMOTE_READ" not in r["access"] and "REMOTE_WRITE" not in r["access"]:
                return False, "No remote access"
            return True, "OK"

        def summary(self):
            return {
                "regions": len(self.regions),
                "pinned_bytes": self.total_pinned,
                "pinned_MB": self.total_pinned / (1024 * 1024),
            }

    reg = MemoryRegistrar()

    # Register various regions
    entries = [
        ("Order book", 256 * 1024, "LOCAL_WRITE|REMOTE_READ"),
        ("Market data", 1024 * 1024, "LOCAL_WRITE|REMOTE_READ"),
        ("Commands", 16 * 1024, "LOCAL_READ|REMOTE_WRITE"),
        ("Scratch", 4096, "LOCAL_WRITE"),
    ]

    print("  Registering memory regions:")
    keys = []
    for name, size, access in entries:
        lkey, rkey = reg.register(size, access)
        keys.append(lkey)
        pages = (size + 4095) // 4096
        print(f"    {name}: {size:>10,} bytes ({pages:>4} pages) "
              f"lkey={lkey} rkey={rkey}")

    s = reg.summary()
    print(f"\n  Total pinned: {s['pinned_bytes']:,} bytes ({s['pinned_MB']:.2f} MB)")

    # Validate accesses
    print("\n  Validating accesses:")
    checks = [
        (keys[0], 0, 1024, "Read order book"),
        (keys[1], 0, 4096, "Read market data"),
        (keys[3], 0, 100, "Remote access scratch (no remote flag)"),
        (999, 0, 100, "Invalid lkey"),
    ]
    for lkey, off, ln, desc in checks:
        ok, msg = reg.validate(lkey, off, ln)
        print(f"    [{('PASS' if ok else 'FAIL')}] {desc}: {msg}")

    # Benchmark registration cost vs size
    print("\n  Registration cost vs. region size:")
    for size in [4096, 64*1024, 1024*1024, 16*1024*1024]:
        start = time.perf_counter()
        for _ in range(200):
            lk, _ = reg.register(size, "LOCAL_WRITE")
            reg.deregister(lk)
        elapsed = (time.perf_counter() - start) / 200
        print(f"    {size:>12,} bytes: {elapsed*1e6:>8.1f} us/registration")

    print("\n  Conclusion: Register all memory at startup, never on hot path!")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 58: RDMA & INFINIBAND")
    print("=" * 60)

    print("\n--- Solution 1: Queue Pair Simulator ---")
    solution_1()

    print("\n--- Solution 2: One-Sided RDMA Simulation ---")
    solution_2()

    print("\n--- Solution 3: Two-Sided vs One-Sided Latency ---")
    solution_3()

    print("\n--- Solution 4: RDMA Connection Manager ---")
    solution_4()

    print("\n--- Solution 5: Memory Registration Simulator ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
