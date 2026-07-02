"""
Exercise Day 30: TCP Keepalive and Timeouts
============================================================

Computer Networks for HFT -- Phase 4 TCP

Quiz Questions:

    1. What is the default total time for TCP keepalive to detect a dead
       peer, given the standard Linux defaults of TCP_KEEPIDLE=7200s,
       TCP_KEEPINTVL=75s, and TCP_KEEPCNT=9?
       (a) 7200 seconds (2 hours exactly)
       (b) 7875 seconds (approximately 2 hours 11 minutes 15 seconds)
       (c) 7275 seconds (approximately 2 hours 1 minute)
       (d) 8100 seconds (2 hours 15 minutes)

    2. In the Jacobson/Karels RTO algorithm, which components are used to
       compute the retransmission timeout, and what are the smoothing
       constants alpha and beta?
       (a) SRTT and RTTVAR with alpha=1/4 and beta=1/8
       (b) SRTT and RTTVAR with alpha=1/8 and beta=1/4
       (c) SRTT only with alpha=1/2
       (d) RTTVAR only with beta=1/4

    3. What is the purpose of Karn's algorithm in TCP?
       (a) To double the congestion window after a successful transmission
       (b) To prevent RTT measurements from retransmitted segments from
           being used to update the RTO calculation
       (c) To reduce the number of duplicate ACKs needed for fast retransmit
       (d) To select the optimal initial sequence number for a connection

    4. What does the TCP_USER_TIMEOUT socket option control?
       (a) The maximum time a connect() call can block before returning
       (b) The idle time before the first keepalive probe is sent
       (c) The maximum time that transmitted data may remain unacknowledged
           before the connection is forcibly aborted
       (d) The maximum lifetime of the TCP connection regardless of activity

    5. Why are the default TCP keepalive settings unacceptable for HFT, and
       what values should be used instead?
       (a) Defaults are fine; HFT systems should not use keepalive at all
       (b) Default detection takes ~2.2 hours; HFT should use KEEPIDLE=1-5s,
           KEEPINTVL=1s, KEEPCNT=2-3 for sub-10-second detection
       (c) Default detection takes ~30 minutes; HFT should use KEEPIDLE=60s
       (d) Default keepalive uses too much bandwidth; HFT should disable it
           and rely on application-level heartbeats exclusively

    Answers: 1-b, 2-b, 3-b, 4-c, 5-b
"""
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
            "What is the default total time for TCP keepalive to detect a dead "
            "peer, given the standard Linux defaults of TCP_KEEPIDLE=7200s, "
            "TCP_KEEPINTVL=75s, and TCP_KEEPCNT=9?"
        ),
        "options": [
            "(a) 7200 seconds (2 hours exactly)",
            "(b) 7875 seconds (approximately 2 hours 11 minutes 15 seconds)",
            "(c) 7275 seconds (approximately 2 hours 1 minute)",
            "(d) 8100 seconds (2 hours 15 minutes)",
        ],
        "answer": "b",
        "explanation": (
            "Detection time = TCP_KEEPIDLE + TCP_KEEPINTVL * TCP_KEEPCNT "
            "= 7200 + 75 * 9 = 7200 + 675 = 7875 seconds, which is "
            "approximately 2 hours, 11 minutes, and 15 seconds."
        ),
    },
    {
        "question": (
            "In the Jacobson/Karels RTO algorithm, which components are used "
            "to compute the retransmission timeout, and what are the smoothing "
            "constants alpha and beta?"
        ),
        "options": [
            "(a) SRTT and RTTVAR with alpha=1/4 and beta=1/8",
            "(b) SRTT and RTTVAR with alpha=1/8 and beta=1/4",
            "(c) SRTT only with alpha=1/2",
            "(d) RTTVAR only with beta=1/4",
        ],
        "answer": "b",
        "explanation": (
            "The Jacobson/Karels algorithm maintains two state variables: "
            "SRTT (smoothed RTT) updated with alpha=1/8 and RTTVAR (RTT "
            "variation) updated with beta=1/4. RTO = SRTT + max(G, 4*RTTVAR) "
            "where G is the clock granularity."
        ),
    },
    {
        "question": (
            "What is the purpose of Karn's algorithm in TCP?"
        ),
        "options": [
            "(a) To double the congestion window after a successful transmission",
            "(b) To prevent RTT measurements from retransmitted segments from "
            "being used to update the RTO calculation",
            "(c) To reduce the number of duplicate ACKs needed for fast retransmit",
            "(d) To select the optimal initial sequence number for a connection",
        ],
        "answer": "b",
        "explanation": (
            "Karn's algorithm states that RTT samples from retransmitted "
            "segments must not be used to update SRTT or RTTVAR, because it "
            "is ambiguous whether the ACK corresponds to the original or "
            "retransmitted segment. Instead, the backed-off RTO is kept "
            "until a non-retransmitted segment is acknowledged."
        ),
    },
    {
        "question": (
            "What does the TCP_USER_TIMEOUT socket option control?"
        ),
        "options": [
            "(a) The maximum time a connect() call can block before returning",
            "(b) The idle time before the first keepalive probe is sent",
            "(c) The maximum time that transmitted data may remain "
            "unacknowledged before the connection is forcibly aborted",
            "(d) The maximum lifetime of the TCP connection regardless of "
            "activity",
        ],
        "answer": "c",
        "explanation": (
            "TCP_USER_TIMEOUT (RFC 5482) specifies the maximum time in "
            "milliseconds that transmitted data may remain unacknowledged "
            "before TCP will forcibly close the connection. Unlike keepalive "
            "which works on idle connections, TCP_USER_TIMEOUT works on "
            "active connections with pending unacknowledged data."
        ),
    },
    {
        "question": (
            "Why are the default TCP keepalive settings unacceptable for HFT, "
            "and what values should be used instead?"
        ),
        "options": [
            "(a) Defaults are fine; HFT systems should not use keepalive at all",
            "(b) Default detection takes ~2.2 hours; HFT should use "
            "KEEPIDLE=1-5s, KEEPINTVL=1s, KEEPCNT=2-3 for sub-10-second "
            "detection",
            "(c) Default detection takes ~30 minutes; HFT should use "
            "KEEPIDLE=60s",
            "(d) Default keepalive uses too much bandwidth; HFT should disable "
            "it and rely on application-level heartbeats exclusively",
        ],
        "answer": "b",
        "explanation": (
            "Default keepalive takes 7875 seconds (~2h 11m) to detect a dead "
            "peer. In HFT, a stale connection to an exchange gateway can cause "
            "missed fills or phantom positions. Tuned values of KEEPIDLE=1-5s, "
            "KEEPINTVL=1s, KEEPCNT=2-3 give sub-10-second detection."
        ),
    },
]


