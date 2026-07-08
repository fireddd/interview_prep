"""
Day 32: TCP Extensions
======================
Topics Covered:
    1. TCP Fast Open (TFO) -- send data in SYN, save 1 RTT on reconnect
    2. TCP Timestamps (RFC 7323) -- RTTM and PAWS
    3. SACK (Selective Acknowledgment) -- report non-contiguous blocks
    4. DSACK (Duplicate SACK) -- detect spurious retransmissions
    5. ECN (Explicit Congestion Notification) -- signal congestion without loss
    6. Window Scaling (RFC 7323) -- windows beyond 64KB

=============================================================================
SECTION 1: TCP FAST OPEN (TFO)
=============================================================================

Standard TCP requires a full 3-way handshake before data can flow.
TFO allows the client to send data in the SYN packet on reconnect,
saving 1 RTT for previously-connected peers.

    STANDARD TCP (2 RTTs before response):
    -----------------------------------------------
    Client                          Server
      |---- SYN ---------------------->|   \
      |<--- SYN+ACK ------------------|    | 1 RTT (handshake)
      |---- ACK + DATA -------------->|   /
      |                                |   \
      |<--- DATA ---------------------|    | 1 RTT (request/response)
      |                                |   /
    Total: 2 RTT before first response byte

    TFO FIRST CONNECTION (gets cookie, still 2 RTTs):
    -----------------------------------------------
    Client                          Server
      |---- SYN + TFO cookie req ---->|   \
      |<--- SYN+ACK + TFO cookie ----|    | 1 RTT
      |---- ACK + DATA -------------->|   /
      |<--- DATA ---------------------|    | 1 RTT
    Total: 2 RTT (but client now has cookie)

    TFO SUBSEQUENT CONNECTION (1 RTT saved!):
    -----------------------------------------------
    Client                          Server
      |---- SYN + cookie + DATA ----->|   \  Server validates cookie,
      |<--- SYN+ACK + DATA ----------|    |  delivers data to app
      |---- ACK --------------------->|   /  immediately.
      |                                |
    Total: 1 RTT before first response byte

    TFO Cookie Option Format (RFC 7413):
    +--------+--------+--------+--------+--------+...+--------+
    | Kind=34| Length | Cookie (4-16 bytes)                    |
    +--------+--------+--------+--------+--------+...+--------+
      1 byte   1 byte   Variable (server-generated, opaque to client)

    HFT relevance: When reconnecting to an exchange after a disconnect,
    TFO saves 1 RTT. At 50us RTT on a colo link, that is 50us of missed
    market data. On cross-datacenter links (1-5ms RTT), the savings are
    even more significant for disaster recovery failover.

=============================================================================
SECTION 2: TCP TIMESTAMPS (RFC 7323)
=============================================================================

TCP timestamps serve two purposes:
    (a) RTTM -- Round-Trip Time Measurement: more accurate than using
        the retransmission timer alone, since every ACK carries timing info.
    (b) PAWS -- Protection Against Wrapped Sequence Numbers: prevents
        old duplicate segments from being accepted after seq wraps at 4GB.

    Timestamp Option Format:
    +--------+--------+--------+--------+--------+--------+
    | Kind=8 | Len=10 | TSval (4 bytes) | TSecr (4 bytes) |
    +--------+--------+--------+--------+--------+--------+
      1 byte   1 byte     Sender's          Echo of peer's
                           timestamp         last TSval

    RTTM calculation:
        Sender puts current clock in TSval when sending a segment.
        Receiver echoes it back in TSecr of the ACK.
        Sender computes: RTT = current_clock - TSecr_from_ACK

    PAWS mechanism:
        Each segment carries the sender's TSval. The receiver rejects
        any segment whose TSval is OLDER than the most recent one from
        that sender. This catches old duplicates even after seq wrap.

    Overhead: 10 bytes per segment (Kind + Len + 4B TSval + 4B TSecr),
    plus 2 bytes NOP padding for alignment = 12 bytes total in the
    TCP options field.

    HFT relevance: 10 bytes overhead per segment is significant on
    small messages. On a 50-byte market data update, timestamps add
    ~20% overhead. Some HFT firms disable timestamps on internal links
    where RTT is known and stable, and PAWS risk is negligible on
    low-latency paths.

=============================================================================
SECTION 3: SACK (SELECTIVE ACKNOWLEDGMENT)
=============================================================================

Standard TCP cumulative ACKs only report the highest contiguous byte
received. If segments 1, 2, 4, 5 arrive but 3 is lost, the receiver
can only ACK up to segment 2. The sender does not know if 4 and 5
arrived -- it might retransmit everything from 3 onward.

SACK solves this by letting the receiver report non-contiguous blocks:

    Without SACK:
    Sender window: [1][2][3][4][5][6][7]
    Receiver gets: [1][2][ ][4][5][ ][ ]
    ACK says:      "I have up to byte 2000" (cumulative)
    Sender must:   Retransmit 3, 4, 5, 6, 7 (wasteful!)

    With SACK:
    ACK says:      "I have up to 2000, ALSO have 3000-5000"
    Sender knows:  Only segment 3 is missing. Retransmit just that.

    SACK Option Formats:

    SACK Permitted (in SYN, negotiation):
    +--------+--------+
    | Kind=4 | Len=2  |
    +--------+--------+
      Sent in SYN and SYN+ACK to indicate SACK support.

    SACK Blocks (in ACK, reporting gaps):
    +--------+--------+--------+--------+--------+--------+--------+--------+
    | Kind=5 | Length | Left Edge 1 (4B)        | Right Edge 1 (4B)         |
    +--------+--------+--------+--------+--------+--------+--------+--------+
    |                  Left Edge 2 (4B)         | Right Edge 2 (4B)         |
    +--------+--------+--------+--------+--------+--------+--------+--------+
    ...up to 4 SACK blocks (limited by TCP options space, 40 bytes max)

    Each block reports: [left_edge, right_edge) -- left is first byte
    in the block, right is the byte AFTER the last byte in the block.

    SACK Scoreboard:
    +-----------+-----------+-----------+-----------+-----------+
    |  ACKed    |   LOST    |  SACKed   |   LOST    |  SACKed   |
    | (cum ACK) |  (hole)   | (block 1) |  (hole)   | (block 2) |
    +-----------+-----------+-----------+-----------+-----------+
    ^           ^           ^           ^           ^           ^
    snd_una     hole1_start sack1_left  hole2_start sack2_left  sack2_right

    The sender maintains a "scoreboard" tracking which bytes are SACKed.
    Only holes in the scoreboard need retransmission.

    HFT relevance: SACK is critical for HFT. Without SACK, a single
    lost packet on a busy feed causes the sender to retransmit potentially
    hundreds of segments (go-back-N). With SACK, only the lost segment
    is retransmitted. On exchange feeds with thousands of messages/second,
    SACK reduces recovery time from O(window) to O(1 segment).

=============================================================================
SECTION 4: DSACK (DUPLICATE SACK, RFC 2883)
=============================================================================

DSACK extends SACK to detect spurious retransmissions. When a receiver
gets a duplicate segment, it reports the duplicated range as the FIRST
SACK block, with the block falling BELOW the cumulative ACK point.

    Example: sender retransmits segment 1000-1500 unnecessarily.
    Receiver already has it, sends ACK with:
        Cumulative ACK: 5000
        SACK block 1: [1000, 1500)   <-- below cum ACK = DSACK!

    This tells the sender: "You retransmitted 1000-1500 but I already
    had it. Your retransmission was spurious."

    Why this matters:
    - Detects overly aggressive RTO (retransmission timeout).
    - Detects packet reordering mistaken for loss.
    - Helps the sender tune congestion control parameters.
    - Avoids unnecessary congestion window reduction.

    HFT relevance: spurious retransmissions waste bandwidth and
    inflate latency. DSACK feedback helps tune the TCP stack to
    distinguish reordering (common with ECMP/LAG) from actual loss.

=============================================================================
SECTION 5: ECN (EXPLICIT CONGESTION NOTIFICATION)
=============================================================================

Traditional TCP detects congestion only through packet loss. ECN allows
routers to signal congestion BEFORE dropping packets, reducing latency.

    IP Header ECN field (2 bits in the DSCP/ECN byte):
    +---+---+
    |ECT|CE |
    +---+---+
    00 = Not ECN-Capable (Non-ECT)
    01 = ECN-Capable Transport (ECT(1))
    10 = ECN-Capable Transport (ECT(0))
    11 = Congestion Experienced (CE)

    TCP Flags for ECN:
    +-----+-----+-----+
    | CWR | ECE | ... |
    +-----+-----+-----+
    bit 7   bit 6 (in the flags byte)

    ECN Negotiation (in TCP handshake):
    -----------------------------------------------
    Client                          Server
      |---- SYN (ECE=1, CWR=1) ----->|  "I support ECN"
      |<--- SYN+ACK (ECE=1) ---------|  "I support ECN too"
      |                                |

    ECN Congestion Signaling:
    -----------------------------------------------
    Sender         Router              Receiver
      |--- ECT(0) ----->|                  |
      |                  |-- CE ---------> |  Router marks CE
      |                  |                 |  instead of dropping
      |<--- ACK (ECE=1) ----------------  |  Receiver echoes ECE
      |--- CWR=1 ------->                 |  Sender reduces cwnd
      |                                    |  and sets CWR

    Without ECN:
      Router drops packet -> sender waits for RTO or triple dup ACK
      -> latency spike of 1 RTO (~200ms default) or 3 dup ACK times.

    With ECN:
      Router marks CE -> receiver echoes ECE in next ACK (~1 RTT) ->
      sender reduces cwnd gently. No packet loss, no retransmission.

    HFT relevance: ECN prevents the latency spike caused by loss-based
    congestion detection. On congested switch ports, ECN marking triggers
    a smooth cwnd reduction vs. the sharp drop from packet loss. This is
    critical for exchange connections where a single RTO can mean missing
    hundreds of price updates.

=============================================================================
SECTION 6: WINDOW SCALING (RFC 7323)
=============================================================================

The TCP window size field is 16 bits, limiting the advertised window
to 65535 bytes. On high-bandwidth, high-latency paths, this is far
too small (BDP = bandwidth * RTT).

    Example: 10 Gbps link, 1ms RTT
    BDP = 10e9 * 0.001 / 8 = 1,250,000 bytes
    Max window without scaling: 65,535 bytes
    Utilization: 65535 / 1250000 = 5.2% -- massively underutilized!

    Window Scale Option (negotiated in SYN only):
    +--------+--------+--------+
    | Kind=3 | Len=3  | Shift  |
    +--------+--------+--------+
      1 byte   1 byte   1 byte (0-14)

    Effective window = window_field << shift_count

    With shift=7: max window = 65535 << 7 = 8,388,480 bytes (~8MB)
    With shift=14: max window = 65535 << 14 = 1,073,725,440 bytes (~1GB)

    Both sides independently negotiate their shift count in SYN/SYN+ACK.
    The shift count applies to the RECEIVER's advertised window.

    HFT relevance: On colo links with sub-100us RTT, the BDP is small
    enough that window scaling is less critical. But for cross-DC
    replication or market data over longer paths, window scaling is
    essential to fill the pipe. Most modern kernels default to shift=7.

=============================================================================
SECTION 7: INTERVIEW Q&A -- HFT FOCUS
=============================================================================

Q1: How does TCP Fast Open save latency, and what is the security
    mechanism that prevents abuse?

A1: TFO allows the client to include application data in the SYN
    packet on subsequent connections to the same server. On the first
    connection, the server issues a TFO cookie (typically an encrypted
    hash of the client's IP). On reconnect, the client presents this
    cookie in the SYN. The server validates the cookie before delivering
    the SYN data to the application, preventing SYN-flood-with-data
    amplification attacks. This saves exactly 1 RTT because the server
    can process the request immediately instead of waiting for the third
    handshake packet. For HFT, this matters during exchange reconnection
    after a network blip -- at 100us RTT, TFO saves 100us of blackout.

Q2: Why might an HFT firm disable TCP timestamps on internal links?

A2: TCP timestamps add 12 bytes of overhead per segment (10 bytes for
    the option + 2 bytes NOP padding). On small messages like a 40-byte
    order (20B IP + 20B TCP + payload), timestamps increase per-packet
    overhead by ~30%. On internal colo links where RTT is stable and
    known (measured by hardware timestamping), RTTM provides no value.
    PAWS is unnecessary when bandwidth-delay products are small enough
    that sequence numbers will not wrap. The trade-off: you lose
    per-segment RTT measurement, but gain bandwidth and reduce
    serialization delay.

Q3: Explain how SACK helps during a burst of packet loss on a market
    data feed.

A3: Consider a market data TCP feed sending 1000 updates/second. If
    three non-contiguous packets are lost in a burst, without SACK the
    sender only knows the cumulative ACK point -- it must retransmit
    from the first lost packet onward (potentially hundreds of segments
    in a large window). With SACK, the receiver reports exactly which
    ranges it has received. The sender consults its SACK scoreboard and
    retransmits only the three lost segments. This reduces recovery
    bandwidth from O(window) to O(lost), and recovery time from
    multiple RTTs (waiting for each cumulative ACK to advance) to
    approximately 1 RTT for all three retransmissions sent in parallel.

Q4: What is the difference between SACK and DSACK, and why does DSACK
    matter for congestion control tuning?

A4: SACK reports non-contiguous blocks the receiver has. DSACK is a
    special case where the first SACK block falls below the cumulative
    ACK, meaning the receiver got a duplicate segment. DSACK tells the
    sender its retransmission was unnecessary -- the original was not
    actually lost, just reordered or delayed. This matters for congestion
    control because the sender may have halved its cwnd due to "loss"
    that was actually reordering. With DSACK feedback, algorithms like
    F-RTO and Eifel can undo the cwnd reduction, maintaining throughput.
    On paths with ECMP (common in data center fabrics), reordering is
    frequent, making DSACK essential for avoiding false congestion signals.

Q5: Walk through how ECN prevents a latency spike that packet-drop
    congestion detection would cause.

A5: Without ECN, when a switch buffer fills, it drops packets. The
    sender discovers the loss either through triple duplicate ACKs
    (~1 RTT) or retransmission timeout (~200ms). Either way, there is
    a latency spike for the affected segments. With ECN, the switch
    marks packets with CE (Congestion Experienced) in the IP header
    instead of dropping them. The receiver sees the CE mark and sets
    the ECE flag in its next ACK. The sender receives the ECE flag and
    reduces its congestion window, then sets CWR to tell the receiver
    to stop echoing ECE. No packet is lost, no retransmission is
    needed, and the latency spike is replaced by a smooth throughput
    reduction. For HFT, this means continuous market data flow during
    congestion instead of a data gap followed by a burst of retransmits.

Q6: How does window scaling interact with the TCP header's 16-bit
    window field?

A6: The window scale option is negotiated only during the SYN exchange.
    Each side advertises a shift count (0-14). After the handshake,
    every window field value in subsequent segments is left-shifted by
    the negotiated amount. So if the scale factor is 7 and the window
    field says 1000, the actual window is 1000 << 7 = 128,000 bytes.
    The SYN and SYN+ACK themselves carry unscaled window values.
    Critically, both directions can use different scale factors -- the
    scale factor you send in your SYN applies to windows YOU advertise
    in future segments.

Q7: If you see SACK blocks in a packet capture from an exchange feed,
    what does that tell you about the network?

A7: SACK blocks in ACKs indicate the receiver has detected gaps in
    the byte stream -- segments arrived out of order or were lost. If
    SACK blocks appear frequently, it suggests: (a) packet loss from
    switch buffer overflow or NIC ring buffer drops, (b) reordering
    from ECMP or LAG where different paths have different latencies,
    or (c) NIC interrupt coalescing causing bursty delivery. In an HFT
    context, frequent SACK blocks warrant investigation: check switch
    queue depths, NIC drop counters (ethtool -S), and whether the
    network path uses multipath routing. Even occasional SACK events
    add latency because the sender must wait for the SACK, identify
    the hole, and retransmit.
"""

