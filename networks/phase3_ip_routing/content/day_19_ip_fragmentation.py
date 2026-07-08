"""
Day 19: IP Fragmentation & Reassembly
=======================================

Topics Covered:
    1. Why fragmentation happens (packet > link MTU)
    2. IPv4 fragmentation fields: Identification, Flags (DF/MF), Fragment Offset
    3. Fragment offset units and alignment
    4. Reassembly at the destination
    5. Problems with fragmentation
    6. Path MTU Discovery (PMTUD)
    7. HFT implications of fragmentation

=============================================================================
SECTION 1: WHY FRAGMENTATION HAPPENS
=============================================================================

Every link in a network has a Maximum Transmission Unit (MTU) -- the largest
IP packet (in bytes) that the link can carry in a single frame. Ethernet's
default MTU is 1500 bytes. When a router receives a packet larger than the
outgoing link's MTU, it has two choices:

    1. Fragment the packet into smaller pieces that fit the MTU.
    2. Drop the packet and send an ICMP "Fragmentation Needed" message
       back to the sender (only if the Don't Fragment bit is set).

Fragmentation splits one IP packet into multiple smaller IP packets
(fragments), each with its own IP header. The destination host is
responsible for reassembling the fragments back into the original packet.

    Original packet (4000 bytes payload, MTU = 1500):

    +----------------------------------------------------+
    | IP Hdr (20B) |         Payload (4000 bytes)        |
    +----------------------------------------------------+
                    Total: 4020 bytes  (exceeds 1500 MTU)

    After fragmentation (MTU = 1500, max payload per fragment = 1480):

    Fragment 1:  | IP Hdr (20B) | Payload bytes 0-1479    (1480B) |  MF=1
    Fragment 2:  | IP Hdr (20B) | Payload bytes 1480-2959 (1480B) |  MF=1
    Fragment 3:  | IP Hdr (20B) | Payload bytes 2960-3999 (1040B) |  MF=0

    Each fragment is a complete IP packet with its own header.
    Each fragment's payload must be a multiple of 8 bytes (except the last).
    1480 bytes / 8 = 185 -- valid. The last fragment can be any size.


=============================================================================
SECTION 2: IPv4 HEADER -- FRAGMENTATION FIELDS
=============================================================================

    IPv4 Header Format (20 bytes minimum):

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |Version|  IHL  |    DSCP   |ECN|         Total Length          |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |       >>>Identification<<<    |Flg|   >>>Fragment Offset<<<  |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |  Time to Live |   Protocol    |       Header Checksum        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                      Source IP Address                       |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                   Destination IP Address                     |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    >>> marks the three fields used for fragmentation <<<

    Identification (16 bits):
        A unique value assigned by the sender. All fragments of the same
        original packet carry the same Identification value. The destination
        uses this (along with src IP, dst IP, and protocol) to group
        fragments that belong together.

    Flags (3 bits):
        Bit 0: Reserved (must be 0)
        Bit 1: DF (Don't Fragment)
            0 = May fragment
            1 = Do NOT fragment. If the packet exceeds the MTU, the router
                drops it and sends ICMP Type 3, Code 4 ("Fragmentation
                Needed and DF Set") back to the sender.
        Bit 2: MF (More Fragments)
            0 = This is the last (or only) fragment
            1 = More fragments follow

    Fragment Offset (13 bits):
        The offset of this fragment's payload relative to the start of the
        original (unfragmented) payload, measured in 8-byte units.

        Why 8-byte units? With 13 bits, the maximum offset in bytes would
        be (2^13 - 1) * 8 = 65,528 bytes. Since the maximum IP packet size
        is 65,535 bytes (16-bit Total Length field) and the minimum header
        is 20 bytes, the maximum payload is 65,515 bytes. The 8-byte unit
        lets the 13-bit field cover this entire range while keeping all
        fragment payloads aligned to 8-byte boundaries.

    Flags field layout (within the 16-bit Flags+Offset word):

        +---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
        | 0 |DF |MF |         Fragment Offset (13 bits)                 |
        +---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
         15  14  13  12                                                 0

INTERVIEW: What is the fragment offset field and why is it in 8-byte units?
A: The Fragment Offset is a 13-bit field that tells the destination where
   this fragment's payload belongs in the original unfragmented payload.
   It is measured in 8-byte (64-bit) units rather than bytes for two reasons:
   (1) With only 13 bits, byte-level offsets would max out at 8191 bytes,
   far below the 65,535-byte maximum IP packet size. Using 8-byte units
   extends the range to 65,528 bytes, covering the full IP payload space.
   (2) It forces all fragment payloads (except the last) to be multiples
   of 8 bytes, which simplifies reassembly buffer management.


=============================================================================
SECTION 3: REASSEMBLY AT THE DESTINATION
=============================================================================

Only the final destination host reassembles fragments -- intermediate
routers never do. This is a critical design decision:

    1. Routers would need enormous buffers to hold partial packets from
       thousands of concurrent flows.
    2. Fragments may take different paths through the network, so no
       single intermediate router is guaranteed to see all fragments.
    3. If a router reassembled and then needed to re-fragment for a
       smaller MTU downstream, it would waste processing.

The destination identifies fragments belonging to the same original packet
using the 4-tuple: (Source IP, Destination IP, Protocol, Identification).

Reassembly process:
    1. Receive a fragment. Check MF flag and Fragment Offset.
    2. If Fragment Offset == 0 and MF == 0, the packet is unfragmented.
    3. Otherwise, buffer the fragment. Use Fragment Offset to place the
       payload at the correct position in the reassembly buffer.
    4. The last fragment has MF == 0 -- its offset + payload length
       gives the total original payload size.
    5. When all bytes from offset 0 to (total size - 1) are received,
       reassembly is complete. Deliver the packet to the upper layer.
    6. If a reassembly timer expires before all fragments arrive,
       discard all received fragments and optionally send ICMP
       Time Exceeded (Type 11, Code 1) to the source.

INTERVIEW: Why don't routers reassemble fragments?
A: Three reasons: (1) Fragments may traverse different paths, so no
   single router is guaranteed to see all fragments of a packet.
   (2) Holding partial packets would require massive buffer memory on
   busy routers handling millions of flows. (3) If a router reassembled
   a packet only to re-fragment it for a smaller downstream MTU, the
   effort would be wasted. By reassembling only at the destination, the
   network keeps routers simple and stateless.


=============================================================================
SECTION 4: PROBLEMS WITH FRAGMENTATION
=============================================================================

Fragmentation is widely considered harmful (RFC 8900). Problems include:

    1. LOSS AMPLIFICATION: If any single fragment is lost, the entire
       original packet must be retransmitted (by the transport layer).
       With N fragments, the probability of losing at least one grows
       as 1 - (1-p)^N where p is the per-packet loss rate.

       Example: 3% loss rate, 3 fragments:
           P(all arrive) = (1 - 0.03)^3 = 0.9127 = 91.3%
           P(packet lost) = 8.7% -- nearly 3x the single-packet loss rate

    2. REASSEMBLY TIMEOUT: The destination must hold incomplete fragment
       sets in memory. If fragments are delayed or lost, memory is tied
       up until the reassembly timer expires (typically 30-60 seconds).
       This can be exploited in denial-of-service attacks.

    3. OUT-OF-ORDER DELIVERY: Fragments may arrive out of order. The
       reassembly buffer must handle arbitrary insertion. Only the first
       fragment carries the transport-layer header (TCP/UDP ports), so
       firewalls and NATs struggle with non-first fragments.

    4. OVERLAPPING FRAGMENTS: Malicious actors can craft fragments with
       overlapping offsets to confuse reassembly. The Teardrop attack
       (1997) exploited this to crash Windows systems. Different OS
       implementations handle overlaps differently, creating security
       inconsistencies.

    5. PERFORMANCE: Each fragment needs its own IP header (20+ bytes of
       overhead). Reassembly consumes CPU and memory at the destination.
       Fragmentation at routers adds per-packet processing delay.

INTERVIEW: What happens if a fragment is lost?
A: The entire original packet is lost. The destination cannot deliver a
   partially reassembled packet to the transport layer. After the
   reassembly timeout expires (typically 30-60 seconds), all received
   fragments for that packet are discarded. The transport layer (TCP)
   will eventually detect the loss via its own retransmission timer and
   resend the entire original data, which will be fragmented again.
   This is why fragmentation causes loss amplification: N fragments
   means N chances to lose the packet, but only one original payload.


=============================================================================
SECTION 5: THE DF BIT AND PATH MTU DISCOVERY (PMTUD)
=============================================================================

The Don't Fragment (DF) bit tells routers: "Do NOT fragment this packet.
If it exceeds the outgoing MTU, drop it and send me an ICMP error."

Path MTU Discovery (RFC 1191) uses the DF bit to find the smallest MTU
along the entire path from source to destination:

    1. Sender sets DF=1 on all outgoing packets.
    2. If a router cannot forward the packet without fragmenting, it
       drops the packet and sends ICMP Type 3, Code 4 ("Fragmentation
       Needed and DF Set"). The ICMP message includes the MTU of the
       link that was too small.
    3. The sender reduces its packet size to the reported MTU and retries.
    4. This process repeats until packets traverse the entire path
       without triggering ICMP errors.
    5. The discovered MTU is cached and used for subsequent packets.

    PMTUD Message Exchange:

    Sender                Router A              Router B            Destination
      |                     |                     |                     |
      |--- PKT (1500B, DF=1) --->                 |                     |
      |                     |--- PKT (1500B) ----->                     |
      |                     |                     |                     |
      |                     |  MTU=1400! Too big!  |                     |
      |                     |                     |                     |
      |<-- ICMP Frag Needed (MTU=1400) -----------|                     |
      |                     |                     |                     |
      |--- PKT (1400B, DF=1) --->                 |                     |
      |                     |--- PKT (1400B) -----> --- PKT (1400B) --->|
      |                     |                     |                     |
      |                     |        Path MTU = 1400 discovered         |

    Problems with PMTUD:
    - ICMP messages may be blocked by firewalls (black hole problem).
      The sender never learns the correct MTU and keeps retrying.
      This is called a "PMTUD black hole."
    - Path MTU can change over time as routes change.
    - RFC 4821 (Packetization Layer PMTUD) addresses the ICMP-blocking
      problem by probing with different-sized packets at the transport
      layer instead of relying on ICMP.

INTERVIEW: How does Path MTU Discovery work?
A: PMTUD works by sending packets with the Don't Fragment (DF) bit set.
   When a router encounters a packet too large for the next link's MTU,
   it drops the packet and returns an ICMP "Fragmentation Needed" message
   that includes the link's MTU. The sender then reduces its packet size
   to fit and retries. By iterating, the sender converges on the smallest
   MTU along the entire path (the "path MTU"). The main vulnerability is
   that firewalls often block ICMP, creating PMTUD black holes where the
   sender never learns the correct MTU.


=============================================================================
SECTION 6: HFT RELEVANCE -- WHY FRAGMENTATION IS A DISASTER
=============================================================================

In high-frequency trading, fragmentation is an absolute non-starter:

    1. LATENCY: Reassembly adds delay. The destination must wait for ALL
       fragments before delivering the packet. If one fragment is delayed,
       the entire message is delayed. In HFT, even microseconds matter.

    2. DF BIT ALWAYS SET: HFT systems always set DF=1. If a packet
       cannot fit the MTU, it is a configuration error that must be
       fixed immediately -- not papered over with fragmentation.

    3. JUMBO FRAMES: Within co-location facilities and data center
       networks, HFT firms configure jumbo frames (MTU = 9000 bytes)
       on all links. This allows larger packets without fragmentation
       and reduces per-byte overhead (fewer headers per byte of payload).
       Jumbo frames only work when ALL links in the path support them.

    4. PATH MTU MUST BE KNOWN: HFT networks are carefully engineered
       with known, uniform MTUs. PMTUD is used during network setup,
       not during live trading. Any MTU misconfiguration that causes
       fragmentation or ICMP errors during trading is a serious incident.

    5. KERNEL BYPASS: With DPDK/OpenOnload, there is no kernel to
       perform fragmentation or reassembly. The application must ensure
       all packets fit within the MTU. This is actually a feature --
       it eliminates the risk of hidden fragmentation overhead.

    6. LOSS AMPLIFICATION: Market data feeds send hundreds of thousands
       of packets per second. If fragmentation increases effective loss
       from 0.01% to 0.03%, that means thousands of additional lost
       messages per second -- unacceptable for a trading system.

INTERVIEW: Why is the DF bit important for HFT?
A: In HFT, the DF (Don't Fragment) bit is always set to 1. Fragmentation
   introduces reassembly delay, loss amplification, and unpredictable
   latency -- all fatal for low-latency trading. Setting DF=1 ensures
   that if a packet exceeds the MTU, it is dropped immediately and an
   ICMP error is returned, exposing the misconfiguration. In production
   HFT networks, this should never happen because MTUs are carefully
   configured (often with jumbo frames at 9000 bytes). The DF bit acts
   as a canary: if you see ICMP "Fragmentation Needed" messages, you
   have a network configuration problem that needs immediate attention.

INTERVIEW: What are jumbo frames and when are they used?
A: Jumbo frames are Ethernet frames with an MTU larger than the standard
   1500 bytes, typically 9000 bytes (allowing IP packets up to 9000
   bytes). They are used in data center and co-location networks where
   all switches, NICs, and links support the larger MTU. Benefits:
   (1) Fewer packets for the same amount of data = less per-packet
   overhead. (2) Better throughput for large transfers. (3) Larger
   messages can be sent without fragmentation. The downside is that
   all links must support jumbo frames -- a single 1500-byte MTU link
   will cause fragmentation or PMTUD failures. In HFT, jumbo frames
   are standard within the co-lo but standard 1500-byte MTU is used
   for any links leaving the controlled network.
"""

