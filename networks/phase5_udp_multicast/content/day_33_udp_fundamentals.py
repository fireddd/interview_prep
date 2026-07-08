"""
Day 33: UDP Fundamentals
=========================

Topics Covered:
    1. UDP Header Format (8 Bytes -- The Simplest Transport Header)
    2. No Connection, No Retransmission, No Ordering
    3. UDP Checksum (Optional in IPv4, Mandatory in IPv6)
    4. UDP Use Cases and When to Choose UDP
    5. UDP vs TCP -- A Quantitative Comparison
    6. HFT Angle -- Why Market Data Runs on UDP

=============================================================================
SECTION 1: UDP HEADER FORMAT
=============================================================================

UDP (User Datagram Protocol, RFC 768) has the simplest transport header:

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |          Source Port          |       Destination Port        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |            Length             |           Checksum            |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                         Data (payload)                       |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    Total header: 8 bytes (vs TCP's 20-60 bytes)

    Fields:
    - Source Port (16 bits):      Sender's port (optional, can be 0)
    - Destination Port (16 bits): Receiver's port
    - Length (16 bits):           Header + payload in bytes (min 8)
    - Checksum (16 bits):         Error detection (optional IPv4, mandatory IPv6)

    Max UDP payload = 65535 - 8 (UDP hdr) - 20 (IP hdr) = 65507 bytes
    But practical limit is MTU-based: 1500 - 20 - 8 = 1472 bytes

INTERVIEW: Q: "How big is a UDP header and what are its fields?"
           A: "8 bytes. Four 16-bit fields: source port, destination port,
              length, and checksum. That's it. No sequence numbers, no
              flags, no window size. This minimal overhead is exactly why
              market data feeds use UDP -- every byte counts when you're
              processing millions of messages per second."

=============================================================================
SECTION 2: NO CONNECTION STATE
=============================================================================

UDP is connectionless -- there is no handshake, no state machine, no
teardown:

    TCP Connection:
    ┌────────┐  SYN        ┌────────┐
    │ Client │────────────>│ Server │    3 packets before data
    │        │<────────────│        │    11 states to manage
    │        │  SYN-ACK    │        │    Timers, retransmissions
    │        │────────────>│        │    Connection tracking memory
    │        │  ACK + Data │        │
    └────────┘             └────────┘

    UDP "Connection":
    ┌────────┐  Data       ┌────────┐
    │ Client │────────────>│ Server │    0 packets before data
    │        │             │        │    0 states to manage
    └────────┘             └────────┘    Fire and forget

    What UDP does NOT provide:
    - No connection establishment (no handshake)
    - No delivery guarantee (packets can be lost)
    - No ordering (packets can arrive out of order)
    - No flow control (sender can overwhelm receiver)
    - No congestion control (sender can overwhelm network)
    - No duplicate detection (same packet can arrive twice)

INTERVIEW: Q: "If UDP provides no reliability, why use it?"
           A: "Because reliability has a cost. TCP's guarantees require
              round trips (handshake, ACKs), buffering (reordering),
              and delays (retransmission timeouts). For market data,
              a retransmitted price that arrives 10ms late is worthless --
              the market has moved. UDP lets the application decide its
              own reliability strategy: sequence numbers for gap detection,
              NACK-based recovery for critical gaps, and stale-data
              discard for everything else."

=============================================================================
SECTION 3: UDP CHECKSUM
=============================================================================

The checksum covers a pseudo-header + UDP header + payload:

    Pseudo-header (for IPv4):
    ┌──────────────────────────────────────────┐
    │  Source IP Address (32 bits)              │
    │  Destination IP Address (32 bits)        │
    │  Zero (8) | Protocol=17 (8) | UDP Len   │
    └──────────────────────────────────────────┘

    The pseudo-header ensures the packet was not misdelivered to the
    wrong host (IP addresses) or wrong protocol (protocol field).

    IPv4: Checksum is OPTIONAL (0 = not computed)
    IPv6: Checksum is MANDATORY (no IP-level checksum in IPv6)

INTERVIEW: Q: "Why does the UDP checksum include IP addresses if those
              are Layer 3 fields?"
           A: "To detect misdelivery. Without the pseudo-header, a packet
              corrupted in a way that changes the destination IP but not
              the UDP checksum would be accepted by the wrong host. The
              pseudo-header binds the transport checksum to the network
              layer addresses, creating an end-to-end integrity check.
              This violates strict layering but is essential for safety."

=============================================================================
SECTION 4: HFT ANGLE -- WHY MARKET DATA RUNS ON UDP
=============================================================================

Every major exchange publishes market data via UDP multicast:

    ┌──────────┐     UDP Multicast      ┌──────────────┐
    │ Exchange │─────────────────────── │ Subscriber 1 │
    │ (CME,    │─────────┐              ├──────────────┤
    │  NYSE,   │         ├─────────────>│ Subscriber 2 │
    │  NASDAQ) │         │              ├──────────────┤
    │          │         └─────────────>│ Subscriber N │
    └──────────┘                        └──────────────┘

    Why UDP, not TCP?
    1. ONE-TO-MANY:  Exchange sends once, all subscribers receive
                     (TCP would need N separate connections)
    2. NO HoL:       Lost packet doesn't block subsequent packets
    3. MINIMAL HDR:  8 bytes vs 20-60 bytes per message
    4. NO STATE:     Exchange doesn't track N subscriber connections
    5. APP CONTROL:  Application handles its own gap recovery
    6. LATENCY:      No ACK round trips, no retransmit delays
"""

