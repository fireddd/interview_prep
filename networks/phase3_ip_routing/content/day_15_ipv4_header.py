#!/usr/bin/env python3
"""
Day 15: IPv4 Header Fields, Addressing, and Checksum
=====================================================

The IPv4 header is the foundation of Internet routing. Understanding its fields
at the bit level is essential for HFT network engineering, where you tune TTL for
multicast scoping, set DSCP for QoS on market data feeds, and minimize packet
sizes to shave microseconds off wire time.

=============================================================================
IPv4 HEADER FORMAT (RFC 791) -- 20 bytes minimum
=============================================================================

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |Version|  IHL  |    DSCP   |ECN|         Total Length          |  Byte 0-3
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |         Identification        |Flags|     Fragment Offset      |  Byte 4-7
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |  Time to Live |    Protocol   |        Header Checksum        |  Byte 8-11
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                       Source Address                          |  Byte 12-15
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Destination Address                        |  Byte 16-19
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Options (if IHL > 5)                       |  Byte 20+
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    Struct pack format: "!BBHHHBBH4s4s"
      B  = Version/IHL      (1 byte: version << 4 | ihl)
      B  = DSCP/ECN         (1 byte: dscp << 2 | ecn)
      H  = Total Length      (2 bytes)    H = Identification (2 bytes)
      H  = Flags/FragOffset  (2 bytes: flags << 13 | frag_offset)
      B  = TTL (1 byte)      B = Protocol (1 byte)
      H  = Header Checksum   (2 bytes)
      4s = Source IP (4 bytes)    4s = Destination IP (4 bytes)

FIELD-BY-FIELD BREAKDOWN
-------------------------
VERSION (4 bits): Always 4 for IPv4.

IHL (4 bits): Header length in 32-bit words. Min=5 (20B), Max=15 (60B).
    [HFT] Always 5 -- IP options slow router fast-path processing.

DSCP (6 bits) + ECN (2 bits): Formerly TOS. DSCP replaced TOS in RFC 2474.
    [HFT] DSCP is critical for traffic prioritization:
      EF  (46) = Expedited Forwarding -- market data, order entry
      AF41(34) = Assured Forwarding -- important signaling
      CS6 (48) = Network control -- exchange heartbeats
      CS0 (0)  = Best effort -- logging, monitoring
    ECN (2 bits): 00=Not capable, 01/10=Capable, 11=Congestion Experienced.

TOTAL LENGTH (16 bits): Packet size in bytes. Max=65535. Ethernet MTU=1500.
    [HFT] Jumbo frames (MTU 9000) reduce per-packet overhead in data centers.

IDENTIFICATION (16 bits): Unique ID for fragment reassembly.

FLAGS (3 bits): Bit1=DF (Don't Fragment), Bit2=MF (More Fragments).
    [HFT] DF always set. Fragmentation adds unacceptable reassembly latency.

FRAGMENT OFFSET (13 bits): Offset in 8-byte units for reassembly.

TTL (8 bits): Decremented by 1 at each hop. Dropped at 0 with ICMP error.
    [HFT] Used for multicast scoping:
      TTL=1: Link-local    TTL=16: Site/DC    TTL=64: Regional

PROTOCOL (8 bits): 1=ICMP, 6=TCP, 17=UDP, 47=GRE, 89=OSPF.
    [HFT] Market data=UDP(17) multicast. Order entry=TCP(6).

HEADER CHECKSUM (16 bits): One's complement of one's complement sum of all
    16-bit header words. Recalculated at every hop (TTL changes).
    [HFT] NICs (Solarflare, Mellanox) offload checksum to hardware.

SOURCE/DESTINATION IP (32 bits each): Sender and receiver addresses.

IPv4 ADDRESS CLASSES
---------------------
    A: 1-126.x.x.x (/8)       B: 128-191.x.x.x (/16)
    C: 192-223.x.x.x (/24)    D: 224-239.x.x.x (Multicast)
    E: 240-255.x.x.x (Reserved)

    Special: 0.0.0.0 (unspecified), 127.0.0.1 (loopback),
    255.255.255.255 (broadcast), 10/8 + 172.16/12 + 192.168/16 (private),
    169.254/16 (link-local).
    [HFT] Class D multicast is the backbone of market data distribution.
    Each exchange feed gets its own group (e.g., 239.1.1.x for ITCH).

=============================================================================
INTERVIEW QUESTIONS (HFT Focus)
=============================================================================

Q1: What is the maximum size of an IPv4 packet?
A1: 65535 bytes (16-bit Total Length). Ethernet MTU limits to 1500 (or 9000
    with jumbo frames). In HFT, we use jumbo frames and always set DF.

Q2: Why does TTL exist and how is it used in HFT?
A2: Prevents routing loops. In HFT, TTL scopes multicast: TTL=1 for
    link-local, TTL=16 for site-wide. Prevents data leakage.

Q3: How does the IPv4 header checksum work?
A3: One's complement of one's complement sum of 16-bit header words.
    Recalculated at every hop (TTL changes). Covers header only, not
    payload. HFT NICs offload this to hardware.

Q4: What happens when DF is set and packet exceeds MTU?
A4: Router drops packet, sends ICMP Fragmentation Needed (Type 3, Code 4)
    with next-hop MTU. Basis of Path MTU Discovery. If ICMP is blocked,
    packets silently disappear ("black hole") -- serious in HFT.

Q5: What DSCP values for market data vs order entry vs bulk?
A5: Market data: EF(46) strict priority. Orders: AF41(34) assured
    forwarding. Heartbeats: CS6(48). Logging: CS0(0) best effort.

Q6: Why is IHL necessary?
A6: Allows IP options (up to 60 bytes). In HFT, IHL is always 5 (20B)
    because options trigger slow-path processing in routers.

Q7: Explain identification, flags, and fragment offset.
A7: Identification groups fragments. DF/MF flags control fragmentation.
    Fragment offset (in 8B units) positions data for reassembly. HFT
    avoids fragmentation entirely (DF always set).
"""

