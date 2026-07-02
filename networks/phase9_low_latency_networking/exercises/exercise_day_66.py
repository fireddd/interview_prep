"""
Exercise -- Day 66: DPDK
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_66.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is a Poll-Mode Driver (PMD) in DPDK and why does it reduce latency?
    A) A kernel driver that polls /proc for packet status
    B) A userspace driver that continuously polls the NIC for packets,
       eliminating interrupt overhead and context switches
    C) A driver that polls the CPU cache for incoming data
    D) A hardware polling mechanism built into the NIC firmware

Q2: What is EAL (Environment Abstraction Layer) in DPDK?
    A) A hardware encryption layer for packet data
    B) A library for abstracting Ethernet frame formats
    C) The initialization framework that sets up hugepages, CPU affinity,
       memory channels, and provides a portable runtime environment
    D) A network protocol abstraction for L2/L3 handling

Q3: Why does DPDK use huge pages (2 MB or 1 GB) instead of standard 4 KB
    pages?
    A) Huge pages are faster to allocate from the kernel
    B) They reduce TLB misses for the large contiguous memory regions used
       by packet buffer pools, improving cache performance
    C) They allow DPDK to use swap space more efficiently
    D) They are required by PCIe DMA hardware

Q4: What is an mbuf in DPDK?
    A) A mutex buffer for thread synchronization
    B) A message buffer structure that holds packet data and metadata,
       allocated from a pre-initialized memory pool (mempool)
    C) A management buffer for logging and diagnostics
    D) A memory-mapped buffer for disk I/O

Q5: Why is CPU pinning (core affinity) critical in DPDK applications?
    A) It prevents the OS from shutting down unused cores
    B) It ensures poll loops run on dedicated cores without being preempted
       by the scheduler, and keeps data in the core's L1/L2 cache
    C) It allows DPDK to use hyperthreading for packet processing
    D) It is required by the Linux kernel for hugepage allocation

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  PMDs run entirely in userspace and busy-poll the NIC's receive
        descriptor ring. By never sleeping and never triggering interrupts,
        they eliminate the latency of interrupt handling, softirq processing,
        and the user/kernel context switch. The tradeoff is dedicating CPU
        cores to 100% polling.

Q2 = C  EAL handles all platform-specific initialization: hugepage setup,
        core enumeration and affinity, memory channel detection, PCI device
        binding, and provides threading/timer/log abstractions. It is the
        first thing initialized in any DPDK application (rte_eal_init).

Q3 = B  DPDK packet buffer pools can be hundreds of MB to several GB.
        With 4 KB pages, accessing this memory causes frequent TLB misses
        (the TLB can only cache a limited number of page translations).
        Huge pages (2 MB or 1 GB) cover the same memory with far fewer
        TLB entries, dramatically reducing TLB miss rates.

Q4 = B  An mbuf (rte_mbuf) is DPDK's packet buffer structure. It contains
        a fixed-size metadata header (source port, packet length, offload
        flags, etc.) followed by the packet data. Mbufs are allocated from
        a mempool (rte_mempool) which pre-allocates them in hugepage memory
        for zero-allocation-cost packet processing.

Q5 = B  DPDK poll loops must run continuously without interruption. If the
        OS scheduler migrates the thread to another core, L1/L2 cache
        contents are lost (cold cache), causing a latency spike. CPU
        pinning (via pthread_setaffinity or isolcpus) prevents this and
        ensures deterministic, jitter-free processing.
"""

import time
import random
import threading
import collections
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Simulate an mbuf Pool (Mempool)
# =============================================================================
# DPDK pre-allocates a pool of mbuf objects at startup to avoid runtime
# allocation. Implement a fixed-size pool that supports alloc and free
# operations with O(1) performance (using a free list / stack).

