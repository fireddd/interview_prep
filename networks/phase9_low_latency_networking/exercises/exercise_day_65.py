"""
Exercise -- Day 65: NIC Architecture
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_65.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In a modern NIC, what is the primary purpose of a ring buffer (descriptor
    ring)?
    A) To store the MAC address table for switching
    B) To provide a shared memory structure between the NIC and the CPU for
       packet descriptors, enabling zero-copy DMA transfers
    C) To buffer packets for TCP retransmission
    D) To implement flow control at the physical layer

Q2: Receive Side Scaling (RSS) distributes incoming packets across multiple
    CPU cores. What does it typically hash on?
    A) Only the destination MAC address
    B) The IP 5-tuple (src IP, dst IP, src port, dst port, protocol)
    C) The VLAN tag only
    D) The packet payload

Q3: What is interrupt coalescing and why is it used?
    A) Combining multiple NIC interrupts into one to reduce CPU overhead,
       at the cost of increased per-packet latency
    B) Sending interrupts to multiple CPUs simultaneously for load balancing
    C) Disabling interrupts entirely to reduce kernel overhead
    D) Coalescing packet headers to reduce memory bandwidth

Q4: DMA (Direct Memory Access) on a NIC allows:
    A) The CPU to directly read packets from the wire
    B) The NIC to transfer packet data directly to/from host memory without
       CPU involvement in the data transfer
    C) The OS to bypass the kernel networking stack
    D) Packets to be stored on the NIC's local SSD

Q5: Which NIC offload feature computes TCP/UDP checksums in hardware rather
    than software?
    A) TSO (TCP Segmentation Offload)
    B) LRO (Large Receive Offload)
    C) Checksum offload (Tx/Rx)
    D) VXLAN offload

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Ring buffers (descriptor rings) are circular arrays in host memory
        shared between the NIC and driver. Each entry contains a pointer to
        a packet buffer and metadata. The NIC uses DMA to read/write
        descriptors and packet data without CPU involvement in the transfer.

Q2 = B  RSS typically hashes the IP 5-tuple to determine which receive queue
        (and thus which CPU core) should handle a given flow. This ensures
        all packets of a single flow go to the same core, preserving ordering.

Q3 = A  Interrupt coalescing batches multiple packet arrivals into a single
        interrupt, reducing the CPU cost of interrupt handling. The tradeoff
        is added latency since packets wait until the coalescing timer fires
        or the batch count is reached. HFT systems often disable coalescing.

Q4 = B  DMA allows the NIC hardware to read from and write to host memory
        directly, without the CPU copying data. The CPU only needs to
        process the descriptor ring to know when packets have arrived.

Q5 = C  Checksum offload (both Tx and Rx) moves checksum computation to
        NIC hardware. TSO segments large TCP payloads, LRO coalesces
        received segments, and VXLAN offload handles tunnel encapsulation.
"""

import time
import struct
import hashlib
import threading
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Simulate a Ring Buffer
# =============================================================================
# Implement a fixed-size ring buffer (circular queue) that models a NIC
# descriptor ring. Support produce (NIC writes) and consume (driver reads)
# operations. Track head (producer) and tail (consumer) pointers.

class RingBuffer:
    """
    A fixed-size circular buffer modeling a NIC descriptor ring.

    The NIC (producer) writes descriptors at head.
    The driver (consumer) reads descriptors from tail.
    The buffer is full when (head + 1) % size == tail.
    The buffer is empty when head == tail.
    """

    def __init__(self, size):
        """
        Args:
            size: number of descriptor slots
        """
        # TODO: Initialize the buffer, head, tail, and tracking counters
        # TODO: Track total produced, consumed, and dropped counts
        pass

    def produce(self, descriptor):
        """
        Add a descriptor to the ring buffer (NIC side).
        If the buffer is full, increment the drop counter and return False.

        Returns:
            True if successfully added, False if dropped
        """
        # TODO: Check if buffer is full
        # TODO: Add descriptor at head position
        # TODO: Advance head pointer (modular arithmetic)
        pass

    def consume(self):
        """
        Remove and return the next descriptor (driver side).
        If the buffer is empty, return None.

        Returns:
            descriptor or None
        """
        # TODO: Check if buffer is empty
        # TODO: Read descriptor at tail position
        # TODO: Advance tail pointer
        pass

    def occupancy(self):
        """Return current number of items in the buffer."""
        # TODO: Calculate using head and tail pointers
        pass

    def stats(self):
        """Return dict with produced, consumed, dropped counts."""
        # TODO: Return statistics dictionary
        pass


