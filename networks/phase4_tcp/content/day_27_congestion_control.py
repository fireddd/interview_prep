"""
Day 27: TCP Congestion Control
===============================

Topics Covered:
    1. Congestion Window (cwnd) and Slow Start
    2. Slow Start Threshold (ssthresh) and Congestion Avoidance
    3. Fast Retransmit and Fast Recovery
    4. AIMD (Additive Increase, Multiplicative Decrease)
    5. Timeout vs. 3-Duplicate-ACK Loss Response

=============================================================================
SECTION 1: CONGESTION WINDOW (cwnd) AND SLOW START
=============================================================================

TCP congestion control prevents the sender from overwhelming the network.
The sender maintains a congestion window (cwnd) that limits how much
unacknowledged data can be in flight. The effective send window is:

    effective_window = min(cwnd, receiver_advertised_window)

Slow Start:
    - Initial cwnd = 1 MSS (or up to 10 MSS per RFC 6928)
    - For every ACK received, cwnd += 1 MSS
    - This means cwnd DOUBLES every RTT (exponential growth)
    - Continues until cwnd >= ssthresh, then switches to congestion avoidance

    RTT 0:  cwnd = 1 MSS   -> send 1 segment,  get 1 ACK  -> cwnd = 2
    RTT 1:  cwnd = 2 MSS   -> send 2 segments, get 2 ACKs -> cwnd = 4
    RTT 2:  cwnd = 4 MSS   -> send 4 segments, get 4 ACKs -> cwnd = 8
    RTT 3:  cwnd = 8 MSS   -> send 8 segments, get 8 ACKs -> cwnd = 16
    ...

    cwnd
    (MSS)
     64 |                                              *
     32 |                                  *
     16 |                      *
      8 |              *
      4 |          *
      2 |      *
      1 |  *
        +--+---+---+---+---+---+---+---+---> RTT
           0   1   2   3   4   5   6   7

    Despite the name "slow start," growth is exponential -- it was named
    in contrast to TCP's original behavior of dumping the entire window
    at once. The growth feels slow only because it starts from 1 MSS.

    [HFT Relevance] After a TCP reconnect, cwnd resets to 1 MSS. The
    first order on a fresh connection can only send 1 MSS (~1460 bytes)
    before waiting for an ACK. At 100us RTT within a colo, this adds
    100us+ to the first order -- an eternity in HFT. Firms pre-warm
    connections by sending heartbeats to grow cwnd before it is needed.


=============================================================================
SECTION 2: SSTHRESH AND CONGESTION AVOIDANCE
=============================================================================

Slow Start Threshold (ssthresh):
    - Initial value is typically very large (e.g., 65535 bytes or infinity)
    - When cwnd >= ssthresh, TCP transitions from slow start to
      congestion avoidance
    - After a loss event, ssthresh is updated (see Section 3)

Congestion Avoidance (AIMD -- Additive Increase phase):
    - cwnd increases by 1 MSS per RTT (linear growth)
    - Implementation: for each ACK, cwnd += MSS * (MSS / cwnd)
    - This is the "additive increase" in AIMD

    cwnd
    (MSS)
     40 |                                                    * LOSS!
     38 |                                                *
     36 |                                            *
     34 |                                        *
     32 |                                    *
     30 |                                *
     28 |                            *
     26 |                        *
     24 |                    *
     22 |                *
     20 |            * <- ssthresh reached, switch to linear growth
     16 |        *
      8 |    *
      4 |  *
      2 | *
      1 |*
        +--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+----> RTT
         0  1  2  3  4  5  6  7  8  9  10 ...


=============================================================================
SECTION 3: FAST RETRANSMIT AND FAST RECOVERY
=============================================================================

Two types of loss events trigger different responses:

1. TIMEOUT (severe congestion signal):
    - ssthresh = cwnd / 2
    - cwnd = 1 MSS
    - Re-enter slow start
    - This is the "multiplicative decrease" to near-zero

2. THREE DUPLICATE ACKs (mild congestion signal -- fast retransmit):
    - Retransmit the lost segment immediately (don't wait for timeout)
    - ssthresh = cwnd / 2
    - cwnd = ssthresh + 3 MSS (fast recovery)
    - Enter congestion avoidance (NOT slow start)
    - This is the "multiplicative decrease" to half

    The key insight: 3 duplicate ACKs mean the network is still
    delivering segments (just one was lost), so the situation is less
    dire than a timeout (where nothing is getting through).

    The Classic Sawtooth Pattern (AIMD):

    cwnd
    (MSS)
     40 |        /\
     35 |       /  \          /\
     30 |      /    \        /  \          /\
     25 |     /      \      /    \        /  \
     20 |    /        +----/      \      /    \
     15 |   /         ^    |       +----/      \
     10 |  /     3 dup ACK |       ^    |       +---
      5 | /    ssthresh=20 |  3 dup ACK |       ^
      1 |/                 v       ssth |  3 dup ACK
        +--+--+--+--+--+--+--+--+--+--+--+--+--+--+-> RTT
                halve & recover      halve & recover

    Timeout vs 3-Dup-ACK Response:

    Event            | ssthresh update  | cwnd reset    | Next phase
    -----------------+------------------+---------------+-----------------
    Timeout          | ssthresh=cwnd/2  | cwnd = 1 MSS  | Slow start
    3 Dup ACKs       | ssthresh=cwnd/2  | cwnd = cwnd/2 | Congestion avoid
    -----------------+------------------+---------------+-----------------

    [HFT Relevance] On co-located networks with dedicated switches,
    congestion is nearly non-existent. But interviewers test whether
    you understand the mechanism. A timeout on a colo network usually
    indicates a hardware fault, not congestion. Fast retransmit can
    still trigger from packet reordering on multi-path networks.


=============================================================================
SECTION 4: AIMD AND THE SAWTOOTH
=============================================================================

AIMD = Additive Increase, Multiplicative Decrease

    - Additive Increase: cwnd += 1 MSS per RTT (congestion avoidance)
    - Multiplicative Decrease: cwnd = cwnd / 2 (on loss)

    AIMD is provably fair -- multiple flows sharing a bottleneck link
    converge to equal bandwidth shares over time. This is a key
    theoretical property of TCP congestion control.

    Why not MIMD (multiplicative increase, multiplicative decrease)?
    MIMD does not converge to fairness -- a flow that starts with more
    bandwidth keeps a proportionally larger share.

    Full Lifecycle Diagram:

    cwnd
    (MSS)
     32 |                           /\
        |                          / |\
        |                         /  | \  3 dup ACKs: cwnd halved
     16 |              /\        /   |  +-------
        |             / |\      /    |  ^       \
        |            /  | \    /     | ssth=16   \
      8 |        /\ /   |  +-/      |             \
        |       / |/    |  ^ |      |              \
      4 |      /  +     | ssth=8    |               +--
        |     /   ^     |   |       |               ^
      2 |    /  ssth=4  |   |       |          Timeout!
      1 |---/           |   |       |          cwnd=1, ssth=2
        +--+--+--+--+--+--+--+--+--+--+--+--+--+--+---> time
         SS  CA  3DA  SS  CA  3DA  SS  CA    TO  SS

        SS=Slow Start, CA=Congestion Avoidance,
        3DA=3 Dup ACKs, TO=Timeout


=============================================================================
SECTION 5: HFT INTERVIEW Q&A
=============================================================================

Q1: Why does TCP slow start hurt HFT after a connection reset?
A1: After a TCP reset or new connection, cwnd starts at 1 MSS (typically
    1460 bytes). The sender can only transmit 1 segment before waiting
    for an ACK. On a co-located network with 5-50us RTT, this means:
    - 1st RTT: send 1 segment
    - 2nd RTT: send 2 segments
    - 3rd RTT: send 4 segments
    Even with fast RTTs, it takes several round trips to ramp up to full
    throughput. For a burst of orders after market open, this delay can
    cost real money. HFT firms pre-warm connections with heartbeat
    traffic so cwnd is already large when orders need to flow.

Q2: What is the difference between cwnd and the receive window?
A2: cwnd is maintained by the sender and limits how much data the sender
    can inject into the network (congestion control). The receive window
    (rwnd) is advertised by the receiver and limits how much data the
    receiver can buffer (flow control). The effective window is
    min(cwnd, rwnd). In HFT, both are tuned: large socket buffers for
    rwnd, and pre-warmed connections for cwnd.

Q3: Why does TCP use AIMD instead of AIAD or MIMD?
A3: AIMD (Additive Increase, Multiplicative Decrease) is the only
    strategy among these that is provably convergent to fairness. AIAD
    (Additive Increase, Additive Decrease) oscillates without converging.
    MIMD (Multiplicative Increase, Multiplicative Decrease) maintains
    existing unfairness -- a flow with 2x bandwidth keeps 2x after
    decrease. AIMD's asymmetry (slow increase, fast decrease) is key
    to its convergence properties.

Q4: On a dedicated co-located network, does congestion control matter?
A4: In practice, no -- dedicated switches with sufficient bandwidth
    should never congest. But understanding it matters because:
    (a) Interview question -- firms test conceptual understanding.
    (b) Connections to external endpoints (exchanges, clearinghouses)
        traverse shared infrastructure where congestion can occur.
    (c) Slow start still applies on fresh/reconnected connections even
        on uncongested networks -- the sender does not know the path
        is clear until it probes.
    (d) Some firms disable congestion control entirely using custom
        kernel modules or kernel bypass (DPDK/ef_vi), sending at
        line rate without cwnd limitations.

Q5: What is the initial window size in modern TCP implementations?
A5: RFC 6928 (2013) increased the initial cwnd from 1-4 MSS to 10 MSS
    (about 14600 bytes). Google proposed this based on data showing most
    web objects fit in 10 segments. For HFT, even IW=10 may be
    insufficient for large bursts, which is why connection pre-warming
    and persistent connections are standard practice.

Q6: How does fast retransmit improve latency compared to timeout?
A6: A retransmission timeout (RTO) is typically 200ms minimum (often
    1 second initially). Waiting for RTO on a lost packet adds enormous
    latency. Fast retransmit triggers after just 3 duplicate ACKs --
    which can arrive within 3 RTTs (microseconds on a colo network).
    The difference: ~200ms (timeout) vs ~15us (3 dup ACKs at 5us RTT).
    In HFT, an RTO can cause missed fills on thousands of orders.

Q7: What happens to cwnd when TCP detects ECN (Explicit Congestion
    Notification)?
A7: ECN allows routers to signal congestion without dropping packets.
    When TCP receives a CE (Congestion Experienced) mark, it reacts
    similarly to a 3-dup-ACK event: ssthresh = cwnd/2, cwnd = cwnd/2.
    No retransmission is needed since no packet was lost. ECN is
    valuable in HFT environments because it avoids the latency cost
    of actual packet loss and retransmission.
"""

