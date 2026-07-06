"""
Exercise Day 29: Nagle's Algorithm, TCP_NODELAY, Delayed ACK
============================================================

Computer Networks for HFT -- Phase 4 TCP

Quiz Questions:

    1. What does Nagle's algorithm do when a TCP sender has small data to
       send and there is already unacknowledged data in flight?
       (a) Drop the data and signal the application to retry later
       (b) Buffer the small write until the outstanding ACK arrives OR the
           buffer accumulates to at least one MSS
       (c) Send the data immediately but with a reduced window size
       (d) Fragment the data into smaller segments to fit in padding

    2. What effect does setting TCP_NODELAY have on a TCP connection?
       (a) It enables Nagle's algorithm for maximum throughput
       (b) It disables Nagle's algorithm, causing every write to be sent
           immediately as its own segment regardless of size
       (c) It disables delayed acknowledgments on the receiver side
       (d) It sets the socket to non-blocking mode for faster event loops

    3. What is the "200ms trap" (Nagle + delayed ACK interaction)?
       (a) TCP connections time out after 200ms of inactivity
       (b) The sender buffers a small write waiting for an ACK, while the
           receiver delays the ACK up to 200ms hoping to piggyback it,
           creating unnecessary latency
       (c) The kernel schedules TCP processing only every 200ms
       (d) The congestion window shrinks by half every 200ms without data

    4. What is the purpose of TCP_CORK (Linux)?
       (a) It permanently disables sending on the socket until uncorked
       (b) It holds all outgoing data until the application uncorks, then
           flushes everything as optimally few segments
       (c) It forces the receiver to acknowledge every single segment
       (d) It pins the socket to a specific CPU core for performance

    5. Why do HFT systems mandate TCP_NODELAY on every TCP socket?
       (a) It reduces memory usage by avoiding kernel send buffers
       (b) It is required by exchange FIX protocol specifications
       (c) Any buffering delay from Nagle's algorithm is unacceptable when
           races are decided in nanoseconds -- every byte must hit the
           wire immediately
       (d) It enables hardware timestamping on the network interface card

    Answers: 1-b, 2-b, 3-b, 4-b, 5-c
"""

import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# Exercise 1: Simulate Nagle's Algorithm
# =============================================================================

def exercise_1_simulate_nagle(write_sizes: list, mss: int) -> dict:
    """
    Simulate Nagle buffering for a sequence of application writes.

    Rules: send immediately if no unacked data OR buffer >= MSS; else buffer.
    Assume ACK arrives immediately after each send (simplification).
    After all writes, flush remaining buffer.

    Returns: {"sends": [int], "num_writes": int, "num_sends": int,
              "coalescing_ratio": float}
    """
    pass


# =============================================================================
# Exercise 2: Calculate Nagle + Delayed ACK Latency
# =============================================================================

def exercise_2_nagle_delayed_ack_latency(
    num_small_writes: int, write_size: int, mss: int,
    delayed_ack_timeout_ms: float = 200.0, tcp_nodelay: bool = False,
) -> dict:
    """
    Calculate extra latency from Nagle + delayed ACK for small writes.

    TCP_NODELAY: each write sent immediately, total_extra_delay = 0.
    Nagle ON: first write sends (no unacked data). Second write buffers until
    ACK arrives. Receiver delays ACK by delayed_ack_timeout_ms (no piggyback
    data). Pattern: odd writes send immediately, even writes wait for delayed
    ACK. Extra delay = (num_writes // 2) * delayed_ack_timeout_ms.

    Returns: {"num_writes": int, "total_extra_delay_ms": float,
              "avg_delay_per_write_ms": float, "strategy_used": str}
    """
    pass


# =============================================================================
# Exercise 3: Optimal Write Strategy Comparison
# =============================================================================

def exercise_3_write_strategy_comparison(
    message_sizes: list, mss: int = 1460, header_overhead: int = 54,
) -> dict:
    """
    Compare three strategies for sending small messages (header_overhead=54
    bytes per packet for Ethernet+IP+TCP).

    "nagle_on": N syscalls, ceil(total/MSS) packets, good efficiency.
    "tcp_nodelay": N syscalls, N packets (one per write), poor efficiency.
    "writev": 1 syscall, ceil(total/MSS) packets, best overall.

    Each strategy dict: {"num_syscalls", "num_packets",
                         "total_bytes_on_wire", "efficiency_pct"}
    Returns: {"nagle_on": {...}, "tcp_nodelay": {...}, "writev": {...}}
    """
    pass