def exercise_1():
    """Test the ring buffer with a producer-consumer scenario."""
    # TODO: Create a RingBuffer of size 8
    # TODO: Produce 10 items (some will be dropped since buffer size is 8)
    # TODO: Consume 4 items
    # TODO: Produce 4 more items
    # TODO: Return the stats dict
    pass


# =============================================================================
# EXERCISE 2: Implement RSS Hash (Toeplitz Hash)
# =============================================================================
# RSS uses a hash function (typically Toeplitz) to map flows to queues.
# Implement a simplified RSS hash using the standard hash function on the
# 5-tuple, then map to a queue number.

def exercise_2(packets, num_queues=4):
    """
    Assign each packet to a receive queue using RSS-style hashing.

    Hash on the 5-tuple: (src_ip, dst_ip, src_port, dst_port, protocol).
    Use Python's hashlib (md5 or sha1) on the concatenated tuple bytes,
    then modulo num_queues.

    Args:
        packets: list of dicts, each with keys:
                 "src_ip", "dst_ip", "src_port", "dst_port", "protocol"
        num_queues: number of receive queues (CPU cores)

    Returns:
        dict mapping queue_id -> list of packet indices assigned to that queue
    """
    # TODO: For each packet, compute hash of 5-tuple
    # TODO: Assign to queue = hash_value % num_queues
    # TODO: Return dict mapping queue_id -> [packet indices]
    pass


# =============================================================================
# EXERCISE 3: Model Interrupt Coalescing Tradeoffs
# =============================================================================
# Simulate the tradeoff between interrupt coalescing and latency.
# With no coalescing: one interrupt per packet (high CPU, low latency).
# With coalescing: interrupt after N packets or T microseconds (lower CPU,
# higher latency).

def exercise_3(
    packet_arrival_times_us,
    coalesce_count=0,
    coalesce_timeout_us=0
):
    """
    Simulate interrupt coalescing and return per-packet delivery latencies.

    Without coalescing (count=0, timeout=0):
        Each packet triggers an immediate interrupt.
        Delivery time = arrival time (zero additional latency).

    With coalescing:
        An interrupt fires when either:
            - coalesce_count packets have accumulated since last interrupt, OR
            - coalesce_timeout_us microseconds have passed since the first
              undelivered packet arrived.
        All accumulated packets are delivered at interrupt time.
        Packet latency = interrupt_fire_time - packet_arrival_time.

    At the end, any remaining packets trigger a final interrupt.

    Args:
        packet_arrival_times_us: sorted list of packet arrival times (us)
        coalesce_count: interrupt after this many packets (0 = disabled)
        coalesce_timeout_us: interrupt after this many us (0 = disabled)

    Returns:
        dict: {
            "num_interrupts": int,
            "avg_latency_us": float,
            "max_latency_us": float,
            "per_packet_latency_us": list of float
        }
    """
    # TODO: Simulate interrupt coalescing logic
    # TODO: Track when each interrupt fires and compute per-packet latency
    pass


# =============================================================================
# EXERCISE 4: Simulate DMA Transfer
# =============================================================================
# Model a DMA transfer where the NIC writes packet data to pre-allocated
# host memory buffers. Each descriptor points to a buffer. Simulate the
# DMA engine processing descriptors and calculate throughput.

