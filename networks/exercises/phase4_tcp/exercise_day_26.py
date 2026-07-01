"""
Exercise Day 26: Flow Control (TCP)
====================================

Computer Networks for HFT -- Phase 4 TCP

Quiz Questions:

    1. In TCP sliding window flow control, what determines the maximum
       amount of unacknowledged data the sender can have in flight?
       (a) The sender's transmit buffer size alone
       (b) The minimum of the receiver's advertised window and the
           congestion window
       (c) The maximum segment size (MSS) multiplied by the RTT
       (d) The bandwidth-delay product divided by the MSS

    2. What happens when a TCP receiver advertises a window size of zero?
       (a) The connection is immediately reset
       (b) The sender must close the connection gracefully
       (c) The sender stops transmitting data and starts sending
           periodic zero window probes to detect when the window reopens
       (d) The sender switches to UDP for the remainder of the transfer

    3. What is Silly Window Syndrome (SWS)?
       (a) A bug where TCP windows grow without bound
       (b) A condition where small window advertisements cause
           inefficient transfers of tiny segments
       (c) A vulnerability that allows window size manipulation attacks
       (d) A timeout that occurs when the window scale factor is wrong

    4. What is the Bandwidth-Delay Product (BDP) and why does it matter
       for TCP flow control?
       (a) BDP = bandwidth / RTT; it sets the minimum retransmission timer
       (b) BDP = bandwidth * RTT; it represents the optimal amount of
           data in flight to fully utilize the link
       (c) BDP = bandwidth * MSS; it determines the congestion window
       (d) BDP = RTT / bandwidth; it calculates the optimal window scale

    5. TCP window scaling (RFC 7323) extends the 16-bit window field.
       What is the maximum window size achievable with window scaling?
       (a) 256 KB (scale factor 2)
       (b) 1 GB (scale factor 14)
       (c) 64 KB (no scaling needed)
       (d) 16 MB (scale factor 8)

    Answers: 1-b, 2-c, 3-b, 4-b, 5-b


QUIZ_QUESTIONS list and EXERCISES follow below.
"""

import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# QUIZ QUESTIONS
# =============================================================================

QUIZ_QUESTIONS = [
    {
        "question": (
            "In TCP sliding window flow control, what determines the maximum "
            "amount of unacknowledged data the sender can have in flight?"
        ),
        "options": {
            "a": "The sender's transmit buffer size alone",
            "b": (
                "The minimum of the receiver's advertised window and the "
                "congestion window"
            ),
            "c": "The maximum segment size (MSS) multiplied by the RTT",
            "d": "The bandwidth-delay product divided by the MSS",
        },
        "answer": "b",
        "explanation": (
            "TCP limits in-flight data to min(rwnd, cwnd). The receiver's "
            "advertised window (rwnd) prevents overwhelming the receiver, "
            "while the congestion window (cwnd) prevents overwhelming the "
            "network. The sender may transmit up to the minimum of these two."
        ),
    },
    {
        "question": (
            "What happens when a TCP receiver advertises a window size of zero?"
        ),
        "options": {
            "a": "The connection is immediately reset",
            "b": "The sender must close the connection gracefully",
            "c": (
                "The sender stops transmitting data and starts sending "
                "periodic zero window probes to detect when the window reopens"
            ),
            "d": "The sender switches to UDP for the remainder of the transfer",
        },
        "answer": "c",
        "explanation": (
            "A zero window means the receiver's buffer is full. The sender "
            "enters persist mode, sending periodic 1-byte probe segments "
            "to elicit a fresh window update. This prevents deadlock where "
            "a window update ACK is lost and both sides wait indefinitely."
        ),
    },
    {
        "question": "What is Silly Window Syndrome (SWS)?",
        "options": {
            "a": "A bug where TCP windows grow without bound",
            "b": (
                "A condition where small window advertisements cause "
                "inefficient transfers of tiny segments"
            ),
            "c": (
                "A vulnerability that allows window size manipulation attacks"
            ),
            "d": (
                "A timeout that occurs when the window scale factor is wrong"
            ),
        },
        "answer": "b",
        "explanation": (
            "SWS occurs when the receiver advertises a tiny window (e.g. a "
            "few bytes) after freeing a small amount of buffer. The sender "
            "then transmits tiny segments with disproportionate header "
            "overhead. Nagle's algorithm (sender side) and Clark's solution "
            "(receiver side) mitigate this problem."
        ),
    },
    {
        "question": (
            "What is the Bandwidth-Delay Product (BDP) and why does it "
            "matter for TCP flow control?"
        ),
        "options": {
            "a": (
                "BDP = bandwidth / RTT; it sets the minimum retransmission "
                "timer"
            ),
            "b": (
                "BDP = bandwidth * RTT; it represents the optimal amount of "
                "data in flight to fully utilize the link"
            ),
            "c": (
                "BDP = bandwidth * MSS; it determines the congestion window"
            ),
            "d": (
                "BDP = RTT / bandwidth; it calculates the optimal window scale"
            ),
        },
        "answer": "b",
        "explanation": (
            "BDP = bandwidth * RTT gives the volume of data that can be "
            "'in the pipe' at any instant. For full link utilization, the "
            "TCP window must be at least as large as the BDP. In HFT, "
            "low-latency links have small BDPs, but high-bandwidth feeds "
            "can still require large buffers to avoid underutilization."
        ),
    },
    {
        "question": (
            "TCP window scaling (RFC 7323) extends the 16-bit window field. "
            "What is the maximum window size achievable with window scaling?"
        ),
        "options": {
            "a": "256 KB (scale factor 2)",
            "b": "1 GB (scale factor 14)",
            "c": "64 KB (no scaling needed)",
            "d": "16 MB (scale factor 8)",
        },
        "answer": "b",
        "explanation": (
            "The window scale option allows a shift count of 0-14. The "
            "maximum window is 65535 * 2^14 = 1,073,725,440 bytes, which "
            "is just under 1 GB. This is essential for long fat networks "
            "(LFNs) where BDP exceeds the original 64 KB limit."
        ),
    },
]


