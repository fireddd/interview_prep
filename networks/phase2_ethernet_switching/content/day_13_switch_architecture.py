"""
Day 13: Switch Architecture -- Forwarding Modes, Buffers, and HOL Blocking
===========================================================================

Topics Covered:
    1. Store-and-Forward vs Cut-Through vs Fragment-Free switching
    2. Buffer management and buffer bloat
    3. Head-of-Line (HOL) blocking
    4. Crossbar switch fabric
    5. Latency implications for HFT

=============================================================================
SECTION 1: SWITCH FORWARDING MODES
=============================================================================

Three forwarding modes determine when a switch begins transmitting a
frame out the egress port:

    Store-and-Forward:
        - Receives the ENTIRE frame before forwarding
        - Computes and verifies FCS (CRC-32) checksum
        - Drops corrupt frames (error filtering)
        - Latency = f(frame size): larger frames = more delay
        - Used by most enterprise/commodity switches

    Cut-Through:
        - Begins forwarding after reading just the destination MAC (6 bytes)
        - Latency is FIXED regardless of frame size (~300-500 ns)
        - Does NOT check FCS -- corrupt frames are forwarded
        - Used by HFT/ultra-low-latency switches (Arista 7130, etc.)

    Fragment-Free (Modified Cut-Through):
        - Waits for first 64 bytes before forwarding
        - Filters out runt frames (collision fragments < 64 bytes)
        - Compromise between latency and error filtering
        - Rarely used in modern networks

    Timing comparison for a 1518-byte frame on 10GbE:

    Store-and-Forward:
    |<---- receive entire frame ---->|<-- forward -->|
    |         ~1.2 us               |               |
    0                              1.2 us          ...

    Cut-Through:
    |<-6B->|<-------- forward while receiving -------->|
    | ~5ns |                                           |
    0     5ns                                         ...

    Fragment-Free:
    |<--64B-->|<------ forward while receiving ------->|
    |  ~51ns  |                                        |
    0        51ns                                     ...

    ASCII Timing Diagram (10GbE, 1518-byte frame):

                        Time (ns) -->
    0         200       400       600       800      1000     1200
    |----------|---------|---------|---------|---------|---------|
    Cut-Through:
    [DST MAC]=>=========forwarding==========================>
      ~5 ns start

    Store-and-Forward:
    [=============receiving full frame=============][=>forward]
                                                    ~1214 ns start

    Savings: ~1209 ns per hop for cut-through over store-and-forward

=============================================================================
SECTION 2: BUFFER MANAGEMENT AND BUFFER BLOAT
=============================================================================

Switch buffers absorb traffic bursts when egress bandwidth is exceeded.

    Shared Memory Architecture:
    +----------------------------------------------------------+
    |                   Shared Buffer Pool                      |
    |  +--------+  +--------+  +--------+  +--------+         |
    |  | Port 1 |  | Port 2 |  | Port 3 |  | Port 4 |  ...   |
    |  | Queue  |  | Queue  |  | Queue  |  | Queue  |         |
    |  +--------+  +--------+  +--------+  +--------+         |
    |                                                          |
    |  Dynamic allocation: idle ports' buffer available to      |
    |  busy ports. Sobering fact: 12 MB shared across 48 ports  |
    |  = 250 KB per port = ~166 jumbo frames deep               |
    +----------------------------------------------------------+

    Buffer Bloat:
    - When buffers are too large, packets queue instead of being dropped
    - Queued packets experience HIGH latency but no packet loss
    - TCP congestion control does not activate (no loss signal!)
    - Result: latency spikes from ms to hundreds of ms
    - For HFT: a 1 ms latency spike = missed trading opportunity

    Buffer depth vs. latency (10GbE):
        1 KB buffer  =   0.8 us queuing delay
       10 KB buffer  =   8.0 us queuing delay
      100 KB buffer  =  80.0 us queuing delay
        1 MB buffer  = 800.0 us = 0.8 ms queuing delay
       12 MB buffer  = 9.6 ms queuing delay (!!!)

=============================================================================
SECTION 3: HEAD-OF-LINE (HOL) BLOCKING
=============================================================================

HOL blocking occurs when a packet at the head of a queue blocks
packets behind it, even if those packets could be forwarded.

    Example: Input-queued switch with FIFO queues

    Input Port 1 Queue:   [Pkt->Port3] [Pkt->Port2] [Pkt->Port4]
    Input Port 2 Queue:   [Pkt->Port3] [Pkt->Port1] [Pkt->Port1]
    Input Port 3 Queue:   [Pkt->Port4] [Pkt->Port2] [Pkt->Port1]

    Time slot 1:
    - Port 1 head: wants Port 3  --> granted
    - Port 2 head: wants Port 3  --> BLOCKED (Port 3 busy)
    - Port 3 head: wants Port 4  --> granted

    Port 2's second packet (->Port1) COULD be sent, but it is stuck
    behind the blocked head-of-line packet. This is HOL blocking.

    Theoretical throughput with HOL blocking: 58.6% of capacity
    (Karol, Hluchyj, Morgan 1987)

    Solutions:
    - Virtual Output Queues (VOQ): one queue per output port at each input
    - Output queuing: buffer at egress (requires speedup)
    - Crossbar fabrics with VOQ: eliminates HOL blocking entirely
    - Combined Input-Output Queuing (CIOQ)

    VOQ eliminates HOL blocking:

    Input Port 1:  VOQ_1:[...] VOQ_2:[...] VOQ_3:[Pkt] VOQ_4:[...]
    Input Port 2:  VOQ_1:[Pkt] VOQ_2:[...] VOQ_3:[Pkt] VOQ_4:[...]
    Input Port 3:  VOQ_1:[...] VOQ_2:[Pkt] VOQ_3:[...] VOQ_4:[Pkt]

    Now Port 2 can send to Port 1 even though its Port 3 VOQ is blocked.

=============================================================================
SECTION 4: CROSSBAR SWITCH FABRIC
=============================================================================

    Crossbar: non-blocking fabric connecting N inputs to N outputs.
    Any input can connect to any free output simultaneously.

         Output Ports
         P1    P2    P3    P4
    I P1  X-----+-----+-----+
    n      |     |     |     |
    p P2  +-----X-----+-----+
    u      |     |     |     |
    t P3  +-----+-----+-----X
         |     |     |     |
      P4  +-----+-----X-----+

    X = active connection this time slot

    Scheduling algorithms for crossbar:
    - iSLIP: iterative round-robin matching (common)
    - PIM: Parallel Iterative Matching
    - Maximum weight matching (optimal but expensive)

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: Why do HFT firms prefer cut-through switches?
A1: Cut-through switches begin forwarding after reading only the
    destination MAC (6 bytes), giving a fixed latency of ~300-500 ns
    regardless of frame size. Store-and-forward must receive the entire
    frame first, adding ~1.2 us for a 1518-byte frame on 10GbE. Over
    multiple switch hops, cut-through saves several microseconds --
    enough to win or lose an arbitrage race. The tradeoff (no CRC check)
    is acceptable because internal datacenter links have extremely low
    bit error rates.

Q2: What is the latency difference between store-and-forward and
    cut-through for a 1518-byte frame on 10GbE?
A2: Serialization delay = frame_size * 8 / link_speed
    Store-and-forward: 1518 * 8 / 10e9 = 1214.4 ns (must receive all)
    Cut-through: ~5 ns (read 6-byte dst MAC) + lookup time
    Difference: ~1200 ns per hop. Over 5 hops: ~6 us saved.

Q3: How does HOL blocking affect tail latency?
A3: HOL blocking causes a packet that COULD be delivered to wait behind
    a blocked packet in a FIFO queue. This creates unpredictable delays
    that show up as tail latency (p99, p99.9). In HFT, tail latency
    matters because you care about WORST-CASE execution time, not
    average. A single HOL-blocked packet carrying a market data update
    or order response can cause a missed fill. VOQ eliminates this.

Q4: What is buffer bloat and why is it dangerous for trading systems?
A4: Buffer bloat occurs when switch buffers are too large. Instead of
    dropping packets (signaling congestion), they queue them, adding
    latency. A 12 MB buffer on 10GbE can add up to 9.6 ms of delay.
    TCP does not reduce its rate because there are no drops. For HFT,
    this means market data arrives late, stale quotes lead to wrong
    trading decisions, and order execution latency becomes unpredictable.
    Solution: smaller buffers, ECN (Explicit Congestion Notification),
    or Active Queue Management (RED/CoDel).

Q5: How does a crossbar switch fabric work and why does it matter?
A5: A crossbar connects N inputs to N outputs via a grid of switching
    points. Any permutation of input-to-output connections can be active
    simultaneously, making it non-blocking. Combined with VOQ at each
    input, it eliminates HOL blocking and achieves 100% throughput.
    HFT switches use crossbar fabrics to ensure deterministic forwarding
    latency with minimal jitter.

Q6: When would you NOT use cut-through switching?
A6: (a) When connecting to untrusted or unreliable links with high BER
    (bit error rates), because corrupt frames are forwarded and waste
    bandwidth downstream. (b) When frame sizes vary and you need VLAN
    translation or MTU enforcement that requires seeing the full frame.
    (c) When the output port speed differs from the input port speed
    (speed mismatch forces buffering anyway). Most cut-through switches
    fall back to store-and-forward when errors are detected above a
    threshold (adaptive switching).
"""

