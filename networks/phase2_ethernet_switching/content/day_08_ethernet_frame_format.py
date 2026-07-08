"""
Day 8: Ethernet Frame Format
=============================
Topics Covered:
    1. Ethernet II (DIX) frame structure and field-by-field breakdown
    2. Preamble and Start Frame Delimiter (SFD)
    3. MAC addressing (source and destination)
    4. EtherType field and common values
    5. Payload constraints and padding
    6. Frame Check Sequence (FCS) and CRC-32
    7. 802.1Q VLAN tagging
    8. Minimum and maximum frame sizes

=============================================================================
SECTION 1: ETHERNET II FRAME FORMAT
=============================================================================

The Ethernet II frame (also called DIX Ethernet, after DEC-Intel-Xerox) is
the dominant frame format on modern LANs. Every packet you send -- whether
TCP, UDP, ARP, or anything else -- gets wrapped in this structure before
hitting the wire.

COMPLETE ETHERNET FRAME (on the wire):
                                                                    Bytes
    +----------+-----+--------+--------+-----------+---------+-----+
    | Preamble | SFD | Dst MAC| Src MAC| EtherType | Payload | FCS |
    +----------+-----+--------+--------+-----------+---------+-----+
       7 bytes  1 byte 6 bytes  6 bytes   2 bytes   46-1500   4 bytes
                                                     bytes

    Total on wire: 72 - 1526 bytes (including preamble + SFD)
    Total frame:   64 - 1518 bytes (excluding preamble + SFD)

FIELD-BY-FIELD BREAKDOWN:

    Byte Offset   Field           Size      Purpose
    -----------   -----           ----      -------
    [wire only]   Preamble        7 bytes   10101010... pattern for clock sync
    [wire only]   SFD             1 byte    10101011 -- marks frame start
    0             Dst MAC         6 bytes   Destination hardware address
    6             Src MAC         6 bytes   Source hardware address
    12            EtherType       2 bytes   Protocol identifier (big-endian)
    14            Payload         46-1500   Upper-layer data
    len-4         FCS             4 bytes   CRC-32 error check

PREAMBLE AND SFD:
    - The preamble is 7 bytes of alternating 1s and 0s (0xAA repeated).
      Its purpose is clock synchronization: the receiving NIC uses these
      transitions to lock onto the sender's bit timing.
    - The SFD is 0xAB (10101011). The final "11" breaks the pattern and
      tells the receiver: "the next bit is the start of the real frame."
    - Neither preamble nor SFD are included in frame size calculations.
      They are stripped by the NIC hardware before the frame reaches the OS.

MAC ADDRESSES:
    - 6 bytes (48 bits) each, written as XX:XX:XX:XX:XX:XX in hex.
    - First 3 bytes = OUI (Organizationally Unique Identifier), assigned
      by IEEE to the manufacturer.
    - Last 3 bytes = NIC-specific, assigned by the manufacturer.
    - Bit 0 of byte 0 (least significant bit of first octet):
        0 = unicast, 1 = multicast
    - Bit 1 of byte 0:
        0 = globally unique (BIA), 1 = locally administered
    - Broadcast: FF:FF:FF:FF:FF:FF (all 1s)

ETHERTYPE VALUES (big-endian, 2 bytes):
    0x0800 = IPv4
    0x0806 = ARP (Address Resolution Protocol)
    0x86DD = IPv6
    0x8100 = 802.1Q VLAN-tagged frame
    0x8847 = MPLS unicast
    0x88CC = LLDP (Link Layer Discovery Protocol)

    Key distinction: if the 2-byte field at offset 12 is >= 0x0600 (1536),
    it is an EtherType (Ethernet II). If < 0x0600, it is a length field
    (IEEE 802.3). Modern networks use Ethernet II almost exclusively.

PAYLOAD:
    - Minimum 46 bytes, maximum 1500 bytes (standard MTU).
    - If the upper-layer data is less than 46 bytes, the frame is padded
      with zero bytes to meet the 64-byte minimum frame size requirement.
    - Jumbo frames extend the MTU to 9000+ bytes but are non-standard.

FCS (FRAME CHECK SEQUENCE):
    - 4-byte CRC-32 computed over Dst MAC + Src MAC + EtherType + Payload.
    - The polynomial used is 0x04C11DB7 (IEEE 802.3 standard).
    - Computed by the sending NIC, verified by the receiving NIC.
    - Frames with bad FCS are silently dropped -- no error notification
      is sent (unlike TCP, Ethernet has no retransmission mechanism).

MINIMUM FRAME SIZE -- WHY 64 BYTES?
    - In original 10 Mbps Ethernet with CSMA/CD, the minimum frame had
      to be long enough for a collision to be detected before the sender
      finished transmitting.
    - On a 2500-meter maximum cable length, the round-trip propagation
      delay (slot time) is 51.2 microseconds.
    - At 10 Mbps: 51.2 us * 10 Mbps = 512 bits = 64 bytes.
    - A frame smaller than 64 bytes could finish transmitting before a
      collision signal propagated back, making collision detection fail.
    - The 64-byte minimum = 14 (header) + 46 (min payload) + 4 (FCS).

=============================================================================
SECTION 2: 802.1Q VLAN TAGGING
=============================================================================

802.1Q inserts a 4-byte tag between the Source MAC and EtherType fields:

    STANDARD FRAME:
    +--------+--------+-----------+---------+-----+
    | Dst MAC| Src MAC| EtherType | Payload | FCS |
    +--------+--------+-----------+---------+-----+
       6        6          2       46-1500    4

    802.1Q TAGGED FRAME:
    +--------+--------+------+------+-----------+---------+-----+
    | Dst MAC| Src MAC| TPID | TCI  | EtherType | Payload | FCS |
    +--------+--------+------+------+-----------+---------+-----+
       6        6       2      2         2       46-1500    4

    TPID (Tag Protocol Identifier): 0x8100 -- indicates VLAN tag present
    TCI  (Tag Control Information): 2 bytes, broken down as:
        Bits 15-13: PCP (Priority Code Point) -- 3 bits, 0-7 priority
        Bit  12:    DEI (Drop Eligible Indicator) -- 1 bit
        Bits 11-0:  VID (VLAN Identifier) -- 12 bits, 0-4095

    - VLAN 0 = priority-only tagging (frame stays in native VLAN)
    - VLAN 1 = default VLAN on most switches
    - VLAN 4095 = reserved
    - Usable VLANs: 1-4094 (4094 total)
    - Tagged frame max size: 1522 bytes (1518 + 4-byte tag)

=============================================================================
SECTION 3: INTERVIEW Q&A
=============================================================================

Q1: Why is the minimum Ethernet frame size 64 bytes?
A1: To ensure collision detection works in CSMA/CD networks. The frame must
    be on the wire long enough for the signal to travel the maximum network
    diameter and back (slot time = 51.2 us at 10 Mbps = 512 bits = 64 bytes).
    A frame shorter than this could complete transmission before a collision
    signal returns, making the collision undetectable.

Q2: How is the FCS calculated, and what does it cover?
A2: FCS is a CRC-32 checksum computed over the Destination MAC, Source MAC,
    EtherType, and Payload (everything except preamble, SFD, and FCS itself).
    The NIC hardware computes it on transmit and verifies on receive. Frames
    with invalid FCS are silently dropped -- Ethernet provides no retransmit.

Q3: What is the difference between Ethernet II and IEEE 802.3 frames?
A3: The 2-byte field at offset 12. In Ethernet II, values >= 0x0600 (1536)
    indicate an EtherType (protocol identifier). In 802.3, values < 0x0600
    indicate the payload length, and an LLC/SNAP header follows to identify
    the protocol. Modern networks use Ethernet II almost exclusively.

Q4: What happens to a frame smaller than 46 bytes of payload?
A4: The sending NIC (or driver) pads the payload with zero bytes to reach
    46 bytes, making the total frame 64 bytes (14 header + 46 payload + 4
    FCS). The receiver uses the upper-layer length field (e.g., IP total
    length) to determine where real data ends and padding begins.

Q5: How does 802.1Q VLAN tagging affect frame size?
A5: It inserts a 4-byte tag (TPID + TCI) between Source MAC and EtherType,
    increasing maximum frame size from 1518 to 1522 bytes. The TPID is
    0x8100, and the 12-bit VID field supports up to 4094 usable VLANs.

Q6: Why does the preamble exist? Is it still needed at higher speeds?
A6: The preamble provides clock synchronization -- receivers use the
    alternating bit pattern to lock onto the sender's timing. At higher
    speeds (1 Gbps+), the preamble is still present but its relative
    overhead is negligible. Some proprietary low-latency NICs can reduce
    inter-frame gap and preamble handling for marginal latency savings.

Q7: In an HFT context, what Ethernet-level optimizations matter?
A7: (1) Jumbo frames reduce per-frame overhead for large messages.
    (2) Kernel bypass (DPDK, ef_vi) avoids OS processing of Ethernet
    headers. (3) Shorter inter-frame gaps on some NICs. (4) Careful VLAN
    configuration to isolate trading traffic. (5) Monitoring FCS error
    rates as an indicator of physical-layer problems causing retransmits
    at higher layers.
"""

