"""
Day 22: IPv6 -- Next Generation Internet Protocol
====================================================
Topics Covered:
    1. IPv6 address format (128-bit, 8 groups of 4 hex digits)
    2. IPv6 header structure (40 bytes fixed, simplified vs IPv4)
    3. Extension headers (hop-by-hop, routing, fragment, etc.)
    4. Flow labels for QoS
    5. Neighbor Discovery Protocol (NDP, replaces ARP)
    6. SLAAC (Stateless Address Autoconfiguration)
    7. Dual-stack, tunneling, and translation mechanisms
    8. IPv6 vs IPv4 header comparison

HFT RELEVANCE:
    Some exchanges are migrating to IPv6 or dual-stack. IPv6 eliminates
    per-hop checksum recalculation (no header checksum at all), reducing
    router processing latency. The fixed 40-byte header enables faster
    hardware parsing -- no variable-length options inline. Flow labels
    allow switches/routers to do per-flow QoS without deep packet
    inspection, which matters for deterministic latency in trading.

=============================================================================
SECTION 1: IPv6 ADDRESS FORMAT
=============================================================================

IPv6 addresses are 128 bits (16 bytes), written as 8 groups of 4 hex digits
separated by colons:

    Full form:    2001:0db8:0000:0000:0000:0000:0000:0001
    Compressed:   2001:db8::1

COMPRESSION RULES:
    1. Leading zeros in each group can be omitted:
         0db8 -> db8,  0000 -> 0,  00a0 -> a0
    2. One sequence of consecutive all-zero groups can be replaced by "::".
       Only ONE "::" is allowed per address to avoid ambiguity.

COMMON ADDRESS TYPES:
    ::1                     Loopback (equivalent to 127.0.0.1)
    ::                      Unspecified (equivalent to 0.0.0.0)
    fe80::/10               Link-local (auto-configured on every interface)
    fc00::/7                Unique local (similar to RFC 1918 private)
    2000::/3                Global unicast (routable on the internet)
    ff00::/8                Multicast (replaces broadcast entirely)

    NOTE: IPv6 has NO broadcast. Multicast handles all one-to-many needs.
    The all-nodes multicast ff02::1 replaces the IPv4 broadcast address.

INTERVIEW: Why did IPv6 eliminate broadcast?
    Broadcast forces every host on the segment to process the frame, even
    hosts that don't care. Multicast lets only interested hosts join the
    group, reducing CPU interrupts on non-participating NICs. In HFT,
    fewer spurious interrupts = more predictable latency.

=============================================================================
SECTION 2: IPv6 HEADER FORMAT (40 BYTES FIXED)
=============================================================================

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |Version| Traffic Class |           Flow Label                  |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |         Payload Length        |  Next Header  |   Hop Limit   |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                                                               |
    +                                                               +
    |                                                               |
    +                         Source Address                         +
    |                                                               |
    +                          (128 bits)                            +
    |                                                               |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                                                               |
    +                                                               +
    |                                                               |
    +                      Destination Address                      +
    |                                                               |
    +                          (128 bits)                            +
    |                                                               |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

FIELD BREAKDOWN:
    Field              Bits   Offset    Purpose
    -----              ----   ------    -------
    Version              4    0         Always 6
    Traffic Class        8    4         DSCP (6 bits) + ECN (2 bits) for QoS
    Flow Label          20    12        Per-flow identification for QoS
    Payload Length      16    32        Length of payload (NOT including header)
    Next Header          8    48        Type of next header (TCP=6, UDP=17, etc.)
    Hop Limit            8    56        TTL equivalent, decremented each hop
    Source Address     128    64        Sender's IPv6 address
    Destination Addr   128    192       Receiver's IPv6 address

    Total: 40 bytes (320 bits), ALWAYS. No options, no padding, no variability.

KEY DIFFERENCES FROM IPv4:
    - No Header Length field -- it's always 40 bytes, no options inline
    - No Identification/Flags/Fragment Offset -- fragmentation is end-to-end
    - No Header Checksum -- removed entirely (see interview question below)
    - No Options field -- replaced by extension headers (next section)

INTERVIEW: Why is there no checksum in the IPv6 header?
    IPv4's header checksum must be recomputed at every hop because TTL
    changes. This wastes router CPU cycles. IPv6 delegates error detection
    to link-layer (Ethernet CRC) and transport-layer (TCP/UDP checksums).
    For HFT, this means routers in the path do less work per packet,
    reducing forwarding latency by a small but consistent amount.

INTERVIEW: Why is the IPv6 header fixed at 40 bytes?
    A fixed-size header enables hardware fast-path parsing. Routers and
    NICs can jump directly to the payload at offset 40 without parsing a
    header-length field or scanning variable-length options. FPGA-based
    packet processors in HFT benefit enormously from this predictability.

=============================================================================
SECTION 3: EXTENSION HEADERS
=============================================================================

IPv6 moves all optional functionality into extension headers, chained via
the Next Header field:

    +----------+     +-----------+     +-----------+     +---------+
    | IPv6 Hdr | --> | Hop-by-Hop| --> |  Routing  | --> |  TCP    |
    | NH=0     |     | NH=43     |     | NH=6      |     | Payload |
    +----------+     +-----------+     +-----------+     +---------+

    Next Header values:
        0   = Hop-by-Hop Options (must be first if present)
        6   = TCP
        17  = UDP
        43  = Routing Header
        44  = Fragment Header
        50  = ESP (Encapsulating Security Payload)
        51  = AH (Authentication Header)
        58  = ICMPv6
        59  = No Next Header (nothing follows)
        60  = Destination Options

    Extension headers are processed ONLY by their target:
        - Hop-by-Hop: examined by every router on the path
        - Routing: examined by routers listed in the header
        - Fragment: processed only by the destination
        - Destination Options: processed only by the destination

FRAGMENTATION IN IPv6:
    - Routers NEVER fragment. If a packet is too large, the router sends
      an ICMPv6 "Packet Too Big" message back to the source.
    - Only the source host can fragment, using the Fragment extension header.
    - Path MTU Discovery is mandatory (minimum MTU: 1280 bytes).
    - This eliminates the overhead of router-based reassembly -- a source
      of unpredictable latency in IPv4 networks.

INTERVIEW: What are IPv6 extension headers and how do they work?
    Extension headers replace IPv4's variable-length options field. They
    form a chain: each header's "Next Header" field identifies the type of
    the following header. This keeps the base header fixed at 40 bytes and
    lets routers skip headers they don't need to process. In practice,
    most packets have zero extension headers (Next Header points directly
    to TCP/UDP), so the common fast path is very efficient.

=============================================================================
SECTION 4: FLOW LABELS FOR QoS
=============================================================================

The 20-bit Flow Label field (bits 12-31 of the first word) identifies a
specific traffic flow. A flow is defined by the tuple:
    (Source Address, Destination Address, Flow Label)

PURPOSE:
    - Enables routers to do per-flow QoS without inspecting transport headers
    - A non-zero flow label signals that this packet belongs to a flow
      requiring special handling (low latency, guaranteed bandwidth, etc.)
    - Routers can use the flow label for ECMP (Equal-Cost Multi-Path)
      hashing, ensuring all packets of a flow take the same path

HFT APPLICATION:
    Flow labels let network switches classify trading traffic without
    parsing beyond the IPv6 header. An exchange could assign distinct flow
    labels to market data vs. order entry, enabling hardware-level
    prioritization on flow-label alone -- faster than L4 port-based
    classification.

INTERVIEW: What are flow labels and how can they be used?
    Flow labels are a 20-bit field in the IPv6 header for identifying
    traffic flows. They enable routers to perform per-flow treatment
    (QoS, load balancing) by examining only the fixed IPv6 header,
    without parsing extension or transport headers. For ECMP, flow
    labels ensure all packets of a flow follow the same path, preventing
    reordering -- critical for TCP performance and HFT sequencing.

=============================================================================
SECTION 5: NEIGHBOR DISCOVERY PROTOCOL (NDP)
=============================================================================

NDP (RFC 4861) replaces ARP, ICMP Router Discovery, and ICMP Redirect
from IPv4. It uses ICMPv6 (Next Header = 58) and multicast.

NDP MESSAGE TYPES:
    Type 133: Router Solicitation (RS)   -- "Any routers out there?"
    Type 134: Router Advertisement (RA)  -- "I'm a router, here's my info"
    Type 135: Neighbor Solicitation (NS) -- "Who has this IPv6 address?"
    Type 136: Neighbor Advertisement (NA)-- "I do, here's my MAC address"
    Type 137: Redirect                   -- "Use a better next hop"

NDP NEIGHBOR RESOLUTION (replaces ARP):

    Host A (wants MAC of Host B)            Host B
    ========================                ========================
         |                                       |
         |--- NS (ICMPv6 type 135) ------------>|
         |    dst: solicited-node multicast      |
         |    "Who has 2001:db8::2?"             |
         |                                       |
         |<-- NA (ICMPv6 type 136) -------------|
         |    "2001:db8::2 is at AA:BB:CC:DD:EE:FF"
         |                                       |

    SOLICITED-NODE MULTICAST ADDRESS:
        Formed by: ff02::1:ff00:0/104 + last 24 bits of target address
        Example:   target 2001:db8::1234:5678
                   solicited-node = ff02::1:ff34:5678

        This is FAR more efficient than ARP broadcast -- only hosts whose
        address ends in the same 24 bits will receive the NS. On a large
        subnet, this dramatically reduces interrupt load.

INTERVIEW: How does NDP replace ARP?
    NDP uses ICMPv6 Neighbor Solicitation (type 135) and Neighbor
    Advertisement (type 136) instead of ARP Request/Reply. Key improvements:
    (1) Uses multicast instead of broadcast, reducing unnecessary processing.
    (2) Includes Duplicate Address Detection (DAD) to prevent IP conflicts.
    (3) Neighbor Unreachability Detection (NUD) actively probes stale entries.
    (4) No separate protocol -- NDP is part of ICMPv6, simplifying the stack.

=============================================================================
SECTION 6: SLAAC (STATELESS ADDRESS AUTOCONFIGURATION)
=============================================================================

SLAAC allows hosts to configure their own global IPv6 address without a
DHCP server, using information from Router Advertisements:

    1. Host generates a link-local address (fe80:: + interface ID)
    2. Host performs Duplicate Address Detection (DAD) via NS
    3. Host sends Router Solicitation (RS) to ff02::2 (all-routers)
    4. Router replies with RA containing network prefix
    5. Host combines prefix + interface ID = global address

EUI-64 INTERFACE ID GENERATION (from MAC address):

    MAC address:     AA:BB:CC:DD:EE:FF   (48 bits)
                         |
    Step 1: Split in half:  AA:BB:CC | DD:EE:FF
    Step 2: Insert FF:FE:  AA:BB:CC:FF:FE:DD:EE:FF   (64 bits)
    Step 3: Flip bit 1 of first byte (U/L bit):
            AA = 10101010 -> 10101000 = A8
    Result: A8BB:CCFF:FEDD:EEFF

    Link-local: fe80::A8BB:CCFF:FEDD:EEFF

    NOTE: Privacy concerns led to RFC 4941 (Privacy Extensions), which
    generates random interface IDs instead of EUI-64. Most modern OSes
    use privacy addresses by default.

INTERVIEW: What is SLAAC and how does it work?
    SLAAC lets hosts auto-configure IPv6 addresses without DHCP. The host
    creates a link-local address, sends a Router Solicitation, receives a
    Router Advertisement with the network prefix (e.g., 2001:db8::/64),
    and combines it with a self-generated interface ID (EUI-64 or random).
    DAD ensures uniqueness. This is simpler and faster than DHCPv4 --
    a host can have a routable address within milliseconds of link-up.

=============================================================================
SECTION 7: TRANSITION MECHANISMS (IPv4 to IPv6)
=============================================================================

Three main strategies for transitioning from IPv4 to IPv6:

    DUAL-STACK:
        - Hosts and routers run both IPv4 and IPv6 simultaneously
        - Applications choose protocol based on DNS results (A vs AAAA)
        - Most common approach today; all modern OSes support it
        - Downside: doubles routing table size, must maintain two stacks

    TUNNELING (6in4, 6to4, ISATAP, Teredo):
        - IPv6 packets are encapsulated inside IPv4 packets
        - Used to traverse IPv4-only network segments
        - 6in4: manual tunnels, protocol 41
        - 6to4: automatic, uses 2002::/16 prefix, deprecated (RFC 7526)
        - Adds overhead: extra 20-byte IPv4 header per packet

    TRANSLATION (NAT64/DNS64):
        - Translates between IPv4 and IPv6 at the network boundary
        - NAT64: stateful translation for IPv6-only clients reaching IPv4
        - DNS64: synthesizes AAAA records for IPv4-only destinations
        - Used in mobile networks (many carriers are IPv6-only internally)

INTERVIEW: What are the transition mechanisms from IPv4 to IPv6?
    Three main approaches: (1) Dual-stack -- run both protocols on every
    node; simplest but doubles overhead. (2) Tunneling -- encapsulate IPv6
    in IPv4 for crossing legacy networks; adds latency from encap/decap.
    (3) Translation (NAT64/DNS64) -- convert between protocols at the edge;
    introduces state and complexity. For HFT, dual-stack is preferred
    because tunneling adds encapsulation latency and translation adds
    processing latency and potential state-table bottlenecks.

=============================================================================
SECTION 8: IPv4 vs IPv6 HEADER COMPARISON
=============================================================================

    IPv4 Header (20-60 bytes)          IPv6 Header (40 bytes, fixed)
    ========================          ============================
    Version (4)                        Version (4)
    IHL (4)                            -- REMOVED (fixed size)
    DSCP/ECN (8)                       Traffic Class (8) [same purpose]
    Total Length (16)                   Payload Length (16) [excl. header]
    Identification (16)                -- REMOVED (no router frag)
    Flags (3)                          -- REMOVED (no router frag)
    Fragment Offset (13)               -- REMOVED (extension header)
    TTL (8)                            Hop Limit (8) [renamed]
    Protocol (8)                       Next Header (8) [same purpose]
    Header Checksum (16)               -- REMOVED (L2/L4 handle it)
    Source Address (32)                Source Address (128)
    Destination Address (32)           Destination Address (128)
    Options (0-320)                    -- REMOVED (extension headers)
    ---                                Flow Label (20) [NEW]
    ---                                ---
    Fields: 12-13                      Fields: 8
    Size: 20-60 bytes                  Size: 40 bytes (always)

    IPv6 is simpler: 8 fields vs 12-13. No checksum, no fragmentation
    fields, no variable-length options. The trade-off: addresses are 4x
    larger (128 vs 32 bits), making the minimum header 40 vs 20 bytes.

INTERVIEW: What is the key advantage of IPv6's fixed header size?
    Fixed 40-byte headers let routers and NIC hardware use hardcoded
    offsets to reach fields -- no conditional parsing based on IHL or
    options. This is crucial for line-rate forwarding in ASICs and for
    FPGA-based packet processors in HFT infrastructure, where every
    branch in the parsing pipeline adds latency.
"""

