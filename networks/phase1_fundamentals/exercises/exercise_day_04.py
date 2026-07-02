"""
Exercise Day 4: Bandwidth, Latency, Throughput
=================================================

Computer Networks for HFT -- Phase 1 Fundamentals

Quiz Questions:

    1. What is the Bandwidth-Delay Product (BDP)?
       (a) The maximum number of packets in transit at any time
       (b) The amount of data "in flight" on a link (bandwidth * RTT)
       (c) The ratio of bandwidth to latency
       (d) The total bandwidth of all links in a path

    2. According to Little's Law, in a stable system: L = lambda * W.
       What does L represent?
       (a) Link speed
       (b) Average number of items in the system
       (c) Latency
       (d) Loss rate

    3. Which delay component is MOST variable and typically hardest to
       predict in a network path?
       (a) Propagation delay
       (b) Serialization delay
       (c) Queuing delay
       (d) Processing delay

    4. A 10 Gbps link has a round-trip time of 10 ms. What is the BDP?
       (a) 100 Kb
       (b) 1 Mb
       (c) 12.5 MB
       (d) 100 MB

    5. An HFT system sends 50-byte market data messages. On a 10 Gbps
       link with 100 us RTT, what is the theoretical max messages/sec
       if the link is fully utilized?
       (a) 1 million
       (b) 10 million
       (c) 25 million
       (d) 100 million

    Answers: 1-b, 2-b, 3-c, 4-c, 5-c

    Explanation for Q4: BDP = 10e9 bits/s * 10e-3 s = 100e6 bits
                        = 100 Mbit = 12.5 MB
    Explanation for Q5: 10e9 bits/s / (50*8 bits) = 25e6 messages/s
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# Exercise 1: End-to-End Delay Calculation
# =============================================================================

def exercise_1_total_delay(
    payload_bytes: int,
    hops: list
) -> dict:
    """
    Calculate total one-way delay for a packet traversing multiple hops.

    Each hop in the list is a dict with:
        "link_speed_bps": float   -- link speed in bits per second
        "distance_km": float      -- physical distance of the link
        "medium": str             -- "fiber" or "microwave"
        "queue_delay_us": float   -- queuing delay at this hop in microseconds
        "processing_us": float    -- processing delay at this hop in microseconds

    Delay components per hop:
        - Serialization delay = (payload_bytes * 8) / link_speed_bps
        - Propagation delay   = (distance_km * 1000) / speed_of_light_in_medium
        - Queuing delay       = queue_delay_us (given)
        - Processing delay    = processing_us (given)

    Use c = 3.0e8 m/s, fiber refractive index = 1.468,
    microwave refractive index = 1.0003.

    Note: serialization delay only applies once per hop (at each
    outgoing interface).

    Return a dict with:
        "num_hops": int
        "total_serialization_us": float   -- sum across all hops, rounded to 4
        "total_propagation_us": float     -- sum across all hops, rounded to 4
        "total_queuing_us": float         -- sum across all hops, rounded to 4
        "total_processing_us": float      -- sum across all hops, rounded to 4
        "total_delay_us": float           -- grand total, rounded to 2
        "breakdown_pct": dict             -- percentage of each component,
                                             keys: "serialization", "propagation",
                                             "queuing", "processing"
                                             each rounded to 1 decimal place
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Bandwidth-Delay Product and TCP Window
# =============================================================================