import time
import random
import collections


# ---------------------------------------------------------------------------
# DEMO 1: Switch Latency Calculation
# ---------------------------------------------------------------------------

def demo_switch_latency():
    """Calculate switch latency for different forwarding modes and frame sizes."""
    print("=" * 60)
    print("DEMO 1: SWITCH LATENCY -- FORWARDING MODE COMPARISON")
    print("=" * 60)

    link_speed_gbps = 10
    link_speed_bps = link_speed_gbps * 1e9

    # Lookup latency (MAC table lookup, constant)
    lookup_ns = 50

    frame_sizes = [64, 128, 256, 512, 1024, 1518, 9000]

    # Cut-through reads 14 bytes (dst MAC + src MAC + EtherType) to forward
    # Some switches only need 6 bytes (dst MAC). We'll use 14 for accuracy.
    cut_through_bytes = 14
    fragment_free_bytes = 64

    print(f"\n  Link speed: {link_speed_gbps} Gbps")
    print(f"  MAC lookup latency: {lookup_ns} ns")
    print(f"  Cut-through reads: {cut_through_bytes} bytes before forwarding")
    print(f"  Fragment-free reads: {fragment_free_bytes} bytes before forwarding")
    print()

    print(f"  {'Frame':<8} {'Store-and-Fwd':>14} {'Cut-Through':>14} "
          f"{'Fragment-Free':>14} {'S&F - CT':>10}")
    print(f"  {'Size':<8} {'Latency (ns)':>14} {'Latency (ns)':>14} "
          f"{'Latency (ns)':>14} {'Saved (ns)':>10}")
    print("  " + "-" * 64)

    for frame_size in frame_sizes:
        # Serialization delay = bytes * 8 / speed
        serial_full = frame_size * 8 / link_speed_bps * 1e9
        serial_ct = cut_through_bytes * 8 / link_speed_bps * 1e9
        serial_ff = fragment_free_bytes * 8 / link_speed_bps * 1e9

        # Store-and-forward: full serialization + lookup + FCS check (~10ns)
        saf_latency = serial_full + lookup_ns + 10

        # Cut-through: partial serialization + lookup
        ct_latency = serial_ct + lookup_ns

        # Fragment-free: 64 bytes serialization + lookup
        ff_latency = serial_ff + lookup_ns

        savings = saf_latency - ct_latency

        print(f"  {frame_size:<8} {saf_latency:>14.1f} {ct_latency:>14.1f} "
              f"{ff_latency:>14.1f} {savings:>10.1f}")

    # Multi-hop analysis
    print("\n  Multi-hop latency accumulation (1518-byte frame, 10GbE):")
    serial_1518 = 1518 * 8 / link_speed_bps * 1e9
    saf_per_hop = serial_1518 + lookup_ns + 10
    ct_per_hop = cut_through_bytes * 8 / link_speed_bps * 1e9 + lookup_ns

    print(f"  {'Hops':<6} {'Store-and-Fwd (us)':>20} {'Cut-Through (us)':>20} "
          f"{'Saved (us)':>12}")
    print("  " + "-" * 60)
    for hops in [1, 2, 3, 5, 8]:
        saf_total = saf_per_hop * hops / 1000
        ct_total = ct_per_hop * hops / 1000
        saved = saf_total - ct_total
        print(f"  {hops:<6} {saf_total:>20.3f} {ct_total:>20.3f} {saved:>12.3f}")