import struct
import socket
import binascii
import time


# =============================================================================
# HELPER: IPv4 Header Checksum
# =============================================================================

def compute_ip_checksum(header_bytes):
    """
    Compute the IPv4 header checksum (RFC 1071).

    The checksum is the 16-bit one's complement of the one's complement sum
    of all 16-bit words in the header. The checksum field itself is set to
    zero during computation.
    """
    if len(header_bytes) % 2 != 0:
        header_bytes += b'\x00'  # pad to even length

    checksum = 0
    for i in range(0, len(header_bytes), 2):
        word = (header_bytes[i] << 8) + header_bytes[i + 1]
        checksum += word

    # Fold 32-bit sum into 16 bits
    while checksum >> 16:
        checksum = (checksum & 0xFFFF) + (checksum >> 16)

    return ~checksum & 0xFFFF


# =============================================================================
# HELPER: Build an IPv4 header
# =============================================================================

def build_ip_header(src_ip, dst_ip, payload_length, identification,
                    df=False, mf=False, fragment_offset=0, protocol=6, ttl=64):
    """
    Build a 20-byte IPv4 header with the given fragmentation parameters.

    Args:
        src_ip: Source IP as dotted string (e.g., "10.0.0.1")
        dst_ip: Destination IP as dotted string
        payload_length: Length of the IP payload in bytes
        identification: 16-bit packet identification
        df: Don't Fragment flag
        mf: More Fragments flag
        fragment_offset: Fragment offset in 8-byte units
        protocol: IP protocol number (6=TCP, 17=UDP)
        ttl: Time to Live
    Returns:
        bytes: 20-byte IPv4 header with correct checksum
    """
    version_ihl = (4 << 4) | 5     # IPv4, 5 x 32-bit words = 20 bytes
    dscp_ecn = 0
    total_length = 20 + payload_length

    # Build the flags + fragment offset 16-bit field
    flags = 0
    if df:
        flags |= 0x4000    # bit 14: Don't Fragment
    if mf:
        flags |= 0x2000    # bit 13: More Fragments
    flags_frag = flags | (fragment_offset & 0x1FFF)

    # Pack header with checksum = 0 for computation
    header = struct.pack("!BBHHHBBH4s4s",
                         version_ihl, dscp_ecn, total_length,
                         identification, flags_frag,
                         ttl, protocol, 0,  # checksum placeholder
                         socket.inet_aton(src_ip),
                         socket.inet_aton(dst_ip))

    checksum = compute_ip_checksum(header)

    # Re-pack with correct checksum
    header = struct.pack("!BBHHHBBH4s4s",
                         version_ihl, dscp_ecn, total_length,
                         identification, flags_frag,
                         ttl, protocol, checksum,
                         socket.inet_aton(src_ip),
                         socket.inet_aton(dst_ip))
    return header


