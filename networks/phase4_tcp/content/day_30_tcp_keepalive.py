"""
================================================================================
DAY 30 - TCP KEEPALIVE, RTO, RETRANSMISSION BACKOFF, AND TCP_USER_TIMEOUT
================================================================================

Phase 4: TCP Deep Dive | Connection Health and Dead Peer Detection

================================================================================
SECTION 1: TCP KEEPALIVE MECHANISM
================================================================================

TCP is a "virtual circuit" -- once established, neither side actively checks
if the peer is still alive. If a host crashes, the other side will never know
unless it tries to send data. KEEPALIVE solves this.

    Normal TCP Connection (no data flowing):
    +--------+                             +--------+
    | Host A |  <--- idle connection --->  | Host B |
    +--------+                             +--------+
         |         (silence for hours)          |
         |   Host B crashes / cable pulled      X
         |                                      |
         |   Host A has NO IDEA B is gone       |
         |   (connection stays ESTABLISHED)     |
         +---------- forever zombie ----------->|

    With KEEPALIVE enabled:
    +--------+                             +--------+
    | Host A |                             | Host B |
    +--------+                             +--------+
         |--- keepalive idle (TCP_KEEPIDLE) --->|
         |                                      |
         |====== KEEPALIVE PROBE (ACK) =======>|
         |<===== ACK (peer alive) =============|
         |                                      |
         |--- wait TCP_KEEPIDLE again --------->|
         |                                      |
         |====== KEEPALIVE PROBE ===============>X  Host B is dead
         |       (no response)                  |
         |--- wait TCP_KEEPINTVL -------------->|
         |====== KEEPALIVE PROBE ===============>X
         |       (no response)                  |
         |--- wait TCP_KEEPINTVL -------------->|
         |====== KEEPALIVE PROBE ===============>X  (repeat TCP_KEEPCNT times)
         |                                      |
         | Connection declared DEAD             |
         | ETIMEDOUT returned to application    |

Four socket options control keepalive:

    Option          Default (Linux)    Description
    ---------------------------------------------------------------
    SO_KEEPALIVE    OFF                Enable/disable keepalive
    TCP_KEEPIDLE    7200s (2 hours!)   Idle time before first probe
    TCP_KEEPINTVL   75s                Interval between probes
    TCP_KEEPCNT     9                  Probes before declaring dead

    Default dead peer detection time:
    TCP_KEEPIDLE + (TCP_KEEPINTVL * TCP_KEEPCNT) = 7200 + (75 * 9) = 7875 seconds
    That is ~2 hours 11 minutes. FAR too slow for HFT!

    [HFT] Typical HFT keepalive tuning:
    TCP_KEEPIDLE  = 1-5 seconds     (detect idle quickly)
    TCP_KEEPINTVL = 1 second        (probe rapidly)
    TCP_KEEPCNT   = 3               (fail fast)
    Detection time: 1 + (1 * 3) = 4 seconds

================================================================================
SECTION 2: RTO - RETRANSMISSION TIMEOUT
================================================================================

When a TCP segment is sent, the sender starts a retransmission timer. If no
ACK arrives before the timer expires, the segment is retransmitted. The timer
value (RTO) must adapt to varying network conditions.

    Jacobson/Karels Algorithm (RFC 6298):
    ---------------------------------------------------------------
    On FIRST RTT measurement (R):
        SRTT  = R                 (smoothed RTT)
        RTTVAR = R / 2            (RTT variance)
        RTO = SRTT + max(G, 4 * RTTVAR)   where G = clock granularity

    On SUBSEQUENT measurements (R'):
        alpha = 1/8,  beta = 1/4

        RTTVAR = (1 - beta) * RTTVAR + beta * |SRTT - R'|
        SRTT   = (1 - alpha) * SRTT + alpha * R'
        RTO    = SRTT + max(G, 4 * RTTVAR)

    Constraints:
        RTO >= 1 second  (RFC 6298 minimum, though Linux allows lower)
        RTO <= 120 seconds (typical maximum)

    RTT Sample Flow:
    +--------+                    +--------+
    | Sender |                    | Recvr  |
    +--------+                    +--------+
         |------- SEQ=100 -------->|
         |   start timer t0        |  t0
         |                         |
         |<------ ACK=101 ---------|
         |   stop timer t1         |  t1
         |                         |
         |   RTT sample = t1 - t0  |
         |   Update SRTT, RTTVAR   |
         |   Recompute RTO         |

================================================================================
SECTION 3: EXPONENTIAL BACKOFF
================================================================================

When a retransmission timer fires, TCP doubles the RTO for the next attempt.
This exponential backoff prevents network congestion collapse.

    Backoff sequence (starting RTO = 200ms, capped at 120s):

    Attempt   RTO Value    Cumulative Wait
    -------   ---------    ---------------
      1st      0.200s        0.200s
      2nd      0.400s        0.600s
      3rd      0.800s        1.400s
      4th      1.600s        3.000s
      5th      3.200s        6.200s
      6th      6.400s       12.600s
      7th     12.800s       25.400s
      8th     25.600s       51.000s
      9th     51.200s      102.200s
     10th    102.400s      204.600s      <-- over 3 minutes total!
     11th    120.000s      324.600s      <-- capped at max
     12th    120.000s      444.600s
     13th    120.000s      564.600s
     14th    120.000s      684.600s
     15th    120.000s      804.600s      <-- Linux default: 15 retries

    [HFT] Impact: Even a single retransmission at RTO=200ms can blow a
    trading window. By the 5th retry (6.2s), entire arbitrage opportunities
    have vanished. HFT systems detect and react to the FIRST retransmission.

    Backoff Visualization:
    Time --->
    |0.2|0.4 |  0.8  |    1.6     |        3.2          |
    [TX1][TX2][  TX3  ][    TX4    ][        TX5          ]...
     ^-- each gap DOUBLES

================================================================================
SECTION 4: KARN'S ALGORITHM
================================================================================

Problem: If a segment is retransmitted, which transmission does the ACK
acknowledge -- the original or the retransmission?

    Ambiguous RTT:
    +--------+                    +--------+
    | Sender |                    | Recvr  |
    +--------+                    +--------+
         |------- SEQ=100 -------->|         (original, t0)
         |        (timeout!)       |
         |------- SEQ=100 -------->|         (retransmission, t1)
         |<------ ACK=101 ---------|         (t2)
         |                         |
         |   Is RTT = t2 - t0 ?   |  <-- too long (inflates RTO)
         |   Or RTT = t2 - t1 ?   |  <-- too short (shrinks RTO)

    Karn's Algorithm:
    1. Do NOT use RTT samples from retransmitted segments
    2. Keep the backed-off RTO until a NEW (non-retransmitted) ACK arrives
    3. Only then resume normal RTO calculation

    [HFT] This means during packet loss events, RTO stays elevated until
    a clean round-trip is observed. Aggressive timeout tuning is critical.

================================================================================
SECTION 5: TCP_USER_TIMEOUT (RFC 5482)
================================================================================

TCP_USER_TIMEOUT specifies the maximum time (in ms) that transmitted data
may remain unacknowledged before the connection is forcibly closed.

    Without TCP_USER_TIMEOUT:
    Sender relies on keepalive OR retransmission limit (can take minutes)

    With TCP_USER_TIMEOUT = 5000ms:
    If ANY sent data is unacked for > 5 seconds, connection aborts immediately

    Timeline Comparison:
    +--------+                             +--------+
    | Host A |                             | Host B |
    +--------+                             +--------+
         |------- DATA (seq=1000) -------->X  Host B dead
         |  (unacked)                       |
         |  200ms: retransmit #1            |
         |  600ms: retransmit #2            |
         |  1.4s:  retransmit #3            |
         |  3.0s:  retransmit #4            |
         |  5.0s:  TCP_USER_TIMEOUT fires   |
         |  CONNECTION ABORTED              |
         |                                  |
         |  Without TCP_USER_TIMEOUT:       |
         |  ...continues for 13+ minutes    |
         |  (15 retransmissions)            |

    [HFT] TCP_USER_TIMEOUT is MORE aggressive than keepalive because:
    - Keepalive only fires during IDLE connections
    - TCP_USER_TIMEOUT fires even when ACTIVELY SENDING data
    - Best practice: use BOTH for comprehensive dead peer detection

    Comparison:
    +-------------------+-------------------+---------------------------+
    | Feature           | SO_KEEPALIVE      | TCP_USER_TIMEOUT          |
    +-------------------+-------------------+---------------------------+
    | Triggers on       | Idle connections  | Unacked data (any time)   |
    | Default           | OFF / 2hr idle    | 0 (disabled)              |
    | Granularity       | Seconds           | Milliseconds              |
    | Mechanism         | Empty ACK probes  | Abort on timeout          |
    | Data-path aware   | No                | Yes                       |
    | HFT suitability   | Good (tuned)      | Better (for active conns) |
    +-------------------+-------------------+---------------------------+

================================================================================
SECTION 6: INTERVIEW QUESTIONS AND ANSWERS
================================================================================

Q1: Why is the default TCP keepalive idle time 2 hours, and why is this
    problematic for HFT systems?

A1: RFC 1122 recommends keepalive intervals of no less than 2 hours to avoid
    unnecessary traffic on wide-area networks. For HFT, 2 hours is an
    eternity -- a dead exchange connection must be detected in single-digit
    seconds. HFT systems tune TCP_KEEPIDLE to 1-5 seconds, TCP_KEEPINTVL to
    1 second, and TCP_KEEPCNT to 2-3, achieving detection in under 5 seconds.
    Some firms skip keepalive entirely and rely on application-level heartbeats
    for sub-second detection.

Q2: Explain how TCP RTO is calculated and why exponential backoff exists.

A2: RTO is computed using the Jacobson/Karels algorithm: SRTT tracks the
    smoothed round-trip time, RTTVAR tracks variance, and RTO = SRTT + 4*RTTVAR.
    Exponential backoff (doubling RTO on each timeout) exists to prevent
    retransmission storms during congestion -- if the network is overloaded,
    aggressive retransmission would make it worse. The downside for HFT is that
    even one retransmission introduces hundreds of milliseconds of delay, and
    each subsequent attempt doubles the wait. This is why HFT networks are
    engineered for near-zero packet loss.

Q3: What is Karn's algorithm and why is it necessary?

A3: Karn's algorithm states: do not use RTT measurements from retransmitted
    segments. The problem is ambiguity -- when an ACK arrives for a segment that
    was retransmitted, you cannot know if it acknowledges the original or the
    retransmission. Using the wrong value would corrupt the SRTT estimate.
    Karn's algorithm also says to keep the backed-off RTO until a fresh (non-
    retransmitted) segment is successfully acknowledged.

Q4: How does TCP_USER_TIMEOUT differ from SO_KEEPALIVE, and when would you
    use each in an HFT system?

A4: SO_KEEPALIVE probes idle connections -- it only activates when no data has
    been sent for TCP_KEEPIDLE seconds. TCP_USER_TIMEOUT sets a hard limit on
    how long transmitted data can remain unacknowledged, regardless of whether
    the connection is idle or active. For HFT, use BOTH: keepalive detects
    silently-dead connections during quiet periods, while TCP_USER_TIMEOUT
    catches failures during active data exchange (e.g., a market data feed
    that suddenly stops). TCP_USER_TIMEOUT is set in milliseconds for finer
    control.

Q5: A trading system connects to an exchange over a link with 1% packet loss.
    How does this affect TCP retransmission behavior, and what would you do?

A5: With 1% loss, roughly 1 in 100 segments triggers a retransmission. The
    initial RTO (typically 200ms on Linux) means each lost packet adds at
    least 200ms of latency. With exponential backoff, consecutive losses
    compound: 200ms -> 400ms -> 800ms. Mitigations include: (1) reduce
    tcp_retries2 to fail fast, (2) set TCP_USER_TIMEOUT to bound total
    wait, (3) use redundant network paths, (4) consider kernel bypass
    (DPDK/RDMA) to eliminate TCP entirely, (5) for critical paths, use
    application-level retransmission with tighter timeouts than TCP provides.

Q6: What happens if you set TCP_KEEPIDLE to 1 second on a connection that
    traverses a NAT gateway with a 60-second timeout?

A6: This works well because keepalive probes reset the NAT translation table
    entry, keeping the mapping alive. However, the probes generate 1 packet
    per second of overhead. The optimal setting is TCP_KEEPIDLE slightly
    below the NAT timeout (e.g., 50 seconds for a 60-second NAT timeout) to
    prevent NAT table expiry while minimizing overhead. For HFT on dedicated
    links without NAT, sub-second keepalive is fine since bandwidth overhead
    is negligible compared to market data volume.

================================================================================
"""

