"""
Exercise Day 22: IPv6
=====================

Computer Networks for HFT -- Phase 3 IP Routing

Quiz Questions:

    1. How many bits are in an IPv6 address?
       (a) 64
       (b) 96
       (c) 128
       (d) 256

    2. Which field is present in IPv4 but removed from the IPv6 header
       to reduce per-hop processing overhead?
       (a) Source address
       (b) Next header
       (c) Header checksum
       (d) Hop limit

    3. What protocol replaces ARP in IPv6 for neighbor discovery?
       (a) IGMP
       (b) NDP (Neighbor Discovery Protocol, ICMPv6)
       (c) RARP
       (d) DHCP

    4. What is the purpose of the 20-bit Flow Label field in the IPv6
       header?
       (a) Fragmentation identification
       (b) Quality of Service class selection
       (c) Allowing routers to identify packets belonging to the same
           flow for consistent ECMP hashing without deep packet inspection
       (d) Encryption key negotiation

    5. Which statement about IPv6 extension headers is true?
       (a) Every IPv6 packet must carry at least one extension header
       (b) Extension headers are processed by every router along the path
       (c) Extension headers form a chain via the Next Header field, and
           only the Hop-by-Hop Options header is examined by every router
       (d) Extension headers replace the IPv6 fixed header on
           retransmission

    Answers: 1-c, 2-c, 3-b, 4-c, 5-c
"""

import struct
import socket
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# Quiz data (machine-readable)
# =============================================================================

QUIZ = [
    {
        "question": (
            "How many bits are in an IPv6 address?"
        ),
        "options": ["64", "96", "128", "256"],
        "answer": "c",
        "explanation": (
            "IPv6 addresses are 128 bits (16 bytes) long, compared to "
            "32 bits for IPv4. This provides approximately 3.4 x 10^38 "
            "unique addresses."
        ),
    },
    {
        "question": (
            "Which field is present in IPv4 but removed from the IPv6 "
            "header to reduce per-hop processing overhead?"
        ),
        "options": [
            "Source address",
            "Next header",
            "Header checksum",
            "Hop limit",
        ],
        "answer": "c",
        "explanation": (
            "IPv6 removes the header checksum field. Upper-layer protocols "
            "(TCP, UDP) already have their own checksums, and eliminating "
            "the per-hop checksum recalculation reduces router processing "
            "latency -- important in HFT network paths."
        ),
    },
    {
        "question": (
            "What protocol replaces ARP in IPv6 for neighbor discovery?"
        ),
        "options": [
            "IGMP",
            "NDP (Neighbor Discovery Protocol, ICMPv6)",
            "RARP",
            "DHCP",
        ],
        "answer": "b",
        "explanation": (
            "Neighbor Discovery Protocol (NDP), defined in RFC 4861 and "
            "operating over ICMPv6, replaces ARP. It uses Neighbor "
            "Solicitation and Neighbor Advertisement messages instead "
            "of ARP broadcast requests."
        ),
    },
    {
        "question": (
            "What is the purpose of the 20-bit Flow Label field in the "
            "IPv6 header?"
        ),
        "options": [
            "Fragmentation identification",
            "Quality of Service class selection",
            "Allowing routers to identify packets belonging to the same "
            "flow for consistent ECMP hashing without deep packet inspection",
            "Encryption key negotiation",
        ],
        "answer": "c",
        "explanation": (
            "The Flow Label lets routers do ECMP (Equal-Cost Multi-Path) "
            "hashing on the fixed header alone without inspecting transport "
            "layer ports. In HFT, this ensures that packets of the same "
            "trading session take a consistent path, reducing reordering "
            "and jitter."
        ),
    },
    {
        "question": (
            "Which statement about IPv6 extension headers is true?"
        ),
        "options": [
            "Every IPv6 packet must carry at least one extension header",
            "Extension headers are processed by every router along the path",
            "Extension headers form a chain via the Next Header field, and "
            "only the Hop-by-Hop Options header is examined by every router",
            "Extension headers replace the IPv6 fixed header on retransmission",
        ],
        "answer": "c",
        "explanation": (
            "Extension headers are chained using the Next Header field. "
            "Only the Hop-by-Hop Options header (Next Header value 0) must "
            "be processed by every router; all other extension headers are "
            "processed only by the destination node."
        ),
    },
]