# =============================================================================
# Exercise 1: Sliding Window Tracker
# =============================================================================

class SlidingWindowTracker:
    """
    Track the sender-side sliding window state for a TCP connection.

    The sliding window divides the sequence number space into regions:
        [already acked] [sent but unacked] [usable window] [not yet usable]
                        ^                  ^                ^
                    send_base         next_seq_num    send_base + effective_window

    Attributes to track:
        send_base      -- the oldest unacknowledged sequence number
        next_seq_num   -- the next sequence number to be sent
        adv_window     -- the receiver's last advertised window size (bytes)
    """

    def __init__(self, initial_seq: int = 0, initial_window: int = 65535):
        """
        Args:
            initial_seq: starting sequence number
            initial_window: initial advertised window from receiver (bytes)
        """
        # TODO: Initialize send_base, next_seq_num, adv_window
        pass

    def send(self, nbytes: int) -> bool:
        """
        Attempt to send nbytes of data.

        Returns True and advances next_seq_num if nbytes <= usable window.
        Returns False (without changing state) if there is not enough
        usable window to send the data.
        """
        # TODO: Implement
        pass

    def ack(self, ack_num: int) -> int:
        """
        Process a cumulative ACK.

        The ack_num indicates the next byte the receiver expects.
        Advances send_base to ack_num if ack_num > send_base and
        ack_num <= next_seq_num (cannot ACK data not yet sent).

        Returns the number of newly acknowledged bytes, or 0 if the
        ACK is invalid or a duplicate.
        """
        # TODO: Implement
        pass

    def update_window(self, new_window: int) -> None:
        """Update the advertised window size."""
        # TODO: Implement
        pass

    def get_usable_window(self) -> int:
        """
        Return the usable (remaining) send window.

        usable = adv_window - (next_seq_num - send_base)

        The result is clamped to zero (never negative).
        """
        # TODO: Implement
        pass

    def bytes_in_flight(self) -> int:
        """Return the number of sent but unacknowledged bytes."""
        # TODO: Implement
        pass


# =============================================================================
# Exercise 2: Effective Window Calculation
# =============================================================================