import struct
import time


# =============================================================================
# DEMO 1: Slow Start Simulation
# =============================================================================

def demo_slow_start():
    """Simulate TCP slow start showing exponential cwnd growth."""
    print("=" * 70)
    print("DEMO 1: Slow Start -- Exponential cwnd Growth")
    print("=" * 70)

    mss = 1460  # Maximum Segment Size in bytes
    cwnd = 1    # Start at 1 MSS
    ssthresh = 64  # Slow start threshold in MSS

    print(f"\nInitial cwnd: {cwnd} MSS ({cwnd * mss} bytes)")
    print(f"ssthresh: {ssthresh} MSS ({ssthresh * mss} bytes)")
    print(f"MSS: {mss} bytes")
    print()

    # [HFT] After reconnect, cwnd=1 MSS -- only 1460 bytes before waiting
    # for an ACK. A single order message is typically 50-200 bytes, but
    # the RTT penalty on each send is what kills latency.

    print(f"{'RTT':>4} | {'cwnd (MSS)':>10} | {'cwnd (bytes)':>12} | "
          f"{'Segments Sent':>13} | {'Phase':<20}")
    print("-" * 75)

    history = []
    for rtt in range(10):
        if cwnd >= ssthresh:
            break

        segments_sent = cwnd
        phase = "Slow Start (2x/RTT)"
        print(f"{rtt:>4} | {cwnd:>10} | {cwnd * mss:>12,} | "
              f"{segments_sent:>13} | {phase}")
        history.append((rtt, cwnd))

        # In slow start, each ACK increases cwnd by 1 MSS.
        # Since we send 'cwnd' segments and get 'cwnd' ACKs,
        # cwnd doubles each RTT.
        cwnd = cwnd * 2

    print(f"\nReached ssthresh ({ssthresh} MSS) at RTT {len(history)}")
    print(f"Transition to congestion avoidance (linear growth)")

    # ASCII graph of slow start growth
    print(f"\n--- Slow Start cwnd Growth ---")
    max_cwnd = max(c for _, c in history)
    graph_width = 50
    for rtt_val, cwnd_val in history:
        bar_len = int((cwnd_val / max_cwnd) * graph_width)
        bar = "#" * bar_len
        print(f"  RTT {rtt_val}: {bar} {cwnd_val} MSS")

    # [HFT] Time to reach usable window at different RTTs
    print(f"\n--- HFT Impact: Time to reach 64 MSS window ---")
    for rtt_us in [5, 50, 100, 500]:
        # cwnd doubles each RTT, need log2(64) = 6 RTTs
        rtts_needed = 6  # 1 -> 2 -> 4 -> 8 -> 16 -> 32 -> 64
        total_us = rtts_needed * rtt_us
        print(f"  RTT={rtt_us:>4}us: {rtts_needed} RTTs = {total_us:>5}us "
              f"({total_us/1000:.1f}ms) to reach 64 MSS")
    print()