import struct
import socket


# ===========================================================================
# Helpers
# ===========================================================================

def compute_ipv4_checksum(header_bytes: bytes) -> int:
    """One's complement checksum over 16-bit words.
    [HFT] In production, offloaded to NIC hardware (Solarflare, Mellanox)."""
    if len(header_bytes) % 2 != 0:
        header_bytes += b'\x00'
    checksum = 0
    for i in range(0, len(header_bytes), 2):
        checksum += (header_bytes[i] << 8) + header_bytes[i + 1]
    while checksum >> 16:
        checksum = (checksum & 0xFFFF) + (checksum >> 16)
    return ~checksum & 0xFFFF


def ip_to_bytes(ip_str: str) -> bytes:
    """Convert dotted-decimal IP string to 4 bytes."""
    return socket.inet_aton(ip_str)


def bytes_to_ip(ip_bytes: bytes) -> str:
    """Convert 4 bytes to dotted-decimal IP string."""
    return socket.inet_ntoa(ip_bytes)


def build_ipv4_header(
    version=4, ihl=5, dscp=0, ecn=0, total_length=20, identification=0,
    flags=0x2, frag_offset=0, ttl=64, protocol=6,  # DF set, TCP default
    src_ip="10.0.0.1", dst_ip="10.0.0.2",
) -> bytes:
    """Build a 20-byte IPv4 header with computed checksum. Format: !BBHHHBBH4s4s"""
    ver_ihl = (version << 4) | ihl
    dscp_ecn = (dscp << 2) | ecn
    flags_frag = (flags << 13) | frag_offset
    args = (ver_ihl, dscp_ecn, total_length, identification,
            flags_frag, ttl, protocol, 0, ip_to_bytes(src_ip), ip_to_bytes(dst_ip))
    header = struct.pack("!BBHHHBBH4s4s", *args)
    cksum = compute_ipv4_checksum(header)
    args = args[:7] + (cksum,) + args[8:]
    return struct.pack("!BBHHHBBH4s4s", *args)


PROTOCOL_NAMES = {1: "ICMP", 6: "TCP", 17: "UDP", 47: "GRE", 89: "OSPF", 132: "SCTP"}

DSCP_LABELS = {
    0: "CS0 (Best Effort)", 8: "CS1", 16: "CS2", 24: "CS3", 32: "CS4",
    34: "AF41 (Assured Forwarding)", 40: "CS5",
    46: "EF (Expedited Forwarding)", 48: "CS6 (Network Control)",
}


