"""
Day 2: PDUs, Frames, Packets, and Segments
============================================

Topics Covered:
    1. Protocol Data Units (PDUs) -- Frames, Packets, Segments, Datagrams
    2. Header structure and byte-level layout
    3. Maximum Transmission Unit (MTU) and its implications
    4. IP Fragmentation and reassembly
    5. Header overhead analysis across layers

=============================================================================
SECTION 1: PROTOCOL DATA UNITS (PDUs)
=============================================================================

A PDU is the unit of data specified by a protocol at a given layer.
Each layer encapsulates the PDU from above into its own PDU by prepending
a header (and sometimes appending a trailer).

    Layer           PDU Name        Contains
    -------         ----------      --------
    Application     Message/Data    Application payload
    Transport       Segment (TCP)   TCP header + App data
                    Datagram (UDP)  UDP header + App data
    Network         Packet          IP header + Transport PDU
    Data Link       Frame           Eth header + Packet + FCS


=============================================================================
SECTION 2: ETHERNET FRAME STRUCTURE
=============================================================================

    Byte Offsets (from start of frame):
    +----------+----------+------+-------------------+-----+
    | Dst MAC  | Src MAC  | Type |      Payload      | FCS |
    | 0-5      | 6-11     |12-13 |    14 to N-4      |N-4  |
    | (6B)     | (6B)     | (2B) |  (46-1500 bytes)  |(4B) |
    +----------+----------+------+-------------------+-----+
    |<-------- Header: 14 bytes ------>|              |<4B>|

    Total frame size: 64 to 1518 bytes (standard Ethernet)
    Minimum payload: 46 bytes (padded if necessary)
    Maximum payload: 1500 bytes (standard MTU)

    On the wire, each frame is also preceded by:
    - Preamble: 7 bytes (10101010 pattern for clock sync)
    - SFD:      1 byte  (10101011 -- marks start of frame)
    And followed by:
    - IFG:     12 bytes (inter-frame gap, minimum idle time)

    With 802.1Q VLAN tag (inserted between Src MAC and EtherType):
    +----------+----------+------+------+------+-----------+-----+
    | Dst MAC  | Src MAC  | TPID | TCI  | Type |  Payload  | FCS |
    | (6B)     | (6B)     | (2B) | (2B) | (2B) | (42-1500) |(4B) |
    +----------+----------+------+------+------+-----------+-----+
    TPID = 0x8100 (Tag Protocol Identifier)
    TCI  = PCP (3 bits) + DEI (1 bit) + VLAN ID (12 bits)


=============================================================================
SECTION 3: IPv4 PACKET STRUCTURE
=============================================================================

    Byte offsets within the IP header (20 bytes minimum):

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |Version|  IHL  |Type of Service|          Total Length         | 0-3
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |         Identification        |Flags|      Fragment Offset   | 4-7
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |  Time to Live |    Protocol   |         Header Checksum      | 8-11
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                       Source Address                         | 12-15
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Destination Address                       | 16-19
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Options (if IHL > 5)                      | 20+
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    Key fields for HFT:
    - Total Length: up to 65535 bytes (but limited by MTU in practice)
    - TTL: decremented by each router; prevents infinite loops
    - Protocol: 6=TCP, 17=UDP (identifies transport layer)
    - Flags: DF (Don't Fragment) -- critical for MTU path discovery
    - Fragment Offset: used in IP fragmentation (8-byte units)


=============================================================================
SECTION 4: TCP SEGMENT STRUCTURE
=============================================================================

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |          Source Port          |       Destination Port        | 0-3
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                        Sequence Number                       | 4-7
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Acknowledgment Number                     | 8-11
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |  Data |           |U|A|P|R|S|F|                              |
    | Offset| Reserved  |R|C|S|S|Y|I|            Window            | 12-15
    |       |           |G|K|H|T|N|N|                              |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |           Checksum            |         Urgent Pointer       | 16-19
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Options (if Data Offset > 5)              | 20+
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+


=============================================================================
SECTION 5: MTU AND FRAGMENTATION
=============================================================================

MTU (Maximum Transmission Unit): The largest PDU that a network layer can
carry in a single frame. Standard Ethernet MTU = 1500 bytes (this is the
maximum IP packet size, not the frame size).

    Path MTU: The smallest MTU across all links in a path. If a packet
    exceeds the path MTU, it must be fragmented or dropped.

    Fragmentation Process:
    +------------------------------------------+
    |  Original IP Packet (3000 bytes payload) |
    +------------------------------------------+
                        |
            +-----------+-----------+
            |                       |
    +-------------------+  +-------------------+
    | Fragment 1        |  | Fragment 2        |
    | IP hdr (20B)      |  | IP hdr (20B)      |
    | Payload: 1480B    |  | Payload: 1520B    |
    | MF=1, Offset=0    |  | MF=0, Offset=185  |
    | Total: 1500B      |  | Total: 1540B      |
    +-------------------+  +-------------------+

    Fragment Offset is in units of 8 bytes: 1480 / 8 = 185

    Why fragmentation is BAD for HFT:
    - Adds latency: receiver must wait for all fragments
    - Increases packet loss probability: losing 1 fragment = losing all
    - CPU overhead for reassembly
    - HFT systems set DF (Don't Fragment) flag and size messages to fit MTU


=============================================================================
SECTION 6: HFT INTERVIEW Q&A
=============================================================================

Q1: What is the maximum TCP payload (MSS) on standard Ethernet?
A1: MSS = MTU - IP header - TCP header = 1500 - 20 - 20 = 1460 bytes.
    With TCP options (timestamps), effective MSS drops to ~1448 bytes.
    HFT trading messages (ITCH, OUCH, FIX) are typically much smaller
    than the MSS, so fragmentation at the application level is rare.
    The concern is more about coalescing small writes via Nagle's
    algorithm (which should be disabled with TCP_NODELAY).

Q2: Why do HFT firms avoid IP fragmentation?
A2: Fragmentation adds latency (reassembly wait), increases loss risk
    (one lost fragment kills the entire datagram), consumes CPU cycles,
    and can cause out-of-order delivery issues. HFT firms set the DF
    flag, use Path MTU Discovery, and size their messages to fit within
    a single packet. With kernel bypass, they often construct packets
    directly and know the exact frame size.

Q3: What is the minimum Ethernet frame size and why?
A3: 64 bytes (including FCS). This ensures that collisions are detected
    before the entire frame has been transmitted in half-duplex Ethernet
    (collision domain = 2 * propagation delay * bandwidth). The 46-byte
    minimum payload is padded with zeros if the actual payload is smaller.
    Modern full-duplex Ethernet does not have collisions, but the minimum
    frame size is preserved for compatibility.

Q4: What is the difference between a frame, packet, segment, and datagram?
A4: Frame = L2 PDU (Ethernet header + payload + FCS).
    Packet = L3 PDU (IP header + payload).
    Segment = L4 TCP PDU (TCP header + payload).
    Datagram = L4 UDP PDU (UDP header + payload).
    Each one wraps the PDU from the layer above as its payload.

Q5: How does jumbo frames affect HFT?
A5: Jumbo frames use MTU of 9000 bytes (vs 1500). Benefits: lower
    overhead per byte, fewer frames for large transfers, reduced
    interrupt rate. Drawbacks: higher serialization delay (time to push
    the frame onto the wire), all switches/NICs on the path must support
    it. For HFT, standard MTU is usually preferred because trading
    messages are small and serialization delay matters more than overhead
    reduction. Jumbo frames may be used for bulk data transfers
    (e.g., loading reference data).

Q6: What is the role of the FCS in an Ethernet frame?
A6: FCS (Frame Check Sequence) is a 4-byte CRC32 checksum appended to
    the frame. The receiver computes CRC32 over the entire frame
    (excluding FCS) and compares it. If they differ, the frame is
    silently dropped (no retransmission at L2 -- that is TCP's job).
    In HFT, FCS errors indicate physical layer problems (bad cables,
    EMI) and are monitored via NIC error counters.
"""