class MbufPool:
    """
    A fixed-size, pre-allocated memory pool for packet buffers (mbufs).

    Each mbuf is represented as a dict with:
        - "id": unique integer
        - "data": bytearray of buf_size
        - "pkt_len": 0 (set by user after alloc)
        - "port": -1 (set by user after alloc)
        - "in_use": bool
    """

    def __init__(self, pool_size, buf_size=2048):
        """
        Pre-allocate pool_size mbufs.

        Args:
            pool_size: number of mbufs in the pool
            buf_size: size of each mbuf data buffer in bytes
        """
        # TODO: Pre-allocate all mbufs as a list
        # TODO: Initialize a free stack (list used as stack) with all mbuf ids
        # TODO: Track allocation stats: alloc_count, free_count, alloc_fail_count
        pass

    def alloc(self):
        """
        Allocate an mbuf from the pool.
        Returns the mbuf dict, or None if pool is exhausted.
        Reset pkt_len to 0 and port to -1 on allocation.
        """
        # TODO: Pop from free stack, mark in_use, return mbuf
        pass

    def free(self, mbuf):
        """
        Return an mbuf to the pool.
        Raises ValueError if the mbuf is not currently in use.
        """
        # TODO: Validate mbuf is in use, clear data, push to free stack
        pass

    def available(self):
        """Return number of free mbufs."""
        # TODO: Return length of free stack
        pass

    def stats(self):
        """Return pool statistics."""
        # TODO: Return dict with pool_size, available, in_use,
        #       alloc_count, free_count, alloc_fail_count
        pass


def exercise_1():
    """Test the mbuf pool with alloc/free cycles."""
    # TODO: Create pool of size 8
    # TODO: Allocate 6 mbufs, store them
    # TODO: Free 3 of them
    # TODO: Allocate 5 more (2 should fail since only 5 available)
    # TODO: Return pool stats
    pass


# =============================================================================
# EXERCISE 2: Implement Busy-Poll Loop
# =============================================================================
# Simulate a DPDK-style busy-poll loop that continuously checks a "receive
# queue" for packets. Compare latency with an interrupt-driven approach
# that sleeps between checks.

def exercise_2(
    num_packets=20,
    packet_interval_us=100,
    poll_interval_us=0,
    interrupt_sleep_us=50,
    seed=42
):
    """
    Simulate busy-poll vs interrupt-driven packet receive.

    A producer thread places packets into a shared queue at approximately
    packet_interval_us intervals (with +/- 20% jitter).

    Busy-poll consumer: tight loop checking queue (poll_interval_us=0 means
    continuous). Record time from packet enqueue to dequeue.

    Interrupt-style consumer: sleeps for interrupt_sleep_us between checks.

    Run both modes and return latency comparison.

    Args:
        num_packets: total packets to process
        packet_interval_us: average interval between packets
        poll_interval_us: sleep between polls in busy-poll mode (0 = none)
        interrupt_sleep_us: sleep between polls in interrupt mode
        seed: random seed

    Returns:
        dict: {
            "busy_poll": {"avg_latency_us": float, "max_latency_us": float},
            "interrupt": {"avg_latency_us": float, "max_latency_us": float},
            "speedup_avg": float  (interrupt avg / busy_poll avg)
        }
    """
    # TODO: Implement producer function that enqueues (timestamp, pkt_id) tuples
    # TODO: Implement busy-poll consumer that checks queue without sleeping
    # TODO: Implement interrupt-style consumer that sleeps between checks
    # TODO: Measure per-packet latency for both modes
    # TODO: Return comparison stats
    pass


# =============================================================================
# EXERCISE 3: Model Huge Page Allocation
# =============================================================================
# Compare TLB performance with standard 4 KB pages vs 2 MB huge pages vs
# 1 GB huge pages. Given a memory region size and TLB capacity, calculate
# TLB miss rates for random access patterns.