def calculate_effective_window(
    adv_window: int, cwnd: int, unacked_bytes: int
) -> int:
    """
    Calculate the effective send window for TCP.

    The effective window is:
        max(0, min(adv_window, cwnd) - unacked_bytes)

    This reflects how TCP limits in-flight data to the smaller of
    the receiver's capacity (adv_window) and the network's estimated
    capacity (cwnd), minus what is already in flight.

    Args:
        adv_window: receiver's advertised window (bytes)
        cwnd: congestion window (bytes)
        unacked_bytes: bytes currently sent but not yet acknowledged

    Returns:
        The number of additional bytes the sender is allowed to transmit.
        Always >= 0.
    """
    # TODO: Implement
    pass


# =============================================================================
# Exercise 3: Bandwidth-Delay Product (BDP) Calculation
# =============================================================================

def calculate_bdp(bandwidth: float, bandwidth_unit: str, rtt_ms: float) -> dict:
    """
    Compute the Bandwidth-Delay Product and related metrics.

    Args:
        bandwidth: numeric bandwidth value
        bandwidth_unit: one of "bps", "kbps", "mbps", "gbps"
        rtt_ms: round-trip time in milliseconds

    Returns:
        A dict with keys:
            "bdp_bits": float    -- BDP in bits
            "bdp_bytes": float   -- BDP in bytes (bits / 8)
            "optimal_window": int -- ceiling of bdp_bytes (minimum TCP
                                     window to fully utilize the link)
            "throughput_if_window": float
                -- maximum achievable throughput in bytes/sec if the
                   TCP window equals optimal_window. Calculated as
                   optimal_window / (rtt_ms / 1000).

    Unit conversions:
        bps  -> multiply by 1
        kbps -> multiply by 1_000
        mbps -> multiply by 1_000_000
        gbps -> multiply by 1_000_000_000

    Raises:
        ValueError if bandwidth_unit is not recognized or rtt_ms <= 0.
    """
    # TODO: Implement
    pass


# =============================================================================
# Exercise 4: Zero Window Detection and Probe Timer
# =============================================================================

def detect_zero_window(window_updates: list) -> dict:
    """
    Analyze a sequence of window updates to detect zero-window events.

    Args:
        window_updates: list of tuples (timestamp_ms, window_size)
            Sorted by timestamp in ascending order.
            Example: [(0, 65535), (100, 32000), (200, 0), (500, 0),
                      (800, 16000), (1000, 0), (1200, 4000)]

    Returns:
        A dict with keys:
            "zero_window_events": list of dicts, each with:
                "start_ms": float  -- timestamp when window went to zero
                "end_ms": float    -- timestamp when window became nonzero
                                      (or None if still zero at end of trace)
                "duration_ms": float -- end - start (or None if still zero)
            "total_stall_ms": float
                -- sum of all completed zero-window durations
            "stall_fraction": float
                -- total_stall_ms / total_trace_duration (0.0 if trace
                   has fewer than 2 entries). total_trace_duration is
                   last timestamp minus first timestamp.
            "probe_intervals": list of float
                -- for each zero-window event, the recommended probe
                   interval in ms. Use exponential backoff starting at
                   the initial RTO estimate (use 200 ms as default).
                   Each subsequent probe doubles: 200, 400, 800, ...
                   capped at 60000 ms. Return one value per event
                   representing the initial probe interval (always 200).

    If there are no zero-window events, return empty lists and zero totals.
    """
    # TODO: Implement
    pass


# =============================================================================
# Exercise 5: Window Scaling Computation
# =============================================================================

def compute_window_scale(
    raw_window: int, scale_factor: int
) -> int:
    """
    Compute the actual TCP window size from the 16-bit header field
    and the negotiated window scale factor.

    actual_window = raw_window << scale_factor
    (equivalent to raw_window * 2^scale_factor)

    Args:
        raw_window: the 16-bit window value from the TCP header (0-65535)
        scale_factor: the negotiated shift count (0-14)

    Returns:
        The actual window size in bytes.

    Raises:
        ValueError if raw_window not in [0, 65535] or
                   scale_factor not in [0, 14].
    """
    # TODO: Implement
    pass


