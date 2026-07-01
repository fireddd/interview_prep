"""
Exercise Day 13: Switch Architecture -- Forwarding Modes, HOL Blocking, Buffer Bloat
=====================================================================================

In HFT networks, switch architecture directly impacts tail latency. The choice
between store-and-forward and cut-through switching, the effects of head-of-line
(HOL) blocking in input-queued switches, and buffer bloat from oversized packet
buffers are all critical factors in achieving deterministic, low-latency performance.

Quiz Questions:

    1. In cut-through switching, when does the switch begin forwarding the frame?
       (a) After receiving the entire frame and verifying the CRC
       (b) After receiving only the destination MAC address
       (c) After receiving the first 64 bytes (to check for runts)
       (d) After the preamble is received

    2. What is the primary disadvantage of cut-through switching?
       (a) Higher latency than store-and-forward
       (b) It forwards corrupted frames
       (c) It cannot support jumbo frames
       (d) It requires more memory

    3. Head-of-line (HOL) blocking occurs in which type of switch buffer
       architecture?
       (a) Output-queued switches
       (b) Input-queued switches
       (c) Shared-memory switches
       (d) Crossbar switches with VOQ

    4. Buffer bloat in a network switch causes:
       (a) Packet loss due to insufficient buffer space
       (b) Increased latency with no packet loss, masking congestion signals
       (c) Lower throughput due to excessive CRC errors
       (d) Switch CPU overload from ARP processing

    5. A store-and-forward switch processing a 1518-byte frame on a 10 Gbps
       link introduces approximately how much serialization delay?
       (a) 0.12 microseconds
       (b) 1.2 microseconds
       (c) 12 microseconds
       (d) 120 microseconds

    Answers: 1-b, 2-b, 3-b, 4-b, 5-b
"""

import struct
import collections
import random
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Switch Latency Calculation
# ============================================================================

def exercise_1_switch_latency(frame_size, link_speed_gbps, internal_delay_ns=0):
    """
    Calculate switch forwarding latency for store-and-forward vs cut-through.

    Store-and-forward latency:
        serialization_delay + internal_delay
        serialization_delay = frame_size_bits / link_speed_bps

    Cut-through latency:
        header_delay + internal_delay
        The switch reads the first 14 bytes (Ethernet header with dst MAC)
        before starting to forward.
        header_delay = (14 * 8) / link_speed_bps

    Args:
        frame_size: Frame size in bytes (including Ethernet header, excluding
                    preamble/IPG).
        link_speed_gbps: Link speed in Gbps.
        internal_delay_ns: Additional fixed processing delay in nanoseconds.

    Returns:
        Dict with:
            "store_and_forward_ns": float (total latency in nanoseconds),
            "cut_through_ns": float (total latency in nanoseconds),
            "latency_reduction_ns": float (how much faster cut-through is),
            "serialization_delay_ns": float (full frame serialization delay),
    """
    # TODO: Implement latency calculation
    pass


# ============================================================================
# Exercise 2: HOL Blocking Simulation
# ============================================================================

def exercise_2_hol_blocking(num_inputs, num_outputs, num_rounds, seed=42):
    """
    Simulate head-of-line blocking in an input-queued switch.

    Model:
      - The switch has `num_inputs` input ports and `num_outputs` output ports.
      - Each input port has a FIFO queue.
      - Each round:
          (a) Each input port generates one new packet destined for a random
              output port (uniform distribution). Append to that port's queue.
          (b) For each output port, at most one packet can be delivered per
              round. Among all input ports whose head-of-line packet targets
              this output, one is selected at random and its packet is dequeued.
          (c) An input port is blocked if its HOL packet targets a contended
              output and was not selected.

    Args:
        num_inputs: Number of input ports.
        num_outputs: Number of output ports.
        num_rounds: Number of simulation rounds.
        seed: Random seed for reproducibility.

    Returns:
        Dict with:
            "total_packets_generated": int,
            "total_packets_delivered": int,
            "throughput": float (delivered / generated, 0.0 to 1.0),
            "avg_queue_depth": float (average across all inputs at end),
            "max_queue_depth": int (max across all inputs at end),
    """
    # TODO: Implement HOL blocking simulation
    pass


# ============================================================================
# Exercise 3: Buffer Bloat Modeling
# ============================================================================

