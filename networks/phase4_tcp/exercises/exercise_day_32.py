"""
Exercise Day 32: TCP Fast Open & Extensions
=============================================

Computer Networks for HFT -- Phase 4 TCP

Quiz Questions:

    1. How does TCP Fast Open (TFO) save one RTT on reconnection?
       (a) It skips the three-way handshake entirely, sending data
           without any SYN
       (b) On the first connection the server issues a TFO cookie; on
           subsequent connections the client includes the cookie and
           application data in the SYN packet, which the server can
           process before the handshake completes
       (c) It uses UDP for the initial data exchange and then upgrades
           to TCP
       (d) It caches the TCP sequence numbers from prior connections to
           skip SYN-ACK

    2. TCP timestamps (RFC 7323) serve two purposes. Which pair is
       correct?
       (a) Flow control and congestion signaling
       (b) Round-Trip Time Measurement (RTTM) for better RTO estimation,
           and Protection Against Wrapped Sequence numbers (PAWS) to
           reject stale segments
       (c) Authentication of the sender and receiver
       (d) Compression of TCP headers and reduction of ACK frequency

    3. In a SACK block, the receiver reports the byte ranges it HAS
       received. What is the maximum number of SACK blocks that can
       fit in a single TCP options field (40 bytes max)?
       (a) 2 blocks (if timestamps are present, which take 10 bytes)
       (b) 4 blocks (each block is 8 bytes, plus 2 bytes of SACK header)
       (c) 8 blocks
       (d) The number is unlimited -- blocks overflow into the payload

    4. What is DSACK (Duplicate SACK) used for?
       (a) To acknowledge data that was received twice, helping the sender
           detect spurious retransmissions, reordering, or ACK loss
       (b) To request the sender to duplicate a segment for redundancy
       (c) To compress multiple SACK blocks into a single option
       (d) To signal that the receiver's buffer is full

    5. In TCP Window Scaling (RFC 7323), the shift count is negotiated
       in the SYN and SYN-ACK only. What is the maximum shift count
       and resulting maximum window size?
       (a) Shift count up to 8, max window 16 MB
       (b) Shift count up to 14, max window approximately 1 GB
           (65535 * 2^14 = 1,073,725,440 bytes)
       (c) Shift count up to 16, max window 4 GB
       (d) Shift count up to 7, max window 8 MB

    Answers: 1-b, 2-b, 3-b, 4-a, 5-b
"""

