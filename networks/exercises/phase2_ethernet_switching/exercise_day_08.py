"""
Exercise Day 8: Ethernet Frame Format
======================================

Topics: Preamble, MAC addresses, EtherType, FCS/CRC-32, 802.1Q VLAN tagging,
        minimum frame size, padding.

Quiz Questions:

    1. What is the total length of the Ethernet preamble and SFD combined?
       a) 6 bytes
       b) 7 bytes
       c) 8 bytes
       d) 12 bytes

    2. What is the minimum Ethernet frame size (excluding preamble and SFD)?
       a) 46 bytes
       b) 60 bytes
       c) 64 bytes
       d) 72 bytes

    3. Which EtherType value indicates an IPv4 payload?
       a) 0x0800
       b) 0x0806
       c) 0x86DD
       d) 0x8100

    4. The FCS field uses which error-detection algorithm?
       a) MD5
       b) CRC-16
       c) CRC-32 (IEEE 802.3)
       d) Adler-32

    5. In an 802.1Q tagged frame, the TPID field has the value:
       a) 0x0800
       b) 0x0806
       c) 0x8100
       d) 0x88A8

    Answers: 1-c, 2-c, 3-a, 4-c, 5-c
"""

import struct
import binascii
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Build an Ethernet Frame
# ============================================================================

def exercise_1_build_frame(dst_mac: str, src_mac: str, ethertype: int,
                           payload: bytes) -> bytes:
    """
    Build a raw Ethernet II frame (without preamble/SFD, without FCS).

    Args:
        dst_mac: Destination MAC as "AA:BB:CC:DD:EE:FF"
        src_mac: Source MAC as "AA:BB:CC:DD:EE:FF"
        ethertype: 16-bit EtherType value (e.g. 0x0800 for IPv4)
        payload: Raw payload bytes

    Returns:
        bytes: The assembled frame (dst_mac + src_mac + ethertype + payload).
               Pad with zero bytes if payload is shorter than 46 bytes so the
               frame (excluding FCS) is at least 60 bytes.
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 2: Parse an Ethernet Frame
# ============================================================================

def exercise_2_parse_frame(frame: bytes) -> dict:
    """
    Parse raw Ethernet frame bytes (no preamble/SFD, no FCS) and return a dict
    with the following keys:
        - "dst_mac": str in "AA:BB:CC:DD:EE:FF" format
        - "src_mac": str in "AA:BB:CC:DD:EE:FF" format
        - "ethertype": int
        - "payload": bytes

    Args:
        frame: Raw frame bytes (at least 14 bytes header)

    Returns:
        dict with parsed fields
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 3: CRC-32 / FCS Calculation and Verification
# ============================================================================

def exercise_3_compute_fcs(frame: bytes) -> int:
    """
    Compute the CRC-32 FCS for an Ethernet frame (the frame bytes WITHOUT
    the FCS appended).

    The Ethernet FCS is the bitwise complement of the standard CRC-32 result
    from binascii.crc32, but binascii.crc32 already returns the value that,
    when appended in little-endian order, allows the receiver to verify by
    running CRC-32 over the frame+FCS and getting a constant residue.

    For this exercise, return binascii.crc32(frame) masked to 32 bits.

    Args:
        frame: The frame bytes (header + payload, no FCS)

    Returns:
        int: 32-bit FCS value
    """
    # TODO: Implement
    pass


def exercise_3_verify_fcs(frame_with_fcs: bytes) -> bool:
    """
    Verify the FCS of a frame that has the 4-byte FCS appended at the end
    (little-endian). Return True if valid.

    Strategy: Separate the frame data from the trailing 4-byte FCS,
    recompute the FCS over the data, and compare.

    Args:
        frame_with_fcs: Frame bytes with FCS appended (last 4 bytes = LE FCS)

    Returns:
        bool: True if FCS matches
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 4: 802.1Q VLAN Tag Insertion and Parsing
# ============================================================================

def exercise_4_insert_vlan_tag(frame: bytes, vlan_id: int,
                                priority: int = 0, dei: int = 0) -> bytes:
    """
    Insert an 802.1Q VLAN tag into an untagged Ethernet frame.

    The 4-byte tag is inserted between src_mac and the original EtherType:
        TPID (2 bytes): 0x8100
        TCI  (2 bytes): priority(3 bits) | DEI(1 bit) | VLAN_ID(12 bits)

    Args:
        frame: Untagged Ethernet frame bytes (no FCS)
        vlan_id: VLAN ID (0-4095)
        priority: PCP priority (0-7)
        dei: Drop Eligible Indicator (0 or 1)

    Returns:
        bytes: Tagged frame
    """
    # TODO: Implement
    pass


def exercise_4_parse_vlan_tag(frame: bytes) -> dict:
    """
    Parse a VLAN-tagged Ethernet frame. Detect whether the frame is tagged
    by checking if the EtherType position contains 0x8100.

    Returns a dict with:
        - "is_tagged": bool
        - "vlan_id": int or None
        - "priority": int or None
        - "dei": int or None
        - "inner_ethertype": int (the real EtherType after the tag, or the
          EtherType itself if untagged)

    Args:
        frame: Ethernet frame bytes (may or may not be tagged)

    Returns:
        dict with tag fields
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 5: Frame Size Validation and Padding
# ============================================================================

