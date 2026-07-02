"""
Exercise Day 28: Congestion Algorithms (Reno, Cubic, BBR)
============================================================

Computer Networks for HFT -- Phase 4 TCP

Quiz Questions:

    1. In TCP Reno, after detecting a packet loss via three duplicate ACKs,
       what does the sender do with the congestion window (cwnd)?
       (a) Reset cwnd to 1 MSS and enter slow start
       (b) Halve cwnd and enter fast recovery with linear increase
       (c) Keep cwnd the same and retransmit the lost segment only
       (d) Double cwnd to compensate for the lost bandwidth

    2. What is the key advantage of TCP Cubic over TCP Reno on high-BDP
       (bandwidth-delay product) networks?
       (a) Cubic uses a smaller initial window, reducing buffer pressure
       (b) Cubic's growth function is independent of RTT, making it fairer
           across flows with different RTTs
       (c) Cubic eliminates the need for congestion signals entirely
       (d) Cubic reduces CPU overhead by using simpler arithmetic

    3. Unlike Reno and Cubic, BBR does not rely on packet loss as the
       primary congestion signal. What does BBR use instead?
       (a) ECN (Explicit Congestion Notification) marks exclusively
       (b) A model of the network path built from estimated bottleneck
           bandwidth (BtlBw) and round-trip propagation time (RTprop)
       (c) ICMP Source Quench messages from intermediate routers
       (d) TCP timestamps to detect reordering events

    4. In the Cubic window growth function W(t) = C*(t-K)^3 + W_max,
       what does the parameter K represent?
       (a) The maximum number of segments the receiver can buffer
       (b) The time period it takes for the window to grow back to W_max
           after a reduction
       (c) The constant scaling factor for aggressive probing
       (d) The minimum RTT observed during the connection

    5. For an HFT firm connecting to an exchange over a low-latency,
       low-loss 10 Gbps link with sub-millisecond RTT, which congestion
       algorithm would be the least appropriate and why?
       (a) BBR, because its bandwidth probing cycles introduce jitter
           that is unacceptable at microsecond timescales
       (b) Reno, because its linear AIMD growth takes far too long to
           fill a high-BDP pipe, and a single loss event causes severe
           throughput collapse
       (c) Cubic, because its cubic function is too computationally
           expensive for kernel-bypass network stacks
       (d) None of the above -- all three perform equally on low-latency
           links

    Answers: 1-b, 2-b, 3-b, 4-b, 5-b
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
            "In TCP Reno, after detecting a packet loss via three duplicate "
            "ACKs, what does the sender do with the congestion window (cwnd)?"
        ),
        "options": [
            "(a) Reset cwnd to 1 MSS and enter slow start",
            "(b) Halve cwnd and enter fast recovery with linear increase",
            "(c) Keep cwnd the same and retransmit the lost segment only",
            "(d) Double cwnd to compensate for the lost bandwidth",
        ],
        "answer": "b",
        "explanation": (
            "TCP Reno performs fast retransmit on three duplicate ACKs and "
            "enters fast recovery. It sets ssthresh = cwnd/2 and cwnd = "
            "ssthresh + 3 MSS (for the three dupacks), then grows linearly "
            "by 1 MSS per RTT. A timeout, by contrast, resets cwnd to 1 MSS."
        ),
    },
    {
        "question": (
            "What is the key advantage of TCP Cubic over TCP Reno on "
            "high-BDP (bandwidth-delay product) networks?"
        ),
        "options": [
            "(a) Cubic uses a smaller initial window, reducing buffer pressure",
            "(b) Cubic's growth function is independent of RTT, making it "
            "fairer across flows with different RTTs",
            "(c) Cubic eliminates the need for congestion signals entirely",
            "(d) Cubic reduces CPU overhead by using simpler arithmetic",
        ],
        "answer": "b",
        "explanation": (
            "Cubic's window growth is a function of elapsed real time since "
            "the last loss event, not of RTT. This means flows with different "
            "RTTs grow at the same rate, achieving better RTT-fairness. Reno's "
            "linear AIMD grows by 1 MSS per RTT, heavily penalizing high-RTT "
            "flows that get fewer ACKs per second."
        ),
    },
    {
        "question": (
            "Unlike Reno and Cubic, BBR does not rely on packet loss as the "
            "primary congestion signal. What does BBR use instead?"
        ),
        "options": [
            "(a) ECN (Explicit Congestion Notification) marks exclusively",
            "(b) A model of the network path built from estimated bottleneck "
            "bandwidth (BtlBw) and round-trip propagation time (RTprop)",
            "(c) ICMP Source Quench messages from intermediate routers",
            "(d) TCP timestamps to detect reordering events",
        ],
        "answer": "b",
        "explanation": (
            "BBR is a model-based congestion control algorithm. It continuously "
            "estimates two parameters: the maximum bottleneck bandwidth (BtlBw) "
            "using a windowed max filter, and the minimum round-trip propagation "
            "time (RTprop) using a windowed min filter. It then paces sending "
            "at BtlBw and keeps inflight data near BDP = BtlBw * RTprop."
        ),
    },
    {
        "question": (
            "In the Cubic window growth function W(t) = C*(t-K)^3 + W_max, "
            "what does the parameter K represent?"
        ),
        "options": [
            "(a) The maximum number of segments the receiver can buffer",
            "(b) The time period it takes for the window to grow back to "
            "W_max after a reduction",
            "(c) The constant scaling factor for aggressive probing",
            "(d) The minimum RTT observed during the connection",
        ],
        "answer": "b",
        "explanation": (
            "K is computed as (W_max * beta / C)^(1/3), where beta is the "
            "multiplicative decrease factor (0.7 for Cubic) and C is the "
            "scaling constant (0.4). K represents the time origin shift so "
            "that W(K) = W_max, meaning the cubic function reaches the "
            "pre-loss window size exactly K seconds after the reduction."
        ),
    },
    {
        "question": (
            "For an HFT firm connecting to an exchange over a low-latency, "
            "low-loss 10 Gbps link with sub-millisecond RTT, which congestion "
            "algorithm would be the least appropriate and why?"
        ),
        "options": [
            "(a) BBR, because its bandwidth probing cycles introduce jitter "
            "that is unacceptable at microsecond timescales",
            "(b) Reno, because its linear AIMD growth takes far too long to "
            "fill a high-BDP pipe, and a single loss event causes severe "
            "throughput collapse",
            "(c) Cubic, because its cubic function is too computationally "
            "expensive for kernel-bypass network stacks",
            "(d) None of the above -- all three perform equally on low-latency "
            "links",
        ],
        "answer": "b",
        "explanation": (
            "Reno's additive increase of 1 MSS per RTT means filling a "
            "10 Gbps pipe takes thousands of RTTs. After a single loss, cwnd "
            "halves and must slowly climb back. In HFT contexts, firms often "
            "use kernel bypass (DPDK/RDMA) with custom or no congestion "
            "control, but among standard algorithms, Reno is the worst fit "
            "for high-BDP paths."
        ),
    },
]


# =============================================================================
# Exercise 1: Compare Reno vs Cubic cwnd After Loss
# =============================================================================

def exercise_1_reno_vs_cubic_recovery(cwnd_at_loss: int, num_rtts: int) -> dict:
    """
    Given the cwnd (in MSS) at the moment a loss is detected, compute the
    cwnd trajectory for both TCP Reno and TCP Cubic over the next num_rtts
    round-trip times.

    Reno behavior (AIMD):
        - On loss: new cwnd = cwnd_at_loss // 2  (integer division)
        - Each subsequent RTT: cwnd += 1  (additive increase of 1 MSS)

    Cubic behavior:
        - On loss: new cwnd = int(cwnd_at_loss * 0.7)  (beta = 0.7)
        - W_max = cwnd_at_loss (the pre-loss window)
        - C = 0.4, beta = 0.7
        - K = (W_max * beta / C) ** (1/3)
        - At each RTT t (starting from t=0 right after the loss):
            W(t) = int(C * (t - K)**3 + W_max)
            cwnd = max(W(t), 1)  -- never go below 1

    Args:
        cwnd_at_loss: The cwnd in MSS at the moment of loss detection.
        num_rtts: Number of RTTs to simulate after the loss.

    Returns:
        dict with:
            "reno_trajectory":  list of int -- cwnd values for RTTs 0..num_rtts-1
            "cubic_trajectory": list of int -- cwnd values for RTTs 0..num_rtts-1
            "reno_recovers_at": int or None -- first RTT index where Reno cwnd
                                >= cwnd_at_loss, or None if not reached
            "cubic_recovers_at": int or None -- first RTT index where Cubic cwnd
                                 >= cwnd_at_loss, or None if not reached
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Calculate Cubic cwnd at Time t
# =============================================================================

