"""
Exercise -- Day 68: RDMA (Remote Direct Memory Access)
========================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_68.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Which RDMA verb initiates a one-sided read from remote memory
    without involving the remote CPU?
    A) ibv_post_send with IBV_WR_SEND
    B) ibv_post_recv
    C) ibv_post_send with IBV_WR_RDMA_READ
    D) ibv_poll_cq

Q2: What is a Queue Pair (QP) in RDMA?
    A) A pair of TCP sockets used for redundancy
    B) A send queue and receive queue that together form the endpoint
       for RDMA communication
    C) Two completion queues for inbound and outbound traffic
    D) A pair of memory regions registered for DMA

Q3: What is the primary difference between InfiniBand and RoCEv2?
    A) InfiniBand supports RDMA but RoCE does not
    B) RoCEv2 runs RDMA over UDP/IP on standard Ethernet, while
       InfiniBand uses its own L1-L3 stack
    C) InfiniBand has higher latency than RoCE
    D) RoCEv2 requires special InfiniBand switches

Q4: What must be done to a memory region before it can be accessed
    via RDMA operations?
    A) It must be allocated with mmap() using MAP_HUGETLB
    B) It must be pinned and registered with the RDMA device, obtaining
       an lkey/rkey
    C) It must be placed in a NUMA-local memory zone
    D) It must be encrypted with a transport-layer key

Q5: In a one-sided RDMA write, which statement is TRUE?
    A) The remote side must post a matching receive buffer
    B) The remote CPU is interrupted to copy data into the buffer
    C) The remote NIC (RNIC) places data directly into memory using
       the rkey and virtual address, with no remote CPU involvement
    D) Both sides must synchronize via a completion queue event

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  ibv_post_send with IBV_WR_RDMA_READ performs a one-sided read.
        The remote NIC responds with the data without involving the
        remote CPU at all -- this is the core RDMA advantage.

Q2 = B  A Queue Pair consists of a Send Queue (SQ) and a Receive Queue
        (RQ). Work requests are posted to these queues, and completions
        are reaped from an associated Completion Queue (CQ).

Q3 = B  RoCEv2 encapsulates RDMA (IB transport) over UDP/IP, allowing
        it to run on commodity Ethernet infrastructure. InfiniBand uses
        its own link, network, and transport layers with dedicated switches.

Q4 = B  Memory registration pins physical pages and gives the RNIC a
        mapping. The registration returns an lkey (for local access) and
        rkey (for remote access). Without registration, the RNIC cannot
        translate virtual addresses for DMA.

Q5 = C  One-sided RDMA write is truly zero-copy and CPU-bypass on the
        remote side. The initiator's RNIC sends data along with the rkey
        and remote virtual address; the remote RNIC validates the rkey
        and DMAs data directly into the target memory region.
"""

import time
import random
import struct
from enum import Enum, auto
from collections import deque
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: RDMA Queue Pair Simulator
# =============================================================================

