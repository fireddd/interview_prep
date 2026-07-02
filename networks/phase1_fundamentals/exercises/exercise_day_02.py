"""
Exercise Day 2: PDUs, Frames, Packets
=======================================

Computer Networks for HFT -- Phase 1 Fundamentals

Quiz Questions:

    1. What is the standard Maximum Transmission Unit (MTU) for Ethernet?
       (a) 576 bytes
       (b) 1500 bytes
       (c) 9000 bytes
       (d) 65535 bytes

    2. Which field in the Ethernet frame header indicates the protocol
       of the encapsulated payload (e.g., IPv4 = 0x0800)?
       (a) Preamble
       (b) Source MAC address
       (c) EtherType
       (d) Frame Check Sequence

    3. When an IP packet exceeds the MTU of the next link, what happens?
       (a) The packet is dropped silently
       (b) The packet is fragmented into smaller packets
       (c) The sender is asked to reduce the packet size via ICMP
       (d) Either (b) or (c) depending on the Don't Fragment flag

    4. Which IP header field is used to reassemble fragmented packets?
       (a) TTL
       (b) Protocol
       (c) Identification
       (d) Header Checksum

    5. In HFT systems, jumbo frames (MTU ~9000) are sometimes used on
       internal networks. What is the primary benefit?
       (a) Lower latency due to fewer interrupts per byte transferred
       (b) Stronger encryption
       (c) Better compatibility with public internet
       (d) Reduced MAC address table size

    Answers: 1-b, 2-c, 3-d, 4-c, 5-a
"""

import struct
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# Exercise 1: Build an Ethernet Frame from Components
# =============================================================================

def exercise_1_build_ethernet_frame(
    dst_mac: str,
    src_mac: str,
    ethertype: int,
    payload: bytes
) -> bytes:
    """
    Build a simplified Ethernet II frame from its components.

    Parameters:
        dst_mac:   destination MAC as string "AA:BB:CC:DD:EE:FF"
        src_mac:   source MAC as string "AA:BB:CC:DD:EE:FF"
        ethertype: 2-byte EtherType value (e.g., 0x0800 for IPv4)
        payload:   the payload bytes

    Frame structure (no preamble/SFD, no FCS):
        [dst_mac: 6 bytes][src_mac: 6 bytes][ethertype: 2 bytes][payload: N bytes]

    Use struct.pack for the EtherType (big-endian unsigned short).
    Convert MAC strings to bytes by splitting on ':' and converting
    each hex pair.

    Return the assembled frame as bytes.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Parse an IP Header from Raw Bytes
# =============================================================================

def exercise_2_parse_ip_header(raw_bytes: bytes) -> dict:
    """
    Parse the first 20 bytes of an IPv4 header (no options) and return
    a dict with the following fields:

        "version": int             -- IP version (should be 4)
        "ihl": int                 -- Internet Header Length in 32-bit words
        "total_length": int        -- Total packet length in bytes
        "identification": int      -- Identification field
        "flags": int               -- 3-bit flags field
        "fragment_offset": int     -- 13-bit fragment offset (in 8-byte units)
        "ttl": int                 -- Time to Live
        "protocol": int            -- Protocol number (6=TCP, 17=UDP)
        "src_ip": str              -- Source IP as dotted-decimal string
        "dst_ip": str              -- Destination IP as dotted-decimal string

    IPv4 header layout (first 20 bytes):
        Byte 0:    version (4 bits) | IHL (4 bits)
        Byte 1:    DSCP/ECN (ignore for this exercise)
        Bytes 2-3: Total Length (big-endian)
        Bytes 4-5: Identification (big-endian)
        Bytes 6-7: Flags (3 bits) | Fragment Offset (13 bits) (big-endian)
        Byte 8:    TTL
        Byte 9:    Protocol
        Bytes 10-11: Header Checksum (ignore for this exercise)
        Bytes 12-15: Source IP
        Bytes 16-19: Destination IP

    Use struct.unpack with big-endian format.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: IP Fragmentation
# =============================================================================