# =============================================================================
# Exercise 1: Calculate Keepalive Detection Time
# =============================================================================

def exercise_1_keepalive_detection_time(keepidle: int, keepintvl: int,
                                        keepcnt: int) -> dict:
    """
    Given TCP keepalive parameters, calculate the total time required to
    detect a dead peer.

    The keepalive mechanism works as follows:
        1. After the connection has been idle for keepidle seconds, TCP
           sends the first keepalive probe.
        2. If no ACK is received, TCP sends additional probes every
           keepintvl seconds.
        3. After keepcnt consecutive failed probes, the connection is
           declared dead.

    Formula: detection_time = keepidle + keepintvl * keepcnt

    Format the human-readable time string as "Xh Ym Zs" (e.g., "2h 11m 15s").

    A detection time is considered HFT-acceptable if it is strictly less
    than 10 seconds.

    Args:
        keepidle: Seconds of idle time before the first probe (TCP_KEEPIDLE).
        keepintvl: Seconds between subsequent probes (TCP_KEEPINTVL).
        keepcnt: Number of failed probes before declaring dead (TCP_KEEPCNT).

    Returns:
        dict with:
            "detection_time_seconds": int -- total detection time in seconds
            "detection_time_human": str -- formatted as "Xh Ym Zs"
            "is_hft_acceptable": bool -- True if detection_time < 10 seconds
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Jacobson/Karels RTO Calculator
# =============================================================================

def exercise_2_jacobson_karels_rto(rtt_samples: list,
                                   clock_granularity: float = 1.0) -> dict:
    """
    Implement the Jacobson/Karels algorithm to calculate TCP retransmission
    timeout (RTO) from a sequence of RTT measurements.

    Algorithm:
        Initialization (first RTT sample R):
            SRTT = R
            RTTVAR = R / 2
            RTO = SRTT + max(G, 4 * RTTVAR)

        For each subsequent RTT sample R:
            RTTVAR = (1 - beta) * RTTVAR + beta * |SRTT - R|
                     where beta = 1/4
            SRTT = (1 - alpha) * SRTT + alpha * R
                   where alpha = 1/8
            RTO = SRTT + max(G, 4 * RTTVAR)

        Clamping:
            RTO_min = 1.0 ms  (for HFT; standard TCP uses 1000ms)
            RTO_max = 120000.0 ms  (TCP spec allows up to 120s for backoff)
            RTO = clamp(RTO, RTO_min, RTO_max)

    Args:
        rtt_samples: List of RTT measurements in milliseconds (at least 1).
        clock_granularity: Clock granularity G in milliseconds (default 1.0).

    Returns:
        dict with:
            "final_srtt": float -- final smoothed RTT in ms
            "final_rttvar": float -- final RTT variance in ms
            "final_rto": float -- final clamped RTO in ms
            "all_rto_values": list of float -- RTO after each sample
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: Exponential Backoff Simulation
# =============================================================================