def parse_ipv4_header(header: bytes) -> dict:
    """Unpack a 20-byte IPv4 header into a dict of all fields."""
    fields = struct.unpack("!BBHHHBBH4s4s", header)
    ver_ihl, dscp_ecn, total_len, ident, flags_frag, ttl, proto, cksum, src, dst = fields
    return {
        "version": (ver_ihl >> 4) & 0xF, "ihl": ver_ihl & 0xF,
        "dscp": (dscp_ecn >> 2) & 0x3F, "ecn": dscp_ecn & 0x3,
        "total_length": total_len, "identification": ident,
        "df": (flags_frag >> 14) & 1, "mf": (flags_frag >> 13) & 1,
        "frag_offset": flags_frag & 0x1FFF,
        "ttl": ttl, "protocol": proto, "checksum": cksum,
        "src_ip": bytes_to_ip(src), "dst_ip": bytes_to_ip(dst),
        "src_bytes": src, "dst_bytes": dst,
    }


# ===========================================================================
# DEMO 1: Build and Parse an IPv4 Header
# ===========================================================================

def demo_build_and_parse_ipv4_header():
    """Build a 20-byte header with struct.pack, parse it back, show all fields.
    [HFT] Understanding header layout is crucial for FPGA/DPDK packet parsers."""
    print("=" * 70)
    print("DEMO 1: Build and Parse IPv4 Header")
    print("=" * 70)

    # Simulate a market data UDP multicast packet
    header = build_ipv4_header(
        dscp=46,           # EF -- market data priority [HFT]
        total_length=328,  # 20B header + 308B payload (typical ITCH msg)
        identification=0xABCD,
        flags=0x2,         # DF set -- never fragment market data [HFT]
        ttl=16,            # Site-scoped multicast [HFT]
        protocol=17,       # UDP for multicast [HFT]
        src_ip="10.1.100.5",     # Exchange feed handler
        dst_ip="239.1.1.10",     # Multicast group for market data
    )

    print(f"\nRaw header ({len(header)} bytes): {header.hex()}")
    print(f"Hex dump: {' '.join(f'{b:02x}' for b in header)}")

    p = parse_ipv4_header(header)
    dscp_name = 'EF (Expedited Forwarding)' if p['dscp'] == 46 else str(p['dscp'])
    print(f"\n--- Parsed Fields ---")
    print(f"  Version:        {p['version']}")
    print(f"  IHL:            {p['ihl']} ({p['ihl'] * 4} bytes)")
    print(f"  DSCP:           {p['dscp']} ({dscp_name})")
    print(f"  ECN:            {p['ecn']}")
    print(f"  Total Length:   {p['total_length']} bytes")
    print(f"  Identification: 0x{p['identification']:04X}")
    print(f"  Flags:          DF={p['df']}, MF={p['mf']}")
    print(f"  Fragment Offset:{p['frag_offset']}")
    print(f"  TTL:            {p['ttl']}")
    print(f"  Protocol:       {p['protocol']} ({PROTOCOL_NAMES.get(p['protocol'], 'Unknown')})")
    print(f"  Header Checksum:0x{p['checksum']:04X}")
    print(f"  Source IP:      {p['src_ip']}")
    print(f"  Destination IP: {p['dst_ip']}")

    verify = compute_ipv4_checksum(header)
    print(f"\n  Checksum verification (should be 0x0000): 0x{verify:04X}")
    print()


# ===========================================================================
# DEMO 2: IPv4 Checksum Deep Dive
# ===========================================================================