import struct
import binascii


# =============================================================================
# DEMO 1: Building a Complete Ethernet Frame
# =============================================================================

def demo_build_ethernet_frame():
    """Construct an Ethernet II frame from scratch using struct.pack."""
    print("=" * 60)
    print("DEMO 1: Building a Complete Ethernet Frame")
    print("=" * 60)

    # Define frame fields
    dst_mac = bytes([0x00, 0x1A, 0x2B, 0x3C, 0x4D, 0x5E])
    src_mac = bytes([0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF])
    ethertype = 0x0800  # IPv4

    # Simulated payload (a short message, will need padding)
    payload = b"Hello, Ethernet!"  # 16 bytes

    # Ethernet II header: Dst MAC (6) + Src MAC (6) + EtherType (2) = 14 bytes
    header = struct.pack("!6s6sH", dst_mac, src_mac, ethertype)

    print(f"\nDst MAC:    {':'.join(f'{b:02X}' for b in dst_mac)}")
    print(f"Src MAC:    {':'.join(f'{b:02X}' for b in src_mac)}")
    print(f"EtherType:  0x{ethertype:04X} (IPv4)")
    print(f"Payload:    {payload!r} ({len(payload)} bytes)")

    # Pad payload to minimum 46 bytes
    min_payload = 46
    if len(payload) < min_payload:
        padding_needed = min_payload - len(payload)
        payload_padded = payload + b'\x00' * padding_needed
        print(f"Padding:    {padding_needed} zero bytes added")
    else:
        payload_padded = payload

    # Build frame without FCS
    frame_no_fcs = header + payload_padded

    # Compute CRC-32 for FCS
    # binascii.crc32 returns the standard CRC-32 used by Ethernet
    crc = binascii.crc32(frame_no_fcs) & 0xFFFFFFFF
    fcs = struct.pack("<I", crc)  # FCS is little-endian on the wire

    # Complete frame
    frame = frame_no_fcs + fcs

    print(f"\nHeader:     {len(header)} bytes")
    print(f"Payload:    {len(payload_padded)} bytes (after padding)")
    print(f"FCS:        0x{crc:08X}")
    print(f"Total frame: {len(frame)} bytes")
    print(f"Meets min?  {len(frame)} >= 64: {len(frame) >= 64}")

    # Show raw bytes (first 30 and last 10)
    print(f"\nRaw frame (hex, first 30 bytes):")
    print(f"  {frame[:30].hex(' ')}")
    print(f"Raw frame (hex, last 10 bytes):")
    print(f"  {frame[-10:].hex(' ')}")

    return frame