def exercise_1():
    """
    Simulate an RDMA Queue Pair with Send Queue (SQ), Receive Queue (RQ),
    and Completion Queue (CQ).

    Implement the following classes:

    WorkRequest: dataclass-like with fields:
        wr_id (int), opcode (str), local_addr (int), length (int),
        remote_addr (int or None), rkey (int or None)

    CompletionEntry: dataclass-like with fields:
        wr_id (int), status (str: "SUCCESS" or "ERROR"), opcode (str),
        bytes_transferred (int)

    QueuePair:
        - __init__(sq_depth, rq_depth, cq_depth)
        - post_send(wr: WorkRequest) -> bool
        - post_recv(wr: WorkRequest) -> bool
        - poll_cq() -> CompletionEntry or None
        - process() -> simulate moving WRs to completions:
            * Drain SQ: for each WR, create a CompletionEntry with SUCCESS
            * For SEND opcodes, also consume one entry from RQ (remote side
              would need a matching recv). If RQ is empty for a SEND, mark
              completion as ERROR.
    """

    class WorkRequest:
        def __init__(self, wr_id, opcode, local_addr, length,
                     remote_addr=None, rkey=None):
            self.wr_id = wr_id
            self.opcode = opcode
            self.local_addr = local_addr
            self.length = length
            self.remote_addr = remote_addr
            self.rkey = rkey

    class CompletionEntry:
        def __init__(self, wr_id, status, opcode, bytes_transferred):
            self.wr_id = wr_id
            self.status = status
            self.opcode = opcode
            self.bytes_transferred = bytes_transferred

    class QueuePair:
        def __init__(self, sq_depth, rq_depth, cq_depth):
            # TODO: Initialize SQ, RQ, and CQ as bounded queues.
            pass

        def post_send(self, wr):
            # TODO: Add WR to send queue. Return False if full.
            pass

        def post_recv(self, wr):
            # TODO: Add WR to receive queue. Return False if full.
            pass

        def poll_cq(self):
            # TODO: Return next CompletionEntry from CQ, or None.
            pass

        def process(self):
            # TODO: Process all WRs in SQ, generate completions.
            # SEND requires a matching RQ entry. RDMA_READ and RDMA_WRITE
            # do not. Create CompletionEntry for each processed WR.
            pass

    print("Exercise 1: RDMA Queue Pair Simulator")

    qp = QueuePair(sq_depth=16, rq_depth=16, cq_depth=32)

    qp.post_recv(WorkRequest(100, "RECV", 0x2000, 1024))
    qp.post_recv(WorkRequest(101, "RECV", 0x3000, 1024))

    qp.post_send(WorkRequest(1, "SEND", 0x1000, 512))
    qp.post_send(WorkRequest(2, "RDMA_WRITE", 0x1000, 256,
                              remote_addr=0x8000, rkey=42))
    qp.post_send(WorkRequest(3, "RDMA_READ", 0x1000, 128,
                              remote_addr=0x9000, rkey=42))
    qp.post_send(WorkRequest(4, "SEND", 0x1000, 64))
    qp.post_send(WorkRequest(5, "SEND", 0x1000, 64))

    qp.process()

    while True:
        cqe = qp.poll_cq()
        if cqe is None:
            break
        print(f"  CQE: wr_id={cqe.wr_id}, op={cqe.opcode}, "
              f"status={cqe.status}, bytes={cqe.bytes_transferred}")


# =============================================================================
# EXERCISE 2: Memory Registration Model
# =============================================================================

def exercise_2():
    """
    Simulate RDMA memory registration. Before any RDMA operation, memory
    must be registered (pinned) with the RDMA device.

    Implement MemoryRegion and ProtectionDomain:

    ProtectionDomain:
        - __init__(): create PD with an internal key counter
        - reg_mr(addr, length, access_flags) -> MemoryRegion:
            Register a memory region. access_flags is a set that can
            contain: "LOCAL_WRITE", "REMOTE_WRITE", "REMOTE_READ".
            Returns a MemoryRegion with unique lkey and rkey.
        - dereg_mr(mr): Deregister a memory region by its lkey.
        - lookup_by_rkey(rkey) -> MemoryRegion or None

    MemoryRegion:
        - addr, length, lkey, rkey, access_flags, registered (bool)

    Validation for access:
        - validate_access(mr, offset, length, access_type) -> bool
            Check: mr is registered, offset+length within bounds,
            access_type in mr.access_flags.
    """

    class MemoryRegion:
        def __init__(self, addr, length, lkey, rkey, access_flags):
            self.addr = addr
            self.length = length
            self.lkey = lkey
            self.rkey = rkey
            self.access_flags = access_flags
            self.registered = True

    class ProtectionDomain:
        def __init__(self):
            # TODO: Initialize key counter and MR tracking structures.
            pass

        def reg_mr(self, addr, length, access_flags):
            # TODO: Create and register a MemoryRegion.
            pass

        def dereg_mr(self, mr):
            # TODO: Deregister a memory region.
            pass

        def lookup_by_rkey(self, rkey):
            # TODO: Find a registered MR by its rkey.
            pass

    def validate_access(mr, offset, length, access_type):
        # TODO: Validate that the access is permitted and in bounds.
        pass

    print("\nExercise 2: Memory Registration Model")

    pd = ProtectionDomain()
    mr1 = pd.reg_mr(0x10000, 4096, {"LOCAL_WRITE", "REMOTE_READ"})
    mr2 = pd.reg_mr(0x20000, 8192, {"LOCAL_WRITE", "REMOTE_WRITE", "REMOTE_READ"})

    if mr1 and mr2:
        print(f"  MR1: addr={mr1.addr:#x}, len={mr1.length}, "
              f"lkey={mr1.lkey}, rkey={mr1.rkey}")
        print(f"  MR2: addr={mr2.addr:#x}, len={mr2.length}, "
              f"lkey={mr2.lkey}, rkey={mr2.rkey}")

        tests = [
            (mr1, 0, 100, "REMOTE_READ", True),
            (mr1, 0, 100, "REMOTE_WRITE", False),
            (mr2, 0, 100, "REMOTE_WRITE", True),
            (mr1, 4000, 200, "REMOTE_READ", False),
            (mr2, 8000, 192, "REMOTE_READ", True),
        ]

        for mr, offset, length, access, expected in tests:
            result = validate_access(mr, offset, length, access)
            status = "PASS" if result == expected else "FAIL"
            print(f"  [{status}] MR(lkey={mr.lkey}) offset={offset} "
                  f"len={length} access={access} -> {result}")