def exercise_2_cubic_cwnd(w_max: float, t: float,
                          c: float = 0.4, beta: float = 0.7) -> dict:
    """
    Implement the TCP Cubic window growth function and return detailed
    intermediate values.

    The Cubic growth function:
        K = (W_max * beta / C) ^ (1/3)
        W(t) = C * (t - K)^3 + W_max

    Args:
        w_max: The window size (in MSS) just before the last loss event.
        t: Elapsed time in seconds since the last loss event.
        c: Cubic scaling constant (default 0.4).
        beta: Multiplicative decrease factor (default 0.7).

    Returns:
        dict with:
            "k": float -- the computed K value (time to reach W_max)
            "w_cubic": float -- the Cubic window W(t) (may be fractional)
            "w_cubic_int": int -- int(W(t)), floored, minimum 1
            "w_after_reduction": float -- W_max * (1 - beta), the window
                                 right after loss
            "phase": str -- "concave" if t < K (below W_max, growing toward
                     it), "plateau" if t == K, or "convex" if t > K (above
                     W_max, probing for new capacity)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: Identify Algorithm from cwnd Trace
# =============================================================================

def exercise_3_identify_algorithm(cwnd_trace: list) -> dict:
    """
    Given a list of cwnd values observed over consecutive RTTs, classify
    the congestion control algorithm that most likely produced this trace.

    Classification rules (applied to the growth portion of the trace --
    ignore any initial drop which signals a loss event):

    Find the longest increasing subsequence starting from the beginning
    (or after the first drop). Analyze the growth pattern of that segment:

    - "reno": The differences between consecutive cwnd values are roughly
      constant (linear growth). Specifically, the standard deviation of
      the consecutive differences is <= 1.0.

    - "cubic": The differences between consecutive cwnd values change in
      a pattern consistent with cubic growth (slow near the inflection
      point, faster away from it). The standard deviation of consecutive
      differences is > 1.0, and the differences show a non-linear trend.

    - "bbr": The trace shows a repeating cyclical pattern -- cwnd
      increases for a few RTTs then decreases, then increases again.
      Detect this by checking if there are at least 2 direction changes
      (increase-to-decrease or decrease-to-increase) in the trace.

    Args:
        cwnd_trace: List of int cwnd values over consecutive RTTs.
                    Must have at least 4 elements.

    Returns:
        dict with:
            "algorithm": str -- "reno", "cubic", or "bbr"
            "confidence": str -- "high" or "medium"
            "reasoning": str -- brief explanation of why this classification
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: BBR Bandwidth Estimation
# =============================================================================