def exercise_3(
    memory_region_mb=512,
    tlb_entries=1024,
    num_accesses=100_000,
    seed=42
):
    """
    Model TLB miss rates for different page sizes.

    For each page size (4 KB, 2 MB, 1 GB):
        - Calculate how many pages cover the memory region
        - Simulate random accesses: each access hits a random byte in the
          region. Determine which page it falls in.
        - Model a fully-associative TLB with LRU eviction that caches
          up to tlb_entries page numbers.
        - Count TLB hits and misses.

    Use collections.OrderedDict as a simple LRU cache.

    Args:
        memory_region_mb: size of memory region in MB
        tlb_entries: number of TLB entries available
        num_accesses: number of random memory accesses to simulate
        seed: random seed

    Returns:
        dict mapping page_size_name -> {
            "page_size_bytes": int,
            "num_pages": int,
            "tlb_miss_rate_pct": float,
            "tlb_misses": int
        }
    """
    # TODO: For each page size, simulate random accesses and track TLB misses
    # TODO: Use OrderedDict for LRU TLB simulation
    pass


# =============================================================================
# EXERCISE 4: Compare Polling vs Interrupt Latency Model
# =============================================================================
# Build an analytical model comparing polling and interrupt-based packet
# processing. Model the CPU cost, latency distribution, and power tradeoffs.

def exercise_4(
    packet_rate_pps=1_000_000,
    poll_cycle_ns=50,
    interrupt_overhead_ns=5000,
    context_switch_ns=2000,
    cpu_freq_ghz=3.0,
    duration_s=1.0
):
    """
    Analytical model of polling vs interrupt-driven processing.

    Polling model:
        - CPU runs a tight loop every poll_cycle_ns
        - When a packet is present, processing starts immediately
        - Average latency = poll_cycle_ns / 2 (expected wait)
        - CPU utilization = 100% (always polling)
        - Cycles consumed = cpu_freq_ghz * 1e9 * duration_s (all of them)

    Interrupt model:
        - Each packet triggers an interrupt
        - Latency per packet = interrupt_overhead_ns + context_switch_ns
        - CPU utilization = (packet_rate * per_packet_cpu_time) / total_cycles
          where per_packet_cpu_time = interrupt_overhead_ns + context_switch_ns
        - Useful cycles = packet_rate * per_packet_cpu_time_cycles

    Args:
        packet_rate_pps: packets per second
        poll_cycle_ns: nanoseconds per poll cycle
        interrupt_overhead_ns: interrupt handling overhead in ns
        context_switch_ns: context switch cost in ns
        cpu_freq_ghz: CPU frequency in GHz
        duration_s: analysis duration in seconds

    Returns:
        dict: {
            "polling": {
                "avg_latency_ns": float,
                "cpu_utilization_pct": float,
                "total_cpu_cycles": int,
            },
            "interrupt": {
                "avg_latency_ns": float,
                "cpu_utilization_pct": float,
                "total_cpu_cycles": int,
            },
            "latency_ratio": float,  (interrupt / polling)
            "break_even_pps": float,  (rate at which interrupt CPU = 100%)
        }
    """
    # TODO: Calculate polling metrics
    # TODO: Calculate interrupt metrics
    # TODO: Find break-even packet rate where interrupt CPU utilization hits 100%
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class SolutionMbufPool:
    def __init__(self, pool_size, buf_size=2048):
        self.pool_size = pool_size
        self.buf_size = buf_size
        self.mbufs = []
        for i in range(pool_size):
            self.mbufs.append({
                "id": i,
                "data": bytearray(buf_size),
                "pkt_len": 0,
                "port": -1,
                "in_use": False,
            })
        self.free_stack = list(range(pool_size - 1, -1, -1))
        self.alloc_count = 0
        self.free_count = 0
        self.alloc_fail_count = 0

    def alloc(self):
        if not self.free_stack:
            self.alloc_fail_count += 1
            return None
        idx = self.free_stack.pop()
        mbuf = self.mbufs[idx]
        mbuf["in_use"] = True
        mbuf["pkt_len"] = 0
        mbuf["port"] = -1
        self.alloc_count += 1
        return mbuf

    def free(self, mbuf):
        if not mbuf["in_use"]:
            raise ValueError(f"mbuf {mbuf['id']} is not in use")
        mbuf["in_use"] = False
        mbuf["data"] = bytearray(self.buf_size)
        self.free_stack.append(mbuf["id"])
        self.free_count += 1

    def available(self):
        return len(self.free_stack)

    def stats(self):
        return {
            "pool_size": self.pool_size,
            "available": self.available(),
            "in_use": self.pool_size - self.available(),
            "alloc_count": self.alloc_count,
            "free_count": self.free_count,
            "alloc_fail_count": self.alloc_fail_count,
        }


