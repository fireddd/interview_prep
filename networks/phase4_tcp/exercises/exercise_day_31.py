"""
Exercise Day 31: TCP Performance Tuning
========================================

Computer Networks for HFT -- Phase 4 TCP

Quiz Questions:

    1. When you call setsockopt() with SO_RCVBUF to request a 64 KB
       receive buffer, what size does the kernel actually allocate on
       Linux?
       (a) Exactly 64 KB as requested
       (b) 128 KB -- the kernel doubles the requested value to account
           for bookkeeping overhead
       (c) 32 KB -- the kernel halves the value to conserve memory
       (d) A random value between 64 KB and the system maximum

    2. What happens to TCP auto-tuning when an application explicitly
       sets SO_RCVBUF via setsockopt()?
       (a) Auto-tuning continues to work but uses the set value as a
           minimum floor
       (b) Auto-tuning is disabled for that socket; the buffer stays
           at the manually set size
       (c) Auto-tuning overrides the manual setting after the first RTT
       (d) The kernel ignores the setsockopt call if auto-tuning is on

    3. A 10 Gbps link has a round-trip time of 0.5 ms. What is the
       Bandwidth-Delay Product (BDP) and the minimum socket buffer
       size needed to saturate the link?
       (a) BDP = 625 KB; buffer must be at least 625 KB
       (b) BDP = 5 MB; buffer must be at least 5 MB
       (c) BDP = 1.25 MB; buffer must be at least 1.25 MB
       (d) BDP = 62.5 KB; buffer must be at least 62.5 KB

    4. How does TCP_CORK differ from TCP_NODELAY in its effect on
       small writes?
       (a) TCP_CORK and TCP_NODELAY are identical -- both disable
           Nagle's algorithm
       (b) TCP_CORK holds all outgoing data until the cork is removed
           or the MSS is filled, while TCP_NODELAY sends each write
           immediately regardless of size
       (c) TCP_CORK only works on UDP sockets, not TCP
       (d) TCP_CORK sends data immediately but adds a cork header for
           reassembly at the receiver

    5. Why must TCP_QUICKACK be re-set after each recv() call?
       (a) The kernel clears the TCP_QUICKACK flag after it is used once
           because the flag is not persistent -- it is a one-shot hint
       (b) recv() internally calls setsockopt to disable TCP_QUICKACK
       (c) TCP_QUICKACK only applies to the SYN segment
       (d) The flag is stored in the receive buffer which is cleared on
           each recv()

    Answers: 1-b, 2-b, 3-a, 4-b, 5-a
"""

import struct
import socket
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# Quiz Data
# =============================================================================