# =============================================================================
# DEMO 2: Congestion Avoidance Phase
# =============================================================================

def demo_congestion_avoidance():
    """Simulate congestion avoidance with linear cwnd growth."""
    print("=" * 70)
    print("DEMO 2: Congestion Avoidance -- Linear cwnd Growth (AIMD)")
    print("=" * 70)

    mss = 1460
    ssthresh = 16  # Start congestion avoidance at 16 MSS
    cwnd = 1       # Start from slow start

    print(f"\nPhase 1: Slow start from cwnd=1 to ssthresh={ssthresh}")
    print(f"Phase 2: Congestion avoidance from ssthresh={ssthresh} onward")
    print()

    print(f"{'RTT':>4} | {'cwnd (MSS)':>10} | {'Phase':<25} | {'Growth':<15}")
    print("-" * 65)

    history = []
    for rtt in range(35):
        if cwnd < ssthresh:
            phase = "Slow Start"
            growth = f"x2 ({cwnd}->{min(cwnd*2, ssthresh)})"
            history.append((rtt, cwnd, "SS"))
            cwnd = min(cwnd * 2, ssthresh)
        else:
            phase = "Congestion Avoidance"
            growth = f"+1 ({cwnd}->{cwnd+1})"
            history.append((rtt, cwnd, "CA"))
            # Additive increase: +1 MSS per RTT
            cwnd += 1

        if rtt < 10 or rtt % 3 == 0:
            print(f"{rtt:>4} | {cwnd:>10} | {phase:<25} | {growth}")

        if cwnd > 40:
            history.append((rtt + 1, cwnd, "CA"))
            break

    # ASCII graph showing the transition
    print(f"\n--- cwnd Growth: Slow Start -> Congestion Avoidance ---")
    max_cwnd = max(c for _, c, _ in history)
    for rtt_val, cwnd_val, phase in history:
        bar_len = int((cwnd_val / max_cwnd) * 50)
        marker = "*" if phase == "SS" else "+"
        bar = marker * bar_len
        label = "<- ssthresh" if cwnd_val == ssthresh and phase == "SS" else ""
        print(f"  RTT {rtt_val:>2}: {bar} {cwnd_val} {label}")

    print(f"\n  Note the sharp transition from exponential (*) to linear (+)")
    print(f"  growth at ssthresh = {ssthresh} MSS")
    print()


