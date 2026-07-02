"""
Exercise -- Day 67: AF_XDP (eXpress Data Path Sockets)
=======================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_67.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: At which point in the Linux networking stack does XDP process packets?
    A) After the packet passes through the TCP/IP stack
    B) At the device driver level, before sk_buff allocation
    C) In userspace, after the socket recv() call
    D) Between the IP and transport layers

Q2: Which XDP action code tells the NIC to forward the packet up
    to the normal kernel networking stack?
    A) XDP_DROP
    B) XDP_TX
    C) XDP_PASS
    D) XDP_REDIRECT

Q3: What is UMEM in the context of AF_XDP?
    A) A kernel module for memory-mapped I/O
    B) A shared memory region between kernel and userspace for packet data
    C) A special CPU cache for network buffers
    D) A DMA controller for NIC ring buffers

Q4: Which ring pair does a userspace application use to RECEIVE packets
    via AF_XDP?
    A) TX ring and Completion ring
    B) Fill ring and RX ring
    C) RX ring and TX ring
    D) Completion ring and Fill ring

Q5: What is the key advantage of AF_XDP zero-copy mode over copy mode?
    A) It supports more XDP action types
    B) It works with all NIC drivers without modification
    C) Packets are DMA'd directly into UMEM, avoiding kernel copies
    D) It eliminates the need for the XDP BPF program entirely

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  XDP hooks into the earliest point in the receive path -- at the
        device driver level, before any sk_buff is allocated, which is
        what makes it so fast (avoids memory allocation overhead).

Q2 = C  XDP_PASS forwards the packet to the normal networking stack.
        XDP_DROP discards it, XDP_TX bounces it back out the same NIC,
        and XDP_REDIRECT sends it to another NIC or AF_XDP socket.

Q3 = B  UMEM is a contiguous region of userspace memory registered with
        the kernel. It is divided into equal-sized frames and shared
        between kernel and userspace for zero-copy packet I/O.

Q4 = B  For RX: the application posts empty frame addresses to the Fill
        ring, and the kernel delivers received packets via the RX ring.
        For TX: the application posts frames to the TX ring and reclaims
        them from the Completion ring.

Q5 = C  In zero-copy mode, the NIC DMAs packets directly into UMEM
        frames, completely bypassing kernel buffer copies. Copy mode is
        more portable but adds a memcpy between kernel and UMEM.
"""

import struct
import time
import random
from collections import deque
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: XDP Program Dispatcher
# =============================================================================

def exercise_1():
    """
    Simulate an XDP program dispatcher that processes packets at the
    driver level. The dispatcher inspects each packet and returns an
    XDP action code.

    XDP actions:
        XDP_DROP     = 1  (drop the packet)
        XDP_PASS     = 2  (pass to kernel stack)
        XDP_TX       = 3  (bounce back out same interface)
        XDP_REDIRECT = 4  (redirect to AF_XDP socket or other interface)

    Rules to implement:
        - If src IP is in the blocklist -> XDP_DROP
        - If dst port == 4789 (VXLAN) -> XDP_TX (hairpin)
        - If dst port is in the AF_XDP subscribed ports -> XDP_REDIRECT
        - Otherwise -> XDP_PASS
    """

    XDP_DROP = 1
    XDP_PASS = 2
    XDP_TX = 3
    XDP_REDIRECT = 4

    blocklist = {"10.0.0.99", "192.168.1.200", "172.16.0.50"}
    afxdp_ports = {6000, 6001, 6002, 9000}

    packets = [
        {"src_ip": "10.0.0.99",  "dst_ip": "10.0.0.1",  "dst_port": 80},
        {"src_ip": "10.0.0.1",   "dst_ip": "10.0.0.2",  "dst_port": 4789},
        {"src_ip": "10.0.0.5",   "dst_ip": "10.0.0.3",  "dst_port": 6000},
        {"src_ip": "10.0.0.10",  "dst_ip": "10.0.0.4",  "dst_port": 443},
        {"src_ip": "172.16.0.50","dst_ip": "10.0.0.5",  "dst_port": 9000},
        {"src_ip": "10.0.0.20",  "dst_ip": "10.0.0.6",  "dst_port": 9000},
    ]

    def xdp_dispatch(pkt, blocklist, afxdp_ports):
        # TODO: Implement the XDP dispatch logic according to the rules above.
        # Return the appropriate XDP action code for each packet.
        # Check rules in priority order: blocklist first, then VXLAN, then
        # AF_XDP ports, then default pass.
        pass

    action_names = {1: "XDP_DROP", 2: "XDP_PASS", 3: "XDP_TX", 4: "XDP_REDIRECT"}
    print("Exercise 1: XDP Program Dispatcher")
    for pkt in packets:
        action = xdp_dispatch(pkt, blocklist, afxdp_ports)
        name = action_names.get(action, "UNKNOWN")
        print(f"  {pkt['src_ip']:>15} -> port {pkt['dst_port']:>5}  =>  {name}")


