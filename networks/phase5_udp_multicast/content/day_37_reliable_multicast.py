"""
Day 37: Reliable Multicast
===========================

Topics Covered:
    1. Why UDP multicast is inherently unreliable
    2. Approaches to reliability (ARQ, FEC, NACK-based)
    3. PGM (Pragmatic General Multicast, RFC 3208) architecture
    4. Sequence numbering and gap detection
    5. Transmit window management
    6. NAK suppression
    7. FEC in PGM
    8. Comparison with other reliable multicast protocols

=============================================================================
SECTION 1: WHY UDP MULTICAST IS UNRELIABLE
=============================================================================

UDP provides no delivery guarantees. When combined with IP multicast, the
problem is compounded:

    Sender                     Multicast Group 239.1.1.1
    +--------+                 +----------+
    | Pub    |---[ pkt 1 ]---->| Sub A    |  received: 1, 2, 3
    |        |---[ pkt 2 ]---->| Sub B    |  received: 1, -, 3  (gap!)
    |        |---[ pkt 3 ]---->| Sub C    |  received: 1, 2, -  (gap!)
    +--------+                 +----------+

Sources of loss:
    - Switch/router buffer overflow (congestion)
    - NIC ring buffer overflow (receiver too slow)
    - Transient link errors
    - IGMP join/leave race conditions

TCP solves reliability with ACKs, but TCP is point-to-point. With N
receivers, the sender would need N TCP connections -- an ACK implosion
problem that does not scale.

INTERVIEW: Q: Why can't you just use TCP for market data distribution?
INTERVIEW: A: TCP is unicast -- one connection per receiver. With 1000
    subscribers, the sender must maintain 1000 connections and send 1000
    copies of every update. This wastes bandwidth and CPU. More critically,
    one slow receiver can back-pressure the sender (head-of-line blocking),
    delaying updates to all other receivers. Multicast sends one copy that
    the network replicates, but loses TCP's reliability guarantees.


=============================================================================
SECTION 2: APPROACHES TO RELIABILITY
=============================================================================

Three fundamental approaches exist:

    +-------------------+------------------+-------------------------------+
    | Approach          | Mechanism        | Trade-off                     |
    +-------------------+------------------+-------------------------------+
    | ACK-based (ARQ)   | Receiver sends   | ACK implosion with many       |
    |                   | ACK for each pkt | receivers; sender tracks state |
    +-------------------+------------------+-------------------------------+
    | NACK-based        | Receiver sends   | Scales better; only lossy     |
    |                   | NAK on gap       | receivers generate traffic    |
    +-------------------+------------------+-------------------------------+
    | FEC (Forward      | Sender adds      | No feedback needed; wastes    |
    | Error Correction) | redundant pkts   | bandwidth when no loss        |
    +-------------------+------------------+-------------------------------+

    Hybrid: PGM uses NACK-based recovery with optional FEC.

    Timeline comparison (NACK vs ACK):

    ACK-based:
        Sender:   [1] [2] [3] [4] ...
        Receiver: [ACK1] [ACK2] [ACK3] [ACK4]    <-- N receivers = N*4 ACKs

    NACK-based:
        Sender:   [1] [2] [3] [4] ...
        Receiver: (silence)...[NAK 3]...(silence)  <-- only on loss

INTERVIEW: Q: What reliability mechanism do exchanges like CME or Nasdaq use?
INTERVIEW: A: Exchanges use NACK-based recovery. For example, CME MDP 3.0
    uses incremental multicast feeds with sequence numbers. Subscribers
    detect gaps via sequence numbers and request retransmissions through a
    separate TCP or UDP recovery channel. Nasdaq ITCH uses a similar model.
    The key insight is that most packets arrive fine -- NAKs are the
    exception, not the rule.


=============================================================================
SECTION 3: PGM ARCHITECTURE (RFC 3208)
=============================================================================

PGM (Pragmatic General Multicast) is a NACK-based reliable multicast
transport protocol. It runs directly over IP (protocol number 113).

Key PGM concepts:

    TSI (Transport Session Identifier):
        Globally unique session ID = (GSI, Source Port)
        GSI = Global Source Identifier (e.g., based on source IP)

    Packet Types:
        +--------+---------------------------------------------------+
        | Type   | Purpose                                           |
        +--------+---------------------------------------------------+
        | SPM    | Source Path Message -- announces source, trail     |
        | ODATA  | Original Data -- normal data packet with seq num  |
        | RDATA  | Repair Data -- retransmitted data (same seq num)  |
        | NAK    | Negative Acknowledgment -- requests retransmission|
        | NCF    | NAK Confirmation -- source confirms NAK receipt   |
        | POLL   | Poll request (for DLR -- Designated Local Repairer)|
        +--------+---------------------------------------------------+

    PGM Data Flow:

        Source                  Network Element           Receiver(s)
        +--------+             +--------+                +--------+
        |        |--[ODATA]--->|        |---[ODATA]----->|        |
        |        |             | Router |                |  Sub   |
        |        |<--[NAK]----|        |<---[NAK]-------|        |
        |        |--[NCF]---->|        |---[NCF]------->|        |
        |        |--[RDATA]-->|        |---[RDATA]----->|        |
        +--------+             +--------+                +--------+

    NAK Flow:
        1. Receiver detects gap in sequence numbers
        2. Receiver sends NAK to the upstream network element
        3. Network element forwards NAK toward source
        4. Source sends NCF (NAK Confirmation) to suppress duplicate NAKs
        5. Source retransmits the missing data as RDATA

INTERVIEW: Q: What is the difference between ODATA and RDATA in PGM?
INTERVIEW: A: ODATA is the original data transmission. RDATA is the repair
    (retransmission) of the same data. They carry the same sequence number
    and payload, but the packet type differs so receivers and network
    elements can distinguish original transmissions from repairs. This
    distinction matters for congestion control -- RDATA may be rate-limited
    differently.


=============================================================================
SECTION 4: SEQUENCE NUMBERING AND GAP DETECTION
=============================================================================

Every ODATA packet carries a 32-bit sequence number. Receivers maintain
the next expected sequence number and detect gaps instantly:

    Expected: 5
    Received: [5] [6] [7] [9] [10]
                              ^
                         Gap detected: seq 8 is missing -> send NAK(8)

    Sequence space (32-bit, wraps around):
    0 -------- trail_seq ---------- lead_seq -------- 2^32-1
                  |                    |
                  +-- transmit window -+

    trail_seq: oldest sequence still in the transmit window
    lead_seq:  newest sequence transmitted

INTERVIEW: Q: How do HFT systems detect gaps in market data feeds?
INTERVIEW: A: Every market data message carries a sequence number.
    Receivers track the next expected sequence number per feed/channel.
    When a message arrives with seq > expected, the receiver knows
    messages [expected, seq-1] are missing. It immediately requests
    retransmission via the recovery channel. Gap detection must be
    sub-microsecond in competitive HFT systems. Some firms use hardware
    (FPGA) sequence checkers that flag gaps before software even sees
    the packet.


=============================================================================
SECTION 5: TRANSMIT WINDOW MANAGEMENT
=============================================================================

The transmit window is the range of sequence numbers the source retains
for potential retransmission:

    +-----------------------------------------------------------+
    |  ...  | already | transmit window (buffered) | not yet     |
    |       | purged  | [trail_seq ... lead_seq]   | sent        |
    +-----------------------------------------------------------+
                ^                                     ^
            Cannot recover                        Future data
            (NAK rejected)

    Window advances as:
        - New ODATA sent: lead_seq increments
        - Old data expires: trail_seq advances

    If a NAK arrives for seq < trail_seq, the source cannot fulfill it.
    The receiver must use an alternative recovery mechanism (e.g.,
    snapshot/refresh from a different source).

INTERVIEW: Q: What happens when a receiver requests retransmission of data
    that has already fallen out of the transmit window?
INTERVIEW: A: The source rejects the NAK (it no longer has the data).
    The receiver is now "unrecoverable" via the multicast channel. In
    exchange environments, the subscriber must fall back to a TCP-based
    snapshot/recovery service (e.g., CME's Market Recovery service) to
    rebuild state, then rejoin the incremental feed. This is expensive
    and adds latency -- HFT firms size their buffers and tune their
    systems to avoid this scenario.


=============================================================================
SECTION 6: NAK SUPPRESSION
=============================================================================

When many receivers lose the same packet, they would all send NAKs for
the same sequence number, causing a NAK implosion. PGM solves this with
NAK suppression:

    1. Receiver detects gap
    2. Receiver starts a random back-off timer before sending NAK
    3. If it hears an NCF for that sequence (meaning another receiver
       already NAK'd and the source confirmed), it cancels its own NAK
    4. Only the fastest NAK reaches the source

    Subscriber A:  gap(8) -> timer=50ms  -> [hears NCF(8)] -> cancel NAK
    Subscriber B:  gap(8) -> timer=20ms  -> NAK(8) sent!
    Subscriber C:  gap(8) -> timer=80ms  -> [hears NCF(8)] -> cancel NAK
    Source:                                 [receives NAK(8)] -> NCF(8) -> RDATA(8)

    The NCF is multicast to all receivers, so everyone knows recovery
    is in progress.

INTERVIEW: Q: Why is NAK suppression critical for large-scale market data?
INTERVIEW: A: Major exchanges serve thousands of subscribers. If a switch
    drops a packet, all subscribers behind that switch lose it. Without
    NAK suppression, thousands of identical retransmission requests flood
    the network simultaneously. NAK suppression ensures at most one (or a
    few) NAKs reach the source, dramatically reducing recovery traffic.


=============================================================================
SECTION 7: FEC IN PGM
=============================================================================

PGM supports proactive FEC (Forward Error Correction) using erasure codes:

    Original packets:  [1] [2] [3] [4]
    FEC parity packets: [P1] [P2]       (computed from 1-4)

    Any 4 of the 6 packets suffice to reconstruct the original 4.
    If only 1 or 2 packets are lost, no NAK is needed.

    +--------------------------------------------------+
    | FEC Group (k=4 data, h=2 parity)                 |
    |                                                  |
    | [D1] [D2] [D3] [D4] [P1] [P2]                   |
    |                                                  |
    | Receiver gets: [D1] [-] [D3] [D4] [P1] [P2]     |
    |   -> Can recover D2 from any 4 of 6 received     |
    |   -> No NAK needed!                              |
    +--------------------------------------------------+

    Trade-off: FEC adds bandwidth overhead (h/k extra) even when there
    is no loss. In HFT, this overhead is acceptable if it avoids the
    latency penalty of NAK-based recovery round trips.

INTERVIEW: Q: When would you prefer FEC over NACK-based recovery in HFT?
INTERVIEW: A: FEC is preferred when (1) latency of recovery round-trips is
    unacceptable, (2) loss patterns are predictable and moderate, and (3)
    bandwidth is available. For market data, FEC can mask occasional drops
    without any recovery delay. However, for burst losses exceeding the
    FEC capacity, NACK-based recovery is still needed as a fallback. Many
    production systems use a hybrid: FEC for common small losses, NAKs for
    rare large bursts.


=============================================================================
SECTION 8: PROTOCOL COMPARISON
=============================================================================

    +------------------+-----------+----------+----------+-----------+
    | Feature          | PGM       | SRM      | NORM     | UDP+App   |
    +------------------+-----------+----------+----------+-----------+
    | Recovery         | NACK      | NACK     | NACK+FEC | App-level |
    | NAK suppression  | Yes       | Yes      | Yes      | No (DIY)  |
    | FEC support      | Optional  | No       | Built-in | No (DIY)  |
    | Router assist    | Yes       | No       | Optional | No        |
    | Transmit window  | Yes       | Yes      | Yes      | App-level |
    | Congestion ctrl  | Yes       | Yes      | Yes      | No        |
    | HFT usage        | Rare      | No       | Rare     | Common    |
    +------------------+-----------+----------+----------+-----------+

    In practice, most HFT systems use UDP multicast with application-level
    sequence numbering and recovery (the "UDP+App" column). This gives
    maximum control over latency-sensitive recovery decisions.

INTERVIEW: Q: Why do most exchanges implement their own reliability layer
    rather than using PGM or NORM?
INTERVIEW: A: Exchange protocols need extremely tight control over recovery
    latency, buffer management, and congestion behavior. PGM and NORM are
    general-purpose and introduce overhead that is unacceptable for
    microsecond-sensitive market data. Custom implementations can:
    (1) Integrate gap detection with application-level state machines,
    (2) Use exchange-specific snapshot services for large gaps,
    (3) Prioritize recovery of specific instruments over others,
    (4) Implement hardware-accelerated (FPGA) sequence checking.
"""