# =============================================================================
# Exercise 1: Compress and Expand IPv6 Addresses
# =============================================================================

def exercise_1_compress_ipv6(full_address: str) -> str:
    """
    Compress a fully-expanded IPv6 address string.

    Input:  A full 39-character IPv6 address with 8 colon-separated
            groups of 4 hex digits each.
            Example: "2001:0db8:0000:0000:0000:0000:0000:0001"

    Rules:
        1. Remove leading zeros from each group (but keep at least one
           digit per group): "0db8" -> "db8", "0000" -> "0"
        2. Replace the LONGEST consecutive run of all-zero groups with
           "::" (use the leftmost run if there is a tie).
        3. The "::" substitution may only be used once.

    Return the compressed string.
        Example: "2001:db8::1"
    """
    # TODO: Implement this function
    pass


def exercise_1_expand_ipv6(compressed: str) -> str:
    """
    Expand a compressed IPv6 address back to the full 39-character form.

    Input:  A valid compressed IPv6 address (may contain "::").
    Output: 8 groups of 4 hex digits separated by colons, all lowercase.
            Example: "2001:0db8:0000:0000:0000:0000:0000:0001"
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Parse IPv6 Header
# =============================================================================

def exercise_2_parse_ipv6_header(header_bytes: bytes) -> dict:
    """
    Parse a 40-byte IPv6 fixed header and return its fields.

    IPv6 Header Layout (40 bytes):
        Bytes 0-3:   Version (4 bits) | Traffic Class (8 bits) |
                     Flow Label (20 bits)
        Bytes 4-5:   Payload Length (16 bits, unsigned)
        Byte  6:     Next Header (8 bits)
        Byte  7:     Hop Limit (8 bits)
        Bytes 8-23:  Source Address (128 bits)
        Bytes 24-39: Destination Address (128 bits)

    Return a dict with keys:
        "version":        int   (should be 6)
        "traffic_class":  int   (0-255)
        "flow_label":     int   (0-1048575, i.e., 20-bit value)
        "payload_length": int
        "next_header":    int   (protocol number, e.g., 6=TCP, 17=UDP, 58=ICMPv6)
        "hop_limit":      int
        "src":            str   (full expanded IPv6 address, lowercase)
        "dst":            str   (full expanded IPv6 address, lowercase)

    Raise ValueError if header_bytes is not exactly 40 bytes.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: EUI-64 Interface ID and Link-Local Address
# =============================================================================

def exercise_3_mac_to_eui64(mac_address: str) -> str:
    """
    Generate a Modified EUI-64 interface identifier from a 48-bit MAC address
    and return the corresponding link-local IPv6 address.

    Steps:
        1. Parse the MAC address (format "AA:BB:CC:DD:EE:FF" or
           "AA-BB-CC-DD-EE-FF", case-insensitive).
        2. Split into OUI (first 3 bytes) and NIC (last 3 bytes).
        3. Insert 0xFF, 0xFE between OUI and NIC to form 8 bytes.
        4. Flip the 7th bit (Universal/Local bit) of the first byte.
           (Bit 1 of the first byte, counting from the LSB as bit 0.)
        5. Format the 8-byte result as 4 colon-separated 16-bit hex groups.
        6. Form the link-local address: fe80::<interface_id_groups>

    Return the full link-local address in compressed form.

    Example:
        MAC "00:1A:2B:3C:4D:5E"
        -> EUI-64 bytes: 02:1A:2B:FF:FE:3C:4D:5E
        -> Link-local: "fe80::21a:2bff:fe3c:4d5e"
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: Compare IPv4 and IPv6 Headers
# =============================================================================

def exercise_4_compare_headers(ipv4_header: bytes, ipv6_header: bytes) -> dict:
    """
    Parse both an IPv4 header (minimum 20 bytes) and an IPv6 header
    (exactly 40 bytes) and return a comparison dictionary.

    IPv4 header parsing (first 20 bytes, no options):
        Byte 0:      Version (high nibble) | IHL (low nibble, in 32-bit words)
        Byte 1:      DSCP (6 bits) | ECN (2 bits)  [Type of Service]
        Bytes 2-3:   Total Length
        Bytes 4-5:   Identification
        Bytes 6-7:   Flags (3 bits) | Fragment Offset (13 bits)
        Byte 8:      TTL
        Byte 9:      Protocol
        Bytes 10-11: Header Checksum
        Bytes 12-15: Source IP
        Bytes 16-19: Destination IP

    Return a dict with:
        "v4_version":          int
        "v6_version":          int
        "v4_header_length":    int  (IHL * 4, in bytes)
        "v6_header_length":    int  (always 40)
        "v4_ttl":              int
        "v6_hop_limit":        int
        "v4_protocol":         int
        "v6_next_header":      int
        "v4_has_checksum":     bool (True)
        "v6_has_checksum":     bool (False)
        "v4_src":              str  (dotted-decimal)
        "v6_src":              str  (full expanded IPv6)
        "v4_dst":              str  (dotted-decimal)
        "v6_dst":              str  (full expanded IPv6)
        "v4_total_length":     int
        "v6_payload_length":   int

    Raise ValueError if ipv4_header is less than 20 bytes or
    ipv6_header is not exactly 40 bytes.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: NDP Neighbor Solicitation Message