# =============================================================================
# EXERCISE 2: UMEM Frame Allocator
# =============================================================================

def exercise_2():
    """
    Implement a UMEM frame allocator. UMEM is divided into fixed-size
    frames. The allocator manages a free list and supports alloc/free.

    UMEM parameters:
        - total_size: total bytes of UMEM region
        - frame_size: size of each frame (e.g., 4096 bytes)

    Implement the UMEMAllocator class:
        - __init__(total_size, frame_size): initialize the free list with
          frame addresses (0, frame_size, 2*frame_size, ...)
        - alloc() -> int: return a frame address from the free list, or
          raise MemoryError if none available
        - free(addr): return a frame address to the free list; raise
          ValueError if addr is not a valid frame-aligned address or if
          the frame is already free
        - stats() -> dict: return {"total": N, "free": F, "allocated": A}
    """

    class UMEMAllocator:
        def __init__(self, total_size, frame_size):
            # TODO: Initialize the allocator.
            # Calculate number of frames, build a free list of addresses.
            pass

        def alloc(self):
            # TODO: Allocate and return a frame address.
            pass

        def free(self, addr):
            # TODO: Return a frame to the free list with validation.
            pass

        def stats(self):
            # TODO: Return allocation statistics.
            pass

    print("\nExercise 2: UMEM Frame Allocator")
    allocator = UMEMAllocator(total_size=65536, frame_size=4096)
    stats = allocator.stats()
    print(f"  Initial: {stats}")

    addrs = []
    for i in range(5):
        addr = allocator.alloc()
        addrs.append(addr)
        print(f"  Allocated frame at address: {addr:#x}")

    print(f"  After alloc: {allocator.stats()}")

    for addr in addrs[:3]:
        allocator.free(addr)
        print(f"  Freed frame at address: {addr:#x}")

    print(f"  After free: {allocator.stats()}")

    try:
        allocator.free(999)
    except ValueError as e:
        print(f"  Expected error: {e}")


# =============================================================================
# EXERCISE 3: Fill and Completion Ring Model
# =============================================================================

def exercise_3():
    """
    Model the AF_XDP ring buffer mechanism for the RX path:

    RX path:
        1. Userspace posts empty frame addresses to the FILL ring
        2. Kernel consumes from FILL ring, fills frames with packet data
        3. Kernel posts filled frame descriptors to the RX ring
        4. Userspace consumes from RX ring, processes packets

    Implement the RingBuffer class (fixed-size circular buffer):
        - __init__(capacity): create ring with given capacity
        - produce(item) -> bool: add item if space available, return success
        - consume() -> item or None: remove and return item, or None if empty
        - __len__(): return number of items in the ring

    Then implement simulate_rx_path(allocator, fill_ring, rx_ring, packets):
        - For each packet, take a frame from fill_ring, "fill" it with data,
          and place the descriptor (addr, length) on the rx_ring.
        - Return list of (addr, length) consumed from rx_ring.
    """

    class RingBuffer:
        def __init__(self, capacity):
            # TODO: Implement circular buffer with fixed capacity.
            pass

        def produce(self, item):
            # TODO: Add item to ring. Return True if successful, False if full.
            pass

        def consume(self):
            # TODO: Remove and return item. Return None if empty.
            pass

        def __len__(self):
            # TODO: Return current number of items.
            pass

    def simulate_rx_path(fill_ring, rx_ring, packets):
        """
        Simulate kernel receiving packets:
        - Consume frame address from fill_ring
        - Pair it with packet length, produce (addr, len) to rx_ring
        Return list of descriptors consumed by userspace from rx_ring.
        """
        # TODO: Implement the RX path simulation.
        pass

    print("\nExercise 3: Fill and Completion Ring Model")
    fill_ring = RingBuffer(capacity=8)
    rx_ring = RingBuffer(capacity=8)

    frame_addrs = [i * 4096 for i in range(6)]
    for addr in frame_addrs:
        fill_ring.produce(addr)
    print(f"  Fill ring loaded with {len(fill_ring)} frame addresses")

    packets = [
        b"market_data_001",
        b"market_data_002",
        b"order_ack_001",
        b"market_data_003",
    ]

    received = simulate_rx_path(fill_ring, rx_ring, packets)
    if received:
        for addr, length in received:
            print(f"  Received: addr={addr:#x}, length={length}")
        print(f"  Fill ring remaining: {len(fill_ring)}")
        print(f"  RX ring remaining: {len(rx_ring)}")