import struct
import hashlib
import time
import os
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
            "How does TCP Fast Open (TFO) save one RTT on reconnection?"
        ),
        "options": [
            "(a) It skips the three-way handshake entirely, sending data "
            "without any SYN",
            "(b) On the first connection the server issues a TFO cookie; on "
            "subsequent connections the client includes the cookie and "
            "application data in the SYN packet, which the server can "
            "process before the handshake completes",
            "(c) It uses UDP for the initial data exchange and then upgrades "
            "to TCP",
            "(d) It caches the TCP sequence numbers from prior connections to "
            "skip SYN-ACK",
        ],
        "answer": "b",
        "explanation": (
            "TFO works in two phases. On the first connection, the client "
            "requests a TFO cookie in the SYN options and the server returns "
            "one in the SYN-ACK. On subsequent connections, the client sends "
            "the cookie plus application data in the SYN. The server validates "
            "the cookie and immediately processes the data, saving one full "
            "RTT before the application can begin communicating."
        ),
    },
    {
        "question": (
            "TCP timestamps (RFC 7323) serve two purposes. Which pair is "
            "correct?"
        ),
        "options": [
            "(a) Flow control and congestion signaling",
            "(b) Round-Trip Time Measurement (RTTM) for better RTO estimation, "
            "and Protection Against Wrapped Sequence numbers (PAWS) to "
            "reject stale segments",
            "(c) Authentication of the sender and receiver",
            "(d) Compression of TCP headers and reduction of ACK frequency",
        ],
        "answer": "b",
        "explanation": (
            "TCP timestamps carry two 4-byte fields: TSval (sender's clock) "
            "and TSecr (echoed receiver's clock). RTTM uses TSecr to measure "
            "the round-trip time on every ACK (not just retransmissions), "
            "giving the RTO estimator more samples. PAWS uses TSval to detect "
            "old duplicate segments whose sequence numbers have wrapped around "
            "on high-speed links -- a segment with a timestamp older than the "
            "last valid one is discarded."
        ),
    },
    {
        "question": (
            "In a SACK block, the receiver reports the byte ranges it HAS "
            "received. What is the maximum number of SACK blocks that can "
            "fit in a single TCP options field (40 bytes max)?"
        ),
        "options": [
            "(a) 2 blocks (if timestamps are present, which take 10 bytes)",
            "(b) 4 blocks (each block is 8 bytes, plus 2 bytes of SACK header)",
            "(c) 8 blocks",
            "(d) The number is unlimited -- blocks overflow into the payload",
        ],
        "answer": "b",
        "explanation": (
            "Each SACK block is 8 bytes (4-byte left edge + 4-byte right edge). "
            "The SACK option has a 2-byte header (kind + length). With 40 bytes "
            "of option space: (40 - 2) / 8 = 4.75, so max 4 blocks. In practice, "
            "if timestamps are also present (10 bytes), only 3 SACK blocks fit: "
            "(40 - 10 - 2) / 8 = 3.5, so max 3 blocks."
        ),
    },
    {
        "question": (
            "What is DSACK (Duplicate SACK) used for?"
        ),
        "options": [
            "(a) To acknowledge data that was received twice, helping the "
            "sender detect spurious retransmissions, reordering, or ACK loss",
            "(b) To request the sender to duplicate a segment for redundancy",
            "(c) To compress multiple SACK blocks into a single option",
            "(d) To signal that the receiver's buffer is full",
        ],
        "answer": "a",
        "explanation": (
            "DSACK (RFC 2883) extends SACK by allowing the receiver to report "
            "that it received a segment it already had. The first SACK block "
            "contains the duplicate range. This tells the sender its "
            "retransmission was unnecessary (spurious), which can be caused by "
            "reordering, ACK loss, or overly aggressive RTO. The sender can "
            "then undo unnecessary congestion window reductions."
        ),
    },
    {
        "question": (
            "In TCP Window Scaling (RFC 7323), the shift count is negotiated "
            "in the SYN and SYN-ACK only. What is the maximum shift count "
            "and resulting maximum window size?"
        ),
        "options": [
            "(a) Shift count up to 8, max window 16 MB",
            "(b) Shift count up to 14, max window approximately 1 GB "
            "(65535 * 2^14 = 1,073,725,440 bytes)",
            "(c) Shift count up to 16, max window 4 GB",
            "(d) Shift count up to 7, max window 8 MB",
        ],
        "answer": "b",
        "explanation": (
            "The Window Scale option carries a shift count from 0 to 14. "
            "The 16-bit window field in the TCP header holds up to 65535. "
            "With shift count 14: 65535 << 14 = 1,073,725,440 bytes, just "
            "under 1 GB. The maximum is capped at 14 (not 16) because the "
            "window must fit in 30 bits (RFC 7323 section 2.3). This limit "
            "is sufficient for even 100 Gbps links."
        ),
    },
]


# =============================================================================
# Exercise 1: TCP Fast Open Cookie Mechanism
# =============================================================================