def exercise_3_fragment_ip(payload: bytes, mtu: int) -> list:
    """
    Fragment an IP payload to fit within the given MTU.

    Assume a 20-byte IP header (no options).
    The maximum payload per fragment = MTU - 20.
    Fragment offsets must be multiples of 8 bytes, so the max payload
    per fragment must be rounded down to the nearest multiple of 8
    (except for the last fragment).

    Return a list of dicts, each representing a fragment:
        {
            "fragment_number": int,     -- 0-indexed
            "offset": int,              -- byte offset of this fragment's data
                                           in the original payload
            "length": int,              -- number of payload bytes in this fragment
            "more_fragments": bool,     -- True unless this is the last fragment
            "data": bytes               -- the actual payload bytes
        }

    If the payload fits in one MTU, return a single fragment with
    more_fragments=False.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: Header Overhead Percentage
# =============================================================================

def exercise_4_header_overhead(payload_sizes: list) -> list:
    """
    For each payload size, calculate the header overhead as a percentage
    of the total Ethernet frame. This demonstrates why HFT firms care
    about message size -- small order messages suffer high overhead.

    Headers assumed:
        Ethernet:  14 bytes header + 4 bytes FCS = 18 bytes
        IP:        20 bytes
        TCP:       20 bytes
        Total:     58 bytes of overhead

    For each payload_size in the input list, compute:
        total_size = payload_size + 58
        overhead_pct = (58 / total_size) * 100, rounded to 2 decimal places

    Return a list of dicts:
        {
            "payload_size": int,
            "total_size": int,
            "overhead_bytes": 58,
            "overhead_pct": float
        }
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Reassemble Fragmented IP Packets
# =============================================================================

