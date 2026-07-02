"""
Exercise -- Day 64: Latency Anatomy
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_64.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: A fiber optic cable connects two data centers 100 km apart. Light
    travels at roughly 2/3 the speed of light in fiber. What is the
    approximate one-way propagation delay?
    A) 50 microseconds
    B) 167 microseconds
    C) 333 microseconds
    D) 500 microseconds

Q2: For a 64-byte Ethernet frame on a 10 Gbps link, what is the
    serialization delay?
    A) 5.12 nanoseconds
    B) 51.2 nanoseconds
    C) 512 nanoseconds
    D) 5.12 microseconds

Q3: What is the key difference between store-and-forward and cut-through
    switching in terms of latency?
    A) Store-and-forward has lower latency because it pipelines processing
    B) Cut-through begins forwarding after reading the destination MAC,
       before the full frame arrives
    C) Cut-through waits for the FCS check before forwarding
    D) Store-and-forward uses DMA while cut-through does not

Q4: In a typical Linux kernel networking stack, which of the following
    contributes the MOST latency for a single packet receive path?
    A) Checksum verification in hardware
    B) Context switches and interrupt handling overhead
    C) ARP table lookup
    D) IP TTL decrement

Q5: In HFT, the "tick-to-trade" latency measures:
    A) Time from power-on to first trade
    B) Time from market data receipt to order submission
    C) Time for a TCP handshake to the exchange
    D) Time for the NIC to DMA a packet to memory

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = D  Propagation delay = distance / speed. Speed in fiber ~ 2e8 m/s.
        100,000 m / 2e8 m/s = 500 microseconds. (500 us one-way)

Q2 = B  Serialization delay = frame_size / link_rate.
        64 bytes = 512 bits. 512 bits / 10e9 bps = 51.2 ns.

Q3 = B  Cut-through switches start forwarding as soon as the destination
        MAC address (first 6 bytes after preamble) is read, without waiting
        for the entire frame. This eliminates store-and-forward delay but
        cannot detect corrupted frames before forwarding.

Q4 = B  Context switches between hardware interrupt, softirq processing,
        and userspace, plus the overhead of the full kernel networking stack
        traversal, dominate single-packet latency (often several microseconds).

Q5 = B  Tick-to-trade is the end-to-end latency from receiving a market
        data update (tick) to having the resulting order on the wire.
        This is the critical metric in HFT systems.
"""

import time
import struct
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Calculate Propagation Delay
# =============================================================================
# Given a distance and medium (fiber or copper), calculate the one-way
# propagation delay. Speed of light in vacuum: 299,792,458 m/s.
# Fiber refractive index: ~1.5 (speed = c / 1.5 ~ 2e8 m/s).
# Copper propagation: ~2/3 c for Cat6.

SPEED_OF_LIGHT = 299_792_458  # m/s

def exercise_1(distance_m, medium="fiber"):
    """
    Calculate one-way propagation delay in seconds.

    Args:
        distance_m: distance in meters
        medium: "fiber" (refractive index 1.5) or "copper" (2/3 c)

    Returns:
        delay in seconds (float)
    """
    # TODO: Calculate propagation speed based on medium
    # TODO: Return distance / speed
    pass


# =============================================================================
# EXERCISE 2: Measure Syscall Overhead
# =============================================================================
# Measure the overhead of a simple syscall (time.time()) by calling it
# in a tight loop. Compare with time.monotonic() and time.perf_counter_ns().
# Return a dict mapping clock name to average call overhead in nanoseconds.

def exercise_2(iterations=100_000):
    """
    Measure average overhead of different Python time syscalls.

    Args:
        iterations: number of calls to average over

    Returns:
        dict: {"time.time": avg_ns, "time.monotonic": avg_ns,
               "time.perf_counter_ns": avg_ns}
    """
    # TODO: For each clock function, measure total time for `iterations` calls
    # TODO: Use time.perf_counter_ns() as the measurement clock
    # TODO: Return dict with average per-call overhead in nanoseconds
    pass