def exercise_4(
    num_packets,
    packet_size_bytes,
    pcie_bandwidth_gbps=16,
    dma_setup_ns=100
):
    """
    Simulate DMA packet transfers and calculate throughput metrics.

    For each packet:
        - DMA setup overhead: dma_setup_ns (fixed per transfer)
        - Transfer time: packet_size / pcie_bandwidth
        - Total per-packet time: setup + transfer

    PCIe bandwidth is given in Gbps (gigabits per second).

    Args:
        num_packets: number of packets to transfer
        packet_size_bytes: size of each packet in bytes
        pcie_bandwidth_gbps: PCIe bandwidth in Gbps
        dma_setup_ns: per-transfer DMA setup cost in nanoseconds

    Returns:
        dict: {
            "per_packet_transfer_ns": float,
            "per_packet_total_ns": float,
            "total_time_us": float,
            "throughput_mpps": float,  (million packets per second)
            "throughput_gbps": float,
            "dma_efficiency_pct": float  (transfer time / total time * 100)
        }
    """
    # TODO: Calculate transfer time per packet from PCIe bandwidth
    # TODO: Add DMA setup overhead
    # TODO: Calculate aggregate throughput
    # TODO: Calculate DMA efficiency (useful transfer / total time)
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class SolutionRingBuffer:
    def __init__(self, size):
        self.size = size
        self.buffer = [None] * size
        self.head = 0
        self.tail = 0
        self.produced = 0
        self.consumed = 0
        self.dropped = 0

    def produce(self, descriptor):
        next_head = (self.head + 1) % self.size
        if next_head == self.tail:
            self.dropped += 1
            return False
        self.buffer[self.head] = descriptor
        self.head = next_head
        self.produced += 1
        return True

    def consume(self):
        if self.head == self.tail:
            return None
        descriptor = self.buffer[self.tail]
        self.buffer[self.tail] = None
        self.tail = (self.tail + 1) % self.size
        self.consumed += 1
        return descriptor

    def occupancy(self):
        return (self.head - self.tail) % self.size

    def stats(self):
        return {
            "produced": self.produced,
            "consumed": self.consumed,
            "dropped": self.dropped,
            "occupancy": self.occupancy(),
        }


def solution_1():
    rb = SolutionRingBuffer(8)
    for i in range(10):
        rb.produce(f"pkt_{i}")
    for _ in range(4):
        rb.consume()
    for i in range(10, 14):
        rb.produce(f"pkt_{i}")
    return rb.stats()


def solution_2(packets, num_queues=4):
    queue_map = {q: [] for q in range(num_queues)}
    for idx, pkt in enumerate(packets):
        key = f"{pkt['src_ip']}:{pkt['dst_ip']}:{pkt['src_port']}:{pkt['dst_port']}:{pkt['protocol']}"
        h = int(hashlib.md5(key.encode()).hexdigest(), 16)
        queue_id = h % num_queues
        queue_map[queue_id].append(idx)
    return queue_map


def solution_3(packet_arrival_times_us, coalesce_count=0, coalesce_timeout_us=0):
    if not packet_arrival_times_us:
        return {"num_interrupts": 0, "avg_latency_us": 0.0,
                "max_latency_us": 0.0, "per_packet_latency_us": []}

    no_coalescing = (coalesce_count <= 0 and coalesce_timeout_us <= 0)
    if no_coalescing:
        n = len(packet_arrival_times_us)
        return {
            "num_interrupts": n,
            "avg_latency_us": 0.0,
            "max_latency_us": 0.0,
            "per_packet_latency_us": [0.0] * n,
        }

    latencies = []
    num_interrupts = 0
    pending = []

    for arrival in packet_arrival_times_us:
        pending.append(arrival)
        first_arrival = pending[0]
        fire = False

        if coalesce_count > 0 and len(pending) >= coalesce_count:
            fire = True
        if coalesce_timeout_us > 0 and (arrival - first_arrival) >= coalesce_timeout_us:
            fire = True

        if fire:
            interrupt_time = arrival
            for a in pending:
                latencies.append(interrupt_time - a)
            num_interrupts += 1
            pending = []

    if pending:
        interrupt_time = pending[-1]
        for a in pending:
            latencies.append(interrupt_time - a)
        num_interrupts += 1

    avg_lat = sum(latencies) / len(latencies) if latencies else 0.0
    max_lat = max(latencies) if latencies else 0.0

    return {
        "num_interrupts": num_interrupts,
        "avg_latency_us": avg_lat,
        "max_latency_us": max_lat,
        "per_packet_latency_us": latencies,
    }


def solution_4(num_packets, packet_size_bytes, pcie_bandwidth_gbps=16, dma_setup_ns=100):
    pcie_bandwidth_bps = pcie_bandwidth_gbps * 1e9
    packet_bits = packet_size_bytes * 8

    transfer_ns = (packet_bits / pcie_bandwidth_bps) * 1e9
    total_per_pkt_ns = transfer_ns + dma_setup_ns

    total_time_ns = num_packets * total_per_pkt_ns
    total_time_us = total_time_ns / 1000

    throughput_pps = 1e9 / total_per_pkt_ns if total_per_pkt_ns > 0 else 0
    throughput_mpps = throughput_pps / 1e6

    total_bits = num_packets * packet_bits
    total_time_s = total_time_ns / 1e9
    throughput_gbps = (total_bits / total_time_s) / 1e9 if total_time_s > 0 else 0

    efficiency = (transfer_ns / total_per_pkt_ns) * 100 if total_per_pkt_ns > 0 else 0

    return {
        "per_packet_transfer_ns": transfer_ns,
        "per_packet_total_ns": total_per_pkt_ns,
        "total_time_us": total_time_us,
        "throughput_mpps": throughput_mpps,
        "throughput_gbps": throughput_gbps,
        "dma_efficiency_pct": efficiency,
    }