import struct
import collections
import time


# =============================================================================
# DEMO 1: TCP Fast Open Handshake Simulation
# =============================================================================

def demo_tfo_handshake():
    """
    Simulates the TFO handshake flow, including cookie generation,
    SYN-with-data, and the latency savings calculation.
    Uses struct.pack to build TFO option bytes.
    """
    print("=" * 65)
    print("DEMO 1: TCP FAST OPEN HANDSHAKE SIMULATION")
    print("=" * 65)

    # TFO option kind and cookie construction
    TFO_KIND = 34

    def build_tfo_cookie_request():
        """Build a TFO option requesting a cookie (empty cookie field)."""
        # Kind=34, Length=2 (no cookie data -- this is a request)
        return struct.pack('!BB', TFO_KIND, 2)

    def build_tfo_cookie_response(cookie_bytes):
        """Build a TFO option containing the server's cookie."""
        length = 2 + len(cookie_bytes)  # Kind + Length + cookie
        return struct.pack('!BB', TFO_KIND, length) + cookie_bytes

    def build_tfo_syn_with_cookie(cookie_bytes):
        """Build a TFO option for SYN carrying a previously obtained cookie."""
        length = 2 + len(cookie_bytes)
        return struct.pack('!BB', TFO_KIND, length) + cookie_bytes

    def generate_tfo_cookie(client_ip):
        """
        Simulate server-side TFO cookie generation.
        Real implementations use AES-128 or SipHash keyed with a server secret.
        """
        # Simplified: hash the client IP with a fake server key
        import hashlib
        server_key = b'hft-exchange-secret-key-2024'
        mac = hashlib.sha256(server_key + client_ip.encode()).digest()[:8]
        return mac

    def parse_tfo_option(option_bytes):
        """Parse a TFO option and return its components."""
        kind, length = struct.unpack('!BB', option_bytes[:2])
        cookie = option_bytes[2:length] if length > 2 else None
        return {'kind': kind, 'length': length, 'cookie': cookie}

    client_ip = '10.0.1.50'
    server_ip = '10.0.1.1'
    rtt_us = 80  # microseconds (typical colo RTT)

    print(f"\n  Client: {client_ip}  Server: {server_ip}  RTT: {rtt_us} us\n")

    # --- Phase 1: Initial connection (get cookie) ---
    print("  --- PHASE 1: Initial connection (obtain TFO cookie) ---")

    # Client sends SYN with TFO cookie request
    tfo_req = build_tfo_cookie_request()
    parsed = parse_tfo_option(tfo_req)
    print(f"  [1] Client -> SYN + TFO cookie request")
    print(f"      Option bytes: {tfo_req.hex()}")
    print(f"      Parsed: kind={parsed['kind']}, length={parsed['length']}, "
          f"cookie={'(request)' if parsed['cookie'] is None else parsed['cookie'].hex()}")

    # Server generates cookie and responds
    cookie = generate_tfo_cookie(client_ip)
    tfo_resp = build_tfo_cookie_response(cookie)
    parsed = parse_tfo_option(tfo_resp)
    print(f"  [2] Server -> SYN+ACK + TFO cookie")
    print(f"      Option bytes: {tfo_resp.hex()}")
    print(f"      Parsed: kind={parsed['kind']}, length={parsed['length']}, "
          f"cookie={parsed['cookie'].hex()}")

    print(f"  [3] Client -> ACK + DATA (standard, no TFO benefit yet)")
    print(f"      Latency to first data delivery: 2 RTT = {2 * rtt_us} us")

    # --- Phase 2: Subsequent connection (use cookie) ---
    print(f"\n  --- PHASE 2: Subsequent connection (TFO with cookie) ---")

    tfo_syn = build_tfo_syn_with_cookie(cookie)
    parsed = parse_tfo_option(tfo_syn)
    request_data = b'GET /market/quotes HTTP/1.1\r\n'
    print(f"  [1] Client -> SYN + TFO cookie + DATA ({len(request_data)}B)")
    print(f"      TFO option: {tfo_syn.hex()}")
    print(f"      Cookie valid: server verifies against client IP")
    print(f"      Data delivered to application IMMEDIATELY on server")

    print(f"  [2] Server -> SYN+ACK + response DATA")
    print(f"      Latency to first data delivery: 1 RTT = {rtt_us} us")

    print(f"  [3] Client -> ACK")

    # --- Savings calculation ---
    print(f"\n  --- LATENCY SAVINGS ---")
    standard_us = 2 * rtt_us
    tfo_us = 1 * rtt_us
    savings_us = standard_us - tfo_us
    print(f"  Standard TCP:  {standard_us} us to first response")
    print(f"  TFO reconnect: {tfo_us} us to first response")
    print(f"  Savings:       {savings_us} us ({savings_us/standard_us*100:.0f}%)")
    print(f"  At 1000 reconnects/day: {savings_us * 1000 / 1e6:.3f}s total saved")

    # HFT relevance: on exchange reconnect after failover
    cross_dc_rtt = 2000  # 2ms cross-DC
    print(f"\n  Cross-DC failover scenario (RTT={cross_dc_rtt} us):")
    print(f"    Standard: {2 * cross_dc_rtt} us blackout")
    print(f"    TFO:      {1 * cross_dc_rtt} us blackout")
    print(f"    Savings:  {cross_dc_rtt} us = {cross_dc_rtt/1000:.1f}ms")
    print()