import time
import random
import collections
import struct
import hashlib


# =============================================================================
# DEMO 1: Sequence Gap Detection Algorithm
# =============================================================================

def demo_1_sequence_gap_detection():
    """Simulate market data feed processing with gap detection."""
    print("=" * 70)
    print("DEMO 1: Sequence Gap Detection Algorithm")
    print("=" * 70)

    # Simulate an incoming market data feed with some missing packets
    # Sequence numbers that arrive (some are missing)
    all_sequences = list(range(1, 31))
    dropped = {5, 6, 14, 22, 23, 24}  # simulate network drops
    received_sequences = [s for s in all_sequences if s not in dropped]

    print(f"\nTotal packets sent by exchange: {len(all_sequences)}")
    print(f"Packets dropped in transit:    {sorted(dropped)}")
    print(f"Packets received:              {len(received_sequences)}")

    # Gap detection state machine
    next_expected = 1
    gaps_detected = []
    processed = 0
    buffered = {}  # out-of-order buffer

    print(f"\n{'Action':<40} {'Expected':>10} {'Received':>10} {'Gaps Found'}")
    print("-" * 78)

    for seq in received_sequences:
        if seq == next_expected:
            # In-order delivery
            processed += 1
            next_expected = seq + 1
            # Check buffer for consecutive packets
            while next_expected in buffered:
                processed += 1
                del buffered[next_expected]
                next_expected += 1
            action = f"Process seq {seq}"
        elif seq > next_expected:
            # Gap detected
            gap = list(range(next_expected, seq))
            gaps_detected.append((next_expected, seq - 1))
            action = f"GAP [{next_expected}-{seq-1}] -> NAK sent"
            buffered[seq] = True
            next_expected = seq + 1
            # Drain buffer
            while next_expected in buffered:
                processed += 1
                del buffered[next_expected]
                next_expected += 1
            processed += 1
        else:
            action = f"Duplicate/old seq {seq} (ignored)"

        if "GAP" in action:
            print(f"  {action:<40} {'':<10} {seq:>10} {gaps_detected[-1]}")
        elif seq % 5 == 0 or seq <= 3:
            print(f"  {action:<40} {seq:>10}")

    print(f"\n--- Gap Detection Summary ---")
    print(f"  Packets processed:    {processed}")
    print(f"  Gaps detected:        {len(gaps_detected)}")
    for start, end in gaps_detected:
        count = end - start + 1
        print(f"    Missing seqs {start}-{end} ({count} packet{'s' if count > 1 else ''})")
    print(f"  Total missing:        {sum(e - s + 1 for s, e in gaps_detected)}")
    print(f"  Packets in buffer:    {len(buffered)}")
    print()