def exercise_5_validate_and_pad(frame: bytes) -> tuple:
    """
    Validate an Ethernet frame's size and apply padding if needed.

    Rules (sizes exclude preamble/SFD and FCS):
        - Minimum frame size: 60 bytes (header 14 + payload 46)
        - Maximum frame size: 1514 bytes (header 14 + payload 1500)
        - If the frame is below minimum, pad payload with zero bytes
        - If the frame exceeds maximum, it is a jumbo/oversized frame

    Args:
        frame: Raw Ethernet frame bytes (no FCS)

    Returns:
        tuple of (padded_frame: bytes, status: str)
        status is one of: "ok", "padded", "oversized"
    """
    # TODO: Implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _mac_to_bytes(mac_str: str) -> bytes:
    """Convert 'AA:BB:CC:DD:EE:FF' to 6 bytes."""
    return bytes(int(b, 16) for b in mac_str.split(":"))


def _bytes_to_mac(mac_bytes: bytes) -> str:
    """Convert 6 bytes to 'AA:BB:CC:DD:EE:FF' format."""
    return ":".join(f"{b:02X}" for b in mac_bytes)


def solution_1_build_frame(dst_mac: str, src_mac: str, ethertype: int,
                           payload: bytes) -> bytes:
    dst = _mac_to_bytes(dst_mac)
    src = _mac_to_bytes(src_mac)
    header = dst + src + struct.pack("!H", ethertype)
    frame = header + payload
    # Minimum frame size (without FCS) is 60 bytes
    if len(frame) < 60:
        frame += b"\x00" * (60 - len(frame))
    return frame


def solution_2_parse_frame(frame: bytes) -> dict:
    dst_mac = _bytes_to_mac(frame[0:6])
    src_mac = _bytes_to_mac(frame[6:12])
    ethertype = struct.unpack("!H", frame[12:14])[0]
    payload = frame[14:]
    return {
        "dst_mac": dst_mac,
        "src_mac": src_mac,
        "ethertype": ethertype,
        "payload": payload,
    }


def solution_3_compute_fcs(frame: bytes) -> int:
    return binascii.crc32(frame) & 0xFFFFFFFF


def solution_3_verify_fcs(frame_with_fcs: bytes) -> bool:
    data = frame_with_fcs[:-4]
    received_fcs = struct.unpack("<I", frame_with_fcs[-4:])[0]
    computed_fcs = binascii.crc32(data) & 0xFFFFFFFF
    return computed_fcs == received_fcs


def solution_4_insert_vlan_tag(frame: bytes, vlan_id: int,
                                priority: int = 0, dei: int = 0) -> bytes:
    pre_tag = frame[:12]   # dst_mac + src_mac
    post_tag = frame[12:]  # original ethertype + payload
    tpid = 0x8100
    tci = ((priority & 0x07) << 13) | ((dei & 0x01) << 12) | (vlan_id & 0x0FFF)
    tag = struct.pack("!HH", tpid, tci)
    return pre_tag + tag + post_tag


def solution_4_parse_vlan_tag(frame: bytes) -> dict:
    ethertype_or_tpid = struct.unpack("!H", frame[12:14])[0]
    if ethertype_or_tpid == 0x8100:
        tci = struct.unpack("!H", frame[14:16])[0]
        vlan_id = tci & 0x0FFF
        priority = (tci >> 13) & 0x07
        dei = (tci >> 12) & 0x01
        inner_ethertype = struct.unpack("!H", frame[16:18])[0]
        return {
            "is_tagged": True,
            "vlan_id": vlan_id,
            "priority": priority,
            "dei": dei,
            "inner_ethertype": inner_ethertype,
        }
    else:
        return {
            "is_tagged": False,
            "vlan_id": None,
            "priority": None,
            "dei": None,
            "inner_ethertype": ethertype_or_tpid,
        }


