"""
Day 26: TCP Flow Control -- Sliding Window, rwnd, Window Scaling, Zero Window
==============================================================================

Topics Covered:
    1. Receiver-side flow control and the receive window (rwnd)
    2. Sliding window mechanics
    3. Window scaling (RFC 7323)
    4. Zero window and window probes (persist timer)
    5. Silly window syndrome and prevention
    6. Bandwidth-delay product and optimal window sizing

=============================================================================
SECTION 1: THE RECEIVE WINDOW (rwnd)
=============================================================================

TCP flow control prevents a fast sender from overwhelming a slow receiver.
The receiver advertises its available buffer space in every ACK via the
Window Size field (16 bits) in the TCP header.

    TCP Header (bytes 14-15 of the 20-byte base header):

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |          Source Port          |       Destination Port        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                        Sequence Number                        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Acknowledgment Number                      |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |  Data |       |C|E|U|A|P|R|S|F|                               |
    | Offset| Rsrvd |W|C|R|C|S|S|Y|I|         Window Size          |
    |       |       |R|E|G|K|H|T|N|N|  (16 bits = max 65535)       |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |           Checksum            |         Urgent Pointer        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

The effective send window = min(cwnd, rwnd):
  - cwnd = congestion window (sender-side, controlled by congestion algo)
  - rwnd = receive window (receiver-side, advertised in ACKs)

HFT relevance: In HFT, the receiver is typically a trading application
consuming market data. If the application cannot consume data fast enough,
rwnd shrinks, causing the sender (exchange feed handler) to throttle.
This is "exchange backpressure" -- a critical failure mode.


=============================================================================
SECTION 2: SLIDING WINDOW MECHANICS
=============================================================================

The sliding window tracks which bytes are sendable, in-flight, and
acknowledged. It slides forward as ACKs arrive.

    Byte sequence:
    1   2   3   4   5   6   7   8   9  10  11  12  13  14  15  16
    +---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
    | A | A | A | S | S | S | U | U | U | U | . | . | . | . | . | . |
    +---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
    |<- ACKed  ->|<- Sent,   ->|<- Usable,  ->|<- Not usable      ->|
    |  (done)    | not ACKed   | not yet sent  |  (outside window)   |
                 |                             |
                 SND.UNA                       SND.UNA + SND.WND

    A = Acknowledged (receiver confirmed receipt)
    S = Sent but not yet acknowledged (in-flight)
    U = Usable window (can send immediately)
    . = Outside window (must wait for window to advance)

    Window slides right as ACKs arrive:

    BEFORE ACK(5):
    [---ACKed---|---Sent---|--Usable--|-Not usable-]
     1  2  3    4  5  6    7  8  9 10  11 12 13 14

    AFTER ACK(5) (window advances by 2):
    [------ACKed------|---Sent-|--Usable--|--Not usable--]
     1  2  3  4  5     6       7  8  9 10  11 12 13 14

HFT relevance: Small windows create stop-and-wait behavior. For a 10Gbps
link with 100us RTT, the bandwidth-delay product is 125KB -- a 64KB window
(without scaling) leaves half the pipe idle.


=============================================================================
SECTION 3: WINDOW SCALING (RFC 7323)
=============================================================================

The 16-bit Window Size field caps the window at 65535 bytes (64KB).
Modern networks need much larger windows.

Window Scaling is a TCP option negotiated during the 3-way handshake:

    SYN:        [Window Scale: shift_count]   (e.g., shift=7)
    SYN-ACK:    [Window Scale: shift_count]   (e.g., shift=7)

    Actual window = Window_Size_Field << shift_count
    Max shift count = 14
    Max window = 65535 << 14 = 1,073,725,440 bytes (~1 GB)

    TCP Option Format (Kind=3, Length=3):
    +--------+--------+--------+
    | Kind=3 | Len=3  | Shift  |
    +--------+--------+--------+
       1 byte  1 byte  1 byte

    Example: Window field = 512, shift = 7
    Actual window = 512 << 7 = 512 * 128 = 65,536 bytes

    Common scale factors:
    +-------+-------------------+
    | Shift |    Max Window     |
    +-------+-------------------+
    |   0   |     65,535  (64K) |
    |   7   |  8,388,480  (8M)  |
    |  10   | 67,107,840  (64M) |
    |  14   |  ~1,073,725,440   |
    +-------+-------------------+

HFT relevance: Window scaling MUST be enabled on all HFT systems. Without
it, the 64KB cap starves throughput on anything beyond a short LAN. Most
Linux systems enable this by default (net.ipv4.tcp_window_scaling=1), but
it is worth verifying in production configs.


=============================================================================
SECTION 4: ZERO WINDOW AND WINDOW PROBES
=============================================================================

When the receiver's buffer is full, it advertises rwnd=0 (zero window).
The sender must stop transmitting.

    Sender                          Receiver
      |                                |
      |------- Data (seq=1000) ------->|  Receiver buffer filling up
      |<------ ACK, rwnd=500 ---------|
      |------- Data (seq=1500) ------->|  Buffer almost full
      |<------ ACK, rwnd=0 -----------|  ZERO WINDOW -- stop sending!
      |                                |
      |  [sender blocked, starts       |  [receiver processing data,
      |   persist timer]               |   draining buffer]
      |                                |
      |------- Window Probe ---------->|  1-byte probe after timer
      |<------ ACK, rwnd=0 -----------|  Still full
      |                                |
      |------- Window Probe ---------->|  Retry with backoff
      |<------ ACK, rwnd=8192 --------|  Buffer drained! Resume.
      |------- Data (seq=1500) ------->|
      |                                |

The persist timer prevents deadlock: if the receiver sends a window update
ACK but it is lost, the sender would wait forever. Window probes (typically
1 byte of data) break the deadlock.

HFT relevance: Zero window from an exchange feed = you are falling behind
on market data. This is catastrophic -- stale data means stale pricing and
potential adverse fills. Monitoring for zero window events is essential.


=============================================================================
SECTION 5: SILLY WINDOW SYNDROME (SWS)
=============================================================================

SWS occurs when tiny window updates cause the sender to transmit
inefficiently small segments:

    Receiver opens 1 byte -> Sender sends 1-byte segment (40 bytes overhead)
    Receiver opens 1 byte -> Sender sends 1-byte segment ...
    Repeat -> terrible throughput

Prevention -- two-sided approach:
    Receiver (Clark's solution): Do not advertise a window update unless
        the window has grown by at least min(MSS, buffer_size/2).
    Sender (Nagle's algorithm): Do not send small segments if there is
        unacknowledged data outstanding. Accumulate until either:
        - Enough data to fill a full MSS segment, OR
        - All previously sent data has been acknowledged.

HFT relevance: Nagle's algorithm adds latency by coalescing small writes.
HFT systems ALWAYS disable Nagle via TCP_NODELAY. Clark's solution on the
receiver side is beneficial and should remain active.


=============================================================================
SECTION 6: BANDWIDTH-DELAY PRODUCT (BDP) AND WINDOW SIZING
=============================================================================

BDP = Bandwidth * RTT (round-trip time)

This gives the amount of data "in flight" needed to fully utilize the link.
The TCP window must be >= BDP for full throughput.

    Example: 10 Gbps link, 100 us RTT
    BDP = 10,000,000,000 bits/s * 0.0001 s = 1,000,000 bits = 125,000 bytes

    Without window scaling: max window = 64 KB = 65,535 bytes
    Utilization = 65,535 / 125,000 = 52.4% -- nearly half the pipe wasted!

    With window scaling (shift=7): max window = 8 MB >> BDP -- full pipe.

    +--------------------+--------+-------------+------------------------+
    | Scenario           | RTT    | BDP         | Min Window Needed      |
    +--------------------+--------+-------------+------------------------+
    | Co-located (HFT)   | 10 us  | 12.5 KB     | 16 KB (no scaling ok)  |
    | Same data center   | 100 us | 125 KB      | 128 KB (scaling needed)|
    | Cross-country      | 40 ms  | 50 MB       | 64 MB (shift >= 10)    |
    | Transatlantic      | 80 ms  | 100 MB      | 128 MB (shift >= 11)   |
    +--------------------+--------+-------------+------------------------+

HFT relevance: Co-located HFT systems have very low RTT so BDP is small.
But feed handlers pulling data from remote exchanges need proper window
sizing. Always calculate BDP for each link and configure appropriately.


=============================================================================
SECTION 7: HFT INTERVIEW Q&A
=============================================================================

Q1: What is the difference between cwnd and rwnd, and which one limits
    throughput in practice for HFT systems?
A1: cwnd (congestion window) is maintained by the sender to avoid
    overwhelming the network. rwnd (receive window) is advertised by
    the receiver to avoid overwhelming its buffer. The effective window
    is min(cwnd, rwnd). In co-located HFT, the network is rarely
    congested, so rwnd is typically the binding constraint -- especially
    when the application is slow to consume data from the socket buffer.

Q2: Why must window scaling be negotiated during the SYN handshake?
A2: Window scaling is a TCP option (Kind=3) that can only be set during
    connection establishment. Both sides must include it in their SYN/
    SYN-ACK. If either side omits it, no scaling is used for the entire
    connection. This is because middleboxes and the receiver need to know
    the scale factor before any data flows. You cannot change it mid-
    connection.

Q3: A trading system is experiencing stale market data. tcpdump shows
    zero window events from the feed handler. What is happening and how
    do you fix it?
A3: The feed handler's receive buffer is full because the application is
    not reading data fast enough. The exchange stops sending (zero window).
    Fixes: (1) Increase SO_RCVBUF to buy time, (2) Profile the consumer
    application to find the bottleneck, (3) Consider kernel bypass to
    eliminate socket buffer copies, (4) Move to multicast UDP feeds if
    the exchange supports it (no flow control on UDP).

Q4: Why do HFT systems disable Nagle's algorithm (TCP_NODELAY)?
A4: Nagle coalesces small writes into larger segments to improve
    efficiency, but this adds latency -- the algorithm waits for an ACK
    before sending a partial segment. In HFT, every microsecond counts.
    A single order message is typically small (100-500 bytes) and must be
    sent immediately. TCP_NODELAY disables Nagle so each write() results
    in an immediate TCP segment.

Q5: How do you calculate the optimal TCP window size for a connection
    between two data centers 500 miles apart?
A5: Measure or estimate RTT (e.g., ~5ms for 500 miles over fiber).
    Calculate BDP = bandwidth * RTT. For a 10 Gbps link:
    BDP = 10e9 / 8 * 0.005 = 6.25 MB. Set the window to at least 6.25 MB.
    This requires window scaling: 6.25 MB / 65535 ~ 100, so shift_count
    of 7 (128x) gives a max of 8 MB, which is sufficient. Configure via
    net.ipv4.tcp_rmem and net.ipv4.tcp_wmem.

Q6: What happens if one side of a TCP connection supports window scaling
    but the other does not?
A6: Window scaling is only used if BOTH sides include the option in their
    SYN segments. If the server's SYN-ACK omits it, the connection
    operates without scaling (max 64KB window). This can happen with
    legacy systems, misconfigured firewalls stripping TCP options, or
    certain load balancers. Always verify with tcpdump that the scale
    option appears in both SYN and SYN-ACK.

Q7: Explain the persist timer and why it exists.
A7: After receiving a zero window, the sender starts a persist timer.
    When it expires, the sender transmits a "window probe" -- a 1-byte
    segment. If the receiver still has no space, it ACKs with rwnd=0.
    If space has opened up, the ACK carries the new window size. Without
    the persist timer, a lost window-update ACK would cause a deadlock:
    the sender waits for a window update, the receiver waits for data.
    The probe breaks this deadlock.
"""