QUIZ = [
    {
        "question": (
            "When you call setsockopt() with SO_RCVBUF to request a 64 KB "
            "receive buffer, what size does the kernel actually allocate on "
            "Linux?"
        ),
        "options": [
            "(a) Exactly 64 KB as requested",
            "(b) 128 KB -- the kernel doubles the requested value to account "
            "for bookkeeping overhead",
            "(c) 32 KB -- the kernel halves the value to conserve memory",
            "(d) A random value between 64 KB and the system maximum",
        ],
        "answer": "b",
        "explanation": (
            "Linux doubles the SO_RCVBUF/SO_SNDBUF value passed to setsockopt "
            "because the kernel uses half of the allocated space for internal "
            "bookkeeping (sk_buff metadata, struct overhead). So requesting "
            "64 KB allocates 128 KB, of which ~64 KB is usable for data."
        ),
    },
    {
        "question": (
            "What happens to TCP auto-tuning when an application explicitly "
            "sets SO_RCVBUF via setsockopt()?"
        ),
        "options": [
            "(a) Auto-tuning continues to work but uses the set value as a "
            "minimum floor",
            "(b) Auto-tuning is disabled for that socket; the buffer stays "
            "at the manually set size",
            "(c) Auto-tuning overrides the manual setting after the first RTT",
            "(d) The kernel ignores the setsockopt call if auto-tuning is on",
        ],
        "answer": "b",
        "explanation": (
            "Calling setsockopt with SO_RCVBUF or SO_SNDBUF sets a flag on "
            "the socket that disables the kernel's automatic buffer tuning. "
            "The buffer remains fixed at the manually set size (doubled by the "
            "kernel). This is why manual buffer sizing should be done carefully "
            "-- it forfeits the kernel's dynamic adjustment."
        ),
    },
    {
        "question": (
            "A 10 Gbps link has a round-trip time of 0.5 ms. What is the "
            "Bandwidth-Delay Product (BDP) and the minimum socket buffer "
            "size needed to saturate the link?"
        ),
        "options": [
            "(a) BDP = 625 KB; buffer must be at least 625 KB",
            "(b) BDP = 5 MB; buffer must be at least 5 MB",
            "(c) BDP = 1.25 MB; buffer must be at least 1.25 MB",
            "(d) BDP = 62.5 KB; buffer must be at least 62.5 KB",
        ],
        "answer": "a",
        "explanation": (
            "BDP = bandwidth * RTT = 10 Gbps * 0.5 ms = 10e9 bits/s * "
            "0.0005 s = 5,000,000 bits = 625,000 bytes = 625 KB. The socket "
            "buffer (SO_RCVBUF) must be at least this large to hold all "
            "in-flight data and keep the pipe full."
        ),
    },
    {
        "question": (
            "How does TCP_CORK differ from TCP_NODELAY in its effect on "
            "small writes?"
        ),
        "options": [
            "(a) TCP_CORK and TCP_NODELAY are identical -- both disable "
            "Nagle's algorithm",
            "(b) TCP_CORK holds all outgoing data until the cork is removed "
            "or the MSS is filled, while TCP_NODELAY sends each write "
            "immediately regardless of size",
            "(c) TCP_CORK only works on UDP sockets, not TCP",
            "(d) TCP_CORK sends data immediately but adds a cork header for "
            "reassembly at the receiver",
        ],
        "answer": "b",
        "explanation": (
            "TCP_NODELAY disables Nagle's algorithm so every write() results "
            "in an immediate send. TCP_CORK is the opposite extreme: it holds "
            "data in the kernel until the application uncorks or enough data "
            "accumulates to fill an MSS. TCP_CORK is useful for batching "
            "multi-part messages (e.g., HTTP header + body) into fewer "
            "segments, reducing per-segment overhead."
        ),
    },
    {
        "question": (
            "Why must TCP_QUICKACK be re-set after each recv() call?"
        ),
        "options": [
            "(a) The kernel clears the TCP_QUICKACK flag after it is used once "
            "because the flag is not persistent -- it is a one-shot hint",
            "(b) recv() internally calls setsockopt to disable TCP_QUICKACK",
            "(c) TCP_QUICKACK only applies to the SYN segment",
            "(d) The flag is stored in the receive buffer which is cleared on "
            "each recv()",
        ],
        "answer": "a",
        "explanation": (
            "TCP_QUICKACK is a non-persistent socket option. Setting it tells "
            "the kernel to send an immediate ACK for the next received segment "
            "rather than using delayed ACKs (typically 40ms delay). After the "
            "ACK is sent, the kernel reverts to delayed ACK mode. For HFT, "
            "you must call setsockopt(TCP_QUICKACK, 1) after every recv() to "
            "ensure the next ACK is also sent immediately."
        ),
    },
]


# =============================================================================
# Exercise 1: Bandwidth-Delay Product Calculator
# =============================================================================