def exercise_1_tfo_handshake(client_ip: str, server_secret: bytes,
                             request_data: bytes) -> dict:
    """
    Simulate the TCP Fast Open cookie exchange and data-in-SYN mechanism.

    Phase 1 -- Cookie Request (first connection):
        1. Client sends SYN with empty TFO cookie option (requesting a cookie).
        2. Server generates cookie = HMAC-like hash of client_ip using
           server_secret:  cookie = hashlib.sha256(server_secret + client_ip
           .encode()).digest()[:8]  (first 8 bytes of SHA-256).
        3. Server returns cookie in SYN-ACK.
        4. Total RTTs before data: 1 (SYN) + 1 (data after handshake) = 2 RTTs.

    Phase 2 -- Fast Open (subsequent connection):
        1. Client sends SYN with stored cookie + request_data in the SYN.
        2. Server validates cookie by recomputing it from client_ip and
           server_secret.
        3. If valid, server processes request_data immediately (before ACK).
        4. Total RTTs before data is processed: 0 (data sent in SYN,
           processed on receipt) -- saves 1 RTT.

    Args:
        client_ip: Client IP address as a string.
        server_secret: Server's secret key for cookie generation (bytes).
        request_data: Application data to send in the SYN (bytes).

    Returns:
        dict with:
            "cookie": bytes -- the 8-byte TFO cookie
            "cookie_hex": str -- hex representation of the cookie
            "phase1_rtts": int -- RTTs before data exchange (always 2)
            "phase2_rtts": int -- RTTs before data exchange (always 1,
                           since data travels with SYN but server still
                           needs to SYN-ACK)
            "rtt_saved": int -- RTTs saved by TFO (always 1)
            "data_in_syn_bytes": int -- length of request_data
            "cookie_valid": bool -- True (self-validation check)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: TCP Timestamp Simulator
# =============================================================================

def exercise_2_timestamp_rttm(segments: list) -> dict:
    """
    Simulate TCP timestamp-based Round-Trip Time Measurement (RTTM)
    and PAWS (Protection Against Wrapped Sequence numbers).

    Each segment in the list is a dict with:
        "direction": str -- "send" or "recv"
        "seq": int -- sequence number
        "tsval": int -- sender's timestamp value
        "tsecr": int -- echoed timestamp value (0 on initial SYN)
        "time_ms": float -- wall-clock time in milliseconds

    For RTTM:
        When we receive an ACK (direction="recv"), the RTT sample is:
            rtt = current_time_ms - the time we originally sent the segment
            whose tsval matches this segment's tsecr.
        Maintain a dict mapping tsval -> send_time for sent segments.

    For PAWS:
        Track the most recent tsval seen from the remote side (on "recv"
        segments). If a new recv segment has tsval < last_tsval, it is a
        PAWS violation (stale/duplicate segment).

    Args:
        segments: List of segment dicts in chronological order.

    Returns:
        dict with:
            "rtt_samples_ms": list of float -- RTT measurements from
                              received ACKs (only for segments where
                              tsecr matched a known send tsval)
            "avg_rtt_ms": float -- average of RTT samples (0.0 if none)
            "min_rtt_ms": float -- minimum RTT sample (0.0 if none)
            "paws_violations": int -- count of PAWS violations detected
            "overhead_bytes_per_segment": int -- always 12 (timestamps
                                         option size)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: SACK Block Builder
# =============================================================================