import struct
import time


# =============================================================================
# DEMO 1: Sliding Window Simulator
# =============================================================================

def demo_sliding_window():
    """Simulate the sliding window: send, ACK, and advance the window."""
    print("=" * 70)
    print("DEMO 1: Sliding Window Simulator")
    print("=" * 70)

    total_bytes = 20
    window_size = 6  # rwnd advertised by receiver
    snd_una = 1      # oldest unacknowledged byte
    snd_nxt = 1      # next byte to send
    acked = set()

    def print_window_state(label=""):
        """Visualize the current window state."""
        if label:
            print(f"\n  [{label}]")
        line = "  "
        legend = "  "
        for i in range(1, total_bytes + 1):
            if i < snd_una:
                line += " A "
                legend += f"{i:^3d}"
            elif i < snd_nxt:
                line += " S "
                legend += f"{i:^3d}"
            elif i < snd_una + window_size:
                line += " U "
                legend += f"{i:^3d}"
            else:
                line += " . "
                legend += f"{i:^3d}"
        print(legend)
        print(line)
        print(f"  SND.UNA={snd_una}  SND.NXT={snd_nxt}  "
              f"Window=[{snd_una}, {snd_una + window_size - 1}]  "
              f"Usable={snd_una + window_size - snd_nxt}")

    print("\n  Legend: A=ACKed  S=Sent(unACKed)  U=Usable  .=Outside window\n")

    # Initial state
    print_window_state("Initial state -- nothing sent yet")

    # Send 4 bytes
    snd_nxt = 5
    print_window_state("After sending bytes 1-4")

    # Receive ACK for bytes 1-2 (window slides right by 2)
    snd_una = 3
    print_window_state("After ACK(3) -- bytes 1-2 confirmed, window slides")

    # Send 2 more bytes (fill usable window)
    snd_nxt = 9
    print_window_state("After sending bytes 5-8 (filling usable window)")

    # Receive ACK for bytes 3-6 (window slides right by 4)
    snd_una = 7
    print_window_state("After ACK(7) -- bytes 3-6 confirmed, window slides")

    # Send remaining usable
    snd_nxt = 13
    print_window_state("After sending bytes 9-12 (filling usable window)")

    # HFT note
    print("\n  [HFT] A larger window means more bytes in-flight before")
    print("  stalling. For co-located systems (RTT ~10us), even a small")
    print("  window suffices, but remote feeds need proper sizing.\n")