# ---------------------------------------------------------------------------
# DEMO 2: HOL Blocking Simulation
# ---------------------------------------------------------------------------

def demo_hol_blocking():
    """Simulate HOL blocking with FIFO vs VOQ and measure throughput."""
    print("\n" + "=" * 60)
    print("DEMO 2: HEAD-OF-LINE BLOCKING SIMULATION")
    print("=" * 60)

    random.seed(42)
    num_ports = 4
    num_timeslots = 10000
    # Each input port generates a packet destined for a random output port

    # --- FIFO simulation (HOL blocking possible) ---
    fifo_queues = [collections.deque() for _ in range(num_ports)]
    fifo_delivered = 0
    fifo_blocked_events = 0
    fifo_total_generated = 0

    for t in range(num_timeslots):
        # Generate one packet per input port per timeslot
        for i in range(num_ports):
            dst = random.randint(0, num_ports - 1)
            fifo_queues[i].append(dst)
            fifo_total_generated += 1

        # Try to deliver: each output port can accept 1 packet per timeslot
        output_busy = [False] * num_ports
        for i in range(num_ports):
            if fifo_queues[i]:
                dst = fifo_queues[i][0]  # FIFO: look at head only
                if not output_busy[dst]:
                    output_busy[dst] = True
                    fifo_queues[i].popleft()
                    fifo_delivered += 1
                else:
                    fifo_blocked_events += 1

    fifo_throughput = fifo_delivered / (num_timeslots * num_ports)

    # --- VOQ simulation (no HOL blocking) ---
    # VOQ: each input has one queue per output
    voq_queues = [[collections.deque() for _ in range(num_ports)]
                  for _ in range(num_ports)]
    voq_delivered = 0
    voq_total_generated = 0

    random.seed(42)  # same traffic pattern
    for t in range(num_timeslots):
        for i in range(num_ports):
            dst = random.randint(0, num_ports - 1)
            voq_queues[i][dst].append(t)
            voq_total_generated += 1

        # Try to deliver: round-robin across inputs for each output
        output_busy = [False] * num_ports
        input_busy = [False] * num_ports
        # Simple greedy matching
        for dst in range(num_ports):
            for src in range(num_ports):
                if not output_busy[dst] and not input_busy[src]:
                    if voq_queues[src][dst]:
                        voq_queues[src][dst].popleft()
                        voq_delivered += 1
                        output_busy[dst] = True
                        input_busy[src] = True

    voq_throughput = voq_delivered / (num_timeslots * num_ports)

    print(f"\n  Simulation: {num_ports} ports, {num_timeslots} timeslots")
    print(f"  Traffic: uniform random (each input sends 1 pkt/timeslot)")
    print()
    print(f"  {'Metric':<30} {'FIFO (HOL)':>14} {'VOQ (no HOL)':>14}")
    print("  " + "-" * 60)
    print(f"  {'Packets delivered':<30} {fifo_delivered:>14,} {voq_delivered:>14,}")
    print(f"  {'Throughput (fraction)':<30} {fifo_throughput:>14.4f} {voq_throughput:>14.4f}")
    print(f"  {'HOL block events':<30} {fifo_blocked_events:>14,} {'N/A':>14}")
    print(f"  {'Theoretical max (uniform)':<30} {'0.586':>14} {'1.000':>14}")

    fifo_remaining = sum(len(q) for q in fifo_queues)
    voq_remaining = sum(len(q) for qs in voq_queues for q in qs)
    print(f"  {'Packets still queued':<30} {fifo_remaining:>14,} {voq_remaining:>14,}")

    print(f"\n  HOL blocking reduced FIFO throughput to {fifo_throughput:.1%} of capacity.")
    print(f"  VOQ achieved {voq_throughput:.1%} throughput -- near theoretical max.")
    print(f"  For HFT: VOQ means packets are not delayed by unrelated congestion.")