import struct
import socket
import binascii


# =============================================================================
# DEMO 1: Building an Ethernet Frame with struct
# =============================================================================

def demo_build_ethernet_frame():
    """Construct a complete Ethernet frame from scratch."""
    print("=" * 70)
    print("DEMO 1: Building an Ethernet Frame with struct")
    print("=" * 70)

    # Ethernet header fields
    dst_mac = bytes([0x00, 0x1A, 0x2B, 0x3C, 0x4D, 0x5E])
    src_mac = bytes([0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF])
    ethertype = 0x0800  # IPv4

    # Pack Ethernet header: 6 + 6 + 2 = 14 bytes
    eth_header = struct.pack("!6s6sH", dst_mac, src_mac, ethertype)

    # Simulated payload (would normally be an IP packet)
    payload = b"HFT market data: AAPL 150.25 x 100"

    # Pad if necessary (minimum Ethernet payload is 46 bytes)
    min_payload = 46
    if len(payload) < min_payload:
        padding = b'\x00' * (min_payload - len(payload))
        padded_payload = payload + padding
        print(f"\n  Payload ({len(payload)}B) padded to {len(padded_payload)}B "
              f"(minimum {min_payload}B)")
    else:
        padded_payload = payload

    # Build frame body (header + payload)
    frame_body = eth_header + padded_payload

    # Compute FCS (CRC32)
    fcs_value = binascii.crc32(frame_body) & 0xFFFFFFFF
    fcs_bytes = struct.pack("!I", fcs_value)

    # Complete frame
    frame = frame_body + fcs_bytes

    # Display
    print(f"\n  --- Ethernet Frame Breakdown ---")
    print(f"  Dst MAC:      {':'.join(f'{b:02x}' for b in dst_mac)}")
    print(f"  Src MAC:      {':'.join(f'{b:02x}' for b in src_mac)}")
    print(f"  EtherType:    0x{ethertype:04x} (IPv4)")
    print(f"  Payload:      {len(padded_payload)} bytes")
    print(f"  FCS:          0x{fcs_value:08x}")
    print(f"  Total frame:  {len(frame)} bytes")

    # Show byte-level view
    print(f"\n  --- Byte-level View ---")
    print(f"  Bytes  0-5  (Dst MAC):    {binascii.hexlify(frame[0:6]).decode()}")
    print(f"  Bytes  6-11 (Src MAC):    {binascii.hexlify(frame[6:12]).decode()}")
    print(f"  Bytes 12-13 (EtherType):  {binascii.hexlify(frame[12:14]).decode()}")
    print(f"  Bytes 14-{14+len(padded_payload)-1:<3} (Payload):   "
          f"{binascii.hexlify(frame[14:14+min(16, len(padded_payload))]).decode()}"
          f"{'...' if len(padded_payload) > 16 else ''}")
    fcs_start = len(frame) - 4
    print(f"  Bytes {fcs_start}-{fcs_start+3} (FCS):       "
          f"{binascii.hexlify(frame[fcs_start:]).decode()}")

    # Minimum vs actual frame sizes
    print(f"\n  --- Frame Size Constraints ---")
    print(f"  Minimum frame size (excl preamble): 64 bytes")
    print(f"  Maximum frame size (standard MTU):  1518 bytes")
    print(f"  Maximum frame size (jumbo):         9022 bytes")
    print(f"  This frame:                         {len(frame)} bytes")
    print(f"  Valid: {'Yes' if 64 <= len(frame) <= 1518 else 'No'}")

    # VLAN-tagged variant
    print(f"\n  --- 802.1Q VLAN Tag Example ---")
    tpid = 0x8100
    vlan_id = 100
    priority = 5  # PCP (Priority Code Point)
    dei = 0       # Drop Eligible Indicator
    tci = (priority << 13) | (dei << 12) | vlan_id
    vlan_tag = struct.pack("!HH", tpid, tci)
    vlan_frame_body = (eth_header[:12] + vlan_tag +
                       eth_header[12:] + padded_payload)
    vlan_fcs = struct.pack("!I", binascii.crc32(vlan_frame_body) & 0xFFFFFFFF)
    vlan_frame = vlan_frame_body + vlan_fcs
    print(f"  TPID:         0x{tpid:04x}")
    print(f"  VLAN ID:      {vlan_id}")
    print(f"  Priority:     {priority}")
    print(f"  Tagged frame: {len(vlan_frame)} bytes (+4 bytes vs untagged)")
    print()

    return frame