def exercise_4_bbr_estimation(samples: list) -> dict:
    """
    Given a series of delivery rate samples, estimate the bottleneck
    bandwidth and minimum RTT the way BBR does.

    Each sample is a dict with:
        "delivered_bytes": int -- total bytes delivered at this sample point
        "delivery_time_ms": float -- time elapsed for delivery (milliseconds)
        "rtt_ms": float -- observed RTT for this sample (milliseconds)

    BBR estimation:
        - Delivery rate for each sample = delivered_bytes / delivery_time_ms
          (in bytes per millisecond)
        - BtlBw (bottleneck bandwidth) = max of all delivery rates
          (windowed max filter)
        - RTprop (propagation delay) = min of all rtt_ms values
          (windowed min filter)
        - BDP = BtlBw * RTprop (in bytes, since BtlBw is bytes/ms and
          RTprop is ms)
        - Pacing rate = BtlBw (bytes per millisecond)

    Args:
        samples: List of delivery samples (at least 1 sample).

    Returns:
        dict with:
            "btl_bw_bytes_per_ms": float -- estimated bottleneck bandwidth
            "rtprop_ms": float -- estimated minimum RTT
            "bdp_bytes": float -- bandwidth-delay product in bytes
            "pacing_rate_mbps": float -- pacing rate in megabits per second
                                (btl_bw * 8 / 1000, converting bytes/ms
                                to megabits/second)
            "delivery_rates": list of float -- per-sample delivery rates
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Select Appropriate Algorithm for Scenario
# =============================================================================

def exercise_5_select_algorithm(scenario: dict) -> dict:
    """
    Given a network scenario, recommend the best congestion control
    algorithm and explain the reasoning.

    The scenario dict contains:
        "bandwidth_gbps": float -- link bandwidth in Gbps
        "rtt_ms": float -- round-trip time in milliseconds
        "loss_rate": float -- packet loss rate (0.0 to 1.0)
        "use_case": str -- one of "hft", "bulk_transfer", "web_browsing",
                    "video_streaming", "data_center"

    Selection logic:
        1. If loss_rate > 0.01 (>1%): recommend "bbr" -- it is
           model-based and does not treat every loss as congestion.
        2. If use_case == "data_center" and rtt_ms < 1.0: recommend
           "cubic" -- low-RTT data center traffic benefits from Cubic's
           RTT-independence and fast window recovery.
        3. If use_case == "hft": recommend "custom" -- HFT firms
           typically use kernel bypass with custom or no congestion
           control; among standard algorithms, "cubic" is the fallback.
        4. If bandwidth_gbps >= 1.0 and rtt_ms >= 10.0 (high BDP):
           recommend "bbr" -- it excels on high-BDP paths by not
           requiring loss to find capacity.
        5. If bandwidth_gbps >= 1.0: recommend "cubic" -- better than
           Reno on high-bandwidth links due to faster recovery.
        6. Otherwise: recommend "reno" -- simple and effective on
           low-bandwidth, low-RTT paths.

    Args:
        scenario: dict describing the network characteristics.

    Returns:
        dict with:
            "recommended": str -- "reno", "cubic", "bbr", or "custom"
            "bdp_bytes": float -- computed BDP in bytes
                         (bandwidth_gbps * 1e9 / 8 * rtt_ms / 1000)
            "reasoning": str -- explanation for the recommendation
            "alternatives": list of str -- other viable algorithms
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_reno_vs_cubic_recovery(cwnd_at_loss: int,
                                      num_rtts: int) -> dict:
    """Solution for Exercise 1."""
    w_max = cwnd_at_loss
    c = 0.4
    beta = 0.7
    k = (w_max * beta / c) ** (1.0 / 3.0)

    reno_cwnd = cwnd_at_loss // 2
    reno_trajectory = []
    reno_recovers_at = None

    for t in range(num_rtts):
        reno_trajectory.append(reno_cwnd)
        if reno_recovers_at is None and reno_cwnd >= cwnd_at_loss:
            reno_recovers_at = t
        reno_cwnd += 1

    cubic_trajectory = []
    cubic_recovers_at = None

    for t in range(num_rtts):
        w_cubic = int(c * (t - k) ** 3 + w_max)
        w_cubic = max(w_cubic, 1)
        cubic_trajectory.append(w_cubic)
        if cubic_recovers_at is None and w_cubic >= cwnd_at_loss:
            cubic_recovers_at = t

    return {
        "reno_trajectory": reno_trajectory,
        "cubic_trajectory": cubic_trajectory,
        "reno_recovers_at": reno_recovers_at,
        "cubic_recovers_at": cubic_recovers_at,
    }