# =============================================================================
# EXERCISE 4: XDP vs DPDK Decision Matrix
# =============================================================================

def exercise_4():
    """
    Build a decision matrix comparing XDP and DPDK for a given workload.

    Score each technology (0-10) across these criteria, then compute a
    weighted total to recommend one.

    Criteria and weights:
        - latency:        weight=0.30  (lower is better for HFT)
        - kernel_bypass:  weight=0.20  (full bypass vs partial)
        - portability:    weight=0.15  (works across NIC vendors)
        - cpu_overhead:   weight=0.15  (CPU cores dedicated)
        - deployment:     weight=0.10  (ease of deployment/ops)
        - flexibility:    weight=0.10  (programmability)

    Implement evaluate_technology(name, scores, weights) -> float:
        - Return the weighted score.

    Implement recommend(workload_params) -> str:
        - workload_params has: pps (packets/sec), needs_kernel (bool),
          nic_vendor (str), dedicated_cores (int)
        - Adjust base scores based on workload, return recommendation.

    Base scores (pre-adjustment):
        XDP:  latency=7, kernel_bypass=6, portability=9, cpu_overhead=8,
              deployment=9, flexibility=8
        DPDK: latency=9, kernel_bypass=10, portability=6, cpu_overhead=4,
              deployment=5, flexibility=7
    """

    weights = {
        "latency": 0.30,
        "kernel_bypass": 0.20,
        "portability": 0.15,
        "cpu_overhead": 0.15,
        "deployment": 0.10,
        "flexibility": 0.10,
    }

    xdp_base = {
        "latency": 7, "kernel_bypass": 6, "portability": 9,
        "cpu_overhead": 8, "deployment": 9, "flexibility": 8,
    }
    dpdk_base = {
        "latency": 9, "kernel_bypass": 10, "portability": 6,
        "cpu_overhead": 4, "deployment": 5, "flexibility": 7,
    }

    def evaluate_technology(name, scores, weights):
        # TODO: Compute and return the weighted score.
        pass

    def recommend(workload_params, weights, xdp_base, dpdk_base):
        """
        Adjust base scores based on workload and return recommendation string.
        Adjustments:
            - If needs_kernel is True: XDP portability +1, DPDK kernel_bypass -3
            - If pps > 50_000_000: DPDK latency +1
            - If dedicated_cores < 2: DPDK cpu_overhead -2
            - If nic_vendor not in ("Intel", "Mellanox"): DPDK portability -2
        """
        # TODO: Copy base scores, apply adjustments, evaluate both, return
        # a formatted recommendation string with scores.
        pass

    print("\nExercise 4: XDP vs DPDK Decision Matrix")

    xdp_score = evaluate_technology("XDP", xdp_base, weights)
    dpdk_score = evaluate_technology("DPDK", dpdk_base, weights)
    if xdp_score and dpdk_score:
        print(f"  Base XDP score:  {xdp_score:.2f}")
        print(f"  Base DPDK score: {dpdk_score:.2f}")

    workloads = [
        {"pps": 10_000_000, "needs_kernel": True,
         "nic_vendor": "Broadcom", "dedicated_cores": 1},
        {"pps": 80_000_000, "needs_kernel": False,
         "nic_vendor": "Mellanox", "dedicated_cores": 4},
        {"pps": 30_000_000, "needs_kernel": False,
         "nic_vendor": "Intel", "dedicated_cores": 2},
    ]

    for wl in workloads:
        result = recommend(wl, weights, xdp_base, dpdk_base)
        if result:
            print(f"  Workload {wl}: \n    {result}")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    XDP_DROP = 1
    XDP_PASS = 2
    XDP_TX = 3
    XDP_REDIRECT = 4

    blocklist = {"10.0.0.99", "192.168.1.200", "172.16.0.50"}
    afxdp_ports = {6000, 6001, 6002, 9000}

    packets = [
        {"src_ip": "10.0.0.99",  "dst_ip": "10.0.0.1",  "dst_port": 80},
        {"src_ip": "10.0.0.1",   "dst_ip": "10.0.0.2",  "dst_port": 4789},
        {"src_ip": "10.0.0.5",   "dst_ip": "10.0.0.3",  "dst_port": 6000},
        {"src_ip": "10.0.0.10",  "dst_ip": "10.0.0.4",  "dst_port": 443},
        {"src_ip": "172.16.0.50","dst_ip": "10.0.0.5",  "dst_port": 9000},
        {"src_ip": "10.0.0.20",  "dst_ip": "10.0.0.6",  "dst_port": 9000},
    ]

    def xdp_dispatch(pkt, blocklist, afxdp_ports):
        if pkt["src_ip"] in blocklist:
            return XDP_DROP
        if pkt["dst_port"] == 4789:
            return XDP_TX
        if pkt["dst_port"] in afxdp_ports:
            return XDP_REDIRECT
        return XDP_PASS

    action_names = {1: "XDP_DROP", 2: "XDP_PASS", 3: "XDP_TX", 4: "XDP_REDIRECT"}
    print("Solution 1: XDP Program Dispatcher")
    for pkt in packets:
        action = xdp_dispatch(pkt, blocklist, afxdp_ports)
        name = action_names[action]
        print(f"  {pkt['src_ip']:>15} -> port {pkt['dst_port']:>5}  =>  {name}")