# ---------------------------------------------------------------------------
# DEMO 3: Buffer Bloat Effect on Latency
# ---------------------------------------------------------------------------

def demo_buffer_bloat():
    """Show how buffer depth affects queuing delay and tail latency."""
    print("\n" + "=" * 60)
    print("DEMO 3: BUFFER BLOAT -- QUEUE DEPTH vs LATENCY")
    print("=" * 60)

    link_speed_gbps = 10
    link_speed_bytes_per_sec = link_speed_gbps * 1e9 / 8
    frame_size = 1518  # bytes

    # Drain rate in frames per second
    drain_rate_fps = link_speed_bytes_per_sec / frame_size

    buffer_sizes_kb = [1, 4, 16, 64, 256, 1024, 4096, 12288]

    print(f"\n  Link speed: {link_speed_gbps} Gbps")
    print(f"  Frame size: {frame_size} bytes")
    print(f"  Drain rate: {drain_rate_fps:,.0f} frames/sec")
    print()

    print(f"  {'Buffer Size':<14} {'Max Frames':<12} {'Max Queuing Delay':>20} {'HFT Impact'}")
    print("  " + "-" * 72)

    for buf_kb in buffer_sizes_kb:
        buf_bytes = buf_kb * 1024
        max_frames = buf_bytes // frame_size
        max_delay_sec = buf_bytes / link_speed_bytes_per_sec
        max_delay_us = max_delay_sec * 1e6
        max_delay_ms = max_delay_sec * 1e3

        if max_delay_us < 1000:
            delay_str = f"{max_delay_us:.1f} us"
        else:
            delay_str = f"{max_delay_ms:.2f} ms"

        if max_delay_us < 10:
            impact = "Acceptable"
        elif max_delay_us < 100:
            impact = "Marginal"
        elif max_delay_us < 1000:
            impact = "PROBLEMATIC"
        else:
            impact = "DISASTROUS"

        print(f"  {buf_kb:>8} KB   {max_frames:>8}     {delay_str:>20}   {impact}")

    # Simulate burst scenario
    print("\n  --- Microburst Scenario ---")
    print("  Multiple sources send simultaneously to one output port")

    ingress_ports = 8  # 8 ports burst to 1 output
    burst_frames_per_port = 50
    total_burst_frames = ingress_ports * burst_frames_per_port

    drain_time_per_frame_us = frame_size * 8 / (link_speed_gbps * 1e9) * 1e6

    print(f"\n  Ingress ports bursting: {ingress_ports}")
    print(f"  Frames per burst:      {burst_frames_per_port}")
    print(f"  Total burst:           {total_burst_frames} frames "
          f"({total_burst_frames * frame_size / 1024:.0f} KB)")
    print(f"  Drain time per frame:  {drain_time_per_frame_us:.3f} us")
    print()

    # Calculate queuing delay for each frame position
    p50_frame = total_burst_frames // 2
    p99_frame = int(total_burst_frames * 0.99)
    last_frame = total_burst_frames - 1

    p50_delay = p50_frame * drain_time_per_frame_us
    p99_delay = p99_frame * drain_time_per_frame_us
    max_delay = last_frame * drain_time_per_frame_us

    print(f"  Queue drain analysis:")
    print(f"    p50 latency: frame #{p50_frame:>3} -> {p50_delay:.1f} us")
    print(f"    p99 latency: frame #{p99_frame:>3} -> {p99_delay:.1f} us")
    print(f"    max latency: frame #{last_frame:>3} -> {max_delay:.1f} us")
    print(f"    tail/median ratio: {max_delay / p50_delay:.1f}x")
    print()
    print("  Takeaway: Even with 10GbE, an 8:1 microburst creates ~480 us")
    print("  of tail latency. Shallow buffers + ECN are the HFT answer.")