def exercise_5_reassemble(fragments: list) -> bytes:
    """
    Given a list of fragment dicts (as produced by exercise_3_fragment_ip),
    possibly received out of order, reassemble the original payload.

    Each fragment dict has:
        "fragment_number": int
        "offset": int
        "length": int
        "more_fragments": bool
        "data": bytes

    Steps:
        1. Sort fragments by their "offset" field
        2. Determine total payload size: for the last fragment
           (more_fragments=False), total = offset + length
        3. Allocate a bytearray of that size
        4. Copy each fragment's data into the correct position
        5. Return the reassembled bytes

    Raise ValueError if fragments overlap or have gaps.
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_build_ethernet_frame(
    dst_mac: str,
    src_mac: str,
    ethertype: int,
    payload: bytes
) -> bytes:
    """Solution for Exercise 1."""
    dst_bytes = bytes(int(b, 16) for b in dst_mac.split(':'))
    src_bytes = bytes(int(b, 16) for b in src_mac.split(':'))
    etype_bytes = struct.pack('!H', ethertype)
    return dst_bytes + src_bytes + etype_bytes + payload


def solution_2_parse_ip_header(raw_bytes: bytes) -> dict:
    """Solution for Exercise 2."""
    byte0 = raw_bytes[0]
    version = (byte0 >> 4) & 0x0F
    ihl = byte0 & 0x0F

    total_length = struct.unpack('!H', raw_bytes[2:4])[0]
    identification = struct.unpack('!H', raw_bytes[4:6])[0]

    flags_frag = struct.unpack('!H', raw_bytes[6:8])[0]
    flags = (flags_frag >> 13) & 0x07
    fragment_offset = flags_frag & 0x1FFF

    ttl = raw_bytes[8]
    protocol = raw_bytes[9]

    src_ip = '.'.join(str(b) for b in raw_bytes[12:16])
    dst_ip = '.'.join(str(b) for b in raw_bytes[16:20])

    return {
        "version": version,
        "ihl": ihl,
        "total_length": total_length,
        "identification": identification,
        "flags": flags,
        "fragment_offset": fragment_offset,
        "ttl": ttl,
        "protocol": protocol,
        "src_ip": src_ip,
        "dst_ip": dst_ip,
    }


def solution_3_fragment_ip(payload: bytes, mtu: int) -> list:
    """Solution for Exercise 3."""
    ip_header_size = 20
    max_payload = mtu - ip_header_size
    max_payload_aligned = (max_payload // 8) * 8

    if len(payload) <= max_payload:
        return [{
            "fragment_number": 0,
            "offset": 0,
            "length": len(payload),
            "more_fragments": False,
            "data": payload,
        }]

    fragments = []
    offset = 0
    frag_num = 0

    while offset < len(payload):
        remaining = len(payload) - offset
        if remaining <= max_payload:
            chunk_size = remaining
            more = False
        else:
            chunk_size = max_payload_aligned
            more = True

        fragments.append({
            "fragment_number": frag_num,
            "offset": offset,
            "length": chunk_size,
            "more_fragments": more,
            "data": payload[offset:offset + chunk_size],
        })

        offset += chunk_size
        frag_num += 1

    return fragments


def solution_4_header_overhead(payload_sizes: list) -> list:
    """Solution for Exercise 4."""
    overhead_bytes = 58
    results = []
    for ps in payload_sizes:
        total = ps + overhead_bytes
        pct = round((overhead_bytes / total) * 100, 2)
        results.append({
            "payload_size": ps,
            "total_size": total,
            "overhead_bytes": overhead_bytes,
            "overhead_pct": pct,
        })
    return results


def solution_5_reassemble(fragments: list) -> bytes:
    """Solution for Exercise 5."""
    sorted_frags = sorted(fragments, key=lambda f: f["offset"])

    last_frag = [f for f in sorted_frags if not f["more_fragments"]]
    if not last_frag:
        raise ValueError("No terminal fragment found (all have more_fragments=True)")
    total_size = last_frag[0]["offset"] + last_frag[0]["length"]

    result = bytearray(total_size)
    covered = 0

    for frag in sorted_frags:
        if frag["offset"] < covered:
            raise ValueError(
                f"Overlapping fragment at offset {frag['offset']}, "
                f"expected >= {covered}"
            )
        if frag["offset"] > covered:
            raise ValueError(
                f"Gap detected at offset {covered}, "
                f"next fragment starts at {frag['offset']}"
            )
        result[frag["offset"]:frag["offset"] + frag["length"]] = frag["data"]
        covered = frag["offset"] + frag["length"]

    return bytes(result)


# =============================================================================
# Main -- Run and verify all solutions
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 2 Solutions: PDUs, Frames, Packets")
    print("=" * 60)

    # Solution 1
    print("\n--- Solution 1: Build Ethernet Frame ---")
    frame = solution_1_build_ethernet_frame(
        "FF:FF:FF:FF:FF:FF",
        "AA:BB:CC:DD:EE:01",
        0x0800,
        b"Hello, HFT world!"
    )
    print(f"  Frame length: {len(frame)} bytes")
    print(f"  Dst MAC:      {frame[:6].hex(':')}")
    print(f"  Src MAC:      {frame[6:12].hex(':')}")
    print(f"  EtherType:    0x{struct.unpack('!H', frame[12:14])[0]:04x}")
    print(f"  Payload:      {frame[14:]}")

    # Solution 2
    print("\n--- Solution 2: Parse IP Header ---")
    ip_header = struct.pack('!BBHHHBBH4s4s',
        0x45,           # version=4, IHL=5
        0x00,           # DSCP/ECN
        60,             # total length
        0x1234,         # identification
        0x4000,         # flags=010 (DF), offset=0
        64,             # TTL
        6,              # protocol (TCP)
        0x0000,         # checksum (placeholder)
        bytes([10, 0, 1, 100]),   # src: 10.0.1.100
        bytes([10, 0, 1, 200]),   # dst: 10.0.1.200
    )
    parsed = solution_2_parse_ip_header(ip_header)
    print(f"  Version:     {parsed['version']}")
    print(f"  IHL:         {parsed['ihl']}")
    print(f"  Total Len:   {parsed['total_length']}")
    print(f"  ID:          0x{parsed['identification']:04x}")
    print(f"  Flags:       {parsed['flags']:03b}")
    print(f"  Frag Offset: {parsed['fragment_offset']}")
    print(f"  TTL:         {parsed['ttl']}")
    print(f"  Protocol:    {parsed['protocol']}")
    print(f"  Src IP:      {parsed['src_ip']}")
    print(f"  Dst IP:      {parsed['dst_ip']}")

    # Solution 3
    print("\n--- Solution 3: IP Fragmentation ---")
    big_payload = bytes(range(256)) * 20  # 5120 bytes
    fragments = solution_3_fragment_ip(big_payload, 1500)
    print(f"  Original payload: {len(big_payload)} bytes")
    print(f"  MTU: 1500, fragments produced: {len(fragments)}")
    for f in fragments:
        print(f"    Frag {f['fragment_number']}: offset={f['offset']}, "
              f"len={f['length']}, MF={f['more_fragments']}")

    # Solution 4
    print("\n--- Solution 4: Header Overhead ---")
    sizes = [1, 10, 50, 100, 500, 1460]
    results = solution_4_header_overhead(sizes)
    for r in results:
        print(f"  Payload {r['payload_size']:>5d}B -> "
              f"overhead {r['overhead_pct']:5.1f}% "
              f"({r['overhead_bytes']}B / {r['total_size']}B)")

    # Solution 5
    print("\n--- Solution 5: Reassemble Fragments ---")
    import random
    shuffled = list(fragments)
    random.shuffle(shuffled)
    reassembled = solution_5_reassemble(shuffled)
    assert reassembled == big_payload, "Reassembly mismatch!"
    print(f"  Reassembled {len(reassembled)} bytes from "
          f"{len(fragments)} shuffled fragments")
    print("  Round-trip verified OK")

    print("\nAll solutions executed successfully.")