import struct
import time
import math
import sys


# ---------------------------------------------------------------------------
# Demo 1: Keepalive Parameter Configuration Simulator
# ---------------------------------------------------------------------------

def demo_keepalive_configuration():
    """Simulate and compare TCP keepalive configurations."""
    print("=" * 72)
    print("DEMO 1: TCP Keepalive Parameter Configuration Simulator")
    print("=" * 72)

    # Standard keepalive socket option values
    # On Linux: SOL_TCP=6, TCP_KEEPIDLE=4, TCP_KEEPINTVL=5, TCP_KEEPCNT=6
    SOL_TCP = 6
    SO_KEEPALIVE = 9       # SOL_SOCKET level option
    TCP_KEEPIDLE = 4       # seconds before first probe
    TCP_KEEPINTVL = 5      # seconds between probes
    TCP_KEEPCNT = 6        # number of probes before dead

    configs = {
        "Linux Default": {
            "keepidle": 7200,   # 2 hours
            "keepintvl": 75,
            "keepcnt": 9,
        },
        "HFT Aggressive": {
            "keepidle": 1,      # 1 second idle
            "keepintvl": 1,
            "keepcnt": 3,
        },
        "HFT Moderate": {
            "keepidle": 5,
            "keepintvl": 2,
            "keepcnt": 3,
        },
        "Cloud / NAT-aware": {
            "keepidle": 50,     # below typical 60s NAT timeout
            "keepintvl": 10,
            "keepcnt": 5,
        },
        "Database Connection Pool": {
            "keepidle": 300,    # 5 minutes
            "keepintvl": 30,
            "keepcnt": 5,
        },
    }

    print(f"\n{'Config':<28} {'IDLE':>7} {'INTVL':>7} {'CNT':>5} "
          f"{'Detection':>12} {'Probes/hr':>10}")
    print("-" * 72)

    for name, cfg in configs.items():
        idle = cfg["keepidle"]
        intvl = cfg["keepintvl"]
        cnt = cfg["keepcnt"]
        detection_time = idle + (intvl * cnt)
        # Probes per hour when connection is idle (worst case continuous probing)
        if idle > 0:
            cycle_time = idle + (intvl * cnt)
            probes_per_hour = (3600 / idle) * cnt if idle < 3600 else cnt
        else:
            probes_per_hour = 0

        if detection_time >= 3600:
            det_str = f"{detection_time / 3600:.1f} hrs"
        elif detection_time >= 60:
            det_str = f"{detection_time / 60:.1f} min"
        else:
            det_str = f"{detection_time:.1f} sec"

        print(f"{name:<28} {idle:>7} {intvl:>7} {cnt:>5} {det_str:>12} "
              f"{probes_per_hour:>10.1f}")

    # [HFT] Show setsockopt calls for tuned configuration
    print("\n--- HFT setsockopt configuration (C pseudocode) ---")
    hft = configs["HFT Aggressive"]
    print(f"  setsockopt(fd, SOL_SOCKET, SO_KEEPALIVE, &(int){{1}}, sizeof(int));")
    print(f"  setsockopt(fd, SOL_TCP, TCP_KEEPIDLE,  &(int){{{hft['keepidle']}}},  sizeof(int));")
    print(f"  setsockopt(fd, SOL_TCP, TCP_KEEPINTVL, &(int){{{hft['keepintvl']}}}, sizeof(int));")
    print(f"  setsockopt(fd, SOL_TCP, TCP_KEEPCNT,   &(int){{{hft['keepcnt']}}},   sizeof(int));")

    # Simulate the keepalive packet structure (empty ACK used as probe)
    # A keepalive probe is a segment with SEQ = SND.NXT - 1 and no data
    print("\n--- Keepalive probe packet structure ---")
    snd_nxt = 1000001
    probe_seq = snd_nxt - 1  # deliberately uses old sequence number
    ack_num = 500000
    src_port = 45678
    dst_port = 9000
    data_offset = 5  # 20 bytes, no options
    flags = 0x10  # ACK only
    window = 65535

    # Build a minimal TCP header (20 bytes)
    header = struct.pack("!HHIIBBHHH",
                         src_port, dst_port,
                         probe_seq, ack_num,
                         (data_offset << 4), flags,
                         window, 0, 0)  # checksum=0, urgent=0

    print(f"  Probe SEQ: {probe_seq} (SND.NXT-1 = {snd_nxt}-1)")
    print(f"  ACK flag:  set (this is an ACK-only segment)")
    print(f"  Data:      0 bytes (empty segment)")
    print(f"  Raw header ({len(header)} bytes): {header.hex()}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: RTO Calculation from RTT Samples (Jacobson/Karels Algorithm)
# ---------------------------------------------------------------------------

def demo_rto_calculation():
    """Demonstrate Jacobson/Karels RTO computation from RTT samples."""
    print("=" * 72)
    print("DEMO 2: RTO Calculation (Jacobson/Karels Algorithm)")
    print("=" * 72)

    # Simulated RTT samples in milliseconds
    # Represents a connection with some jitter and a sudden spike
    rtt_samples_ms = [
        10.0, 12.0, 9.5, 11.0, 10.5,   # stable baseline ~10ms
        13.0, 14.5, 11.0, 10.0, 12.0,   # minor variation
        45.0,                             # sudden spike (congestion / retransmit)
        12.0, 11.0, 10.5, 10.0,          # recovery
        9.5, 10.0, 10.5, 11.0, 10.0,    # stable again
    ]

    # Clock granularity (G) -- Linux uses 1ms
    G = 1.0  # ms

    # Alpha = 1/8, Beta = 1/4 (RFC 6298)
    alpha = 1.0 / 8.0
    beta = 1.0 / 4.0

    print(f"\n{'Sample':>6} {'RTT(ms)':>9} {'SRTT(ms)':>10} {'RTTVAR(ms)':>12} "
          f"{'RTO(ms)':>10} {'Notes'}")
    print("-" * 72)

    srtt = None
    rttvar = None
    rto = None

    for i, rtt in enumerate(rtt_samples_ms):
        notes = ""
        if i == 0:
            # First measurement
            srtt = rtt
            rttvar = rtt / 2.0
            rto = srtt + max(G, 4.0 * rttvar)
            notes = "<-- first sample"
        else:
            # Subsequent measurements
            rttvar = (1.0 - beta) * rttvar + beta * abs(srtt - rtt)
            srtt = (1.0 - alpha) * srtt + alpha * rtt
            rto = srtt + max(G, 4.0 * rttvar)

        # RTO floor (Linux uses 200ms by default, RFC says 1000ms)
        rto_bounded = max(rto, 200.0)  # Linux min RTO

        if rtt > 30:
            notes = "<-- SPIKE (congestion?)"
        elif i > 0 and abs(rtt - rtt_samples_ms[i - 1]) > 20:
            notes = "<-- recovering"

        # [HFT] Flag when RTO exceeds latency budget
        if rto_bounded > 500:
            notes += " [HFT WARNING: RTO > 500ms]"

        print(f"{i + 1:>6} {rtt:>9.1f} {srtt:>10.2f} {rttvar:>12.2f} "
              f"{rto_bounded:>10.2f} {notes}")

    # Show how the spike inflated RTO
    print(f"\n  Key observation: RTT spike of 45ms inflated RTO significantly.")
    print(f"  The variance (RTTVAR) absorbs jitter -- 4*RTTVAR dominates the RTO.")
    print(f"  [HFT] Even small RTT spikes inflate RTO for multiple subsequent")
    print(f"  samples due to the exponential smoothing. On a 10ms baseline,")
    print(f"  a single 45ms spike can push RTO above 200ms for several rounds.")

    # Show the formula in action for a single step
    print(f"\n--- Manual calculation example (sample 2 -> 3) ---")
    r1, r2 = rtt_samples_ms[0], rtt_samples_ms[1]
    s = r1
    v = r1 / 2.0
    v_new = (1 - beta) * v + beta * abs(s - r2)
    s_new = (1 - alpha) * s + alpha * r2
    rto_new = s_new + max(G, 4.0 * v_new)
    print(f"  After sample 1:  SRTT={s:.2f}, RTTVAR={v:.2f}")
    print(f"  New RTT sample:  R' = {r2:.2f}")
    print(f"  RTTVAR = (1-1/4)*{v:.2f} + (1/4)*|{s:.2f}-{r2:.2f}| = {v_new:.2f}")
    print(f"  SRTT   = (1-1/8)*{s:.2f} + (1/8)*{r2:.2f} = {s_new:.2f}")
    print(f"  RTO    = {s_new:.2f} + max(1, 4*{v_new:.2f}) = {rto_new:.2f}")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Exponential Backoff Visualization
# ---------------------------------------------------------------------------

def demo_exponential_backoff():
    """Visualize TCP retransmission exponential backoff timing."""
    print("=" * 72)
    print("DEMO 3: Exponential Backoff Visualization")
    print("=" * 72)

    initial_rto_values = [0.2, 1.0]  # 200ms (Linux), 1s (RFC 6298)
    max_rto = 120.0  # seconds
    max_retries = 15  # Linux default (tcp_retries2)

    for initial_rto in initial_rto_values:
        print(f"\n--- Initial RTO = {initial_rto}s ---")
        print(f"{'Attempt':>8} {'RTO (s)':>10} {'Cumulative (s)':>16} "
              f"{'Cumulative':>14} {'Bar'}")
        print("-" * 72)

        cumulative = 0.0
        rto = initial_rto
        max_bar_width = 30

        for attempt in range(1, max_retries + 1):
            cumulative += rto

            # Format cumulative time
            if cumulative >= 60:
                cum_str = f"{cumulative / 60:.1f} min"
            else:
                cum_str = f"{cumulative:.1f} sec"

            # Visual bar (logarithmic scale for readability)
            bar_len = int(math.log2(rto / initial_rto + 1) * 4) + 1
            bar_len = min(bar_len, max_bar_width)
            bar = "#" * bar_len

            # [HFT] Mark attempts that exceed trading-relevant thresholds
            marker = ""
            if cumulative > 1.0 and attempt == next(
                (a for a in range(1, max_retries + 1)
                 if sum(min(initial_rto * (2 ** i), max_rto)
                        for i in range(a)) > 1.0),
                max_retries + 1
            ):
                marker = " <-- exceeds 1s (HFT deadline)"

            print(f"{attempt:>8} {rto:>10.3f} {cumulative:>16.3f} "
                  f"{cum_str:>14} {bar}{marker}")

            # Double for next attempt, cap at max
            rto = min(rto * 2, max_rto)

    # [HFT] Show impact comparison
    print(f"\n--- HFT Impact Analysis ---")
    print(f"  At 200ms initial RTO:")
    rto = 0.2
    total = sum(min(rto * (2 ** i), max_rto) for i in range(5))
    print(f"    After 5 retries: {total:.1f}s cumulative delay")
    print(f"    Typical order-to-ack: 50-500 microseconds")
    print(f"    A single retransmission (200ms) = 400-4000x normal latency")
    print(f"  Mitigation: set net.ipv4.tcp_retries2 = 3 to fail fast")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Dead Peer Detection Timeline Comparison
# ---------------------------------------------------------------------------

def demo_dead_peer_timeline():
    """Compare dead peer detection timelines: default vs HFT-tuned."""
    print("=" * 72)
    print("DEMO 4: Dead Peer Detection Timeline (Default vs Tuned)")
    print("=" * 72)

    scenarios = [
        {
            "name": "Linux Default (idle connection)",
            "keepidle": 7200,
            "keepintvl": 75,
            "keepcnt": 9,
            "user_timeout_ms": 0,  # disabled
        },
        {
            "name": "HFT Tuned (idle connection)",
            "keepidle": 1,
            "keepintvl": 1,
            "keepcnt": 3,
            "user_timeout_ms": 0,
        },
        {
            "name": "HFT with TCP_USER_TIMEOUT (active data)",
            "keepidle": 1,
            "keepintvl": 1,
            "keepcnt": 3,
            "user_timeout_ms": 3000,  # 3 seconds
        },
        {
            "name": "Ultra-aggressive (co-located exchange)",
            "keepidle": 1,
            "keepintvl": 1,
            "keepcnt": 2,
            "user_timeout_ms": 1000,  # 1 second
        },
    ]

    print(f"\n{'Scenario':<45} {'Keepalive Det.':>15} {'USER_TIMEOUT':>13}")
    print("-" * 75)

    for s in scenarios:
        ka_time = s["keepidle"] + s["keepintvl"] * s["keepcnt"]
        ut = s["user_timeout_ms"]

        if ka_time >= 3600:
            ka_str = f"{ka_time / 3600:.1f} hours"
        elif ka_time >= 60:
            ka_str = f"{ka_time / 60:.1f} min"
        else:
            ka_str = f"{ka_time:.0f} sec"

        ut_str = f"{ut}ms" if ut > 0 else "disabled"

        print(f"{s['name']:<45} {ka_str:>15} {ut_str:>13}")

    # ASCII timeline for default vs tuned
    print(f"\n--- Timeline: Default keepalive (peer dies at t=0) ---")
    print(f"  t=0          Peer crashes")
    print(f"  t=0..7200s   Idle wait (TCP_KEEPIDLE = 2 hours)")
    print(f"  t=7200s      First keepalive probe sent")
    print(f"  t=7275s      Second probe (no response after 75s)")
    print(f"  t=7350s      Third probe")
    print(f"  ...          (9 probes total)")
    print(f"  t=7875s      DEAD! (2 hours 11 minutes 15 seconds)")

    print(f"\n--- Timeline: HFT tuned (peer dies at t=0) ---")
    print(f"  t=0          Peer crashes")
    print(f"  t=1s         First keepalive probe (TCP_KEEPIDLE = 1s)")
    print(f"  t=2s         Second probe (no response after 1s)")
    print(f"  t=3s         Third probe")
    print(f"  t=4s         DEAD! (4 seconds total)")

    print(f"\n--- Speedup factor ---")
    default_time = 7200 + 75 * 9
    tuned_time = 1 + 1 * 3
    print(f"  Default: {default_time}s vs Tuned: {tuned_time}s")
    print(f"  Improvement: {default_time / tuned_time:.0f}x faster detection")

    # Show detection probability over time
    print(f"\n--- Detection probability by time (HFT tuned, keepidle=1, intvl=1, cnt=3) ---")
    print(f"  Time(s)   State")
    print(f"  ------    -----")
    events = [
        (0.0, "Peer crashes / link fails"),
        (1.0, "First probe sent (idle timeout expired)"),
        (1.0, "  -> No ACK received"),
        (2.0, "Second probe sent"),
        (2.0, "  -> No ACK received"),
        (3.0, "Third probe sent (final attempt)"),
        (3.0, "  -> No ACK received"),
        (4.0, "TCP declares connection DEAD (ETIMEDOUT)"),
        (4.0, "Application notified via read/write error"),
    ]
    for t, desc in events:
        print(f"  {t:>5.1f}     {desc}")
    print()


# ---------------------------------------------------------------------------
# Demo 5: TCP_USER_TIMEOUT vs Keepalive Comparison
# ---------------------------------------------------------------------------

def demo_user_timeout_vs_keepalive():
    """Compare TCP_USER_TIMEOUT and keepalive in different failure scenarios."""
    print("=" * 72)
    print("DEMO 5: TCP_USER_TIMEOUT vs Keepalive Under Different Failures")
    print("=" * 72)

    # TCP_USER_TIMEOUT socket option (Linux)
    TCP_USER_TIMEOUT = 18  # option number on Linux

    # Scenario: Active sender -- data is flowing when peer dies
    print(f"\n--- Scenario A: Active sender (data flowing, peer dies) ---")
    print(f"  Keepalive alone does NOT help here -- keepalive only activates")
    print(f"  when the connection is IDLE (no data sent for keepidle seconds).")
    print()

    # Simulate retransmission behavior with and without TCP_USER_TIMEOUT
    initial_rto = 0.2  # 200ms
    max_rto = 120.0
    tcp_retries2 = 15

    print(f"  {'Config':<35} {'Retries':>8} {'Time to detect':>16}")
    print(f"  {'-'*62}")

    # Without TCP_USER_TIMEOUT: retransmit until tcp_retries2 exhausted
    rto = initial_rto
    total = 0.0
    for i in range(tcp_retries2):
        total += rto
        rto = min(rto * 2, max_rto)
    print(f"  {'Default (no USER_TIMEOUT)':<35} {tcp_retries2:>8} "
          f"{total:>13.1f}s ({total / 60:.1f}m)")

    # With TCP_USER_TIMEOUT = 5s
    for timeout_ms in [5000, 3000, 1000]:
        timeout_s = timeout_ms / 1000.0
        rto = initial_rto
        total = 0.0
        retries = 0
        for i in range(tcp_retries2):
            total += rto
            retries += 1
            if total >= timeout_s:
                break
            rto = min(rto * 2, max_rto)
        print(f"  {'TCP_USER_TIMEOUT=' + str(timeout_ms) + 'ms':<35} {retries:>8} "
              f"{min(total, timeout_s):>13.1f}s")

    # Scenario B: Idle connection -- no data, peer dies silently
    print(f"\n--- Scenario B: Idle connection (no data, peer dies) ---")
    print(f"  Only keepalive can detect this (TCP_USER_TIMEOUT needs unacked data).")
    print()

    ka_configs = [
        ("Default keepalive", 7200, 75, 9),
        ("HFT keepalive", 1, 1, 3),
    ]
    print(f"  {'Config':<35} {'Detection time':>16}")
    print(f"  {'-'*53}")
    for name, idle, intvl, cnt in ka_configs:
        det = idle + intvl * cnt
        if det > 3600:
            det_str = f"{det / 3600:.1f} hours"
        else:
            det_str = f"{det}s"
        print(f"  {name:<35} {det_str:>16}")

    # Scenario C: Combined -- best of both worlds
    print(f"\n--- Scenario C: Combined configuration (recommended for HFT) ---")
    print(f"  setsockopt(fd, SOL_SOCKET, SO_KEEPALIVE,     1);")
    print(f"  setsockopt(fd, SOL_TCP,    TCP_KEEPIDLE,     1);      // 1s idle")
    print(f"  setsockopt(fd, SOL_TCP,    TCP_KEEPINTVL,    1);      // 1s interval")
    print(f"  setsockopt(fd, SOL_TCP,    TCP_KEEPCNT,      3);      // 3 probes")
    print(f"  setsockopt(fd, SOL_TCP,    TCP_USER_TIMEOUT, 3000);   // 3000ms")
    print()
    print(f"  Coverage matrix:")
    print(f"  +-------------------+-----------------+--------------------+")
    print(f"  | Failure Mode      | Detected By     | Detection Time     |")
    print(f"  +-------------------+-----------------+--------------------+")
    print(f"  | Idle + peer crash | Keepalive       | 4 seconds          |")
    print(f"  | Active send fail  | TCP_USER_TIMEOUT| 3 seconds          |")
    print(f"  | Network partition | Both (first hit)| 3-4 seconds        |")
    print(f"  +-------------------+-----------------+--------------------+")

    # Show struct packing for TCP_USER_TIMEOUT setsockopt
    print(f"\n--- Binary representation of setsockopt values ---")
    for opt_name, opt_val, value in [
        ("SO_KEEPALIVE", 9, 1),
        ("TCP_KEEPIDLE", 4, 1),
        ("TCP_KEEPINTVL", 5, 1),
        ("TCP_KEEPCNT", 6, 3),
        ("TCP_USER_TIMEOUT", 18, 3000),
    ]:
        packed = struct.pack("=i", value)
        bits = ''.join(f'{b:08b}' for b in packed)
        print(f"  {opt_name:<20} = {value:<6} -> bytes: {packed.hex():<12} "
              f"bits: {bits}")
    print()


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    """Print key takeaways for review."""
    print("""
================================================================================
KEY TAKEAWAYS - TCP Keepalive, RTO, and Dead Peer Detection
================================================================================

1. TCP keepalive default (2-hour idle) is USELESS for HFT. Tune TCP_KEEPIDLE
   to 1-5 seconds, TCP_KEEPINTVL to 1 second, TCP_KEEPCNT to 2-3. This gives
   dead peer detection in under 5 seconds.

2. RTO is computed via Jacobson/Karels: RTO = SRTT + 4*RTTVAR. Exponential
   backoff doubles the RTO on each timeout. A single retransmission at 200ms
   is 400-4000x normal HFT latency. Engineer for zero packet loss.

3. Karn's algorithm: never use retransmitted segments for RTT estimation.
   This prevents corrupted SRTT/RTTVAR values but means RTO stays elevated
   during loss events until a clean ACK is observed.

4. TCP_USER_TIMEOUT complements keepalive: keepalive detects idle dead peers,
   TCP_USER_TIMEOUT catches failures during active data transfer. Use BOTH
   in HFT systems for comprehensive dead peer detection.

5. Exponential backoff can accumulate to minutes of delay. Reduce
   tcp_retries2 (sysctl) and set TCP_USER_TIMEOUT to bound total wait time.
   For exchange connections, 3-5 seconds is a typical upper bound.

6. INTERVIEW ESSENTIALS:
   - Default keepalive = 7200 + 75*9 = 7875 seconds to detect dead peer
   - HFT tuned = 1 + 1*3 = 4 seconds (1968x improvement)
   - RTO minimum on Linux is 200ms (not the 1s from RFC 6298)
   - TCP_USER_TIMEOUT is millisecond-granularity, active-path aware
   - Karn's algorithm prevents RTT measurement from retransmitted segments
   - Application-level heartbeats can achieve sub-second detection

7. HFT-SPECIFIC:
   - Combine SO_KEEPALIVE + TCP_USER_TIMEOUT for all exchange connections
   - Application heartbeats for sub-second (keepalive minimum is 1 second)
   - Monitor retransmission counters (netstat -s | grep retransmit)
   - Consider kernel bypass (DPDK, Solarflare OpenOnload) to eliminate
     TCP retransmission entirely on critical paths
   - Redundant connections: if one path retransmits, switch to backup
================================================================================
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demos = {
        "1": ("Keepalive parameter configuration", demo_keepalive_configuration),
        "2": ("RTO calculation (Jacobson/Karels)", demo_rto_calculation),
        "3": ("Exponential backoff visualization", demo_exponential_backoff),
        "4": ("Dead peer detection timeline", demo_dead_peer_timeline),
        "5": ("TCP_USER_TIMEOUT vs keepalive", demo_user_timeout_vs_keepalive),
    }

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        if choice in demos:
            demos[choice][1]()
        elif choice == "all":
            for key in sorted(demos):
                demos[key][1]()
            print_takeaways()
        else:
            print(f"Unknown demo: {choice}")
            print(f"Usage: python {sys.argv[0]} [1-5|all]")
    else:
        print("Day 30: TCP Keepalive, RTO, and Dead Peer Detection")
        print("-" * 52)
        for key, (desc, _) in sorted(demos.items()):
            print(f"  {key}. {desc}")
        print(f"\nUsage: python day_30_tcp_keepalive.py [1-5|all]")
        print("\nRunning all demos...\n")
        for key in sorted(demos):
            demos[key][1]()
        print_takeaways()


# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 1122 — Requirements for Internet Hosts — the TCP keepalive
#   specification and its mandated two-hour default (Section 4.2.3.6) —
#   https://www.rfc-editor.org/rfc/rfc1122
# - RFC 6298 — Computing TCP's Retransmission Timer — the SRTT/RTTVAR
#   formulas and exponential RTO backoff behind retransmission —
#   https://www.rfc-editor.org/rfc/rfc6298
# - RFC 5482 — TCP User Timeout Option — how TCP_USER_TIMEOUT bounds how
#   long unacknowledged data may stay in flight before giving up —
#   https://www.rfc-editor.org/rfc/rfc5482
# - Linux kernel — IP sysctl reference — tcp_keepalive_*, tcp_retries2,
#   and the knobs controlling dead-peer detection —
#   https://docs.kernel.org/networking/ip-sysctl.html
# =============================================================================