def demo_ipv4_checksum():
    """Step-by-step one's complement checksum: compute, verify, detect corruption.
    [HFT] Some stacks skip checksum on trusted networks to save ~50ns/pkt."""
    print("=" * 70)
    print("DEMO 2: IPv4 Checksum Algorithm Deep Dive")
    print("=" * 70)

    # Build header with checksum = 0 to show computation
    ver_ihl = (4 << 4) | 5
    dscp_ecn = (46 << 2) | 0   # EF for market data [HFT]
    header_no_cksum = struct.pack(
        "!BBHHHBBH4s4s",
        ver_ihl, dscp_ecn, 60, 0x1234,
        (0x2 << 13) | 0, 64, 6, 0,  # DF set, TTL=64, TCP, checksum=0
        ip_to_bytes("192.168.1.100"), ip_to_bytes("10.0.0.50"),
    )

    print(f"\nHeader with checksum=0: {header_no_cksum.hex()}")
    print("\n--- Step-by-step checksum computation ---")

    running_sum = 0
    for i in range(0, len(header_no_cksum), 2):
        word = (header_no_cksum[i] << 8) + header_no_cksum[i + 1]
        running_sum += word
        print(f"  Word {i//2:2d} (bytes {i:2d}-{i+1:2d}): 0x{word:04X}  "
              f"running sum = 0x{running_sum:08X}")

    print(f"\n  32-bit sum before folding: 0x{running_sum:08X}")
    while running_sum >> 16:
        carry, lower = running_sum >> 16, running_sum & 0xFFFF
        running_sum = carry + lower
        print(f"  Folding: 0x{carry:04X} + 0x{lower:04X} = 0x{running_sum:04X}")

    final_checksum = ~running_sum & 0xFFFF
    print(f"  One's complement: ~0x{running_sum:04X} = 0x{final_checksum:04X}")

    # Rebuild with checksum and verify
    header_with_cksum = struct.pack(
        "!BBHHHBBH4s4s",
        ver_ihl, dscp_ecn, 60, 0x1234,
        (0x2 << 13) | 0, 64, 6, final_checksum,
        ip_to_bytes("192.168.1.100"), ip_to_bytes("10.0.0.50"),
    )
    verify = compute_ipv4_checksum(header_with_cksum)
    print(f"\n  Verification (should be 0x0000): 0x{verify:04X}")

    # Corrupt and detect
    corrupted = bytearray(header_with_cksum)
    corrupted[8] ^= 0x01  # Flip a bit in TTL
    bad_verify = compute_ipv4_checksum(bytes(corrupted))
    print(f"  Corrupted verification (should NOT be 0x0000): 0x{bad_verify:04X}")
    print(f"  Corruption detected: {bad_verify != 0}")
    print()


# ===========================================================================
# DEMO 3: IPv4 Address Classifier
# ===========================================================================

def demo_ipv4_address_classifier():
    """Classify IPs into classes A-E, identify special addresses.
    [HFT] Multicast (Class D) = market data. Private (10.x) = internal routing."""
    print("=" * 70)
    print("DEMO 3: IPv4 Address Classifier")
    print("=" * 70)

    test_addresses = [
        ("10.1.100.5",      "Internal order routing"),   # Private A [HFT]
        ("172.16.0.1",      "Internal links"),           # Private B
        ("192.168.1.1",     "Lab/dev environment"),      # Private C
        ("8.8.8.8",         ""),                         # Public A
        ("140.82.121.4",    ""),                         # Public B
        ("203.0.113.1",     ""),                         # Public C
        ("224.0.0.1",       "Control multicast"),        # Class D
        ("239.1.1.10",      "Market data feeds"),        # Class D [HFT]
        ("240.0.0.1",       ""),                         # Class E
        ("127.0.0.1",       ""),                         # Loopback
        ("0.0.0.0",         ""),                         # Unspecified
        ("255.255.255.255", ""),                         # Broadcast
        ("169.254.1.1",     ""),                         # Link-local
    ]

    print(f"\n{'Address':<20} {'Class':<8} {'Type':<28} {'HFT Note'}")
    print("-" * 85)

    for addr, hft_note in test_addresses:
        first = ip_to_bytes(addr)[0]
        octets = addr.split(".")

        # Classify by first octet
        if first < 1:         cls = "Special"
        elif first < 127:     cls = "A"
        elif first == 127:    cls = "A (lo)"
        elif first < 192:     cls = "B"
        elif first < 224:     cls = "C"
        elif first < 240:     cls = "D"
        else:                 cls = "E"

        # Identify type
        if addr == "0.0.0.0":              typ = "Unspecified/Default route"
        elif addr == "255.255.255.255":    typ = "Limited broadcast"
        elif first == 127:                 typ = "Loopback"
        elif first == 10:                  typ = "Private (RFC 1918)"
        elif first == 172 and 16 <= int(octets[1]) <= 31: typ = "Private (RFC 1918)"
        elif first == 192 and octets[1] == "168":         typ = "Private (RFC 1918)"
        elif first == 169 and octets[1] == "254":         typ = "Link-local (APIPA)"
        elif 224 <= first <= 239:          typ = "Multicast"
        elif first >= 240:                 typ = "Reserved/Experimental"
        else:                              typ = "Public unicast"

        print(f"{addr:<20} {cls:<8} {typ:<28} {hft_note}")
    print()