def exercise_3_buffer_bloat(
    buffer_size_packets,
    arrival_rate_pps,
    service_rate_pps,
    num_steps,
    seed=42,
):
    """
    Model buffer bloat using a single-server queue (M/D/1 approximation).

    Each time step:
      1. Arrivals: A Poisson-distributed number of packets arrive
         (mean = arrival_rate_pps).
      2. If the queue (including new arrivals) exceeds buffer_size_packets,
         excess packets at the tail are dropped.
      3. Service: Up to service_rate_pps packets are dequeued (served)
         from the front.
      4. Record the current queue depth.

    Queueing delay for a served packet = queue_depth_at_service / service_rate_pps
    (Little's Law approximation in seconds).

    Args:
        buffer_size_packets: Maximum queue capacity.
        arrival_rate_pps: Mean arrival rate (packets per step).
        service_rate_pps: Deterministic service rate (packets per step).
        num_steps: Number of simulation steps.
        seed: Random seed.

    Returns:
        Dict with:
            "total_arrivals": int,
            "total_served": int,
            "total_dropped": int,
            "drop_rate": float,
            "avg_queue_depth": float,
            "max_queue_depth": int,
            "avg_latency_steps": float (average queue depth / service rate over all steps),
            "p99_queue_depth": int (99th percentile queue depth),
    """
    # TODO: Implement buffer bloat model
    pass


# ============================================================================
# Exercise 4: Store-and-Forward Switch with CRC Checking
# ============================================================================

def exercise_4_store_and_forward(frames):
    """
    Implement a store-and-forward switch that checks CRC before forwarding.

    Each frame is a dict:
        {
            "src_mac": str,
            "dst_mac": str,
            "payload": bytes,
            "fcs": int  (CRC-32 value)
        }

    The switch must:
      1. Compute CRC-32 over src_mac (as ASCII bytes) + dst_mac (as ASCII) + payload.
      2. Compare computed CRC with the frame's fcs field.
      3. If CRC matches, frame is forwarded (added to forwarded list).
      4. If CRC does not match, frame is dropped (added to dropped list).

    Use the standard CRC-32 algorithm: zlib.crc32() with masking to unsigned.

    Args:
        frames: List of frame dicts as described above.

    Returns:
        Dict with:
            "forwarded": list of frame indices (0-based) that passed CRC,
            "dropped": list of frame indices that failed CRC,
            "total": int,
            "drop_rate": float,
    """
    # TODO: Implement store-and-forward with CRC check
    pass


# ============================================================================
# Exercise 5: Tail Latency Under Different Switch Architectures
# ============================================================================

def exercise_5_tail_latency(
    num_packets,
    base_latency_ns,
    link_speed_gbps=10.0,
    seed=42,
):
    """
    Compare tail latency distributions under three switch architectures.

    For each architecture, generate `num_packets` latency samples:

    1. Cut-through:
        latency = base_latency_ns + jitter
        jitter ~ Normal(0, 5) nanoseconds, clipped to [0, inf)

    2. Store-and-forward:
        frame_size ~ Uniform(64, 1518)
        serialization_ns = (frame_size * 8) / (link_speed_gbps * 1e9) * 1e9
        latency = base_latency_ns + serialization_ns + jitter
        jitter ~ Normal(0, 5), clipped to [0, inf)

    3. Input-queued (with HOL blocking):
        Same as store-and-forward, but add a HOL blocking delay:
        hol_delay ~ Exponential(mean=100 ns)
        latency = base_latency_ns + serialization_ns + hol_delay + jitter

    Args:
        num_packets: Number of packets to simulate.
        base_latency_ns: Fixed base latency in nanoseconds.
        link_speed_gbps: Link speed in Gbps.
        seed: Random seed.

    Returns:
        Dict with keys "cut_through", "store_and_forward", "input_queued",
        each mapping to:
            {
                "mean_ns": float,
                "p50_ns": float,
                "p99_ns": float,
                "p999_ns": float,
                "max_ns": float,
            }
    """
    # TODO: Implement tail latency comparison
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_switch_latency(frame_size, link_speed_gbps, internal_delay_ns=0):
    """Solution for Exercise 1."""
    link_speed_bps = link_speed_gbps * 1e9
    serialization_ns = (frame_size * 8) / link_speed_bps * 1e9
    header_ns = (14 * 8) / link_speed_bps * 1e9

    saf = serialization_ns + internal_delay_ns
    ct = header_ns + internal_delay_ns

    return {
        "store_and_forward_ns": round(saf, 3),
        "cut_through_ns": round(ct, 3),
        "latency_reduction_ns": round(saf - ct, 3),
        "serialization_delay_ns": round(serialization_ns, 3),
    }