# =============================================================================
# DEMO 2: PGM-Style NACK-Based Recovery Simulation
# =============================================================================

def demo_2_pgm_nack_recovery():
    """Simulate PGM-style publisher/subscriber with NAK-based recovery."""
    print("=" * 70)
    print("DEMO 2: PGM-Style NACK-Based Recovery Simulation")
    print("=" * 70)

    # Publisher state
    class PGMSource:
        def __init__(self, window_size=20):
            self.lead_seq = 0
            self.trail_seq = 0
            self.window_size = window_size
            self.transmit_buffer = {}  # seq -> data
            self.stats = {"odata_sent": 0, "rdata_sent": 0, "ncf_sent": 0,
                          "nak_received": 0, "nak_rejected": 0}

        def send_odata(self, data):
            self.lead_seq += 1
            self.transmit_buffer[self.lead_seq] = data
            # Advance trail if window exceeded
            if self.lead_seq - self.trail_seq > self.window_size:
                old_trail = self.trail_seq
                self.trail_seq = self.lead_seq - self.window_size
                for s in range(old_trail, self.trail_seq):
                    self.transmit_buffer.pop(s, None)
            self.stats["odata_sent"] += 1
            return self.lead_seq, data

        def handle_nak(self, seq):
            self.stats["nak_received"] += 1
            if seq < self.trail_seq:
                self.stats["nak_rejected"] += 1
                return None, "NAK_REJECTED"
            self.stats["ncf_sent"] += 1
            if seq in self.transmit_buffer:
                self.stats["rdata_sent"] += 1
                return self.transmit_buffer[seq], "RDATA"
            return None, "NAK_REJECTED"

    # Subscriber state
    class PGMReceiver:
        def __init__(self, name):
            self.name = name
            self.next_expected = 1
            self.received = {}
            self.pending_naks = set()

        def receive(self, seq, data, is_rdata=False):
            pkt_type = "RDATA" if is_rdata else "ODATA"
            self.received[seq] = data
            self.pending_naks.discard(seq)
            gaps = []
            if seq >= self.next_expected:
                if seq > self.next_expected:
                    for s in range(self.next_expected, seq):
                        if s not in self.received:
                            gaps.append(s)
                            self.pending_naks.add(s)
                self.next_expected = seq + 1
            return gaps

    source = PGMSource(window_size=15)
    sub_a = PGMReceiver("Sub-A")
    sub_b = PGMReceiver("Sub-B")

    # Simulate: send 12 packets, drop some for each subscriber
    drops_a = {4, 8}       # Sub-A misses packets 4 and 8
    drops_b = {4, 5, 11}   # Sub-B misses packets 4, 5, and 11
    messages = [f"TRADE_{i:03d}|AAPL|{150+i}.00|100" for i in range(1, 13)]

    print(f"\n--- Phase 1: Original Data Transmission ---")
    print(f"  Sending {len(messages)} ODATA packets")
    print(f"  Sub-A drops: {sorted(drops_a)}")
    print(f"  Sub-B drops: {sorted(drops_b)}")

    all_gaps_a = []
    all_gaps_b = []

    for i, msg in enumerate(messages):
        seq, data = source.send_odata(msg)
        if seq not in drops_a:
            gaps = sub_a.receive(seq, data)
            all_gaps_a.extend(gaps)
        if seq not in drops_b:
            gaps = sub_b.receive(seq, data)
            all_gaps_b.extend(gaps)

    print(f"\n  Sub-A detected gaps: {sorted(set(all_gaps_a))}")
    print(f"  Sub-B detected gaps: {sorted(set(all_gaps_b))}")

    # Phase 2: NAK and recovery
    print(f"\n--- Phase 2: NAK-Based Recovery ---")
    all_naks = set(all_gaps_a) | set(all_gaps_b)
    print(f"  Combined NAKs needed: {sorted(all_naks)}")

    for nak_seq in sorted(all_naks):
        data, status = source.handle_nak(nak_seq)
        if status == "RDATA":
            print(f"  NAK({nak_seq}) -> NCF({nak_seq}) -> RDATA({nak_seq}): {data[:30]}...")
            # Deliver RDATA to subscribers that need it
            if nak_seq in drops_a:
                sub_a.receive(nak_seq, data, is_rdata=True)
            if nak_seq in drops_b:
                sub_b.receive(nak_seq, data, is_rdata=True)
        else:
            print(f"  NAK({nak_seq}) -> REJECTED (out of window)")

    # Verification
    print(f"\n--- Recovery Verification ---")
    print(f"  Sub-A received: {len(sub_a.received)}/{len(messages)} "
          f"(pending NAKs: {sub_a.pending_naks or 'none'})")
    print(f"  Sub-B received: {len(sub_b.received)}/{len(messages)} "
          f"(pending NAKs: {sub_b.pending_naks or 'none'})")
    print(f"\n--- Source Statistics ---")
    for key, val in source.stats.items():
        print(f"  {key:<20}: {val}")
    print()