import struct
import socket
import time
import os


# =============================================================================
# DEMO 1: Parse and Construct a UDP Header
# =============================================================================

def demo_1_udp_header():
    """Parse and construct a UDP header (8 bytes)."""
    print("=" * 60)
    print("DEMO 1: UDP Header Construction and Parsing")
    print("=" * 60)

    # Construct a UDP header
    src_port = 12345
    dst_port = 4001      # typical market data port
    payload = b"AAPL|150.25|100"  # simulated market data
    length = 8 + len(payload)  # UDP header + payload
    checksum = 0  # will compute later

    # Pack: !HHHH = network byte order, 4 unsigned shorts
    udp_header = struct.pack("!HHHH", src_port, dst_port, length, checksum)

    print(f"\n  Constructed UDP Header:")
    print(f"  Source Port:      {src_port}")
    print(f"  Destination Port: {dst_port}")
    print(f"  Length:           {length} bytes (8 hdr + {len(payload)} payload)")
    print(f"  Checksum:         0x{checksum:04X} (not computed)")
    print(f"  Header bytes:     {udp_header.hex()}")
    print(f"  Header size:      {len(udp_header)} bytes")

    # Parse it back
    parsed = struct.unpack("!HHHH", udp_header)
    print(f"\n  Parsed back:")
    print(f"  {parsed}")

    # Compare with TCP header minimum
    print(f"\n  UDP header:  {len(udp_header):>2} bytes (4 fields)")
    print(f"  TCP header:  20 bytes minimum (10+ fields)")
    print(f"  Savings:     {20 - len(udp_header)} bytes per packet")
    print(f"  At 10M msgs/sec: {(20 - len(udp_header)) * 10_000_000 / 1_000_000:.0f} MB/sec saved")


# =============================================================================
# DEMO 2: UDP Checksum Calculation
# =============================================================================

def demo_2_udp_checksum():
    """Calculate UDP checksum including pseudo-header."""
    print("\n" + "=" * 60)
    print("DEMO 2: UDP Checksum Calculation")
    print("=" * 60)

    src_ip = "10.0.1.100"
    dst_ip = "239.1.1.1"      # multicast group
    src_port = 12345
    dst_port = 4001
    payload = b"AAPL|150.25|100"

    udp_length = 8 + len(payload)

    # Build pseudo-header
    pseudo_header = struct.pack("!4s4sBBH",
        socket.inet_aton(src_ip),
        socket.inet_aton(dst_ip),
        0,              # zero
        17,             # protocol = UDP
        udp_length)

    # Build UDP header with checksum = 0
    udp_header = struct.pack("!HHHH", src_port, dst_port, udp_length, 0)

    # Combine for checksum calculation
    data = pseudo_header + udp_header + payload
    # Pad to even length if necessary
    if len(data) % 2:
        data += b'\x00'

    # One's complement sum
    checksum = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        checksum += word
        checksum = (checksum & 0xFFFF) + (checksum >> 16)

    checksum = ~checksum & 0xFFFF
    if checksum == 0:
        checksum = 0xFFFF  # UDP uses 0xFFFF instead of 0x0000

    print(f"\n  Pseudo-header:")
    print(f"    Source IP:    {src_ip}")
    print(f"    Dest IP:      {dst_ip}")
    print(f"    Protocol:     17 (UDP)")
    print(f"    UDP Length:   {udp_length}")
    print(f"\n  Computed checksum: 0x{checksum:04X}")
    print(f"\n  Note: In IPv4, setting checksum to 0x0000 means")
    print(f"  'not computed'. If computation yields 0, use 0xFFFF.")


# =============================================================================
# DEMO 3: UDP Send/Receive Simulation
# =============================================================================