import struct
import socket


# =============================================================================
# DEMO 1: Construct and Parse IPv6 Header with struct
# =============================================================================

def demo_ipv6_header():
    """Build and parse a 40-byte IPv6 header using struct.pack/unpack."""
    print("=" * 65)
    print("DEMO 1: Construct and Parse IPv6 Header (40 bytes)")
    print("=" * 65)

    # --- Build an IPv6 header ---
    version = 6                      # 4 bits
    traffic_class = 0x00             # 8 bits (DSCP + ECN)
    flow_label = 0x12345             # 20 bits
    payload_length = 40              # 16 bits (length of payload after header)
    next_header = 6                  # 8 bits (6 = TCP)
    hop_limit = 64                   # 8 bits

    # Source and destination addresses as 16-byte packed values
    src_addr = socket.inet_pton(socket.AF_INET6, "2001:db8::1")
    dst_addr = socket.inet_pton(socket.AF_INET6, "2001:db8::2")

    # First 4 bytes: version (4) + traffic class (8) + flow label (20)
    # Pack as a single 32-bit word:
    #   bits 31-28: version
    #   bits 27-20: traffic class
    #   bits 19-0:  flow label
    vtf = (version << 28) | (traffic_class << 20) | (flow_label & 0xFFFFF)

    # Pack the full 40-byte header
    # Format: !I H B B 16s 16s
    #   I  = version/traffic_class/flow_label (4 bytes)
    #   H  = payload_length (2 bytes)
    #   B  = next_header (1 byte)
    #   B  = hop_limit (1 byte)
    #   16s = source address (16 bytes)
    #   16s = destination address (16 bytes)
    header = struct.pack("!IHBB16s16s",
                         vtf, payload_length, next_header,
                         hop_limit, src_addr, dst_addr)

    print(f"\n  Built IPv6 header: {len(header)} bytes")
    assert len(header) == 40, f"Header must be 40 bytes, got {len(header)}"

    # --- Parse the header back ---
    vtf_parsed, plen, nh, hlim = struct.unpack("!IHBB", header[:8])
    src_raw = header[8:24]
    dst_raw = header[24:40]

    ver = (vtf_parsed >> 28) & 0xF
    tc = (vtf_parsed >> 20) & 0xFF
    fl = vtf_parsed & 0xFFFFF

    src_str = socket.inet_ntop(socket.AF_INET6, src_raw)
    dst_str = socket.inet_ntop(socket.AF_INET6, dst_raw)

    # Next header lookup table
    nh_names = {
        0: "Hop-by-Hop Options", 6: "TCP", 17: "UDP",
        43: "Routing", 44: "Fragment", 50: "ESP",
        51: "AH", 58: "ICMPv6", 59: "No Next Header",
        60: "Destination Options",
    }

    print(f"\n  Parsed IPv6 Header Fields:")
    print(f"    Version:          {ver}")
    print(f"    Traffic Class:    0x{tc:02X} (DSCP={tc >> 2}, ECN={tc & 0x3})")
    print(f"    Flow Label:       0x{fl:05X} ({fl})")
    print(f"    Payload Length:   {plen} bytes")
    print(f"    Next Header:      {nh} ({nh_names.get(nh, 'Unknown')})")
    print(f"    Hop Limit:        {hlim}")
    print(f"    Source:           {src_str}")
    print(f"    Destination:      {dst_str}")

    # Show raw hex dump of the header
    print(f"\n  Raw header (hex):")
    for i in range(0, 40, 16):
        chunk = header[i:i+16]
        hex_str = ' '.join(f'{b:02X}' for b in chunk)
        print(f"    Offset {i:2d}: {hex_str}")

    return header