# =============================================================================
# DEMO 2: Parsing Ethernet Frame Fields
# =============================================================================

def demo_parse_ethernet_frame():
    """Parse fields from a raw Ethernet frame."""
    print("\n" + "=" * 60)
    print("DEMO 2: Parsing Ethernet Frame Fields")
    print("=" * 60)

    # Build a sample frame to parse
    dst_mac = bytes([0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF])  # broadcast
    src_mac = bytes([0x00, 0x11, 0x22, 0x33, 0x44, 0x55])
    ethertype = 0x0806  # ARP

    # Simulated ARP payload (28 bytes for ARP, padded to 46)
    arp_payload = bytes(28) + b'\x00' * 18  # 46 bytes total

    header = struct.pack("!6s6sH", dst_mac, src_mac, ethertype)
    frame_no_fcs = header + arp_payload
    crc = binascii.crc32(frame_no_fcs) & 0xFFFFFFFF
    fcs = struct.pack("<I", crc)
    frame = frame_no_fcs + fcs

    # Now parse it
    print(f"\nFrame size: {len(frame)} bytes")
    print(f"Parsing fields:\n")

    # Unpack header
    parsed_dst = frame[0:6]
    parsed_src = frame[6:12]
    parsed_type = struct.unpack("!H", frame[12:14])[0]
    parsed_payload = frame[14:-4]
    parsed_fcs = struct.unpack("<I", frame[-4:])[0]

    # EtherType lookup
    ethertype_names = {
        0x0800: "IPv4",
        0x0806: "ARP",
        0x86DD: "IPv6",
        0x8100: "802.1Q VLAN",
        0x8847: "MPLS Unicast",
        0x88CC: "LLDP",
    }

    dst_str = ':'.join(f'{b:02X}' for b in parsed_dst)
    src_str = ':'.join(f'{b:02X}' for b in parsed_src)
    type_name = ethertype_names.get(parsed_type, "Unknown")

    print(f"  Offset  0: Dst MAC    = {dst_str}")
    is_broadcast = all(b == 0xFF for b in parsed_dst)
    is_multicast = parsed_dst[0] & 0x01
    if is_broadcast:
        print(f"             (Broadcast address)")
    elif is_multicast:
        print(f"             (Multicast address)")
    else:
        print(f"             (Unicast address)")

    print(f"  Offset  6: Src MAC    = {src_str}")
    is_local = parsed_src[0] & 0x02
    print(f"             ({'Locally administered' if is_local else 'Globally unique (BIA)'})")

    print(f"  Offset 12: EtherType  = 0x{parsed_type:04X} ({type_name})")
    print(f"  Offset 14: Payload    = {len(parsed_payload)} bytes")
    print(f"  Offset {len(frame)-4:2d}: FCS        = 0x{parsed_fcs:08X}")

    # Verify FCS
    recomputed_crc = binascii.crc32(frame[:-4]) & 0xFFFFFFFF
    fcs_valid = recomputed_crc == parsed_fcs
    print(f"\n  FCS verification: {'PASS' if fcs_valid else 'FAIL'}")
    print(f"  Recomputed CRC:   0x{recomputed_crc:08X}")