def exercise_3_exponential_backoff(initial_rto_ms: float,
                                   max_retransmissions: int) -> dict:
    """
    Simulate TCP exponential backoff for consecutive retransmission timeouts.

    On each timeout, the RTO doubles (exponential backoff), capped at
    120000 ms (120 seconds). After max_retransmissions consecutive timeouts,
    the connection gives up.

    Additionally, apply Karn's algorithm: every retransmission index should
    be recorded in karns_excluded_indices, because the RTT measurement from
    any retransmitted segment is ambiguous and must not be used for RTO
    updates. The first transmission (index 0) is the original, and indices
    1 through max_retransmissions are the retransmissions.

    Format total_time_human as follows:
        - If total time >= 60000 ms, format as "Xm Y.YYYs"
        - Otherwise, format as "X.XXXs"

    Args:
        initial_rto_ms: The starting RTO in milliseconds.
        max_retransmissions: Number of consecutive retransmissions to simulate.

    Returns:
        dict with:
            "rto_sequence": list of float -- RTO value for each attempt
                            (length = max_retransmissions + 1, including
                            the original transmission)
            "total_time_ms": float -- sum of all RTO values
            "total_time_human": str -- human-readable total time
            "karns_excluded_indices": list of int -- indices 1..max_retransmissions
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: TCP_USER_TIMEOUT vs Keepalive Comparison
# =============================================================================

def exercise_4_timeout_vs_keepalive(has_pending_data: bool,
                                    keepidle: int, keepintvl: int,
                                    keepcnt: int,
                                    user_timeout_ms: int) -> dict:
    """
    Determine which TCP failure detection mechanism fires first based on
    the connection state.

    Key distinction:
        - Keepalive operates on IDLE connections (no pending unacked data).
          It starts probing after keepidle seconds of inactivity.
          Detection time = keepidle + keepintvl * keepcnt (in seconds,
          converted to milliseconds for comparison).
        - TCP_USER_TIMEOUT operates on ACTIVE connections (with pending
          unacked data). It aborts the connection after user_timeout_ms
          milliseconds of data remaining unacknowledged.

    Behavior:
        - If has_pending_data is True: the connection is active, so
          TCP_USER_TIMEOUT is the active mechanism. Keepalive probes are
          NOT sent while data is pending. Detection time is user_timeout_ms.
        - If has_pending_data is False: the connection is idle, so
          keepalive is the active mechanism. TCP_USER_TIMEOUT has no effect
          when there is no unacked data. Detection time is the keepalive
          detection time in milliseconds.

    Args:
        has_pending_data: True if the connection has unacknowledged data.
        keepidle: TCP_KEEPIDLE in seconds.
        keepintvl: TCP_KEEPINTVL in seconds.
        keepcnt: TCP_KEEPCNT.
        user_timeout_ms: TCP_USER_TIMEOUT in milliseconds.

    Returns:
        dict with:
            "active_mechanism": str -- "tcp_user_timeout" or "keepalive"
            "detection_time_ms": int -- time to detect failure in milliseconds
            "explanation": str -- why this mechanism is active
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: HFT Connection Monitor Configuration
# =============================================================================