# =============================================================================
# DEMO 2: IPv6 Address Formatting, Compression, and Expansion
# =============================================================================

def demo_ipv6_address_formatting():
    """Demonstrate IPv6 address compression and expansion rules."""
    print("\n" + "=" * 65)
    print("DEMO 2: IPv6 Address Compression and Expansion")
    print("=" * 65)

    def expand_ipv6(addr):
        """Expand a compressed IPv6 address to full 39-character form."""
        # Handle :: expansion
        if "::" in addr:
            # Split on :: to get left and right parts
            left, right = addr.split("::")
            left_groups = left.split(":") if left else []
            right_groups = right.split(":") if right else []
            # Calculate how many zero groups to insert
            missing = 8 - len(left_groups) - len(right_groups)
            all_groups = left_groups + ["0"] * missing + right_groups
        else:
            all_groups = addr.split(":")

        # Pad each group to 4 hex digits
        return ":".join(g.zfill(4) for g in all_groups)

    def compress_ipv6(full_addr):
        """Compress a full IPv6 address using :: and leading-zero rules."""
        groups = full_addr.split(":")

        # Step 1: Remove leading zeros from each group
        stripped = [g.lstrip("0") or "0" for g in groups]

        # Step 2: Find the longest run of consecutive "0" groups
        best_start, best_len = -1, 0
        cur_start, cur_len = -1, 0
        for i, g in enumerate(stripped):
            if g == "0":
                if cur_len == 0:
                    cur_start = i
                cur_len += 1
                if cur_len > best_len:
                    best_start, best_len = cur_start, cur_len
            else:
                cur_len = 0

        # Step 3: Replace the longest zero run with ::
        if best_len >= 2:
            left = ":".join(stripped[:best_start])
            right = ":".join(stripped[best_start + best_len:])
            compressed = left + "::" + right
            # Clean up edge cases (leading/trailing ::)
            if compressed.startswith(":::"):
                compressed = "::" + compressed[3:]
            if compressed.endswith(":::"):
                compressed = compressed[:-3] + "::"
        else:
            compressed = ":".join(stripped)

        return compressed

    # Test cases: (compressed_input, expected_full)
    test_addresses = [
        ("2001:db8::1",                "2001:0db8:0000:0000:0000:0000:0000:0001"),
        ("fe80::1",                    "fe80:0000:0000:0000:0000:0000:0000:0001"),
        ("::1",                        "0000:0000:0000:0000:0000:0000:0000:0001"),
        ("::",                         "0000:0000:0000:0000:0000:0000:0000:0000"),
        ("2001:db8:85a3::8a2e:370:7334",
         "2001:0db8:85a3:0000:0000:8a2e:0370:7334"),
        ("ff02::1",                    "ff02:0000:0000:0000:0000:0000:0000:0001"),
    ]

    print(f"\n  {'Compressed':<35s}  {'Expanded':<39s}  Re-compressed")
    print(f"  {'-'*35}  {'-'*39}  {'-'*35}")

    for compressed_input, expected_full in test_addresses:
        expanded = expand_ipv6(compressed_input)
        re_compressed = compress_ipv6(expanded)

        match = "OK" if expanded == expected_full else "MISMATCH"
        print(f"  {compressed_input:<35s}  {expanded}  {re_compressed}")

    # Show address type classification
    print(f"\n  Address Type Classification:")
    classify_addrs = [
        ("::1", "Loopback"),
        ("::", "Unspecified"),
        ("fe80::1", "Link-Local"),
        ("fc00::1", "Unique Local"),
        ("2001:db8::1", "Global Unicast (documentation)"),
        ("ff02::1", "Multicast (link-local, all-nodes)"),
        ("ff02::2", "Multicast (link-local, all-routers)"),
    ]

    for addr, desc in classify_addrs:
        # Determine type from prefix
        expanded = expand_ipv6(addr)
        first_word = int(expanded.split(":")[0], 16)
        if expanded == "0000:0000:0000:0000:0000:0000:0000:0001":
            addr_type = "Loopback"
        elif expanded == "0000:0000:0000:0000:0000:0000:0000:0000":
            addr_type = "Unspecified"
        elif first_word & 0xFFC0 == 0xFE80:
            addr_type = "Link-Local"
        elif first_word & 0xFE00 == 0xFC00:
            addr_type = "Unique Local"
        elif first_word & 0xFF00 == 0xFF00:
            addr_type = "Multicast"
        elif first_word & 0xE000 == 0x2000:
            addr_type = "Global Unicast"
        else:
            addr_type = "Other"
        print(f"    {addr:<20s} -> {addr_type:<20s} ({desc})")