# =============================================================================
# DEMO 3: CRC-32 / FCS Calculation
# =============================================================================

def demo_crc32_fcs():
    """Demonstrate CRC-32 computation for Ethernet FCS."""
    print("\n" + "=" * 60)
    print("DEMO 3: CRC-32 / FCS Calculation")
    print("=" * 60)

    print("""
    The Ethernet FCS uses the CRC-32 polynomial:
        x^32 + x^26 + x^23 + x^22 + x^16 + x^12 + x^11 +
        x^10 + x^8 + x^7 + x^5 + x^4 + x^2 + x + 1

    Polynomial constant: 0x04C11DB7

    Python's binascii.crc32() implements this exact algorithm.
    """)

    # Show CRC-32 on different data
    test_data = [
        b"Hello",
        b"Hello!",  # one byte difference
        b"Hello" + b'\x00',  # trailing zero
    ]

    print("  CRC-32 sensitivity to data changes:\n")
    for data in test_data:
        crc = binascii.crc32(data) & 0xFFFFFFFF
        print(f"    Data: {data!r:20s}  CRC-32: 0x{crc:08X}")

    # Demonstrate bit-flip detection
    print("\n  Bit-flip detection:")
    original = b'\x00\x01\x02\x03\x04\x05\x06\x07'
    crc_original = binascii.crc32(original) & 0xFFFFFFFF
    print(f"    Original data CRC: 0x{crc_original:08X}")

    # Flip one bit in the middle
    corrupted = bytearray(original)
    corrupted[4] ^= 0x01  # flip LSB of byte 4
    crc_corrupted = binascii.crc32(bytes(corrupted)) & 0xFFFFFFFF
    print(f"    After 1-bit flip:  0x{crc_corrupted:08X}")
    print(f"    CRCs match? {crc_original == crc_corrupted}")

    # Build a mini frame and show FCS appending
    print("\n  Building frame with FCS:")
    header = bytes(14)  # dummy header
    payload = b"Test payload data for CRC demo" + b'\x00' * 16  # pad to 46
    frame_body = header + payload
    fcs_value = binascii.crc32(frame_body) & 0xFFFFFFFF
    fcs_bytes = struct.pack("<I", fcs_value)
    print(f"    Frame body:  {len(frame_body)} bytes")
    print(f"    FCS value:   0x{fcs_value:08X}")
    print(f"    FCS bytes:   {fcs_bytes.hex(' ')}")
    print(f"    Total frame: {len(frame_body) + 4} bytes")