def solution_2_hol_blocking(num_inputs, num_outputs, num_rounds, seed=42):
    """Solution for Exercise 2."""
    rng = random.Random(seed)
    queues = [collections.deque() for _ in range(num_inputs)]
    total_generated = 0
    total_delivered = 0

    for _ in range(num_rounds):
        # Generate one packet per input port
        for i in range(num_inputs):
            dst = rng.randint(0, num_outputs - 1)
            queues[i].append(dst)
            total_generated += 1

        # Resolve output contention
        for out_port in range(num_outputs):
            contenders = []
            for i in range(num_inputs):
                if queues[i] and queues[i][0] == out_port:
                    contenders.append(i)
            if contenders:
                winner = rng.choice(contenders)
                queues[winner].popleft()
                total_delivered += 1

    depths = [len(q) for q in queues]
    avg_depth = sum(depths) / num_inputs if num_inputs > 0 else 0
    max_depth = max(depths) if depths else 0

    return {
        "total_packets_generated": total_generated,
        "total_packets_delivered": total_delivered,
        "throughput": total_delivered / total_generated if total_generated else 0,
        "avg_queue_depth": round(avg_depth, 2),
        "max_queue_depth": max_depth,
    }


def solution_3_buffer_bloat(
    buffer_size_packets,
    arrival_rate_pps,
    service_rate_pps,
    num_steps,
    seed=42,
):
    """Solution for Exercise 3."""
    rng = random.Random(seed)
    queue_depth = 0
    total_arrivals = 0
    total_served = 0
    total_dropped = 0
    depth_history = []

    for _ in range(num_steps):
        # Poisson arrivals (using inverse transform)
        arrivals = 0
        L = math.exp(-arrival_rate_pps)
        p = 1.0
        while True:
            p *= rng.random()
            if p < L:
                break
            arrivals += 1
        total_arrivals += arrivals

        queue_depth += arrivals
        if queue_depth > buffer_size_packets:
            dropped = queue_depth - buffer_size_packets
            total_dropped += dropped
            queue_depth = buffer_size_packets

        served = min(queue_depth, service_rate_pps)
        queue_depth -= served
        total_served += served

        depth_history.append(queue_depth)

    sorted_depths = sorted(depth_history)
    p99_idx = min(int(0.99 * len(sorted_depths)), len(sorted_depths) - 1)

    avg_depth = sum(depth_history) / len(depth_history) if depth_history else 0
    avg_latency = avg_depth / service_rate_pps if service_rate_pps else 0

    return {
        "total_arrivals": total_arrivals,
        "total_served": total_served,
        "total_dropped": total_dropped,
        "drop_rate": total_dropped / total_arrivals if total_arrivals else 0,
        "avg_queue_depth": round(avg_depth, 2),
        "max_queue_depth": max(depth_history) if depth_history else 0,
        "avg_latency_steps": round(avg_latency, 4),
        "p99_queue_depth": sorted_depths[p99_idx] if sorted_depths else 0,
    }


def solution_4_store_and_forward(frames):
    """Solution for Exercise 4."""
    import zlib

    forwarded = []
    dropped = []

    for idx, frame in enumerate(frames):
        data = frame["src_mac"].encode("ascii") + frame["dst_mac"].encode("ascii") + frame["payload"]
        computed_crc = zlib.crc32(data) & 0xFFFFFFFF
        if computed_crc == frame["fcs"]:
            forwarded.append(idx)
        else:
            dropped.append(idx)

    total = len(frames)
    return {
        "forwarded": forwarded,
        "dropped": dropped,
        "total": total,
        "drop_rate": len(dropped) / total if total else 0,
    }