# =============================================================================
# DEMO 2: Window Scaling Negotiation (SYN Option Parsing)
# =============================================================================

def demo_window_scaling():
    """Build and parse TCP SYN segments with the window scaling option."""
    print("=" * 70)
    print("DEMO 2: Window Scaling Negotiation")
    print("=" * 70)

    # TCP option kinds
    OPT_EOL = 0
    OPT_NOP = 1
    OPT_MSS = 2
    OPT_WSCALE = 3

    def build_tcp_header_with_wscale(src_port, dst_port, seq, ack, flags,
                                      window, scale_shift):
        """Build a TCP header with MSS and Window Scale options."""
        # Options: MSS (4 bytes) + NOP (1) + Window Scale (3 bytes) = 8 bytes
        # Need padding to align to 4-byte boundary: 8 bytes -> already aligned
        # Total options = 8 bytes -> data offset = (20 + 8) / 4 = 7
        mss_option = struct.pack("!BBH", OPT_MSS, 4, 1460)
        nop_pad = struct.pack("B", OPT_NOP)
        wscale_option = struct.pack("BBB", OPT_WSCALE, 3, scale_shift)
        options = mss_option + nop_pad + wscale_option
        # Pad to 4-byte boundary
        while len(options) % 4 != 0:
            options += struct.pack("B", OPT_EOL)

        data_offset = (20 + len(options)) // 4
        offset_flags = (data_offset << 12) | flags

        header = struct.pack("!HHIIHHH",
                             src_port, dst_port,
                             seq, ack,
                             offset_flags, window,
                             0)  # checksum placeholder
        # Urgent pointer
        header += struct.pack("!H", 0)
        return header + options

    def parse_tcp_options(header_bytes):
        """Parse TCP options from a header, extract window scale."""
        data_offset = (struct.unpack("!B", header_bytes[12:13])[0] >> 4) * 4
        options_bytes = header_bytes[20:data_offset]
        i = 0
        results = {}
        while i < len(options_bytes):
            kind = options_bytes[i]
            if kind == OPT_EOL:
                break
            if kind == OPT_NOP:
                i += 1
                continue
            length = options_bytes[i + 1]
            if kind == OPT_MSS:
                mss = struct.unpack("!H", options_bytes[i+2:i+4])[0]
                results["MSS"] = mss
            elif kind == OPT_WSCALE:
                shift = options_bytes[i + 2]
                results["Window Scale Shift"] = shift
                results["Scale Multiplier"] = 1 << shift
            i += length
        return results

    # Simulate SYN handshake
    print("\n  --- Client SYN (requesting window scale = 7) ---")
    syn = build_tcp_header_with_wscale(
        src_port=49152, dst_port=9000,
        seq=1000, ack=0,
        flags=0x002,  # SYN
        window=512,   # base window value
        scale_shift=7
    )
    opts = parse_tcp_options(syn)
    print(f"  Header size: {((syn[12] >> 4) * 4)} bytes (20 base + options)")
    print(f"  Window field: 512")
    for k, v in opts.items():
        print(f"  {k}: {v}")
    actual_window = 512 << opts.get("Window Scale Shift", 0)
    print(f"  Actual window: {512} << {opts['Window Scale Shift']} "
          f"= {actual_window} bytes ({actual_window // 1024} KB)")

    print("\n  --- Server SYN-ACK (responding with window scale = 9) ---")
    syn_ack = build_tcp_header_with_wscale(
        src_port=9000, dst_port=49152,
        seq=5000, ack=1001,
        flags=0x012,  # SYN+ACK
        window=256,
        scale_shift=9
    )
    opts2 = parse_tcp_options(syn_ack)
    print(f"  Window field: 256")
    for k, v in opts2.items():
        print(f"  {k}: {v}")
    actual_window2 = 256 << opts2.get("Window Scale Shift", 0)
    print(f"  Actual window: {256} << {opts2['Window Scale Shift']} "
          f"= {actual_window2} bytes ({actual_window2 // 1024} KB)")

    # Show range of scale factors
    print("\n  --- Window Scale Factor Reference ---")
    print(f"  {'Shift':<8} {'Multiplier':<14} {'Max Window':<18} {'Approx'}")
    print(f"  {'-'*8} {'-'*14} {'-'*18} {'-'*12}")
    for shift in [0, 2, 4, 6, 7, 8, 10, 12, 14]:
        multiplier = 1 << shift
        max_win = 65535 * multiplier
        if max_win >= 1024 * 1024 * 1024:
            approx = f"{max_win / (1024**3):.1f} GB"
        elif max_win >= 1024 * 1024:
            approx = f"{max_win / (1024**2):.1f} MB"
        elif max_win >= 1024:
            approx = f"{max_win / 1024:.1f} KB"
        else:
            approx = f"{max_win} B"
        print(f"  {shift:<8} {multiplier:<14} {max_win:<18,} {approx}")

    # HFT note
    print("\n  [HFT] Verify window scaling is active with:")
    print("  tcpdump -i eth0 'tcp[tcpflags] & (tcp-syn) != 0' -v")
    print("  Look for 'wscale N' in the SYN/SYN-ACK options.\n")