# =============================================================================
# EXERCISE 3: One-Sided RDMA Read/Write Simulator
# =============================================================================

def exercise_3():
    """
    Simulate one-sided RDMA operations between two nodes, each with
    their own memory space.

    Implement RDMANode:
        - __init__(name, memory_size): create node with zeroed memory
        - register_region(offset, length, access_flags) -> (lkey, rkey, addr)
        - write_local(offset, data: bytes): write data to local memory
        - read_local(offset, length) -> bytes: read from local memory

    Implement rdma_write(src_node, src_offset, dst_node, rkey, dst_offset, length):
        - Copy data from src_node's memory to dst_node's memory
        - Validate rkey and "REMOTE_WRITE" permission
        - Return True on success

    Implement rdma_read(dst_node, dst_offset, src_node, rkey, src_offset, length):
        - Copy data from src_node's memory into dst_node's memory
        - Validate rkey and "REMOTE_READ" permission
        - Return True on success
    """

    class RDMANode:
        def __init__(self, name, memory_size):
            # TODO: Initialize memory and registration structures.
            pass

        def register_region(self, offset, length, access_flags):
            # TODO: Register a region and return (lkey, rkey, addr).
            pass

        def write_local(self, offset, data):
            # TODO: Write bytes to local memory.
            pass

        def read_local(self, offset, length):
            # TODO: Read bytes from local memory.
            pass

    def rdma_write(src_node, src_offset, dst_node, rkey, dst_offset, length):
        # TODO: Perform one-sided RDMA write.
        pass

    def rdma_read(dst_node, dst_offset, src_node, rkey, src_offset, length):
        # TODO: Perform one-sided RDMA read.
        pass

    print("\nExercise 3: One-Sided RDMA Read/Write Simulator")

    node_a = RDMANode("NodeA", 4096)
    node_b = RDMANode("NodeB", 4096)

    lk_a, rk_a, addr_a = (None, None, None)
    reg_a = node_a.register_region(0, 2048, {"LOCAL_WRITE", "REMOTE_READ"})
    if reg_a:
        lk_a, rk_a, addr_a = reg_a

    lk_b, rk_b, addr_b = (None, None, None)
    reg_b = node_b.register_region(0, 2048,
                {"LOCAL_WRITE", "REMOTE_WRITE", "REMOTE_READ"})
    if reg_b:
        lk_b, rk_b, addr_b = reg_b

    node_a.write_local(0, b"HFT_ORDER:BUY_AAPL_100@150.25")
    print(f"  NodeA local: {node_a.read_local(0, 30)}")

    if rk_b is not None:
        success = rdma_write(node_a, 0, node_b, rk_b, 0, 30)
        print(f"  RDMA WRITE A->B: {'OK' if success else 'FAIL'}")
        print(f"  NodeB after write: {node_b.read_local(0, 30)}")

    node_b.write_local(100, b"ACK:FILLED_100@150.25")
    if rk_b is not None:
        success = rdma_read(node_a, 100, node_b, rk_b, 100, 21)
        print(f"  RDMA READ B->A: {'OK' if success else 'FAIL'}")
        print(f"  NodeA after read: {node_a.read_local(100, 21)}")

    if rk_a is not None:
        success = rdma_write(node_b, 0, node_a, rk_a, 0, 10)
        print(f"  RDMA WRITE B->A (no REMOTE_WRITE): "
              f"{'OK' if success else 'DENIED (expected)'}")