def solution_1():
    pool = SolutionMbufPool(8)
    allocated = []
    for _ in range(6):
        m = pool.alloc()
        if m:
            allocated.append(m)

    for m in allocated[:3]:
        pool.free(m)

    for _ in range(5):
        pool.alloc()

    return pool.stats()


def solution_2(
    num_packets=20, packet_interval_us=100,
    poll_interval_us=0, interrupt_sleep_us=50, seed=42
):
    rng = random.Random(seed)
    packet_times = []
    t = 0.0
    for _ in range(num_packets):
        jitter = rng.uniform(-0.2, 0.2) * packet_interval_us
        t += packet_interval_us + jitter
        packet_times.append(t)

    # Simulate busy-poll
    busy_latencies = []
    poll_time = 0.0
    pkt_idx = 0
    while pkt_idx < num_packets:
        if poll_time >= packet_times[pkt_idx]:
            busy_latencies.append(poll_time - packet_times[pkt_idx])
            pkt_idx += 1
        else:
            poll_time += poll_interval_us if poll_interval_us > 0 else 0.001

    # Simulate interrupt-style
    int_latencies = []
    check_time = 0.0
    pkt_idx = 0
    while pkt_idx < num_packets:
        if check_time >= packet_times[pkt_idx]:
            while pkt_idx < num_packets and check_time >= packet_times[pkt_idx]:
                int_latencies.append(check_time - packet_times[pkt_idx])
                pkt_idx += 1
        check_time += interrupt_sleep_us

    busy_avg = sum(busy_latencies) / len(busy_latencies) if busy_latencies else 0
    busy_max = max(busy_latencies) if busy_latencies else 0
    int_avg = sum(int_latencies) / len(int_latencies) if int_latencies else 0
    int_max = max(int_latencies) if int_latencies else 0

    return {
        "busy_poll": {"avg_latency_us": busy_avg, "max_latency_us": busy_max},
        "interrupt": {"avg_latency_us": int_avg, "max_latency_us": int_max},
        "speedup_avg": int_avg / busy_avg if busy_avg > 0 else float("inf"),
    }