# =============================================================================
# DEMO 3: NDP Simulation (Neighbor Solicitation / Advertisement)
# =============================================================================

def demo_ndp_simulation():
    """Simulate NDP neighbor resolution (NS/NA exchange)."""
    print("\n" + "=" * 65)
    print("DEMO 3: NDP Neighbor Solicitation / Advertisement Simulation")
    print("=" * 65)

    # ICMPv6 NDP message types
    ICMPV6_NS = 135  # Neighbor Solicitation
    ICMPV6_NA = 136  # Neighbor Advertisement

    def solicited_node_multicast(ipv6_addr_bytes):
        """Compute the solicited-node multicast address for an IPv6 address.
        Format: ff02::1:ffXX:XXXX where XX:XXXX are the last 24 bits."""
        last_3 = ipv6_addr_bytes[-3:]  # last 24 bits of the address
        # ff02::1:ff00:0000 + last 24 bits
        prefix = bytes([0xFF, 0x02, 0, 0, 0, 0, 0, 0,
                        0, 0, 0, 0x01, 0xFF])
        return prefix + last_3

    def build_ns_message(src_ip, target_ip, src_mac):
        """Build an ICMPv6 Neighbor Solicitation message.
        Simplified: type(1) + code(1) + checksum(2) + reserved(4) + target(16)
        + option: type(1) + length(1) + MAC(6)"""
        ns = struct.pack("!BBHI16s",
                         ICMPV6_NS,   # type
                         0,            # code
                         0,            # checksum (would be computed over pseudo-header)
                         0,            # reserved
                         target_ip)    # target address

        # Source Link-Layer Address option (type=1, length=1 unit of 8 bytes)
        option = struct.pack("!BB6s", 1, 1, src_mac)
        return ns + option

    def build_na_message(target_ip, target_mac, solicited=True):
        """Build an ICMPv6 Neighbor Advertisement message.
        Flags: Router(R), Solicited(S), Override(O) in bits 31-29 of flags field."""
        flags = 0
        if solicited:
            flags |= 0x40000000  # S flag
        flags |= 0x20000000      # O flag (Override)

        na = struct.pack("!BBHI16s",
                         ICMPV6_NA,   # type
                         0,            # code
                         0,            # checksum
                         flags,        # R/S/O flags
                         target_ip)    # target address

        # Target Link-Layer Address option (type=2, length=1 unit of 8 bytes)
        option = struct.pack("!BB6s", 2, 1, target_mac)
        return na + option

    # Simulate neighbor discovery between two hosts
    host_a_ip = socket.inet_pton(socket.AF_INET6, "2001:db8::1")
    host_a_mac = bytes([0x00, 0x1A, 0x2B, 0x3C, 0x4D, 0x5E])
    host_b_ip = socket.inet_pton(socket.AF_INET6, "2001:db8::2")
    host_b_mac = bytes([0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF])

    print(f"\n  Host A: 2001:db8::1  MAC={':'.join(f'{b:02X}' for b in host_a_mac)}")
    print(f"  Host B: 2001:db8::2  MAC={':'.join(f'{b:02X}' for b in host_b_mac)}")
    print(f"\n  Host A wants to discover Host B's MAC address...\n")

    # Step 1: Compute solicited-node multicast address for target
    snm = solicited_node_multicast(host_b_ip)
    snm_str = socket.inet_ntop(socket.AF_INET6, snm)
    print(f"  Step 1: Compute solicited-node multicast for 2001:db8::2")
    print(f"          Last 24 bits of target: {host_b_ip[-3:].hex()}")
    print(f"          Solicited-node address: {snm_str}")

    # Step 2: Host A sends NS
    ns_msg = build_ns_message(host_a_ip, host_b_ip, host_a_mac)
    print(f"\n  Step 2: Host A sends Neighbor Solicitation")
    print(f"          ICMPv6 Type:    {ns_msg[0]} (Neighbor Solicitation)")
    print(f"          Target Address: 2001:db8::2")
    print(f"          Source MAC opt: {':'.join(f'{b:02X}' for b in host_a_mac)}")
    print(f"          Destination:    {snm_str} (multicast)")
    print(f"          Message size:   {len(ns_msg)} bytes")

    # Step 3: Host B responds with NA
    na_msg = build_na_message(host_b_ip, host_b_mac, solicited=True)
    flags_val = struct.unpack("!I", na_msg[4:8])[0]
    r_flag = (flags_val >> 31) & 1
    s_flag = (flags_val >> 30) & 1
    o_flag = (flags_val >> 29) & 1
    print(f"\n  Step 3: Host B sends Neighbor Advertisement")
    print(f"          ICMPv6 Type:    {na_msg[0]} (Neighbor Advertisement)")
    print(f"          Flags:          R={r_flag} S={s_flag} O={o_flag}")
    print(f"          Target Address: 2001:db8::2")
    print(f"          Target MAC opt: {':'.join(f'{b:02X}' for b in host_b_mac)}")
    print(f"          Destination:    2001:db8::1 (unicast reply)")
    print(f"          Message size:   {len(na_msg)} bytes")

    # Step 4: Host A updates neighbor cache
    print(f"\n  Step 4: Host A updates neighbor cache")
    print(f"          2001:db8::2 -> {':'.join(f'{b:02X}' for b in host_b_mac)} [REACHABLE]")
    print(f"\n  Compare with ARP: NDP uses multicast (only matching hosts process)")
    print(f"  instead of broadcast (all hosts process). This reduces CPU load on")
    print(f"  busy trading network segments.")