# =============================================================================
# DEMO 3: NAK Suppression Simulation
# =============================================================================

def demo_3_nak_suppression():
    """Simulate NAK suppression with multiple subscribers and random backoff."""
    print("=" * 70)
    print("DEMO 3: NAK Suppression Simulation")
    print("=" * 70)

    num_subscribers = 8
    lost_seq = 42  # all subscribers lost this packet
    max_backoff_ms = 100

    # Each subscriber picks a random backoff timer
    random.seed(37)  # deterministic for reproducibility
    subscribers = []
    for i in range(num_subscribers):
        backoff = random.randint(5, max_backoff_ms)
        subscribers.append({
            "name": f"Sub-{i+1}",
            "backoff_ms": backoff,
            "nak_sent": False,
            "nak_suppressed": False,
        })

    # Sort by backoff to simulate time progression
    subscribers.sort(key=lambda s: s["backoff_ms"])

    print(f"\n  {num_subscribers} subscribers all lost packet seq={lost_seq}")
    print(f"  Each starts a random backoff timer before sending NAK")
    print(f"  Max backoff: {max_backoff_ms}ms")

    print(f"\n{'Time(ms)':<10} {'Subscriber':<12} {'Action':<45}")
    print("-" * 67)

    ncf_sent_at = None
    ncf_propagation_delay = 5  # ms for NCF to reach all subscribers

    for sub in subscribers:
        t = sub["backoff_ms"]

        if ncf_sent_at is not None and t > ncf_sent_at + ncf_propagation_delay:
            # This subscriber heard the NCF before its timer expired
            sub["nak_suppressed"] = True
            print(f"  {t:<10} {sub['name']:<12} "
                  f"Heard NCF({lost_seq}) -> NAK suppressed")
        else:
            if ncf_sent_at is None:
                # First NAK -- source responds with NCF
                sub["nak_sent"] = True
                ncf_sent_at = t + 2  # 2ms for NAK to reach source + NCF back
                print(f"  {t:<10} {sub['name']:<12} "
                      f"Timer expired -> NAK({lost_seq}) SENT (first!)")
                print(f"  {t+1:<10} {'Source':<12} "
                      f"Received NAK({lost_seq}) -> NCF({lost_seq}) multicast")
                print(f"  {t+2:<10} {'Source':<12} "
                      f"RDATA({lost_seq}) sent to group")
            else:
                # NAK sent but NCF hasn't propagated yet
                sub["nak_sent"] = True
                print(f"  {t:<10} {sub['name']:<12} "
                      f"Timer expired -> NAK({lost_seq}) SENT (duplicate)")

    # Summary
    naks_sent = sum(1 for s in subscribers if s["nak_sent"])
    naks_suppressed = sum(1 for s in subscribers if s["nak_suppressed"])

    print(f"\n--- NAK Suppression Results ---")
    print(f"  Subscribers affected:    {num_subscribers}")
    print(f"  NAKs actually sent:      {naks_sent}")
    print(f"  NAKs suppressed:         {naks_suppressed}")
    print(f"  Suppression efficiency:  {naks_suppressed / num_subscribers * 100:.1f}%")
    print(f"  Without suppression:     {num_subscribers} NAKs would flood the source")
    print(f"  With suppression:        {naks_sent} NAK(s) reached the source")
    print()