def exercise_2_bdp(
    bandwidth_bps: float,
    rtt_ms: float
) -> dict:
    """
    Calculate the Bandwidth-Delay Product (BDP) and the required TCP
    receive window size to fully utilize the link.

    BDP = bandwidth_bps * rtt_seconds

    The TCP receive window must be at least BDP bits to keep the pipe full.

    Return a dict with:
        "bandwidth_bps": float
        "bandwidth_gbps": float         -- bandwidth in Gbps
        "rtt_ms": float
        "rtt_seconds": float
        "bdp_bits": float               -- BDP in bits
        "bdp_bytes": float              -- BDP in bytes
        "bdp_kb": float                 -- BDP in kilobytes, rounded to 2
        "bdp_mb": float                 -- BDP in megabytes, rounded to 4
        "min_tcp_window_bytes": int     -- ceiling of bdp_bytes (integer)
        "requires_window_scaling": bool -- True if min_tcp_window > 65535
                                           (the max 16-bit TCP window)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: Little's Law for Queuing
# =============================================================================

def exercise_3_littles_law(
    arrival_rate_per_sec: float,
    avg_service_time_us: float
) -> dict:
    """
    Apply Little's Law (L = lambda * W) to a network queuing scenario.

    In an HFT context, think of a network switch processing packets:
        lambda = arrival rate (packets per second)
        W = average time a packet spends in the system (service time)
        L = average number of packets in the system (queue + being served)

    Parameters:
        arrival_rate_per_sec: lambda, packets arriving per second
        avg_service_time_us:  W, average service time in microseconds

    Also compute:
        utilization (rho) = arrival_rate * service_time
            (if rho >= 1, the queue is unstable)
        avg_queue_length = L - rho  (packets waiting, not being served)
            (only valid if rho < 1, otherwise set to float('inf'))
        avg_wait_time_us = avg_queue_length / arrival_rate (in us)
            (only valid if rho < 1)

    For M/M/1 queue model (optional deeper analysis):
        avg_packets_in_system = rho / (1 - rho)
        avg_time_in_system_us = avg_service_time_us / (1 - rho)

    Return a dict with:
        "arrival_rate": float
        "service_time_us": float
        "utilization_rho": float         -- rounded to 4
        "avg_packets_in_system_L": float -- rounded to 2
        "stable": bool                   -- True if rho < 1
        "mm1_avg_in_system": float       -- M/M/1 result, rounded to 2
                                            (set to float('inf') if unstable)
        "mm1_avg_time_us": float         -- M/M/1 avg time in system in us,
                                            rounded to 2
                                            (set to float('inf') if unstable)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: Effective Throughput with Protocol Overhead
# =============================================================================

def exercise_4_effective_throughput(
    link_speed_bps: float,
    payload_bytes: int,
    header_bytes: int,
    inter_frame_gap_bytes: int = 12,
    preamble_bytes: int = 8
) -> dict:
    """
    Calculate the effective (goodput) throughput considering protocol overhead.

    On Ethernet, the total bytes per frame on the wire include:
        - Preamble + SFD:     preamble_bytes (default 8)
        - Ethernet header:    (included in header_bytes)
        - Payload:            payload_bytes
        - FCS:                (included in header_bytes)
        - Inter-frame gap:    inter_frame_gap_bytes (default 12)

    Total per-frame wire cost = preamble_bytes + header_bytes + payload_bytes
                                + inter_frame_gap_bytes

    Calculations:
        wire_frame_size = preamble_bytes + header_bytes + payload_bytes
                         + inter_frame_gap_bytes
        frames_per_second = link_speed_bps / (wire_frame_size * 8)
        goodput_bps = frames_per_second * payload_bytes * 8
        efficiency = goodput_bps / link_speed_bps

    Return a dict with:
        "link_speed_bps": float
        "link_speed_gbps": float
        "payload_bytes": int
        "total_overhead_bytes": int        -- header + preamble + IFG
        "wire_frame_size_bytes": int       -- total bytes on wire per frame
        "frames_per_second": float         -- rounded to 0 decimal places
        "goodput_bps": float
        "goodput_gbps": float              -- rounded to 4
        "efficiency_pct": float            -- rounded to 2
        "messages_per_second": float       -- same as frames_per_second
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Queuing Delay Under Load
# =============================================================================

def exercise_5_queuing_model(
    link_speed_bps: float,
    avg_packet_size_bytes: int,
    load_percentages: list
) -> list:
    """
    Model queuing delay for an M/M/1 queue at various load levels.
    This shows how latency explodes as utilization approaches 100% --
    a critical concept for HFT network capacity planning.

    The M/M/1 model:
        service_rate (mu) = link_speed_bps / (avg_packet_size_bytes * 8)
            (packets per second the link can serve)

        For each load percentage:
            rho = load_pct / 100
            arrival_rate (lambda) = rho * mu

            If rho < 1 (stable):
                avg_packets_in_system = rho / (1 - rho)
                avg_time_in_system = 1 / (mu - lambda)  [seconds]
                avg_queuing_delay = avg_time_in_system - (1 / mu)  [seconds]
            If rho >= 1 (unstable):
                all values = float('inf')

    Parameters:
        link_speed_bps: link speed in bits per second
        avg_packet_size_bytes: average packet size
        load_percentages: list of utilization percentages (e.g., [10, 50, 80, 95, 99])

    Return a list of dicts, one per load level:
        {
            "load_pct": float,
            "utilization_rho": float,
            "arrival_rate_pps": float,     -- packets per second, rounded to 0
            "service_rate_pps": float,     -- mu, rounded to 0
            "stable": bool,
            "avg_packets_in_system": float, -- rounded to 2
            "avg_time_in_system_us": float, -- rounded to 2 (microseconds)
            "avg_queuing_delay_us": float,  -- rounded to 2 (microseconds)
        }
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