def exercise_1_bdp_calculator(bandwidth_gbps: float,
                              rtt_us: float) -> dict:
    """
    Calculate the Bandwidth-Delay Product (BDP) and recommend buffer sizes
    for a given link.

    BDP = bandwidth * RTT (convert to consistent units).

    The socket buffer should be >= BDP to keep the pipe full. Since the
    kernel doubles the SO_RCVBUF/SO_SNDBUF value, the setsockopt value
    should be ceil(BDP / 2) to get an effective buffer of BDP.

    Args:
        bandwidth_gbps: Link bandwidth in gigabits per second.
        rtt_us: Round-trip time in microseconds.

    Returns:
        dict with:
            "bdp_bits": float -- BDP in bits
            "bdp_bytes": float -- BDP in bytes
            "bdp_kb": float -- BDP in kilobytes (1 KB = 1024 bytes)
            "setsockopt_bytes": int -- value to pass to setsockopt
                                (half of BDP, rounded up, since kernel
                                doubles it)
            "assessment": str -- "sufficient" if BDP <= 4 MB (default max
                          tcp_rmem), else "needs_tuning"
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Kernel Buffer Size Simulator
# =============================================================================

def exercise_2_kernel_buffer_behavior(requested_bytes: int,
                                      tcp_rmem: tuple) -> dict:
    """
    Simulate how the Linux kernel handles a SO_RCVBUF setsockopt request,
    given the system's tcp_rmem parameters.

    tcp_rmem is a tuple of (min_bytes, default_bytes, max_bytes) matching
    the sysctl net.ipv4.tcp_rmem values.

    Kernel behavior:
        1. The kernel doubles the requested value (for bookkeeping).
        2. The effective value is clamped: it cannot exceed 2 * max_bytes
           (since the kernel will not allocate more than tcp_rmem max,
           and even that is doubled internally).
        3. The effective value cannot go below 2 * min_bytes.
        4. Auto-tuning is disabled once setsockopt is called.

    If requested_bytes == 0 (no setsockopt call), auto-tuning is active
    and the effective buffer starts at 2 * default_bytes.

    Args:
        requested_bytes: Value passed to setsockopt SO_RCVBUF, or 0 for
                         no manual setting (auto-tuning active).
        tcp_rmem: Tuple (min_bytes, default_bytes, max_bytes).

    Returns:
        dict with:
            "kernel_allocated": int -- actual bytes allocated by kernel
            "usable_bytes": int -- approximately half of allocated
                            (kernel_allocated // 2)
            "auto_tuning": bool -- True if auto-tuning is active
            "clamped": bool -- True if the value was clamped to min or max
            "effective_vs_requested": str -- "exact", "clamped_up", or
                                     "clamped_down"
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: TCP_CORK Message Batcher
# =============================================================================

def exercise_3_cork_simulator(parts: list, mss: int = 1460) -> dict:
    """
    Simulate TCP_CORK behavior when sending a multi-part message.

    Without TCP_CORK, each part is sent as a separate TCP segment.
    With TCP_CORK, parts are accumulated in the send buffer until either:
        - The cork is removed (uncork), OR
        - The accumulated data reaches or exceeds the MSS.

    When accumulated data >= MSS, send a full MSS-sized segment and keep
    the remainder in the buffer. On uncork, flush whatever remains.

    Args:
        parts: List of byte lengths for each write() call.
        mss: Maximum Segment Size in bytes (default 1460).

    Returns:
        dict with:
            "without_cork": dict with:
                "segments": list of int -- size of each segment sent
                "num_segments": int -- total segments
                "overhead_bytes": int -- num_segments * 54 (TCP+IP+Ethernet
                                  header overhead per segment)
            "with_cork": dict with:
                "segments": list of int -- size of each segment sent
                "num_segments": int -- total segments
                "overhead_bytes": int -- num_segments * 54
            "segments_saved": int -- segments saved by using cork
            "overhead_saved_bytes": int -- header overhead saved
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: HFT Socket Configuration Checklist
# =============================================================================

def exercise_4_hft_socket_config(scenario: dict) -> dict:
    """
    Given a network scenario, produce an HFT socket configuration
    checklist with recommended setsockopt values.

    The scenario dict contains:
        "bandwidth_gbps": float -- link bandwidth
        "rtt_us": float -- round-trip time in microseconds
        "message_pattern": str -- "request_response", "streaming",
                           or "burst"
        "use_kernel_bypass": bool -- whether DPDK/RDMA is used

    Configuration rules:
        1. TCP_NODELAY: Always 1 (disable Nagle) for HFT.
        2. SO_RCVBUF / SO_SNDBUF: Set to max(BDP, 65536), where
           BDP = bandwidth * RTT in bytes. Pass BDP // 2 to setsockopt
           (kernel doubles it).
        3. SO_REUSEADDR: Always 1 for fast restart.
        4. SO_KEEPALIVE: 1 for long-lived connections.
        5. TCP_QUICKACK: 1 for request_response pattern (must re-set
           after each recv).
        6. TCP_CORK: recommended only for "burst" message pattern.
        7. SO_PRIORITY: 6 (high priority) when not using kernel bypass.
        8. If use_kernel_bypass is True, note that most socket options
           are irrelevant (handled by userspace stack).

    Args:
        scenario: dict describing the network setup.

    Returns:
        dict with:
            "options": dict mapping option name (str) to recommended
                       value (int or bool)
            "buffer_size_setsockopt": int -- value for SO_RCVBUF/SO_SNDBUF
            "bdp_bytes": float -- computed BDP
            "notes": list of str -- important notes/warnings
            "kernel_bypass": bool -- echo of input flag
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Sysctl Parameter Analyzer
# =============================================================================

def exercise_5_sysctl_analyzer(params: dict) -> dict:
    """
    Analyze a set of Linux TCP sysctl parameters and assess their
    suitability for HFT workloads.

    The params dict maps sysctl names to their current values:
        "tcp_timestamps": int (0 or 1)
        "tcp_sack": int (0 or 1)
        "tcp_tw_reuse": int (0 or 1)
        "tcp_fin_timeout": int (seconds)
        "tcp_slow_start_after_idle": int (0 or 1)
        "tcp_rmem_max": int (bytes, max of tcp_rmem)
        "tcp_wmem_max": int (bytes, max of tcp_wmem)

    HFT recommendations:
        - tcp_timestamps: 0 preferred (saves 12 bytes per segment), but
          1 is acceptable if PAWS protection is needed for long-lived
          connections. Flag as "warning" if 1.
        - tcp_sack: 1 preferred (faster recovery from sporadic loss).
          Flag as "warning" if 0.
        - tcp_tw_reuse: 1 preferred (allows reuse of TIME_WAIT sockets
          for new connections, critical for fast reconnect).
          Flag as "critical" if 0.
        - tcp_fin_timeout: should be <= 15 seconds (default 60 is too
          long). Flag as "warning" if > 15.
        - tcp_slow_start_after_idle: 0 preferred (prevents cwnd reset
          on idle connections). Flag as "critical" if 1.
        - tcp_rmem_max / tcp_wmem_max: should be >= 4194304 (4 MB) for
          high-bandwidth links. Flag as "warning" if below.

    Args:
        params: dict of sysctl parameter names to values.

    Returns:
        dict with:
            "findings": list of dict, each with:
                "param": str -- parameter name
                "current": value -- current setting
                "recommended": value -- recommended HFT setting
                "status": str -- "ok", "warning", or "critical"
                "reason": str -- explanation
            "overall_score": int -- count of "ok" findings
            "total_checks": int -- total number of checks
            "timestamp_overhead_per_segment": int -- 12 if timestamps
                enabled, else 0
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_bdp_calculator(bandwidth_gbps: float,
                              rtt_us: float) -> dict:
    """Solution for Exercise 1."""
    bandwidth_bps = bandwidth_gbps * 1e9  # bits per second
    rtt_s = rtt_us / 1e6  # seconds

    bdp_bits = bandwidth_bps * rtt_s
    bdp_bytes = bdp_bits / 8.0
    bdp_kb = bdp_bytes / 1024.0

    setsockopt_bytes = int((bdp_bytes + 1) // 2)  # ceil(bdp / 2)

    # Default tcp_rmem max is typically 4 MB on modern Linux
    default_max = 4 * 1024 * 1024
    assessment = "sufficient" if bdp_bytes <= default_max else "needs_tuning"

    return {
        "bdp_bits": bdp_bits,
        "bdp_bytes": bdp_bytes,
        "bdp_kb": bdp_kb,
        "setsockopt_bytes": setsockopt_bytes,
        "assessment": assessment,
    }


def solution_2_kernel_buffer_behavior(requested_bytes: int,
                                      tcp_rmem: tuple) -> dict:
    """Solution for Exercise 2."""
    min_bytes, default_bytes, max_bytes = tcp_rmem

    if requested_bytes == 0:
        # Auto-tuning active, starts at default (kernel doubles it)
        kernel_allocated = 2 * default_bytes
        return {
            "kernel_allocated": kernel_allocated,
            "usable_bytes": kernel_allocated // 2,
            "auto_tuning": True,
            "clamped": False,
            "effective_vs_requested": "exact",
        }

    # Kernel doubles the requested value
    doubled = 2 * requested_bytes
    clamped = False
    effective_vs = "exact"

    # Clamp to kernel limits (doubled min and doubled max)
    floor = 2 * min_bytes
    ceiling = 2 * max_bytes

    if doubled < floor:
        doubled = floor
        clamped = True
        effective_vs = "clamped_up"
    elif doubled > ceiling:
        doubled = ceiling
        clamped = True
        effective_vs = "clamped_down"

    return {
        "kernel_allocated": doubled,
        "usable_bytes": doubled // 2,
        "auto_tuning": False,
        "clamped": clamped,
        "effective_vs_requested": effective_vs,
    }


def solution_3_cork_simulator(parts: list, mss: int = 1460) -> dict:
    """Solution for Exercise 3."""
    header_overhead = 54  # 20 IP + 20 TCP + 14 Ethernet

    # Without cork: each part is its own segment
    without_segments = list(parts)
    without_count = len(without_segments)
    without_overhead = without_count * header_overhead

    # With cork: accumulate until MSS or uncork
    with_segments = []
    buffer = 0

    for part_size in parts:
        buffer += part_size
        while buffer >= mss:
            with_segments.append(mss)
            buffer -= mss

    # Uncork: flush remaining data
    if buffer > 0:
        with_segments.append(buffer)

    with_count = len(with_segments)
    with_overhead = with_count * header_overhead

    return {
        "without_cork": {
            "segments": without_segments,
            "num_segments": without_count,
            "overhead_bytes": without_overhead,
        },
        "with_cork": {
            "segments": with_segments,
            "num_segments": with_count,
            "overhead_bytes": with_overhead,
        },
        "segments_saved": without_count - with_count,
        "overhead_saved_bytes": without_overhead - with_overhead,
    }


def solution_4_hft_socket_config(scenario: dict) -> dict:
    """Solution for Exercise 4."""
    bw = scenario["bandwidth_gbps"]
    rtt_us = scenario["rtt_us"]
    pattern = scenario["message_pattern"]
    bypass = scenario["use_kernel_bypass"]

    # Calculate BDP
    bandwidth_bps = bw * 1e9
    rtt_s = rtt_us / 1e6
    bdp_bytes = bandwidth_bps * rtt_s / 8.0

    buffer_size = max(int(bdp_bytes), 65536)
    setsockopt_val = buffer_size // 2

    options = {
        "TCP_NODELAY": 1,
        "SO_REUSEADDR": 1,
        "SO_KEEPALIVE": 1,
        "SO_RCVBUF": setsockopt_val,
        "SO_SNDBUF": setsockopt_val,
    }

    notes = []

    if pattern == "request_response":
        options["TCP_QUICKACK"] = 1
        notes.append(
            "TCP_QUICKACK must be re-set after every recv() call -- "
            "it is a one-shot hint, not a persistent setting."
        )

    if pattern == "burst":
        options["TCP_CORK"] = 1
        notes.append(
            "TCP_CORK: set to 1 before writing burst, then 0 to flush. "
            "Do not combine with TCP_NODELAY on the same write sequence."
        )
    else:
        options["TCP_CORK"] = 0

    if not bypass:
        options["SO_PRIORITY"] = 6
        notes.append(
            "SO_PRIORITY set to 6 for high scheduling priority in the "
            "kernel network stack."
        )

    if bypass:
        notes.append(
            "Kernel bypass (DPDK/RDMA) active: most socket options are "
            "handled by the userspace network stack. These settings serve "
            "as fallback for any kernel-path connections."
        )

    return {
        "options": options,
        "buffer_size_setsockopt": setsockopt_val,
        "bdp_bytes": bdp_bytes,
        "notes": notes,
        "kernel_bypass": bypass,
    }


def solution_5_sysctl_analyzer(params: dict) -> dict:
    """Solution for Exercise 5."""
    findings = []

    # tcp_timestamps
    val = params.get("tcp_timestamps", 1)
    if val == 0:
        findings.append({
            "param": "tcp_timestamps",
            "current": val,
            "recommended": 0,
            "status": "ok",
            "reason": (
                "Timestamps disabled: saves 12 bytes per TCP segment. "
                "Good for latency-sensitive workloads."
            ),
        })
    else:
        findings.append({
            "param": "tcp_timestamps",
            "current": val,
            "recommended": 0,
            "status": "warning",
            "reason": (
                "Timestamps enabled: adds 12 bytes overhead per segment. "
                "Disable unless PAWS protection is needed for long-lived "
                "connections with sequence number wrap-around."
            ),
        })

    # tcp_sack
    val = params.get("tcp_sack", 1)
    if val == 1:
        findings.append({
            "param": "tcp_sack",
            "current": val,
            "recommended": 1,
            "status": "ok",
            "reason": (
                "SACK enabled: allows selective retransmission of lost "
                "segments rather than retransmitting everything from the "
                "loss point. Improves recovery time."
            ),
        })
    else:
        findings.append({
            "param": "tcp_sack",
            "current": val,
            "recommended": 1,
            "status": "warning",
            "reason": (
                "SACK disabled: loss recovery falls back to go-back-N, "
                "retransmitting already-received segments. Enable SACK "
                "for faster recovery from sporadic losses."
            ),
        })

    # tcp_tw_reuse
    val = params.get("tcp_tw_reuse", 0)
    if val == 1:
        findings.append({
            "param": "tcp_tw_reuse",
            "current": val,
            "recommended": 1,
            "status": "ok",
            "reason": (
                "TIME_WAIT reuse enabled: allows new outgoing connections "
                "to reuse sockets in TIME_WAIT state, enabling fast "
                "reconnect to exchanges."
            ),
        })
    else:
        findings.append({
            "param": "tcp_tw_reuse",
            "current": val,
            "recommended": 1,
            "status": "critical",
            "reason": (
                "TIME_WAIT reuse disabled: after a disconnect, the socket "
                "remains in TIME_WAIT for tcp_fin_timeout seconds, blocking "
                "rapid reconnection. Critical for HFT failover scenarios."
            ),
        })

    # tcp_fin_timeout
    val = params.get("tcp_fin_timeout", 60)
    if val <= 15:
        findings.append({
            "param": "tcp_fin_timeout",
            "current": val,
            "recommended": 10,
            "status": "ok",
            "reason": (
                f"FIN timeout is {val}s (<= 15s). TIME_WAIT sockets are "
                "cleaned up quickly, freeing resources for new connections."
            ),
        })
    else:
        findings.append({
            "param": "tcp_fin_timeout",
            "current": val,
            "recommended": 10,
            "status": "warning",
            "reason": (
                f"FIN timeout is {val}s (> 15s, default is 60s). Sockets "
                "linger in TIME_WAIT too long. Reduce to 10-15s to free "
                "resources faster after connection close."
            ),
        })

    # tcp_slow_start_after_idle
    val = params.get("tcp_slow_start_after_idle", 1)
    if val == 0:
        findings.append({
            "param": "tcp_slow_start_after_idle",
            "current": val,
            "recommended": 0,
            "status": "ok",
            "reason": (
                "Slow start after idle disabled: cwnd is preserved during "
                "idle periods. The connection can immediately send at full "
                "throughput when traffic resumes."
            ),
        })
    else:
        findings.append({
            "param": "tcp_slow_start_after_idle",
            "current": val,
            "recommended": 0,
            "status": "critical",
            "reason": (
                "Slow start after idle enabled: cwnd resets to initial "
                "window after an idle period (default ~1s). This causes "
                "latency spikes when trading resumes after quiet periods. "
                "Critical to disable for HFT."
            ),
        })

    # tcp_rmem_max
    val = params.get("tcp_rmem_max", 212992)
    threshold = 4 * 1024 * 1024  # 4 MB
    if val >= threshold:
        findings.append({
            "param": "tcp_rmem_max",
            "current": val,
            "recommended": threshold,
            "status": "ok",
            "reason": (
                f"Max receive buffer {val} bytes >= 4 MB. Sufficient for "
                "high-bandwidth links."
            ),
        })
    else:
        findings.append({
            "param": "tcp_rmem_max",
            "current": val,
            "recommended": threshold,
            "status": "warning",
            "reason": (
                f"Max receive buffer {val} bytes < 4 MB. May be too small "
                "for high-bandwidth links. Increase tcp_rmem max to at "
                "least 4 MB."
            ),
        })

    # tcp_wmem_max
    val = params.get("tcp_wmem_max", 212992)
    if val >= threshold:
        findings.append({
            "param": "tcp_wmem_max",
            "current": val,
            "recommended": threshold,
            "status": "ok",
            "reason": (
                f"Max send buffer {val} bytes >= 4 MB. Sufficient for "
                "high-bandwidth links."
            ),
        })
    else:
        findings.append({
            "param": "tcp_wmem_max",
            "current": val,
            "recommended": threshold,
            "status": "warning",
            "reason": (
                f"Max send buffer {val} bytes < 4 MB. May be too small "
                "for high-bandwidth links. Increase tcp_wmem max to at "
                "least 4 MB."
            ),
        })

    ok_count = sum(1 for f in findings if f["status"] == "ok")
    ts_overhead = 12 if params.get("tcp_timestamps", 1) == 1 else 0

    return {
        "findings": findings,
        "overall_score": ok_count,
        "total_checks": len(findings),
        "timestamp_overhead_per_segment": ts_overhead,
    }


# =============================================================================
# SELF-TEST
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 31 Solutions: TCP Performance Tuning")
    print("=" * 60)

    # -- Quiz --
    print("\n--- Quiz Answers ---")
    for i, q in enumerate(QUIZ, 1):
        print(f"  Q{i}: ({q['answer']}) {q['explanation'][:70]}...")

    # -- Solution 1: BDP Calculator --
    print("\n--- Solution 1: BDP Calculator ---")
    # 10 Gbps, 500 us RTT
    r1 = solution_1_bdp_calculator(bandwidth_gbps=10.0, rtt_us=500.0)
    print(f"  10 Gbps, 500 us RTT:")
    print(f"    BDP = {r1['bdp_bytes']:.0f} bytes ({r1['bdp_kb']:.1f} KB)")
    print(f"    setsockopt value = {r1['setsockopt_bytes']} bytes")
    print(f"    Assessment: {r1['assessment']}")
    assert r1["bdp_bits"] == 5_000_000.0, (
        "10 Gbps * 500 us = 5,000,000 bits"
    )
    assert r1["bdp_bytes"] == 625_000.0, (
        "5,000,000 bits / 8 = 625,000 bytes"
    )
    assert r1["assessment"] == "sufficient", (
        "625 KB < 4 MB default max"
    )

    # 100 Gbps, 10 ms RTT -- should need tuning
    r1b = solution_1_bdp_calculator(bandwidth_gbps=100.0, rtt_us=10_000.0)
    print(f"  100 Gbps, 10 ms RTT:")
    print(f"    BDP = {r1b['bdp_bytes']:.0f} bytes ({r1b['bdp_kb']:.1f} KB)")
    print(f"    Assessment: {r1b['assessment']}")
    assert r1b["assessment"] == "needs_tuning", (
        "125 MB BDP far exceeds 4 MB default max"
    )
    print("  BDP calculator assertions passed.")

    # -- Solution 2: Kernel Buffer Behavior --
    print("\n--- Solution 2: Kernel Buffer Behavior ---")
    tcp_rmem = (4096, 131072, 6291456)  # (4K, 128K, 6M)

    # Normal request
    r2 = solution_2_kernel_buffer_behavior(65536, tcp_rmem)
    print(f"  Requested 64 KB:")
    print(f"    Kernel allocated: {r2['kernel_allocated']} bytes")
    print(f"    Usable: {r2['usable_bytes']} bytes")
    print(f"    Auto-tuning: {r2['auto_tuning']}")
    assert r2["kernel_allocated"] == 131072, "Kernel doubles: 65536 * 2"
    assert r2["auto_tuning"] is False, "Manual set disables auto-tuning"
    assert r2["clamped"] is False, "Within limits, no clamping"

    # Request too large
    r2b = solution_2_kernel_buffer_behavior(10_000_000, tcp_rmem)
    print(f"  Requested 10 MB (exceeds max):")
    print(f"    Kernel allocated: {r2b['kernel_allocated']} bytes")
    print(f"    Clamped: {r2b['clamped']}")
    assert r2b["clamped"] is True, "Should be clamped down"
    assert r2b["effective_vs_requested"] == "clamped_down"
    assert r2b["kernel_allocated"] == 2 * 6291456, (
        "Clamped to 2 * max_bytes"
    )

    # Auto-tuning (no setsockopt)
    r2c = solution_2_kernel_buffer_behavior(0, tcp_rmem)
    print(f"  No setsockopt (auto-tuning):")
    print(f"    Kernel allocated: {r2c['kernel_allocated']} bytes")
    print(f"    Auto-tuning: {r2c['auto_tuning']}")
    assert r2c["auto_tuning"] is True
    assert r2c["kernel_allocated"] == 2 * 131072
    print("  Kernel buffer assertions passed.")

    # -- Solution 3: TCP_CORK Simulator --
    print("\n--- Solution 3: TCP_CORK Message Batcher ---")
    parts = [100, 200, 300, 50, 800, 150, 60]
    r3 = solution_3_cork_simulator(parts, mss=1460)
    print(f"  Parts: {parts}")
    print(f"  Without cork: {r3['without_cork']['num_segments']} segments")
    print(f"    Segments: {r3['without_cork']['segments']}")
    print(f"  With cork:    {r3['with_cork']['num_segments']} segments")
    print(f"    Segments: {r3['with_cork']['segments']}")
    print(f"  Segments saved: {r3['segments_saved']}")
    print(f"  Overhead saved: {r3['overhead_saved_bytes']} bytes")
    assert r3["without_cork"]["num_segments"] == 7, (
        "Without cork: one segment per write"
    )
    total_data = sum(parts)
    assert sum(r3["with_cork"]["segments"]) == total_data, (
        "Cork must not lose data"
    )
    assert r3["segments_saved"] > 0, "Cork should reduce segment count"
    print("  TCP_CORK simulator assertions passed.")

    # -- Solution 4: HFT Socket Config --
    print("\n--- Solution 4: HFT Socket Configuration ---")
    scenario = {
        "bandwidth_gbps": 10.0,
        "rtt_us": 100.0,
        "message_pattern": "request_response",
        "use_kernel_bypass": False,
    }
    r4 = solution_4_hft_socket_config(scenario)
    print(f"  Scenario: 10 Gbps, 100 us, request/response")
    print(f"  Options: {r4['options']}")
    print(f"  BDP: {r4['bdp_bytes']:.0f} bytes")
    print(f"  Notes:")
    for note in r4["notes"]:
        print(f"    - {note[:70]}...")
    assert r4["options"]["TCP_NODELAY"] == 1, "HFT must disable Nagle"
    assert r4["options"]["SO_REUSEADDR"] == 1, "HFT must enable REUSEADDR"
    assert r4["options"]["TCP_QUICKACK"] == 1, (
        "Request/response needs QUICKACK"
    )
    assert r4["options"]["TCP_CORK"] == 0, (
        "CORK not for request/response"
    )
    print("  HFT socket config assertions passed.")

    # -- Solution 5: Sysctl Analyzer --
    print("\n--- Solution 5: Sysctl Parameter Analyzer ---")
    # Bad config (typical defaults)
    bad_params = {
        "tcp_timestamps": 1,
        "tcp_sack": 1,
        "tcp_tw_reuse": 0,
        "tcp_fin_timeout": 60,
        "tcp_slow_start_after_idle": 1,
        "tcp_rmem_max": 212992,
        "tcp_wmem_max": 212992,
    }
    r5 = solution_5_sysctl_analyzer(bad_params)
    print(f"  Default (bad) config: {r5['overall_score']}/{r5['total_checks']} ok")
    print(f"  Timestamp overhead: {r5['timestamp_overhead_per_segment']} bytes/seg")
    for f in r5["findings"]:
        print(f"    [{f['status']:>8s}] {f['param']}: {f['current']} "
              f"(rec: {f['recommended']})")
    assert r5["timestamp_overhead_per_segment"] == 12, (
        "Timestamps enabled = 12 bytes overhead"
    )
    critical_count = sum(
        1 for f in r5["findings"] if f["status"] == "critical"
    )
    assert critical_count >= 2, (
        "Default config should have at least 2 critical findings "
        "(tcp_tw_reuse=0, tcp_slow_start_after_idle=1)"
    )

    # Good HFT config
    good_params = {
        "tcp_timestamps": 0,
        "tcp_sack": 1,
        "tcp_tw_reuse": 1,
        "tcp_fin_timeout": 10,
        "tcp_slow_start_after_idle": 0,
        "tcp_rmem_max": 16777216,
        "tcp_wmem_max": 16777216,
    }
    r5b = solution_5_sysctl_analyzer(good_params)
    print(f"\n  Tuned (good) config: {r5b['overall_score']}/{r5b['total_checks']} ok")
    assert r5b["overall_score"] == r5b["total_checks"], (
        "All HFT-tuned params should be ok"
    )
    assert r5b["timestamp_overhead_per_segment"] == 0, (
        "Timestamps disabled = 0 bytes overhead"
    )
    print("  Sysctl analyzer assertions passed.")

    print("\n" + "=" * 60)
    print("All Day 31 solutions executed and verified successfully.")
    print("=" * 60)
