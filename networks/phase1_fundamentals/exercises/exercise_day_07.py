"""
Exercise Day 7: Packet Analysis
=================================
Topics: Hex dumps, packet filtering, pcap format, TCP stream reassembly,
retransmission detection. These skills are essential for debugging network
issues in HFT environments where microseconds matter.

Quiz Questions:

    1. In the pcap file format, what is the magic number that identifies
       a file as pcap (little-endian)?
       a) 0xA1B2C3D4
       b) 0xD4C3B2A1
       c) 0x0A0D0A0D
       d) 0x4D5A9000

    2. In a BPF (Berkeley Packet Filter) expression, what does
       "tcp dst port 80" match?
       a) Any TCP packet with source port 80
       b) Any TCP packet with destination port 80
       c) Any packet destined to port 80 regardless of protocol
       d) TCP packets with either source or destination port 80

    3. During TCP stream reassembly, how do you determine the correct
       order of segments?
       a) By the arrival timestamp
       b) By the TCP sequence number
       c) By the IP identification field
       d) By the TCP acknowledgment number

    4. How is a TCP retransmission identified?
       a) The RST flag is set
       b) The segment has the same sequence number as a previously seen segment
       c) The TTL is lower than the original packet
       d) The TCP window size is zero

    5. In a hex dump, what does the ASCII column show for non-printable bytes?
       a) The byte value in decimal
       b) A blank space
       c) A dot (.)
       d) A question mark (?)

    Answers: 1-a, 2-b, 3-b, 4-b, 5-c
"""

import struct
from typing import Dict, List, Optional, Tuple
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Hex Dump Display
# ============================================================================