# =============================================================================

def exercise_5_build_neighbor_solicitation(
    target_ipv6: str,
    source_mac: str,
) -> bytes:
    """
    Construct an ICMPv6 Neighbor Solicitation message with a Source
    Link-Layer Address option.

    Neighbor Solicitation (RFC 4861, type 135):
        Byte 0:      Type = 135
        Byte 1:      Code = 0
        Bytes 2-3:   Checksum (set to 0x0000; real checksum requires the
                     pseudo-header which is outside this exercise's scope)
        Bytes 4-7:   Reserved = 0x00000000
        Bytes 8-23:  Target Address (128-bit IPv6 address)

    Source Link-Layer Address Option (type 1):
        Byte 0:      Type = 1
        Byte 1:      Length = 1 (in units of 8 bytes)
        Bytes 2-7:   Link-Layer Address (6-byte MAC)

    Total message: 24 bytes (NS) + 8 bytes (option) = 32 bytes.

    Parameters:
        target_ipv6: Fully expanded or compressed IPv6 address string
                     for the target (the address being queried).
        source_mac:  MAC address string "AA:BB:CC:DD:EE:FF".

    Return the 32-byte Neighbor Solicitation message as bytes.

    Note: The option is padded to 8 bytes (6-byte MAC + 2-byte header
    = 8 bytes, which matches Length=1 unit of 8 bytes).
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_compress_ipv6(full_address: str) -> str:
    """Solution for Exercise 1 (compress)."""
    groups = full_address.lower().split(":")
    # Strip leading zeros from each group
    stripped = [g.lstrip("0") or "0" for g in groups]

    # Find the longest run of consecutive "0" groups
    best_start = -1
    best_len = 0
    cur_start = -1
    cur_len = 0
    for i, g in enumerate(stripped):
        if g == "0":
            if cur_start == -1:
                cur_start = i
                cur_len = 1
            else:
                cur_len += 1
            if cur_len > best_len:
                best_start = cur_start
                best_len = cur_len
        else:
            cur_start = -1
            cur_len = 0

    if best_len < 2:
        # No benefit from :: substitution (need at least 2 consecutive zero groups)
        return ":".join(stripped)

    before = stripped[:best_start]
    after = stripped[best_start + best_len:]
    if not before and not after:
        return "::"
    if not before:
        return "::" + ":".join(after)
    if not after:
        return ":".join(before) + "::"
    return ":".join(before) + "::" + ":".join(after)


def solution_1_expand_ipv6(compressed: str) -> str:
    """Solution for Exercise 1 (expand)."""
    if "::" in compressed:
        left, right = compressed.split("::")
        left_groups = left.split(":") if left else []
        right_groups = right.split(":") if right else []
        missing = 8 - len(left_groups) - len(right_groups)
        groups = left_groups + ["0"] * missing + right_groups
    else:
        groups = compressed.split(":")

    return ":".join(g.lower().zfill(4) for g in groups)


def _format_ipv6_from_bytes(addr_bytes: bytes) -> str:
    """Helper: convert 16 raw bytes to a full expanded IPv6 string."""
    groups = []
    for i in range(0, 16, 2):
        groups.append("{:04x}".format(struct.unpack("!H", addr_bytes[i:i+2])[0]))
    return ":".join(groups)


def solution_2_parse_ipv6_header(header_bytes: bytes) -> dict:
    """Solution for Exercise 2."""
    if len(header_bytes) != 40:
        raise ValueError(
            "IPv6 header must be exactly 40 bytes, got {}".format(
                len(header_bytes)
            )
        )

    # First 4 bytes: version(4) | traffic_class(8) | flow_label(20)
    vtf = struct.unpack("!I", header_bytes[0:4])[0]
    version = (vtf >> 28) & 0xF
    traffic_class = (vtf >> 20) & 0xFF
    flow_label = vtf & 0xFFFFF

    payload_length = struct.unpack("!H", header_bytes[4:6])[0]
    next_header = header_bytes[6]
    hop_limit = header_bytes[7]

    src = _format_ipv6_from_bytes(header_bytes[8:24])
    dst = _format_ipv6_from_bytes(header_bytes[24:40])

    return {
        "version": version,
        "traffic_class": traffic_class,
        "flow_label": flow_label,
        "payload_length": payload_length,
        "next_header": next_header,
        "hop_limit": hop_limit,
        "src": src,
        "dst": dst,
    }


def solution_3_mac_to_eui64(mac_address: str) -> str:
    """Solution for Exercise 3."""
    mac_address = mac_address.replace("-", ":")
    octets = [int(x, 16) for x in mac_address.split(":")]
    if len(octets) != 6:
        raise ValueError("MAC address must have 6 octets")

    # Insert FF:FE in the middle
    eui64 = octets[:3] + [0xFF, 0xFE] + octets[3:]

    # Flip the 7th bit (Universal/Local bit) of the first byte
    eui64[0] ^= 0x02

    # Build interface ID as 4 groups of 16-bit hex
    iid_groups = []
    for i in range(0, 8, 2):
        val = (eui64[i] << 8) | eui64[i + 1]
        iid_groups.append("{:x}".format(val))

    # Form link-local address fe80::<iid>
    compressed = "fe80::" + ":".join(iid_groups)
    return compressed


def solution_4_compare_headers(ipv4_header: bytes, ipv6_header: bytes) -> dict:
    """Solution for Exercise 4."""
    if len(ipv4_header) < 20:
        raise ValueError(
            "IPv4 header must be at least 20 bytes, got {}".format(
                len(ipv4_header)
            )
        )
    if len(ipv6_header) != 40:
        raise ValueError(
            "IPv6 header must be exactly 40 bytes, got {}".format(
                len(ipv6_header)
            )
        )

    # Parse IPv4
    v4_ver_ihl = ipv4_header[0]
    v4_version = (v4_ver_ihl >> 4) & 0xF
    v4_ihl = v4_ver_ihl & 0xF
    v4_header_length = v4_ihl * 4
    v4_total_length = struct.unpack("!H", ipv4_header[2:4])[0]
    v4_ttl = ipv4_header[8]
    v4_protocol = ipv4_header[9]
    v4_src_bytes = ipv4_header[12:16]
    v4_dst_bytes = ipv4_header[16:20]
    v4_src = socket.inet_ntoa(v4_src_bytes)
    v4_dst = socket.inet_ntoa(v4_dst_bytes)

    # Parse IPv6
    v6_parsed = solution_2_parse_ipv6_header(ipv6_header)

    return {
        "v4_version": v4_version,
        "v6_version": v6_parsed["version"],
        "v4_header_length": v4_header_length,
        "v6_header_length": 40,
        "v4_ttl": v4_ttl,
        "v6_hop_limit": v6_parsed["hop_limit"],
        "v4_protocol": v4_protocol,
        "v6_next_header": v6_parsed["next_header"],
        "v4_has_checksum": True,
        "v6_has_checksum": False,
        "v4_src": v4_src,
        "v6_src": v6_parsed["src"],
        "v4_dst": v4_dst,
        "v6_dst": v6_parsed["dst"],
        "v4_total_length": v4_total_length,
        "v6_payload_length": v6_parsed["payload_length"],
    }


def solution_5_build_neighbor_solicitation(
    target_ipv6: str,
    source_mac: str,
) -> bytes:
    """Solution for Exercise 5."""
    # Expand the target address to get 16 raw bytes
    expanded = solution_1_expand_ipv6(target_ipv6)
    groups = expanded.split(":")
    target_bytes = b""
    for g in groups:
        target_bytes += struct.pack("!H", int(g, 16))

    # Build ICMPv6 Neighbor Solicitation header
    icmp_type = 135
    icmp_code = 0
    checksum = 0
    reserved = 0

    ns_header = struct.pack("!BBHI",
                            icmp_type, icmp_code, checksum, reserved)
    ns_msg = ns_header + target_bytes  # 8 + 16 = 24 bytes

    # Source Link-Layer Address option
    mac_octets = [int(x, 16) for x in source_mac.split(":")]
    option_type = 1
    option_length = 1  # in units of 8 bytes
    option = struct.pack("!BB", option_type, option_length) + bytes(mac_octets)
    # option is 2 + 6 = 8 bytes

    return ns_msg + option


# =============================================================================
# Self-test runner
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 22 Solutions: IPv6")
    print("=" * 60)

    # ---- Quiz ----
    print("\n--- Quiz Answers ---")
    for i, q in enumerate(QUIZ, 1):
        print("  Q{}: ({}) {}".format(
            i, q["answer"], q["explanation"][:70] + "..."
        ))

    # ---- Solution 1: Compress / Expand ----
    print("\n--- Solution 1: IPv6 Compress / Expand ---")
    test_cases = [
        "2001:0db8:0000:0000:0000:0000:0000:0001",
        "fe80:0000:0000:0000:021a:2bff:fe3c:4d5e",
        "0000:0000:0000:0000:0000:0000:0000:0001",
        "0000:0000:0000:0000:0000:0000:0000:0000",
        "2001:0db8:0001:0000:0000:0000:0000:0001",
    ]
    for addr in test_cases:
        compressed = solution_1_compress_ipv6(addr)
        expanded = solution_1_expand_ipv6(compressed)
        match = "OK" if expanded == addr.lower() else "FAIL"
        print("  {} -> {} -> {} [{}]".format(
            addr, compressed, expanded, match
        ))
        assert expanded == addr.lower(), (
            "Round-trip failed: {} != {}".format(expanded, addr.lower())
        )

    # ---- Solution 2: Parse IPv6 Header ----
    print("\n--- Solution 2: Parse IPv6 Header ---")
    # Build a test IPv6 header: version=6, tc=0, flow=0x12345,
    # payload_len=64, next_header=6 (TCP), hop_limit=64
    vtf = (6 << 28) | (0 << 20) | 0x12345
    test_hdr = struct.pack("!I", vtf)
    test_hdr += struct.pack("!HBB", 64, 6, 64)
    # Source: 2001:db8::1
    src_expanded = solution_1_expand_ipv6("2001:db8::1")
    for g in src_expanded.split(":"):
        test_hdr += struct.pack("!H", int(g, 16))
    # Destination: 2001:db8::2
    dst_expanded = solution_1_expand_ipv6("2001:db8::2")
    for g in dst_expanded.split(":"):
        test_hdr += struct.pack("!H", int(g, 16))

    parsed = solution_2_parse_ipv6_header(test_hdr)
    print("  Version:        {}".format(parsed["version"]))
    print("  Traffic Class:  {}".format(parsed["traffic_class"]))
    print("  Flow Label:     0x{:05x}".format(parsed["flow_label"]))
    print("  Payload Length: {}".format(parsed["payload_length"]))
    print("  Next Header:    {} (TCP)".format(parsed["next_header"]))
    print("  Hop Limit:      {}".format(parsed["hop_limit"]))
    print("  Src:            {}".format(parsed["src"]))
    print("  Dst:            {}".format(parsed["dst"]))
    assert parsed["version"] == 6
    assert parsed["flow_label"] == 0x12345
    assert parsed["payload_length"] == 64
    assert parsed["next_header"] == 6
    assert parsed["hop_limit"] == 64

    # ---- Solution 3: EUI-64 Link-Local ----
    print("\n--- Solution 3: EUI-64 Link-Local Address ---")
    test_macs = [
        "00:1A:2B:3C:4D:5E",
        "AA:BB:CC:DD:EE:FF",
        "02:00:00:00:00:01",
    ]
    for mac in test_macs:
        ll = solution_3_mac_to_eui64(mac)
        print("  MAC {} -> {}".format(mac, ll))
    # Verify known conversion: 00:1A:2B:3C:4D:5E
    # First byte 0x00 -> flip bit 1 -> 0x02
    # EUI-64: 02:1A:2B:FF:FE:3C:4D:5E
    # Groups: 021a : 2bff : fe3c : 4d5e
    ll = solution_3_mac_to_eui64("00:1A:2B:3C:4D:5E")
    assert "21a:2bff:fe3c:4d5e" in ll, "EUI-64 conversion mismatch: " + ll

    # ---- Solution 4: Compare Headers ----
    print("\n--- Solution 4: Compare IPv4 vs IPv6 Headers ---")
    # Build a minimal IPv4 header
    v4_ver_ihl = (4 << 4) | 5  # version=4, IHL=5
    v4_tos = 0
    v4_total_len = 60
    v4_ident = 0x1234
    v4_flags_frag = 0x4000  # Don't Fragment
    v4_ttl = 128
    v4_proto = 6  # TCP
    v4_checksum = 0
    v4_src = socket.inet_aton("10.0.0.1")
    v4_dst = socket.inet_aton("10.0.0.2")
    ipv4_hdr = struct.pack("!BBHHHBBH",
                           v4_ver_ihl, v4_tos, v4_total_len,
                           v4_ident, v4_flags_frag,
                           v4_ttl, v4_proto, v4_checksum)
    ipv4_hdr += v4_src + v4_dst

    cmp = solution_4_compare_headers(ipv4_hdr, test_hdr)
    print("  IPv4 version:       {}".format(cmp["v4_version"]))
    print("  IPv6 version:       {}".format(cmp["v6_version"]))
    print("  IPv4 header len:    {} bytes".format(cmp["v4_header_length"]))
    print("  IPv6 header len:    {} bytes".format(cmp["v6_header_length"]))
    print("  IPv4 TTL:           {}".format(cmp["v4_ttl"]))
    print("  IPv6 Hop Limit:     {}".format(cmp["v6_hop_limit"]))
    print("  IPv4 has checksum:  {}".format(cmp["v4_has_checksum"]))
    print("  IPv6 has checksum:  {}".format(cmp["v6_has_checksum"]))
    print("  IPv4 src:           {}".format(cmp["v4_src"]))
    print("  IPv6 src:           {}".format(cmp["v6_src"]))
    assert cmp["v4_version"] == 4
    assert cmp["v6_version"] == 6
    assert cmp["v4_has_checksum"] is True
    assert cmp["v6_has_checksum"] is False

    # ---- Solution 5: Neighbor Solicitation ----
    print("\n--- Solution 5: NDP Neighbor Solicitation ---")
    ns = solution_5_build_neighbor_solicitation(
        "2001:db8::1", "00:1A:2B:3C:4D:5E"
    )
    print("  NS message length:  {} bytes".format(len(ns)))
    print("  ICMPv6 Type:        {}".format(ns[0]))
    print("  ICMPv6 Code:        {}".format(ns[1]))
    print("  Option Type:        {} (Source Link-Layer Address)".format(ns[24]))
    print("  Option Length:      {} (x8 bytes)".format(ns[25]))
    print("  Source MAC in opt:  {:02x}:{:02x}:{:02x}:{:02x}:{:02x}:{:02x}".format(
        ns[26], ns[27], ns[28], ns[29], ns[30], ns[31]
    ))
    assert len(ns) == 32, "NS message must be 32 bytes"
    assert ns[0] == 135, "ICMPv6 type must be 135"
    assert ns[1] == 0, "ICMPv6 code must be 0"
    assert ns[24] == 1, "Option type must be 1"
    assert ns[25] == 1, "Option length must be 1"
    # Verify target address bytes match
    target_in_msg = ns[8:24]
    expected_target = b""
    for g in solution_1_expand_ipv6("2001:db8::1").split(":"):
        expected_target += struct.pack("!H", int(g, 16))
    assert target_in_msg == expected_target, "Target address mismatch in NS"

    print("\n" + "=" * 60)
    print("All solutions executed and verified successfully.")
    print("=" * 60)