def demo_3_udp_fire_and_forget():
    """Demonstrate UDP's fire-and-forget nature."""
    print("\n" + "=" * 60)
    print("DEMO 3: UDP Fire-and-Forget Behavior")
    print("=" * 60)

    print("\n  UDP behavior when no receiver is listening:")
    print()

    # Simulate sending UDP to a non-existent receiver
    # On a real system, sending to a closed UDP port generates ICMP
    # Port Unreachable, but the sender's send() still succeeds.

    scenarios = [
        ("Send to listening receiver",    True,  True,  "Delivered"),
        ("Send to non-listening port",    True,  False, "Silently dropped (ICMP unreachable)"),
        ("Send to unreachable host",      False, False, "Silently dropped (no error to sender)"),
        ("Send larger than MTU",          True,  True,  "Fragmented by IP layer"),
        ("Receiver buffer full",          True,  True,  "Dropped by kernel (no backpressure)"),
    ]

    print(f"  {'Scenario':<35} {'Net OK':<8} {'Recv':<8} {'Result'}")
    print(f"  {'─' * 35} {'─' * 8} {'─' * 8} {'─' * 35}")
    for scenario, net_ok, recv_up, result in scenarios:
        print(f"  {scenario:<35} {'Yes':<8} {'Yes' if recv_up else 'No':<8} {result}")

    print(f"\n  KEY INSIGHT: UDP send() almost NEVER fails.")
    print(f"  The sender has no idea if the packet was received.")
    print(f"  This is by design -- the application must handle reliability.")

    # Demonstrate socket creation
    print(f"\n  UDP socket creation (no connect needed):")
    print(f"    sock = socket.socket(AF_INET, SOCK_DGRAM)")
    print(f"    sock.sendto(data, (host, port))  # No connection!")
    print(f"    data, addr = sock.recvfrom(65535) # Blocks until data")


# =============================================================================
# DEMO 4: UDP vs TCP Overhead Comparison
# =============================================================================

def demo_4_overhead_comparison():
    """Compare UDP and TCP overhead quantitatively."""
    print("\n" + "=" * 60)
    print("DEMO 4: UDP vs TCP Overhead Comparison")
    print("=" * 60)

    # Header comparison
    print("\n  ┌─────────────────────────────────────────────────────┐")
    print("  │           HEADER SIZE COMPARISON                    │")
    print("  ├──────────────────────┬──────────┬───────────────────┤")
    print("  │ Feature              │ UDP      │ TCP               │")
    print("  ├──────────────────────┼──────────┼───────────────────┤")
    print("  │ Minimum header       │ 8 bytes  │ 20 bytes          │")
    print("  │ With options         │ 8 bytes  │ 20-60 bytes       │")
    print("  │ Typical (timestamp)  │ 8 bytes  │ 32 bytes          │")
    print("  │ Fields               │ 4        │ 10+               │")
    print("  │ Connection state     │ None     │ ~280 bytes/conn   │")
    print("  │ Sequence numbers     │ No       │ Yes (32-bit)      │")
    print("  │ Window/flow control  │ No       │ Yes               │")
    print("  │ Congestion control   │ No       │ Yes               │")
    print("  └──────────────────────┴──────────┴───────────────────┘")

    # Throughput impact at scale
    msg_sizes = [50, 100, 200, 500]
    msgs_per_sec = 10_000_000  # 10M msg/s typical exchange rate

    print(f"\n  Overhead at {msgs_per_sec/1e6:.0f}M messages/second:")
    print(f"  {'Payload':<10} {'UDP total':<12} {'TCP total':<12} {'TCP overhead':<15} {'BW waste'}")
    print(f"  {'─' * 10} {'─' * 12} {'─' * 12} {'─' * 15} {'─' * 12}")

    for msg_size in msg_sizes:
        udp_total = msg_size + 8 + 20   # payload + UDP + IP
        tcp_total = msg_size + 32 + 20  # payload + TCP(w/ts) + IP
        overhead_pct = (tcp_total - udp_total) / udp_total * 100
        bw_waste_gbps = (tcp_total - udp_total) * msgs_per_sec * 8 / 1e9

        print(f"  {msg_size:<10} {udp_total:<12} {tcp_total:<12}"
              f" {overhead_pct:<15.1f}% {bw_waste_gbps:.2f} Gbps")

    # Connection setup cost
    print(f"\n  Connection Setup Cost:")
    print(f"  {'Protocol':<10} {'Packets':<10} {'RTTs':<8} {'Time (1ms RTT)'}")
    print(f"  {'─' * 10} {'─' * 10} {'─' * 8} {'─' * 15}")
    print(f"  {'UDP':<10} {'0':<10} {'0':<8} {'0 ms'}")
    print(f"  {'TCP':<10} {'3':<10} {'1.5':<8} {'1.5 ms'}")
    print(f"  {'TCP+TLS':<10} {'5-7':<10} {'2-3':<8} {'2-3 ms'}")

    # Per-connection memory
    print(f"\n  Per-Connection Kernel Memory:")
    print(f"    UDP: ~0 bytes (stateless)")
    print(f"    TCP: ~1-3 KB (socket buffer, state, timers)")
    print(f"    For 10K connections: UDP = 0, TCP = 10-30 MB")