# =============================================================================
# DEMO 2: SACK Block Tracking and Selective Retransmission
# =============================================================================

def demo_sack_tracking():
    """
    Simulates a SACK scoreboard on the sender side, tracking which bytes
    have been SACKed and identifying holes for selective retransmission.
    Builds SACK option bytes using struct.pack.
    """
    print("=" * 65)
    print("DEMO 2: SACK BLOCK TRACKING AND SELECTIVE RETRANSMISSION")
    print("=" * 65)

    SACK_KIND = 5

    def build_sack_option(blocks):
        """
        Build a SACK option from a list of (left_edge, right_edge) tuples.
        Max 4 blocks due to TCP options space (40 bytes max).
        """
        blocks = blocks[:4]  # TCP options limit
        length = 2 + 8 * len(blocks)  # Kind + Len + 8 bytes per block
        option = struct.pack('!BB', SACK_KIND, length)
        for left, right in blocks:
            option += struct.pack('!II', left, right)
        return option

    def parse_sack_option(option_bytes):
        """Parse a SACK option and return the list of blocks."""
        kind, length = struct.unpack('!BB', option_bytes[:2])
        num_blocks = (length - 2) // 8
        blocks = []
        for i in range(num_blocks):
            offset = 2 + i * 8
            left, right = struct.unpack('!II', option_bytes[offset:offset + 8])
            blocks.append((left, right))
        return blocks

    class SACKScoreboard:
        """
        Sender-side SACK scoreboard. Tracks which bytes are cumulatively
        ACKed, which are SACKed, and which are holes (need retransmission).
        """
        def __init__(self, initial_seq, segment_size):
            self.snd_una = initial_seq  # cumulative ACK point
            self.segment_size = segment_size
            self.sacked_blocks = []  # list of (left, right)
            self.retransmit_queue = []

        def update(self, cum_ack, sack_blocks):
            """Update scoreboard with new ACK and SACK blocks."""
            self.snd_una = max(self.snd_una, cum_ack)
            # Merge new SACK blocks
            for block in sack_blocks:
                self._add_sack_block(block)
            # Remove SACKed ranges below cumulative ACK
            self.sacked_blocks = [
                (l, r) for l, r in self.sacked_blocks if r > self.snd_una
            ]
            # Identify holes
            self.retransmit_queue = self._find_holes()

        def _add_sack_block(self, new_block):
            """Add and merge a SACK block into the scoreboard."""
            self.sacked_blocks.append(new_block)
            # Sort by left edge and merge overlapping
            self.sacked_blocks.sort()
            merged = []
            for left, right in self.sacked_blocks:
                if merged and left <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], right))
                else:
                    merged.append((left, right))
            self.sacked_blocks = merged

        def _find_holes(self):
            """Find byte ranges between snd_una and SACKed blocks that need retransmit."""
            holes = []
            cursor = self.snd_una
            for left, right in self.sacked_blocks:
                if left > cursor:
                    holes.append((cursor, left))
                cursor = max(cursor, right)
            return holes

        def display(self, max_seq):
            """Visualize the scoreboard state."""
            line = []
            pos = self.snd_una
            seg = self.segment_size
            while pos < max_seq:
                # Check if this segment is SACKed
                is_sacked = any(l <= pos < r for l, r in self.sacked_blocks)
                is_hole = any(l <= pos < r for l, r in self.retransmit_queue)
                if is_sacked:
                    line.append('S')
                elif is_hole:
                    line.append('.')
                else:
                    line.append('?')
                pos += seg
            return ''.join(line)

    # Simulate a scenario: sender has segments 1000-9000 in flight
    seg_size = 1000
    initial_seq = 1000
    max_seq = 10000

    print(f"\n  Sender has segments in flight: seq {initial_seq}-{max_seq}")
    print(f"  Segment size: {seg_size} bytes")
    print(f"  Legend: S=SACKed  .=hole(lost)  ?=unknown\n")

    scoreboard = SACKScoreboard(initial_seq, seg_size)

    # Simulate ACKs arriving with SACK blocks
    ack_events = [
        # Segments 1000, 2000 received; 3000 lost; 4000-5000 received
        (2000, [(4000, 6000)], "Segments 1-2 ACKed, 4-5 SACKed, gap at 3"),
        # Segment 6000 also received
        (2000, [(4000, 7000)], "Segment 6 also SACKed"),
        # Segment 3000 retransmitted and received, cumulative ACK advances
        (7000, [], "Seg 3 retransmitted+received, cum ACK jumps to 7000"),
        # More data, segments 8000 lost, 9000 received
        (7000, [(8000, 9000), (9000, 10000)], "Seg 7 ACKed, 9 SACKed, gap at 8"),
        # All recovered
        (10000, [], "All recovered, cum ACK at 10000"),
    ]

    for i, (cum_ack, sack_blocks, description) in enumerate(ack_events):
        # Build and parse the SACK option for this ACK
        if sack_blocks:
            sack_opt = build_sack_option(sack_blocks)
            parsed_blocks = parse_sack_option(sack_opt)
            opt_hex = sack_opt.hex()
        else:
            parsed_blocks = []
            opt_hex = "(none)"

        scoreboard.update(cum_ack, parsed_blocks)

        print(f"  ACK #{i+1}: cum_ack={cum_ack}, SACK blocks={sack_blocks}")
        print(f"    Description: {description}")
        print(f"    SACK option hex: {opt_hex}")
        visual = scoreboard.display(max_seq)
        if visual:
            print(f"    Scoreboard:  [{visual}]  (from seq {scoreboard.snd_una})")
        print(f"    Holes to retransmit: {scoreboard.retransmit_queue}")
        print()

    # Comparison: without SACK
    print("  --- COMPARISON: Without SACK ---")
    print("  If only cumulative ACK is used:")
    print("    ACK=2000 with 3 segments lost -> sender retransmits 3000-9000")
    print("    That is 7 segments, but only 1 was lost!")
    print("    With SACK: sender retransmits only 3000-4000 (1 segment)")
    print("    Bandwidth savings: 6 segments = 6000 bytes")
    print()