# =============================================================================
# DEMO 4: Transmit Window Management
# =============================================================================

def demo_4_transmit_window():
    """Simulate transmit window advance and late NAK handling."""
    print("=" * 70)
    print("DEMO 4: Transmit Window Management")
    print("=" * 70)

    window_size = 10
    trail_seq = 1
    lead_seq = 0
    buffer = collections.OrderedDict()

    def advance_window():
        nonlocal trail_seq
        while lead_seq - trail_seq >= window_size:
            if trail_seq in buffer:
                del buffer[trail_seq]
            trail_seq += 1

    def send_packet(seq, data):
        nonlocal lead_seq
        lead_seq = seq
        buffer[seq] = data
        advance_window()

    def handle_nak(seq):
        if seq < trail_seq:
            return f"REJECTED (seq {seq} < trail {trail_seq}, already purged)"
        if seq in buffer:
            return f"RDATA sent (seq {seq}, data='{buffer[seq]}')"
        return f"REJECTED (seq {seq} not in buffer)"

    print(f"\n  Window size: {window_size} packets")
    print(f"  Sending 20 packets, then testing NAK recovery")

    # Send 20 packets
    for i in range(1, 21):
        data = f"MKT_UPDATE_{i:03d}"
        send_packet(i, data)

    print(f"\n  After sending 20 packets:")
    print(f"    trail_seq = {trail_seq}")
    print(f"    lead_seq  = {lead_seq}")
    print(f"    Window:     [{trail_seq} ... {lead_seq}]")
    print(f"    Buffered:   {list(buffer.keys())}")

    # Test various NAK scenarios
    print(f"\n--- NAK Handling Scenarios ---")
    test_naks = [5, 11, 15, 18, 21]
    for nak_seq in test_naks:
        result = handle_nak(nak_seq)
        status = "OK" if "RDATA" in result else "FAIL"
        print(f"  NAK(seq={nak_seq:>3}): [{status:>4}] {result}")

    # Simulate window advancing in real time
    print(f"\n--- Window Advance Over Time ---")
    print(f"  {'Step':<6} {'Action':<25} {'Trail':>6} {'Lead':>6} "
          f"{'Window Size':>12} {'Buffered'}")
    print("  " + "-" * 75)

    # Reset for this demo
    trail_seq = 1
    lead_seq = 0
    buffer.clear()

    steps = [
        ("Send 1-5",    range(1, 6)),
        ("Send 6-10",   range(6, 11)),
        ("Send 11-15",  range(11, 16)),
        ("Send 16-20",  range(16, 21)),
        ("Send 21-25",  range(21, 26)),
    ]

    for step_name, seq_range in steps:
        for s in seq_range:
            send_packet(s, f"D{s}")
        buffered_keys = list(buffer.keys())
        disp = f"[{buffered_keys[0]}..{buffered_keys[-1]}]" if buffered_keys else "[]"
        print(f"  {step_name:<25} {' ':>6} {trail_seq:>6} {lead_seq:>6} "
              f"{len(buffer):>12} {disp}")

    print(f"\n  [HFT Note] Transmit window sizing is critical. Too small and")
    print(f"  late receivers cannot recover. Too large and the source wastes")
    print(f"  memory. Exchange feed handlers typically size windows based on")
    print(f"  worst-case recovery latency (e.g., 5-10 seconds of data).")
    print()