# ===========================================================================
# DEMO 4: Raw Header Field Analyzer
# ===========================================================================

def demo_header_field_analyzer():
    """Decode raw headers for three HFT traffic types with explanations.
    [HFT] Essential for reading tcpdump/Wireshark/FPGA captures."""
    print("=" * 70)
    print("DEMO 4: Raw Header Field Analyzer")
    print("=" * 70)

    scenarios = [
        ("Market Data (UDP Multicast, EF priority)", build_ipv4_header(
            dscp=46, total_length=500, identification=0x0001,
            ttl=16, protocol=17, src_ip="10.1.100.5", dst_ip="239.1.1.10")),
        ("Order Entry (TCP, AF41 priority)", build_ipv4_header(
            dscp=34, total_length=120, identification=0x5678,
            ttl=64, protocol=6, src_ip="10.2.50.100", dst_ip="10.3.1.1")),
        ("Bulk Log Transfer (TCP, Best Effort)", build_ipv4_header(
            dscp=0, total_length=1500, identification=0xFACE,
            ttl=64, protocol=6, src_ip="10.10.0.50", dst_ip="10.20.0.100")),
    ]

    for name, hdr in scenarios:
        print(f"\n--- {name} ---")
        print(f"  Raw hex: {' '.join(f'{b:02x}' for b in hdr)}")

        p = parse_ipv4_header(hdr)
        dscp_label = DSCP_LABELS.get(p['dscp'], f"Custom ({p['dscp']})")
        proto_label = PROTOCOL_NAMES.get(p['protocol'], f"Unknown ({p['protocol']})")

        print(f"  Version={p['version']}  IHL={p['ihl']} ({p['ihl']*4}B)  "
              f"DSCP={p['dscp']} [{dscp_label}]  ECN={p['ecn']}")
        print(f"  TotalLen={p['total_length']}B  ID=0x{p['identification']:04X}  "
              f"DF={p['df']} MF={p['mf']}  FragOff={p['frag_offset']}")
        print(f"  TTL={p['ttl']}  Protocol={p['protocol']} [{proto_label}]  "
              f"Checksum=0x{p['checksum']:04X}")
        print(f"  Src={p['src_ip']}  Dst={p['dst_ip']}")

        # HFT-specific analysis
        if p['dscp'] == 46:
            print(f"  [HFT] EF marking -> strict priority queue, lowest latency path")
        elif p['dscp'] == 34:
            print(f"  [HFT] AF41 marking -> high-priority assured forwarding")
        elif p['dscp'] == 0:
            print(f"  [HFT] Best effort -> low priority, queued behind HFT traffic")

        if p['protocol'] == 17 and p['dst_bytes'][0] >= 224:
            print(f"  [HFT] UDP multicast -> likely market data feed")
        elif p['protocol'] == 6:
            print(f"  [HFT] TCP -> likely order entry or control channel")
    print()


# ===========================================================================
# DEMO 5: TTL Hop Simulation
# ===========================================================================