# =============================================================================
# DEMO 3: TCP Timestamp Option and RTTM Calculation
# =============================================================================

def demo_timestamps():
    """
    Demonstrates building and parsing TCP timestamp options using
    struct.pack/unpack, and computing RTT from timestamp echoes.
    """
    print("=" * 65)
    print("DEMO 3: TCP TIMESTAMP OPTION AND RTTM CALCULATION")
    print("=" * 65)

    TIMESTAMP_KIND = 8
    NOP_KIND = 1

    def build_timestamp_option(tsval, tsecr):
        """
        Build a TCP timestamp option with NOP padding for 4-byte alignment.
        Layout: NOP + NOP + Kind=8 + Len=10 + TSval(4) + TSecr(4) = 12 bytes
        """
        return struct.pack('!BBBBII', NOP_KIND, NOP_KIND, TIMESTAMP_KIND, 10,
                           tsval, tsecr)

    def parse_timestamp_option(option_bytes):
        """Parse timestamp option bytes (with NOP padding)."""
        nop1, nop2, kind, length, tsval, tsecr = struct.unpack(
            '!BBBBII', option_bytes[:12]
        )
        return {
            'kind': kind,
            'length': length,
            'tsval': tsval,
            'tsecr': tsecr,
            'overhead_bytes': 12,
        }

    # Simulate a data exchange with timestamp-based RTT measurement
    # Clock units: 1 tick = 1 millisecond (Linux default is often 1ms)
    print(f"\n  Simulating data exchange with TCP timestamps")
    print(f"  Clock resolution: 1 tick = 1 ms\n")

    # (direction, tsval, tsecr, seq, description)
    Exchange = collections.namedtuple('Exchange', [
        'direction', 'tsval', 'tsecr', 'seq', 'desc'
    ])

    exchanges = [
        Exchange('C->S', 1000, 0,    100,  'SYN'),
        Exchange('S->C', 5000, 1000, 200,  'SYN+ACK'),
        Exchange('C->S', 1001, 5000, 101,  'ACK (handshake done)'),
        Exchange('C->S', 1005, 5000, 101,  'DATA (market order)'),
        Exchange('S->C', 5003, 1005, 201,  'ACK for order'),
        Exchange('C->S', 1020, 5003, 201,  'DATA (another order)'),
        Exchange('S->C', 5012, 1020, 301,  'ACK (slight delay)'),
        Exchange('C->S', 1080, 5012, 301,  'DATA (after pause)'),
        Exchange('S->C', 5085, 1080, 401,  'ACK'),
    ]

    # Track RTT measurements
    rtt_measurements = []
    send_times = {}  # tsval -> send time (ms) for RTT calculation

    print(f"  {'#':<4} {'Dir':<6} {'TSval':<8} {'TSecr':<8} {'Option Hex':<28} {'Desc'}")
    print(f"  {'-'*4} {'-'*6} {'-'*8} {'-'*8} {'-'*28} {'-'*20}")

    for i, ex in enumerate(exchanges):
        opt = build_timestamp_option(ex.tsval, ex.tsecr)
        parsed = parse_timestamp_option(opt)

        print(f"  {i+1:<4} {ex.direction:<6} {ex.tsval:<8} {ex.tsecr:<8} "
              f"{opt.hex():<28} {ex.desc}")

        # Record send times for RTTM
        send_times[ex.tsval] = ex.tsval  # using tsval as "clock time"

        # When we get a TSecr > 0, compute RTT
        if ex.tsecr > 0 and ex.tsecr in send_times:
            rtt = ex.tsval - ex.tsecr
            rtt_measurements.append((ex.direction, ex.tsval, ex.tsecr, rtt))

    print(f"\n  RTT Measurements (from timestamp echoes):")
    print(f"  {'Direction':<10} {'My Clock':<10} {'Echoed TS':<10} {'RTT (ticks)':<12}")
    print(f"  {'-'*10} {'-'*10} {'-'*10} {'-'*12}")
    for direction, now, echoed, rtt in rtt_measurements:
        print(f"  {direction:<10} {now:<10} {echoed:<10} {rtt:<12}")

    if rtt_measurements:
        rtts = [r[3] for r in rtt_measurements]
        avg_rtt = sum(rtts) / len(rtts)
        min_rtt = min(rtts)
        max_rtt = max(rtts)
        print(f"\n  RTT statistics: min={min_rtt} avg={avg_rtt:.1f} max={max_rtt} ticks")

    # Overhead analysis
    print(f"\n  --- OVERHEAD ANALYSIS ---")
    small_msg = 40  # typical small HFT message payload
    tcp_hdr = 20
    ip_hdr = 20
    ts_overhead = 12  # NOP + NOP + timestamp option
    total_no_ts = ip_hdr + tcp_hdr + small_msg
    total_with_ts = ip_hdr + tcp_hdr + ts_overhead + small_msg
    print(f"  Small HFT message payload:   {small_msg} bytes")
    print(f"  Without timestamps:          {total_no_ts} bytes on wire")
    print(f"  With timestamps:             {total_with_ts} bytes on wire")
    print(f"  Overhead:                    {ts_overhead} bytes "
          f"({ts_overhead/total_no_ts*100:.1f}% increase)")
    print(f"  At 100K msgs/sec:            {ts_overhead * 100000 / 1e6:.2f} MB/s wasted")
    print()