# =============================================================================
# Exercise 4: TCP_CORK Simulation
# =============================================================================

def exercise_4_tcp_cork_simulation(actions: list, mss: int = 1460) -> dict:
    """
    Simulate TCP_CORK. Input: list of (action, data) tuples.
    ("cork", None) -> start buffering. ("write", N) -> buffer if corked,
    send immediately if uncorked. ("uncork", None) -> flush buffer.
    Sends are split into MSS-sized segments if buffer > MSS.
    Socket starts uncorked. Flush any remainder at end.

    Returns: {"sends": [int], "num_sends": int, "total_bytes_sent": int,
              "total_bytes_written": int}
    """
    pass


# =============================================================================
# Exercise 5: Socket Option Recommender
# =============================================================================

def exercise_5_socket_option_recommender(workload: dict) -> dict:
    """
    Recommend socket options for a workload. Input keys: message_size_bytes,
    messages_per_second, latency_requirement_us, is_request_response.

    Rules (first match wins):
    1. latency_req < 1000us -> TCP_NODELAY + TCP_QUICKACK
    2. message_size >= 1460 (MSS) -> default (Nagle fine)
    3. msg_rate > 10000 and not request-response -> TCP_CORK
    4. is_request_response -> TCP_NODELAY
    5. else -> default

    Returns: {"recommended_options": [str], "reasoning": [str],
              "estimated_latency_impact_us": int}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_simulate_nagle(write_sizes: list, mss: int) -> dict:
    sends, buffer, has_unacked = [], 0, False
    for size in write_sizes:
        buffer += size
        if not has_unacked:
            sends.append(min(buffer, mss))
            buffer -= min(buffer, mss)
            has_unacked = True
        else:
            while buffer >= mss:
                sends.append(mss)
                buffer -= mss
                has_unacked = False
        if has_unacked and buffer == 0:
            has_unacked = False
    if buffer > 0:
        sends.append(buffer)
    n_w, n_s = len(write_sizes), len(sends)
    return {"sends": sends, "num_writes": n_w, "num_sends": n_s,
            "coalescing_ratio": n_w / n_s if n_s else 0.0}


def solution_2_nagle_delayed_ack_latency(
    num_small_writes: int, write_size: int, mss: int,
    delayed_ack_timeout_ms: float = 200.0, tcp_nodelay: bool = False,
) -> dict:
    if tcp_nodelay:
        return {"num_writes": num_small_writes, "total_extra_delay_ms": 0.0,
                "avg_delay_per_write_ms": 0.0, "strategy_used": "tcp_nodelay"}
    pairs = num_small_writes // 2
    total = pairs * delayed_ack_timeout_ms
    avg = total / num_small_writes if num_small_writes else 0.0
    return {"num_writes": num_small_writes, "total_extra_delay_ms": total,
            "avg_delay_per_write_ms": avg,
            "strategy_used": "nagle_with_delayed_ack"}


def solution_3_write_strategy_comparison(
    message_sizes: list, mss: int = 1460, header_overhead: int = 54,
) -> dict:
    total_payload = sum(message_sizes)
    n_msg = len(message_sizes)

    def wire_bytes(total_pl, n_pkts):
        full = total_pl // mss
        rem = total_pl % mss
        return full * (mss + header_overhead) + (rem + header_overhead if rem else 0)

    coalesced_pkts = max(1, math.ceil(total_payload / mss))
    nagle_wire = wire_bytes(total_payload, coalesced_pkts)
    nodelay_wire = sum(s + header_overhead for s in message_sizes)
    writev_wire = nagle_wire

    def eff(payload, wire):
        return round(payload / wire * 100, 2) if wire else 0.0

    return {
        "nagle_on": {"num_syscalls": n_msg, "num_packets": coalesced_pkts,
                     "total_bytes_on_wire": nagle_wire,
                     "efficiency_pct": eff(total_payload, nagle_wire)},
        "tcp_nodelay": {"num_syscalls": n_msg, "num_packets": n_msg,
                        "total_bytes_on_wire": nodelay_wire,
                        "efficiency_pct": eff(total_payload, nodelay_wire)},
        "writev": {"num_syscalls": 1, "num_packets": coalesced_pkts,
                   "total_bytes_on_wire": writev_wire,
                   "efficiency_pct": eff(total_payload, writev_wire)},
    }


def solution_4_tcp_cork_simulation(actions: list, mss: int = 1460) -> dict:
    sends, buffer, corked, total_written = [], 0, False, 0

    def flush():
        nonlocal buffer
        while buffer > 0:
            seg = min(buffer, mss)
            sends.append(seg)
            buffer -= seg

    for action, data in actions:
        if action == "cork":
            corked = True
        elif action == "uncork":
            corked = False
            flush()
        elif action == "write":
            buffer += data
            total_written += data
            if not corked:
                flush()
    if buffer > 0:
        flush()
    return {"sends": sends, "num_sends": len(sends),
            "total_bytes_sent": sum(sends), "total_bytes_written": total_written}


def solution_5_socket_option_recommender(workload: dict) -> dict:
    msg_sz = workload["message_size_bytes"]
    msg_rate = workload["messages_per_second"]
    lat_req = workload["latency_requirement_us"]
    is_rr = workload["is_request_response"]

    if lat_req < 1000:
        return {"recommended_options": ["TCP_NODELAY", "TCP_QUICKACK"],
                "reasoning": ["Sub-ms latency: disable Nagle (send-side) and "
                              "delayed ACK (recv-side)"],
                "estimated_latency_impact_us": 0}
    if msg_sz >= 1460:
        return {"recommended_options": ["default"],
                "reasoning": [f"Messages ({msg_sz}B) >= MSS; Nagle sends "
                              "immediately, no extra delay"],
                "estimated_latency_impact_us": 0}
    if msg_rate > 10000 and not is_rr:
        return {"recommended_options": ["TCP_CORK"],
                "reasoning": [f"High rate ({msg_rate}/s) small msgs; cork to "
                              "batch into fewer segments"],
                "estimated_latency_impact_us": 0}
    if is_rr:
        return {"recommended_options": ["TCP_NODELAY"],
                "reasoning": ["Request-response pattern: each msg must send "
                              "immediately to avoid 200ms Nagle+delayed ACK trap"],
                "estimated_latency_impact_us": 0}
    return {"recommended_options": ["default"],
            "reasoning": [f"Moderate rate ({msg_rate}/s), relaxed latency "
                          f"({lat_req}us); Nagle improves throughput"],
            "estimated_latency_impact_us": 200000}


# =============================================================================
# SELF-TEST
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 29 Solutions: Nagle's Algorithm, TCP_NODELAY, Delayed ACK")
    print("=" * 60)

    # -- Quiz --
    QUIZ = [
        {"answer": "b", "explanation": "Nagle buffers small writes until the "
                                       "outstanding ACK arrives or a full MSS accumulates"},
        {"answer": "b", "explanation": "TCP_NODELAY disables Nagle; every write is "
                                       "sent immediately as its own segment"},
        {"answer": "b", "explanation": "The 200ms trap: sender buffers waiting for an "
                                       "ACK while the receiver delays the ACK up to 200ms"},
        {"answer": "b", "explanation": "TCP_CORK holds outgoing data until uncorked, then "
                                       "flushes as optimally few segments"},
        {"answer": "c", "explanation": "HFT mandates TCP_NODELAY because any Nagle buffering "
                                       "delay is unacceptable when races are decided in ns"},
    ]
    print("\n--- Quiz Answers ---")
    for i, q in enumerate(QUIZ, 1):
        print(f"  Q{i}: ({q['answer']}) {q['explanation'][:70]}...")

    # -- Solution 1: Simulate Nagle --
    print("\n--- Solution 1: Simulate Nagle's Algorithm ---")
    r1 = solution_1_simulate_nagle([50] * 10, mss=1460)
    print(f"  10x50B writes: sends={r1['sends']}, ratio={r1['coalescing_ratio']:.2f}")
    assert sum(r1["sends"]) == 500 and r1["num_sends"] == 10

    r1b = solution_1_simulate_nagle([500, 500, 500, 500], mss=1460)
    print(f"  4x500B writes: sends={r1b['sends']}")
    assert sum(r1b["sends"]) == 2000
    print("  PASSED")

    # -- Solution 2: Nagle + Delayed ACK Latency --
    print("\n--- Solution 2: Nagle + Delayed ACK Latency ---")
    r2n = solution_2_nagle_delayed_ack_latency(10, 50, 1460, tcp_nodelay=True)
    assert r2n["total_extra_delay_ms"] == 0.0
    print(f"  TCP_NODELAY (10 writes): {r2n['total_extra_delay_ms']}ms extra")

    r2g = solution_2_nagle_delayed_ack_latency(10, 50, 1460, tcp_nodelay=False)
    assert r2g["total_extra_delay_ms"] == 1000.0  # 5 pairs * 200ms
    print(f"  Nagle ON (10 writes): {r2g['total_extra_delay_ms']}ms extra -- "
          f"the 200ms trap in action!")

    r2o = solution_2_nagle_delayed_ack_latency(7, 50, 1460, tcp_nodelay=False)
    assert r2o["total_extra_delay_ms"] == 600.0  # 3 pairs * 200ms
    print(f"  Nagle ON (7 writes):  {r2o['total_extra_delay_ms']}ms extra")
    print("  PASSED")

    # -- Solution 3: Write Strategy Comparison --
    print("\n--- Solution 3: Write Strategy Comparison ---")
    r3 = solution_3_write_strategy_comparison([50] * 20)  # 20 HFT orders
    print(f"  20x50B order messages:")
    for s, d in r3.items():
        print(f"    {s:12s}: {d['num_packets']:3d} pkts, "
              f"{d['total_bytes_on_wire']:5d}B wire, {d['efficiency_pct']:.1f}%")
    assert r3["nagle_on"]["num_packets"] == 1
    assert r3["tcp_nodelay"]["num_packets"] == 20
    assert r3["writev"]["num_syscalls"] == 1
    assert r3["tcp_nodelay"]["efficiency_pct"] < r3["nagle_on"]["efficiency_pct"]

    r3b = solution_3_write_strategy_comparison([200] * 100)  # market data
    print(f"  100x200B market data updates:")
    for s, d in r3b.items():
        print(f"    {s:12s}: {d['num_packets']:3d} pkts, "
              f"{d['total_bytes_on_wire']:5d}B wire, {d['efficiency_pct']:.1f}%")
    print("  PASSED")

    # -- Solution 4: TCP_CORK Simulation --
    print("\n--- Solution 4: TCP_CORK Simulation ---")
    r4 = solution_4_tcp_cork_simulation([
        ("cork", None), ("write", 200), ("write", 800),
        ("write", 500), ("uncork", None),
    ])
    print(f"  Cork+3 writes+uncork (1500B): sends={r4['sends']}")
    assert r4["sends"] == [1460, 40] and r4["total_bytes_sent"] == 1500

    r4b = solution_4_tcp_cork_simulation([
        ("write", 100), ("cork", None), ("write", 300),
        ("write", 400), ("uncork", None), ("write", 200),
    ])
    print(f"  Mixed cork/uncork: sends={r4b['sends']}")
    assert r4b["sends"] == [100, 700, 200]
    print("  PASSED")

    # -- Solution 5: Socket Option Recommender --
    print("\n--- Solution 5: Socket Option Recommender ---")
    cases = [
        ({"message_size_bytes": 50, "messages_per_second": 5000,
          "latency_requirement_us": 10, "is_request_response": True},
         ["TCP_NODELAY", "TCP_QUICKACK"], "HFT order entry"),
        ({"message_size_bytes": 8000, "messages_per_second": 100,
          "latency_requirement_us": 50000, "is_request_response": False},
         ["default"], "Bulk 8KB msgs"),
        ({"message_size_bytes": 64, "messages_per_second": 50000,
          "latency_requirement_us": 5000, "is_request_response": False},
         ["TCP_CORK"], "Market data feed"),
        ({"message_size_bytes": 128, "messages_per_second": 500,
          "latency_requirement_us": 10000, "is_request_response": True},
         ["TCP_NODELAY"], "RPC req-resp"),
        ({"message_size_bytes": 256, "messages_per_second": 100,
          "latency_requirement_us": 500000, "is_request_response": False},
         ["default"], "General workload"),
    ]
    for wl, expected, label in cases:
        r = solution_5_socket_option_recommender(wl)
        print(f"  {label:20s} -> {r['recommended_options']}")
        assert r["recommended_options"] == expected, f"Failed: {label}"
    print("  PASSED")

    print("\n" + "=" * 60)
    print("All Day 29 solutions executed and verified successfully.")
    print("=" * 60)