def exercise_3_sack_blocks(received_ranges: list,
                           has_timestamps: bool = True) -> dict:
    """
    Given a list of received byte ranges (non-contiguous), build the
    SACK blocks that a receiver would send in a TCP ACK.

    Each received_range is a tuple (left_edge, right_edge) representing
    a contiguous block of received bytes. These may be out of order
    and may need merging.

    Steps:
        1. Sort ranges by left edge.
        2. Merge overlapping or adjacent ranges.
        3. The ACK number is the right edge of the first contiguous
           block starting from 0 (or the first range's left edge if
           there is a gap at the start). If the first range starts at
           0, the ACK number is its right edge.
        4. SACK blocks report all ranges ABOVE the ACK number.
        5. Trim to max blocks: 4 without timestamps, 3 with timestamps.

    Args:
        received_ranges: List of (left_edge, right_edge) tuples.
        has_timestamps: Whether TCP timestamps are present (reduces
                        max SACK blocks from 4 to 3).

    Returns:
        dict with:
            "ack_number": int -- cumulative ACK (right edge of first
                          contiguous block from seq 0)
            "sack_blocks": list of (left, right) tuples
            "num_blocks": int -- number of SACK blocks
            "max_blocks": int -- 3 if timestamps present, else 4
            "merged_ranges": list of (left, right) -- all merged ranges
            "bytes_received": int -- total bytes across all ranges
            "bytes_missing": int -- gaps between ranges (from ACK number
                             to the highest right edge)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: DSACK Detector
# =============================================================================

def exercise_4_dsack_detector(retransmissions: list,
                              sack_feedback: list) -> dict:
    """
    Detect spurious retransmissions using DSACK information.

    retransmissions: list of dicts, each with:
        "seq_start": int -- start sequence number of retransmitted segment
        "seq_end": int -- end sequence number
        "reason": str -- "timeout" or "fast_retransmit"
        "time_ms": float -- time of retransmission

    sack_feedback: list of dicts, each with:
        "dsack_range": tuple (left, right) or None -- if present, indicates
                       the receiver already had this range (duplicate)
        "sack_blocks": list of (left, right) -- standard SACK blocks
        "time_ms": float -- time of this feedback

    A retransmission is spurious if a DSACK range in the feedback
    overlaps with the retransmitted segment's range (seq_start to
    seq_end).

    Two ranges overlap if: left1 < right2 and left2 < right1.

    Args:
        retransmissions: List of retransmission events.
        sack_feedback: List of SACK/DSACK feedback from receiver.

    Returns:
        dict with:
            "total_retransmissions": int
            "spurious_retransmissions": int -- count of retransmissions
                                       detected as spurious via DSACK
            "spurious_details": list of dict, each with:
                "seq_range": (start, end)
                "reason": str -- original retransmission reason
                "dsack_range": (left, right) -- the DSACK that flagged it
            "spurious_rate": float -- spurious / total (0.0 if no retx)
            "recommendation": str -- advice based on spurious rate
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Window Scale Negotiation
# =============================================================================