# =============================================================================
# DEMO 3: Bandwidth-Delay Product Calculator
# =============================================================================

def demo_bdp_calculator():
    """Calculate BDP and determine optimal window size for various links."""
    print("=" * 70)
    print("DEMO 3: Bandwidth-Delay Product & Optimal Window Size")
    print("=" * 70)

    scenarios = [
        ("Co-located (same rack)",    10_000_000_000,   0.000005),   # 5 us
        ("Same data center",          10_000_000_000,   0.000100),   # 100 us
        ("Same city (10 miles)",      10_000_000_000,   0.000500),   # 500 us
        ("Chicago-NY (HFT route)",    10_000_000_000,   0.013000),   # 13 ms
        ("Cross-country (US)",        10_000_000_000,   0.040000),   # 40 ms
        ("Transatlantic",              1_000_000_000,   0.080000),   # 80 ms
    ]

    print(f"\n  {'Scenario':<28} {'BW':<8} {'RTT':<10} "
          f"{'BDP':<12} {'Min Shift':<10} {'Note'}")
    print(f"  {'-'*28} {'-'*8} {'-'*10} {'-'*12} {'-'*10} {'-'*20}")

    for name, bw_bps, rtt_s in scenarios:
        bdp_bytes = int((bw_bps / 8) * rtt_s)

        # Determine minimum window scale shift
        if bdp_bytes <= 65535:
            min_shift = 0
            note = "No scaling needed"
        else:
            min_shift = 0
            while (65535 << min_shift) < bdp_bytes and min_shift <= 14:
                min_shift += 1
            note = f"Window >= {bdp_bytes:,} B"

        bw_str = f"{bw_bps // 1_000_000_000}G"
        if rtt_s >= 0.001:
            rtt_str = f"{rtt_s * 1000:.1f} ms"
        else:
            rtt_str = f"{rtt_s * 1_000_000:.0f} us"

        if bdp_bytes >= 1024 * 1024:
            bdp_str = f"{bdp_bytes / (1024*1024):.2f} MB"
        elif bdp_bytes >= 1024:
            bdp_str = f"{bdp_bytes / 1024:.1f} KB"
        else:
            bdp_str = f"{bdp_bytes} B"

        print(f"  {name:<28} {bw_str:<8} {rtt_str:<10} "
              f"{bdp_str:<12} {min_shift:<10} {note}")

    # Utilization calculation
    print("\n  --- Link Utilization vs. Window Size (10G, 100us RTT) ---")
    bdp = int((10_000_000_000 / 8) * 0.0001)  # 125,000 bytes
    print(f"  BDP = 10 Gbps * 100 us = {bdp:,} bytes\n")
    for win_kb in [16, 32, 64, 128, 256, 512]:
        win_bytes = win_kb * 1024
        utilization = min(win_bytes / bdp, 1.0) * 100
        bar_len = int(utilization / 2.5)
        bar = "#" * bar_len + "." * (40 - bar_len)
        needs_scale = "Yes" if win_bytes > 65535 else "No"
        print(f"  {win_kb:>4} KB  [{bar}] {utilization:5.1f}%  "
              f"Scale: {needs_scale}")

    print(f"\n  [HFT] For co-located systems (RTT < 10us), BDP is tiny.")
    print(f"  The default 64KB window is more than sufficient.")
    print(f"  But for remote exchange feeds, always calculate BDP first.\n")