def demo_ttl_hop_simulation():
    """Simulate packet traversing routers: TTL decrement + checksum recalc.
    [HFT] TTL controls multicast scope. TTL changes reveal routing shifts."""
    print("=" * 70)
    print("DEMO 5: TTL Hop Simulation")
    print("=" * 70)

    initial_ttl = 8
    header = build_ipv4_header(
        dscp=46, total_length=200, identification=0xBEEF,  # EF [HFT]
        ttl=initial_ttl, protocol=17,  # UDP multicast
        src_ip="10.1.1.1", dst_ip="239.100.1.5",
    )

    routers = [
        "Router-A (Top-of-Rack Switch)",   "Router-B (Aggregation Layer)",
        "Router-C (Core Switch)",          "Router-D (Cross-connect)",
        "Router-E (Remote Agg)",           "Router-F (Remote ToR)",
        "Router-G (Destination Rack)",
    ]

    print(f"\nPacket: {bytes_to_ip(header[12:16])} -> {bytes_to_ip(header[16:20])}")
    print(f"Initial TTL: {initial_ttl}  Protocol: UDP multicast  DSCP: EF (46)")
    print()

    current = bytearray(header)

    for hop, router_name in enumerate(routers):
        ttl = current[8]
        old_cksum = (current[10] << 8) | current[11]

        if ttl == 0:
            print(f"  Hop {hop+1}: {router_name}")
            print(f"    TTL=0 -> DROPPED! ICMP Time Exceeded sent back.")
            print(f"    [HFT] Market data did NOT reach this hop! Increase TTL.")
            break

        print(f"  Hop {hop+1}: {router_name}")
        print(f"    Incoming TTL={ttl}, Checksum=0x{old_cksum:04X}")

        # Decrement TTL and recalculate checksum
        current[8] = ttl - 1
        current[10] = current[11] = 0
        new_cksum = compute_ipv4_checksum(bytes(current))
        current[10] = (new_cksum >> 8) & 0xFF
        current[11] = new_cksum & 0xFF

        verify = compute_ipv4_checksum(bytes(current))
        print(f"    Outgoing TTL={ttl-1}, New Checksum=0x{new_cksum:04X}, "
              f"Valid={verify == 0}")

        if ttl - 1 == 0:
            print(f"    -> Next router will DROP (TTL expired).")
            print(f"    [HFT] Packet reached {hop+1} hops. Scope limit hit.")
        elif ttl - 1 == 1:
            print(f"    [HFT] TTL=1: delivered but not forwarded further.")

    print(f"\n--- Incremental Checksum Update (Optimization) ---")
    print(f"  When only TTL decrements by 1, update checksum incrementally:")
    print(f"    new_checksum = old_checksum + 0x0100  (with carry folding)")
    print(f"  Saves ~10 additions per hop.")
    print(f"  [HFT] FPGA-based switches use this for line-rate forwarding.")
    print()


# ===========================================================================
# MAIN
# ===========================================================================

if __name__ == "__main__":
    print()
    print("*" * 70)
    print("*  Day 15: IPv4 Header Fields, Addressing, and Checksum          *")
    print("*  Computer Networks for HFT Interviews                          *")
    print("*" * 70)
    print()

    demo_build_and_parse_ipv4_header()
    demo_ipv4_checksum()
    demo_ipv4_address_classifier()
    demo_header_field_analyzer()
    demo_ttl_hop_simulation()

    print("=" * 70)
    print("KEY TAKEAWAYS FOR HFT INTERVIEWS")
    print("=" * 70)
    print("""
    1. IPv4 header = 20 bytes min (IHL=5). Format: !BBHHHBBH4s4s
       Know this layout cold -- you may parse raw hex in interviews.

    2. DSCP prioritizes traffic: EF(46) for market data, AF41(34) for
       orders, CS0(0) for bulk. Switches map DSCP to priority queues.

    3. TTL scopes multicast: TTL=1 link-local, TTL=16 site-wide.
       Monitor TTL on received packets to detect routing changes.

    4. DF (Don't Fragment) ALWAYS set in HFT. Fragmentation adds
       unpredictable latency. Use Path MTU Discovery instead.

    5. Header checksum = one's complement sum. Header only, not payload.
       Recalculated every hop (TTL changes). NICs offload to hardware.

    6. Class D (224-239.x.x.x) = multicast = market data distribution.
       Each exchange feed gets its own multicast group address.

    7. Protocol: 6=TCP (order entry), 17=UDP (market data multicast).
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 791 — Internet Protocol — authoritative IPv4 header field
#   definitions: Version, IHL, TTL, Protocol, and the addresses —
#   https://www.rfc-editor.org/rfc/rfc791
# - RFC 1071 — Computing the Internet Checksum — the one's-complement
#   sum algorithm behind the header checksum field —
#   https://www.rfc-editor.org/rfc/rfc1071
# - RFC 2474 — Definition of the Differentiated Services Field — how the
#   6-bit DSCP replaced the ToS byte for QoS on market-data feeds —
#   https://www.rfc-editor.org/rfc/rfc2474
# =============================================================================