# =============================================================================
# DEMO 4: ECN Negotiation and Congestion Signaling
# =============================================================================

def demo_ecn_signaling():
    """
    Simulates ECN negotiation in the TCP handshake and the congestion
    signaling flow through a network with an ECN-capable router.
    """
    print("=" * 65)
    print("DEMO 4: ECN NEGOTIATION AND CONGESTION SIGNALING")
    print("=" * 65)

    # TCP flag bits
    FLAG_FIN = 0x01
    FLAG_SYN = 0x02
    FLAG_RST = 0x04
    FLAG_PSH = 0x08
    FLAG_ACK = 0x10
    FLAG_URG = 0x20
    FLAG_ECE = 0x40
    FLAG_CWR = 0x80

    # IP ECN field values (2 bits)
    ECN_NOT_ECT = 0b00
    ECN_ECT_1   = 0b01
    ECN_ECT_0   = 0b10
    ECN_CE      = 0b11

    def ecn_name(ecn_bits):
        names = {0b00: 'Not-ECT', 0b01: 'ECT(1)', 0b10: 'ECT(0)', 0b11: 'CE'}
        return names.get(ecn_bits, 'unknown')

    def flags_str(flags):
        parts = []
        if flags & FLAG_SYN: parts.append('SYN')
        if flags & FLAG_ACK: parts.append('ACK')
        if flags & FLAG_PSH: parts.append('PSH')
        if flags & FLAG_FIN: parts.append('FIN')
        if flags & FLAG_ECE: parts.append('ECE')
        if flags & FLAG_CWR: parts.append('CWR')
        return '+'.join(parts) if parts else 'none'

    def build_ip_dscp_ecn(dscp, ecn):
        """Build the DSCP/ECN byte from the IP header (TOS field)."""
        return struct.pack('!B', (dscp << 2) | ecn)

    def parse_ip_dscp_ecn(byte_val):
        """Parse DSCP and ECN from the TOS byte."""
        val = struct.unpack('!B', byte_val)[0]
        return {'dscp': val >> 2, 'ecn': val & 0x03}

    # --- ECN Negotiation ---
    print(f"\n  --- ECN NEGOTIATION (TCP Handshake) ---\n")

    Packet = collections.namedtuple('Packet', [
        'direction', 'tcp_flags', 'ip_ecn', 'cwnd', 'desc'
    ])

    negotiation = [
        Packet('Client->Server', FLAG_SYN | FLAG_ECE | FLAG_CWR, ECN_NOT_ECT,
               10, 'SYN with ECE+CWR: "I support ECN"'),
        Packet('Server->Client', FLAG_SYN | FLAG_ACK | FLAG_ECE, ECN_NOT_ECT,
               10, 'SYN+ACK with ECE: "I support ECN too"'),
        Packet('Client->Server', FLAG_ACK, ECN_ECT_0,
               10, 'ACK: ECN negotiated, data uses ECT(0)'),
    ]

    for pkt in negotiation:
        dscp_ecn = build_ip_dscp_ecn(0, pkt.ip_ecn)
        parsed = parse_ip_dscp_ecn(dscp_ecn)
        print(f"  {pkt.direction:<20} TCP:[{flags_str(pkt.tcp_flags):<12}] "
              f"IP-ECN:{ecn_name(parsed['ecn']):<8} {pkt.desc}")

    # --- ECN Congestion Signaling ---
    print(f"\n  --- ECN CONGESTION SIGNALING (Data Phase) ---\n")

    Event = collections.namedtuple('Event', [
        'step', 'actor', 'tcp_flags', 'ip_ecn', 'cwnd', 'desc'
    ])

    signaling = [
        Event(1, 'Sender->Router',  FLAG_PSH | FLAG_ACK, ECN_ECT_0, 10,
              'Normal data, ECT(0) marking'),
        Event(2, 'Sender->Router',  FLAG_PSH | FLAG_ACK, ECN_ECT_0, 10,
              'More data, ECT(0)'),
        Event(3, 'Router->Receiver', FLAG_PSH | FLAG_ACK, ECN_CE, 10,
              'Router marks CE (queue > threshold)'),
        Event(4, 'Receiver->Sender', FLAG_ACK | FLAG_ECE, ECN_ECT_0, 10,
              'Receiver echoes ECE to sender'),
        Event(5, 'Sender->Router',  FLAG_PSH | FLAG_ACK | FLAG_CWR, ECN_ECT_0, 7,
              'Sender sets CWR, reduces cwnd 10->7'),
        Event(6, 'Router->Receiver', FLAG_PSH | FLAG_ACK | FLAG_CWR, ECN_ECT_0, 7,
              'Router queue draining, no CE mark'),
        Event(7, 'Receiver->Sender', FLAG_ACK, ECN_ECT_0, 7,
              'Receiver stops ECE (saw CWR)'),
        Event(8, 'Sender->Router',  FLAG_PSH | FLAG_ACK, ECN_ECT_0, 7,
              'Normal operation at reduced cwnd'),
    ]

    print(f"  {'Step':<5} {'Path':<22} {'TCP Flags':<16} {'IP-ECN':<10} "
          f"{'cwnd':<6} Description")
    print(f"  {'-'*5} {'-'*22} {'-'*16} {'-'*10} {'-'*6} {'-'*35}")

    for ev in signaling:
        dscp_ecn = build_ip_dscp_ecn(0, ev.ip_ecn)
        parsed = parse_ip_dscp_ecn(dscp_ecn)
        print(f"  {ev.step:<5} {ev.actor:<22} {flags_str(ev.tcp_flags):<16} "
              f"{ecn_name(parsed['ecn']):<10} {ev.cwnd:<6} {ev.desc}")

    # --- Comparison: ECN vs Drop ---
    print(f"\n  --- COMPARISON: ECN vs PACKET DROP ---\n")
    rtt_us = 100  # microseconds
    rto_ms = 200  # milliseconds
    print(f"  Scenario: congested switch port, RTT={rtt_us}us, RTO={rto_ms}ms\n")
    print(f"  Without ECN (packet drop):")
    print(f"    Router drops packet")
    print(f"    Best case: 3 dup ACKs -> fast retransmit -> ~{rtt_us}us delay")
    print(f"    Worst case: RTO timeout -> {rto_ms}ms delay (2000x longer!)")
    print(f"    cwnd halved abruptly")
    print(f"\n  With ECN (CE marking):")
    print(f"    Router marks CE, delivers packet intact")
    print(f"    Receiver echoes ECE in next ACK -> ~{rtt_us}us signaling")
    print(f"    NO packet loss, NO retransmission, NO data gap")
    print(f"    cwnd reduced smoothly")
    print(f"\n  HFT impact: {rto_ms}ms RTO = {rto_ms * 1000}us of missed market data")
    print()