# =============================================================================
# EXERCISE 3: Latency Breakdown Calculator
# =============================================================================
# Build a calculator that breaks down end-to-end network latency into its
# components: propagation, serialization, switching, and software/kernel.
# Model a path with N hops, each hop having a link and a switch.

def exercise_3(
    distance_per_hop_m,
    num_hops,
    frame_size_bytes,
    link_speed_bps,
    switch_latency_ns,
    kernel_overhead_ns,
    medium="fiber"
):
    """
    Calculate total end-to-end latency and return breakdown.

    Components per hop:
        - Propagation: distance / speed_in_medium
        - Serialization: frame_size_bits / link_speed_bps (at each hop ingress)
        - Switch latency: fixed per switch (store-and-forward)

    Endpoint overhead (added once at source, once at destination):
        - Kernel overhead: added twice (sender + receiver)

    Args:
        distance_per_hop_m: distance of each link in meters
        num_hops: number of hops (links)
        frame_size_bytes: Ethernet frame size in bytes
        link_speed_bps: link speed in bits per second
        switch_latency_ns: per-switch latency in nanoseconds
        kernel_overhead_ns: kernel stack latency in nanoseconds (per endpoint)
        medium: "fiber" or "copper"

    Returns:
        dict with keys: "propagation_ns", "serialization_ns", "switching_ns",
                        "kernel_ns", "total_ns"
    """
    # TODO: Calculate each latency component
    # TODO: Propagation = num_hops * (distance_per_hop / speed)
    # TODO: Serialization = num_hops * (frame_bits / link_speed)
    # TODO: Switching = (num_hops - 1) * switch_latency  (switches between hops)
    # TODO: Kernel = 2 * kernel_overhead (sender + receiver)
    # TODO: Return breakdown dict with all values in nanoseconds
    pass


# =============================================================================
# EXERCISE 4: Store-and-Forward vs Cut-Through Simulation
# =============================================================================
# Simulate both switching modes for a chain of switches.
# Store-and-forward: each switch receives the full frame before forwarding.
# Cut-through: each switch forwards after reading the first 14 bytes
# (Ethernet header with destination MAC).

def exercise_4(
    num_switches,
    frame_size_bytes,
    link_speed_bps,
    switch_lookup_ns=200
):
    """
    Compare store-and-forward vs cut-through latency across a chain of switches.

    Store-and-forward per switch:
        latency = serialization_delay(full frame) + switch_lookup_ns

    Cut-through per switch:
        latency = serialization_delay(14 bytes header) + switch_lookup_ns
        (plus one full serialization at the final egress)

    For both: the first serialization to get the frame onto the first link
    is the same (full frame).

    Args:
        num_switches: number of switches in the path
        frame_size_bytes: frame size in bytes
        link_speed_bps: link speed in bits per second
        switch_lookup_ns: MAC lookup time per switch in nanoseconds

    Returns:
        dict: {"store_and_forward_ns": float, "cut_through_ns": float,
               "savings_ns": float, "savings_pct": float}
    """
    # TODO: Calculate serialization delay for full frame and for 14-byte header
    # TODO: Store-and-forward: num_switches * (full_serialization + lookup)
    # TODO: Cut-through: num_switches * (header_serialization + lookup)
    #       + one final full serialization for egress
    # TODO: Calculate savings
    pass


# =============================================================================
# EXERCISE 5: Latency Distribution Simulator
# =============================================================================
# Simulate a series of packet transmissions where each latency component
# has a deterministic base plus random jitter. Track min, max, mean, median,
# and tail (99th percentile) latencies.

import random