def solution_5_validate_and_pad(frame: bytes) -> tuple:
    min_size = 60
    max_size = 1514
    if len(frame) > max_size:
        return frame, "oversized"
    elif len(frame) < min_size:
        padded = frame + b"\x00" * (min_size - len(frame))
        return padded, "padded"
    else:
        return frame, "ok"


if __name__ == "__main__":
    print("=== Day 8 Solutions: Ethernet Frame Format ===\n")

    # Solution 1
    print("--- Solution 1: Build Frame ---")
    frame = solution_1_build_frame(
        "FF:FF:FF:FF:FF:FF", "AA:BB:CC:DD:EE:01", 0x0800,
        b"Hello, Ethernet!"
    )
    print(f"Frame length: {len(frame)} bytes")
    print(f"Frame hex (first 20 bytes): {frame[:20].hex()}")

    # Solution 2
    print("\n--- Solution 2: Parse Frame ---")
    parsed = solution_2_parse_frame(frame)
    print(f"Dst MAC: {parsed['dst_mac']}")
    print(f"Src MAC: {parsed['src_mac']}")
    print(f"EtherType: 0x{parsed['ethertype']:04X}")
    print(f"Payload (first 16 bytes): {parsed['payload'][:16]}")

    # Solution 3
    print("\n--- Solution 3: FCS Calculation ---")
    fcs = solution_3_compute_fcs(frame)
    print(f"Computed FCS: 0x{fcs:08X}")
    frame_with_fcs = frame + struct.pack("<I", fcs)
    valid = solution_3_verify_fcs(frame_with_fcs)
    print(f"FCS verification: {valid}")
    # Corrupt one byte and re-verify
    corrupted = bytearray(frame_with_fcs)
    corrupted[20] ^= 0xFF
    print(f"Corrupted FCS verification: {solution_3_verify_fcs(bytes(corrupted))}")

    # Solution 4
    print("\n--- Solution 4: VLAN Tagging ---")
    tagged = solution_4_insert_vlan_tag(frame, vlan_id=100, priority=3)
    print(f"Tagged frame length: {len(tagged)} bytes")
    tag_info = solution_4_parse_vlan_tag(tagged)
    print(f"Is tagged: {tag_info['is_tagged']}")
    print(f"VLAN ID: {tag_info['vlan_id']}")
    print(f"Priority: {tag_info['priority']}")
    print(f"Inner EtherType: 0x{tag_info['inner_ethertype']:04X}")
    untagged_info = solution_4_parse_vlan_tag(frame)
    print(f"Untagged frame is_tagged: {untagged_info['is_tagged']}")

    # Solution 5
    print("\n--- Solution 5: Frame Validation ---")
    short_frame = solution_1_build_frame(
        "FF:FF:FF:FF:FF:FF", "AA:BB:CC:DD:EE:01", 0x0800, b"Hi"
    )
    # Build a frame that intentionally skips internal padding for testing
    raw_short = _mac_to_bytes("FF:FF:FF:FF:FF:FF") + \
                _mac_to_bytes("AA:BB:CC:DD:EE:01") + \
                struct.pack("!H", 0x0800) + b"Hi"
    padded, status = solution_5_validate_and_pad(raw_short)
    print(f"Short frame ({len(raw_short)}B) -> {len(padded)}B, status={status}")

    normal_frame = solution_1_build_frame(
        "FF:FF:FF:FF:FF:FF", "AA:BB:CC:DD:EE:01", 0x0800, b"A" * 100
    )
    _, status = solution_5_validate_and_pad(normal_frame)
    print(f"Normal frame ({len(normal_frame)}B) -> status={status}")

    jumbo_payload = b"X" * 1600
    jumbo_frame = _mac_to_bytes("FF:FF:FF:FF:FF:FF") + \
                  _mac_to_bytes("AA:BB:CC:DD:EE:01") + \
                  struct.pack("!H", 0x0800) + jumbo_payload
    _, status = solution_5_validate_and_pad(jumbo_frame)
    print(f"Jumbo frame ({len(jumbo_frame)}B) -> status={status}")