SPEED_OF_LIGHT = 3.0e8
FIBER_N = 1.468
MICROWAVE_N = 1.0003

import math


def solution_1_total_delay(payload_bytes: int, hops: list) -> dict:
    """Solution for Exercise 1."""
    refractive = {"fiber": FIBER_N, "microwave": MICROWAVE_N}

    total_ser = 0.0
    total_prop = 0.0
    total_queue = 0.0
    total_proc = 0.0

    for hop in hops:
        ser_s = (payload_bytes * 8) / hop["link_speed_bps"]
        total_ser += ser_s * 1e6

        n = refractive.get(hop["medium"], FIBER_N)
        speed = SPEED_OF_LIGHT / n
        prop_s = (hop["distance_km"] * 1000) / speed
        total_prop += prop_s * 1e6

        total_queue += hop["queue_delay_us"]
        total_proc += hop["processing_us"]

    total_ser = round(total_ser, 4)
    total_prop = round(total_prop, 4)
    total_queue = round(total_queue, 4)
    total_proc = round(total_proc, 4)
    total_delay = round(total_ser + total_prop + total_queue + total_proc, 2)

    breakdown = {}
    if total_delay > 0:
        breakdown = {
            "serialization": round((total_ser / total_delay) * 100, 1),
            "propagation": round((total_prop / total_delay) * 100, 1),
            "queuing": round((total_queue / total_delay) * 100, 1),
            "processing": round((total_proc / total_delay) * 100, 1),
        }
    else:
        breakdown = {
            "serialization": 0.0,
            "propagation": 0.0,
            "queuing": 0.0,
            "processing": 0.0,
        }

    return {
        "num_hops": len(hops),
        "total_serialization_us": total_ser,
        "total_propagation_us": total_prop,
        "total_queuing_us": total_queue,
        "total_processing_us": total_proc,
        "total_delay_us": total_delay,
        "breakdown_pct": breakdown,
    }


def solution_2_bdp(bandwidth_bps: float, rtt_ms: float) -> dict:
    """Solution for Exercise 2."""
    rtt_s = rtt_ms / 1000.0
    bdp_bits = bandwidth_bps * rtt_s
    bdp_bytes = bdp_bits / 8
    bdp_kb = round(bdp_bytes / 1024, 2)
    bdp_mb = round(bdp_bytes / (1024 * 1024), 4)
    min_window = math.ceil(bdp_bytes)
    requires_scaling = min_window > 65535

    return {
        "bandwidth_bps": bandwidth_bps,
        "bandwidth_gbps": bandwidth_bps / 1e9,
        "rtt_ms": rtt_ms,
        "rtt_seconds": rtt_s,
        "bdp_bits": bdp_bits,
        "bdp_bytes": bdp_bytes,
        "bdp_kb": bdp_kb,
        "bdp_mb": bdp_mb,
        "min_tcp_window_bytes": min_window,
        "requires_window_scaling": requires_scaling,
    }