# =============================================================================
# DEMO 2: Building an IPv4 Packet with Header Fields
# =============================================================================

def demo_build_ip_packet():
    """Construct an IPv4 packet with proper header, including checksum."""
    print("=" * 70)
    print("DEMO 2: Building an IPv4 Packet with Header Fields")
    print("=" * 70)

    # Application-level payload
    payload = b"ORDER: BUY 500 MSFT @ 380.50 LIMIT"

    # IP header fields
    version = 4
    ihl = 5              # 5 x 4 = 20 bytes (no options)
    dscp = 46             # Expedited Forwarding (EF) -- used in QoS for HFT
    ecn = 0
    tos = (dscp << 2) | ecn
    total_length = (ihl * 4) + len(payload)
    identification = 0xABCD
    flags = 0x2           # Don't Fragment
    fragment_offset = 0
    flags_frag = (flags << 13) | fragment_offset
    ttl = 64
    protocol = 17         # UDP
    checksum = 0          # will compute
    src_ip = socket.inet_aton("192.168.10.50")
    dst_ip = socket.inet_aton("10.20.30.40")

    # Pack header with zero checksum first
    version_ihl = (version << 4) | ihl
    ip_header = struct.pack("!BBHHHBBH4s4s",
                            version_ihl, tos, total_length,
                            identification, flags_frag,
                            ttl, protocol, checksum,
                            src_ip, dst_ip)

    # Compute IP header checksum (one's complement of one's complement sum)
    def compute_checksum(header_bytes):
        """Compute IP header checksum per RFC 791."""
        if len(header_bytes) % 2 == 1:
            header_bytes += b'\x00'
        total = 0
        for i in range(0, len(header_bytes), 2):
            word = struct.unpack("!H", header_bytes[i:i+2])[0]
            total += word
        # Fold carries
        while total >> 16:
            total = (total & 0xFFFF) + (total >> 16)
        return (~total) & 0xFFFF

    checksum = compute_checksum(ip_header)
    # Repack with correct checksum
    ip_header = struct.pack("!BBHHHBBH4s4s",
                            version_ihl, tos, total_length,
                            identification, flags_frag,
                            ttl, protocol, checksum,
                            src_ip, dst_ip)

    packet = ip_header + payload

    # Display
    print(f"\n  --- IPv4 Header Fields ---")
    print(f"  Version:          {version}")
    print(f"  IHL:              {ihl} ({ihl * 4} bytes)")
    print(f"  DSCP:             {dscp} (Expedited Forwarding for low-latency)")
    print(f"  ECN:              {ecn}")
    print(f"  Total Length:     {total_length} bytes")
    print(f"  Identification:   0x{identification:04x}")
    print(f"  Flags:            DF={'set' if flags & 0x2 else 'clear'}, "
          f"MF={'set' if flags & 0x1 else 'clear'}")
    print(f"  Fragment Offset:  {fragment_offset}")
    print(f"  TTL:              {ttl}")
    print(f"  Protocol:         {protocol} (UDP)")
    print(f"  Header Checksum:  0x{checksum:04x}")
    print(f"  Source IP:        {socket.inet_ntoa(src_ip)}")
    print(f"  Destination IP:   {socket.inet_ntoa(dst_ip)}")
    print(f"  Payload:          {len(payload)} bytes")
    print(f"  Total Packet:     {len(packet)} bytes")

    # Verify checksum
    verify = compute_checksum(ip_header)
    print(f"\n  --- Checksum Verification ---")
    print(f"  Recomputed checksum of header: 0x{verify:04x}")
    print(f"  Valid (should be 0x0000):       "
          f"{'Yes' if verify == 0 else 'No'}")

    # Show field byte offsets
    print(f"\n  --- Byte Offset Map ---")
    fields = [
        (0,  1,  "Version + IHL",    f"0x{version_ihl:02x}"),
        (1,  2,  "DSCP + ECN (ToS)", f"0x{tos:02x}"),
        (2,  4,  "Total Length",     f"{total_length}"),
        (4,  6,  "Identification",   f"0x{identification:04x}"),
        (6,  8,  "Flags + Frag Off", f"0x{flags_frag:04x}"),
        (8,  9,  "TTL",             f"{ttl}"),
        (9,  10, "Protocol",        f"{protocol}"),
        (10, 12, "Header Checksum", f"0x{checksum:04x}"),
        (12, 16, "Source IP",       socket.inet_ntoa(src_ip)),
        (16, 20, "Destination IP",  socket.inet_ntoa(dst_ip)),
    ]
    print(f"  {'Offset':<10} {'Field':<22} {'Value'}")
    print(f"  {'-'*50}")
    for start, end, name, val in fields:
        print(f"  {start:>2}-{end-1:<6} {name:<22} {val}")
    print()

    return packet


