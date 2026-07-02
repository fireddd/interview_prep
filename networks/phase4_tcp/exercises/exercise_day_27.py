"""
Exercise: Day 27 - Congestion Control

Master TCP congestion control mechanisms at the algorithmic level. These
exercises cover slow start, congestion avoidance, fast retransmit, fast
recovery, and AIMD -- all critical knowledge for HFT interviews where
understanding how TCP reacts to loss directly impacts order entry latency
and fill-rate reliability.

Prerequisites: basic Python, understanding of TCP ACKs and segments.
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS
# ============================================================

QUIZ = [
    {
        "question": (
            "During TCP slow start, how does the congestion window (cwnd) "
            "grow with each RTT (assuming every segment is acknowledged)?"
        ),
        "options": {
            "A": "cwnd increases by 1 MSS per RTT (linear growth)",
            "B": "cwnd doubles every RTT (exponential growth)",
            "C": "cwnd triples every RTT",
            "D": "cwnd remains constant until ssthresh is reached",
        },
        "answer": "B",
        "explanation": (
            "In slow start, cwnd increases by 1 MSS for each ACK received. "
            "Since a full window of segments generates one ACK per segment, "
            "cwnd effectively doubles each RTT. This exponential growth is "
            "why it is called 'slow' start -- compared to the original TCP "
            "which sent a full window immediately. In HFT, this ramp-up "
            "delay on new connections can be a hidden latency cost."
        ),
    },
    {
        "question": (
            "What triggers TCP to enter fast retransmit instead of waiting "
            "for a retransmission timeout (RTO)?"
        ),
        "options": {
            "A": "A single duplicate ACK",
            "B": "Two duplicate ACKs",
            "C": "Three duplicate ACKs (triple duplicate ACK)",
            "D": "An explicit congestion notification (ECN) flag",
        },
        "answer": "C",
        "explanation": (
            "TCP fast retransmit is triggered by receiving 3 duplicate ACKs "
            "(i.e., 4 ACKs for the same sequence number). This indicates a "
            "likely single segment loss rather than severe congestion. Fast "
            "retransmit avoids the much longer RTO delay. For HFT order "
            "entry over TCP, avoiding RTO (often 200ms+) is critical since "
            "it can mean missing an entire trading opportunity."
        ),
    },
    {
        "question": (
            "In the AIMD (Additive Increase, Multiplicative Decrease) "
            "algorithm used in TCP congestion avoidance, what happens to "
            "cwnd on each RTT without loss, and what happens upon loss "
            "detection via triple duplicate ACK?"
        ),
        "options": {
            "A": "Increase by 1 MSS per RTT; halve cwnd on loss",
            "B": "Double cwnd per RTT; reduce cwnd to 1 MSS on loss",
            "C": "Increase by 1 MSS per RTT; reduce cwnd to 1 MSS on loss",
            "D": "Double cwnd per RTT; halve cwnd on loss",
        },
        "answer": "A",
        "explanation": (
            "AIMD defines additive increase (cwnd += 1 MSS per RTT) during "
            "congestion avoidance and multiplicative decrease (cwnd = cwnd/2) "
            "on loss via triple dup ACK. This produces the classic TCP "
            "sawtooth pattern. Note that timeout loss is more severe: cwnd "
            "drops to 1 MSS. In HFT networks, the sawtooth behavior means "
            "throughput oscillation, which is why many firms prefer UDP for "
            "market data."
        ),
    },
    {
        "question": (
            "In TCP Reno fast recovery, after detecting loss via 3 duplicate "
            "ACKs, what values do ssthresh and cwnd take?"
        ),
        "options": {
            "A": "ssthresh = cwnd/2, cwnd = 1 MSS",
            "B": "ssthresh = cwnd/2, cwnd = ssthresh (then enter congestion avoidance)",
            "C": "ssthresh = cwnd, cwnd = cwnd/2",
            "D": "ssthresh = 1 MSS, cwnd = cwnd/2",
        },
        "answer": "B",
        "explanation": (
            "In TCP Reno, upon 3 duplicate ACKs: ssthresh is set to cwnd/2, "
            "cwnd is set to ssthresh (i.e., cwnd/2), and the sender enters "
            "congestion avoidance (linear increase) directly, skipping slow "
            "start. This is the 'fast recovery' mechanism. Contrast with "
            "timeout where cwnd drops to 1 MSS and slow start restarts. "
            "HFT systems care about this distinction because fast recovery "
            "maintains much higher throughput than a timeout-triggered reset."
        ),
    },
    {
        "question": (
            "Why is TCP congestion control particularly relevant for HFT "
            "order entry, even on low-latency co-located networks?"
        ),
        "options": {
            "A": "Congestion never occurs on co-located networks",
            "B": (
                "Micro-bursts from multiple strategies can cause switch "
                "buffer overflow, triggering TCP loss recovery and adding "
                "milliseconds of latency at critical moments"
            ),
            "C": "Congestion control only matters for wide-area networks",
            "D": "TCP congestion control is disabled on local networks",
        },
        "answer": "B",
        "explanation": (
            "Even on co-located networks, micro-bursts from correlated "
            "trading activity (e.g., many strategies reacting to the same "
            "market event) can overflow switch buffers and cause packet loss. "
            "A TCP sender hitting loss recovery at that exact moment faces "
            "cwnd reduction and potential retransmission delays, which can "
            "mean losing priority in the exchange matching engine queue. "
            "This is why many HFT firms carefully tune TCP parameters or "
            "use kernel bypass to manage congestion at the application level."
        ),
    },
]


# ============================================================
# EXERCISE 1: Simulate Slow Start Phase
# ============================================================

def exercise_1_simulate_slow_start(initial_cwnd, ssthresh, num_acks):
    """
    Simulate the TCP slow start phase and return the cwnd after each ACK.

    In slow start, cwnd increases by 1 MSS for every ACK received.
    Slow start continues until cwnd >= ssthresh, after which congestion
    avoidance (linear growth) takes over.

    Parameters
    ----------
    initial_cwnd : int
        Starting congestion window in MSS units (typically 1).
    ssthresh : int
        Slow start threshold in MSS units.
    num_acks : int
        Number of ACKs to process.

    Returns
    -------
    list of int
        The cwnd value after processing each ACK (length = num_acks).
        Once cwnd >= ssthresh, switch to congestion avoidance: increment
        cwnd by 1 only after cwnd ACKs (i.e., approximately once per RTT).
        For simplicity, use the formula: cwnd += 1/cwnd per ACK (fractional
        accumulation, floor to int for the returned values, but keep the
        float internally).

    Example
    -------
    >>> exercise_1_simulate_slow_start(1, 8, 10)
    [2, 3, 4, 5, 6, 7, 8, 8, 8, 8]
    """
    pass  # YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def exercise_1_simulate_slow_start_solution(initial_cwnd, ssthresh, num_acks):
    """Solution for Exercise 1."""
    cwnd = float(initial_cwnd)
    trace = []
    for _ in range(num_acks):
        if cwnd < ssthresh:
            # Slow start: add 1 MSS per ACK
            cwnd += 1.0
        else:
            # Congestion avoidance: add 1/cwnd per ACK
            cwnd += 1.0 / cwnd
        trace.append(int(cwnd))
    return trace


# ============================================================
# EXERCISE 2: Calculate ssthresh After Loss
# ============================================================

def exercise_2_ssthresh_after_loss(cwnd_at_loss, loss_type):
    """
    Calculate the new ssthresh and cwnd after a congestion loss event.

    Parameters
    ----------
    cwnd_at_loss : int
        The congestion window (in MSS) at the time loss was detected.
    loss_type : str
        Either "timeout" or "triple_dup_ack".

    Returns
    -------
    dict with keys:
        new_ssthresh : int
            Always set to max(cwnd_at_loss // 2, 2).
        new_cwnd : int
            - If loss_type == "timeout": new_cwnd = 1 (reset to 1 MSS,
              enter slow start).
            - If loss_type == "triple_dup_ack": new_cwnd = new_ssthresh
              (enter congestion avoidance / fast recovery).
        phase : str
            - "slow_start" if timeout, "congestion_avoidance" if triple
              dup ACK.

    Example
    -------
    >>> exercise_2_ssthresh_after_loss(16, "timeout")
    {'new_ssthresh': 8, 'new_cwnd': 1, 'phase': 'slow_start'}
    >>> exercise_2_ssthresh_after_loss(16, "triple_dup_ack")
    {'new_ssthresh': 8, 'new_cwnd': 8, 'phase': 'congestion_avoidance'}
    """
    pass  # YOUR CODE HERE


def exercise_2_ssthresh_after_loss_solution(cwnd_at_loss, loss_type):
    """Solution for Exercise 2."""
    new_ssthresh = max(cwnd_at_loss // 2, 2)

    if loss_type == "timeout":
        new_cwnd = 1
        phase = "slow_start"
    else:  # triple_dup_ack
        new_cwnd = new_ssthresh
        phase = "congestion_avoidance"

    return {
        "new_ssthresh": new_ssthresh,
        "new_cwnd": new_cwnd,
        "phase": phase,
    }


# ============================================================
# EXERCISE 3: Implement Fast Retransmit Trigger
# ============================================================

def exercise_3_fast_retransmit(ack_stream):
    """
    Given a stream of ACK numbers, detect when 3 duplicate ACKs occur
    for the same sequence number.

    A "duplicate ACK" is an ACK with the same acknowledgment number as
    the previous one. Three duplicate ACKs means a total of 4 ACKs for
    the same number (1 original + 3 duplicates).

    Parameters
    ----------
    ack_stream : list of int
        Sequence of ACK numbers received in order.

    Returns
    -------
    dict with keys:
        retransmit_seg : int or None
            The sequence number to retransmit (the ACK number that was
            duplicated 3 times), or None if no fast retransmit is
            triggered.
        trigger_index : int or None
            The index in ack_stream where the 3rd duplicate was received,
            or None if not triggered.
        dup_counts : dict
            Mapping of ACK number -> count of consecutive duplicates seen
            at the point where scanning stopped (or end of stream).

    Example
    -------
    >>> exercise_3_fast_retransmit([1, 2, 3, 3, 3, 3, 4])
    {'retransmit_seg': 3, 'trigger_index': 5, 'dup_counts': {3: 3}}
    """
    pass  # YOUR CODE HERE


def exercise_3_fast_retransmit_solution(ack_stream):
    """Solution for Exercise 3."""
    if not ack_stream:
        return {
            "retransmit_seg": None,
            "trigger_index": None,
            "dup_counts": {},
        }

    dup_counts = {}
    prev_ack = None

    for i, ack in enumerate(ack_stream):
        if ack == prev_ack:
            dup_counts[ack] = dup_counts.get(ack, 0) + 1
            if dup_counts[ack] == 3:
                return {
                    "retransmit_seg": ack,
                    "trigger_index": i,
                    "dup_counts": {ack: dup_counts[ack]},
                }
        else:
            # New ACK number, reset tracking for previous
            if prev_ack is not None and prev_ack in dup_counts:
                del dup_counts[prev_ack]
            prev_ack = ack

    # Build final dup_counts for reporting
    final_counts = {}
    for ack_num, count in dup_counts.items():
        if count > 0:
            final_counts[ack_num] = count

    return {
        "retransmit_seg": None,
        "trigger_index": None,
        "dup_counts": final_counts,
    }


# ============================================================
# EXERCISE 4: Trace cwnd Through Loss and Recovery
# ============================================================

def exercise_4_trace_cwnd(initial_cwnd, initial_ssthresh, events):
    """
    Trace cwnd and ssthresh through a sequence of network events.

    Parameters
    ----------
    initial_cwnd : int
        Starting cwnd in MSS units.
    initial_ssthresh : int
        Starting ssthresh in MSS units.
    events : list of str
        Sequence of events, each one of:
        - "ack"             : a successful ACK received
        - "triple_dup_ack"  : 3 duplicate ACKs (fast retransmit/recovery)
        - "timeout"         : retransmission timeout

    Returns
    -------
    list of dict
        One entry per event, each with keys:
            event     : str  (the event name)
            cwnd      : int  (cwnd after processing the event)
            ssthresh  : int  (ssthresh after processing the event)
            phase     : str  ("slow_start" or "congestion_avoidance")

    Rules
    -----
    - On "ack": if cwnd < ssthresh, cwnd += 1 (slow start). Otherwise
      cwnd += 1 only every cwnd-th ACK (congestion avoidance). Use
      fractional accumulation internally, report int(cwnd).
    - On "triple_dup_ack": ssthresh = max(cwnd // 2, 2),
      cwnd = ssthresh, phase = "congestion_avoidance".
    - On "timeout": ssthresh = max(cwnd // 2, 2), cwnd = 1,
      phase = "slow_start".
    """
    pass  # YOUR CODE HERE


def exercise_4_trace_cwnd_solution(initial_cwnd, initial_ssthresh, events):
    """Solution for Exercise 4."""
    cwnd = float(initial_cwnd)
    ssthresh = initial_ssthresh
    trace = []

    for event in events:
        if event == "ack":
            if int(cwnd) < ssthresh:
                cwnd += 1.0
            else:
                cwnd += 1.0 / cwnd
        elif event == "triple_dup_ack":
            ssthresh = max(int(cwnd) // 2, 2)
            cwnd = float(ssthresh)
        elif event == "timeout":
            ssthresh = max(int(cwnd) // 2, 2)
            cwnd = 1.0

        if int(cwnd) < ssthresh:
            phase = "slow_start"
        else:
            phase = "congestion_avoidance"

        trace.append({
            "event": event,
            "cwnd": int(cwnd),
            "ssthresh": ssthresh,
            "phase": phase,
        })

    return trace


# ============================================================
# EXERCISE 5: Compare Timeout vs Dup-ACK Recovery Paths
# ============================================================

def exercise_5_compare_recovery(cwnd_at_loss, ssthresh_at_loss, num_acks_after):
    """
    Given the same cwnd and ssthresh at the moment of loss, compute the
    recovery path (cwnd trace) for both timeout and triple-dup-ACK
    scenarios over a specified number of subsequent ACKs.

    Parameters
    ----------
    cwnd_at_loss : int
        cwnd in MSS at the moment of loss.
    ssthresh_at_loss : int
        ssthresh in MSS at the moment of loss (used only to record the
        state; the new ssthresh is recalculated from cwnd_at_loss).
    num_acks_after : int
        Number of ACKs to simulate after the loss event.

    Returns
    -------
    dict with keys:
        timeout_trace : list of int
            cwnd values after each of num_acks_after ACKs, starting from
            the post-timeout state (cwnd=1, ssthresh=cwnd_at_loss//2).
        dup_ack_trace : list of int
            cwnd values after each of num_acks_after ACKs, starting from
            the post-fast-recovery state (cwnd=ssthresh, ssthresh=cwnd_at_loss//2).
        timeout_ssthresh : int
            ssthresh used during timeout recovery.
        dup_ack_ssthresh : int
            ssthresh used during dup-ACK recovery.

    This exercise highlights why fast recovery is preferable: the dup-ACK
    path maintains higher throughput because cwnd stays at ssthresh instead
    of dropping to 1.
    """
    pass  # YOUR CODE HERE


def exercise_5_compare_recovery_solution(cwnd_at_loss, ssthresh_at_loss, num_acks_after):
    """Solution for Exercise 5."""
    new_ssthresh = max(cwnd_at_loss // 2, 2)

    # Timeout path: cwnd = 1, slow start then congestion avoidance
    timeout_cwnd = 1.0
    timeout_trace = []
    for _ in range(num_acks_after):
        if int(timeout_cwnd) < new_ssthresh:
            timeout_cwnd += 1.0
        else:
            timeout_cwnd += 1.0 / timeout_cwnd
        timeout_trace.append(int(timeout_cwnd))

    # Dup-ACK path: cwnd = ssthresh, congestion avoidance immediately
    dup_cwnd = float(new_ssthresh)
    dup_ack_trace = []
    for _ in range(num_acks_after):
        if int(dup_cwnd) < new_ssthresh:
            dup_cwnd += 1.0
        else:
            dup_cwnd += 1.0 / dup_cwnd
        dup_ack_trace.append(int(dup_cwnd))

    return {
        "timeout_trace": timeout_trace,
        "dup_ack_trace": dup_ack_trace,
        "timeout_ssthresh": new_ssthresh,
        "dup_ack_ssthresh": new_ssthresh,
    }


# ============================================================
# SELF-TEST
# ============================================================

def _run_quiz():
    print("=" * 60)
    print("QUIZ - Congestion Control")
    print("=" * 60)
    for i, q in enumerate(QUIZ, 1):
        print("\nQ{}: {}".format(i, q["question"]))
        for letter, text in sorted(q["options"].items()):
            print("  {}) {}".format(letter, text))
        print("  --> Answer: {}".format(q["answer"]))
        print("  Explanation: {}".format(q["explanation"]))
    print()


def _run_exercise_tests():
    print("=" * 60)
    print("EXERCISE VERIFICATION")
    print("=" * 60)

    passed = 0
    failed = 0

    def _check(label, got, expected):
        nonlocal passed, failed
        status = "PASS" if got == expected else "FAIL"
        if status == "PASS":
            passed += 1
        else:
            failed += 1
        print("  {}: {} = {} (expected {})".format(status, label, got, expected))

    # -- Exercise 1: Slow Start --
    print("\n--- Exercise 1: Simulate Slow Start ---")
    trace = exercise_1_simulate_slow_start_solution(1, 8, 10)
    _check("cwnd after ACK 1", trace[0], 2)
    _check("cwnd after ACK 3", trace[2], 4)
    _check("cwnd after ACK 7 (at ssthresh)", trace[6], 8)
    _check("cwnd after ACK 8 (cong. avoid.)", trace[7], 8)
    _check("trace length", len(trace), 10)

    # Small ssthresh test
    trace2 = exercise_1_simulate_slow_start_solution(1, 4, 6)
    _check("small ssthresh: cwnd after ACK 3", trace2[2], 4)
    _check("small ssthresh: cwnd after ACK 5", trace2[4], 4)

    # -- Exercise 2: ssthresh After Loss --
    print("\n--- Exercise 2: ssthresh After Loss ---")
    result = exercise_2_ssthresh_after_loss_solution(16, "timeout")
    _check("timeout new_ssthresh", result["new_ssthresh"], 8)
    _check("timeout new_cwnd", result["new_cwnd"], 1)
    _check("timeout phase", result["phase"], "slow_start")

    result2 = exercise_2_ssthresh_after_loss_solution(16, "triple_dup_ack")
    _check("dup_ack new_ssthresh", result2["new_ssthresh"], 8)
    _check("dup_ack new_cwnd", result2["new_cwnd"], 8)
    _check("dup_ack phase", result2["phase"], "congestion_avoidance")

    # Edge case: small cwnd
    result3 = exercise_2_ssthresh_after_loss_solution(3, "timeout")
    _check("small cwnd ssthresh (min 2)", result3["new_ssthresh"], 2)

    # -- Exercise 3: Fast Retransmit --
    print("\n--- Exercise 3: Fast Retransmit Trigger ---")
    fr_result = exercise_3_fast_retransmit_solution([1, 2, 3, 3, 3, 3, 4])
    _check("retransmit_seg", fr_result["retransmit_seg"], 3)
    _check("trigger_index", fr_result["trigger_index"], 5)

    # No trigger case
    fr_none = exercise_3_fast_retransmit_solution([1, 2, 3, 3, 4, 5])
    _check("no trigger retransmit_seg", fr_none["retransmit_seg"], None)
    _check("no trigger trigger_index", fr_none["trigger_index"], None)

    # Early trigger
    fr_early = exercise_3_fast_retransmit_solution([5, 5, 5, 5])
    _check("early trigger retransmit_seg", fr_early["retransmit_seg"], 5)
    _check("early trigger index", fr_early["trigger_index"], 3)

    # Empty stream
    fr_empty = exercise_3_fast_retransmit_solution([])
    _check("empty stream retransmit_seg", fr_empty["retransmit_seg"], None)

    # -- Exercise 4: Trace cwnd Through Events --
    print("\n--- Exercise 4: Trace cwnd ---")
    events = ["ack", "ack", "ack", "triple_dup_ack", "ack", "ack", "timeout", "ack"]
    trace4 = exercise_4_trace_cwnd_solution(1, 8, events)

    _check("after 1st ack cwnd", trace4[0]["cwnd"], 2)
    _check("after 1st ack phase", trace4[0]["phase"], "slow_start")
    _check("after 3rd ack cwnd", trace4[2]["cwnd"], 4)
    _check("after triple_dup cwnd", trace4[3]["cwnd"], 2)
    _check("after triple_dup ssthresh", trace4[3]["ssthresh"], 2)
    _check("after triple_dup phase", trace4[3]["phase"], "congestion_avoidance")
    _check("after timeout cwnd", trace4[6]["cwnd"], 1)
    _check("after timeout phase", trace4[6]["phase"], "slow_start")

    # -- Exercise 5: Compare Recovery Paths --
    print("\n--- Exercise 5: Compare Recovery Paths ---")
    cmp = exercise_5_compare_recovery_solution(20, 20, 8)
    _check("timeout ssthresh", cmp["timeout_ssthresh"], 10)
    _check("dup_ack ssthresh", cmp["dup_ack_ssthresh"], 10)
    _check("timeout starts at 1", cmp["timeout_trace"][0], 2)
    _check("dup_ack starts at ssthresh", cmp["dup_ack_trace"][0], 10)

    # Timeout path should be below dup-ack path throughout
    all_below = all(
        t <= d for t, d in zip(cmp["timeout_trace"], cmp["dup_ack_trace"])
    )
    _check("timeout path <= dup_ack path", all_below, True)

    # Verify both traces have correct length
    _check("timeout_trace length", len(cmp["timeout_trace"]), 8)
    _check("dup_ack_trace length", len(cmp["dup_ack_trace"]), 8)

    # -- Summary --
    print("\n" + "=" * 60)
    total = passed + failed
    print("RESULTS: {} / {} checks passed".format(passed, total))
    if failed == 0:
        print("All checks passed.")
    else:
        print("{} check(s) FAILED.".format(failed))
    print("=" * 60)


if __name__ == "__main__":
    _run_quiz()
    _run_exercise_tests()