# =============================================================================
# HELPER: Parse an IPv4 header
# =============================================================================

def parse_ip_header(packet):
    """
    Parse the first 20 bytes of an IP packet and return a dict of fields.
    """
    if len(packet) < 20:
        raise ValueError("Packet too short for IPv4 header")

    fields = struct.unpack("!BBHHHBBH4s4s", packet[:20])

    version = (fields[0] >> 4) & 0xF
    ihl = (fields[0] & 0xF) * 4
    total_length = fields[2]
    identification = fields[3]

    flags_frag = fields[4]
    df = bool(flags_frag & 0x4000)
    mf = bool(flags_frag & 0x2000)
    frag_offset = flags_frag & 0x1FFF  # in 8-byte units

    return {
        "version": version,
        "ihl": ihl,
        "total_length": total_length,
        "identification": identification,
        "df": df,
        "mf": mf,
        "frag_offset": frag_offset,         # in 8-byte units
        "frag_offset_bytes": frag_offset * 8,  # in bytes
        "ttl": fields[5],
        "protocol": fields[6],
        "checksum": fields[7],
        "src_ip": socket.inet_ntoa(fields[8]),
        "dst_ip": socket.inet_ntoa(fields[9]),
    }


# =============================================================================
# DEMO 1: Fragment a Large IP Packet
# =============================================================================