# =============================================================================
# DEMO 4: 802.1Q VLAN Tag Insertion and Parsing
# =============================================================================

def demo_vlan_tagging():
    """Insert and parse 802.1Q VLAN tags in Ethernet frames."""
    print("\n" + "=" * 60)
    print("DEMO 4: 802.1Q VLAN Tag Insertion and Parsing")
    print("=" * 60)

    TPID_8021Q = 0x8100

    def build_untagged_frame(dst, src, ethertype, payload):
        """Build a standard untagged Ethernet II frame."""
        if len(payload) < 46:
            payload = payload + b'\x00' * (46 - len(payload))
        header = struct.pack("!6s6sH", dst, src, ethertype)
        body = header + payload
        fcs = struct.pack("<I", binascii.crc32(body) & 0xFFFFFFFF)
        return body + fcs

    def insert_vlan_tag(frame, vlan_id, priority=0, dei=0):
        """Insert an 802.1Q tag into an existing untagged frame."""
        # Remove old FCS (last 4 bytes)
        frame_no_fcs = frame[:-4]

        # Split: header before EtherType | EtherType + payload
        dst_src = frame_no_fcs[0:12]       # Dst + Src MAC
        original_ethertype_and_payload = frame_no_fcs[12:]

        # Build TCI: PCP (3 bits) | DEI (1 bit) | VID (12 bits)
        tci = ((priority & 0x07) << 13) | ((dei & 0x01) << 12) | (vlan_id & 0x0FFF)

        # Insert TPID + TCI between MACs and original EtherType
        vlan_tag = struct.pack("!HH", TPID_8021Q, tci)
        new_body = dst_src + vlan_tag + original_ethertype_and_payload

        # Recompute FCS
        new_fcs = struct.pack("<I", binascii.crc32(new_body) & 0xFFFFFFFF)
        return new_body + new_fcs

    def parse_frame(frame):
        """Parse an Ethernet frame, detecting VLAN tags."""
        dst = frame[0:6]
        src = frame[6:12]
        field = struct.unpack("!H", frame[12:14])[0]

        info = {
            "dst": ':'.join(f'{b:02X}' for b in dst),
            "src": ':'.join(f'{b:02X}' for b in src),
        }

        if field == TPID_8021Q:
            tci = struct.unpack("!H", frame[14:16])[0]
            info["tagged"] = True
            info["vlan_id"] = tci & 0x0FFF
            info["priority"] = (tci >> 13) & 0x07
            info["dei"] = (tci >> 12) & 0x01
            info["ethertype"] = struct.unpack("!H", frame[16:18])[0]
            info["payload_offset"] = 18
        else:
            info["tagged"] = False
            info["vlan_id"] = None
            info["ethertype"] = field
            info["payload_offset"] = 14

        info["frame_size"] = len(frame)
        return info

    # Build and show untagged frame
    dst = bytes([0x00, 0x1A, 0x2B, 0x3C, 0x4D, 0x5E])
    src = bytes([0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF])
    payload = b"VLAN demo payload data"

    untagged = build_untagged_frame(dst, src, 0x0800, payload)
    print(f"\n  Untagged frame: {len(untagged)} bytes")
    info = parse_frame(untagged)
    print(f"    Dst:       {info['dst']}")
    print(f"    Src:       {info['src']}")
    print(f"    Tagged:    {info['tagged']}")
    print(f"    EtherType: 0x{info['ethertype']:04X}")

    # Insert VLAN tag
    tagged = insert_vlan_tag(untagged, vlan_id=100, priority=5, dei=0)
    print(f"\n  Tagged frame (VLAN 100, PCP 5): {len(tagged)} bytes")
    info = parse_frame(tagged)
    print(f"    Dst:       {info['dst']}")
    print(f"    Src:       {info['src']}")
    print(f"    Tagged:    {info['tagged']}")
    print(f"    VLAN ID:   {info['vlan_id']}")
    print(f"    Priority:  {info['priority']}")
    print(f"    DEI:       {info['dei']}")
    print(f"    EtherType: 0x{info['ethertype']:04X}")
    print(f"    Size diff: +{len(tagged) - len(untagged)} bytes (VLAN tag overhead)")

    # Show TCI bit layout
    print("\n  TCI bit layout for VLAN 100, PCP 5, DEI 0:")
    tci = (5 << 13) | (0 << 12) | 100
    print(f"    TCI value: 0x{tci:04X} = {tci:016b}")
    print(f"    PCP (bits 15-13): {(tci >> 13) & 0x07:03b} = {(tci >> 13) & 0x07}")
    print(f"    DEI (bit 12):     {(tci >> 12) & 0x01:01b}")
    print(f"    VID (bits 11-0):  {tci & 0x0FFF:012b} = {tci & 0x0FFF}")