# ---------------------------------------------------------------------------
# DEMO 4: Forwarding Mode Comparison with Different Frame Sizes
# ---------------------------------------------------------------------------

def demo_forwarding_mode_comparison():
    """Compare all three modes across frame sizes and show when each wins."""
    print("\n" + "=" * 60)
    print("DEMO 4: FORWARDING MODE COMPARISON ACROSS FRAME SIZES")
    print("=" * 60)

    link_speeds = [1, 10, 25, 40, 100]  # Gbps
    frame_sizes = [64, 128, 256, 512, 1024, 1518, 9000]
    ct_read_bytes = 14
    ff_read_bytes = 64

    # Focus on 10GbE for detailed analysis
    link_gbps = 10
    link_bps = link_gbps * 1e9

    print(f"\n  Detailed analysis at {link_gbps} Gbps:")
    print(f"\n  {'Frame':>6} | {'--- Serialization Delay (ns) ---':^36} | "
          f"{'Cut-Through':>12}")
    print(f"  {'Size':>6} | {'Full Frame':>12} {'CT (14B)':>12} {'FF (64B)':>12} | "
          f"{'Advantage':>12}")
    print("  " + "-" * 72)

    for fs in frame_sizes:
        full_ns = fs * 8 / link_bps * 1e9
        ct_ns = ct_read_bytes * 8 / link_bps * 1e9
        ff_ns = ff_read_bytes * 8 / link_bps * 1e9
        advantage_ns = full_ns - ct_ns
        advantage_pct = advantage_ns / full_ns * 100

        print(f"  {fs:>6} | {full_ns:>12.1f} {ct_ns:>12.1f} {ff_ns:>12.1f} | "
              f"{advantage_ns:>8.1f} ns ({advantage_pct:.0f}%)")

    # Speed comparison
    print(f"\n  Cut-through advantage for 1518B frame across link speeds:")
    print(f"  {'Speed':>8} {'S&F Latency':>14} {'CT Latency':>14} {'Savings':>10} {'Hops for 1us':>14}")
    print("  " + "-" * 64)

    for speed in link_speeds:
        bps = speed * 1e9
        saf = 1518 * 8 / bps * 1e9
        ct = ct_read_bytes * 8 / bps * 1e9
        saved = saf - ct
        hops_for_1us = 1000 / saved if saved > 0 else float('inf')
        print(f"  {speed:>5} G  {saf:>11.1f} ns {ct:>11.1f} ns {saved:>8.1f} ns {hops_for_1us:>12.1f}")

    print("\n  At 100GbE, serialization is so fast that cut-through saves only")
    print("  ~110 ns per hop. The relative benefit decreases with link speed,")
    print("  but absolute savings still matter over multiple hops in HFT.")