# =============================================================================
# DEMO 5: FEC vs ARQ Comparison for Market Data Recovery
# =============================================================================

def demo_5_fec_vs_arq():
    """Compare FEC and ARQ recovery strategies with latency analysis."""
    print("=" * 70)
    print("DEMO 5: FEC vs ARQ Comparison for Market Data Recovery")
    print("=" * 70)

    # Simulation parameters
    num_packets = 100
    fec_group_size = 10      # k = data packets per FEC group
    fec_parity_packets = 3   # h = parity packets per group
    rtt_us = 200             # round-trip time in microseconds for NAK/RDATA
    loss_rates = [0.01, 0.05, 0.10, 0.20]

    random.seed(42)

    print(f"\n  Simulation parameters:")
    print(f"    Data packets:         {num_packets}")
    print(f"    FEC group size (k):   {fec_group_size}")
    print(f"    FEC parity pkts (h):  {fec_parity_packets}")
    print(f"    NAK round-trip:       {rtt_us} us")
    print(f"    Loss rates tested:    {loss_rates}")

    print(f"\n{'Loss Rate':<12} {'ARQ NAKs':<10} {'ARQ Delay(us)':<15} "
          f"{'FEC Groups':<12} {'FEC Fails':<11} {'FEC Delay(us)':<15} {'Winner'}")
    print("-" * 85)

    for loss_rate in loss_rates:
        # --- ARQ (NACK-based) analysis ---
        lost_packets = 0
        for _ in range(num_packets):
            if random.random() < loss_rate:
                lost_packets += 1

        arq_naks = lost_packets
        # Each NAK costs one RTT; assume sequential recovery
        arq_total_delay = arq_naks * rtt_us

        # --- FEC analysis ---
        num_groups = num_packets // fec_group_size
        total_fec_pkts = num_packets + num_groups * fec_parity_packets
        fec_unrecoverable = 0
        fec_nak_needed = 0

        for g in range(num_groups):
            # Each group has k data + h parity = k+h total
            group_total = fec_group_size + fec_parity_packets
            group_lost = 0
            for _ in range(group_total):
                if random.random() < loss_rate:
                    group_lost += 1
            # FEC can recover if losses <= h (parity packets)
            if group_lost > fec_parity_packets:
                fec_unrecoverable += 1
                fec_nak_needed += (group_lost - fec_parity_packets)

        fec_delay = fec_nak_needed * rtt_us  # only unrecoverable losses need NAK

        winner = "FEC" if fec_delay < arq_total_delay else "ARQ"
        if fec_delay == arq_total_delay:
            winner = "TIE"

        print(f"  {loss_rate:<12.0%} {arq_naks:<10} {arq_total_delay:<15} "
              f"{num_groups:<12} {fec_unrecoverable:<11} {fec_delay:<15} {winner}")

    # Bandwidth overhead comparison
    print(f"\n--- Bandwidth Overhead ---")
    fec_overhead_pct = (fec_parity_packets / fec_group_size) * 100
    print(f"  ARQ overhead:  0% when no loss (NAKs are small, negligible)")
    print(f"  FEC overhead:  {fec_overhead_pct:.0f}% always "
          f"({fec_parity_packets} parity per {fec_group_size} data packets)")
    print(f"  FEC trades constant bandwidth for lower recovery latency")

    # Latency distribution
    print(f"\n--- Recovery Latency Profile ---")
    print(f"  ARQ best case:   0 us (no loss)")
    print(f"  ARQ worst case:  {num_packets * rtt_us} us (all packets lost)")
    print(f"  ARQ per-loss:    {rtt_us} us per lost packet (1 RTT each)")
    print(f"  FEC best case:   0 us (losses within parity capacity)")
    print(f"  FEC worst case:  Only burst losses beyond h={fec_parity_packets} "
          f"per group trigger NAK")
    print(f"  FEC advantage:   Eliminates RTT delay for up to "
          f"{fec_parity_packets} losses per {fec_group_size} packets")

    print(f"\n  [HFT Insight] For market data, even a single NAK round-trip")
    print(f"  ({rtt_us} us) can mean missing a trading opportunity. FEC")
    print(f"  eliminates this delay for common loss patterns at the cost of")
    print(f"  {fec_overhead_pct:.0f}% extra bandwidth -- a worthwhile trade in most cases.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 37: RELIABLE MULTICAST")
    print("=" * 70 + "\n")

    demo_1_sequence_gap_detection()
    demo_2_pgm_nack_recovery()
    demo_3_nak_suppression()
    demo_4_transmit_window()
    demo_5_fec_vs_arq()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. UDP multicast is inherently unreliable. Packet loss from switch
       buffer overflow, NIC ring buffer overflow, and transient errors
       means applications MUST implement their own reliability layer.

    2. NACK-based recovery (used by PGM and most exchanges) scales far
       better than ACK-based recovery. Receivers only generate traffic
       when loss occurs, avoiding ACK implosion with thousands of
       subscribers.

    3. PGM's architecture (ODATA, RDATA, NAK, NCF) provides a clean
       framework for reliable multicast. Sequence numbers in every
       ODATA packet enable instant gap detection. NCF messages enable
       NAK suppression to prevent NAK implosion.

    4. The transmit window bounds the source's retransmission buffer.
       NAKs for sequences that have fallen out of the window are
       rejected -- the receiver must use a snapshot/recovery service.
       Window sizing directly impacts recoverability vs memory usage.

    5. FEC (Forward Error Correction) trades constant bandwidth overhead
       for zero-latency recovery of small losses. Combined with NACK-
       based recovery for larger bursts, FEC+NACK hybrids offer the
       best of both worlds for latency-sensitive market data.

    6. Production HFT systems typically implement custom application-level
       reliability rather than using PGM/NORM directly. This gives full
       control over gap detection, recovery prioritization, and hardware
       acceleration (FPGA sequence checkers). Understanding the principles
       (sequence numbering, NACK, NAK suppression, FEC, transmit windows)
       is essential regardless of the specific implementation.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 3208 — PGM Reliable Transport: sequence numbers, transmit
#   window, NAK-based repair, and NAK suppression, all taught here —
#   https://www.rfc-editor.org/rfc/rfc3208
# - RFC 5740 — NORM (NACK-Oriented Reliable Multicast): the main IETF
#   alternative to PGM, useful for the comparison in this lesson —
#   https://www.rfc-editor.org/rfc/rfc5740
# - RFC 3453 — Use of FEC in Reliable Multicast: the erasure-coding
#   theory behind PGM's proactive/reactive parity —
#   https://www.rfc-editor.org/rfc/rfc3453
# =============================================================================