# =============================================================================
# DEMO 4: Zero Window and Window Probe Simulation
# =============================================================================

def demo_zero_window():
    """Simulate zero window condition and persist timer probing."""
    print("=" * 70)
    print("DEMO 4: Zero Window and Window Probe Simulation")
    print("=" * 70)

    recv_buf_size = 8192
    recv_buf_used = 0
    sender_seq = 1000
    sender_blocked = False

    events = [
        ("SEND", 3000, "Sender transmits 3000 bytes"),
        ("SEND", 3000, "Sender transmits 3000 bytes"),
        ("SEND", 2192, "Sender transmits remaining space"),
        ("SEND", 1000, "Sender tries to send, buffer full"),
        ("PROBE", 1, "Persist timer fires, window probe (1 byte)"),
        ("DRAIN", 4096, "Application reads 4096 bytes from buffer"),
        ("PROBE", 1, "Persist timer fires, window probe (1 byte)"),
        ("SEND", 3000, "Sender resumes with data"),
    ]

    def build_ack_with_window(ack_num, window):
        """Build a minimal ACK segment showing the window field."""
        flags = 0x010  # ACK
        data_offset = 5  # 20 bytes, no options
        offset_flags = (data_offset << 12) | flags
        header = struct.pack("!HHIIHHH",
                             9000, 49152,       # ports
                             0, ack_num,        # seq, ack
                             offset_flags, window,
                             0)                 # checksum
        header += struct.pack("!H", 0)          # urgent pointer
        return header

    print(f"\n  Receiver buffer: {recv_buf_size} bytes")
    print(f"  {'Event':<12} {'Detail':<42} {'BufUsed':<10} "
          f"{'rwnd':<8} {'Status'}")
    print(f"  {'-'*12} {'-'*42} {'-'*10} {'-'*8} {'-'*15}")

    for event_type, amount, desc in events:
        if event_type == "SEND":
            avail = recv_buf_size - recv_buf_used
            if avail == 0:
                # Zero window -- sender is blocked
                rwnd = 0
                status = "BLOCKED"
                sender_blocked = True
            else:
                actual = min(amount, avail)
                recv_buf_used += actual
                sender_seq += actual
                rwnd = recv_buf_size - recv_buf_used
                sender_blocked = (rwnd == 0)
                status = "ZERO-WIN!" if rwnd == 0 else "OK"

                ack_pkt = build_ack_with_window(sender_seq, rwnd)
                parsed_win = struct.unpack("!H", ack_pkt[14:16])[0]
                assert parsed_win == rwnd

        elif event_type == "PROBE":
            rwnd = recv_buf_size - recv_buf_used
            if rwnd == 0:
                status = "Still full"
            else:
                status = f"Window open!"
                sender_blocked = False
                recv_buf_used += amount  # probe byte accepted
                rwnd = recv_buf_size - recv_buf_used

        elif event_type == "DRAIN":
            recv_buf_used = max(0, recv_buf_used - amount)
            rwnd = recv_buf_size - recv_buf_used
            status = "App consumed"

        print(f"  {event_type:<12} {desc:<42} {recv_buf_used:<10} "
              f"{rwnd:<8} {status}")

    print(f"\n  [HFT] Zero window = you are losing market data.")
    print(f"  Monitor with: netstat -s | grep 'zero-window'")
    print(f"  Or: ss -ti | grep 'rcv_space'\n")