# =============================================================================
# DEMO 5: Window Scaling Negotiation and Effective Window
# =============================================================================

def demo_window_scaling():
    """
    Demonstrates window scale option negotiation and the calculation
    of effective receive windows with various scale factors.
    Uses struct.pack for building the window scale option.
    """
    print("=" * 65)
    print("DEMO 5: WINDOW SCALING NEGOTIATION AND EFFECTIVE WINDOW")
    print("=" * 65)

    WSCALE_KIND = 3

    def build_wscale_option(shift_count):
        """Build a TCP Window Scale option: Kind=3, Length=3, Shift."""
        return struct.pack('!BBB', WSCALE_KIND, 3, shift_count)

    def parse_wscale_option(option_bytes):
        """Parse a Window Scale option."""
        kind, length, shift = struct.unpack('!BBB', option_bytes[:3])
        return {'kind': kind, 'length': length, 'shift': shift}

    # --- Window Scale Negotiation ---
    print(f"\n  --- WINDOW SCALE NEGOTIATION ---\n")

    client_shift = 7   # common Linux default
    server_shift = 8   # server may use different value

    client_opt = build_wscale_option(client_shift)
    server_opt = build_wscale_option(server_shift)

    c_parsed = parse_wscale_option(client_opt)
    s_parsed = parse_wscale_option(server_opt)

    print(f"  Client SYN:     Window Scale option = {client_opt.hex()}")
    print(f"    Parsed: kind={c_parsed['kind']}, len={c_parsed['length']}, "
          f"shift={c_parsed['shift']}")
    print(f"    Client advertises: shift={client_shift} for its receive window")
    print(f"  Server SYN+ACK: Window Scale option = {server_opt.hex()}")
    print(f"    Parsed: kind={s_parsed['kind']}, len={s_parsed['length']}, "
          f"shift={s_parsed['shift']}")
    print(f"    Server advertises: shift={server_shift} for its receive window")

    print(f"\n  After negotiation:")
    print(f"    Windows advertised BY CLIENT are scaled by shift={client_shift}")
    print(f"    Windows advertised BY SERVER are scaled by shift={server_shift}")

    # --- Effective Window Calculation ---
    print(f"\n  --- EFFECTIVE WINDOW SIZES ---\n")

    # Simulate various window field values with different scale factors
    print(f"  {'Window Field':<14} {'Shift':<7} {'Effective Window':<20} {'Capacity'}")
    print(f"  {'-'*14} {'-'*7} {'-'*20} {'-'*25}")

    test_cases = [
        (65535, 0,  "No scaling (classic TCP)"),
        (65535, 7,  "Linux default (shift=7)"),
        (65535, 8,  "Moderate scaling"),
        (65535, 10, "Large window"),
        (65535, 14, "Maximum scaling"),
        (1000,  7,  "Small advertised window"),
        (16384, 7,  "Medium advertised window"),
    ]

    for window_field, shift, label in test_cases:
        effective = window_field << shift
        print(f"  {window_field:<14} {shift:<7} {effective:<20,} {label}")

    # --- BDP Analysis ---
    print(f"\n  --- BANDWIDTH-DELAY PRODUCT ANALYSIS ---\n")

    scenarios = [
        ("HFT Colo (10G, 50us)",    10e9,  50e-6),
        ("Cross-DC (10G, 2ms)",     10e9,  2e-3),
        ("WAN repl (1G, 20ms)",     1e9,   20e-3),
        ("Trans-ocean (10G, 60ms)", 10e9,  60e-3),
    ]

    print(f"  {'Scenario':<30} {'BDP (bytes)':<15} {'Min Shift':<10} "
          f"{'Eff. Window':<15} {'Util@64KB'}")
    print(f"  {'-'*30} {'-'*15} {'-'*10} {'-'*15} {'-'*10}")

    for name, bw_bps, rtt_s in scenarios:
        bdp = int(bw_bps * rtt_s / 8)
        # Find minimum shift to cover BDP
        min_shift = 0
        while (65535 << min_shift) < bdp and min_shift < 14:
            min_shift += 1
        eff_window = 65535 << min_shift
        util_no_scale = min(65535 / bdp * 100, 100) if bdp > 0 else 100
        print(f"  {name:<30} {bdp:<15,} {min_shift:<10} "
              f"{eff_window:<15,} {util_no_scale:.1f}%")

    print(f"\n  Key insight: On HFT colo links (low RTT), BDP is tiny and")
    print(f"  window scaling is unnecessary. On cross-DC or WAN links,")
    print(f"  without scaling the pipe is massively underutilized.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 65)
    print("  DAY 32: TCP EXTENSIONS")
    print("  TFO, Timestamps, SACK, DSACK, ECN, Window Scaling")
    print("=" * 65 + "\n")

    demo_tfo_handshake()
    demo_sack_tracking()
    demo_timestamps()
    demo_ecn_signaling()
    demo_window_scaling()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
  1. TCP Fast Open saves 1 RTT on reconnect by sending data in the
     SYN packet. The TFO cookie prevents abuse. For HFT, this reduces
     blackout time during exchange reconnection after failover.

  2. TCP timestamps (12 bytes overhead with padding) enable per-segment
     RTT measurement (RTTM) and protection against wrapped sequence
     numbers (PAWS). HFT firms may disable them on internal links to
     save bandwidth on small messages.

  3. SACK transforms TCP loss recovery from O(window) to O(lost) by
     letting the receiver report exactly which non-contiguous blocks
     it has received. The sender's SACK scoreboard tracks holes and
     retransmits only missing segments.

  4. DSACK detects spurious retransmissions by reporting duplicate
     segments below the cumulative ACK point. This helps the sender
     distinguish reordering from loss, avoiding unnecessary cwnd
     reduction on paths with ECMP-induced reordering.

  5. ECN replaces packet drops with explicit marking (CE bit). The
     receiver echoes ECE, the sender responds with CWR. This avoids
     the latency spike of loss-based congestion detection -- critical
     for HFT where an RTO timeout means hundreds of microseconds
     of missed market data.

  6. Window scaling extends the 16-bit window field using a shift
     count (0-14) negotiated in the SYN. On colo links with tiny BDP,
     scaling is unnecessary. On cross-DC or WAN links, without scaling
     the pipe utilization can be single-digit percentages.

  7. All these extensions are negotiated in the SYN/SYN+ACK exchange.
     A middlebox that strips TCP options (firewalls, load balancers)
     will silently disable these features. Always verify negotiation
     in packet captures when debugging performance issues.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 7413 — TCP Fast Open — the cookie mechanism that carries data in
#   the SYN to save a round trip on reconnection —
#   https://www.rfc-editor.org/rfc/rfc7413
# - RFC 7323 — TCP Extensions for High Performance — the Timestamps
#   option for RTTM and PAWS, plus window scaling —
#   https://www.rfc-editor.org/rfc/rfc7323
# - RFC 2018 — TCP Selective Acknowledgment Options — how SACK blocks
#   report non-contiguous received data to avoid needless retransmits —
#   https://www.rfc-editor.org/rfc/rfc2018
# - RFC 3168 — The Addition of Explicit Congestion Notification (ECN) —
#   the ECT/CE codepoints and ECE/CWR flags that signal congestion —
#   https://www.rfc-editor.org/rfc/rfc3168
# =============================================================================