# =============================================================================
# DEMO 3: Fast Retransmit / Fast Recovery
# =============================================================================

def demo_fast_retransmit():
    """Simulate fast retransmit and fast recovery on 3 duplicate ACKs."""
    print("=" * 70)
    print("DEMO 3: Fast Retransmit / Fast Recovery")
    print("=" * 70)

    mss = 1460
    cwnd = 32   # Current cwnd when loss occurs
    ssthresh = 64  # Current ssthresh (will be updated)

    print(f"\nScenario: Sender has cwnd={cwnd} MSS, sending segments...")
    print(f"Segment #5 is lost. Receiver keeps ACKing segment #4.\n")

    # Simulate the sequence of events
    events = [
        ("Sender sends segments 1-32",        None,    None,  None),
        ("Segment 5 is LOST in transit",       None,    None,  None),
        ("Receiver gets seg 1, ACKs 2",        "ACK 2", None,  None),
        ("Receiver gets seg 2, ACKs 3",        "ACK 3", None,  None),
        ("Receiver gets seg 3, ACKs 4",        "ACK 4", None,  None),
        ("Receiver gets seg 4, ACKs 5",        "ACK 5", None,  None),
        ("Receiver gets seg 6 (gap!), DupACK", "ACK 5", "dup_ack_1", None),
        ("Receiver gets seg 7 (gap!), DupACK", "ACK 5", "dup_ack_2", None),
        ("Receiver gets seg 8 (gap!), DupACK", "ACK 5", "dup_ack_3", None),
    ]

    dup_ack_count = 0
    print(f"{'Event':<42} | {'ACK':>6} | {'Action':<25}")
    print("-" * 80)

    for desc, ack, flag, _ in events:
        action = ""
        if flag == "dup_ack_1":
            dup_ack_count = 1
            action = f"Dup ACK #{dup_ack_count}"
        elif flag == "dup_ack_2":
            dup_ack_count = 2
            action = f"Dup ACK #{dup_ack_count}"
        elif flag == "dup_ack_3":
            dup_ack_count = 3
            action = f"Dup ACK #{dup_ack_count} -> RETRANSMIT!"

        ack_str = ack if ack else ""
        print(f"{desc:<42} | {ack_str:>6} | {action}")

    # Fast retransmit and fast recovery
    old_cwnd = cwnd
    ssthresh = cwnd // 2
    cwnd = ssthresh + 3  # Fast recovery: half + 3 (for the 3 dup ACKs)

    print(f"\n--- Fast Retransmit Triggered ---")
    print(f"  Before: cwnd = {old_cwnd} MSS, ssthresh = 64 MSS")
    print(f"  Action: Retransmit segment 5 immediately (no timeout wait)")
    print(f"  Update: ssthresh = {old_cwnd} / 2 = {old_cwnd // 2} MSS")
    print(f"  Update: cwnd = ssthresh + 3 = {old_cwnd // 2 + 3} MSS (fast recovery)")
    print(f"  After:  cwnd = {cwnd} MSS, ssthresh = {ssthresh} MSS")
    print(f"  Phase:  Enter congestion avoidance (NOT slow start)")

    # Compare with what timeout would do
    print(f"\n--- If This Were a Timeout Instead ---")
    print(f"  ssthresh = {old_cwnd} / 2 = {old_cwnd // 2} MSS")
    print(f"  cwnd = 1 MSS  (reset to minimum!)")
    print(f"  Phase: Re-enter slow start from cwnd=1")
    print(f"  Much more aggressive -- assumes severe congestion")

    # [HFT] The difference matters: fast recovery stays near operational
    # throughput, while timeout drops to near zero.
    print(f"\n  [HFT Note] Timeout penalty on a 100us RTT network:")
    print(f"    Default RTO min = 200ms = 200,000us")
    print(f"    That is 2000x the RTT -- an absurd penalty for HFT.")
    print(f"    Fast retransmit triggers in ~3 RTTs = ~300us instead.")
    print()