# ---------------------------------------------------------------------------
# DEMO 5: Crossbar Switch Scheduling Simulation
# ---------------------------------------------------------------------------

def demo_crossbar_scheduling():
    """Simulate crossbar switch scheduling with iSLIP-like algorithm."""
    print("\n" + "=" * 60)
    print("DEMO 5: CROSSBAR SWITCH SCHEDULING (iSLIP)")
    print("=" * 60)

    random.seed(123)
    num_ports = 4
    num_timeslots = 5000
    load_factor = 0.8  # each input generates a packet with this probability

    # VOQ structure: voq[input][output] = queue depth
    voq = [[0] * num_ports for _ in range(num_ports)]
    # iSLIP accept pointers (one per output)
    accept_ptr = [0] * num_ports
    # iSLIP grant pointers (one per input)
    grant_ptr = [0] * num_ports

    total_arrivals = 0
    total_departures = 0
    total_delay = 0  # sum of queuing delays (in timeslots)
    delay_samples = []

    # Track arrivals with timestamps for delay measurement
    voq_timestamps = [[collections.deque() for _ in range(num_ports)]
                      for _ in range(num_ports)]

    for t in range(num_timeslots):
        # --- Arrival phase ---
        for inp in range(num_ports):
            if random.random() < load_factor:
                dst = random.randint(0, num_ports - 1)
                voq[inp][dst] += 1
                voq_timestamps[inp][dst].append(t)
                total_arrivals += 1

        # --- iSLIP scheduling (single iteration) ---
        # Step 1: Request -- each input with non-empty VOQ requests outputs
        requests = [[voq[i][j] > 0 for j in range(num_ports)]
                     for i in range(num_ports)]

        # Step 2: Grant -- each output grants to one requesting input
        #         (round-robin starting from accept_ptr)
        grants = [[False] * num_ports for _ in range(num_ports)]
        output_granted = [False] * num_ports

        for out_port in range(num_ports):
            for offset in range(num_ports):
                inp = (accept_ptr[out_port] + offset) % num_ports
                if requests[inp][out_port] and not output_granted[out_port]:
                    grants[inp][out_port] = True
                    output_granted[out_port] = True
                    break

        # Step 3: Accept -- each input accepts one grant (round-robin from grant_ptr)
        input_accepted = [False] * num_ports
        matched = []

        for inp in range(num_ports):
            for offset in range(num_ports):
                out = (grant_ptr[inp] + offset) % num_ports
                if grants[inp][out] and not input_accepted[inp]:
                    input_accepted[inp] = True
                    matched.append((inp, out))
                    # Update pointers
                    accept_ptr[out] = (inp + 1) % num_ports
                    grant_ptr[inp] = (out + 1) % num_ports
                    break

        # --- Departure phase ---
        for inp, out in matched:
            voq[inp][out] -= 1
            arrival_time = voq_timestamps[inp][out].popleft()
            delay = t - arrival_time
            total_delay += delay
            delay_samples.append(delay)
            total_departures += 1

    # Calculate statistics
    avg_delay = total_delay / total_departures if total_departures > 0 else 0
    throughput = total_departures / (num_timeslots * num_ports)

    delay_samples.sort()
    p50_delay = delay_samples[len(delay_samples) // 2] if delay_samples else 0
    p99_idx = int(len(delay_samples) * 0.99)
    p99_delay = delay_samples[p99_idx] if delay_samples else 0
    p999_idx = int(len(delay_samples) * 0.999)
    p999_delay = delay_samples[p999_idx] if delay_samples else 0
    max_delay = delay_samples[-1] if delay_samples else 0

    remaining = sum(voq[i][j] for i in range(num_ports) for j in range(num_ports))

    print(f"\n  Configuration:")
    print(f"    Ports:       {num_ports}")
    print(f"    Timeslots:   {num_timeslots}")
    print(f"    Load factor: {load_factor}")
    print(f"    Scheduler:   iSLIP (single iteration)")

    print(f"\n  Results:")
    print(f"    Total arrivals:   {total_arrivals:,}")
    print(f"    Total departures: {total_departures:,}")
    print(f"    Throughput:       {throughput:.4f} ({throughput*100:.1f}% of capacity)")
    print(f"    Packets queued:   {remaining:,}")

    print(f"\n  Queuing Delay (in timeslots):")
    print(f"    Average: {avg_delay:.2f}")
    print(f"    p50:     {p50_delay}")
    print(f"    p99:     {p99_delay}")
    print(f"    p99.9:   {p999_delay}")
    print(f"    Max:     {max_delay}")

    print(f"\n  Observations:")
    print(f"    - iSLIP achieves {throughput*100:.1f}% throughput at {load_factor*100:.0f}% load")
    print(f"    - Tail latency (p99) is {p99_delay}x the median ({p50_delay})")
    if p50_delay > 0:
        print(f"    - p99/p50 ratio: {p99_delay/p50_delay:.1f}x")
    print(f"    - In HFT, this tail latency variability is critical to monitor")

    # Show VOQ state
    print(f"\n  Final VOQ depths:")
    print(f"    {'':>8}", end="")
    for j in range(num_ports):
        print(f"  Out{j:>2}", end="")
    print()
    for i in range(num_ports):
        print(f"    In{i:>2}:  ", end="")
        for j in range(num_ports):
            print(f"  {voq[i][j]:>4}", end="")
        print()


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 13: SWITCH ARCHITECTURE -- FORWARDING, BUFFERS, HOL")
    print("=" * 60 + "\n")

    demo_switch_latency()
    demo_hol_blocking()
    demo_buffer_bloat()
    demo_forwarding_mode_comparison()
    demo_crossbar_scheduling()

    print("\n" + "=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. CUT-THROUGH switching forwards after reading only the dst MAC,
       giving fixed ~300-500 ns latency regardless of frame size. HFT
       firms use cut-through switches (Arista 7130, Cisco Nexus 3548)
       to minimize per-hop latency. The tradeoff of no CRC check is
       acceptable on reliable internal links.

    2. STORE-AND-FORWARD adds full serialization delay per hop. For a
       1518-byte frame on 10GbE, that is ~1.2 us per hop. Over 5 hops,
       cut-through saves ~6 us -- a decisive advantage in HFT.

    3. HOL BLOCKING occurs in FIFO-queued switches and limits throughput
       to ~58.6% under uniform traffic. Virtual Output Queues (VOQ)
       eliminate HOL blocking entirely, achieving near-100% throughput.

    4. BUFFER BLOAT happens when switch buffers are too deep. Packets
       queue instead of dropping, adding milliseconds of latency without
       triggering TCP congestion control. HFT networks use shallow
       buffers plus ECN to signal congestion without excessive queuing.

    5. CROSSBAR SWITCH FABRICS provide non-blocking connectivity between
       all port pairs. Combined with VOQ and scheduling algorithms like
       iSLIP, they deliver deterministic, low-jitter forwarding. This
       predictability is as important as raw speed for HFT.

    6. TAIL LATENCY (p99, p99.9) is the critical metric for HFT switch
       selection. Average latency is misleading -- a switch with 200 ns
       average but 50 us p99 is worse than one with 400 ns average and
       500 ns p99 for trading workloads.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - NetworkAcademy.IO — Store-and-Forward vs Cut-Through Switching:
#   the three forwarding modes and their latency trade-offs —
#   https://www.networkacademy.io/ccna/ethernet/store-and-forward-vs-cut-through-switching
# - ipSpace.net — Drawbacks and Pitfalls of Cut-Through Switching:
#   why store-and-forward often wins despite higher per-frame latency —
#   https://blog.ipspace.net/2020/12/repost-cut-through-switching/
# - TechTarget — Cut-through vs store-and-forward in Ethernet switch
#   architecture: buffering behaviour and concrete per-frame latency —
#   https://www.techtarget.com/searchdatacenter/tip/Cut-through-versus-store-and-forward-in-Ethernet-switch-architecture
# =============================================================================