# =============================================================================
# EXERCISE 4: RDMA vs TCP Latency Comparison
# =============================================================================

def exercise_4():
    """
    Model and compare latency for RDMA vs TCP for a request-response
    pattern typical in HFT (e.g., order submission + ack).

    Implement latency models:

    tcp_roundtrip_us(payload_bytes, distance_km):
        Components (microseconds):
        - syscall overhead: 1.5 (send) + 1.5 (recv) = 3.0
        - kernel stack processing: 3.0 (each direction) = 6.0
        - serialization: payload_bytes / 1_250_000 (10 Gbps in bytes/us)
        - propagation: distance_km * 5.0 (us per km, fiber)
        - context switches: 2.0 (send + recv)
        Total = sum of all, multiplied by 2 for round-trip on variable
        components (serialization + propagation), fixed overhead counted once.

    rdma_roundtrip_us(payload_bytes, distance_km, one_sided=True):
        Components (microseconds):
        - verb posting: 0.2
        - RNIC processing: 0.3
        - serialization: payload_bytes / 1_250_000
        - propagation: distance_km * 5.0
        - If one_sided: no remote CPU overhead
        - If two_sided: add 0.5 for remote CQ poll
        - completion poll: 0.1
        Total = verb_posting + rnic + completion + (serialization + propagation) * 2
                + (0.5 if not one_sided else 0)

    Compare for various payloads and distances, print a table.
    """

    def tcp_roundtrip_us(payload_bytes, distance_km):
        # TODO: Calculate TCP round-trip latency in microseconds.
        pass

    def rdma_roundtrip_us(payload_bytes, distance_km, one_sided=True):
        # TODO: Calculate RDMA round-trip latency in microseconds.
        pass

    print("\nExercise 4: RDMA vs TCP Latency Comparison")
    print(f"  {'Payload':>10} {'Dist(km)':>10} {'TCP(us)':>10} "
          f"{'RDMA-1s(us)':>12} {'RDMA-2s(us)':>12} {'Speedup':>10}")
    print("  " + "-" * 70)

    payloads = [64, 256, 1024, 4096]
    distances = [0.001, 0.01, 1.0, 10.0]

    for payload in payloads:
        for dist in distances:
            tcp = tcp_roundtrip_us(payload, dist)
            rdma_1s = rdma_roundtrip_us(payload, dist, one_sided=True)
            rdma_2s = rdma_roundtrip_us(payload, dist, one_sided=False)
            if tcp and rdma_1s and rdma_2s:
                speedup = tcp / rdma_1s
                print(f"  {payload:>10} {dist:>10.3f} {tcp:>10.2f} "
                      f"{rdma_1s:>12.2f} {rdma_2s:>12.2f} "
                      f"{speedup:>9.1f}x")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    class WorkRequest:
        def __init__(self, wr_id, opcode, local_addr, length,
                     remote_addr=None, rkey=None):
            self.wr_id = wr_id
            self.opcode = opcode
            self.local_addr = local_addr
            self.length = length
            self.remote_addr = remote_addr
            self.rkey = rkey

    class CompletionEntry:
        def __init__(self, wr_id, status, opcode, bytes_transferred):
            self.wr_id = wr_id
            self.status = status
            self.opcode = opcode
            self.bytes_transferred = bytes_transferred

    class QueuePair:
        def __init__(self, sq_depth, rq_depth, cq_depth):
            self.sq = deque()
            self.sq_depth = sq_depth
            self.rq = deque()
            self.rq_depth = rq_depth
            self.cq = deque()
            self.cq_depth = cq_depth

        def post_send(self, wr):
            if len(self.sq) >= self.sq_depth:
                return False
            self.sq.append(wr)
            return True

        def post_recv(self, wr):
            if len(self.rq) >= self.rq_depth:
                return False
            self.rq.append(wr)
            return True

        def poll_cq(self):
            if not self.cq:
                return None
            return self.cq.popleft()

        def process(self):
            while self.sq:
                wr = self.sq.popleft()
                if wr.opcode == "SEND":
                    if self.rq:
                        self.rq.popleft()
                        status = "SUCCESS"
                    else:
                        status = "ERROR"
                else:
                    status = "SUCCESS"
                cqe = CompletionEntry(
                    wr.wr_id, status, wr.opcode,
                    wr.length if status == "SUCCESS" else 0
                )
                if len(self.cq) < self.cq_depth:
                    self.cq.append(cqe)

    print("Solution 1: RDMA Queue Pair Simulator")
    qp = QueuePair(sq_depth=16, rq_depth=16, cq_depth=32)

    qp.post_recv(WorkRequest(100, "RECV", 0x2000, 1024))
    qp.post_recv(WorkRequest(101, "RECV", 0x3000, 1024))

    qp.post_send(WorkRequest(1, "SEND", 0x1000, 512))
    qp.post_send(WorkRequest(2, "RDMA_WRITE", 0x1000, 256,
                              remote_addr=0x8000, rkey=42))
    qp.post_send(WorkRequest(3, "RDMA_READ", 0x1000, 128,
                              remote_addr=0x9000, rkey=42))
    qp.post_send(WorkRequest(4, "SEND", 0x1000, 64))
    qp.post_send(WorkRequest(5, "SEND", 0x1000, 64))

    qp.process()

    while True:
        cqe = qp.poll_cq()
        if cqe is None:
            break
        print(f"  CQE: wr_id={cqe.wr_id}, op={cqe.opcode}, "
              f"status={cqe.status}, bytes={cqe.bytes_transferred}")