# =============================================================================
# DEMO 5: UDP Maximum Payload Analysis
# =============================================================================

def demo_5_payload_limits():
    """Analyze UDP payload size constraints."""
    print("\n" + "=" * 60)
    print("DEMO 5: UDP Payload Limits and Fragmentation")
    print("=" * 60)

    ip_header = 20
    udp_header = 8

    scenarios = [
        ("Theoretical max",     65535,  ip_header, udp_header),
        ("Standard Ethernet",   1500,   ip_header, udp_header),
        ("Jumbo frame (9000)",  9000,   ip_header, udp_header),
        ("With IP options",     1500,   60,        udp_header),
        ("With VLAN tag",       1496,   ip_header, udp_header),
    ]

    print(f"\n  {'Scenario':<25} {'MTU':<8} {'IP hdr':<8} {'UDP hdr':<9} {'Max payload'}")
    print(f"  {'─' * 25} {'─' * 8} {'─' * 8} {'─' * 9} {'─' * 12}")
    for name, mtu, ip_hdr, udp_hdr in scenarios:
        max_payload = mtu - ip_hdr - udp_hdr
        if name == "Theoretical max":
            max_payload = mtu - udp_hdr  # length field max
        print(f"  {name:<25} {mtu:<8} {ip_hdr:<8} {udp_hdr:<9} {max_payload}")

    print(f"\n  Market Data Message Sizes (typical):")
    print(f"    ITCH Add Order:     ~40 bytes")
    print(f"    ITCH Trade:         ~44 bytes")
    print(f"    FIX NewOrderSingle: ~200 bytes")
    print(f"    OPRA option quote:  ~60 bytes")
    print(f"    CME MDP3 message:   ~100-500 bytes")
    print(f"\n  All fit comfortably in a single UDP datagram.")
    print(f"  HFT RULE: Never fragment. Set DF bit. Size messages")
    print(f"  to fit within the path MTU (typically 1472 bytes).")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 33: UDP FUNDAMENTALS")
    print("  Targeting: HRT, Jane Street, Jump Trading Interviews")
    print("=" * 60 + "\n")

    demo_1_udp_header()
    demo_2_udp_checksum()
    demo_3_udp_fire_and_forget()
    demo_4_overhead_comparison()
    demo_5_payload_limits()

    print("\n" + "=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. UDP header is 8 bytes: src_port, dst_port, length, checksum.
       That's it. No sequence numbers, no flags, no state.

    2. UDP is CONNECTIONLESS: no handshake, no teardown, no state
       machine. send() succeeds even if nobody is listening.

    3. UDP provides NO reliability: no retransmission, no ordering,
       no flow control. The application must handle all of this.

    4. UDP CHECKSUM includes a pseudo-header with IP addresses,
       providing end-to-end integrity. Optional in IPv4, mandatory
       in IPv6.

    5. MARKET DATA uses UDP because: one-to-many delivery (multicast),
       no head-of-line blocking, minimal per-packet overhead, and
       the application can implement smarter recovery than TCP's
       blind retransmission.

    6. At 10M messages/second, the 24-byte difference between TCP
       and UDP headers wastes 1.92 Gbps of bandwidth. In HFT,
       every byte and every microsecond counts.

    Tomorrow: Day 34 -- Multicast Concepts (how UDP becomes
    one-to-many with Class D addresses and multicast groups)
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 768 — User Datagram Protocol: the 8-byte header, ports,
#   length, and the optional checksum, all in ~3 pages —
#   https://www.rfc-editor.org/rfc/rfc768
# - RFC 8085 — UDP Usage Guidelines (BCP 145): when to pick UDP,
#   and what an app must handle itself (rate/congestion, MTU) —
#   https://www.rfc-editor.org/rfc/rfc8085
# - RFC 1071 — Computing the Internet Checksum: the one's-complement
#   algorithm behind the UDP/TCP/IP checksum field —
#   https://www.rfc-editor.org/rfc/rfc1071
# =============================================================================