# =============================================================================
# DEMO 5: Silly Window Syndrome Demonstration
# =============================================================================

def demo_silly_window():
    """Demonstrate silly window syndrome and its prevention."""
    print("=" * 70)
    print("DEMO 5: Silly Window Syndrome (SWS) Demonstration")
    print("=" * 70)

    mss = 1460
    buf_size = 8192

    # --- SWS scenario: receiver opens tiny windows ---
    print("\n  --- Scenario A: SWS (no prevention) ---")
    print(f"  MSS={mss}, Buffer={buf_size}")
    print(f"\n  {'Step':<6} {'Receiver Opens':<18} {'Sender Sends':<16} "
          f"{'Overhead':<12} {'Efficiency'}")
    print(f"  {'-'*6} {'-'*18} {'-'*16} {'-'*12} {'-'*12}")

    total_payload = 0
    total_overhead = 0
    tcp_ip_overhead = 40  # 20 IP + 20 TCP

    sws_windows = [1, 3, 2, 5, 1, 4, 2, 1, 3, 2]
    for step, tiny_win in enumerate(sws_windows, 1):
        send_size = tiny_win  # sender sends whatever is advertised
        overhead = tcp_ip_overhead
        efficiency = send_size / (send_size + overhead) * 100
        total_payload += send_size
        total_overhead += overhead
        print(f"  {step:<6} {tiny_win:>5} bytes       "
              f"{send_size:>5} bytes     "
              f"{overhead:>4} bytes   {efficiency:5.1f}%")

    overall_eff = total_payload / (total_payload + total_overhead) * 100
    print(f"\n  Total: {total_payload} bytes payload, "
          f"{total_overhead} bytes overhead = {overall_eff:.1f}% efficiency")
    print(f"  (Terrible! Mostly headers, almost no data.)")

    # --- Clark's solution ---
    print(f"\n  --- Scenario B: Clark's Solution (receiver-side fix) ---")
    print(f"  Rule: Do not advertise window < min(MSS, buffer/2)")
    threshold = min(mss, buf_size // 2)
    print(f"  Threshold = min({mss}, {buf_size}//2) = {threshold} bytes\n")

    print(f"  {'Step':<6} {'Buffer Free':<14} {'Advertise?':<14} "
          f"{'Window':<10} {'Rationale'}")
    print(f"  {'-'*6} {'-'*14} {'-'*14} {'-'*10} {'-'*30}")

    clark_steps = [
        (100, "No",  0,    "100 < 1460 threshold"),
        (500, "No",  0,    "500 < 1460 threshold"),
        (1200, "No", 0,    "1200 < 1460 threshold"),
        (1500, "Yes", 1500, "1500 >= 1460 threshold"),
        (4096, "Yes", 4096, "4096 >= 1460 threshold"),
    ]
    for step, (free, advertise, window, reason) in enumerate(clark_steps, 1):
        print(f"  {step:<6} {free:>5} bytes    {advertise:<14} "
              f"{window:>5} bytes {reason}")

    # --- Nagle's algorithm ---
    print(f"\n  --- Scenario C: Nagle's Algorithm (sender-side fix) ---")
    print(f"  Rule: If unACKed data exists, buffer small writes until MSS")
    print(f"        or all prior data is ACKed.\n")

    print(f"  {'Time':<8} {'App Write':<12} {'UnACKed':<10} "
          f"{'Action':<30} {'Wire'}")
    print(f"  {'-'*8} {'-'*12} {'-'*10} {'-'*30} {'-'*10}")

    nagle_steps = [
        ("t=0", "100 B", "No",  "Send immediately (nothing pending)", "100 B"),
        ("t=1", "50 B",  "Yes", "Buffer (100B unACKed)",              "--"),
        ("t=2", "200 B", "Yes", "Buffer (still unACKed)",             "--"),
        ("t=3", "--",    "No",  "ACK arrives -> flush buffered 250B", "250 B"),
        ("t=4", "1460 B","Yes", "Send (full MSS, Nagle allows)",     "1460 B"),
    ]
    for t, write, unacked, action, wire in nagle_steps:
        print(f"  {t:<8} {write:<12} {unacked:<10} {action:<30} {wire}")

    print(f"\n  [HFT] Nagle's algorithm is the ENEMY of low-latency trading.")
    print(f"  Always set TCP_NODELAY on trading sockets:")
    print(f"    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)")
    print(f"  Clark's solution (receiver-side) is fine to keep enabled.\n")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 26: TCP FLOW CONTROL")
    print("  Sliding Window, rwnd, Window Scaling, Zero Window")
    print("=" * 70 + "\n")

    demo_sliding_window()
    demo_window_scaling()
    demo_bdp_calculator()
    demo_zero_window()
    demo_silly_window()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. Flow control is receiver-driven: the rwnd field in every ACK tells
       the sender how much buffer space remains. Effective send window =
       min(cwnd, rwnd).

    2. The sliding window advances as ACKs arrive. Bytes behind SND.UNA
       are confirmed; bytes between SND.UNA and SND.NXT are in-flight;
       bytes up to SND.UNA+SND.WND are sendable.

    3. Window scaling (RFC 7323) breaks the 64KB barrier. Negotiated
       during the SYN handshake, it allows windows up to ~1GB. Verify
       it is enabled on all production systems.

    4. Zero window means the receiver is overwhelmed. In HFT, this means
       you are falling behind on market data -- an emergency condition.
       Monitor zero-window events in production.

    5. BDP = Bandwidth * RTT determines the minimum window for full link
       utilization. Calculate BDP for every link and size windows
       accordingly.

    6. Silly window syndrome wastes bandwidth on tiny segments. Clark's
       solution (receiver) and Nagle (sender) prevent it. HFT systems
       disable Nagle (TCP_NODELAY) to avoid coalescing latency, but
       Clark's solution on the receiver side should stay active.

    7. The persist timer prevents deadlock after a zero window by sending
       periodic window probes until the receiver reopens its window.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 7323 — TCP Extensions for High Performance — the Window Scale
#   option that lifts rwnd past the 64 KB header limit —
#   https://www.rfc-editor.org/rfc/rfc7323
# - RFC 813 — Window and Acknowledgement Strategy in TCP — the origin of
#   silly-window-syndrome avoidance on sender and receiver —
#   https://www.rfc-editor.org/rfc/rfc813
# - High Performance Browser Networking — "Flow Control" — rwnd, the
#   sliding window, and bandwidth-delay-product sizing —
#   https://hpbn.co/building-blocks-of-tcp/#flow-control
# - Cloudflare — "When the window is not fully open" — how Linux
#   advertises rwnd (tcp_adv_win_scale, rcv_ssthresh) in practice —
#   https://blog.cloudflare.com/when-the-window-is-not-fully-open-your-tcp-stack-is-doing-more-than-you-think/
# =============================================================================