def demo_fragment_packet():
    """
    Fragment a large IP packet into multiple fragments with correct
    offsets and flags.

    This simulates what a router does when it receives a packet larger
    than the outgoing link's MTU (and the DF bit is NOT set).
    """
    print("=" * 70)
    print("DEMO 1: Fragment a Large IP Packet")
    print("=" * 70)

    # Build an original large packet: 20-byte IP header + 4000-byte payload
    # This exceeds the standard 1500-byte Ethernet MTU
    original_payload = bytes(range(256)) * 16  # 4096 bytes, trim to 4000
    original_payload = original_payload[:4000]

    src_ip = "192.168.1.100"
    dst_ip = "10.0.0.50"
    identification = 0xABCD  # unique ID for this packet
    protocol = 17  # UDP

    original_header = build_ip_header(
        src_ip, dst_ip, len(original_payload),
        identification, df=False, mf=False, fragment_offset=0,
        protocol=protocol
    )
    original_packet = original_header + original_payload

    print(f"\n  Original packet:")
    print(f"    Total size:     {len(original_packet)} bytes")
    print(f"    Header size:    20 bytes")
    print(f"    Payload size:   {len(original_payload)} bytes")
    print(f"    Identification: 0x{identification:04X}")
    print(f"    Source IP:      {src_ip}")
    print(f"    Destination IP: {dst_ip}")

    # Fragment for MTU = 1500
    mtu = 1500
    max_payload_per_fragment = mtu - 20  # 1480 bytes available for payload

    # Payload per fragment must be a multiple of 8 (except last fragment)
    max_payload_per_fragment = (max_payload_per_fragment // 8) * 8  # = 1480

    print(f"\n  Outgoing link MTU: {mtu} bytes")
    print(f"  Max payload per fragment: {max_payload_per_fragment} bytes")
    print(f"  (Must be multiple of 8: {max_payload_per_fragment} / 8 = "
          f"{max_payload_per_fragment // 8})")

    # Perform fragmentation
    fragments = []
    offset_bytes = 0
    frag_num = 0

    while offset_bytes < len(original_payload):
        frag_num += 1
        remaining = len(original_payload) - offset_bytes

        if remaining > max_payload_per_fragment:
            # Not the last fragment
            frag_payload = original_payload[offset_bytes:offset_bytes + max_payload_per_fragment]
            mf = True
        else:
            # Last fragment -- can be any size
            frag_payload = original_payload[offset_bytes:offset_bytes + remaining]
            mf = False

        # Fragment offset is in 8-byte units
        frag_offset_units = offset_bytes // 8

        frag_header = build_ip_header(
            src_ip, dst_ip, len(frag_payload),
            identification, df=False, mf=mf,
            fragment_offset=frag_offset_units, protocol=protocol
        )

        fragment = frag_header + frag_payload
        fragments.append(fragment)

        parsed = parse_ip_header(fragment)

        print(f"\n  Fragment {frag_num}:")
        print(f"    Total size:      {len(fragment)} bytes "
              f"(hdr:{len(frag_header)} + payload:{len(frag_payload)})")
        print(f"    Fragment Offset: {frag_offset_units} "
              f"(= {frag_offset_units * 8} bytes into original payload)")
        print(f"    MF flag:         {1 if mf else 0} "
              f"({'More fragments follow' if mf else 'Last fragment'})")
        print(f"    Payload bytes:   [{offset_bytes}:{offset_bytes + len(frag_payload)}]")
        print(f"    Checksum:        0x{parsed['checksum']:04X}")

        offset_bytes += len(frag_payload)

    print(f"\n  Summary: {len(original_payload)}-byte payload split into "
          f"{len(fragments)} fragments")
    print(f"  Total bytes on wire (all fragments): "
          f"{sum(len(f) for f in fragments)} bytes")
    print(f"  Overhead from extra headers: "
          f"{(len(fragments) - 1) * 20} bytes "
          f"({len(fragments) - 1} extra IP headers)")

    # HFT note
    print(f"\n  [HFT] This overhead is unacceptable in trading. A 4000-byte")
    print(f"  message creates 3 fragments = 3x the loss probability and")
    print(f"  reassembly delay. HFT systems use jumbo frames (MTU=9000)")
    print(f"  so 4000 bytes fits in a single packet.")
    print()

    return fragments, original_payload, identification


# =============================================================================
# DEMO 2: Reassemble Fragments Back Into Original Packet
# =============================================================================

def demo_reassemble_fragments(fragments=None, expected_payload=None,
                              expected_id=None):
    """
    Reassemble IP fragments back into the original packet.

    Simulates the destination host's reassembly logic:
    1. Group fragments by (src_ip, dst_ip, protocol, identification).
    2. Sort by fragment offset.
    3. Stitch payloads together.
    4. Verify total length matches.
    """
    print("=" * 70)
    print("DEMO 2: Reassemble Fragments Into Original Packet")
    print("=" * 70)

    if fragments is None:
        # Generate fragments if not provided
        fragments, expected_payload, expected_id = demo_fragment_packet()
        print()  # separator
        print("=" * 70)
        print("DEMO 2: (continued) Reassembly")
        print("=" * 70)

    # Simulate out-of-order arrival by shuffling
    import random
    rng = random.Random(42)  # deterministic for reproducibility
    arrival_order = list(range(len(fragments)))
    rng.shuffle(arrival_order)

    print(f"\n  Fragments arrive out of order: {arrival_order}")

    # Reassembly buffer: keyed by (src_ip, dst_ip, protocol, identification)
    reassembly_buffer = {}

    for i, idx in enumerate(arrival_order):
        frag = fragments[idx]
        parsed = parse_ip_header(frag)

        key = (parsed["src_ip"], parsed["dst_ip"],
               parsed["protocol"], parsed["identification"])

        if key not in reassembly_buffer:
            reassembly_buffer[key] = {
                "fragments": [],
                "total_size": None,
                "start_time": time.monotonic(),
            }

        buf = reassembly_buffer[key]
        payload = frag[parsed["ihl"]:]
        buf["fragments"].append((parsed["frag_offset_bytes"], payload, parsed["mf"]))

        # If MF=0, we know the total original payload size
        if not parsed["mf"]:
            buf["total_size"] = parsed["frag_offset_bytes"] + len(payload)

        print(f"\n  Received fragment {i+1} (original index {idx}):")
        print(f"    Offset: {parsed['frag_offset_bytes']} bytes, "
              f"Size: {len(payload)} bytes, "
              f"MF: {1 if parsed['mf'] else 0}")

    # Now reassemble
    for key, buf in reassembly_buffer.items():
        print(f"\n  Reassembling packet ID=0x{key[3]:04X} "
              f"({key[0]} -> {key[1]}, proto={key[2]}):")

        # Sort fragments by offset
        buf["fragments"].sort(key=lambda x: x[0])

        # Check for completeness
        total_size = buf["total_size"]
        if total_size is None:
            print("    ERROR: Never received last fragment (MF=0)")
            continue

        # Build reassembled payload
        reassembled = bytearray(total_size)
        received_bytes = 0

        for offset, payload, mf in buf["fragments"]:
            reassembled[offset:offset + len(payload)] = payload
            received_bytes += len(payload)
            print(f"    Placing {len(payload)} bytes at offset {offset}")

        if received_bytes == total_size:
            print(f"\n    Reassembly COMPLETE: {total_size} bytes")
        else:
            print(f"\n    Reassembly INCOMPLETE: got {received_bytes}/{total_size} bytes")
            continue

        # Verify against original
        if expected_payload is not None:
            match = bytes(reassembled) == expected_payload
            print(f"    Matches original payload: {match}")
            if not match:
                # Find first mismatch
                for j in range(min(len(reassembled), len(expected_payload))):
                    if reassembled[j] != expected_payload[j]:
                        print(f"    First mismatch at byte {j}: "
                              f"got 0x{reassembled[j]:02X}, "
                              f"expected 0x{expected_payload[j]:02X}")
                        break
    print()


# =============================================================================
# DEMO 3: Fragment Offset Calculator
# =============================================================================

def demo_fragment_offset_calculator():
    """
    Given a total payload size and MTU, calculate all fragment details.

    Shows exactly how each fragment's offset, size, and flags are set.
    Useful for interview whiteboard problems.
    """
    print("=" * 70)
    print("DEMO 3: Fragment Offset Calculator")
    print("=" * 70)

    test_cases = [
        (4000, 1500, "Standard Ethernet MTU"),
        (3200, 1000, "Small MTU (VPN tunnel)"),
        (5000, 1500, "Large payload"),
        (1480, 1500, "Fits without fragmentation"),
        (9000, 1500, "Jumbo-to-standard fragmentation"),
    ]

    for payload_size, mtu, description in test_cases:
        print(f"\n  --- {description} ---")
        print(f"  Original payload: {payload_size} bytes, MTU: {mtu} bytes")

        ip_header_size = 20
        max_payload = ((mtu - ip_header_size) // 8) * 8  # round down to 8

        if payload_size + ip_header_size <= mtu:
            print(f"  Result: NO fragmentation needed "
                  f"({payload_size + ip_header_size} <= {mtu})")
            print(f"    Fragment 1: offset=0, size={payload_size}, "
                  f"MF=0, DF=1, total={payload_size + ip_header_size}")
            continue

        fragments = []
        offset = 0
        while offset < payload_size:
            remaining = payload_size - offset
            if remaining > max_payload:
                size = max_payload
                mf = True
            else:
                size = remaining
                mf = False

            offset_units = offset // 8
            fragments.append({
                "offset_bytes": offset,
                "offset_units": offset_units,
                "size": size,
                "mf": mf,
                "total": size + ip_header_size,
            })
            offset += size

        print(f"  Max payload per fragment: {max_payload} bytes "
              f"({max_payload // 8} x 8)")
        print(f"  Number of fragments: {len(fragments)}")
        print()
        print(f"    {'Frag':<6} {'Offset(B)':<11} {'Offset(8B)':<12} "
              f"{'Payload':<9} {'MF':<4} {'Total'}")
        print(f"    {'-'*50}")
        for i, f in enumerate(fragments):
            print(f"    {i+1:<6} {f['offset_bytes']:<11} "
                  f"{f['offset_units']:<12} {f['size']:<9} "
                  f"{1 if f['mf'] else 0:<4} {f['total']}")

        total_wire = sum(f["total"] for f in fragments)
        overhead = total_wire - payload_size - ip_header_size
        print(f"\n    Total on wire: {total_wire} bytes "
              f"(original would be {payload_size + ip_header_size})")
        print(f"    Fragmentation overhead: {overhead} bytes "
              f"({len(fragments) - 1} extra IP headers)")

    print()


# =============================================================================
# DEMO 4: Path MTU Discovery Simulation
# =============================================================================

def demo_pmtud_simulation():
    """
    Simulate Path MTU Discovery (PMTUD).

    The sender starts with a large packet size and receives ICMP
    "Fragmentation Needed" messages from routers along the path.
    Each ICMP message reports the MTU of the bottleneck link.
    The sender reduces its packet size and retries until the packet
    traverses the entire path.

    No actual network access -- fully simulated with function calls.
    """
    print("=" * 70)
    print("DEMO 4: Path MTU Discovery (PMTUD) Simulation")
    print("=" * 70)

    # Define the network path with MTUs at each hop
    # Each tuple is (router_name, outgoing_link_mtu)
    path = [
        ("Sender NIC",    9000),  # jumbo frame capable
        ("Switch A",      9000),
        ("Router 1",      1500),  # bottleneck: standard Ethernet
        ("Router 2",      1500),
        ("VPN Tunnel",    1400),  # smaller MTU due to encapsulation overhead
        ("Router 3",      1500),
        ("Destination",   1500),
    ]

    print(f"\n  Network path:")
    for i, (name, mtu) in enumerate(path):
        arrow = " --> " if i < len(path) - 1 else ""
        print(f"    [{name} (MTU={mtu})]{arrow}", end="")
    print()

    # The actual path MTU is the minimum MTU along the path
    actual_path_mtu = min(mtu for _, mtu in path)
    print(f"\n  Actual Path MTU: {actual_path_mtu} bytes")
    print(f"  (The sender does not know this yet -- must discover it)")

    def simulate_send(packet_size, path):
        """
        Simulate sending a packet with DF=1 along the path.
        Returns (success, icmp_response) where icmp_response is
        None on success or (router_name, link_mtu) on failure.
        """
        for i in range(len(path) - 1):
            router_name, link_mtu = path[i + 1]
            # Check if outgoing link of current hop can carry the packet
            outgoing_mtu = path[i][1] if i == 0 else path[i][1]
            next_mtu = path[i + 1][1]

            # The check is: can the current node forward to the next?
            # Simplified: each node checks its own outgoing MTU
            if i > 0 and packet_size > path[i][1]:
                return False, (path[i][0], path[i][1])

            if packet_size > next_mtu and i + 1 < len(path) - 1:
                # Router at hop i+1 cannot forward -- reports its link MTU
                return False, (path[i + 1][0], next_mtu)

        return True, None

    # PMTUD process
    current_size = path[0][1]  # start with sender's MTU
    attempt = 0

    print(f"\n  --- PMTUD Process ---")

    while True:
        attempt += 1
        success, icmp = simulate_send(current_size, path)

        if success:
            print(f"\n  Attempt {attempt}: Send {current_size}-byte packet (DF=1)")
            print(f"    Result: SUCCESS -- packet reached destination")
            print(f"    Path MTU discovered: {current_size} bytes")
            break
        else:
            router, link_mtu = icmp
            print(f"\n  Attempt {attempt}: Send {current_size}-byte packet (DF=1)")
            print(f"    Result: DROPPED at {router}")
            print(f"    ICMP Fragmentation Needed received: next-hop MTU = {link_mtu}")
            print(f"    Action: Reduce packet size to {link_mtu}")
            current_size = link_mtu

    # Verify
    print(f"\n  Verification: discovered MTU ({current_size}) == "
          f"actual path MTU ({actual_path_mtu}): "
          f"{current_size == actual_path_mtu}")

    # HFT note on PMTUD
    print(f"\n  [HFT] In production trading networks, PMTUD is run during")
    print(f"  network setup and validation, never during live trading.")
    print(f"  MTUs are configured uniformly (usually 9000 in co-lo) so")
    print(f"  PMTUD should discover the expected MTU. Any discrepancy is")
    print(f"  a configuration error requiring immediate investigation.")
    print(f"  ICMP must NOT be blocked on trading network paths.")
    print()


# =============================================================================
# DEMO 5: Overlapping and Missing Fragment Scenarios
# =============================================================================

def demo_fragment_edge_cases():
    """
    Demonstrate what happens with overlapping and missing fragments.

    These scenarios illustrate security concerns and failure modes
    that make fragmentation dangerous and undesirable.
    """
    print("=" * 70)
    print("DEMO 5: Overlapping & Missing Fragment Scenarios")
    print("=" * 70)

    # --- Scenario A: Missing Fragment ---
    print(f"\n  --- Scenario A: Missing Fragment ---")
    print(f"  Original payload: 3000 bytes, MTU: 1500")

    payload = b"A" * 1480 + b"B" * 1480 + b"C" * 40
    identification = 0x1234

    # Create 3 fragments
    frag1_hdr = build_ip_header("10.0.0.1", "10.0.0.2", 1480, identification,
                                mf=True, fragment_offset=0, protocol=17)
    frag1 = frag1_hdr + payload[0:1480]

    frag2_hdr = build_ip_header("10.0.0.1", "10.0.0.2", 1480, identification,
                                mf=True, fragment_offset=1480 // 8, protocol=17)
    frag2 = frag2_hdr + payload[1480:2960]

    frag3_hdr = build_ip_header("10.0.0.1", "10.0.0.2", 40, identification,
                                mf=False, fragment_offset=2960 // 8, protocol=17)
    frag3 = frag3_hdr + payload[2960:3000]

    print(f"  Fragment 1: offset=0,    size=1480, MF=1")
    print(f"  Fragment 2: offset=1480, size=1480, MF=1  <-- THIS ONE IS LOST")
    print(f"  Fragment 3: offset=2960, size=40,   MF=0")

    # Simulate reassembly with fragment 2 missing
    reassembly = {}
    received = [frag1, frag3]  # fragment 2 is lost
    total_size = None
    reassembly_timeout = 30  # seconds

    for frag in received:
        parsed = parse_ip_header(frag)
        frag_payload = frag[parsed["ihl"]:]
        offset = parsed["frag_offset_bytes"]
        reassembly[offset] = frag_payload
        if not parsed["mf"]:
            total_size = offset + len(frag_payload)

    print(f"\n  Reassembly state after receiving fragments 1 and 3:")
    print(f"    Total expected size: {total_size} bytes")
    received_bytes = sum(len(v) for v in reassembly.values())
    print(f"    Bytes received:      {received_bytes} bytes")
    print(f"    Bytes missing:       {total_size - received_bytes} bytes "
          f"(offset 1480-2959)")
    print(f"\n  Result: Reassembly FAILS after {reassembly_timeout}s timeout.")
    print(f"  All received fragments are discarded. TCP will retransmit.")
    print(f"  The entire original packet is lost because of one missing fragment.")

    # --- Scenario B: Overlapping Fragments (Teardrop Attack) ---
    print(f"\n  --- Scenario B: Overlapping Fragments (Teardrop Attack) ---")
    print(f"  Attacker sends fragments with overlapping byte ranges.")

    # Normal fragment layout:
    #   Frag 1: bytes [0, 1479]
    #   Frag 2: bytes [1480, 2959]
    # Attack fragment layout (overlap):
    #   Frag 1: offset=0,   size=1480  -> bytes [0, 1479]
    #   Frag 2: offset=100, size=1480  -> bytes [800, 2279]  OVERLAP!

    normal_offset_2 = 1480
    attack_offset_2 = 100 * 8  # 800 bytes

    print(f"\n  Normal Fragment 2: offset={normal_offset_2}, covers [{normal_offset_2}, {normal_offset_2 + 1479}]")
    print(f"  Attack Fragment 2: offset={attack_offset_2}, covers [{attack_offset_2}, {attack_offset_2 + 1479}]")
    print(f"  Overlap region: [{attack_offset_2}, {1479}] = {1480 - attack_offset_2} bytes")

    print(f"\n  Different OS behaviors with overlapping fragments:")
    overlap_policies = [
        ("Linux (modern)",  "Drops overlapping fragments entirely (RFC 5722 for IPv6)"),
        ("Windows (modern)", "Drops overlapping fragments"),
        ("Old Windows/Linux", "First-fragment wins (keeps original data)"),
        ("BSD (old)",         "Last-fragment wins (overwrites with new data)"),
    ]
    for os_name, policy in overlap_policies:
        print(f"    {os_name:<20} {policy}")

    print(f"\n  [Security] Overlapping fragments have been used for attacks:")
    print(f"    - Teardrop (1997): Crafted overlaps caused integer underflow")
    print(f"      in reassembly code, crashing Windows NT/95.")
    print(f"    - Firewall evasion: First fragment has benign headers,")
    print(f"      overlapping second fragment rewrites with malicious data.")
    print(f"    - IDS evasion: Fragment overlap confuses intrusion detection")
    print(f"      systems that reassemble differently than the target OS.")

    # --- Scenario C: Duplicate Fragments ---
    print(f"\n  --- Scenario C: Duplicate Fragments ---")
    print(f"  Same fragment received multiple times (e.g., network loop).")

    reassembly_c = {}
    dupes = [frag1, frag3, frag1, frag3]  # each received twice

    for i, frag in enumerate(dupes):
        parsed = parse_ip_header(frag)
        offset = parsed["frag_offset_bytes"]
        frag_payload = frag[parsed["ihl"]:]

        if offset in reassembly_c:
            print(f"    Receive #{i+1}: offset={offset} -- DUPLICATE (ignored)")
        else:
            reassembly_c[offset] = frag_payload
            print(f"    Receive #{i+1}: offset={offset}, size={len(frag_payload)} -- stored")

    print(f"\n  Correct implementation: silently drop duplicate fragments.")
    print(f"  The reassembly buffer already has data at that offset.")

    # HFT note
    print(f"\n  [HFT] All of these failure modes are why HFT systems set DF=1")
    print(f"  and ensure packets never exceed the MTU. Fragmentation is a")
    print(f"  network misconfiguration in a properly engineered trading")
    print(f"  environment. If you see fragments on a trading network,")
    print(f"  something is wrong and needs immediate investigation.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 19: IP FRAGMENTATION & REASSEMBLY")
    print("=" * 70 + "\n")

    # Demo 1: Fragment a large packet
    fragments, original_payload, pkt_id = demo_fragment_packet()

    # Demo 2: Reassemble fragments
    demo_reassemble_fragments(fragments, original_payload, pkt_id)

    # Demo 3: Fragment offset calculator
    demo_fragment_offset_calculator()

    # Demo 4: Path MTU Discovery simulation
    demo_pmtud_simulation()

    # Demo 5: Edge cases -- overlapping and missing fragments
    demo_fragment_edge_cases()

    # Key takeaways
    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. Fragmentation splits an IP packet when it exceeds a link's MTU.
       The three key header fields are Identification (groups fragments),
       Flags (DF/MF), and Fragment Offset (in 8-byte units).

    2. Only the destination reassembles fragments -- routers never do.
       Reassembly requires buffering, timeout management, and ordering.
       If any fragment is lost, the entire original packet is lost.

    3. Fragment Offset uses 8-byte units to cover the full 65,535-byte
       IP packet range with only 13 bits. This forces all fragment
       payloads (except the last) to be multiples of 8 bytes.

    4. Path MTU Discovery (PMTUD) uses the DF bit to find the smallest
       MTU along a path. The sender sets DF=1; routers that cannot
       forward send ICMP "Fragmentation Needed" with the link MTU.

    5. Fragmentation is terrible for performance: loss amplification,
       reassembly delay, extra headers, CPU overhead, and security
       vulnerabilities (overlapping fragments, teardrop attacks).

    6. [HFT] Fragmentation is never acceptable in trading systems.
       DF=1 is always set. Jumbo frames (MTU=9000) are used in co-lo.
       PMTUD is run at setup time, not during trading. Any fragmentation
       on a live trading network is a configuration error requiring
       immediate investigation.

    7. [HFT] Kernel bypass (DPDK/OpenOnload) eliminates kernel-level
       fragmentation/reassembly entirely. The application is responsible
       for ensuring all packets fit within the MTU -- which is
       straightforward in a controlled co-location environment.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 791 — Internet Protocol — the Identification, Flags (DF/MF), and
#   Fragment Offset fields and the reassembly algorithm —
#   https://www.rfc-editor.org/rfc/rfc791
# - RFC 1191 — Path MTU Discovery — the DF-bit probing that lets hosts
#   avoid fragmentation entirely by finding the path MTU —
#   https://www.rfc-editor.org/rfc/rfc1191
# - RFC 8900 — IP Fragmentation Considered Fragile — why fragmentation
#   breaks in practice (loss amplification, firewalls, security) —
#   https://www.rfc-editor.org/rfc/rfc8900
# =============================================================================