def solution_2_cubic_cwnd(w_max: float, t: float,
                          c: float = 0.4, beta: float = 0.7) -> dict:
    """Solution for Exercise 2."""
    k = (w_max * beta / c) ** (1.0 / 3.0)
    w_cubic = c * (t - k) ** 3 + w_max
    w_after_reduction = w_max * (1 - beta)

    if abs(t - k) < 1e-9:
        phase = "plateau"
    elif t < k:
        phase = "concave"
    else:
        phase = "convex"

    return {
        "k": k,
        "w_cubic": w_cubic,
        "w_cubic_int": max(int(w_cubic), 1),
        "w_after_reduction": w_after_reduction,
        "phase": phase,
    }


def solution_3_identify_algorithm(cwnd_trace: list) -> dict:
    """Solution for Exercise 3."""
    # Check for BBR-like cyclical pattern first
    direction_changes = 0
    for i in range(2, len(cwnd_trace)):
        prev_diff = cwnd_trace[i - 1] - cwnd_trace[i - 2]
        curr_diff = cwnd_trace[i] - cwnd_trace[i - 1]
        if (prev_diff > 0 and curr_diff < 0) or \
           (prev_diff < 0 and curr_diff > 0):
            direction_changes += 1

    if direction_changes >= 2:
        return {
            "algorithm": "bbr",
            "confidence": "high" if direction_changes >= 3 else "medium",
            "reasoning": (
                f"Detected {direction_changes} direction changes in the "
                "cwnd trace, indicating cyclical probe/drain behavior "
                "characteristic of BBR's ProbeBW state."
            ),
        }

    # Find the growth segment (longest increasing run)
    diffs = []
    for i in range(1, len(cwnd_trace)):
        d = cwnd_trace[i] - cwnd_trace[i - 1]
        if d >= 0:
            diffs.append(d)
        else:
            break

    if len(diffs) < 2:
        # Not enough growth data; default to reno
        return {
            "algorithm": "reno",
            "confidence": "medium",
            "reasoning": (
                "Insufficient growth data in the trace to distinguish "
                "algorithms. Defaulting to Reno (linear)."
            ),
        }

    # Compute standard deviation of consecutive differences
    mean_diff = sum(diffs) / len(diffs)
    variance = sum((d - mean_diff) ** 2 for d in diffs) / len(diffs)
    std_dev = variance ** 0.5

    if std_dev <= 1.0:
        return {
            "algorithm": "reno",
            "confidence": "high" if std_dev <= 0.5 else "medium",
            "reasoning": (
                f"Growth differences have std_dev={std_dev:.2f} (<= 1.0), "
                "indicating constant additive increase of ~1 MSS per RTT, "
                "consistent with Reno's AIMD."
            ),
        }
    else:
        return {
            "algorithm": "cubic",
            "confidence": "high" if std_dev > 2.0 else "medium",
            "reasoning": (
                f"Growth differences have std_dev={std_dev:.2f} (> 1.0), "
                "indicating non-linear window growth consistent with "
                "Cubic's cubic function shape."
            ),
        }