# =============================================================================
# TEST RUNNER
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 65: NIC Architecture")
    print("=" * 70)

    # Test Exercise 1
    print("\n--- Exercise 1: Ring Buffer ---")
    try:
        result = exercise_1()
        expected = solution_1()
        if result is not None:
            print(f"  Stats: {result}")
            print(f"  Expected: {expected}")
        else:
            print(f"  [NOT IMPLEMENTED] Expected: {expected}")
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 2
    print("\n--- Exercise 2: RSS Hash ---")
    test_packets = [
        {"src_ip": "10.0.0.1", "dst_ip": "10.0.0.2", "src_port": 12345, "dst_port": 80, "protocol": "TCP"},
        {"src_ip": "10.0.0.3", "dst_ip": "10.0.0.4", "src_port": 54321, "dst_port": 443, "protocol": "TCP"},
        {"src_ip": "10.0.0.1", "dst_ip": "10.0.0.2", "src_port": 12345, "dst_port": 80, "protocol": "TCP"},
        {"src_ip": "10.0.0.5", "dst_ip": "10.0.0.6", "src_port": 9999, "dst_port": 8080, "protocol": "UDP"},
        {"src_ip": "10.0.0.7", "dst_ip": "10.0.0.8", "src_port": 1111, "dst_port": 2222, "protocol": "TCP"},
        {"src_ip": "10.0.0.9", "dst_ip": "10.0.0.10", "src_port": 3333, "dst_port": 4444, "protocol": "UDP"},
    ]
    try:
        result = exercise_2(test_packets, num_queues=4)
        expected = solution_2(test_packets, num_queues=4)
        if result is not None:
            print(f"  Queue assignments: {result}")
            same_flow = (result.get(expected[0][0] if 0 in expected and expected[0] else -1) is not None)
            # Verify same-flow packets go to same queue
            q0 = None
            q2 = None
            for q, indices in result.items():
                if 0 in indices:
                    q0 = q
                if 2 in indices:
                    q2 = q
            print(f"  Same flow (pkt 0 & 2) same queue? {q0 == q2} (expected True)")
        else:
            print(f"  [NOT IMPLEMENTED] Expected: {expected}")
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 3
    print("\n--- Exercise 3: Interrupt Coalescing ---")
    arrivals = [0, 5, 10, 15, 20, 25, 30, 35, 40, 45]
    try:
        # No coalescing
        r_none = exercise_3(arrivals)
        e_none = solution_3(arrivals)
        # Coalescing: 4 packets or 25 us
        r_coal = exercise_3(arrivals, coalesce_count=4, coalesce_timeout_us=25)
        e_coal = solution_3(arrivals, coalesce_count=4, coalesce_timeout_us=25)
        if r_none is not None and r_coal is not None:
            print(f"  No coalescing: {r_none['num_interrupts']} interrupts, "
                  f"avg lat {r_none['avg_latency_us']:.1f} us")
            print(f"  With coalescing: {r_coal['num_interrupts']} interrupts, "
                  f"avg lat {r_coal['avg_latency_us']:.1f} us")
        else:
            print(f"  [NOT IMPLEMENTED]")
            print(f"  No coalescing: {e_none['num_interrupts']} interrupts, "
                  f"avg lat {e_none['avg_latency_us']:.1f} us")
            print(f"  With coalescing: {e_coal['num_interrupts']} interrupts, "
                  f"avg lat {e_coal['avg_latency_us']:.1f} us")
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 4
    print("\n--- Exercise 4: DMA Transfer ---")
    try:
        result = exercise_4(1000, 64, pcie_bandwidth_gbps=16)
        expected = solution_4(1000, 64, pcie_bandwidth_gbps=16)
        if result is not None:
            for k, v in result.items():
                print(f"  {k}: {v:.2f}")
        else:
            print("  [NOT IMPLEMENTED] Expected:")
            for k, v in expected.items():
                print(f"  {k}: {v:.2f}")
    except Exception as e:
        print(f"  Error: {e}")

    print("\n" + "=" * 70)
    print("Done! Compare your results with the solutions above.")
    print("=" * 70)