def solution_2():
    class UMEMAllocator:
        def __init__(self, total_size, frame_size):
            self.frame_size = frame_size
            self.num_frames = total_size // frame_size
            self.all_addrs = {i * frame_size for i in range(self.num_frames)}
            self.free_list = deque(i * frame_size for i in range(self.num_frames))
            self.allocated = set()

        def alloc(self):
            if not self.free_list:
                raise MemoryError("No free UMEM frames available")
            addr = self.free_list.popleft()
            self.allocated.add(addr)
            return addr

        def free(self, addr):
            if addr not in self.all_addrs:
                raise ValueError(f"Address {addr:#x} is not a valid frame address")
            if addr not in self.allocated:
                raise ValueError(f"Frame at {addr:#x} is not currently allocated")
            self.allocated.remove(addr)
            self.free_list.append(addr)

        def stats(self):
            return {
                "total": self.num_frames,
                "free": len(self.free_list),
                "allocated": len(self.allocated),
            }

    print("\nSolution 2: UMEM Frame Allocator")
    allocator = UMEMAllocator(total_size=65536, frame_size=4096)
    print(f"  Initial: {allocator.stats()}")

    addrs = []
    for i in range(5):
        addr = allocator.alloc()
        addrs.append(addr)
        print(f"  Allocated frame at address: {addr:#x}")

    print(f"  After alloc: {allocator.stats()}")

    for addr in addrs[:3]:
        allocator.free(addr)
        print(f"  Freed frame at address: {addr:#x}")

    print(f"  After free: {allocator.stats()}")

    try:
        allocator.free(999)
    except ValueError as e:
        print(f"  Expected error: {e}")