def solution_4_bbr_estimation(samples: list) -> dict:
    """Solution for Exercise 4."""
    delivery_rates = []
    min_rtt = float("inf")

    for s in samples:
        rate = s["delivered_bytes"] / s["delivery_time_ms"]
        delivery_rates.append(rate)
        if s["rtt_ms"] < min_rtt:
            min_rtt = s["rtt_ms"]

    btl_bw = max(delivery_rates)
    bdp = btl_bw * min_rtt
    pacing_rate_mbps = btl_bw * 8.0 / 1000.0

    return {
        "btl_bw_bytes_per_ms": btl_bw,
        "rtprop_ms": min_rtt,
        "bdp_bytes": bdp,
        "pacing_rate_mbps": pacing_rate_mbps,
        "delivery_rates": delivery_rates,
    }


def solution_5_select_algorithm(scenario: dict) -> dict:
    """Solution for Exercise 5."""
    bw = scenario["bandwidth_gbps"]
    rtt = scenario["rtt_ms"]
    loss = scenario["loss_rate"]
    use_case = scenario["use_case"]

    bdp_bytes = bw * 1e9 / 8.0 * rtt / 1000.0

    if loss > 0.01:
        return {
            "recommended": "bbr",
            "bdp_bytes": bdp_bytes,
            "reasoning": (
                f"Loss rate {loss:.1%} exceeds 1%. Loss-based algorithms "
                "like Reno and Cubic will severely underperform because they "
                "interpret every loss as congestion. BBR's model-based "
                "approach tolerates non-congestion loss much better."
            ),
            "alternatives": ["cubic"],
        }

    if use_case == "data_center" and rtt < 1.0:
        return {
            "recommended": "cubic",
            "bdp_bytes": bdp_bytes,
            "reasoning": (
                f"Data center with sub-millisecond RTT ({rtt}ms). Cubic's "
                "RTT-independent growth function ensures fair bandwidth "
                "sharing among flows with varying RTTs within the DC. "
                "Its fast recovery also suits the low-latency environment."
            ),
            "alternatives": ["bbr"],
        }

    if use_case == "hft":
        return {
            "recommended": "custom",
            "bdp_bytes": bdp_bytes,
            "reasoning": (
                "HFT use case. Production HFT systems typically bypass the "
                "kernel TCP stack entirely (DPDK, RDMA, or raw sockets) and "
                "implement custom flow control tuned to the specific "
                "exchange protocol. Among standard algorithms, Cubic is the "
                "best fallback due to its fast recovery characteristics."
            ),
            "alternatives": ["cubic", "bbr"],
        }

    if bw >= 1.0 and rtt >= 10.0:
        return {
            "recommended": "bbr",
            "bdp_bytes": bdp_bytes,
            "reasoning": (
                f"High-BDP path ({bw} Gbps, {rtt}ms RTT, "
                f"BDP={bdp_bytes:.0f} bytes). BBR excels here because it "
                "probes for bandwidth without needing loss, filling the pipe "
                "faster and maintaining throughput despite bufferbloat."
            ),
            "alternatives": ["cubic"],
        }

    if bw >= 1.0:
        return {
            "recommended": "cubic",
            "bdp_bytes": bdp_bytes,
            "reasoning": (
                f"High bandwidth ({bw} Gbps) with moderate RTT ({rtt}ms). "
                "Cubic recovers from loss faster than Reno and grows the "
                "window more aggressively toward W_max, making it a better "
                "fit for modern high-speed links."
            ),
            "alternatives": ["bbr", "reno"],
        }

    return {
        "recommended": "reno",
        "bdp_bytes": bdp_bytes,
        "reasoning": (
            f"Low bandwidth ({bw} Gbps) and low RTT ({rtt}ms) path. "
            "Reno's simple AIMD is effective and well-tested for these "
            "conditions. The BDP is small enough that Reno can fill the "
            "pipe quickly with linear growth."
        ),
        "alternatives": ["cubic"],
    }