def solution_5_tail_latency(
    num_packets,
    base_latency_ns,
    link_speed_gbps=10.0,
    seed=42,
):
    """Solution for Exercise 5."""
    rng = random.Random(seed)

    def percentile(data, pct):
        sorted_d = sorted(data)
        idx = min(int(pct / 100.0 * len(sorted_d)), len(sorted_d) - 1)
        return sorted_d[idx]

    def stats(samples):
        return {
            "mean_ns": round(sum(samples) / len(samples), 3),
            "p50_ns": round(percentile(samples, 50), 3),
            "p99_ns": round(percentile(samples, 99), 3),
            "p999_ns": round(percentile(samples, 99.9), 3),
            "max_ns": round(max(samples), 3),
        }

    ct_samples = []
    saf_samples = []
    iq_samples = []

    for _ in range(num_packets):
        jitter = max(0, rng.gauss(0, 5))
        frame_size = rng.randint(64, 1518)
        serialization_ns = (frame_size * 8) / (link_speed_gbps * 1e9) * 1e9

        ct_samples.append(base_latency_ns + jitter)
        saf_samples.append(base_latency_ns + serialization_ns + jitter)

        hol_delay = rng.expovariate(1.0 / 100)
        iq_samples.append(base_latency_ns + serialization_ns + hol_delay + jitter)

    return {
        "cut_through": stats(ct_samples),
        "store_and_forward": stats(saf_samples),
        "input_queued": stats(iq_samples),
    }


# ============================================================================
# Main -- run all solutions with sample inputs
# ============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 13 Solutions: Switch Architecture")
    print("=" * 70)

    # Solution 1
    print("\n--- Solution 1: Switch Latency ---")
    for size in [64, 1518, 9000]:
        r = solution_1_switch_latency(size, 10.0, internal_delay_ns=50)
        print(f"  Frame={size}B @ 10Gbps: S&F={r['store_and_forward_ns']:.1f}ns, "
              f"CT={r['cut_through_ns']:.1f}ns, saved={r['latency_reduction_ns']:.1f}ns")

    # Solution 2
    print("\n--- Solution 2: HOL Blocking ---")
    r = solution_2_hol_blocking(8, 8, 10000)
    print(f"  8x8 switch, 10k rounds: throughput={r['throughput']:.4f}, "
          f"avg_depth={r['avg_queue_depth']}, max_depth={r['max_queue_depth']}")

    # Solution 3
    print("\n--- Solution 3: Buffer Bloat ---")
    for buf in [10, 100, 1000, 10000]:
        r = solution_3_buffer_bloat(buf, arrival_rate_pps=90, service_rate_pps=100, num_steps=5000)
        print(f"  buffer={buf:>5}: drop={r['drop_rate']:.4f}, "
              f"avg_depth={r['avg_queue_depth']:>7.2f}, "
              f"p99_depth={r['p99_queue_depth']:>5}, "
              f"avg_latency={r['avg_latency_steps']:.4f} steps")

    # Solution 4
    print("\n--- Solution 4: Store-and-Forward CRC ---")
    import zlib
    good_payload = b"market data feed 12345"
    good_data = "AA:BB:CC:DD:EE:01".encode() + "AA:BB:CC:DD:EE:02".encode() + good_payload
    good_crc = zlib.crc32(good_data) & 0xFFFFFFFF
    test_frames = [
        {"src_mac": "AA:BB:CC:DD:EE:01", "dst_mac": "AA:BB:CC:DD:EE:02",
         "payload": good_payload, "fcs": good_crc},
        {"src_mac": "AA:BB:CC:DD:EE:03", "dst_mac": "AA:BB:CC:DD:EE:04",
         "payload": b"corrupted data", "fcs": 0xDEADBEEF},
    ]
    r = solution_4_store_and_forward(test_frames)
    print(f"  Forwarded: {r['forwarded']}, Dropped: {r['dropped']}, "
          f"Drop rate: {r['drop_rate']:.2f}")

    # Solution 5
    print("\n--- Solution 5: Tail Latency ---")
    r = solution_5_tail_latency(100000, base_latency_ns=300, link_speed_gbps=10.0)
    for arch in ("cut_through", "store_and_forward", "input_queued"):
        s = r[arch]
        print(f"  {arch:>20}: mean={s['mean_ns']:>8.1f}ns, "
              f"p50={s['p50_ns']:>8.1f}ns, p99={s['p99_ns']:>8.1f}ns, "
              f"p999={s['p999_ns']:>8.1f}ns, max={s['max_ns']:>8.1f}ns")