# =============================================================================
# DEMO 5: Frame Size Constraints and Padding
# =============================================================================

def demo_frame_size_constraints():
    """Show minimum/maximum frame sizes and automatic padding."""
    print("\n" + "=" * 60)
    print("DEMO 5: Frame Size Constraints and Padding")
    print("=" * 60)

    HEADER_SIZE = 14   # Dst(6) + Src(6) + EtherType(2)
    FCS_SIZE = 4
    MIN_FRAME = 64
    MAX_FRAME = 1518
    MIN_PAYLOAD = MIN_FRAME - HEADER_SIZE - FCS_SIZE   # 46
    MAX_PAYLOAD = MAX_FRAME - HEADER_SIZE - FCS_SIZE    # 1500

    print(f"""
    Ethernet frame size constraints:
        Header:      {HEADER_SIZE} bytes (Dst MAC + Src MAC + EtherType)
        FCS:         {FCS_SIZE} bytes (CRC-32)
        Min payload: {MIN_PAYLOAD} bytes
        Max payload: {MAX_PAYLOAD} bytes (standard MTU)
        Min frame:   {MIN_FRAME} bytes
        Max frame:   {MAX_FRAME} bytes
    """)

    dst = bytes(6)
    src = bytes(6)

    test_payloads = [
        (b"A", "1-byte payload"),
        (b"X" * 20, "20-byte payload"),
        (b"Y" * 46, "46-byte payload (minimum, no padding)"),
        (b"Z" * 100, "100-byte payload"),
        (b"W" * 1500, "1500-byte payload (maximum MTU)"),
        (b"V" * 1501, "1501-byte payload (EXCEEDS MTU)"),
    ]

    print("  Payload size  | Padded to | Frame size | Status")
    print("  " + "-" * 56)

    for payload, desc in test_payloads:
        original_len = len(payload)

        # Apply padding
        if len(payload) < MIN_PAYLOAD:
            padded = payload + b'\x00' * (MIN_PAYLOAD - len(payload))
        else:
            padded = payload

        frame_size = HEADER_SIZE + len(padded) + FCS_SIZE

        if frame_size > MAX_FRAME:
            status = "OVERSIZED"
        elif original_len < MIN_PAYLOAD:
            status = f"padded +{MIN_PAYLOAD - original_len}"
        else:
            status = "OK"

        print(f"  {original_len:>12d}   | {len(padded):>9d} | {frame_size:>10d} | {status}")

    # Show the slot time calculation
    print(f"""
    Slot time calculation (why 64 bytes minimum):
        Network diameter:     2500 meters (max for 10BASE5)
        Propagation speed:    ~200,000 km/s in copper
        Round-trip delay:     ~25.6 us (propagation)
        Total slot time:      51.2 us (with repeater delays)
        At 10 Mbps:           51.2 us * 10,000,000 bps = 512 bits
        512 bits / 8:         64 bytes

    At Gigabit Ethernet (1000BASE-T):
        Slot time:            4.096 us (512 bytes)
        Carrier extension pads small frames to 512 bytes
        (but this is transparent to software)
    """)


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 8: ETHERNET FRAME FORMAT")
    print("=" * 60 + "\n")

    demo_build_ethernet_frame()
    demo_parse_ethernet_frame()
    demo_crc32_fcs()
    demo_vlan_tagging()
    demo_frame_size_constraints()

    print("\n" + "=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Ethernet II frames have a fixed 14-byte header (6+6+2) plus a
       4-byte FCS trailer. Preamble/SFD are handled by hardware.

    2. The EtherType field (>= 0x0600) distinguishes Ethernet II from
       802.3. Know the key values: 0x0800 (IPv4), 0x0806 (ARP),
       0x86DD (IPv6), 0x8100 (VLAN).

    3. The 64-byte minimum frame size exists for CSMA/CD collision
       detection. This is a classic interview question -- connect it
       to slot time and maximum network diameter.

    4. FCS is CRC-32 over the entire frame (excluding preamble/SFD and
       FCS itself). Frames with bad FCS are silently dropped.

    5. 802.1Q inserts 4 bytes (TPID + TCI) after Source MAC. The 12-bit
       VID supports 4094 usable VLANs. Tagged frames can be up to 1522
       bytes.

    6. For HFT: understand kernel bypass implications on frame handling,
       jumbo frame trade-offs, and how FCS errors indicate physical
       layer issues that cause latency spikes.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 894 — IP Datagrams over Ethernet: the Ethernet II frame layout and
#   the EtherType demultiplexing field — https://www.rfc-editor.org/rfc/rfc894
# - IEEE 802.1Q-2014 — the 802.1Q VLAN tag format (TPID, PCP, DEI, VID)
#   inserted into the frame; PDF free via the IEEE GET program —
#   https://www.ieee802.org/1/pages/802.1Q-2014.html
# =============================================================================