def solution_2():
    class MemoryRegion:
        def __init__(self, addr, length, lkey, rkey, access_flags):
            self.addr = addr
            self.length = length
            self.lkey = lkey
            self.rkey = rkey
            self.access_flags = access_flags
            self.registered = True

    class ProtectionDomain:
        def __init__(self):
            self._next_key = 1
            self._regions = {}

        def reg_mr(self, addr, length, access_flags):
            lkey = self._next_key
            rkey = self._next_key + 1
            self._next_key += 2
            mr = MemoryRegion(addr, length, lkey, rkey, access_flags)
            self._regions[lkey] = mr
            return mr

        def dereg_mr(self, mr):
            mr.registered = False
            self._regions.pop(mr.lkey, None)

        def lookup_by_rkey(self, rkey):
            for mr in self._regions.values():
                if mr.rkey == rkey and mr.registered:
                    return mr
            return None

    def validate_access(mr, offset, length, access_type):
        if not mr.registered:
            return False
        if offset + length > mr.length:
            return False
        if access_type not in mr.access_flags:
            return False
        return True

    print("\nSolution 2: Memory Registration Model")
    pd = ProtectionDomain()
    mr1 = pd.reg_mr(0x10000, 4096, {"LOCAL_WRITE", "REMOTE_READ"})
    mr2 = pd.reg_mr(0x20000, 8192,
                     {"LOCAL_WRITE", "REMOTE_WRITE", "REMOTE_READ"})

    print(f"  MR1: addr={mr1.addr:#x}, len={mr1.length}, "
          f"lkey={mr1.lkey}, rkey={mr1.rkey}")
    print(f"  MR2: addr={mr2.addr:#x}, len={mr2.length}, "
          f"lkey={mr2.lkey}, rkey={mr2.rkey}")

    tests = [
        (mr1, 0, 100, "REMOTE_READ", True),
        (mr1, 0, 100, "REMOTE_WRITE", False),
        (mr2, 0, 100, "REMOTE_WRITE", True),
        (mr1, 4000, 200, "REMOTE_READ", False),
        (mr2, 8000, 192, "REMOTE_READ", True),
    ]
    for mr, offset, length, access, expected in tests:
        result = validate_access(mr, offset, length, access)
        status = "PASS" if result == expected else "FAIL"
        print(f"  [{status}] MR(lkey={mr.lkey}) offset={offset} "
              f"len={length} access={access} -> {result}")