# =============================================================================
# DEMO 4: Full Congestion Control Lifecycle with ASCII Graph
# =============================================================================

def demo_full_lifecycle():
    """Simulate a full congestion control lifecycle with loss events."""
    print("=" * 70)
    print("DEMO 4: Full Congestion Control Lifecycle")
    print("=" * 70)

    mss = 1460
    cwnd = 1
    ssthresh = 32  # Initial ssthresh
    max_rtts = 55

    # Define loss events: (rtt, type)
    # "3dup" = 3 duplicate ACKs, "timeout" = retransmission timeout
    loss_events = {
        20: "3dup",
        35: "3dup",
        48: "timeout",
    }

    history = []
    phase_log = []

    print(f"\nSimulating {max_rtts} RTTs with loss events at RTTs "
          f"{sorted(loss_events.keys())}")
    print(f"Initial: cwnd=1 MSS, ssthresh={ssthresh} MSS\n")

    print(f"{'RTT':>4} | {'cwnd':>5} | {'ssthresh':>8} | {'Phase':<22} | {'Event'}")
    print("-" * 75)

    for rtt in range(max_rtts):
        event = ""

        # Check for loss event
        if rtt in loss_events:
            loss_type = loss_events[rtt]
            if loss_type == "3dup":
                event = "3 DUP ACKs -> fast retransmit"
                ssthresh = max(cwnd // 2, 2)
                cwnd = ssthresh  # Fast recovery
            elif loss_type == "timeout":
                event = "TIMEOUT -> reset to 1 MSS"
                ssthresh = max(cwnd // 2, 2)
                cwnd = 1  # Reset to 1 MSS

        # Record state
        if cwnd < ssthresh:
            phase = "Slow Start"
        else:
            phase = "Congestion Avoidance"
        history.append((rtt, cwnd, phase))

        if event or rtt < 8 or rtt % 4 == 0:
            print(f"{rtt:>4} | {cwnd:>5} | {ssthresh:>8} | {phase:<22} | {event}")

        # Grow cwnd
        if cwnd < ssthresh:
            cwnd = min(cwnd * 2, ssthresh)  # Slow start: double
        else:
            cwnd += 1  # Congestion avoidance: +1 per RTT

    # ASCII art graph
    print(f"\n--- cwnd Over Time (ASCII Graph) ---")
    max_cwnd = max(c for _, c, _ in history)
    graph_height = 20
    graph_width = min(max_rtts, 55)

    # Build the graph
    for row in range(graph_height, 0, -1):
        threshold = (row / graph_height) * max_cwnd
        label = f"{int(threshold):>3} |"
        line = ""
        for col in range(graph_width):
            if col < len(history):
                _, cwnd_val, _ = history[col]
                if abs(cwnd_val - threshold) < (max_cwnd / graph_height / 2):
                    if col in loss_events:
                        line += "X"  # Loss event marker
                    else:
                        line += "*"
                elif cwnd_val >= threshold:
                    line += " "
                else:
                    line += " "
            else:
                line += " "
        print(f"  {label}{line}")

    print(f"      +{''.join(['-' for _ in range(graph_width)])}")
    # RTT axis labels
    axis = "       "
    for i in range(0, graph_width, 5):
        axis += f"{i:<5}"
    print(axis + " RTT")

    # Mark loss events
    print(f"\n  Legend: * = cwnd value, X = loss event")
    for rtt_val, loss_type in sorted(loss_events.items()):
        _, cwnd_at_loss, _ = history[rtt_val]
        response = ("cwnd halved, congestion avoidance"
                     if loss_type == "3dup"
                     else "cwnd=1, slow start")
        print(f"    RTT {rtt_val}: {loss_type} (cwnd was {cwnd_at_loss}) -> {response}")
    print()


# =============================================================================
# DEMO 5: Timeout vs 3-Dup-ACK Loss Response Comparison
# =============================================================================

def demo_loss_comparison():
    """Compare TCP behavior after timeout vs 3 duplicate ACKs."""
    print("=" * 70)
    print("DEMO 5: Timeout vs 3-Dup-ACK Loss Response")
    print("=" * 70)

    mss = 1460
    initial_cwnd = 40  # cwnd at time of loss
    rtts_to_simulate = 30

    print(f"\nBoth scenarios start with cwnd = {initial_cwnd} MSS at time of loss.")
    print(f"We compare recovery trajectories over {rtts_to_simulate} RTTs.\n")

    # Scenario 1: Timeout
    cwnd_timeout = 1
    ssthresh_timeout = initial_cwnd // 2  # 20

    timeout_history = []
    for rtt in range(rtts_to_simulate):
        timeout_history.append(cwnd_timeout)
        if cwnd_timeout < ssthresh_timeout:
            cwnd_timeout = min(cwnd_timeout * 2, ssthresh_timeout)
        else:
            cwnd_timeout += 1

    # Scenario 2: 3 Duplicate ACKs (fast recovery)
    ssthresh_3dup = initial_cwnd // 2  # 20
    cwnd_3dup = ssthresh_3dup  # Start at half (fast recovery)

    dup_ack_history = []
    for rtt in range(rtts_to_simulate):
        dup_ack_history.append(cwnd_3dup)
        cwnd_3dup += 1  # Already in congestion avoidance

    # Side-by-side comparison table
    print(f"{'RTT':>4} | {'Timeout cwnd':>12} | {'3-Dup-ACK cwnd':>14} | "
          f"{'Difference':>10} | {'Timeout Phase':<18}")
    print("-" * 75)

    for rtt in range(min(20, rtts_to_simulate)):
        t_cwnd = timeout_history[rtt]
        d_cwnd = dup_ack_history[rtt]
        diff = d_cwnd - t_cwnd
        phase = ("Slow Start" if t_cwnd < ssthresh_timeout
                 else "Cong. Avoidance")
        print(f"{rtt:>4} | {t_cwnd:>12} | {d_cwnd:>14} | {diff:>+10} | {phase}")

    # Calculate time to recover to original cwnd
    timeout_recovery_rtt = None
    for i, c in enumerate(timeout_history):
        if c >= initial_cwnd:
            timeout_recovery_rtt = i
            break

    dup_ack_recovery_rtt = None
    for i, c in enumerate(dup_ack_history):
        if c >= initial_cwnd:
            dup_ack_recovery_rtt = i
            break

    print(f"\n--- Recovery Time to Original cwnd ({initial_cwnd} MSS) ---")
    if timeout_recovery_rtt:
        print(f"  Timeout:     {timeout_recovery_rtt} RTTs")
    else:
        print(f"  Timeout:     >{rtts_to_simulate} RTTs (not recovered)")
    if dup_ack_recovery_rtt:
        print(f"  3-Dup-ACK:   {dup_ack_recovery_rtt} RTTs")
    else:
        print(f"  3-Dup-ACK:   >{rtts_to_simulate} RTTs (not recovered)")

    # ASCII comparison graph
    print(f"\n--- Recovery Comparison (ASCII) ---")
    print(f"  T = Timeout path, D = 3-Dup-ACK path\n")

    max_val = max(max(timeout_history[:20]), max(dup_ack_history[:20]))
    graph_height = 15

    for row in range(graph_height, 0, -1):
        threshold = (row / graph_height) * max_val
        label = f"{int(threshold):>3} |"
        line = ""
        for col in range(20):
            t_val = timeout_history[col]
            d_val = dup_ack_history[col]
            t_match = abs(t_val - threshold) < (max_val / graph_height / 2)
            d_match = abs(d_val - threshold) < (max_val / graph_height / 2)
            if t_match and d_match:
                line += "B"  # Both
            elif t_match:
                line += "T"
            elif d_match:
                line += "D"
            else:
                line += " "
        print(f"  {label} {line}")

    print(f"      +{''.join(['-' for _ in range(20)])}")
    print(f"        0    5    10   15   20  RTT")
    print(f"\n  B=Both, T=Timeout only, D=3-Dup-ACK only")

    # [HFT] Concrete latency impact
    print(f"\n--- HFT Latency Impact ---")
    for rtt_us in [5, 50, 200]:
        if timeout_recovery_rtt:
            t_us = timeout_recovery_rtt * rtt_us
        else:
            t_us = rtts_to_simulate * rtt_us
        if dup_ack_recovery_rtt:
            d_us = dup_ack_recovery_rtt * rtt_us
        else:
            d_us = rtts_to_simulate * rtt_us
        # Timeout also adds the RTO itself (min 200ms typically)
        rto_us = 200_000  # 200ms minimum RTO
        print(f"  RTT={rtt_us:>3}us: Timeout recovery = {rto_us + t_us:>8,}us "
              f"(+{rto_us}us RTO wait)")
        print(f"  {'':>10} 3-Dup-ACK recovery = {d_us:>8,}us "
              f"(no RTO wait)")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 27: TCP CONGESTION CONTROL")
    print("  Slow Start, Congestion Avoidance, Fast Retransmit/Recovery")
    print("=" * 70 + "\n")

    demo_slow_start()
    demo_congestion_avoidance()
    demo_fast_retransmit()
    demo_full_lifecycle()
    demo_loss_comparison()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. Slow start grows cwnd exponentially (doubles per RTT) from 1 MSS
       until ssthresh. Despite the name, it is fast -- but starting from
       1 MSS after a reconnect means several RTTs before full throughput.
       HFT firms pre-warm connections to avoid this penalty.

    2. Congestion avoidance grows cwnd linearly (+1 MSS per RTT). This is
       the "additive increase" in AIMD. Combined with multiplicative
       decrease on loss, this creates the classic sawtooth pattern.

    3. Fast retransmit (3 dup ACKs) retransmits immediately and halves
       cwnd. Timeout resets cwnd to 1 MSS. The difference is enormous:
       fast recovery stays near operational throughput, while timeout
       drops to near zero and re-enters slow start.

    4. AIMD (Additive Increase, Multiplicative Decrease) is provably fair
       across competing flows. This is a favorite interview question --
       know why MIMD and AIAD do not converge to fairness.

    5. On co-located HFT networks, congestion control is largely
       irrelevant for steady-state operation. But slow start on fresh
       connections is always in play, and understanding the mechanism
       is essential for interviews. Some firms bypass congestion control
       entirely with kernel bypass (DPDK, ef_vi) or custom kernel modules.

    6. Key numbers to remember: initial cwnd = 1-10 MSS (RFC 6928),
       minimum RTO = 200ms, fast retransmit = 3 duplicate ACKs,
       fast recovery sets cwnd = cwnd/2 (not 1 MSS).
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 5681 — TCP Congestion Control — the standard definitions of slow
#   start, congestion avoidance, fast retransmit, and fast recovery —
#   https://www.rfc-editor.org/rfc/rfc5681
# - Van Jacobson — "Congestion Avoidance and Control" (SIGCOMM 1988) —
#   the founding paper introducing AIMD and the RTT/RTO estimator —
#   https://ee.lbl.gov/papers/congavoid.pdf
# - High Performance Browser Networking — "Congestion Avoidance and
#   Control" — cwnd, ssthresh, and AIMD explained with diagrams —
#   https://hpbn.co/building-blocks-of-tcp/#congestion-avoidance-and-control
# =============================================================================
