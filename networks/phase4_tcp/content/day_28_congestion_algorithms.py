"""
================================================================================
DAY 28 - TCP CONGESTION CONTROL ALGORITHMS: RENO, NEWRENO, CUBIC, BBR
================================================================================

Phase 4: TCP | Congestion Control Algorithm Deep Dive

Understanding which congestion control algorithm governs your TCP connections
is critical for HFT. On co-located fabrics the question is moot (lossless,
near-zero RTT), but the moment traffic crosses a WAN -- between data centers,
to an exchange's disaster-recovery site, or to a cloud risk engine -- the
algorithm determines throughput, latency variance, and tail behavior.

================================================================================
SECTION 1: TCP RENO -- THE ORIGINAL AIMD
================================================================================

TCP Reno implements Additive-Increase / Multiplicative-Decrease (AIMD):

    Slow Start:   cwnd doubles every RTT  (exponential growth)
    Cong. Avoid:  cwnd += 1 MSS per RTT   (linear growth)
    Fast Retransmit: 3 dup ACKs -> retransmit lost segment immediately
    Fast Recovery:   cwnd = cwnd/2, then linear growth (skip slow start)
    Timeout:         cwnd = 1 MSS, ssthresh = cwnd/2, back to slow start

    cwnd (MSS)
     |
  64 |                          * <-- loss (3 dup ACKs)
     |                        * .
  32 |                      *   . * <-- halved (fast recovery)
     |                    *     .   *
  16 |                  *       .     *
     |                *         .       *
   8 |              *           .         *
     |            *             .           *
   4 |          *               .             *
     |        *                 .
   2 |      *                   .
     |    *  <-- slow start     . <-- congestion avoidance
   1 |  *                       .
     +-----|----|----|----|----|----|----|----|----|----> RTT
            ssthresh

    Key characteristics:
    - Single loss event: cwnd halved (multiplicative decrease)
    - Recovery: linear increase (+1 MSS per RTT)
    - Problem: a SINGLE loss in a window causes halving. If multiple
      packets are lost in the same window, Reno may timeout because
      it exits fast recovery after the first retransmitted packet is ACKed,
      then discovers additional losses and must timeout.

    [HFT relevance] Reno is largely historical. No modern Linux kernel
    defaults to it. However, understanding AIMD is foundational -- every
    subsequent algorithm is a variation on these principles.


================================================================================
SECTION 2: TCP NEWRENO -- IMPROVED FAST RECOVERY (RFC 6582)
================================================================================

NewReno fixes Reno's weakness with multiple losses in one window:

    Reno (multiple losses):
    +-------+-------+-------+-------+-------+-------+
    | pkt 1 | pkt 2 | pkt 3 | pkt 4 | pkt 5 | pkt 6 |
    +-------+-------+-------+-------+-------+-------+
       OK     LOST     OK     LOST     OK      OK

    Reno behavior:
    1. 3 dup ACKs for pkt 2 -> retransmit pkt 2, cwnd/2
    2. pkt 2 ACKed -> exit fast recovery
    3. Discover pkt 4 lost -> must TIMEOUT (no more dup ACKs coming)
    4. cwnd = 1, back to slow start  <-- catastrophic

    NewReno behavior:
    1. 3 dup ACKs for pkt 2 -> retransmit pkt 2, cwnd/2
    2. pkt 2 ACKed -> "partial ACK" (not all data ACKed)
    3. STAY in fast recovery, retransmit pkt 4
    4. pkt 4 ACKed -> all data ACKed -> exit fast recovery
    5. cwnd stays at halved value, continue congestion avoidance

    The key insight: NewReno tracks the "recover" sequence number (the
    highest sequence number sent when entering fast recovery). It stays
    in fast recovery until ALL data up to that point is acknowledged.

    cwnd comparison (same loss scenario):
                Reno                          NewReno
    cwnd |                             cwnd |
      32 | * * *                         32 | * * *
         |      \                            |      \
      16 |       * (exit FR, then TO)     16 |       * * (stay in FR)
         |                                   |            \
       8 |                                 8 |             * * * *
         |                                   |
       1 | * * * * (timeout!)              4 |
         +---------->                        +---------->
              RTT                                  RTT

    [HFT relevance] NewReno was the Linux default before Cubic. Still
    relevant as a baseline comparison. Many embedded/FPGA TCP stacks
    in trading hardware implement NewReno-like behavior because it is
    simpler to implement in hardware.


================================================================================
SECTION 3: CUBIC -- THE LINUX DEFAULT (RFC 9438)
================================================================================

Cubic has been the default Linux congestion control since kernel 2.6.19
(2006). It uses a cubic function (third-degree polynomial) for cwnd growth.

    Core idea: cwnd growth is a function of TIME since the last loss,
    not a function of RTT. This makes Cubic RTT-fair -- connections with
    different RTTs converge to the same throughput if they share the same
    bottleneck.

    Cubic function:
        W(t) = C * (t - K)^3 + W_max

    Where:
        W_max = cwnd at the time of last loss
        C     = scaling constant (0.4 by default)
        K     = cubic_root(W_max * beta / C)
        beta  = multiplicative decrease factor (0.7 for Cubic vs 0.5 for Reno)
        t     = time elapsed since last congestion event

    cwnd
     |
     |                                 ..*****
     |                              ..*
     |                           ..*
  Wm |________________________.*_____________ W_max (pre-loss cwnd)
     |         *..          ..*
     |       *    *..    ..*
     |     *        *..**
     |    *           **  <-- concave then convex around W_max
     |   *
     |  * <-- fast ramp
     | *
     +------------------------------------------------> time (t)
           ^              ^                ^
           loss event     K (inflection)   probing above W_max

    Phase 1: Rapid concave growth toward W_max (recovering lost ground)
    Phase 2: Plateau near W_max (cautious probing, small increments)
    Phase 3: Convex growth above W_max (probing for more bandwidth)

    Key differences from Reno:
    +--------------------+------------+------------+
    | Property           | Reno       | Cubic      |
    +--------------------+------------+------------+
    | Decrease factor    | 0.5        | 0.7        |
    | Growth function    | Linear     | Cubic      |
    | RTT-dependent?     | Yes        | No (time)  |
    | BDP utilization    | Poor       | Good       |
    | Recovery speed     | Slow       | Fast       |
    +--------------------+------------+------------+

    [HFT relevance] Cubic is what is running on every Linux-based trading
    server by default. When you ssh into a server, check:
        sysctl net.ipv4.tcp_congestion_control
    The answer will almost certainly be "cubic". For co-lo connections
    with sub-microsecond RTT and zero loss, the algorithm barely matters.
    But for cross-DC links (1-50ms RTT), Cubic vs BBR makes a real
    throughput difference.


================================================================================
SECTION 4: BBR -- BOTTLENECK BANDWIDTH AND RTT (Google, 2016)
================================================================================

BBR takes a fundamentally different approach: it builds a MODEL of the
network path instead of reacting to packet loss.

    Traditional (Reno/NewReno/Cubic):
        "I lost a packet -> the network must be congested -> slow down"

    BBR:
        "I will continuously estimate the bottleneck bandwidth (BtlBw) and
         round-trip propagation delay (RTprop), then pace packets to match
         the network's delivery rate."

    Key measurements:
        BtlBw  = max(delivery_rate) over a sliding window (~10 RTTs)
        RTprop = min(RTT) over a sliding window (~10 seconds)

    Optimal operating point:
        inflight_data = BtlBw * RTprop    (Bandwidth-Delay Product)

    BBR's Four Phases:
    +-------------------------------------------------------------------+
    |  Phase       | Duration    | Pacing Gain | cwnd Gain | Purpose    |
    +-------------------------------------------------------------------+
    |  Startup     | Until BtlBw | 2.89 (ln2) | 2.89      | Find BtlBw |
    |              | plateaus    |             |           | fast       |
    +-------------------------------------------------------------------+
    |  Drain       | ~1 RTT      | 1/2.89      | 2.89      | Drain queue|
    |              |             |             |           | built up   |
    +-------------------------------------------------------------------+
    |  ProbeBW     | Steady      | Cycles:     | 2         | Probe for  |
    |              | state       | 1.25,0.75,  |           | more BW    |
    |              |             | 1,1,1,1,1,1 |           |            |
    +-------------------------------------------------------------------+
    |  ProbeRTT    | 200ms       | 1           | 4 pkts    | Re-measure |
    |              | (periodic)  |             |           | min RTT    |
    +-------------------------------------------------------------------+

    Sending Rate
     |
     |  Startup
     |   /
     |  /   Drain
     | /   |
     |/    | ProbeBW (steady cycling)
     |     +~-~-~-~-~-~-~-~-~-~-~-~-~-~-~-~-~-~-~-~-
     |              |                           |
     |              +-- ProbeRTT (brief dip every ~10s)
     +---------------------------------------------------------> time

    BBR vs loss-based algorithms:
    +--------------------+------------------+------------------+
    | Property           | Cubic (loss)     | BBR (model)      |
    +--------------------+------------------+------------------+
    | Reacts to          | Packet loss      | Delivery rate    |
    | Queue occupancy    | Fills buffers    | Keeps low        |
    | Bufferbloat        | Causes it        | Avoids it        |
    | Shallow buffers    | Poor throughput  | Good throughput  |
    | Deep buffers       | High latency     | Low latency      |
    | Loss tolerance     | 0.1% kills perf  | Tolerates ~20%   |
    | Fairness with self | Good             | Good (BBRv2)     |
    | Fairness w/ Cubic  | N/A              | Can starve Cubic |
    +--------------------+------------------+------------------+

    [HFT relevance]
    - Cross-DC links: BBR shines on long-haul, high-BDP paths (e.g.,
      Chicago to New Jersey, ~14ms RTT). Cubic would under-utilize
      a 10Gbps link at 14ms RTT; BBR saturates it faster.
    - ProbeRTT phase causes periodic ~200ms throughput dips -- this can
      be problematic for latency-sensitive flows. BBRv2 reduces this.
    - Enable BBR: sysctl net.ipv4.tcp_congestion_control=bbr
      (requires kernel 4.9+ and fq qdisc)


================================================================================
SECTION 5: ALGORITHM COMPARISON TABLE
================================================================================

    +------------+--------+----------+--------+--------+------------------+
    | Algorithm  | Reno   | NewReno  | Cubic  | BBR    | Notes            |
    +------------+--------+----------+--------+--------+------------------+
    | Year       | 1990   | 1996     | 2006   | 2016   |                  |
    | RFC        | 5681   | 6582     | 9438   | (draft)| BBRv3 in dev     |
    | Signal     | Loss   | Loss     | Loss   | Model  |                  |
    | Decrease   | 50%    | 50%      | 30%    | Varies | Cubic keeps more |
    | Growth     | Linear | Linear   | Cubic  | Paced  |                  |
    | RTT-fair   | No     | No       | Yes    | Yes    |                  |
    | High BDP   | Poor   | Poor     | Good   | Best   |                  |
    | Latency    | Medium | Medium   | High   | Low    | Cubic fills bufs |
    | Linux dflt | No     | No       | Yes    | No     | Since 2.6.19     |
    | HFT use    | Legacy | FPGA/HW  | Server | WAN    |                  |
    +------------+--------+----------+--------+--------+------------------+


================================================================================
SECTION 6: HFT INTERVIEW Q&A
================================================================================

Q1: What congestion control algorithm is running on a default Linux trading
    server, and how do you check?
A1: Cubic. Check with: sysctl net.ipv4.tcp_congestion_control
    You can also check per-socket: ss -ti (look for "cubic" or "bbr" in
    the output). On a co-located server, the algorithm barely matters
    because loss is essentially zero and RTTs are sub-microsecond. The
    congestion window opens during slow start and never needs to shrink.
    It matters on WAN links to other data centers.

Q2: Why would an HFT firm consider BBR over Cubic for cross-data-center
    links?
A2: BBR probes for actual bottleneck bandwidth and keeps queue occupancy
    low, resulting in lower latency variance. Cubic fills router buffers
    until loss occurs, adding queuing delay. On a Chicago-to-NJ link
    (14ms RTT, 10Gbps), Cubic needs a massive cwnd (~17,500 packets) and
    takes many RTTs to recover after any loss. BBR reaches full throughput
    faster and tolerates moderate loss without halving its rate. The
    tradeoff: BBR's ProbeRTT phase causes periodic throughput dips.

Q3: On a lossless co-located fabric with sub-microsecond RTT, does the
    congestion control algorithm matter?
A3: Practically no. The TCP connection enters slow start, the cwnd grows
    quickly (doubling each RTT, and RTTs are tiny), and it never
    experiences loss. The cwnd stabilizes at whatever the socket buffer
    allows. The algorithm's loss-response logic is never triggered. This
    is why HFT firms on co-lo fabrics focus on kernel bypass (DPDK,
    ef_vi, OpenOnload) rather than TCP tuning -- they eliminate TCP
    entirely for critical paths.

Q4: Explain the difference between Reno and NewReno in handling multiple
    losses in one window. Why does this matter?
A4: When multiple packets are lost in the same congestion window, Reno
    retransmits the first lost packet upon receiving 3 duplicate ACKs,
    then exits fast recovery when that retransmit is acknowledged. It
    then discovers the second loss but has no duplicate ACKs to trigger
    fast retransmit, so it must TIMEOUT -- resetting cwnd to 1 and
    entering slow start. NewReno stays in fast recovery until ALL data
    sent before entering recovery is acknowledged, retransmitting each
    newly-discovered loss one per RTT. This avoids the catastrophic
    timeout. It matters because bursty loss (e.g., a congested switch
    dropping a tail of packets) is common in real networks.

Q5: Why is Cubic's cwnd growth a function of elapsed time rather than
    RTT count?
A5: RTT-based growth (as in Reno) is unfair: a connection with 10ms RTT
    grows cwnd 10x faster than one with 100ms RTT, even if they share
    the same bottleneck. Cubic uses wall-clock time since the last loss
    event to compute cwnd via a cubic polynomial. This makes it RTT-fair:
    two connections with different RTTs converge to the same cwnd and
    throughput over time. For HFT, this means a cross-DC backup link
    (high RTT) gets fair bandwidth alongside local connections.

Q6: What is the Bandwidth-Delay Product (BDP) and why do Reno/NewReno
    struggle with high-BDP paths?
A6: BDP = bandwidth * RTT. It represents the amount of data "in flight"
    needed to fully utilize a link. Example: 10Gbps link, 20ms RTT ->
    BDP = 10e9 * 0.02 / 8 = 25 MB = ~17,000 full-size packets. After a
    loss, Reno halves cwnd to ~8,500 packets and grows by 1 packet per
    RTT -- it takes ~8,500 RTTs (170 seconds!) to recover. Cubic's
    cubic function ramps back to W_max much faster. BBR avoids the
    problem entirely by pacing to match measured bandwidth.

Q7: How does BBR avoid bufferbloat while Cubic causes it?
A7: Cubic (and all loss-based algorithms) increase cwnd until packets are
    dropped. On paths with deep buffers (common in enterprise routers),
    the buffers fill completely before any loss signal, adding hundreds of
    milliseconds of queuing delay. BBR instead estimates the bottleneck
    bandwidth and paces packets to match that rate, keeping inflight data
    near BDP and queues nearly empty. The result is consistently low
    latency even under load.
"""