def exercise_5(
    num_packets=10_000,
    base_propagation_ns=5000,
    base_serialization_ns=50,
    base_kernel_ns=3000,
    jitter_max_ns=2000,
    seed=42
):
    """
    Simulate packet latencies with jitter and compute distribution stats.

    For each packet:
        total = base_propagation + base_serialization + base_kernel
                + random_jitter (uniform 0 to jitter_max_ns for each component)

    Each of the 3 components gets independent uniform jitter [0, jitter_max_ns].

    Args:
        num_packets: number of packets to simulate
        base_propagation_ns: base propagation delay
        base_serialization_ns: base serialization delay
        base_kernel_ns: base kernel processing delay
        jitter_max_ns: max jitter added to each component
        seed: random seed for reproducibility

    Returns:
        dict: {"min_ns": float, "max_ns": float, "mean_ns": float,
               "median_ns": float, "p99_ns": float}
    """
    # TODO: Seed the random number generator
    # TODO: Simulate num_packets latency samples
    # TODO: Sort and compute min, max, mean, median, 99th percentile
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(distance_m, medium="fiber"):
    """Calculate one-way propagation delay."""
    if medium == "fiber":
        speed = SPEED_OF_LIGHT / 1.5
    elif medium == "copper":
        speed = SPEED_OF_LIGHT * 2 / 3
    else:
        raise ValueError(f"Unknown medium: {medium}")
    return distance_m / speed


def solution_2(iterations=100_000):
    """Measure syscall overhead for different clocks."""
    results = {}

    # Measure time.time()
    start = time.perf_counter_ns()
    for _ in range(iterations):
        time.time()
    elapsed = time.perf_counter_ns() - start
    results["time.time"] = elapsed / iterations

    # Measure time.monotonic()
    start = time.perf_counter_ns()
    for _ in range(iterations):
        time.monotonic()
    elapsed = time.perf_counter_ns() - start
    results["time.monotonic"] = elapsed / iterations

    # Measure time.perf_counter_ns()
    start = time.perf_counter_ns()
    for _ in range(iterations):
        time.perf_counter_ns()
    elapsed = time.perf_counter_ns() - start
    results["time.perf_counter_ns"] = elapsed / iterations

    return results


def solution_3(
    distance_per_hop_m, num_hops, frame_size_bytes,
    link_speed_bps, switch_latency_ns, kernel_overhead_ns, medium="fiber"
):
    """Calculate latency breakdown."""
    if medium == "fiber":
        speed = SPEED_OF_LIGHT / 1.5
    else:
        speed = SPEED_OF_LIGHT * 2 / 3

    propagation_s = num_hops * (distance_per_hop_m / speed)
    propagation_ns = propagation_s * 1e9

    frame_bits = frame_size_bytes * 8
    serialization_s = num_hops * (frame_bits / link_speed_bps)
    serialization_ns = serialization_s * 1e9

    num_switches = max(0, num_hops - 1)
    switching_ns = num_switches * switch_latency_ns

    kernel_ns = 2 * kernel_overhead_ns

    total_ns = propagation_ns + serialization_ns + switching_ns + kernel_ns

    return {
        "propagation_ns": propagation_ns,
        "serialization_ns": serialization_ns,
        "switching_ns": switching_ns,
        "kernel_ns": kernel_ns,
        "total_ns": total_ns,
    }


def solution_4(num_switches, frame_size_bytes, link_speed_bps, switch_lookup_ns=200):
    """Compare store-and-forward vs cut-through."""
    full_serial_ns = (frame_size_bytes * 8 / link_speed_bps) * 1e9
    header_serial_ns = (14 * 8 / link_speed_bps) * 1e9

    saf_ns = num_switches * (full_serial_ns + switch_lookup_ns)
    ct_ns = num_switches * (header_serial_ns + switch_lookup_ns) + full_serial_ns

    savings_ns = saf_ns - ct_ns
    savings_pct = (savings_ns / saf_ns) * 100 if saf_ns > 0 else 0.0

    return {
        "store_and_forward_ns": saf_ns,
        "cut_through_ns": ct_ns,
        "savings_ns": savings_ns,
        "savings_pct": savings_pct,
    }