def exercise_5_hft_connection_config(max_detection_time_ms: int,
                                     connection_type: str) -> dict:
    """
    Given connection requirements, recommend optimal TCP timeout settings
    for an HFT system.

    Connection types and their characteristics:
        "exchange_feed" (receive-only, e.g., market data):
            - No outbound data, so TCP_USER_TIMEOUT is not useful.
            - Focus on keepalive tuning for fast idle-peer detection.
            - Recommended: KEEPIDLE=1s, KEEPINTVL=1s, KEEPCNT based on
              remaining budget: KEEPCNT = max(1, (max_detection_time_ms // 1000) - 1)
            - user_timeout = 0 (disabled, no outbound data to track)

        "order_gateway" (send-heavy, e.g., order entry):
            - Always has pending data (orders, heartbeats).
            - TCP_USER_TIMEOUT is the primary mechanism.
            - Also set keepalive as a fallback for rare idle periods.
            - Recommended: user_timeout = max_detection_time_ms
            - KEEPIDLE=1s, KEEPINTVL=1s, KEEPCNT=2 (fallback)

        "internal" (bidirectional, e.g., inter-process communication):
            - Balanced approach: both mechanisms active.
            - Split the detection budget: keepalive gets 60%, user_timeout
              gets the full budget.
            - Recommended: user_timeout = max_detection_time_ms
            - keepalive budget = int(max_detection_time_ms * 0.6)
            - KEEPIDLE = max(1, keepalive_budget_ms // 1000 // 2) seconds
            - KEEPINTVL=1s
            - KEEPCNT = max(1, keepalive_budget_ms // 1000 - KEEPIDLE)

    The actual detection_time_ms is computed as:
        keepalive_time_ms = (KEEPIDLE + KEEPINTVL * KEEPCNT) * 1000
        If user_timeout > 0: detection = min(keepalive_time_ms, user_timeout)
        Else: detection = keepalive_time_ms

    The rationale list should contain 2-3 short strings explaining the
    reasoning behind the chosen configuration.

    Args:
        max_detection_time_ms: Maximum acceptable detection time in ms.
        connection_type: One of "exchange_feed", "order_gateway", "internal".

    Returns:
        dict with:
            "recommended_keepidle": int -- TCP_KEEPIDLE in seconds
            "recommended_keepintvl": int -- TCP_KEEPINTVL in seconds
            "recommended_keepcnt": int -- TCP_KEEPCNT
            "recommended_user_timeout": int -- TCP_USER_TIMEOUT in ms (0=disabled)
            "detection_time_ms": int -- actual computed detection time in ms
            "rationale": list of str -- 2-3 reasons for the configuration
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_keepalive_detection_time(keepidle: int, keepintvl: int,
                                        keepcnt: int) -> dict:
    """Solution for Exercise 1."""
    detection = keepidle + keepintvl * keepcnt

    hours = detection // 3600
    remainder = detection % 3600
    minutes = remainder // 60
    seconds = remainder % 60
    human = f"{hours}h {minutes}m {seconds}s"

    return {
        "detection_time_seconds": detection,
        "detection_time_human": human,
        "is_hft_acceptable": detection < 10,
    }


def solution_2_jacobson_karels_rto(rtt_samples: list,
                                   clock_granularity: float = 1.0) -> dict:
    """Solution for Exercise 2."""
    rto_min = 1.0
    rto_max = 120000.0
    alpha = 1.0 / 8.0
    beta = 1.0 / 4.0

    r = rtt_samples[0]
    srtt = r
    rttvar = r / 2.0
    rto = srtt + max(clock_granularity, 4.0 * rttvar)
    rto = max(rto_min, min(rto_max, rto))
    all_rto = [rto]

    for i in range(1, len(rtt_samples)):
        r = rtt_samples[i]
        rttvar = (1.0 - beta) * rttvar + beta * abs(srtt - r)
        srtt = (1.0 - alpha) * srtt + alpha * r
        rto = srtt + max(clock_granularity, 4.0 * rttvar)
        rto = max(rto_min, min(rto_max, rto))
        all_rto.append(rto)

    return {
        "final_srtt": srtt,
        "final_rttvar": rttvar,
        "final_rto": rto,
        "all_rto_values": all_rto,
    }


def solution_3_exponential_backoff(initial_rto_ms: float,
                                   max_retransmissions: int) -> dict:
    """Solution for Exercise 3."""
    rto_cap = 120000.0
    rto_sequence = []
    current_rto = initial_rto_ms

    for i in range(max_retransmissions + 1):
        capped = min(current_rto, rto_cap)
        rto_sequence.append(capped)
        current_rto = capped * 2.0

    total_time = sum(rto_sequence)

    if total_time >= 60000.0:
        total_minutes = int(total_time // 60000)
        remaining_sec = (total_time % 60000) / 1000.0
        human = f"{total_minutes}m {remaining_sec:.3f}s"
    else:
        human = f"{total_time / 1000.0:.3f}s"

    karns_excluded = list(range(1, max_retransmissions + 1))

    return {
        "rto_sequence": rto_sequence,
        "total_time_ms": total_time,
        "total_time_human": human,
        "karns_excluded_indices": karns_excluded,
    }


def solution_4_timeout_vs_keepalive(has_pending_data: bool,
                                    keepidle: int, keepintvl: int,
                                    keepcnt: int,
                                    user_timeout_ms: int) -> dict:
    """Solution for Exercise 4."""
    keepalive_time_ms = (keepidle + keepintvl * keepcnt) * 1000

    if has_pending_data:
        return {
            "active_mechanism": "tcp_user_timeout",
            "detection_time_ms": user_timeout_ms,
            "explanation": (
                "Connection has pending unacknowledged data, so it is active. "
                "TCP_USER_TIMEOUT fires after the data remains unacked for "
                f"{user_timeout_ms}ms. Keepalive probes are suppressed while "
                "data is in flight."
            ),
        }
    else:
        return {
            "active_mechanism": "keepalive",
            "detection_time_ms": keepalive_time_ms,
            "explanation": (
                "Connection is idle with no pending data. Keepalive probes "
                f"begin after {keepidle}s of inactivity, then {keepcnt} probes "
                f"are sent at {keepintvl}s intervals. Total detection: "
                f"{keepalive_time_ms}ms. TCP_USER_TIMEOUT has no effect "
                "because there is no unacknowledged data."
            ),
        }


def solution_5_hft_connection_config(max_detection_time_ms: int,
                                     connection_type: str) -> dict:
    """Solution for Exercise 5."""
    if connection_type == "exchange_feed":
        keepidle = 1
        keepintvl = 1
        keepcnt = max(1, (max_detection_time_ms // 1000) - 1)
        user_timeout = 0
        rationale = [
            "Receive-only feed: no outbound data, TCP_USER_TIMEOUT disabled.",
            f"Keepalive tuned for fast detection within {max_detection_time_ms}ms.",
            "KEEPIDLE=1s starts probing immediately after connection goes idle.",
        ]

    elif connection_type == "order_gateway":
        keepidle = 1
        keepintvl = 1
        keepcnt = 2
        user_timeout = max_detection_time_ms
        rationale = [
            "Send-heavy connection: TCP_USER_TIMEOUT is the primary mechanism.",
            f"User timeout set to {user_timeout}ms for pending order data.",
            "Keepalive (KEEPIDLE=1, KEEPCNT=2) as fallback for rare idle periods.",
        ]

    else:  # internal
        keepalive_budget_ms = int(max_detection_time_ms * 0.6)
        keepidle = max(1, keepalive_budget_ms // 1000 // 2)
        keepintvl = 1
        keepcnt = max(1, keepalive_budget_ms // 1000 - keepidle)
        user_timeout = max_detection_time_ms
        rationale = [
            "Bidirectional internal link: both mechanisms active.",
            f"Keepalive budget is 60% of {max_detection_time_ms}ms for idle "
            "detection.",
            f"TCP_USER_TIMEOUT={user_timeout}ms covers active data scenarios.",
        ]

    keepalive_time_ms = (keepidle + keepintvl * keepcnt) * 1000
    if user_timeout > 0:
        detection = min(keepalive_time_ms, user_timeout)
    else:
        detection = keepalive_time_ms

    return {
        "recommended_keepidle": keepidle,
        "recommended_keepintvl": keepintvl,
        "recommended_keepcnt": keepcnt,
        "recommended_user_timeout": user_timeout,
        "detection_time_ms": detection,
        "rationale": rationale,
    }


# =============================================================================
# SELF-TEST
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 30 Solutions: TCP Keepalive and Timeouts")
    print("=" * 60)

    # -- Quiz --
    print("\n--- Quiz Answers ---")
    for i, q in enumerate(QUIZ, 1):
        print(f"  Q{i}: ({q['answer']}) {q['explanation'][:70]}...")

    # -- Solution 1: Keepalive Detection Time --
    print("\n--- Solution 1: Keepalive Detection Time ---")

    # Default Linux values
    r1_default = solution_1_keepalive_detection_time(
        keepidle=7200, keepintvl=75, keepcnt=9,
    )
    print(f"  Default: {r1_default['detection_time_seconds']}s "
          f"({r1_default['detection_time_human']})")
    print(f"  HFT acceptable: {r1_default['is_hft_acceptable']}")
    assert r1_default["detection_time_seconds"] == 7875, (
        "Default detection = 7200 + 75*9 = 7875"
    )
    assert r1_default["detection_time_human"] == "2h 11m 15s", (
        "7875s = 2h 11m 15s"
    )
    assert r1_default["is_hft_acceptable"] is False, (
        "7875s is not HFT acceptable (>= 10s)"
    )

    # HFT-tuned values
    r1_hft = solution_1_keepalive_detection_time(
        keepidle=1, keepintvl=1, keepcnt=3,
    )
    print(f"  HFT-tuned: {r1_hft['detection_time_seconds']}s "
          f"({r1_hft['detection_time_human']})")
    print(f"  HFT acceptable: {r1_hft['is_hft_acceptable']}")
    assert r1_hft["detection_time_seconds"] == 4, (
        "HFT detection = 1 + 1*3 = 4"
    )
    assert r1_hft["is_hft_acceptable"] is True, (
        "4s is HFT acceptable (< 10s)"
    )

    # Edge case: aggressive tuning
    r1_aggressive = solution_1_keepalive_detection_time(
        keepidle=1, keepintvl=1, keepcnt=2,
    )
    print(f"  Aggressive: {r1_aggressive['detection_time_seconds']}s "
          f"({r1_aggressive['detection_time_human']})")
    assert r1_aggressive["detection_time_seconds"] == 3, (
        "Aggressive detection = 1 + 1*2 = 3"
    )
    print("  Keepalive detection time assertions passed.")

    # -- Solution 2: Jacobson/Karels RTO --
    print("\n--- Solution 2: Jacobson/Karels RTO Calculator ---")

    # HFT-realistic RTTs in milliseconds (sub-ms network)
    hft_rtts = [0.5, 0.6, 0.4, 0.8, 0.3]
    r2 = solution_2_jacobson_karels_rto(hft_rtts, clock_granularity=1.0)
    print(f"  RTT samples: {hft_rtts}")
    print(f"  Final SRTT:   {r2['final_srtt']:.4f} ms")
    print(f"  Final RTTVAR: {r2['final_rttvar']:.4f} ms")
    print(f"  Final RTO:    {r2['final_rto']:.4f} ms")
    print(f"  All RTOs:     {['%.4f' % v for v in r2['all_rto_values']]}")
    assert len(r2["all_rto_values"]) == 5, "Should have 5 RTO values"
    assert r2["final_srtt"] > 0, "SRTT must be positive"
    assert r2["final_rto"] >= 1.0, "RTO must be at least 1ms (RTO_min)"
    assert r2["final_rto"] <= 120000.0, "RTO must be at most 120000ms"

    # Verify initialization: first RTO = SRTT + max(G, 4*RTTVAR)
    # SRTT=0.5, RTTVAR=0.25, RTO=0.5 + max(1.0, 1.0) = 1.5
    assert abs(r2["all_rto_values"][0] - 1.5) < 0.001, (
        "First RTO = 0.5 + max(1.0, 4*0.25) = 1.5"
    )

    # Larger RTT scenario (typical internet)
    inet_rtts = [50.0, 55.0, 48.0, 62.0, 45.0, 70.0]
    r2_inet = solution_2_jacobson_karels_rto(inet_rtts, clock_granularity=1.0)
    print(f"  Internet RTTs: {inet_rtts}")
    print(f"  Internet RTO:  {r2_inet['final_rto']:.2f} ms")
    assert r2_inet["final_rto"] > 50.0, (
        "Internet RTO should be well above the base RTT"
    )
    print("  Jacobson/Karels RTO assertions passed.")

    # -- Solution 3: Exponential Backoff --
    print("\n--- Solution 3: Exponential Backoff Simulation ---")

    r3 = solution_3_exponential_backoff(initial_rto_ms=200.0,
                                        max_retransmissions=6)
    print(f"  Initial RTO: 200ms, max retransmissions: 6")
    print(f"  RTO sequence: {r3['rto_sequence']}")
    print(f"  Total time:   {r3['total_time_ms']:.0f}ms "
          f"({r3['total_time_human']})")
    print(f"  Karn's excluded: {r3['karns_excluded_indices']}")
    assert len(r3["rto_sequence"]) == 7, (
        "Should have 7 entries (original + 6 retransmissions)"
    )
    assert r3["rto_sequence"][0] == 200.0, "First RTO = initial_rto"
    assert r3["rto_sequence"][1] == 400.0, "Second RTO = 200 * 2"
    assert r3["rto_sequence"][2] == 800.0, "Third RTO = 400 * 2"
    assert all(v <= 120000.0 for v in r3["rto_sequence"]), (
        "All RTOs must be capped at 120000ms"
    )
    assert r3["karns_excluded_indices"] == [1, 2, 3, 4, 5, 6], (
        "All retransmission indices should be excluded by Karn's algorithm"
    )

    # Test with cap hit
    r3_cap = solution_3_exponential_backoff(initial_rto_ms=60000.0,
                                            max_retransmissions=4)
    print(f"  Cap test - RTO sequence: {r3_cap['rto_sequence']}")
    assert r3_cap["rto_sequence"][0] == 60000.0
    assert r3_cap["rto_sequence"][1] == 120000.0, "Should double to cap"
    assert r3_cap["rto_sequence"][2] == 120000.0, "Should stay at cap"
    print("  Exponential backoff assertions passed.")

    # -- Solution 4: TCP_USER_TIMEOUT vs Keepalive --
    print("\n--- Solution 4: TCP_USER_TIMEOUT vs Keepalive ---")

    # Scenario A: active connection with pending data
    r4_active = solution_4_timeout_vs_keepalive(
        has_pending_data=True,
        keepidle=1, keepintvl=1, keepcnt=3,
        user_timeout_ms=5000,
    )
    print(f"  Active connection:")
    print(f"    Mechanism: {r4_active['active_mechanism']}")
    print(f"    Detection: {r4_active['detection_time_ms']}ms")
    assert r4_active["active_mechanism"] == "tcp_user_timeout", (
        "Active connections use TCP_USER_TIMEOUT"
    )
    assert r4_active["detection_time_ms"] == 5000, (
        "Detection = user_timeout_ms when active"
    )

    # Scenario B: idle connection
    r4_idle = solution_4_timeout_vs_keepalive(
        has_pending_data=False,
        keepidle=1, keepintvl=1, keepcnt=3,
        user_timeout_ms=5000,
    )
    print(f"  Idle connection:")
    print(f"    Mechanism: {r4_idle['active_mechanism']}")
    print(f"    Detection: {r4_idle['detection_time_ms']}ms")
    assert r4_idle["active_mechanism"] == "keepalive", (
        "Idle connections use keepalive"
    )
    assert r4_idle["detection_time_ms"] == 4000, (
        "Detection = (1 + 1*3) * 1000 = 4000ms when idle"
    )

    # Scenario C: idle connection with default keepalive
    r4_default = solution_4_timeout_vs_keepalive(
        has_pending_data=False,
        keepidle=7200, keepintvl=75, keepcnt=9,
        user_timeout_ms=30000,
    )
    print(f"  Default idle connection:")
    print(f"    Mechanism: {r4_default['active_mechanism']}")
    print(f"    Detection: {r4_default['detection_time_ms']}ms "
          f"({r4_default['detection_time_ms'] / 1000:.0f}s)")
    assert r4_default["detection_time_ms"] == 7875000, (
        "Default keepalive = 7875 * 1000 = 7875000ms"
    )
    print("  TCP_USER_TIMEOUT vs keepalive assertions passed.")

    # -- Solution 5: HFT Connection Configuration --
    print("\n--- Solution 5: HFT Connection Monitor Configuration ---")

    # Exchange feed with 5s budget
    r5_feed = solution_5_hft_connection_config(
        max_detection_time_ms=5000, connection_type="exchange_feed",
    )
    print(f"  Exchange feed (5s budget):")
    print(f"    KEEPIDLE={r5_feed['recommended_keepidle']}s, "
          f"KEEPINTVL={r5_feed['recommended_keepintvl']}s, "
          f"KEEPCNT={r5_feed['recommended_keepcnt']}")
    print(f"    USER_TIMEOUT={r5_feed['recommended_user_timeout']}ms")
    print(f"    Detection: {r5_feed['detection_time_ms']}ms")
    for r in r5_feed["rationale"]:
        print(f"      - {r}")
    assert r5_feed["recommended_user_timeout"] == 0, (
        "Exchange feed should not use TCP_USER_TIMEOUT"
    )
    assert r5_feed["detection_time_ms"] <= 5000, (
        "Detection must not exceed the budget"
    )

    # Order gateway with 3s budget
    r5_order = solution_5_hft_connection_config(
        max_detection_time_ms=3000, connection_type="order_gateway",
    )
    print(f"  Order gateway (3s budget):")
    print(f"    KEEPIDLE={r5_order['recommended_keepidle']}s, "
          f"KEEPINTVL={r5_order['recommended_keepintvl']}s, "
          f"KEEPCNT={r5_order['recommended_keepcnt']}")
    print(f"    USER_TIMEOUT={r5_order['recommended_user_timeout']}ms")
    print(f"    Detection: {r5_order['detection_time_ms']}ms")
    assert r5_order["recommended_user_timeout"] == 3000, (
        "Order gateway user_timeout should match budget"
    )
    assert r5_order["detection_time_ms"] <= 3000, (
        "Detection must not exceed the budget"
    )

    # Internal connection with 8s budget
    r5_internal = solution_5_hft_connection_config(
        max_detection_time_ms=8000, connection_type="internal",
    )
    print(f"  Internal (8s budget):")
    print(f"    KEEPIDLE={r5_internal['recommended_keepidle']}s, "
          f"KEEPINTVL={r5_internal['recommended_keepintvl']}s, "
          f"KEEPCNT={r5_internal['recommended_keepcnt']}")
    print(f"    USER_TIMEOUT={r5_internal['recommended_user_timeout']}ms")
    print(f"    Detection: {r5_internal['detection_time_ms']}ms")
    assert r5_internal["recommended_user_timeout"] == 8000, (
        "Internal user_timeout should match budget"
    )
    assert r5_internal["detection_time_ms"] <= 8000, (
        "Detection must not exceed the budget"
    )
    assert len(r5_internal["rationale"]) >= 2, (
        "Should have at least 2 rationale items"
    )
    print("  HFT connection config assertions passed.")

    print("\n" + "=" * 60)
    print("All Day 30 solutions executed and verified successfully.")
    print("=" * 60)