def required_scale_factor(target_window: int) -> dict:
    """
    Determine the minimum window scale factor needed to represent
    a target window size.

    The TCP window header field is 16 bits (max 65535). With a scale
    factor s, the maximum representable window is 65535 << s.

    Args:
        target_window: desired window size in bytes

    Returns:
        A dict with keys:
            "scale_factor": int  -- minimum s in [0, 14] such that
                                    65535 << s >= target_window
            "max_window": int    -- 65535 << scale_factor (the maximum
                                    window achievable with this factor)
            "achievable": bool   -- True if target_window <= 65535 << 14,
                                    False otherwise (target too large)

    If the target is not achievable, scale_factor should be 14 and
    achievable should be False.
    """
    # TODO: Implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class SolutionSlidingWindowTracker:
    """Solution for Exercise 1."""

    def __init__(self, initial_seq: int = 0, initial_window: int = 65535):
        self.send_base = initial_seq
        self.next_seq_num = initial_seq
        self.adv_window = initial_window

    def send(self, nbytes: int) -> bool:
        if nbytes <= self.get_usable_window():
            self.next_seq_num += nbytes
            return True
        return False

    def ack(self, ack_num: int) -> int:
        if ack_num > self.send_base and ack_num <= self.next_seq_num:
            newly_acked = ack_num - self.send_base
            self.send_base = ack_num
            return newly_acked
        return 0

    def update_window(self, new_window: int) -> None:
        self.adv_window = new_window

    def get_usable_window(self) -> int:
        return max(0, self.adv_window - (self.next_seq_num - self.send_base))

    def bytes_in_flight(self) -> int:
        return self.next_seq_num - self.send_base


def solution_calculate_effective_window(
    adv_window: int, cwnd: int, unacked_bytes: int
) -> int:
    """Solution for Exercise 2."""
    return max(0, min(adv_window, cwnd) - unacked_bytes)


def solution_calculate_bdp(
    bandwidth: float, bandwidth_unit: str, rtt_ms: float
) -> dict:
    """Solution for Exercise 3."""
    unit_multipliers = {
        "bps": 1,
        "kbps": 1_000,
        "mbps": 1_000_000,
        "gbps": 1_000_000_000,
    }
    if bandwidth_unit not in unit_multipliers:
        raise ValueError(f"Unknown bandwidth unit: {bandwidth_unit}")
    if rtt_ms <= 0:
        raise ValueError(f"RTT must be positive, got {rtt_ms}")

    bps = bandwidth * unit_multipliers[bandwidth_unit]
    rtt_sec = rtt_ms / 1000.0
    bdp_bits = bps * rtt_sec
    bdp_bytes = bdp_bits / 8.0
    optimal_window = math.ceil(bdp_bytes)
    throughput = optimal_window / rtt_sec

    return {
        "bdp_bits": bdp_bits,
        "bdp_bytes": bdp_bytes,
        "optimal_window": optimal_window,
        "throughput_if_window": throughput,
    }


def solution_detect_zero_window(window_updates: list) -> dict:
    """Solution for Exercise 4."""
    events = []
    total_stall = 0.0
    in_zero = False
    zero_start = None

    for ts, win in window_updates:
        if win == 0 and not in_zero:
            in_zero = True
            zero_start = ts
        elif win > 0 and in_zero:
            duration = ts - zero_start
            events.append({
                "start_ms": zero_start,
                "end_ms": ts,
                "duration_ms": duration,
            })
            total_stall += duration
            in_zero = False
            zero_start = None

    if in_zero:
        events.append({
            "start_ms": zero_start,
            "end_ms": None,
            "duration_ms": None,
        })

    if len(window_updates) >= 2:
        trace_duration = window_updates[-1][0] - window_updates[0][0]
        stall_fraction = total_stall / trace_duration if trace_duration > 0 else 0.0
    else:
        stall_fraction = 0.0

    probe_intervals = [200.0 for _ in events]

    return {
        "zero_window_events": events,
        "total_stall_ms": total_stall,
        "stall_fraction": stall_fraction,
        "probe_intervals": probe_intervals,
    }