def solution_3(memory_region_mb=512, tlb_entries=1024, num_accesses=100_000, seed=42):
    region_bytes = memory_region_mb * 1024 * 1024
    page_sizes = {
        "4KB": 4 * 1024,
        "2MB": 2 * 1024 * 1024,
        "1GB": 1 * 1024 * 1024 * 1024,
    }

    results = {}
    for name, page_size in page_sizes.items():
        num_pages = max(1, (region_bytes + page_size - 1) // page_size)
        rng = random.Random(seed)
        tlb = collections.OrderedDict()
        misses = 0

        for _ in range(num_accesses):
            addr = rng.randint(0, region_bytes - 1)
            page_num = addr // page_size

            if page_num in tlb:
                tlb.move_to_end(page_num)
            else:
                misses += 1
                if len(tlb) >= tlb_entries:
                    tlb.popitem(last=False)
                tlb[page_num] = True

        results[name] = {
            "page_size_bytes": page_size,
            "num_pages": num_pages,
            "tlb_miss_rate_pct": (misses / num_accesses) * 100,
            "tlb_misses": misses,
        }

    return results


def solution_4(
    packet_rate_pps=1_000_000, poll_cycle_ns=50,
    interrupt_overhead_ns=5000, context_switch_ns=2000,
    cpu_freq_ghz=3.0, duration_s=1.0
):
    total_cpu_cycles = int(cpu_freq_ghz * 1e9 * duration_s)

    # Polling model
    poll_avg_latency = poll_cycle_ns / 2.0
    poll_cpu_util = 100.0
    poll_total_cycles = total_cpu_cycles

    # Interrupt model
    int_per_pkt_ns = interrupt_overhead_ns + context_switch_ns
    int_avg_latency = float(int_per_pkt_ns)

    ns_per_cycle = 1.0 / cpu_freq_ghz
    per_pkt_cycles = int_per_pkt_ns / ns_per_cycle
    total_int_cycles = int(packet_rate_pps * duration_s * per_pkt_cycles)
    int_cpu_util = min(100.0, (total_int_cycles / total_cpu_cycles) * 100)

    # Break-even: when interrupt cycles = total cycles
    cycles_per_sec = cpu_freq_ghz * 1e9
    break_even = cycles_per_sec / per_pkt_cycles if per_pkt_cycles > 0 else float("inf")

    return {
        "polling": {
            "avg_latency_ns": poll_avg_latency,
            "cpu_utilization_pct": poll_cpu_util,
            "total_cpu_cycles": poll_total_cycles,
        },
        "interrupt": {
            "avg_latency_ns": int_avg_latency,
            "cpu_utilization_pct": int_cpu_util,
            "total_cpu_cycles": total_int_cycles,
        },
        "latency_ratio": int_avg_latency / poll_avg_latency if poll_avg_latency > 0 else float("inf"),
        "break_even_pps": break_even,
    }


# =============================================================================
# TEST RUNNER
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 66: DPDK")
    print("=" * 70)

    # Test Exercise 1
    print("\n--- Exercise 1: mbuf Pool ---")
    try:
        result = exercise_1()
        expected = solution_1()
        if result is not None:
            print(f"  Stats: {result}")
        else:
            print(f"  [NOT IMPLEMENTED] Expected: {expected}")
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 2
    print("\n--- Exercise 2: Busy-Poll vs Interrupt ---")
    try:
        result = exercise_2()
        expected = solution_2()
        if result is not None:
            bp = result["busy_poll"]
            ir = result["interrupt"]
            print(f"  Busy-poll: avg={bp['avg_latency_us']:.2f} us, "
                  f"max={bp['max_latency_us']:.2f} us")
            print(f"  Interrupt: avg={ir['avg_latency_us']:.2f} us, "
                  f"max={ir['max_latency_us']:.2f} us")
            print(f"  Speedup: {result['speedup_avg']:.1f}x")
        else:
            bp = expected["busy_poll"]
            ir = expected["interrupt"]
            print(f"  [NOT IMPLEMENTED]")
            print(f"  Busy-poll: avg={bp['avg_latency_us']:.2f} us, "
                  f"max={bp['max_latency_us']:.2f} us")
            print(f"  Interrupt: avg={ir['avg_latency_us']:.2f} us, "
                  f"max={ir['max_latency_us']:.2f} us")
            print(f"  Speedup: {expected['speedup_avg']:.1f}x")
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 3
    print("\n--- Exercise 3: Huge Page TLB Model ---")
    try:
        result = exercise_3()
        expected = solution_3()
        target = result if result is not None else expected
        if result is None:
            print("  [NOT IMPLEMENTED]")
        for name, data in target.items():
            print(f"  {name}: {data['num_pages']} pages, "
                  f"TLB miss rate={data['tlb_miss_rate_pct']:.2f}%")
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 4
    print("\n--- Exercise 4: Polling vs Interrupt Model ---")
    try:
        result = exercise_4()
        expected = solution_4()
        target = result if result is not None else expected
        if result is None:
            print("  [NOT IMPLEMENTED]")
        p = target["polling"]
        i = target["interrupt"]
        print(f"  Polling:   latency={p['avg_latency_ns']:.0f} ns, "
              f"CPU={p['cpu_utilization_pct']:.0f}%")
        print(f"  Interrupt: latency={i['avg_latency_ns']:.0f} ns, "
              f"CPU={i['cpu_utilization_pct']:.1f}%")
        print(f"  Latency ratio: {target['latency_ratio']:.0f}x")
        print(f"  Break-even rate: {target['break_even_pps']:.0f} pps")
    except Exception as e:
        print(f"  Error: {e}")

    print("\n" + "=" * 70)
    print("Done! Compare your results with the solutions above.")
    print("=" * 70)