def solution_3():
    class RingBuffer:
        def __init__(self, capacity):
            self.capacity = capacity
            self.buffer = [None] * capacity
            self.head = 0
            self.tail = 0
            self.count = 0

        def produce(self, item):
            if self.count >= self.capacity:
                return False
            self.buffer[self.tail] = item
            self.tail = (self.tail + 1) % self.capacity
            self.count += 1
            return True

        def consume(self):
            if self.count == 0:
                return None
            item = self.buffer[self.head]
            self.head = (self.head + 1) % self.capacity
            self.count -= 1
            return item

        def __len__(self):
            return self.count

    def simulate_rx_path(fill_ring, rx_ring, packets):
        received = []
        for pkt in packets:
            addr = fill_ring.consume()
            if addr is None:
                break
            rx_ring.produce((addr, len(pkt)))
        while len(rx_ring) > 0:
            desc = rx_ring.consume()
            if desc is None:
                break
            received.append(desc)
        return received

    print("\nSolution 3: Fill and Completion Ring Model")
    fill_ring = RingBuffer(capacity=8)
    rx_ring = RingBuffer(capacity=8)

    frame_addrs = [i * 4096 for i in range(6)]
    for addr in frame_addrs:
        fill_ring.produce(addr)
    print(f"  Fill ring loaded with {len(fill_ring)} frame addresses")

    packets = [
        b"market_data_001",
        b"market_data_002",
        b"order_ack_001",
        b"market_data_003",
    ]

    received = simulate_rx_path(fill_ring, rx_ring, packets)
    for addr, length in received:
        print(f"  Received: addr={addr:#x}, length={length}")
    print(f"  Fill ring remaining: {len(fill_ring)}")
    print(f"  RX ring remaining: {len(rx_ring)}")


def solution_4():
    weights = {
        "latency": 0.30, "kernel_bypass": 0.20, "portability": 0.15,
        "cpu_overhead": 0.15, "deployment": 0.10, "flexibility": 0.10,
    }
    xdp_base = {
        "latency": 7, "kernel_bypass": 6, "portability": 9,
        "cpu_overhead": 8, "deployment": 9, "flexibility": 8,
    }
    dpdk_base = {
        "latency": 9, "kernel_bypass": 10, "portability": 6,
        "cpu_overhead": 4, "deployment": 5, "flexibility": 7,
    }

    def evaluate_technology(name, scores, weights):
        return sum(scores[k] * weights[k] for k in weights)

    def recommend(workload_params, weights, xdp_base, dpdk_base):
        xdp = dict(xdp_base)
        dpdk = dict(dpdk_base)
        if workload_params["needs_kernel"]:
            xdp["portability"] = min(10, xdp["portability"] + 1)
            dpdk["kernel_bypass"] = max(0, dpdk["kernel_bypass"] - 3)
        if workload_params["pps"] > 50_000_000:
            dpdk["latency"] = min(10, dpdk["latency"] + 1)
        if workload_params["dedicated_cores"] < 2:
            dpdk["cpu_overhead"] = max(0, dpdk["cpu_overhead"] - 2)
        if workload_params["nic_vendor"] not in ("Intel", "Mellanox"):
            dpdk["portability"] = max(0, dpdk["portability"] - 2)
        xdp_score = evaluate_technology("XDP", xdp, weights)
        dpdk_score = evaluate_technology("DPDK", dpdk, weights)
        winner = "XDP" if xdp_score >= dpdk_score else "DPDK"
        return (f"XDP={xdp_score:.2f} vs DPDK={dpdk_score:.2f} -> "
                f"Recommend {winner}")

    print("\nSolution 4: XDP vs DPDK Decision Matrix")
    print(f"  Base XDP:  {evaluate_technology('XDP', xdp_base, weights):.2f}")
    print(f"  Base DPDK: {evaluate_technology('DPDK', dpdk_base, weights):.2f}")

    workloads = [
        {"pps": 10_000_000, "needs_kernel": True,
         "nic_vendor": "Broadcom", "dedicated_cores": 1},
        {"pps": 80_000_000, "needs_kernel": False,
         "nic_vendor": "Mellanox", "dedicated_cores": 4},
        {"pps": 30_000_000, "needs_kernel": False,
         "nic_vendor": "Intel", "dedicated_cores": 2},
    ]
    for wl in workloads:
        result = recommend(wl, weights, xdp_base, dpdk_base)
        print(f"  Workload {wl}:\n    {result}")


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