def solution_compute_window_scale(raw_window: int, scale_factor: int) -> int:
    """Solution for Exercise 5a."""
    if not (0 <= raw_window <= 65535):
        raise ValueError(f"raw_window must be in [0, 65535], got {raw_window}")
    if not (0 <= scale_factor <= 14):
        raise ValueError(
            f"scale_factor must be in [0, 14], got {scale_factor}"
        )
    return raw_window << scale_factor


def solution_required_scale_factor(target_window: int) -> dict:
    """Solution for Exercise 5b."""
    max_possible = 65535 << 14
    if target_window > max_possible:
        return {
            "scale_factor": 14,
            "max_window": max_possible,
            "achievable": False,
        }
    for s in range(15):
        max_win = 65535 << s
        if max_win >= target_window:
            return {
                "scale_factor": s,
                "max_window": max_win,
                "achievable": True,
            }
    # Should not reach here given the check above
    return {
        "scale_factor": 14,
        "max_window": max_possible,
        "achievable": False,
    }


# =============================================================================
# SELF-TEST
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 26 Self-Test: Flow Control (TCP)")
    print("=" * 60)

    # ---- Quiz ----
    print("\n--- Quiz Questions ---")
    for i, q in enumerate(QUIZ_QUESTIONS, 1):
        print(f"\n  Q{i}: {q['question']}")
        for key, val in q["options"].items():
            marker = " >>>" if key == q["answer"] else "    "
            print(f"  {marker} ({key}) {val}")
        print(f"    Explanation: {q['explanation']}")
    print("\n  Quiz review complete.")

    # ---- Solution 1: Sliding Window Tracker ----
    print("\n--- Solution 1: Sliding Window Tracker ---")
    sw = SolutionSlidingWindowTracker(initial_seq=1000, initial_window=5000)
    assert sw.bytes_in_flight() == 0
    assert sw.get_usable_window() == 5000

    # Send 2000 bytes
    assert sw.send(2000) is True
    assert sw.bytes_in_flight() == 2000
    assert sw.get_usable_window() == 3000
    print(f"  After send(2000): in_flight={sw.bytes_in_flight()}, "
          f"usable={sw.get_usable_window()}")

    # Send another 2000
    assert sw.send(2000) is True
    assert sw.bytes_in_flight() == 4000
    assert sw.get_usable_window() == 1000
    print(f"  After send(2000): in_flight={sw.bytes_in_flight()}, "
          f"usable={sw.get_usable_window()}")

    # Try to send more than usable window
    assert sw.send(2000) is False
    assert sw.bytes_in_flight() == 4000  # unchanged
    print(f"  send(2000) rejected: usable={sw.get_usable_window()}")

    # ACK first 1500 bytes
    acked = sw.ack(2500)
    assert acked == 1500
    assert sw.bytes_in_flight() == 2500
    assert sw.get_usable_window() == 2500
    print(f"  After ack(2500): acked={acked}, in_flight={sw.bytes_in_flight()}, "
          f"usable={sw.get_usable_window()}")

    # Duplicate ACK (same ack_num)
    assert sw.ack(2500) == 0
    print("  Duplicate ACK correctly returned 0")

    # Invalid ACK (beyond next_seq_num)
    assert sw.ack(99999) == 0
    print("  Out-of-range ACK correctly returned 0")

    # Update window
    sw.update_window(10000)
    assert sw.get_usable_window() == 7500
    print(f"  After update_window(10000): usable={sw.get_usable_window()}")

    # Zero window
    sw.update_window(0)
    assert sw.get_usable_window() == 0
    assert sw.send(1) is False
    print("  Zero window correctly blocks send")

    print("  All sliding window assertions passed.")

    # ---- Solution 2: Effective Window Calculation ----
    print("\n--- Solution 2: Effective Window Calculation ---")

    # Normal case: cwnd < adv_window
    ew = solution_calculate_effective_window(
        adv_window=65535, cwnd=20000, unacked_bytes=5000
    )
    assert ew == 15000, f"Expected 15000, got {ew}"
    print(f"  rwnd=65535, cwnd=20000, unacked=5000 -> effective={ew}")

    # adv_window < cwnd
    ew = solution_calculate_effective_window(
        adv_window=8000, cwnd=20000, unacked_bytes=5000
    )
    assert ew == 3000, f"Expected 3000, got {ew}"
    print(f"  rwnd=8000, cwnd=20000, unacked=5000 -> effective={ew}")

    # Fully utilized (unacked == min window)
    ew = solution_calculate_effective_window(
        adv_window=10000, cwnd=10000, unacked_bytes=10000
    )
    assert ew == 0, f"Expected 0, got {ew}"
    print(f"  rwnd=10000, cwnd=10000, unacked=10000 -> effective={ew}")

    # Over-utilized (should clamp to 0)
    ew = solution_calculate_effective_window(
        adv_window=5000, cwnd=3000, unacked_bytes=4000
    )
    assert ew == 0, f"Expected 0, got {ew}"
    print(f"  rwnd=5000, cwnd=3000, unacked=4000 -> effective={ew}")

    # Zero congestion window
    ew = solution_calculate_effective_window(
        adv_window=65535, cwnd=0, unacked_bytes=0
    )
    assert ew == 0
    print(f"  rwnd=65535, cwnd=0, unacked=0 -> effective={ew}")

    print("  All effective window assertions passed.")

    # ---- Solution 3: BDP Calculation ----
    print("\n--- Solution 3: BDP Calculation ---")

    # 10 Gbps link, 0.5 ms RTT (typical HFT co-located)
    bdp = solution_calculate_bdp(10, "gbps", 0.5)
    assert bdp["bdp_bits"] == 5_000_000.0
    assert bdp["bdp_bytes"] == 625_000.0
    assert bdp["optimal_window"] == 625_000
    print(f"  10 Gbps, 0.5ms RTT: BDP={bdp['bdp_bytes']:.0f} bytes, "
          f"window={bdp['optimal_window']}")

    # 1 Gbps link, 20 ms RTT (cross-country)
    bdp = solution_calculate_bdp(1, "gbps", 20)
    assert bdp["bdp_bytes"] == 2_500_000.0
    print(f"  1 Gbps, 20ms RTT: BDP={bdp['bdp_bytes']:.0f} bytes, "
          f"window={bdp['optimal_window']}")

    # 100 Mbps, 50 ms RTT
    bdp = solution_calculate_bdp(100, "mbps", 50)
    assert bdp["bdp_bytes"] == 625_000.0
    print(f"  100 Mbps, 50ms RTT: BDP={bdp['bdp_bytes']:.0f} bytes")

    # Throughput check
    bdp = solution_calculate_bdp(1, "gbps", 10)
    expected_throughput = bdp["optimal_window"] / 0.01
    assert abs(bdp["throughput_if_window"] - expected_throughput) < 1.0
    print(f"  1 Gbps, 10ms RTT: throughput={bdp['throughput_if_window']:.0f} B/s")

    # Error cases
    try:
        solution_calculate_bdp(1, "tbps", 10)
        assert False, "Should raise ValueError for unknown unit"
    except ValueError:
        print("  Unknown unit correctly rejected")

    try:
        solution_calculate_bdp(1, "gbps", 0)
        assert False, "Should raise ValueError for rtt_ms <= 0"
    except ValueError:
        print("  Zero RTT correctly rejected")

    print("  All BDP assertions passed.")

    # ---- Solution 4: Zero Window Detection ----
    print("\n--- Solution 4: Zero Window Detection ---")

    updates = [
        (0, 65535),
        (100, 32000),
        (200, 0),       # zero window starts
        (500, 0),        # still zero
        (800, 16000),    # window reopens (duration 600 ms)
        (1000, 0),       # zero window starts again
        (1200, 4000),    # window reopens (duration 200 ms)
    ]
    result = solution_detect_zero_window(updates)
    assert len(result["zero_window_events"]) == 2
    ev0 = result["zero_window_events"][0]
    assert ev0["start_ms"] == 200
    assert ev0["end_ms"] == 800
    assert ev0["duration_ms"] == 600
    ev1 = result["zero_window_events"][1]
    assert ev1["start_ms"] == 1000
    assert ev1["end_ms"] == 1200
    assert ev1["duration_ms"] == 200
    assert result["total_stall_ms"] == 800.0
    assert abs(result["stall_fraction"] - 800.0 / 1200.0) < 1e-9
    print(f"  Events: {len(result['zero_window_events'])}, "
          f"total_stall={result['total_stall_ms']}ms, "
          f"fraction={result['stall_fraction']:.4f}")
    for i, ev in enumerate(result["zero_window_events"]):
        print(f"    Event {i}: start={ev['start_ms']}ms, end={ev['end_ms']}ms, "
              f"duration={ev['duration_ms']}ms")

    # Ongoing zero window at end of trace
    updates2 = [(0, 1000), (100, 0)]
    result2 = solution_detect_zero_window(updates2)
    assert len(result2["zero_window_events"]) == 1
    assert result2["zero_window_events"][0]["end_ms"] is None
    assert result2["zero_window_events"][0]["duration_ms"] is None
    assert result2["total_stall_ms"] == 0.0
    print("  Ongoing zero-window (no end) handled correctly")

    # No zero window events
    updates3 = [(0, 65535), (100, 32000), (200, 16000)]
    result3 = solution_detect_zero_window(updates3)
    assert len(result3["zero_window_events"]) == 0
    assert result3["total_stall_ms"] == 0.0
    print("  No zero-window trace handled correctly")

    # Probe intervals
    assert len(result["probe_intervals"]) == 2
    assert all(p == 200.0 for p in result["probe_intervals"])
    print(f"  Probe intervals: {result['probe_intervals']}")

    print("  All zero window assertions passed.")

    # ---- Solution 5: Window Scaling ----
    print("\n--- Solution 5: Window Scaling ---")

    # No scaling
    actual = solution_compute_window_scale(65535, 0)
    assert actual == 65535
    print(f"  raw=65535, scale=0 -> actual={actual}")

    # Scale factor 7 (common Linux default)
    actual = solution_compute_window_scale(65535, 7)
    assert actual == 65535 * 128  # 8,388,480
    print(f"  raw=65535, scale=7 -> actual={actual}")

    # Maximum scale
    actual = solution_compute_window_scale(65535, 14)
    assert actual == 65535 * 16384  # 1,073,725,440
    print(f"  raw=65535, scale=14 -> actual={actual}")

    # Small window with scaling
    actual = solution_compute_window_scale(100, 3)
    assert actual == 800
    print(f"  raw=100, scale=3 -> actual={actual}")

    # Zero window stays zero
    actual = solution_compute_window_scale(0, 10)
    assert actual == 0
    print(f"  raw=0, scale=10 -> actual={actual}")

    # Error cases
    try:
        solution_compute_window_scale(70000, 0)
        assert False, "Should reject raw_window > 65535"
    except ValueError:
        print("  raw_window=70000 correctly rejected")

    try:
        solution_compute_window_scale(100, 15)
        assert False, "Should reject scale_factor > 14"
    except ValueError:
        print("  scale_factor=15 correctly rejected")

    # Required scale factor
    sf = solution_required_scale_factor(65535)
    assert sf["scale_factor"] == 0
    assert sf["achievable"] is True
    print(f"  target=65535 -> scale={sf['scale_factor']}, "
          f"max={sf['max_window']}")

    sf = solution_required_scale_factor(1_000_000)
    assert sf["scale_factor"] == 4  # 65535 << 4 = 1,048,560
    assert sf["max_window"] == 65535 << 4
    assert sf["achievable"] is True
    print(f"  target=1000000 -> scale={sf['scale_factor']}, "
          f"max={sf['max_window']}")

    sf = solution_required_scale_factor(2_000_000_000)
    assert sf["scale_factor"] == 14
    assert sf["achievable"] is False
    print(f"  target=2000000000 -> scale={sf['scale_factor']}, "
          f"achievable={sf['achievable']}")

    # HFT scenario: 10 Gbps, 0.5 ms RTT -> BDP = 625,000 bytes
    sf = solution_required_scale_factor(625_000)
    assert sf["achievable"] is True
    print(f"  HFT 10G/0.5ms BDP=625000 -> scale={sf['scale_factor']}, "
          f"max={sf['max_window']}")

    print("  All window scaling assertions passed.")

    print("\n" + "=" * 60)
    print("All Day 26 solutions executed and verified successfully.")
    print("=" * 60)