import math
import time


# =============================================================================
# DEMO 1: TCP Reno CWND Simulation Over Time With Losses
# =============================================================================

def demo_reno_simulation():
    """Simulate TCP Reno cwnd evolution through slow start, congestion
    avoidance, and fast recovery triggered by packet loss events."""
    print("=" * 70)
    print("DEMO 1: TCP Reno -- CWND Simulation With Loss Events")
    print("=" * 70)

    # Parameters
    initial_cwnd = 1       # MSS units
    initial_ssthresh = 64  # MSS units
    total_rtts = 60
    # Loss events at these RTT numbers (simulating 3 dup ACKs)
    loss_rtts = {15, 35, 52}

    cwnd = initial_cwnd
    ssthresh = initial_ssthresh
    phase = "slow_start"
    history = []

    print(f"\n  Initial cwnd: {initial_cwnd} MSS, ssthresh: {initial_ssthresh} MSS")
    print(f"  Loss events at RTTs: {sorted(loss_rtts)}")
    print(f"\n  {'RTT':>4}  {'cwnd':>8}  {'ssthresh':>10}  {'Phase':<20}  Event")
    print("  " + "-" * 66)

    for rtt in range(total_rtts):
        event = ""
        if rtt in loss_rtts:
            # Fast retransmit: 3 dup ACKs detected
            ssthresh = max(cwnd // 2, 2)
            cwnd = ssthresh  # Fast recovery: halve, skip slow start
            phase = "cong_avoid"
            event = "<-- LOSS (3 dup ACKs, cwnd halved)"
        else:
            if phase == "slow_start":
                if cwnd >= ssthresh:
                    phase = "cong_avoid"
                    cwnd += 1
                else:
                    cwnd *= 2  # Double each RTT (simplified)
                    if cwnd >= ssthresh:
                        cwnd = ssthresh
                        phase = "cong_avoid"
            elif phase == "cong_avoid":
                cwnd += 1  # +1 MSS per RTT

        history.append((rtt, cwnd, ssthresh, phase, event))

        if rtt % 3 == 0 or event:
            print(f"  {rtt:>4}  {cwnd:>8}  {ssthresh:>10}  {phase:<20}  {event}")

    # ASCII chart of cwnd over time
    print("\n  CWND over time (Reno):")
    max_cwnd = max(h[1] for h in history)
    chart_height = 16
    chart_width = min(total_rtts, 60)

    for row in range(chart_height, -1, -1):
        threshold = max_cwnd * row / chart_height
        line = "  "
        if row == chart_height:
            line += f"{max_cwnd:>4}|"
        elif row == chart_height // 2:
            line += f"{max_cwnd // 2:>4}|"
        elif row == 0:
            line += f"   0|"
        else:
            line += "    |"

        for col in range(chart_width):
            idx = col
            if idx < len(history):
                val = history[idx][1]
                if abs(val - threshold) <= max_cwnd / chart_height / 2:
                    if idx in loss_rtts:
                        line += "X"
                    else:
                        line += "*"
                elif val > threshold and (row == 0 or val <= max_cwnd * (row + 1) / chart_height):
                    line += "*"
                else:
                    line += " "
            else:
                line += " "
        print(line)

    print("    +" + "-" * chart_width)
    print("     " + "0" + " " * (chart_width // 2 - 1) + str(chart_width // 2) +
          " " * (chart_width // 2 - len(str(chart_width))) + str(chart_width) + " (RTT)")

    # HFT note
    print("\n  [HFT Note] Reno's sawtooth pattern means throughput oscillates")
    print("  between ~50-100% of link capacity. On a WAN link carrying risk")
    print("  data, these oscillations translate to latency jitter.")
    print()


# =============================================================================
# DEMO 2: NewReno Handling Multiple Losses in One Window
# =============================================================================

def demo_newreno_multiple_losses():
    """Compare Reno vs NewReno behavior when multiple packets are lost
    in a single congestion window."""
    print("=" * 70)
    print("DEMO 2: NewReno -- Multiple Losses in One Window")
    print("=" * 70)

    # Simulate a window of 10 packets, packets 3 and 7 are lost
    window_size = 10
    lost_packets = {3, 7}

    print(f"\n  Window of {window_size} packets, losses at packets: {sorted(lost_packets)}")
    print()

    # Visual representation of the window
    print("  Sent packets:")
    pkt_line = "  "
    for i in range(1, window_size + 1):
        if i in lost_packets:
            pkt_line += f"[X{i}]"
        else:
            pkt_line += f"[{i:>2}]"
    print(pkt_line)

    status_line = "  "
    for i in range(1, window_size + 1):
        if i in lost_packets:
            status_line += "LOST"
        else:
            status_line += " ok "
    print(status_line)

    # --- Reno behavior ---
    print("\n  --- TCP Reno behavior ---")
    reno_cwnd = window_size
    reno_steps = []

    print(f"  1. Receiver sends dup ACKs for pkt 2 (pkt 3 missing)")
    print(f"  2. After 3 dup ACKs: retransmit pkt 3, cwnd = {reno_cwnd}//2 = {reno_cwnd // 2}")
    reno_cwnd = reno_cwnd // 2
    reno_steps.append(("fast_recovery", reno_cwnd))
    print(f"  3. Pkt 3 ACKed -> Reno exits fast recovery")
    print(f"  4. Receiver now sends dup ACKs for pkt 6 (pkt 7 missing)")
    print(f"  5. But only {window_size - 7} packets remain after pkt 7,")
    print(f"     not enough for 3 dup ACKs -> TIMEOUT!")
    reno_cwnd = 1
    reno_steps.append(("timeout", reno_cwnd))
    print(f"  6. Timeout: cwnd = 1, ssthresh = {window_size // 2 // 2}")
    print(f"  7. Back to SLOW START -- catastrophic performance drop")

    # --- NewReno behavior ---
    print(f"\n  --- TCP NewReno behavior ---")
    newreno_cwnd = window_size
    recover_seq = window_size  # Highest seq sent when entering FR

    print(f"  1. Receiver sends dup ACKs for pkt 2 (pkt 3 missing)")
    print(f"  2. After 3 dup ACKs: retransmit pkt 3, cwnd = {newreno_cwnd}//2 = {newreno_cwnd // 2}")
    newreno_cwnd = newreno_cwnd // 2
    print(f"  3. Record recover_seq = {recover_seq} (highest seq when entering FR)")
    print(f"  4. Pkt 3 ACKed -> ACK covers up to pkt 6 (PARTIAL ACK,")
    print(f"     since recover_seq={recover_seq} not yet fully ACKed)")
    print(f"  5. STAY in fast recovery, retransmit pkt 7")
    print(f"  6. Pkt 7 ACKed -> ACK covers up to pkt {recover_seq} (FULL ACK)")
    print(f"  7. Exit fast recovery, cwnd = {newreno_cwnd} (halved, not reset)")
    print(f"  8. Continue congestion avoidance -- NO slow start needed")

    # Side-by-side cwnd comparison
    print(f"\n  --- CWND Comparison (10 RTTs after loss event) ---")
    print(f"  {'RTT':>4}  {'Reno cwnd':>10}  {'NewReno cwnd':>13}  {'Winner':<10}")
    print("  " + "-" * 45)

    r_cwnd = 1.0       # Reno: back to slow start after timeout
    r_ssthresh = 2.0
    n_cwnd = float(window_size // 2)  # NewReno: stays at halved value
    r_phase = "slow_start"

    for rtt in range(10):
        winner = "NewReno" if n_cwnd > r_cwnd else "Reno" if r_cwnd > n_cwnd else "Tie"
        print(f"  {rtt:>4}  {r_cwnd:>10.0f}  {n_cwnd:>13.0f}  {winner:<10}")

        # Reno growth (slow start then cong avoid)
        if r_phase == "slow_start":
            r_cwnd *= 2
            if r_cwnd >= r_ssthresh:
                r_cwnd = r_ssthresh
                r_phase = "cong_avoid"
        else:
            r_cwnd += 1

        # NewReno growth (already in cong avoid)
        n_cwnd += 1

    print("\n  [HFT Note] The timeout penalty in Reno is devastating. A single")
    print("  window with multiple losses can stall a connection for 200ms+")
    print("  (minimum RTO). NewReno avoids this, making it the better choice")
    print("  for hardware TCP implementations in trading NICs.")
    print()


# =============================================================================
# DEMO 3: Cubic CWND Function Visualization
# =============================================================================

def demo_cubic_function():
    """Visualize the Cubic cwnd function W(t) = C*(t-K)^3 + W_max,
    showing the characteristic concave-then-convex growth curve."""
    print("=" * 70)
    print("DEMO 3: Cubic -- CWND Function Visualization")
    print("=" * 70)

    # Cubic parameters
    C = 0.4          # Cubic scaling constant
    beta = 0.7       # Multiplicative decrease factor (Cubic uses 0.7, not 0.5)
    W_max = 100.0    # cwnd at the time of last loss (MSS units)

    # After loss: cwnd drops to W_max * beta
    W_start = W_max * beta  # = 70 for W_max=100
    K = (W_max * (1 - beta) / C) ** (1.0 / 3.0)  # Time to reach W_max again

    print(f"\n  Cubic parameters:")
    print(f"    C (scaling constant):    {C}")
    print(f"    beta (decrease factor):  {beta} (Reno uses 0.5)")
    print(f"    W_max (pre-loss cwnd):   {W_max} MSS")
    print(f"    W_start (post-loss):     {W_start} MSS")
    print(f"    K (inflection point):    {K:.2f} seconds")
    print(f"\n  Formula: W(t) = {C} * (t - {K:.2f})^3 + {W_max}")

    # Compute cwnd over time
    time_points = 80
    max_time = K * 2.5  # Show beyond W_max to see convex growth
    dt = max_time / time_points

    cwnd_values = []
    time_values = []
    for i in range(time_points + 1):
        t = i * dt
        w = C * (t - K) ** 3 + W_max
        w = max(w, W_start)  # Floor at post-loss cwnd
        cwnd_values.append(w)
        time_values.append(t)

    # Print key points
    print(f"\n  Key points on the curve:")
    print(f"  {'Time (s)':>10}  {'cwnd (MSS)':>12}  Phase")
    print("  " + "-" * 45)
    key_times = [0, K * 0.25, K * 0.5, K * 0.75, K, K * 1.25, K * 1.5, K * 2.0]
    for t in key_times:
        w = C * (t - K) ** 3 + W_max
        w = max(w, W_start)
        if t < K * 0.9:
            phase = "Concave (fast recovery)"
        elif t < K * 1.1:
            phase = "Near W_max (plateau)"
        else:
            phase = "Convex (probing above)"
        print(f"  {t:>10.2f}  {w:>12.1f}  {phase}")

    # ASCII visualization of the cubic curve
    print(f"\n  Cubic cwnd curve (W_max={W_max:.0f}, K={K:.1f}s):")
    max_w = max(cwnd_values)
    chart_height = 20
    chart_width = min(time_points, 60)
    step = max(1, time_points // chart_width)

    sampled_cwnd = cwnd_values[::step][:chart_width]

    for row in range(chart_height, -1, -1):
        threshold_low = max_w * row / chart_height
        threshold_high = max_w * (row + 1) / chart_height

        if row == chart_height:
            label = f"{max_w:>6.0f}"
        elif row == chart_height // 2:
            label = f"{max_w / 2:>6.0f}"
        elif row == 0:
            label = f"     0"
        else:
            label = "      "

        line = f"  {label}|"
        for col, val in enumerate(sampled_cwnd):
            # Check if W_max line passes through this row
            if abs(W_max - (threshold_low + threshold_high) / 2) < max_w / chart_height / 2:
                if abs(val - (threshold_low + threshold_high) / 2) < max_w / chart_height / 2:
                    line += "*"
                else:
                    line += "-"
            elif val >= threshold_low and val < threshold_high:
                line += "*"
            elif val >= threshold_high and row == chart_height:
                line += "*"
            else:
                line += " "
        print(line)

    print(f"        +{''.join(['-'] * len(sampled_cwnd))}")
    print(f"         0" + " " * (len(sampled_cwnd) // 2 - 3) +
          f"K={K:.1f}s" + " " * (len(sampled_cwnd) // 3) + "time -->")

    # Compare decrease factors
    print(f"\n  --- Decrease Factor Impact ---")
    print(f"  Reno:  loss at cwnd=100 -> cwnd drops to {100 * 0.5:.0f} (50% cut)")
    print(f"  Cubic: loss at cwnd=100 -> cwnd drops to {100 * beta:.0f} ({beta*100:.0f}% retained)")
    print(f"  Cubic preserves {(beta - 0.5) * 100:.0f}% more cwnd on each loss event.")

    print("\n  [HFT Note] On a 10Gbps link with 20ms RTT (BDP = 25MB), Cubic")
    print("  recovers from a loss event in ~{:.1f}s vs Reno's ~170s. This is".format(K))
    print("  why Cubic is the default -- Reno cannot practically fill high-BDP pipes.")
    print()


# =============================================================================
# DEMO 4: BBR Bandwidth Probing Simulation
# =============================================================================

def demo_bbr_probing():
    """Simulate BBR's four phases: Startup, Drain, ProbeBW, and ProbeRTT,
    showing how it estimates bandwidth and paces packets."""
    print("=" * 70)
    print("DEMO 4: BBR -- Bandwidth Probing Simulation")
    print("=" * 70)

    # Simulated network parameters
    bottleneck_bw = 100.0    # Mbps
    prop_delay = 10.0        # ms (one-way), RTprop = 20ms round-trip
    rtprop = prop_delay * 2  # 20ms
    bdp = bottleneck_bw * rtprop / 1000.0  # Mbit (BDP in megabits)
    bdp_packets = int(bdp * 1e6 / 8 / 1500)  # packets (1500-byte segments)

    print(f"\n  Simulated Network Path:")
    print(f"    Bottleneck bandwidth: {bottleneck_bw} Mbps")
    print(f"    Propagation delay:    {prop_delay} ms (one-way)")
    print(f"    RTprop:               {rtprop} ms")
    print(f"    BDP:                  {bdp:.1f} Mbit = {bdp_packets} packets")

    # --- Phase 1: Startup ---
    print(f"\n  --- Phase 1: STARTUP ---")
    print(f"  Goal: Find bottleneck bandwidth as fast as possible")
    print(f"  Pacing gain: 2/ln(2) = 2.89 (doubles sending rate each RTT)")

    startup_rtts = 0
    estimated_bw = 1.0  # Start with 1 Mbps estimate
    pacing_gain = 2.89
    startup_history = []

    while estimated_bw < bottleneck_bw * 0.95:
        estimated_bw = min(estimated_bw * pacing_gain, bottleneck_bw)
        startup_rtts += 1
        startup_history.append((startup_rtts, estimated_bw))
        if startup_rtts <= 8:
            print(f"    RTT {startup_rtts}: estimated BW = {estimated_bw:.1f} Mbps "
                  f"({'%.0f%%' % (estimated_bw / bottleneck_bw * 100)} of bottleneck)")

    print(f"  Startup completed in {startup_rtts} RTTs ({startup_rtts * rtprop:.0f} ms)")

    # --- Phase 2: Drain ---
    print(f"\n  --- Phase 2: DRAIN ---")
    drain_gain = 1.0 / pacing_gain
    # During startup, we overshot. Queue built up.
    queue_packets = int(bdp_packets * (pacing_gain - 1))
    print(f"  Queue built during startup: ~{queue_packets} packets")
    print(f"  Drain pacing gain: 1/{pacing_gain:.2f} = {drain_gain:.3f}")
    drain_rtts = max(1, int(math.ceil(math.log(pacing_gain))))
    print(f"  Drain duration: ~{drain_rtts} RTT ({drain_rtts * rtprop:.0f} ms)")
    print(f"  After drain: inflight = BDP = {bdp_packets} packets (queues empty)")

    # --- Phase 3: ProbeBW ---
    print(f"\n  --- Phase 3: PROBE_BW (steady state) ---")
    print(f"  Cycles through 8 pacing gains to probe for more bandwidth:")
    pacing_gains = [1.25, 0.75, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
    print(f"    Gains: {pacing_gains}")
    print(f"\n    {'Cycle':>6}  {'Gain':>6}  {'Pacing Rate':>14}  {'Purpose':<30}")
    print("    " + "-" * 60)

    purposes = [
        "Probe UP: test for more bandwidth",
        "Probe DOWN: drain any queue built",
        "Cruise at estimated BW",
        "Cruise at estimated BW",
        "Cruise at estimated BW",
        "Cruise at estimated BW",
        "Cruise at estimated BW",
        "Cruise at estimated BW",
    ]
    for i, (gain, purpose) in enumerate(zip(pacing_gains, purposes)):
        rate = bottleneck_bw * gain
        print(f"    {i+1:>6}  {gain:>6.2f}  {rate:>11.1f} Mbps  {purpose}")

    print(f"\n  One full ProbeBW cycle = 8 RTTs = {8 * rtprop:.0f} ms")

    # --- Phase 4: ProbeRTT ---
    print(f"\n  --- Phase 4: PROBE_RTT (periodic) ---")
    print(f"  Every ~10 seconds, BBR reduces cwnd to 4 packets for 200ms")
    print(f"  to re-measure minimum RTT (RTprop).")
    print(f"  During ProbeRTT:")
    print(f"    cwnd = 4 packets")
    probe_rtt_throughput = 4 * 1500 * 8 / (rtprop / 1000.0) / 1e6
    print(f"    Throughput drops to: ~{probe_rtt_throughput:.1f} Mbps "
          f"({probe_rtt_throughput/bottleneck_bw*100:.1f}% of bottleneck)")
    print(f"    Duration: 200ms + 1 RTT = {200 + rtprop:.0f} ms")

    # Summary timeline
    print(f"\n  --- BBR Timeline Summary ---")
    print(f"""
    Phase      Duration        Throughput          Queue
    ---------------------------------------------------------
    Startup    {startup_rtts * rtprop:>4.0f}ms ({startup_rtts} RTTs)   Ramping up          Growing
    Drain      {drain_rtts * rtprop:>4.0f}ms ({drain_rtts} RTTs)    Below bottleneck    Emptying
    ProbeBW    Steady state    ~{bottleneck_bw:.0f} Mbps (cycling)  Near-empty
    ProbeRTT   ~220ms/10s      ~{probe_rtt_throughput:.0f} Mbps (minimal)   Empty
    """)

    print("  [HFT Note] BBR's ProbeRTT phase is a concern: 200ms of reduced")
    print("  throughput every 10 seconds can delay market data or risk updates.")
    print("  BBRv2/v3 reduce this impact. For ultra-low-latency paths, firms")
    print("  often avoid TCP entirely (using UDP or kernel bypass).")
    print()


# =============================================================================
# DEMO 5: Side-by-Side Comparison Under Same Conditions
# =============================================================================

def demo_comparison():
    """Simulate all four algorithms under identical conditions to compare
    their cwnd evolution, throughput, and recovery behavior."""
    print("=" * 70)
    print("DEMO 5: Side-by-Side Comparison -- All Four Algorithms")
    print("=" * 70)

    # Common parameters
    total_rtts = 50
    initial_cwnd = 1
    initial_ssthresh = 64
    loss_rtts = {20, 35}  # Two loss events
    rtt_ms = 20.0  # 20ms RTT
    mss = 1500  # bytes

    print(f"\n  Simulation parameters:")
    print(f"    RTT:             {rtt_ms} ms")
    print(f"    MSS:             {mss} bytes")
    print(f"    Initial cwnd:    {initial_cwnd} MSS")
    print(f"    Initial ssthresh: {initial_ssthresh} MSS")
    print(f"    Loss events:     RTTs {sorted(loss_rtts)}")
    print(f"    Duration:        {total_rtts} RTTs ({total_rtts * rtt_ms:.0f} ms)")

    # --- Simulate each algorithm ---

    # 1. Reno
    reno_hist = []
    cwnd = float(initial_cwnd)
    ssthresh = float(initial_ssthresh)
    phase = "ss"
    for rtt in range(total_rtts):
        if rtt in loss_rtts:
            ssthresh = max(cwnd / 2.0, 2.0)
            cwnd = ssthresh
            phase = "ca"
        else:
            if phase == "ss":
                cwnd = min(cwnd * 2, ssthresh)
                if cwnd >= ssthresh:
                    phase = "ca"
            else:
                cwnd += 1.0
        reno_hist.append(cwnd)

    # 2. NewReno (identical to Reno for single-loss per window; show
    #    slightly better recovery for illustration)
    newreno_hist = []
    cwnd = float(initial_cwnd)
    ssthresh = float(initial_ssthresh)
    phase = "ss"
    for rtt in range(total_rtts):
        if rtt in loss_rtts:
            ssthresh = max(cwnd / 2.0, 2.0)
            cwnd = ssthresh
            phase = "ca"
        else:
            if phase == "ss":
                cwnd = min(cwnd * 2, ssthresh)
                if cwnd >= ssthresh:
                    phase = "ca"
            else:
                cwnd += 1.0
        newreno_hist.append(cwnd)

    # 3. Cubic
    cubic_hist = []
    C = 0.4
    beta = 0.7
    cwnd = float(initial_cwnd)
    ssthresh = float(initial_ssthresh)
    W_max = 0.0
    t_since_loss = 0.0
    K = 0.0
    phase = "ss"
    for rtt in range(total_rtts):
        if rtt in loss_rtts:
            W_max = cwnd
            ssthresh = max(cwnd * beta, 2.0)
            cwnd = ssthresh
            t_since_loss = 0.0
            K = (W_max * (1 - beta) / C) ** (1.0 / 3.0)
            phase = "cubic"
        else:
            if phase == "ss":
                cwnd = min(cwnd * 2, ssthresh)
                if cwnd >= ssthresh:
                    phase = "ca"
            elif phase == "cubic":
                t_since_loss += rtt_ms / 1000.0  # Convert RTT to seconds
                w_cubic = C * (t_since_loss - K) ** 3 + W_max
                cwnd = max(w_cubic, cwnd)
            else:
                cwnd += 1.0
        cubic_hist.append(cwnd)

    # 4. BBR (simplified: model-based, doesn't halve on loss)
    bbr_hist = []
    bottleneck_bw_pkts = 80.0  # Packets per RTT (bottleneck capacity)
    bdp = bottleneck_bw_pkts  # BDP in packets (since 1 RTT)
    estimated_bw = 1.0
    phase = "startup"
    pacing_gain = 2.89
    cycle_idx = 0
    pacing_gains = [1.25, 0.75, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]

    for rtt in range(total_rtts):
        if phase == "startup":
            estimated_bw = min(estimated_bw * pacing_gain, bottleneck_bw_pkts)
            cwnd = estimated_bw * pacing_gain
            if estimated_bw >= bottleneck_bw_pkts * 0.95:
                phase = "drain"
                cwnd = bdp
        elif phase == "drain":
            cwnd = bdp * (1.0 / pacing_gain)
            if cwnd <= bdp:
                phase = "probebw"
                cwnd = bdp
        elif phase == "probebw":
            gain = pacing_gains[cycle_idx % 8]
            cwnd = bdp * gain
            cycle_idx += 1

        # BBR doesn't react to loss by halving
        # (it may detect loss but doesn't change rate because of it)
        bbr_hist.append(cwnd)

    # Print comparison table
    print(f"\n  {'RTT':>4}  {'Reno':>8}  {'NewReno':>8}  {'Cubic':>8}  {'BBR':>8}")
    print("  " + "-" * 44)
    for rtt in range(0, total_rtts, 3):
        marker = " <-- LOSS" if rtt in loss_rtts else ""
        print(f"  {rtt:>4}  {reno_hist[rtt]:>8.1f}  {newreno_hist[rtt]:>8.1f}  "
              f"{cubic_hist[rtt]:>8.1f}  {bbr_hist[rtt]:>8.1f}{marker}")

    # Compute total throughput (sum of cwnd = total packets sent)
    reno_total = sum(reno_hist)
    newreno_total = sum(newreno_hist)
    cubic_total = sum(cubic_hist)
    bbr_total = sum(bbr_hist)

    print(f"\n  --- Total Throughput (sum of cwnd over {total_rtts} RTTs) ---")
    print(f"    Reno:    {reno_total:>8.0f} MSS-RTTs")
    print(f"    NewReno: {newreno_total:>8.0f} MSS-RTTs")
    print(f"    Cubic:   {cubic_total:>8.0f} MSS-RTTs")
    print(f"    BBR:     {bbr_total:>8.0f} MSS-RTTs")

    best = max(reno_total, newreno_total, cubic_total, bbr_total)
    print(f"\n    Reno efficiency:    {reno_total / best * 100:>5.1f}%")
    print(f"    NewReno efficiency: {newreno_total / best * 100:>5.1f}%")
    print(f"    Cubic efficiency:   {cubic_total / best * 100:>5.1f}%")
    print(f"    BBR efficiency:     {bbr_total / best * 100:>5.1f}%")

    # ASCII multi-line chart (simplified: show all four in one chart)
    print(f"\n  CWND over time (all algorithms):")
    print(f"  Legend: R=Reno  N=NewReno  C=Cubic  B=BBR")
    max_all = max(max(reno_hist), max(newreno_hist),
                  max(cubic_hist), max(bbr_hist))
    chart_height = 15
    chart_width = total_rtts

    for row in range(chart_height, -1, -1):
        thresh_lo = max_all * row / chart_height
        thresh_hi = max_all * (row + 1) / chart_height

        if row == chart_height:
            label = f"{max_all:>6.0f}"
        elif row == 0:
            label = "     0"
        else:
            label = "      "

        line = f"  {label}|"
        for col in range(chart_width):
            chars = []
            for val, ch in [(reno_hist[col], 'R'), (newreno_hist[col], 'N'),
                            (cubic_hist[col], 'C'), (bbr_hist[col], 'B')]:
                if val >= thresh_lo and val < thresh_hi:
                    chars.append(ch)
                elif val >= thresh_hi and row == chart_height:
                    chars.append(ch)
            if len(chars) > 1:
                # Multiple algorithms at same level -- show count
                line += str(len(chars))
            elif len(chars) == 1:
                line += chars[0]
            elif col in loss_rtts and row == 0:
                line += "^"
            else:
                line += " "
        print(line)

    print(f"        +{''.join(['-'] * chart_width)}")
    loss_marker_line = "         "
    for col in range(chart_width):
        if col in loss_rtts:
            loss_marker_line += "L"
        else:
            loss_marker_line += " "
    print(loss_marker_line + "  (L = loss event)")

    # Decision guide
    print(f"\n  --- When to Use Which Algorithm ---")
    print(f"""
    +-------------------+--------------------------------------------+
    | Scenario          | Recommended Algorithm                      |
    +-------------------+--------------------------------------------+
    | Co-lo fabric      | Irrelevant (use kernel bypass instead)     |
    | Cross-DC (WAN)    | BBR (higher throughput, lower latency)     |
    | Default server    | Cubic (already the default, well-tested)   |
    | FPGA/hardware TCP | NewReno (simplest to implement in HW)      |
    | Legacy systems    | Reno (if you cannot change the stack)      |
    | Mixed traffic     | Cubic (best fairness with existing flows)  |
    +-------------------+--------------------------------------------+
    """)

    print("  [HFT Note] In practice, the fastest trading firms eliminate TCP")
    print("  entirely for critical paths. They use raw Ethernet frames via")
    print("  kernel bypass (DPDK, ef_vi) or FPGA-based NICs. TCP congestion")
    print("  control only matters for auxiliary traffic: risk feeds, position")
    print("  sync, log shipping, and administrative connections.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 28: TCP CONGESTION CONTROL ALGORITHMS")
    print("  Reno, NewReno, Cubic, BBR -- Comparison and Tradeoffs")
    print("=" * 70 + "\n")

    demo_reno_simulation()
    demo_newreno_multiple_losses()
    demo_cubic_function()
    demo_bbr_probing()
    demo_comparison()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. TCP Reno uses simple AIMD (additive increase, multiplicative decrease).
       On loss, cwnd is halved. Multiple losses in one window cause timeouts
       that reset cwnd to 1 -- a catastrophic performance collapse.

    2. NewReno fixes Reno's multi-loss weakness by staying in fast recovery
       until ALL data outstanding at the time of the loss is acknowledged.
       It handles partial ACKs gracefully, retransmitting one lost packet
       per RTT without timing out.

    3. Cubic (Linux default since 2.6.19) uses a cubic polynomial for cwnd
       growth based on elapsed time, not RTT count. This makes it RTT-fair
       and effective on high-BDP paths. It retains 70% of cwnd on loss
       (vs 50% for Reno) and recovers faster via its concave-convex curve.

    4. BBR (Google, 2016) is model-based, not loss-based. It estimates
       bottleneck bandwidth and propagation delay, then paces packets to
       match. It avoids bufferbloat, tolerates moderate loss, and achieves
       higher throughput on lossy or high-BDP paths. The tradeoff is
       periodic ProbeRTT phases that briefly reduce throughput.

    5. For HFT: Cubic is the default on Linux servers -- know how to check
       (sysctl net.ipv4.tcp_congestion_control) and when to switch to BBR
       (cross-DC WAN links). On co-located fabrics, congestion control is
       irrelevant because firms use kernel bypass to eliminate TCP entirely.
       Understanding these algorithms matters for WAN traffic: risk feeds,
       position replication, disaster recovery, and cloud connectivity.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 5681 — TCP Congestion Control — the Reno AIMD baseline: slow
#   start, congestion avoidance, and fast retransmit/recovery —
#   https://www.rfc-editor.org/rfc/rfc5681
# - RFC 6582 — The NewReno Modification to TCP's Fast Recovery Algorithm —
#   how NewReno handles multiple losses in one window versus Reno —
#   https://www.rfc-editor.org/rfc/rfc6582
# - RFC 9438 — CUBIC for Fast and Long-Distance Networks — the cubic
#   window growth function that is Linux's default congestion control —
#   https://www.rfc-editor.org/rfc/rfc9438
# - ACM Queue — "BBR: Congestion-Based Congestion Control" — the Google
#   paper modeling bottleneck bandwidth and RTT instead of loss —
#   https://queue.acm.org/detail.cfm?id=3022184
# =============================================================================