# =============================================================================
# SELF-TEST
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 28 Solutions: Congestion Algorithms (Reno, Cubic, BBR)")
    print("=" * 60)

    # -- Quiz --
    print("\n--- Quiz Answers ---")
    for i, q in enumerate(QUIZ, 1):
        print(f"  Q{i}: ({q['answer']}) {q['explanation'][:70]}...")

    # -- Solution 1: Reno vs Cubic Recovery --
    print("\n--- Solution 1: Reno vs Cubic Recovery ---")
    result1 = solution_1_reno_vs_cubic_recovery(cwnd_at_loss=100, num_rtts=60)
    print(f"  Reno trajectory (first 10):  {result1['reno_trajectory'][:10]}")
    print(f"  Cubic trajectory (first 10): {result1['cubic_trajectory'][:10]}")
    print(f"  Reno recovers at RTT:  {result1['reno_recovers_at']}")
    print(f"  Cubic recovers at RTT: {result1['cubic_recovers_at']}")
    assert result1["reno_trajectory"][0] == 50, (
        "Reno should halve cwnd on loss: 100 // 2 = 50"
    )
    assert result1["reno_trajectory"][1] == 51, (
        "Reno should add 1 MSS per RTT"
    )
    assert result1["reno_recovers_at"] == 50, (
        "Reno needs 50 RTTs to go from 50 back to 100"
    )
    assert result1["cubic_recovers_at"] is not None, (
        "Cubic should recover within 60 RTTs from cwnd=100"
    )
    assert result1["cubic_recovers_at"] < result1["reno_recovers_at"], (
        "Cubic should recover faster than Reno"
    )
    print("  Reno vs Cubic recovery assertions passed.")

    # -- Solution 2: Cubic cwnd Calculation --
    print("\n--- Solution 2: Cubic cwnd at Time t ---")
    # At t=0 (right after loss)
    r2_at_0 = solution_2_cubic_cwnd(w_max=100.0, t=0.0)
    print(f"  t=0: K={r2_at_0['k']:.3f}, W={r2_at_0['w_cubic']:.2f}, "
          f"phase={r2_at_0['phase']}")
    assert r2_at_0["phase"] == "concave", "t=0 should be in concave phase"
    assert r2_at_0["w_cubic"] < 100.0, "W(0) should be below W_max"

    # At t=K (should equal W_max)
    k_val = r2_at_0["k"]
    r2_at_k = solution_2_cubic_cwnd(w_max=100.0, t=k_val)
    print(f"  t=K: K={r2_at_k['k']:.3f}, W={r2_at_k['w_cubic']:.2f}, "
          f"phase={r2_at_k['phase']}")
    assert abs(r2_at_k["w_cubic"] - 100.0) < 0.01, (
        "W(K) should equal W_max"
    )
    assert r2_at_k["phase"] == "plateau", "t=K should be plateau phase"

    # At t > K (convex probing)
    r2_convex = solution_2_cubic_cwnd(w_max=100.0, t=k_val + 2.0)
    print(f"  t=K+2: W={r2_convex['w_cubic']:.2f}, "
          f"phase={r2_convex['phase']}")
    assert r2_convex["phase"] == "convex", "t > K should be convex phase"
    assert r2_convex["w_cubic"] > 100.0, "W(t>K) should exceed W_max"

    # Verify w_after_reduction
    assert abs(r2_at_0["w_after_reduction"] - 30.0) < 0.01, (
        "W_max * (1-0.7) = 100 * 0.3 = 30.0"
    )
    print("  Cubic cwnd assertions passed.")

    # -- Solution 3: Identify Algorithm --
    print("\n--- Solution 3: Identify Algorithm from Trace ---")
    # Reno-like trace: linear growth
    reno_trace = [50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60]
    r3_reno = solution_3_identify_algorithm(reno_trace)
    print(f"  Linear trace -> {r3_reno['algorithm']} "
          f"({r3_reno['confidence']})")
    assert r3_reno["algorithm"] == "reno", "Linear trace should be Reno"

    # Cubic-like trace: accelerating growth
    cubic_trace = [70, 71, 73, 76, 81, 88, 98, 112, 130, 153]
    r3_cubic = solution_3_identify_algorithm(cubic_trace)
    print(f"  Cubic trace -> {r3_cubic['algorithm']} "
          f"({r3_cubic['confidence']})")
    assert r3_cubic["algorithm"] == "cubic", (
        "Accelerating growth trace should be Cubic"
    )

    # BBR-like trace: cyclical
    bbr_trace = [100, 110, 120, 115, 105, 95, 100, 110, 120, 115, 105]
    r3_bbr = solution_3_identify_algorithm(bbr_trace)
    print(f"  Cyclical trace -> {r3_bbr['algorithm']} "
          f"({r3_bbr['confidence']})")
    assert r3_bbr["algorithm"] == "bbr", "Cyclical trace should be BBR"
    print("  Algorithm identification assertions passed.")

    # -- Solution 4: BBR Bandwidth Estimation --
    print("\n--- Solution 4: BBR Bandwidth Estimation ---")
    bbr_samples = [
        {"delivered_bytes": 15000, "delivery_time_ms": 10.0, "rtt_ms": 12.5},
        {"delivered_bytes": 20000, "delivery_time_ms": 10.0, "rtt_ms": 11.0},
        {"delivered_bytes": 18000, "delivery_time_ms": 10.0, "rtt_ms": 10.2},
        {"delivered_bytes": 22000, "delivery_time_ms": 10.0, "rtt_ms": 13.0},
        {"delivered_bytes": 19000, "delivery_time_ms": 10.0, "rtt_ms": 10.5},
    ]
    r4 = solution_4_bbr_estimation(bbr_samples)
    print(f"  BtlBw: {r4['btl_bw_bytes_per_ms']:.1f} bytes/ms")
    print(f"  RTprop: {r4['rtprop_ms']:.1f} ms")
    print(f"  BDP: {r4['bdp_bytes']:.0f} bytes")
    print(f"  Pacing rate: {r4['pacing_rate_mbps']:.2f} Mbps")
    assert r4["btl_bw_bytes_per_ms"] == 2200.0, (
        "Max delivery rate = 22000/10 = 2200 bytes/ms"
    )
    assert r4["rtprop_ms"] == 10.2, "Min RTT should be 10.2 ms"
    assert abs(r4["bdp_bytes"] - 2200.0 * 10.2) < 0.1, (
        "BDP = BtlBw * RTprop"
    )
    assert len(r4["delivery_rates"]) == 5, "Should have 5 delivery rates"
    print("  BBR estimation assertions passed.")

    # -- Solution 5: Select Algorithm --
    print("\n--- Solution 5: Select Algorithm for Scenario ---")

    # High-loss scenario
    s5_loss = solution_5_select_algorithm({
        "bandwidth_gbps": 1.0, "rtt_ms": 50.0,
        "loss_rate": 0.05, "use_case": "bulk_transfer",
    })
    print(f"  High loss (5%): {s5_loss['recommended']} -- "
          f"{s5_loss['reasoning'][:60]}...")
    assert s5_loss["recommended"] == "bbr", (
        "High loss rate should recommend BBR"
    )

    # Data center scenario
    s5_dc = solution_5_select_algorithm({
        "bandwidth_gbps": 10.0, "rtt_ms": 0.1,
        "loss_rate": 0.0001, "use_case": "data_center",
    })
    print(f"  Data center: {s5_dc['recommended']} -- "
          f"{s5_dc['reasoning'][:60]}...")
    assert s5_dc["recommended"] == "cubic", (
        "Low-RTT data center should recommend Cubic"
    )

    # HFT scenario
    s5_hft = solution_5_select_algorithm({
        "bandwidth_gbps": 10.0, "rtt_ms": 0.05,
        "loss_rate": 0.0, "use_case": "hft",
    })
    print(f"  HFT: {s5_hft['recommended']} -- "
          f"{s5_hft['reasoning'][:60]}...")
    assert s5_hft["recommended"] == "custom", (
        "HFT should recommend custom/kernel-bypass"
    )

    # High-BDP scenario
    s5_bdp = solution_5_select_algorithm({
        "bandwidth_gbps": 10.0, "rtt_ms": 100.0,
        "loss_rate": 0.001, "use_case": "video_streaming",
    })
    print(f"  High BDP: {s5_bdp['recommended']} -- "
          f"{s5_bdp['reasoning'][:60]}...")
    assert s5_bdp["recommended"] == "bbr", (
        "High-BDP path should recommend BBR"
    )

    # Low-bandwidth scenario
    s5_low = solution_5_select_algorithm({
        "bandwidth_gbps": 0.01, "rtt_ms": 5.0,
        "loss_rate": 0.001, "use_case": "web_browsing",
    })
    print(f"  Low BW: {s5_low['recommended']} -- "
          f"{s5_low['reasoning'][:60]}...")
    assert s5_low["recommended"] == "reno", (
        "Low bandwidth, low RTT should recommend Reno"
    )

    print("  Algorithm selection assertions passed.")

    print("\n" + "=" * 60)
    print("All Day 28 solutions executed and verified successfully.")
    print("=" * 60)