# =============================================================================
# DEMO 3: MTU and Fragmentation Logic
# =============================================================================

def demo_mtu_fragmentation():
    """Demonstrate IP fragmentation when packet exceeds MTU."""
    print("=" * 70)
    print("DEMO 3: MTU and Fragmentation Logic")
    print("=" * 70)

    def fragment_packet(payload_size, mtu):
        """
        Simulate IP fragmentation for a given payload size and MTU.
        Returns a list of (fragment_offset, payload_size, more_fragments) tuples.
        """
        ip_header_size = 20
        max_payload_per_fragment = mtu - ip_header_size
        # Fragment offset must be multiple of 8
        max_payload_per_fragment = (max_payload_per_fragment // 8) * 8

        fragments = []
        offset = 0
        remaining = payload_size

        while remaining > 0:
            if remaining <= (mtu - ip_header_size):
                # Last fragment -- does not need to be multiple of 8
                frag_payload = remaining
                more_fragments = False
            else:
                frag_payload = max_payload_per_fragment
                more_fragments = True

            fragments.append((offset, frag_payload, more_fragments))
            offset += frag_payload
            remaining -= frag_payload

        return fragments

    # Scenario 1: Standard MTU, no fragmentation needed
    print(f"\n  --- Scenario 1: Packet fits within MTU ---")
    payload = 1000
    mtu = 1500
    frags = fragment_packet(payload, mtu)
    print(f"  Payload: {payload} bytes, MTU: {mtu}")
    print(f"  Fragments: {len(frags)}")
    for i, (off, size, mf) in enumerate(frags):
        print(f"    Fragment {i}: offset={off}, payload={size}B, "
              f"MF={'1' if mf else '0'}, "
              f"total={size + 20}B (with IP hdr)")

    # Scenario 2: Packet requires fragmentation
    print(f"\n  --- Scenario 2: Packet exceeds MTU ---")
    payload = 4000
    mtu = 1500
    frags = fragment_packet(payload, mtu)
    print(f"  Payload: {payload} bytes, MTU: {mtu}")
    print(f"  Fragments: {len(frags)}")
    total_wire = 0
    for i, (off, size, mf) in enumerate(frags):
        frag_total = size + 20
        total_wire += frag_total
        # Fragment offset in the IP header is in units of 8 bytes
        frag_off_field = off // 8
        print(f"    Fragment {i}: offset_bytes={off}, offset_field={frag_off_field}, "
              f"payload={size}B, MF={'1' if mf else '0'}, "
              f"total={frag_total}B")
    overhead = total_wire - payload
    print(f"  Total on wire: {total_wire} bytes "
          f"(payload: {payload}B + overhead: {overhead}B)")
    print(f"  Fragmentation overhead: {overhead - 20}B extra "
          f"(original IP hdr: 20B, {len(frags) - 1} extra IP headers)")

    # Scenario 3: Jumbo frame MTU
    print(f"\n  --- Scenario 3: Jumbo frame MTU ---")
    payload = 4000
    mtu = 9000
    frags = fragment_packet(payload, mtu)
    print(f"  Payload: {payload} bytes, MTU: {mtu}")
    print(f"  Fragments: {len(frags)} (no fragmentation needed)")
    for i, (off, size, mf) in enumerate(frags):
        print(f"    Fragment {i}: offset={off}, payload={size}B, "
              f"MF={'1' if mf else '0'}, total={size + 20}B")

    # Scenario 4: DF flag set, packet exceeds MTU
    print(f"\n  --- Scenario 4: DF Flag Set + Packet Exceeds MTU ---")
    payload = 3000
    mtu = 1500
    print(f"  Payload: {payload} bytes, MTU: {mtu}, DF=1")
    print(f"  Result: PACKET DROPPED! Router sends ICMP 'Fragmentation Needed'")
    print(f"  ICMP Type 3, Code 4: Destination Unreachable, Fragmentation Needed")
    print(f"  The ICMP message includes the MTU of the next-hop link ({mtu})")
    print(f"  Sender can then reduce packet size (Path MTU Discovery)")

    # Overhead comparison table
    print(f"\n  --- Fragmentation Overhead Summary ---")
    print(f"  {'Payload':<12} {'MTU':<8} {'Fragments':<12} {'Wire Bytes':<14} "
          f"{'Overhead':<12} {'Overhead %'}")
    print(f"  {'-'*70}")
    for payload, mtu in [(500, 1500), (1460, 1500), (3000, 1500),
                          (5000, 1500), (5000, 9000), (65515, 1500)]:
        frags = fragment_packet(payload, mtu)
        wire = sum(size + 20 for _, size, _ in frags)
        overhead = wire - payload
        pct = overhead / wire * 100
        print(f"  {payload:<12} {mtu:<8} {len(frags):<12} {wire:<14} "
              f"{overhead:<12} {pct:.1f}%")

    # HFT implication
    print(f"\n  [HFT Note] Most HFT messages are 50-500 bytes, well within")
    print(f"  the standard 1460-byte MSS. Fragmentation is avoided by design.")
    print(f"  Setting DF flag and using TCP_NODELAY is standard practice.")
    print()


# =============================================================================
# DEMO 4: Header Overhead at Each Layer
# =============================================================================

def demo_header_overhead():
    """Analyze protocol header overhead across all layers."""
    print("=" * 70)
    print("DEMO 4: Header Overhead at Each Layer")
    print("=" * 70)

    # Define header sizes for common configurations
    configs = [
        ("Minimal TCP/IPv4/Eth",
         {"Ethernet": 14, "IP": 20, "TCP": 20, "FCS": 4, "Wire": 20}),
        ("TCP with timestamps",
         {"Ethernet": 14, "IP": 20, "TCP": 32, "FCS": 4, "Wire": 20}),
        ("UDP/IPv4/Eth",
         {"Ethernet": 14, "IP": 20, "UDP": 8, "FCS": 4, "Wire": 20}),
        ("TCP/IPv4/802.1Q",
         {"Ethernet": 14, "VLAN": 4, "IP": 20, "TCP": 20, "FCS": 4, "Wire": 20}),
        ("TCP/IPv6/Eth",
         {"Ethernet": 14, "IPv6": 40, "TCP": 20, "FCS": 4, "Wire": 20}),
    ]

    for name, headers in configs:
        total_hdr = sum(headers.values())
        print(f"\n  --- {name} ---")
        for layer, size in headers.items():
            bar = "#" * (size // 2)
            print(f"    {layer:<12} {size:>3}B  {bar}")
        print(f"    {'Total':<12} {total_hdr:>3}B overhead per packet")

        # Show effective goodput for different payload sizes
        print(f"\n    {'Payload':<12} {'Total':<10} {'Goodput %':<12} {'Notes'}")
        print(f"    {'-'*55}")
        for payload in [1, 10, 50, 100, 500, 1460]:
            total = payload + total_hdr
            goodput = payload / total * 100
            note = ""
            if payload == 1:
                note = "<- single byte (worst case)"
            elif payload == 1460:
                note = "<- max MSS"
            elif payload <= 50:
                note = "<- typical HFT message"
            print(f"    {payload:<12} {total:<10} {goodput:<12.1f} {note}")

    # Comparison: how many overhead bytes per payload byte
    print(f"\n  --- Overhead Ratio: Bytes of Overhead per Byte of Payload ---")
    print(f"  (TCP/IPv4/Ethernet, 58 bytes header + 20 bytes wire overhead)")
    total_overhead = 78  # 14 + 20 + 20 + 4 + 20
    print(f"\n  {'Payload':<12} {'Overhead Ratio':<18} {'Visualization'}")
    print(f"  {'-'*55}")
    for p in [1, 10, 50, 100, 500, 1000, 1460]:
        ratio = total_overhead / p
        bar_len = min(int(ratio * 10), 50)
        bar = "|" * bar_len
        print(f"  {p:<12} {ratio:<18.2f} {bar}")

    print()


# =============================================================================
# DEMO 5: Parsing Raw Bytes into Protocol Fields
# =============================================================================

def demo_parse_raw_bytes():
    """Parse a raw byte sequence into Ethernet, IP, and TCP/UDP fields."""
    print("=" * 70)
    print("DEMO 5: Parsing Raw Bytes into Protocol Fields")
    print("=" * 70)

    # Construct a realistic packet: Ethernet + IP + UDP + market data
    market_data = b"ITCH5|AAPL|B|150.2500|00001000|2024-01-15T09:30:00.123456789"

    # Build UDP header (8 bytes)
    udp_src_port = 26400    # typical market data port
    udp_dst_port = 26401
    udp_length = 8 + len(market_data)
    udp_checksum = 0  # optional for UDP over IPv4
    udp_header = struct.pack("!HHHH",
                             udp_src_port, udp_dst_port,
                             udp_length, udp_checksum)

    # Build IP header (20 bytes)
    ip_version_ihl = 0x45
    ip_tos = 0xB8           # DSCP=46 (EF), ECN=0
    ip_total_len = 20 + len(udp_header) + len(market_data)
    ip_ident = 0x1234
    ip_flags_frag = 0x4000  # DF set
    ip_ttl = 64
    ip_proto = 17           # UDP
    ip_src = socket.inet_aton("224.0.1.100")  # multicast source
    ip_dst = socket.inet_aton("224.0.1.200")  # multicast group

    ip_header_no_cksum = struct.pack("!BBHHHBBH4s4s",
                                     ip_version_ihl, ip_tos, ip_total_len,
                                     ip_ident, ip_flags_frag,
                                     ip_ttl, ip_proto, 0,
                                     ip_src, ip_dst)

    # Compute checksum
    def ip_checksum(data):
        if len(data) % 2:
            data += b'\x00'
        s = 0
        for i in range(0, len(data), 2):
            s += struct.unpack("!H", data[i:i+2])[0]
        while s >> 16:
            s = (s & 0xFFFF) + (s >> 16)
        return (~s) & 0xFFFF

    cksum = ip_checksum(ip_header_no_cksum)
    ip_header = struct.pack("!BBHHHBBH4s4s",
                            ip_version_ihl, ip_tos, ip_total_len,
                            ip_ident, ip_flags_frag,
                            ip_ttl, ip_proto, cksum,
                            ip_src, ip_dst)

    # Build Ethernet header (14 bytes)
    # Multicast MAC: 01:00:5e + lower 23 bits of multicast IP
    ip_dst_bytes = socket.inet_aton("224.0.1.200")
    mcast_mac = bytes([0x01, 0x00, 0x5E,
                       ip_dst_bytes[1] & 0x7F,
                       ip_dst_bytes[2],
                       ip_dst_bytes[3]])
    eth_src_mac = bytes([0xDE, 0xAD, 0xBE, 0xEF, 0x00, 0x01])
    eth_header = struct.pack("!6s6sH", mcast_mac, eth_src_mac, 0x0800)

    # Assemble complete frame (no FCS for parsing demo clarity)
    raw_frame = eth_header + ip_header + udp_header + market_data

    print(f"\n  Raw frame: {len(raw_frame)} bytes")
    print(f"  Full hex dump:")

    # Hex dump with ASCII
    for i in range(0, len(raw_frame), 16):
        chunk = raw_frame[i:i+16]
        hex_part = " ".join(f"{b:02x}" for b in chunk)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        print(f"    {i:04x}  {hex_part:<48}  {ascii_part}")

    # Parse Layer 2
    print(f"\n  --- Parsing Layer 2: Ethernet ---")
    offset = 0
    parsed_dst_mac = raw_frame[offset:offset+6]
    parsed_src_mac = raw_frame[offset+6:offset+12]
    parsed_ethertype = struct.unpack("!H", raw_frame[offset+12:offset+14])[0]
    offset = 14

    print(f"  Dst MAC:    {':'.join(f'{b:02x}' for b in parsed_dst_mac)}"
          f"  (multicast: {bool(parsed_dst_mac[0] & 0x01)})")
    print(f"  Src MAC:    {':'.join(f'{b:02x}' for b in parsed_src_mac)}")
    print(f"  EtherType:  0x{parsed_ethertype:04x}"
          f"  ({'IPv4' if parsed_ethertype == 0x0800 else 'Other'})")

    # Parse Layer 3
    print(f"\n  --- Parsing Layer 3: IPv4 ---")
    ip_byte0 = raw_frame[offset]
    p_version = (ip_byte0 >> 4) & 0xF
    p_ihl = (ip_byte0 & 0xF) * 4
    p_tos = raw_frame[offset+1]
    p_dscp = p_tos >> 2
    p_ecn = p_tos & 0x3
    p_total_len = struct.unpack("!H", raw_frame[offset+2:offset+4])[0]
    p_ident = struct.unpack("!H", raw_frame[offset+4:offset+6])[0]
    p_flags_frag = struct.unpack("!H", raw_frame[offset+6:offset+8])[0]
    p_flags = (p_flags_frag >> 13) & 0x7
    p_frag_off = p_flags_frag & 0x1FFF
    p_ttl = raw_frame[offset+8]
    p_proto = raw_frame[offset+9]
    p_cksum = struct.unpack("!H", raw_frame[offset+10:offset+12])[0]
    p_src = socket.inet_ntoa(raw_frame[offset+12:offset+16])
    p_dst = socket.inet_ntoa(raw_frame[offset+16:offset+20])

    dscp_names = {0: "Best Effort", 46: "Expedited Forwarding (EF)",
                  26: "AF31", 34: "AF41"}

    print(f"  Version:    {p_version}")
    print(f"  IHL:        {p_ihl} bytes")
    print(f"  DSCP:       {p_dscp} ({dscp_names.get(p_dscp, 'Custom')})")
    print(f"  ECN:        {p_ecn}")
    print(f"  Total Len:  {p_total_len}")
    print(f"  Ident:      0x{p_ident:04x}")
    print(f"  DF flag:    {'Set' if p_flags & 0x2 else 'Clear'}")
    print(f"  MF flag:    {'Set' if p_flags & 0x1 else 'Clear'}")
    print(f"  Frag Off:   {p_frag_off}")
    print(f"  TTL:        {p_ttl}")
    print(f"  Protocol:   {p_proto} ({'TCP' if p_proto == 6 else 'UDP' if p_proto == 17 else '?'})")
    print(f"  Checksum:   0x{p_cksum:04x}")
    print(f"  Src IP:     {p_src}")
    print(f"  Dst IP:     {p_dst}")

    # Verify it is multicast
    first_octet = raw_frame[offset+16]
    is_mcast = 224 <= first_octet <= 239
    print(f"  Multicast:  {is_mcast} (class D: 224.0.0.0 - 239.255.255.255)")

    # Verify IP checksum
    ip_hdr_bytes = raw_frame[14:14+p_ihl]
    verify_cksum = ip_checksum(ip_hdr_bytes)
    print(f"  Cksum OK:   {'Yes' if verify_cksum == 0 else 'No'}")

    offset += p_ihl

    # Parse Layer 4
    proto_name = "UDP" if p_proto == 17 else "TCP"
    print(f"\n  --- Parsing Layer 4: {proto_name} ---")

    if p_proto == 17:  # UDP
        u_src_port = struct.unpack("!H", raw_frame[offset:offset+2])[0]
        u_dst_port = struct.unpack("!H", raw_frame[offset+2:offset+4])[0]
        u_length = struct.unpack("!H", raw_frame[offset+4:offset+6])[0]
        u_cksum = struct.unpack("!H", raw_frame[offset+6:offset+8])[0]

        print(f"  Src Port:   {u_src_port}")
        print(f"  Dst Port:   {u_dst_port}")
        print(f"  Length:     {u_length} bytes (header + payload)")
        print(f"  Checksum:   0x{u_cksum:04x} "
              f"({'disabled' if u_cksum == 0 else 'enabled'})")
        print(f"  Payload:    {u_length - 8} bytes")

        offset += 8

    # Parse application payload
    app_payload = raw_frame[offset:]
    print(f"\n  --- Parsing Application Data ---")
    print(f"  Raw bytes:  {binascii.hexlify(app_payload[:32]).decode()}"
          f"{'...' if len(app_payload) > 32 else ''}")
    try:
        decoded = app_payload.decode("utf-8")
        print(f"  Decoded:    {decoded}")

        # Parse the simulated ITCH-like message
        parts = decoded.split("|")
        if len(parts) >= 6:
            print(f"\n  --- Parsed Market Data ---")
            print(f"  Protocol:   {parts[0]}")
            print(f"  Symbol:     {parts[1]}")
            print(f"  Side:       {'Buy' if parts[2] == 'B' else 'Sell'}")
            print(f"  Price:      ${parts[3]}")
            print(f"  Quantity:   {int(parts[4])}")
            print(f"  Timestamp:  {parts[5]}")
    except UnicodeDecodeError:
        print(f"  (binary data, cannot decode as text)")

    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 2: PDUs, FRAMES, PACKETS, AND SEGMENTS")
    print("=" * 70 + "\n")

    demo_build_ethernet_frame()
    demo_build_ip_packet()
    demo_mtu_fragmentation()
    demo_header_overhead()
    demo_parse_raw_bytes()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. PDU names reflect layer ownership: Frame (L2), Packet (L3),
       Segment (TCP/L4), Datagram (UDP/L4), Data (L7). Each PDU wraps
       the one above as its payload.

    2. Ethernet frames have a minimum size of 64 bytes and a maximum of
       1518 bytes (standard MTU). Payloads smaller than 46 bytes are
       padded. The FCS (4-byte CRC32) provides L2 error detection.

    3. IPv4 headers are 20 bytes minimum. Key fields for HFT: DSCP (QoS
       marking for Expedited Forwarding), TTL (hop limit), DF flag
       (prevents fragmentation), Protocol (identifies L4).

    4. IP fragmentation is avoided in HFT: it adds latency, increases
       loss probability, and wastes CPU. Set DF flag, use Path MTU
       Discovery, and keep messages within MSS (1460 bytes for standard
       Ethernet).

    5. Header overhead is significant for small payloads. A 50-byte HFT
       message incurs ~78 bytes of overhead (Ethernet + IP + TCP + wire),
       meaning only ~39% of the bits on the wire are actual payload.

    6. Multicast (UDP) is used for market data distribution. The multicast
       MAC is derived from the IP: 01:00:5E + lower 23 bits of the
       multicast group address. IGMP manages group membership.

    7. Understanding byte-level packet structure is essential for kernel
       bypass programming, where your application is the network stack
       and must parse/construct frames directly.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 791 — Internet Protocol: the IPv4 header field-by-field, plus the
#   fragmentation / reassembly algorithm — https://www.rfc-editor.org/rfc/rfc791
# - RFC 9293 — Transmission Control Protocol: the TCP segment header,
#   ports, sequence numbers, and flags — https://www.rfc-editor.org/rfc/rfc9293
# - RFC 894 — IP Datagrams over Ethernet: the Ethernet II frame that wraps
#   the packet, and the EtherType field — https://www.rfc-editor.org/rfc/rfc894
# =============================================================================