def solution_3_littles_law(
    arrival_rate_per_sec: float,
    avg_service_time_us: float
) -> dict:
    """Solution for Exercise 3."""
    service_time_s = avg_service_time_us / 1e6
    rho = round(arrival_rate_per_sec * service_time_s, 4)
    L = round(arrival_rate_per_sec * service_time_s, 2)
    stable = rho < 1.0

    if stable:
        mm1_L = round(rho / (1 - rho), 2)
        mm1_T = round(avg_service_time_us / (1 - rho), 2)
    else:
        mm1_L = float('inf')
        mm1_T = float('inf')

    return {
        "arrival_rate": arrival_rate_per_sec,
        "service_time_us": avg_service_time_us,
        "utilization_rho": rho,
        "avg_packets_in_system_L": L,
        "stable": stable,
        "mm1_avg_in_system": mm1_L,
        "mm1_avg_time_us": mm1_T,
    }


def solution_4_effective_throughput(
    link_speed_bps: float,
    payload_bytes: int,
    header_bytes: int,
    inter_frame_gap_bytes: int = 12,
    preamble_bytes: int = 8
) -> dict:
    """Solution for Exercise 4."""
    total_overhead = header_bytes + preamble_bytes + inter_frame_gap_bytes
    wire_frame = preamble_bytes + header_bytes + payload_bytes + inter_frame_gap_bytes
    wire_frame_bits = wire_frame * 8

    fps = link_speed_bps / wire_frame_bits
    goodput = fps * payload_bytes * 8
    efficiency = (goodput / link_speed_bps) * 100

    return {
        "link_speed_bps": link_speed_bps,
        "link_speed_gbps": link_speed_bps / 1e9,
        "payload_bytes": payload_bytes,
        "total_overhead_bytes": total_overhead,
        "wire_frame_size_bytes": wire_frame,
        "frames_per_second": round(fps, 0),
        "goodput_bps": goodput,
        "goodput_gbps": round(goodput / 1e9, 4),
        "efficiency_pct": round(efficiency, 2),
        "messages_per_second": round(fps, 0),
    }


def solution_5_queuing_model(
    link_speed_bps: float,
    avg_packet_size_bytes: int,
    load_percentages: list
) -> list:
    """Solution for Exercise 5."""
    mu = link_speed_bps / (avg_packet_size_bytes * 8)
    service_time_s = 1.0 / mu
    results = []

    for load_pct in load_percentages:
        rho = load_pct / 100.0
        lam = rho * mu
        stable = rho < 1.0

        if stable:
            avg_in_system = round(rho / (1 - rho), 2)
            avg_time_s = 1.0 / (mu - lam)
            avg_time_us = round(avg_time_s * 1e6, 2)
            queue_delay_s = avg_time_s - service_time_s
            queue_delay_us = round(queue_delay_s * 1e6, 2)
        else:
            avg_in_system = float('inf')
            avg_time_us = float('inf')
            queue_delay_us = float('inf')

        results.append({
            "load_pct": load_pct,
            "utilization_rho": rho,
            "arrival_rate_pps": round(lam, 0),
            "service_rate_pps": round(mu, 0),
            "stable": stable,
            "avg_packets_in_system": avg_in_system,
            "avg_time_in_system_us": avg_time_us,
            "avg_queuing_delay_us": queue_delay_us,
        })

    return results