# =============================================================================
# DEMO 4: IPv4 vs IPv6 Header Comparison (Side by Side)
# =============================================================================

def demo_ipv4_vs_ipv6_comparison():
    """Build both IPv4 and IPv6 headers and compare field by field."""
    print("\n" + "=" * 65)
    print("DEMO 4: IPv4 vs IPv6 Header Comparison")
    print("=" * 65)

    # --- Build an IPv4 header (20 bytes, no options) ---
    ipv4_ver_ihl = (4 << 4) | 5     # version=4, IHL=5 (20 bytes)
    ipv4_dscp_ecn = 0x00             # best effort
    ipv4_total_len = 60              # header(20) + payload(40)
    ipv4_ident = 0x1234              # identification
    ipv4_flags_frag = 0x4000         # Don't Fragment, offset=0
    ipv4_ttl = 64
    ipv4_proto = 6                   # TCP
    ipv4_checksum = 0                # placeholder
    ipv4_src = socket.inet_aton("192.168.1.1")
    ipv4_dst = socket.inet_aton("192.168.1.2")

    ipv4_header = struct.pack("!BBHHHBBH4s4s",
                              ipv4_ver_ihl, ipv4_dscp_ecn, ipv4_total_len,
                              ipv4_ident, ipv4_flags_frag,
                              ipv4_ttl, ipv4_proto, ipv4_checksum,
                              ipv4_src, ipv4_dst)

    # Compute IPv4 header checksum
    words = struct.unpack("!10H", ipv4_header)
    checksum = sum(words)
    checksum = (checksum >> 16) + (checksum & 0xFFFF)
    checksum = (checksum >> 16) + (checksum & 0xFFFF)
    checksum = ~checksum & 0xFFFF

    # Repack with correct checksum
    ipv4_header = struct.pack("!BBHHHBBH4s4s",
                              ipv4_ver_ihl, ipv4_dscp_ecn, ipv4_total_len,
                              ipv4_ident, ipv4_flags_frag,
                              ipv4_ttl, ipv4_proto, checksum,
                              ipv4_src, ipv4_dst)

    # --- Build an IPv6 header (40 bytes) ---
    ipv6_vtf = (6 << 28) | (0 << 20) | 0x00000
    ipv6_payload_len = 40
    ipv6_next_header = 6             # TCP
    ipv6_hop_limit = 64
    ipv6_src = socket.inet_pton(socket.AF_INET6, "2001:db8::1")
    ipv6_dst = socket.inet_pton(socket.AF_INET6, "2001:db8::2")

    ipv6_header = struct.pack("!IHBB16s16s",
                              ipv6_vtf, ipv6_payload_len,
                              ipv6_next_header, ipv6_hop_limit,
                              ipv6_src, ipv6_dst)

    # --- Side-by-side comparison ---
    print(f"""
    IPv4 Header                         IPv6 Header
    ===========                         ===========
    Size: {len(ipv4_header)} bytes (min, no options)      Size: {len(ipv6_header)} bytes (always)
    Fields: 12-13 (with options)        Fields: 8 (always)

    Field-by-Field:
    +--------------------------+---+---------------------------+
    | IPv4                     |   | IPv6                      |
    +--------------------------+---+---------------------------+
    | Version: 4               | = | Version: 6                |
    | IHL: 5 (20 bytes)        | X | (removed, always 40)      |
    | DSCP/ECN: 0x00           | ~ | Traffic Class: 0x00       |
    | Total Length: {ipv4_total_len:<5d}       | ~ | Payload Length: {ipv6_payload_len:<5d}      |
    | Identification: 0x{ipv4_ident:04X}    | X | (removed, no router frag) |
    | Flags: DF=1, MF=0        | X | (removed, no router frag) |
    | Fragment Offset: 0       | X | (extension header if any) |
    | TTL: {ipv4_ttl:<3d}                 | = | Hop Limit: {ipv6_hop_limit:<3d}             |
    | Protocol: {ipv4_proto} (TCP)         | = | Next Header: {ipv6_next_header} (TCP)       |
    | Header Checksum: 0x{checksum:04X}  | X | (removed entirely)       |
    | Src: 192.168.1.1         | ~ | Src: 2001:db8::1          |
    |   (4 bytes)              |   |   (16 bytes)              |
    | Dst: 192.168.1.2         | ~ | Dst: 2001:db8::2          |
    |   (4 bytes)              |   |   (16 bytes)              |
    | Options: variable        | X | (extension headers)       |
    | ---                      | + | Flow Label: 0x00000 (NEW) |
    +--------------------------+---+---------------------------+
    Legend: = same concept  ~ similar  X removed  + new in IPv6
    """)

    # Performance comparison
    print("  Performance Implications:")
    print(f"    IPv4: Router must recompute checksum at every hop (TTL changes)")
    print(f"    IPv6: No checksum -- router only decrements hop limit")
    print(f"    IPv4: Must parse IHL to find payload offset (variable)")
    print(f"    IPv6: Payload always starts at offset 40 (fixed)")
    print(f"    IPv4: May need to fragment (adds overhead + reassembly)")
    print(f"    IPv6: Never fragments at router (source handles it)")

    # Raw hex comparison
    print(f"\n  Raw IPv4 header ({len(ipv4_header)} bytes):")
    print(f"    {ipv4_header.hex(' ')}")
    print(f"\n  Raw IPv6 header ({len(ipv6_header)} bytes):")
    for i in range(0, 40, 20):
        chunk = ipv6_header[i:i+20]
        print(f"    {chunk.hex(' ')}")