def hexdump(data: bytes, offset: int = 0, width: int = 16) -> str:
    """
    Produce a hex dump string of the given data, similar to `xxd` or `hexdump -C`.

    Format per line:
    OOOOOOOO  HH HH HH HH HH HH HH HH  HH HH HH HH HH HH HH HH  |ASCII...........|

    Where:
    - OOOOOOOO is the offset in hex (8 digits, starting from `offset`)
    - HH are hex bytes, space-separated, in two groups of 8 (or fewer on last line)
    - ASCII shows printable chars (0x20-0x7E) and '.' for everything else
    - The ASCII section is enclosed in pipe characters: |...|

    The last line may have fewer than `width` bytes and should be padded
    so columns align.

    >>> data = b"Hello, World!\\x00\\x01\\x02"
    >>> print(hexdump(data))  # doctest: +NORMALIZE_WHITESPACE
    00000000  48 65 6c 6c 6f 2c 20 57  6f 72 6c 64 21 00 01 02  |Hello, World!...|

    Return the full hex dump as a single string (with newlines between lines).
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 2: Packet Filter
# ============================================================================

class PacketMeta:
    """Metadata for a parsed packet (simplified, no raw bytes needed)."""

    def __init__(self, src_ip: str, dst_ip: str, protocol: str,
                 src_port: int = 0, dst_port: int = 0):
        self.src_ip = src_ip
        self.dst_ip = dst_ip
        self.protocol = protocol  # "tcp", "udp", "icmp"
        self.src_port = src_port
        self.dst_port = dst_port

    def __repr__(self):
        return (f"PacketMeta({self.src_ip}:{self.src_port} -> "
                f"{self.dst_ip}:{self.dst_port} {self.protocol})")


class PacketFilter:
    """
    A simple packet filter supporting AND-combined match criteria.

    Supported filter fields (all optional, only set fields are checked):
    - src_ip: exact match on source IP
    - dst_ip: exact match on destination IP
    - protocol: exact match on protocol string (case-insensitive)
    - src_port: exact match on source port
    - dst_port: exact match on destination port
    - src_net: match source IP against a CIDR prefix (e.g., "10.0.0.0/8")
    - dst_net: match destination IP against a CIDR prefix

    All set criteria must match (AND logic) for a packet to pass the filter.

    >>> f = PacketFilter(protocol="tcp", dst_port=80)
    >>> pkt = PacketMeta("10.0.0.1", "10.0.0.2", "tcp", 12345, 80)
    >>> f.matches(pkt)
    True
    """

    def __init__(self, src_ip: str = None, dst_ip: str = None,
                 protocol: str = None, src_port: int = None,
                 dst_port: int = None, src_net: str = None,
                 dst_net: str = None):
        # TODO: Store filter criteria
        pass

    def _ip_in_cidr(self, ip: str, cidr: str) -> bool:
        """Check if an IP address falls within a CIDR range."""
        # TODO: Implement
        pass

    def matches(self, pkt: PacketMeta) -> bool:
        """Return True if the packet matches all set filter criteria."""
        # TODO: Implement
        pass


def filter_packets(packets: List[PacketMeta],
                   pkt_filter: PacketFilter) -> List[PacketMeta]:
    """Apply filter to a list of packets, return matching ones."""
    # TODO: Implement
    pass


# ============================================================================
# Exercise 3: PCAP Header Parsing
# ============================================================================

def parse_pcap_global_header(data: bytes) -> Optional[Dict]:
    """
    Parse a 24-byte pcap global header.

    Global header format (all fields little-endian unless magic says otherwise):
    - magic_number: 4 bytes (0xA1B2C3D4 = LE, 0xD4C3B2A1 = BE)
    - version_major: 2 bytes
    - version_minor: 2 bytes
    - thiszone: 4 bytes (signed, GMT offset - usually 0)
    - sigfigs: 4 bytes (accuracy of timestamps - usually 0)
    - snaplen: 4 bytes (max captured packet length)
    - network: 4 bytes (link-layer type, 1 = Ethernet)

    Return dict with keys: "byte_order" ("little" or "big"),
    "version_major", "version_minor", "snaplen", "network".
    Return None if data is too short or magic number is unrecognized.

    >>> header = struct.pack("<I2H4I", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
    >>> result = parse_pcap_global_header(header)
    >>> result["version_major"]
    2
    >>> result["snaplen"]
    65535
    """
    # TODO: Implement
    pass


def parse_pcap_packet_header(data: bytes, byte_order: str = "little") -> Optional[Dict]:
    """
    Parse a 16-byte pcap packet record header.

    Packet header format:
    - ts_sec: 4 bytes (timestamp seconds)
    - ts_usec: 4 bytes (timestamp microseconds)
    - incl_len: 4 bytes (number of bytes of packet saved in file)
    - orig_len: 4 bytes (actual length of packet on the wire)

    Return dict with keys: "ts_sec", "ts_usec", "incl_len", "orig_len".
    Return None if data is too short.
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 4: TCP Stream Reassembly
# ============================================================================

class TCPSegment:
    """Represents a single TCP segment for reassembly."""

    def __init__(self, seq: int, payload: bytes, syn: bool = False,
                 fin: bool = False):
        self.seq = seq
        self.payload = payload
        self.syn = syn
        self.fin = fin

    def __repr__(self):
        flags = []
        if self.syn:
            flags.append("SYN")
        if self.fin:
            flags.append("FIN")
        flag_str = " [" + ",".join(flags) + "]" if flags else ""
        return (f"TCPSegment(seq={self.seq}, len={len(self.payload)}"
                f"{flag_str})")


def reassemble_tcp_stream(segments: List[TCPSegment]) -> bytes:
    """
    Reassemble a TCP stream from a list of segments.

    Requirements:
    - Segments may arrive out of order; use sequence numbers to order them
    - Handle overlapping segments (use the first received data for overlaps)
    - Ignore duplicate segments (same seq number and same payload)
    - SYN consumes one sequence number but carries no payload
    - The initial sequence number (ISN) is the seq of the SYN segment
    - Data starts at ISN + 1
    - Return the reassembled byte stream (payload only, no SYN/FIN)

    >>> segments = [
    ...     TCPSegment(1000, b"", syn=True),
    ...     TCPSegment(1001, b"Hello"),
    ...     TCPSegment(1006, b", "),
    ...     TCPSegment(1008, b"World!"),
    ... ]
    >>> reassemble_tcp_stream(segments)
    b'Hello, World!'
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 5: Retransmission Detection
# ============================================================================

class TCPSegmentInfo:
    """Metadata about a TCP segment (no raw payload needed)."""

    def __init__(self, timestamp_us: int, src_ip: str, dst_ip: str,
                 src_port: int, dst_port: int, seq: int,
                 payload_len: int, syn: bool = False, fin: bool = False):
        self.timestamp_us = timestamp_us
        self.src_ip = src_ip
        self.dst_ip = dst_ip
        self.src_port = src_port
        self.dst_port = dst_port
        self.seq = seq
        self.payload_len = payload_len
        self.syn = syn
        self.fin = fin

    def flow_key(self) -> Tuple[str, str, int, int]:
        """Return a tuple identifying the unidirectional flow."""
        return (self.src_ip, self.dst_ip, self.src_port, self.dst_port)

    def __repr__(self):
        return (f"TCPSegmentInfo(t={self.timestamp_us}, "
                f"{self.src_ip}:{self.src_port}->{self.dst_ip}:{self.dst_port}, "
                f"seq={self.seq}, len={self.payload_len})")


def detect_retransmissions(segments: List[TCPSegmentInfo]) -> List[int]:
    """
    Detect retransmitted TCP segments from a sequence of segment metadata.

    A segment is a retransmission if:
    - It belongs to the same flow (same src_ip, dst_ip, src_port, dst_port)
    - Its sequence number is less than or equal to the highest sequence number
      previously seen for that flow (seq + payload_len tracks the "next expected")
    - It carries data (payload_len > 0) or is a SYN/FIN

    SYN and FIN each consume 1 sequence number.

    Return a list of indices (0-based) of retransmitted segments in the
    input list.

    >>> segments = [
    ...     TCPSegmentInfo(100, "10.0.0.1", "10.0.0.2", 5000, 80, 1000, 100),
    ...     TCPSegmentInfo(200, "10.0.0.1", "10.0.0.2", 5000, 80, 1100, 100),
    ...     TCPSegmentInfo(300, "10.0.0.1", "10.0.0.2", 5000, 80, 1000, 100),
    ...     TCPSegmentInfo(400, "10.0.0.1", "10.0.0.2", 5000, 80, 1200, 100),
    ... ]
    >>> detect_retransmissions(segments)
    [2]
    """
    # TODO: Implement
    pass


def retransmission_stats(segments: List[TCPSegmentInfo]) -> Dict:
    """
    Compute retransmission statistics.

    Return a dict with:
    - "total_segments": total number of segments
    - "retransmissions": number of retransmitted segments
    - "retransmission_rate": percentage as float (e.g., 5.0 for 5%)
    - "flows_affected": number of distinct flows that had at least one retransmission
    - "worst_flow": flow key tuple of the flow with the most retransmissions,
      or None if no retransmissions
    """
    # TODO: Implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_hexdump(data: bytes, offset: int = 0, width: int = 16) -> str:
    lines = []
    for i in range(0, len(data), width):
        chunk = data[i:i + width]
        hex_offset = f"{offset + i:08x}"

        # Build hex part in two groups
        hex_parts = []
        for j, byte in enumerate(chunk):
            hex_parts.append(f"{byte:02x}")
        # Pad if needed
        while len(hex_parts) < width:
            hex_parts.append("  ")

        left = " ".join(hex_parts[:width // 2])
        right = " ".join(hex_parts[width // 2:])
        hex_section = f"{left}  {right}"

        # ASCII part
        ascii_chars = []
        for byte in chunk:
            if 0x20 <= byte <= 0x7E:
                ascii_chars.append(chr(byte))
            else:
                ascii_chars.append(".")
        ascii_section = "".join(ascii_chars)

        lines.append(f"{hex_offset}  {hex_section}  |{ascii_section}|")
    return "\n".join(lines)


def _solution_ip_to_int(ip_str: str) -> int:
    parts = ip_str.split(".")
    return (int(parts[0]) << 24) | (int(parts[1]) << 16) | \
           (int(parts[2]) << 8) | int(parts[3])


class PacketFilterSolution:
    def __init__(self, src_ip=None, dst_ip=None, protocol=None,
                 src_port=None, dst_port=None, src_net=None, dst_net=None):
        self.src_ip = src_ip
        self.dst_ip = dst_ip
        self.protocol = protocol.lower() if protocol else None
        self.src_port = src_port
        self.dst_port = dst_port
        self.src_net = src_net
        self.dst_net = dst_net

    def _ip_in_cidr(self, ip: str, cidr: str) -> bool:
        net_str, prefix_str = cidr.split("/")
        prefix_len = int(prefix_str)
        if prefix_len == 0:
            return True
        mask = ((1 << prefix_len) - 1) << (32 - prefix_len)
        return (_solution_ip_to_int(ip) & mask) == \
               (_solution_ip_to_int(net_str) & mask)

    def matches(self, pkt: PacketMeta) -> bool:
        if self.src_ip and pkt.src_ip != self.src_ip:
            return False
        if self.dst_ip and pkt.dst_ip != self.dst_ip:
            return False
        if self.protocol and pkt.protocol.lower() != self.protocol:
            return False
        if self.src_port is not None and pkt.src_port != self.src_port:
            return False
        if self.dst_port is not None and pkt.dst_port != self.dst_port:
            return False
        if self.src_net and not self._ip_in_cidr(pkt.src_ip, self.src_net):
            return False
        if self.dst_net and not self._ip_in_cidr(pkt.dst_ip, self.dst_net):
            return False
        return True


def solution_filter_packets(packets, pkt_filter):
    return [p for p in packets if pkt_filter.matches(p)]


def solution_parse_pcap_global_header(data: bytes) -> Optional[Dict]:
    if len(data) < 24:
        return None

    magic = struct.unpack("<I", data[:4])[0]
    if magic == 0xA1B2C3D4:
        byte_order = "little"
        fmt = "<I2H4I"
    elif magic == 0xD4C3B2A1:
        byte_order = "big"
        fmt = ">I2H4I"
    else:
        return None

    fields = struct.unpack(fmt, data[:24])
    return {
        "byte_order": byte_order,
        "version_major": fields[1],
        "version_minor": fields[2],
        "snaplen": fields[5],
        "network": fields[6],
    }


def solution_parse_pcap_packet_header(
    data: bytes, byte_order: str = "little"
) -> Optional[Dict]:
    if len(data) < 16:
        return None
    fmt = "<4I" if byte_order == "little" else ">4I"
    fields = struct.unpack(fmt, data[:16])
    return {
        "ts_sec": fields[0],
        "ts_usec": fields[1],
        "incl_len": fields[2],
        "orig_len": fields[3],
    }


def solution_reassemble_tcp_stream(segments: List[TCPSegment]) -> bytes:
    # Find ISN from SYN
    isn = None
    for seg in segments:
        if seg.syn:
            isn = seg.seq
            break
    if isn is None:
        # No SYN found; use lowest seq as data start
        isn = min(s.seq for s in segments) - 1

    data_start = isn + 1

    # Build a byte buffer from segments ordered by sequence number
    # Use a dict to track which byte positions are filled
    byte_map: Dict[int, int] = {}  # absolute_position -> byte_value
    seen = set()

    for seg in segments:
        if not seg.payload:
            continue
        key = (seg.seq, seg.payload)
        if key in seen:
            continue
        seen.add(key)

        rel_start = seg.seq - data_start
        for i, byte in enumerate(seg.payload):
            pos = rel_start + i
            if pos not in byte_map:
                byte_map[pos] = byte

    if not byte_map:
        return b""

    max_pos = max(byte_map.keys())
    result = bytearray(max_pos + 1)
    for pos, val in byte_map.items():
        result[pos] = val

    return bytes(result)


def solution_detect_retransmissions(segments: List[TCPSegmentInfo]) -> List[int]:
    flow_next_seq: Dict[Tuple, int] = {}
    retransmissions = []

    for idx, seg in enumerate(segments):
        key = seg.flow_key()
        seq_len = seg.payload_len
        if seg.syn:
            seq_len += 1
        if seg.fin:
            seq_len += 1

        if seq_len == 0:
            continue

        if key in flow_next_seq:
            expected_next = flow_next_seq[key]
            if seg.seq < expected_next:
                retransmissions.append(idx)
            else:
                flow_next_seq[key] = max(expected_next, seg.seq + seq_len)
        else:
            flow_next_seq[key] = seg.seq + seq_len

    return retransmissions


def solution_retransmission_stats(segments: List[TCPSegmentInfo]) -> Dict:
    retrans_indices = solution_detect_retransmissions(segments)
    retrans_set = set(retrans_indices)

    # Count retransmissions per flow
    flow_retrans: Dict[Tuple, int] = {}
    for idx in retrans_indices:
        key = segments[idx].flow_key()
        flow_retrans[key] = flow_retrans.get(key, 0) + 1

    total = len(segments)
    retrans_count = len(retrans_indices)
    rate = (retrans_count / total * 100.0) if total > 0 else 0.0

    worst = None
    if flow_retrans:
        worst = max(flow_retrans, key=flow_retrans.get)

    return {
        "total_segments": total,
        "retransmissions": retrans_count,
        "retransmission_rate": round(rate, 2),
        "flows_affected": len(flow_retrans),
        "worst_flow": worst,
    }


# ============================================================================
# Main: run solutions and verify
# ============================================================================

if __name__ == "__main__":
    print("=== Day 7 Solutions: Packet Analysis ===\n")

    # Exercise 1: Hex dump
    test_data = b"Hello, World!\x00\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a"
    test_data += b"This is a test of the hex dump function.\xff\xfe\xfd"
    print("--- Hex Dump ---")
    print(solution_hexdump(test_data))

    # Exercise 2: Packet filter
    print("\n--- Packet Filter ---")
    packets = [
        PacketMeta("10.0.0.1", "10.0.0.2", "tcp", 12345, 80),
        PacketMeta("10.0.0.1", "10.0.0.3", "udp", 54321, 53),
        PacketMeta("10.0.0.2", "10.0.0.1", "tcp", 80, 12345),
        PacketMeta("192.168.1.1", "10.0.0.1", "tcp", 5000, 443),
        PacketMeta("10.0.0.5", "10.0.0.6", "icmp"),
    ]

    f1 = PacketFilterSolution(protocol="tcp", dst_port=80)
    matched = solution_filter_packets(packets, f1)
    print(f"  Filter(tcp, dst_port=80): {matched}")

    f2 = PacketFilterSolution(src_net="10.0.0.0/8", protocol="tcp")
    matched = solution_filter_packets(packets, f2)
    print(f"  Filter(src_net=10.0.0.0/8, tcp): {matched}")

    f3 = PacketFilterSolution(protocol="icmp")
    matched = solution_filter_packets(packets, f3)
    print(f"  Filter(icmp): {matched}")

    # Exercise 3: PCAP parsing
    print("\n--- PCAP Header ---")
    pcap_header = struct.pack("<I2H4I", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
    parsed = solution_parse_pcap_global_header(pcap_header)
    print(f"  Global header: {parsed}")

    pkt_header = struct.pack("<4I", 1609459200, 123456, 100, 100)
    parsed_pkt = solution_parse_pcap_packet_header(pkt_header)
    print(f"  Packet header: {parsed_pkt}")

    # Exercise 4: TCP reassembly
    print("\n--- TCP Stream Reassembly ---")
    segments = [
        TCPSegment(1000, b"", syn=True),
        TCPSegment(1008, b"World!"),
        TCPSegment(1001, b"Hello"),
        TCPSegment(1006, b", "),
        TCPSegment(1001, b"Hello"),  # duplicate
    ]
    result = solution_reassemble_tcp_stream(segments)
    print(f"  Reassembled: {result}")

    # Out-of-order with overlap
    segments2 = [
        TCPSegment(5000, b"", syn=True),
        TCPSegment(5011, b"DEFGH"),
        TCPSegment(5001, b"ABCDE"),
        TCPSegment(5006, b"FGHIJ"),
        TCPSegment(5004, b"DEFG"),  # overlapping
    ]
    result2 = solution_reassemble_tcp_stream(segments2)
    print(f"  Reassembled (overlap): {result2}")

    # Exercise 5: Retransmission detection
    print("\n--- Retransmission Detection ---")
    seg_infos = [
        TCPSegmentInfo(100, "10.0.0.1", "10.0.0.2", 5000, 80, 1000, 100),
        TCPSegmentInfo(200, "10.0.0.1", "10.0.0.2", 5000, 80, 1100, 100),
        TCPSegmentInfo(300, "10.0.0.1", "10.0.0.2", 5000, 80, 1000, 100),  # retrans
        TCPSegmentInfo(400, "10.0.0.1", "10.0.0.2", 5000, 80, 1200, 100),
        TCPSegmentInfo(500, "10.0.0.1", "10.0.0.2", 5000, 80, 1100, 100),  # retrans
        TCPSegmentInfo(600, "10.0.0.3", "10.0.0.4", 6000, 443, 2000, 200),
        TCPSegmentInfo(700, "10.0.0.3", "10.0.0.4", 6000, 443, 2200, 200),
    ]
    retrans = solution_detect_retransmissions(seg_infos)
    print(f"  Retransmitted indices: {retrans}")

    stats = solution_retransmission_stats(seg_infos)
    print(f"  Stats: {stats}")