# =============================================================================
# Main -- Run and verify all solutions
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 4 Solutions: Bandwidth, Latency, Throughput")
    print("=" * 60)

    # Solution 1
    print("\n--- Solution 1: End-to-End Delay ---")
    hops = [
        {
            "link_speed_bps": 10e9,
            "distance_km": 50,
            "medium": "fiber",
            "queue_delay_us": 5.0,
            "processing_us": 1.0,
        },
        {
            "link_speed_bps": 10e9,
            "distance_km": 100,
            "medium": "fiber",
            "queue_delay_us": 3.0,
            "processing_us": 1.0,
        },
        {
            "link_speed_bps": 10e9,
            "distance_km": 30,
            "medium": "microwave",
            "queue_delay_us": 2.0,
            "processing_us": 0.5,
        },
    ]
    result = solution_1_total_delay(64, hops)
    print(f"  Hops: {result['num_hops']}")
    print(f"  Serialization:  {result['total_serialization_us']:>10.4f} us "
          f"({result['breakdown_pct']['serialization']}%)")
    print(f"  Propagation:    {result['total_propagation_us']:>10.4f} us "
          f"({result['breakdown_pct']['propagation']}%)")
    print(f"  Queuing:        {result['total_queuing_us']:>10.4f} us "
          f"({result['breakdown_pct']['queuing']}%)")
    print(f"  Processing:     {result['total_processing_us']:>10.4f} us "
          f"({result['breakdown_pct']['processing']}%)")
    print(f"  TOTAL:          {result['total_delay_us']:>10.2f} us")

    # Solution 2
    print("\n--- Solution 2: Bandwidth-Delay Product ---")
    scenarios = [
        (10e9, 0.1),    # 10 Gbps, 100 us RTT (data center)
        (10e9, 10.0),   # 10 Gbps, 10 ms RTT (metro)
        (100e9, 1.0),   # 100 Gbps, 1 ms RTT
    ]
    for bw, rtt in scenarios:
        r = solution_2_bdp(bw, rtt)
        print(f"  {r['bandwidth_gbps']:.0f} Gbps, RTT={r['rtt_ms']} ms: "
              f"BDP={r['bdp_kb']:.2f} KB, "
              f"window_scaling={'YES' if r['requires_window_scaling'] else 'no'}")

    # Solution 3
    print("\n--- Solution 3: Little's Law ---")
    r = solution_3_littles_law(1_000_000, 0.5)
    print(f"  1M pkt/s, 0.5 us service time:")
    print(f"    rho = {r['utilization_rho']}")
    print(f"    L (basic) = {r['avg_packets_in_system_L']}")
    print(f"    M/M/1 avg in system = {r['mm1_avg_in_system']}")
    print(f"    M/M/1 avg time = {r['mm1_avg_time_us']} us")
    print(f"    Stable: {r['stable']}")

    r2 = solution_3_littles_law(2_500_000, 0.5)
    print(f"  2.5M pkt/s, 0.5 us service time:")
    print(f"    rho = {r2['utilization_rho']}, Stable: {r2['stable']}")

    # Solution 4
    print("\n--- Solution 4: Effective Throughput ---")
    # Typical HFT small message
    r = solution_4_effective_throughput(10e9, 50, 38)
    print(f"  50B payload on 10 Gbps:")
    print(f"    Wire frame: {r['wire_frame_size_bytes']} bytes")
    print(f"    Goodput: {r['goodput_gbps']:.4f} Gbps")
    print(f"    Efficiency: {r['efficiency_pct']:.2f}%")
    print(f"    Max messages/s: {r['messages_per_second']:,.0f}")

    # Larger payload
    r2 = solution_4_effective_throughput(10e9, 1460, 38)
    print(f"  1460B payload on 10 Gbps:")
    print(f"    Efficiency: {r2['efficiency_pct']:.2f}%")
    print(f"    Max messages/s: {r2['messages_per_second']:,.0f}")

    # Solution 5
    print("\n--- Solution 5: Queuing Delay Under Load ---")
    loads = [10, 30, 50, 70, 80, 90, 95, 99]
    results = solution_5_queuing_model(10e9, 64, loads)
    print(f"  10 Gbps link, 64-byte packets:")
    print(f"  {'Load':>6s}  {'Rho':>5s}  {'Avg Q Delay':>12s}  {'Avg System':>12s}")
    for r in results:
        if r['stable']:
            print(f"  {r['load_pct']:>5.0f}%  {r['utilization_rho']:>5.2f}  "
                  f"{r['avg_queuing_delay_us']:>10.2f} us  "
                  f"{r['avg_time_in_system_us']:>10.2f} us")
        else:
            print(f"  {r['load_pct']:>5.0f}%  {r['utilization_rho']:>5.2f}  "
                  f"{'UNSTABLE':>12s}  {'UNSTABLE':>12s}")

    print("\nAll solutions executed successfully.")