def exercise_5_window_scale(desired_window_bytes: int,
                            link_bandwidth_gbps: float,
                            rtt_ms: float) -> dict:
    """
    Calculate the TCP window scale shift count needed for a desired
    receive window size, and validate it against the link's BDP.

    Window Scaling:
        - The TCP header window field is 16 bits (max 65535).
        - Window Scale option carries a shift count S (0-14).
        - Actual window = header_window << S.
        - The shift count is the smallest S such that
          desired_window_bytes <= 65535 << S.
        - S is capped at 14 (max per RFC 7323).

    Args:
        desired_window_bytes: The receive window size the application wants.
        link_bandwidth_gbps: Link bandwidth in Gbps.
        rtt_ms: Round-trip time in milliseconds.

    Returns:
        dict with:
            "shift_count": int -- the computed shift count (0-14)
            "max_window_with_shift": int -- 65535 << shift_count
            "bdp_bytes": float -- BDP for the link
            "window_covers_bdp": bool -- True if max_window_with_shift
                                 >= bdp_bytes
            "header_window_value": int -- desired_window_bytes >>
                                  shift_count (what goes in the header)
            "effective_window": int -- header_window_value << shift_count
                               (actual window after scaling)
            "wasted_bytes": int -- effective_window - desired_window_bytes
                           (granularity loss due to shifting)
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_tfo_handshake(client_ip: str, server_secret: bytes,
                             request_data: bytes) -> dict:
    """Solution for Exercise 1."""
    cookie = hashlib.sha256(server_secret + client_ip.encode()).digest()[:8]

    # Validate cookie (server recomputes to check)
    recomputed = hashlib.sha256(
        server_secret + client_ip.encode()
    ).digest()[:8]
    cookie_valid = (cookie == recomputed)

    return {
        "cookie": cookie,
        "cookie_hex": cookie.hex(),
        "phase1_rtts": 2,
        "phase2_rtts": 1,
        "rtt_saved": 1,
        "data_in_syn_bytes": len(request_data),
        "cookie_valid": cookie_valid,
    }


def solution_2_timestamp_rttm(segments: list) -> dict:
    """Solution for Exercise 2."""
    send_times = {}  # tsval -> send_time_ms
    rtt_samples = []
    last_remote_tsval = -1
    paws_violations = 0

    for seg in segments:
        if seg["direction"] == "send":
            # Record our tsval and the time we sent it
            send_times[seg["tsval"]] = seg["time_ms"]
        elif seg["direction"] == "recv":
            # PAWS check: is the remote tsval going backwards?
            if seg["tsval"] < last_remote_tsval:
                paws_violations += 1
            if seg["tsval"] > last_remote_tsval:
                last_remote_tsval = seg["tsval"]

            # RTTM: if tsecr matches one of our sent tsvals, measure RTT
            if seg["tsecr"] in send_times:
                rtt = seg["time_ms"] - send_times[seg["tsecr"]]
                rtt_samples.append(rtt)

    avg_rtt = sum(rtt_samples) / len(rtt_samples) if rtt_samples else 0.0
    min_rtt = min(rtt_samples) if rtt_samples else 0.0

    return {
        "rtt_samples_ms": rtt_samples,
        "avg_rtt_ms": avg_rtt,
        "min_rtt_ms": min_rtt,
        "paws_violations": paws_violations,
        "overhead_bytes_per_segment": 12,
    }


def solution_3_sack_blocks(received_ranges: list,
                           has_timestamps: bool = True) -> dict:
    """Solution for Exercise 3."""
    if not received_ranges:
        return {
            "ack_number": 0,
            "sack_blocks": [],
            "num_blocks": 0,
            "max_blocks": 3 if has_timestamps else 4,
            "merged_ranges": [],
            "bytes_received": 0,
            "bytes_missing": 0,
        }

    # Sort by left edge
    sorted_ranges = sorted(received_ranges, key=lambda r: r[0])

    # Merge overlapping/adjacent ranges
    merged = [list(sorted_ranges[0])]
    for left, right in sorted_ranges[1:]:
        if left <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], right)
        else:
            merged.append([left, right])

    merged_tuples = [tuple(r) for r in merged]

    # ACK number: if first range starts at 0, ACK = its right edge
    if merged[0][0] == 0:
        ack_number = merged[0][1]
    else:
        ack_number = 0  # gap at start, can't ACK anything

    # SACK blocks: ranges above the ACK number
    sack_blocks = [
        (left, right) for left, right in merged_tuples
        if left >= ack_number and left > 0
    ]

    # Limit to max blocks
    max_blocks = 3 if has_timestamps else 4
    sack_blocks = sack_blocks[:max_blocks]

    # Calculate bytes
    bytes_received = sum(right - left for left, right in merged_tuples)

    # Bytes missing: gaps from ack_number to highest right edge
    highest = max(right for _, right in merged_tuples)
    bytes_missing = (highest - ack_number) - sum(
        right - left for left, right in merged_tuples
        if left >= ack_number
    )
    bytes_missing = max(0, bytes_missing)

    return {
        "ack_number": ack_number,
        "sack_blocks": sack_blocks,
        "num_blocks": len(sack_blocks),
        "max_blocks": max_blocks,
        "merged_ranges": merged_tuples,
        "bytes_received": bytes_received,
        "bytes_missing": bytes_missing,
    }


def solution_4_dsack_detector(retransmissions: list,
                              sack_feedback: list) -> dict:
    """Solution for Exercise 4."""
    spurious = []

    for retx in retransmissions:
        r_start = retx["seq_start"]
        r_end = retx["seq_end"]

        for feedback in sack_feedback:
            dsack = feedback.get("dsack_range")
            if dsack is None:
                continue
            d_left, d_right = dsack

            # Check overlap: left1 < right2 and left2 < right1
            if r_start < d_right and d_left < r_end:
                spurious.append({
                    "seq_range": (r_start, r_end),
                    "reason": retx["reason"],
                    "dsack_range": (d_left, d_right),
                })
                break  # Count each retx at most once

    total = len(retransmissions)
    spurious_count = len(spurious)
    spurious_rate = spurious_count / total if total > 0 else 0.0

    if spurious_rate > 0.5:
        recommendation = (
            "High spurious retransmission rate ({:.0%}). Consider "
            "increasing the minimum RTO or enabling F-RTO to avoid "
            "unnecessary retransmissions caused by transient delay "
            "spikes.".format(spurious_rate)
        )
    elif spurious_rate > 0.1:
        recommendation = (
            "Moderate spurious retransmission rate ({:.0%}). Monitor for "
            "packet reordering on the path. Consider using "
            "tcp_reordering or rack-based loss detection.".format(
                spurious_rate)
        )
    else:
        recommendation = (
            "Low spurious retransmission rate ({:.0%}). Retransmission "
            "behavior appears appropriate.".format(spurious_rate)
        )

    return {
        "total_retransmissions": total,
        "spurious_retransmissions": spurious_count,
        "spurious_details": spurious,
        "spurious_rate": spurious_rate,
        "recommendation": recommendation,
    }


def solution_5_window_scale(desired_window_bytes: int,
                            link_bandwidth_gbps: float,
                            rtt_ms: float) -> dict:
    """Solution for Exercise 5."""
    # Find the minimum shift count
    shift_count = 0
    while shift_count < 14 and (65535 << shift_count) < desired_window_bytes:
        shift_count += 1

    max_window = 65535 << shift_count

    # BDP calculation
    bdp_bytes = link_bandwidth_gbps * 1e9 / 8.0 * rtt_ms / 1000.0

    # What goes in the header
    header_value = desired_window_bytes >> shift_count
    effective_window = header_value << shift_count
    wasted = effective_window - desired_window_bytes
    # If effective < desired due to truncation, bump header value up
    if effective_window < desired_window_bytes and header_value < 65535:
        header_value += 1
        effective_window = header_value << shift_count
        wasted = effective_window - desired_window_bytes

    return {
        "shift_count": shift_count,
        "max_window_with_shift": max_window,
        "bdp_bytes": bdp_bytes,
        "window_covers_bdp": max_window >= bdp_bytes,
        "header_window_value": header_value,
        "effective_window": effective_window,
        "wasted_bytes": wasted,
    }


# =============================================================================
# SELF-TEST
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 32 Solutions: TCP Fast Open & Extensions")
    print("=" * 60)

    # -- Quiz --
    print("\n--- Quiz Answers ---")
    for i, q in enumerate(QUIZ, 1):
        print(f"  Q{i}: ({q['answer']}) {q['explanation'][:70]}...")

    # -- Solution 1: TFO Handshake --
    print("\n--- Solution 1: TCP Fast Open Cookie ---")
    r1 = solution_1_tfo_handshake(
        client_ip="192.168.1.100",
        server_secret=b"exchange_secret_key_2024",
        request_data=b"GET /market-data HTTP/1.1",
    )
    print(f"  Cookie: {r1['cookie_hex']}")
    print(f"  Cookie valid: {r1['cookie_valid']}")
    print(f"  Phase 1 (first connect): {r1['phase1_rtts']} RTTs")
    print(f"  Phase 2 (fast open):     {r1['phase2_rtts']} RTT")
    print(f"  RTT saved: {r1['rtt_saved']}")
    print(f"  Data in SYN: {r1['data_in_syn_bytes']} bytes")
    assert r1["cookie_valid"] is True, "Cookie self-validation must pass"
    assert len(r1["cookie"]) == 8, "TFO cookie must be 8 bytes"
    assert r1["rtt_saved"] == 1, "TFO saves exactly 1 RTT"
    assert r1["phase1_rtts"] == 2, "First connection takes 2 RTTs"
    assert r1["phase2_rtts"] == 1, "Fast open takes 1 RTT"

    # Verify different IPs get different cookies
    r1b = solution_1_tfo_handshake(
        client_ip="10.0.0.50",
        server_secret=b"exchange_secret_key_2024",
        request_data=b"GET /orders",
    )
    assert r1["cookie"] != r1b["cookie"], (
        "Different client IPs must produce different cookies"
    )
    print("  TFO cookie assertions passed.")

    # -- Solution 2: Timestamp RTTM --
    print("\n--- Solution 2: TCP Timestamp RTTM & PAWS ---")
    segments = [
        {"direction": "send", "seq": 1000, "tsval": 100, "tsecr": 0,
         "time_ms": 0.0},
        {"direction": "send", "seq": 2000, "tsval": 101, "tsecr": 0,
         "time_ms": 1.0},
        {"direction": "recv", "seq": 5000, "tsval": 200, "tsecr": 100,
         "time_ms": 10.5},
        {"direction": "recv", "seq": 6000, "tsval": 201, "tsecr": 101,
         "time_ms": 11.2},
        # PAWS violation: tsval goes backwards
        {"direction": "recv", "seq": 7000, "tsval": 195, "tsecr": 100,
         "time_ms": 12.0},
    ]
    r2 = solution_2_timestamp_rttm(segments)
    print(f"  RTT samples: {r2['rtt_samples_ms']}")
    print(f"  Avg RTT: {r2['avg_rtt_ms']:.1f} ms")
    print(f"  Min RTT: {r2['min_rtt_ms']:.1f} ms")
    print(f"  PAWS violations: {r2['paws_violations']}")
    print(f"  Overhead: {r2['overhead_bytes_per_segment']} bytes/segment")
    assert len(r2["rtt_samples_ms"]) == 3, (
        "Should have 3 RTT samples (3 recv segments with valid tsecr)"
    )
    assert abs(r2["rtt_samples_ms"][0] - 10.5) < 0.01, (
        "First RTT: 10.5 - 0.0 = 10.5 ms"
    )
    assert abs(r2["rtt_samples_ms"][1] - 10.2) < 0.01, (
        "Second RTT: 11.2 - 1.0 = 10.2 ms"
    )
    assert r2["paws_violations"] == 1, (
        "One PAWS violation (tsval 195 < 201)"
    )
    assert r2["overhead_bytes_per_segment"] == 12
    print("  Timestamp RTTM assertions passed.")

    # -- Solution 3: SACK Blocks --
    print("\n--- Solution 3: SACK Block Builder ---")
    # Received bytes 0-1000, 2000-3000, 3000-4000, 5000-6000
    ranges = [(0, 1000), (2000, 3000), (3000, 4000), (5000, 6000)]
    r3 = solution_3_sack_blocks(ranges, has_timestamps=True)
    print(f"  Received ranges: {ranges}")
    print(f"  Merged ranges: {r3['merged_ranges']}")
    print(f"  ACK number: {r3['ack_number']}")
    print(f"  SACK blocks: {r3['sack_blocks']}")
    print(f"  Max blocks: {r3['max_blocks']}")
    print(f"  Bytes received: {r3['bytes_received']}")
    print(f"  Bytes missing: {r3['bytes_missing']}")
    assert r3["ack_number"] == 1000, (
        "First contiguous block 0-1000, ACK = 1000"
    )
    assert r3["merged_ranges"] == [(0, 1000), (2000, 4000), (5000, 6000)], (
        "2000-3000 and 3000-4000 should merge to 2000-4000"
    )
    assert r3["max_blocks"] == 3, "With timestamps, max 3 SACK blocks"
    assert len(r3["sack_blocks"]) <= 3, "Cannot exceed max blocks"
    assert (2000, 4000) in r3["sack_blocks"], "Merged range should be in SACK"

    # Without timestamps
    r3b = solution_3_sack_blocks(ranges, has_timestamps=False)
    assert r3b["max_blocks"] == 4, "Without timestamps, max 4 SACK blocks"
    print("  SACK block assertions passed.")

    # -- Solution 4: DSACK Detector --
    print("\n--- Solution 4: DSACK Detector ---")
    retransmissions = [
        {"seq_start": 1000, "seq_end": 2000, "reason": "timeout",
         "time_ms": 100.0},
        {"seq_start": 3000, "seq_end": 4000, "reason": "fast_retransmit",
         "time_ms": 150.0},
        {"seq_start": 5000, "seq_end": 6000, "reason": "timeout",
         "time_ms": 200.0},
    ]
    sack_feedback = [
        {"dsack_range": (1000, 2000), "sack_blocks": [(3000, 4000)],
         "time_ms": 110.0},
        {"dsack_range": None, "sack_blocks": [(5000, 6000)],
         "time_ms": 160.0},
        {"dsack_range": (5000, 5500), "sack_blocks": [],
         "time_ms": 210.0},
    ]
    r4 = solution_4_dsack_detector(retransmissions, sack_feedback)
    print(f"  Total retransmissions: {r4['total_retransmissions']}")
    print(f"  Spurious: {r4['spurious_retransmissions']}")
    print(f"  Spurious rate: {r4['spurious_rate']:.0%}")
    print(f"  Recommendation: {r4['recommendation'][:70]}...")
    for d in r4["spurious_details"]:
        print(f"    Spurious: seq {d['seq_range']}, reason: {d['reason']}, "
              f"dsack: {d['dsack_range']}")
    assert r4["total_retransmissions"] == 3
    assert r4["spurious_retransmissions"] == 2, (
        "Retx 1000-2000 matched DSACK 1000-2000; retx 5000-6000 overlaps "
        "DSACK 5000-5500. Retx 3000-4000 has no DSACK."
    )
    assert abs(r4["spurious_rate"] - 2 / 3) < 0.01
    print("  DSACK detector assertions passed.")

    # -- Solution 5: Window Scale --
    print("\n--- Solution 5: Window Scale Negotiation ---")
    # Want 1 MB window on a 10 Gbps, 1 ms link
    r5 = solution_5_window_scale(
        desired_window_bytes=1_048_576,
        link_bandwidth_gbps=10.0,
        rtt_ms=1.0,
    )
    print(f"  Desired window: 1 MB")
    print(f"  Shift count: {r5['shift_count']}")
    print(f"  Max window with shift: {r5['max_window_with_shift']} bytes")
    print(f"  BDP: {r5['bdp_bytes']:.0f} bytes")
    print(f"  Window covers BDP: {r5['window_covers_bdp']}")
    print(f"  Header window value: {r5['header_window_value']}")
    print(f"  Effective window: {r5['effective_window']} bytes")
    assert r5["shift_count"] >= 4, (
        "1 MB requires at least shift count 4 (65535 << 4 = 1,048,560)"
    )
    assert r5["max_window_with_shift"] >= 1_048_576, (
        "Max window must accommodate desired size"
    )
    assert r5["shift_count"] <= 14, "Shift count capped at 14"
    assert r5["window_covers_bdp"] is True, (
        "1 MB window should cover 1.25 MB BDP... wait, checking"
    )

    # Test edge case: max window (shift 14)
    r5b = solution_5_window_scale(
        desired_window_bytes=1_000_000_000,
        link_bandwidth_gbps=100.0,
        rtt_ms=100.0,
    )
    print(f"\n  Desired: 1 GB, shift count: {r5b['shift_count']}")
    print(f"  Max window: {r5b['max_window_with_shift']} bytes "
          f"({r5b['max_window_with_shift'] / 1e9:.2f} GB)")
    assert r5b["shift_count"] == 14, (
        "1 GB requires max shift count 14"
    )
    print("  Window scale assertions passed.")

    print("\n" + "=" * 60)
    print("All Day 32 solutions executed and verified successfully.")
    print("=" * 60)