# =============================================================================
# DEMO 5: Link-Local Address from MAC (EUI-64 Process)
# =============================================================================

def demo_eui64_link_local():
    """Generate an IPv6 link-local address from a MAC address using EUI-64."""
    print("\n" + "=" * 65)
    print("DEMO 5: EUI-64 Link-Local Address Generation from MAC")
    print("=" * 65)

    def mac_to_eui64(mac_bytes):
        """Convert a 6-byte MAC address to an 8-byte EUI-64 interface ID.

        Process:
            1. Split the MAC into two 3-byte halves
            2. Insert FF:FE in the middle
            3. Flip the Universal/Local (U/L) bit (bit 1 of first byte)
        """
        # Step 1: Split into OUI (first 3) and NIC (last 3)
        oui = mac_bytes[:3]
        nic = mac_bytes[3:]

        # Step 2: Insert FF:FE between halves
        eui64 = oui + bytes([0xFF, 0xFE]) + nic

        # Step 3: Flip the U/L bit (bit 1 of byte 0)
        #   0 -> 1 (globally unique becomes local in EUI-64 context)
        #   This is XOR with 0x02
        modified = bytearray(eui64)
        modified[0] ^= 0x02

        return bytes(modified)

    def eui64_to_link_local(eui64):
        """Create a link-local address from an EUI-64 interface ID."""
        # fe80:0000:0000:0000: + 8-byte EUI-64
        prefix = bytes([0xFE, 0x80, 0, 0, 0, 0, 0, 0])
        return prefix + eui64

    # Test with several MAC addresses
    test_macs = [
        bytes([0x00, 0x1A, 0x2B, 0x3C, 0x4D, 0x5E]),
        bytes([0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF]),
        bytes([0x08, 0x00, 0x27, 0x12, 0x34, 0x56]),  # VirtualBox OUI
        bytes([0x52, 0x54, 0x00, 0xAB, 0xCD, 0xEF]),  # QEMU/KVM
    ]

    for mac in test_macs:
        mac_str = ":".join(f"{b:02X}" for b in mac)

        # Step-by-step EUI-64 generation
        oui = mac[:3]
        nic = mac[3:]
        with_fffe = oui + bytes([0xFF, 0xFE]) + nic
        eui64 = mac_to_eui64(mac)
        link_local_bytes = eui64_to_link_local(eui64)
        link_local_str = socket.inet_ntop(socket.AF_INET6, link_local_bytes)

        print(f"\n  MAC Address:      {mac_str}")
        print(f"  Step 1 - Split:   {':'.join(f'{b:02X}' for b in oui)}"
              f" | {':'.join(f'{b:02X}' for b in nic)}")
        print(f"  Step 2 - Insert:  {':'.join(f'{b:02X}' for b in with_fffe)}"
              f"  (FF:FE inserted)")
        print(f"  Step 3 - Flip:    byte 0: {mac[0]:02X} -> {eui64[0]:02X}"
              f"  (bit 1: {(mac[0] >> 1) & 1} -> {(eui64[0] >> 1) & 1})")
        print(f"  EUI-64 ID:        {':'.join(f'{b:02X}' for b in eui64)}")
        print(f"  Link-Local:       {link_local_str}")

    # Show the EUI-64 process as ASCII diagram
    print(f"""
  EUI-64 Address Generation Process:

    MAC (48 bits):
    +--------+--------+--------+--------+--------+--------+
    | OUI-0  | OUI-1  | OUI-2  | NIC-0  | NIC-1  | NIC-2  |
    +--------+--------+--------+--------+--------+--------+
        |         |         |                |         |         |
        v         v         v                v         v         v
    +--------+--------+--------+--------+--------+--------+--------+--------+
    |OUI-0*  | OUI-1  | OUI-2  |  0xFF  |  0xFE  | NIC-0  | NIC-1  | NIC-2  |
    +--------+--------+--------+--------+--------+--------+--------+--------+
    * = U/L bit (bit 1) flipped                   EUI-64 (64 bits)

    Link-Local Address (128 bits):
    +--------+--------+--------+--------+--------+--------+--------+--------+
    | fe80   | 0000   | 0000   | 0000   | EUI-64 Interface Identifier      |
    +--------+--------+--------+--------+--------+--------+--------+--------+
      64-bit prefix (link-local)          64-bit interface ID (from MAC)
    """)


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 65)
    print("  DAY 22: IPv6 -- NEXT GENERATION INTERNET PROTOCOL")
    print("=" * 65 + "\n")

    demo_ipv6_header()
    demo_ipv6_address_formatting()
    demo_ndp_simulation()
    demo_ipv4_vs_ipv6_comparison()
    demo_eui64_link_local()

    print("\n" + "=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. IPv6 addresses are 128 bits (8 groups of 4 hex digits). The ::
       shorthand compresses one consecutive run of zero groups. Know the
       common prefixes: fe80::/10 (link-local), ff00::/8 (multicast),
       2000::/3 (global unicast), ::1 (loopback).

    2. The IPv6 header is ALWAYS 40 bytes with exactly 8 fields. No
       checksum, no IHL, no fragmentation fields. This fixed size
       enables faster hardware parsing -- critical for line-rate
       forwarding in switches and FPGA-based NIC processing in HFT.

    3. Extension headers replace IPv4 options. They chain via the Next
       Header field and are only processed by their intended consumer.
       Most packets have zero extension headers, keeping the fast path
       efficient.

    4. NDP replaces ARP with ICMPv6-based neighbor discovery. It uses
       solicited-node multicast instead of broadcast, dramatically
       reducing the interrupt load on non-target hosts. Know the
       message types: RS(133), RA(134), NS(135), NA(136).

    5. SLAAC enables address auto-configuration without DHCP. EUI-64
       generates the interface ID from the MAC address by inserting
       FF:FE and flipping the U/L bit. Privacy extensions (RFC 4941)
       generate random IDs instead.

    6. Flow labels (20 bits) let routers classify traffic without deep
       packet inspection -- useful for ECMP hashing and QoS in trading
       networks. Combined with the simplified header, IPv6 offers
       measurable forwarding latency improvements for HFT workloads.

    7. Transition strategies: dual-stack (preferred for HFT -- no
       encapsulation overhead), tunneling (adds latency), and NAT64
       translation (adds state). Know the trade-offs for interviews.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 8200 — Internet Protocol, Version 6 (IPv6) Specification — the
#   fixed 40-byte header, flow label, and extension-header chain —
#   https://www.rfc-editor.org/rfc/rfc8200
# - RFC 4861 — Neighbor Discovery for IPv6 — how NDP replaces ARP using
#   ICMPv6 Neighbor Solicitation/Advertisement and Router Discovery —
#   https://www.rfc-editor.org/rfc/rfc4861
# - RFC 4862 — IPv6 Stateless Address Autoconfiguration (SLAAC) — how a
#   host forms an address from a prefix and does duplicate detection —
#   https://www.rfc-editor.org/rfc/rfc4862
# =============================================================================