def solution_3():
    class RDMANode:
        def __init__(self, name, memory_size):
            self.name = name
            self.memory = bytearray(memory_size)
            self.regions = {}
            self._next_key = 1

        def register_region(self, offset, length, access_flags):
            lkey = self._next_key
            rkey = self._next_key + 1
            self._next_key += 2
            self.regions[rkey] = {
                "offset": offset, "length": length,
                "access_flags": access_flags, "lkey": lkey, "rkey": rkey,
            }
            return (lkey, rkey, offset)

        def write_local(self, offset, data):
            self.memory[offset:offset + len(data)] = data

        def read_local(self, offset, length):
            return bytes(self.memory[offset:offset + length])

    def rdma_write(src_node, src_offset, dst_node, rkey, dst_offset, length):
        reg = dst_node.regions.get(rkey)
        if reg is None:
            return False
        if "REMOTE_WRITE" not in reg["access_flags"]:
            return False
        if dst_offset + length > reg["offset"] + reg["length"]:
            return False
        data = src_node.read_local(src_offset, length)
        dst_node.write_local(dst_offset, data)
        return True

    def rdma_read(dst_node, dst_offset, src_node, rkey, src_offset, length):
        reg = src_node.regions.get(rkey)
        if reg is None:
            return False
        if "REMOTE_READ" not in reg["access_flags"]:
            return False
        if src_offset + length > reg["offset"] + reg["length"]:
            return False
        data = src_node.read_local(src_offset, length)
        dst_node.write_local(dst_offset, data)
        return True

    print("\nSolution 3: One-Sided RDMA Read/Write Simulator")
    node_a = RDMANode("NodeA", 4096)
    node_b = RDMANode("NodeB", 4096)

    lk_a, rk_a, addr_a = node_a.register_region(
        0, 2048, {"LOCAL_WRITE", "REMOTE_READ"})
    lk_b, rk_b, addr_b = node_b.register_region(
        0, 2048, {"LOCAL_WRITE", "REMOTE_WRITE", "REMOTE_READ"})

    node_a.write_local(0, b"HFT_ORDER:BUY_AAPL_100@150.25")
    print(f"  NodeA local: {node_a.read_local(0, 30)}")

    success = rdma_write(node_a, 0, node_b, rk_b, 0, 30)
    print(f"  RDMA WRITE A->B: {'OK' if success else 'FAIL'}")
    print(f"  NodeB after write: {node_b.read_local(0, 30)}")

    node_b.write_local(100, b"ACK:FILLED_100@150.25")
    success = rdma_read(node_a, 100, node_b, rk_b, 100, 21)
    print(f"  RDMA READ B->A: {'OK' if success else 'FAIL'}")
    print(f"  NodeA after read: {node_a.read_local(100, 21)}")

    success = rdma_write(node_b, 0, node_a, rk_a, 0, 10)
    print(f"  RDMA WRITE B->A (no REMOTE_WRITE): "
          f"{'OK' if success else 'DENIED (expected)'}")


def solution_4():
    def tcp_roundtrip_us(payload_bytes, distance_km):
        syscall_overhead = 3.0
        kernel_stack = 6.0
        context_switches = 2.0
        serialization = payload_bytes / 1_250_000
        propagation = distance_km * 5.0
        fixed = syscall_overhead + kernel_stack + context_switches
        variable = (serialization + propagation) * 2
        return fixed + variable

    def rdma_roundtrip_us(payload_bytes, distance_km, one_sided=True):
        verb_posting = 0.2
        rnic_processing = 0.3
        completion_poll = 0.1
        serialization = payload_bytes / 1_250_000
        propagation = distance_km * 5.0
        fixed = verb_posting + rnic_processing + completion_poll
        if not one_sided:
            fixed += 0.5
        variable = (serialization + propagation) * 2
        return fixed + variable

    print("\nSolution 4: RDMA vs TCP Latency Comparison")
    print(f"  {'Payload':>10} {'Dist(km)':>10} {'TCP(us)':>10} "
          f"{'RDMA-1s(us)':>12} {'RDMA-2s(us)':>12} {'Speedup':>10}")
    print("  " + "-" * 70)

    payloads = [64, 256, 1024, 4096]
    distances = [0.001, 0.01, 1.0, 10.0]

    for payload in payloads:
        for dist in distances:
            tcp = tcp_roundtrip_us(payload, dist)
            rdma_1s = rdma_roundtrip_us(payload, dist, one_sided=True)
            rdma_2s = rdma_roundtrip_us(payload, dist, one_sided=False)
            speedup = tcp / rdma_1s
            print(f"  {payload:>10} {dist:>10.3f} {tcp:>10.2f} "
                  f"{rdma_1s:>12.2f} {rdma_2s:>12.2f} "
                  f"{speedup:>9.1f}x")


if __name__ == "__main__":
    exercise_1()
    exercise_2()
    exercise_3()
    exercise_4()
    print("\n" + "=" * 60)
    print("SOLUTIONS")
    print("=" * 60)
    solution_1()
    solution_2()
    solution_3()
    solution_4()