def solution_5(
    num_packets=10_000, base_propagation_ns=5000, base_serialization_ns=50,
    base_kernel_ns=3000, jitter_max_ns=2000, seed=42
):
    """Simulate latency distribution."""
    rng = random.Random(seed)
    latencies = []

    for _ in range(num_packets):
        prop = base_propagation_ns + rng.uniform(0, jitter_max_ns)
        ser = base_serialization_ns + rng.uniform(0, jitter_max_ns)
        kern = base_kernel_ns + rng.uniform(0, jitter_max_ns)
        latencies.append(prop + ser + kern)

    latencies.sort()
    n = len(latencies)
    mean_val = sum(latencies) / n
    median_val = (latencies[n // 2 - 1] + latencies[n // 2]) / 2 if n % 2 == 0 else latencies[n // 2]
    p99_idx = int(n * 0.99) - 1
    p99_val = latencies[p99_idx]

    return {
        "min_ns": latencies[0],
        "max_ns": latencies[-1],
        "mean_ns": mean_val,
        "median_ns": median_val,
        "p99_ns": p99_val,
    }


# =============================================================================
# TEST RUNNER
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 64: Latency Anatomy")
    print("=" * 70)

    # Test Exercise 1
    print("\n--- Exercise 1: Propagation Delay ---")
    try:
        result = exercise_1(100_000, "fiber")
        expected = solution_1(100_000, "fiber")
        if result is not None:
            print(f"  100 km fiber: {result*1e6:.1f} us (expected {expected*1e6:.1f} us)")
        else:
            print("  [NOT IMPLEMENTED] Expected: {:.1f} us".format(expected * 1e6))
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 2
    print("\n--- Exercise 2: Syscall Overhead ---")
    try:
        result = exercise_2(10_000)
        if result is not None:
            for name, ns in result.items():
                print(f"  {name}: {ns:.0f} ns/call")
        else:
            print("  [NOT IMPLEMENTED] Running solution...")
            sol = solution_2(10_000)
            for name, ns in sol.items():
                print(f"  {name}: {ns:.0f} ns/call")
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 3
    print("\n--- Exercise 3: Latency Breakdown ---")
    try:
        result = exercise_3(
            distance_per_hop_m=1000, num_hops=3, frame_size_bytes=64,
            link_speed_bps=10e9, switch_latency_ns=300,
            kernel_overhead_ns=3000, medium="fiber"
        )
        expected = solution_3(
            distance_per_hop_m=1000, num_hops=3, frame_size_bytes=64,
            link_speed_bps=10e9, switch_latency_ns=300,
            kernel_overhead_ns=3000, medium="fiber"
        )
        if result is not None:
            for k, v in result.items():
                print(f"  {k}: {v:.1f} ns")
        else:
            print("  [NOT IMPLEMENTED] Expected breakdown:")
            for k, v in expected.items():
                print(f"  {k}: {v:.1f} ns")
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 4
    print("\n--- Exercise 4: Store-and-Forward vs Cut-Through ---")
    try:
        result = exercise_4(5, 1500, 10e9)
        expected = solution_4(5, 1500, 10e9)
        if result is not None:
            for k, v in result.items():
                unit = "%" if "pct" in k else "ns"
                print(f"  {k}: {v:.1f} {unit}")
        else:
            print("  [NOT IMPLEMENTED] Expected:")
            for k, v in expected.items():
                unit = "%" if "pct" in k else "ns"
                print(f"  {k}: {v:.1f} {unit}")
    except Exception as e:
        print(f"  Error: {e}")

    # Test Exercise 5
    print("\n--- Exercise 5: Latency Distribution ---")
    try:
        result = exercise_5()
        expected = solution_5()
        if result is not None:
            for k, v in result.items():
                print(f"  {k}: {v:.1f} ns")
        else:
            print("  [NOT IMPLEMENTED] Expected:")
            for k, v in expected.items():
                print(f"  {k}: {v:.1f} ns")
    except Exception as e:
        print(f"  Error: {e}")

    print("\n" + "=" * 70)
    print("Done! Compare your results with the solutions above.")
    print("=" * 70)
