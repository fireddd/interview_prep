"""
Day 7: Packet Analysis
======================
Topics Covered:
    1. Packet capture concepts (promiscuous mode, BPF, sniffing architecture)
    2. Capture filters vs display filters
    3. Hex dump format and interpretation
    4. TCP stream reassembly from individual segments
    5. Pcap file format (global header + packet records)
    6. Packet timing analysis and anomaly detection

=============================================================================
SECTION 1: PACKET CAPTURE ARCHITECTURE
=============================================================================

How packets flow from the wire to your analysis tool:

    +-------------------+
    |   Network Wire    |  Physical medium (fiber, copper, air)
    +--------+----------+
             |
             v
    +--------+----------+
    |       NIC         |  Network Interface Card
    | (promiscuous mode)|  Normal: only frames addressed to this MAC
    +--------+----------+  Promiscuous: ALL frames on the segment
             |
             v
    +--------+----------+
    |   Kernel Network  |
    |     Stack         |  Copies packets before normal processing
    +--------+----------+
             |
             v
    +--------+----------+
    |   BPF (Berkeley   |  In-kernel bytecode VM that filters packets
    |  Packet Filter)   |  BEFORE they are copied to userspace.
    +--------+----------+  Rejects non-matching packets early = performance.
             |
             v
    +--------+----------+
    |   Capture Buffer  |  Ring buffer in kernel memory
    |   (mmap'd)        |  Userspace reads via mmap for zero-copy
    +--------+----------+
             |
             v
    +--------+----------+
    |   libpcap / OS    |  Portable API (pcap_open_live, pcap_next, etc.)
    |   capture API     |
    +--------+----------+
             |
             v
    +--------+----------+
    |  Wireshark/tcpdump|  Display filters applied HERE (post-capture)
    |  / custom tool    |
    +-------------------+

PROMISCUOUS MODE
----------------
- Normal mode: NIC discards frames not addressed to its MAC or broadcast.
- Promiscuous mode: NIC passes ALL frames to the kernel.
- On a switched network, you only see your own traffic + broadcast/multicast
  UNLESS the switch is configured for port mirroring (SPAN port).
- HFT relevance: kernel bypass (DPDK, Solarflare OpenOnload) skips the
  kernel entirely. Capture must happen at NIC level or via a TAP device.

BPF (BERKELEY PACKET FILTER)
-----------------------------
- A bytecode VM that runs inside the kernel.
- Capture filter expressions (e.g., "tcp port 80") compile to BPF bytecodes.
- The kernel executes BPF on each packet; only matching packets are copied
  to the capture buffer. This avoids expensive kernel-to-userspace copies
  for irrelevant traffic.
- Modern variant: eBPF -- extended BPF, used for tracing, security, networking.
- BPF programs are verified for safety (no infinite loops, bounded memory).

CAPTURE FILTERS vs DISPLAY FILTERS
------------------------------------
  +-------------------+-----------------------------+--------------------------+
  | Property          | Capture Filter              | Display Filter           |
  +-------------------+-----------------------------+--------------------------+
  | When applied      | During capture (in kernel)  | After capture (in tool)  |
  | Syntax            | BPF syntax (tcpdump-style)  | Tool-specific (Wireshark)|
  | Performance       | Reduces I/O and storage     | No I/O benefit           |
  | Reversibility     | Lost packets are GONE       | Can always remove filter |
  | Example           | "tcp port 443"              | "tcp.port == 443"        |
  | HFT rule          | Capture everything on the   | Filter in post-analysis  |
  |                   | relevant interface; filter  | to isolate specific      |
  |                   | only if volume is too high  | flows                    |
  +-------------------+-----------------------------+--------------------------+

  HFT interview note: In production, firms often use hardware TAPs + full
  packet capture appliances (Endace, cPacket). Capture filters are dangerous
  because you lose data you might need for post-trade forensics.

=============================================================================
SECTION 2: HEX DUMP FORMAT
=============================================================================

    Standard hex dump layout (Wireshark / xxd / tcpdump -X style):

    Offset    Hex bytes (16 per line)                          ASCII
    ------    ------------------------------------------       ----------------
    00000000  45 00 00 3c 1c 46 40 00  40 06 b1 e6 ac 10 0a 63  E..<.F@.@......c
    00000010  ac 10 0a 0c 00 50 c3 58  00 00 00 00 a0 02 fa f0  .....P.X........
    00000020  00 00 00 00 02 04 05 b4  04 02 08 0a 00 08 9a 4c  ...............L

    - Offset: byte position from start of captured data (hex)
    - Hex: 16 bytes per line, split into two groups of 8 for readability
    - ASCII: printable chars shown as-is; non-printable replaced with '.'
    - Reading hex dumps is essential for debugging protocol issues,
      verifying checksums, and analyzing malformed packets.

=============================================================================
SECTION 3: TCP STREAM REASSEMBLY
=============================================================================

    TCP delivers an ordered byte stream, but packets arrive as individual
    segments that may be out-of-order, duplicated, or retransmitted.

    Stream reassembly process:

    Segment 1: seq=1000, len=100, data="GET / HTTP..."
    Segment 2: seq=1100, len=200, data="Host: exam..."
    Segment 3: seq=1000, len=100, data="GET / HTTP..."   <-- retransmit!
    Segment 4: seq=1500, len=150, data="...more data..." <-- gap at 1300!
    Segment 5: seq=1300, len=200, data="...fills gap..."

    Reassembly buffer (ordered by sequence number):
    +------+------+------+------+------+
    | 1000 | 1100 | 1300 | 1500 |      |
    | 100B | 200B | 200B | 150B |      |
    +------+------+------+------+------+
    Contiguous from 1000 to 1650: deliver to application.

    Key details:
    - Duplicate segments (same seq+len) are discarded.
    - Overlapping segments require policy (prefer old data or new data).
    - Gaps block delivery until filled (or connection times out).

=============================================================================
SECTION 4: PCAP FILE FORMAT
=============================================================================

    Global Header (24 bytes):
    +-------+-------+-------+-------+-------+-------+
    | Magic | Major | Minor | TZ    | Sig   | Snap  |
    | Number| Ver   | Ver   | Offset| Figs  | Len   |
    | 4B    | 2B    | 2B    | 4B    | 4B    | 4B    |
    +-------+-------+-------+-------+-------+-------+
    | Network/Link Layer Type (4B)                   |
    +------------------------------------------------+

    Magic Number: 0xa1b2c3d4 (little-endian) or 0xd4c3b2a1 (big-endian)
                  Used to detect byte order of the file.
    Snap Len:     Maximum bytes captured per packet (commonly 65535 or 262144)
    Link Type:    1 = Ethernet, 113 = Linux cooked capture, etc.

    Per-Packet Record:
    +----------+----------+----------+----------+
    | Timestamp | Timestamp | Captured | Original |
    | (seconds) | (usec)   | Length   | Length   |
    | 4B        | 4B       | 4B      | 4B       |
    +----------+----------+----------+----------+
    | Packet Data (Captured Length bytes)         |
    +--------------------------------------------+

    If Captured Length < Original Length, the packet was truncated
    (snap length was smaller than the actual packet).

=============================================================================
SECTION 5: INTERVIEW Q&A -- HFT FOCUS (HRT, Jane Street, Jump Trading)
=============================================================================

Q1: How does BPF work, and why does it matter for packet capture performance?

A1: BPF is a bytecode virtual machine embedded in the kernel. When you set a
    capture filter like "tcp port 80", libpcap compiles this expression into
    BPF bytecodes. The kernel runs these bytecodes on every incoming packet.
    Only packets that pass the filter are copied to the userspace capture
    buffer. This is critical because the kernel-to-userspace copy is expensive
    (context switch + memory copy). On a busy 10G link, filtering in-kernel
    can be the difference between capturing at line rate vs dropping packets.
    Modern eBPF extends this for programmable networking (XDP), security, and
    tracing.

Q2: What is the difference between capture filters and display filters?

A2: Capture filters (BPF syntax) run in the kernel DURING capture and
    permanently discard non-matching packets -- you can never get them back.
    Display filters (Wireshark syntax) run in the tool AFTER capture and
    merely hide packets from view -- removing the filter shows them again.
    In HFT forensics, the standard practice is to capture everything and
    filter in post-analysis, because you never know which packet will explain
    a latency spike or missing fill.

Q3: How do you identify retransmissions in a packet capture?

A3: A retransmission is a segment with the same sequence number and payload
    length as a previously seen segment on the same TCP connection (same
    4-tuple: src_ip, dst_ip, src_port, dst_port). Wireshark flags these
    automatically. Manually: track the highest sequence number seen per
    connection; any segment with seq < highest_seen + len is a retransmit
    (or out-of-order). Distinguishing retransmit from out-of-order requires
    timing: if the duplicate arrives quickly, it is likely out-of-order;
    if it arrives after ~RTO (retransmission timeout), it is a retransmit.
    In HFT, retransmissions indicate network congestion, switch buffer
    overflow, or NIC ring buffer drops -- all latency killers.

Q4: How does TCP stream reassembly handle out-of-order segments?

A4: The receiver maintains a reassembly buffer indexed by sequence number.
    Segments are placed at their correct position regardless of arrival order.
    The receiver tracks the "left edge" -- the next expected byte. When
    segments fill the gap up to the left edge, contiguous data is delivered
    to the application and the left edge advances. Selective ACKs (SACK)
    inform the sender which segments arrived, allowing it to retransmit
    only the missing ones. In HFT, out-of-order delivery is often caused by
    ECMP (Equal Cost Multi-Path) routing where different paths have different
    latencies.

Q5: What is promiscuous mode and when would you NOT want it?

A5: Promiscuous mode tells the NIC to pass all frames to the kernel, not
    just those addressed to the NIC's MAC. You would NOT want it when:
    (a) security policy prohibits sniffing other hosts' traffic,
    (b) you only care about your own traffic and want to reduce capture
    volume, (c) on a switched network it adds no value anyway (you only
    see your own unicast traffic unless port mirroring is configured).
    In HFT, dedicated capture NICs on SPAN ports always run promiscuous.

Q6: What is the pcap magic number and why does it exist?

A6: The magic number 0xa1b2c3d4 (or byte-swapped 0xd4c3b2a1) at the start
    of a pcap file serves two purposes: (1) identifies the file as pcap
    format, and (2) reveals the byte order of all multi-byte fields in the
    file. If you read 0xa1b2c3d4, the file uses the same endianness as your
    machine; if you read 0xd4c3b2a1, you need to byte-swap all fields.
    The nanosecond-resolution variant uses 0xa1b23c4d.

Q7: In an HFT environment, what are the limitations of software packet
    capture and what alternatives exist?

A7: Software capture (libpcap/tcpdump) has several limitations:
    - Kernel processing adds variable latency to timestamps (microseconds).
    - Interrupt coalescing causes groups of packets to share timestamps.
    - Under high load, the kernel drops packets (ring buffer overflow).
    - Context switches between kernel and userspace add overhead.
    Alternatives: (1) Hardware timestamping via NIC (Solarflare, Mellanox)
    provides nanosecond-accurate timestamps at the NIC level. (2) Hardware
    TAPs (Endace) capture at line rate with hardware timestamps. (3) Kernel
    bypass (DPDK, ef_vi) polls the NIC directly, eliminating interrupts.
    (4) FPGA-based capture for sub-microsecond precision.
"""

import struct
import time
import collections

# =============================================================================
# DEMO 1: Creating Hex Dumps from Raw Bytes
# =============================================================================

def demo_hex_dump():
    """
    Demonstrates creating a hex dump view like Wireshark / xxd.
    This is the fundamental skill for reading raw packet data.
    """
    print("=" * 60)
    print("DEMO 1: HEX DUMP VIEWER")
    print("=" * 60)

    def hexdump(data, offset=0):
        """
        Produce a hex dump of bytes, similar to Wireshark's hex pane.

        Format per line:
          OFFSET   HEX1 HEX2 ... HEX8  HEX9 ... HEX16  |ASCII...........|
        """
        lines = []
        for i in range(0, len(data), 16):
            chunk = data[i:i+16]
            hex_part_left = ' '.join(f'{b:02x}' for b in chunk[:8])
            hex_part_right = ' '.join(f'{b:02x}' for b in chunk[8:])
            # Pad so columns align when chunk < 16 bytes
            hex_part_left = hex_part_left.ljust(23)
            hex_part_right = hex_part_right.ljust(23)
            ascii_part = ''.join(
                chr(b) if 32 <= b < 127 else '.' for b in chunk
            )
            lines.append(
                f'{offset + i:08x}  {hex_part_left}  {hex_part_right}  |{ascii_part}|'
            )
        return '\n'.join(lines)

    # Simulate an Ethernet + IPv4 + TCP SYN packet (simplified)
    # Ethernet header (14 bytes)
    eth_header = bytes([
        0xff, 0xff, 0xff, 0xff, 0xff, 0xff,  # dst MAC (broadcast)
        0x00, 0x1a, 0x2b, 0x3c, 0x4d, 0x5e,  # src MAC
        0x08, 0x00,                            # EtherType: IPv4
    ])

    # IPv4 header (20 bytes, no options)
    ip_header = bytes([
        0x45, 0x00, 0x00, 0x3c,  # ver+IHL, DSCP, total length=60
        0x1c, 0x46, 0x40, 0x00,  # ID, flags+frag offset (DF set)
        0x40, 0x06, 0xb1, 0xe6,  # TTL=64, protocol=TCP, checksum
        0xc0, 0xa8, 0x01, 0x0a,  # src IP: 192.168.1.10
        0xc0, 0xa8, 0x01, 0x01,  # dst IP: 192.168.1.1
    ])

    # TCP header (20 bytes, SYN)
    tcp_header = bytes([
        0xc3, 0x58, 0x00, 0x50,  # src port=50008, dst port=80
        0x00, 0x00, 0x00, 0x01,  # seq number=1
        0x00, 0x00, 0x00, 0x00,  # ack number=0
        0x50, 0x02, 0xff, 0xff,  # data offset=5, SYN flag, window=65535
        0x00, 0x00, 0x00, 0x00,  # checksum=0, urgent ptr=0
    ])

    # Payload
    payload = b'GET / HTTP/1.1\r\nHost: example.com\r\n\r\n'

    packet = eth_header + ip_header + tcp_header + payload
    print(f"\nPacket ({len(packet)} bytes):\n")
    print(hexdump(packet))

    # Show how to decode specific fields from the hex dump
    print(f"\nDecoding key fields from hex:")
    print(f"  EtherType:   0x{packet[12]:02x}{packet[13]:02x} -> "
          f"{'IPv4' if packet[12:14] == bytes([0x08, 0x00]) else 'other'}")
    print(f"  IP src:      {packet[26]}.{packet[27]}.{packet[28]}.{packet[29]}")
    print(f"  IP dst:      {packet[30]}.{packet[31]}.{packet[32]}.{packet[33]}")
    src_port = struct.unpack('!H', packet[34:36])[0]
    dst_port = struct.unpack('!H', packet[36:38])[0]
    print(f"  TCP src port: {src_port}")
    print(f"  TCP dst port: {dst_port}")
    tcp_flags = packet[47]
    flag_names = []
    if tcp_flags & 0x02: flag_names.append("SYN")
    if tcp_flags & 0x10: flag_names.append("ACK")
    if tcp_flags & 0x01: flag_names.append("FIN")
    if tcp_flags & 0x04: flag_names.append("RST")
    if tcp_flags & 0x08: flag_names.append("PSH")
    print(f"  TCP flags:    0x{tcp_flags:02x} [{', '.join(flag_names)}]")
    print()


# =============================================================================
# DEMO 2: Parsing Pcap File Header Format
# =============================================================================

def demo_pcap_parser():
    """
    Demonstrates parsing the pcap global header and packet record headers
    using struct. We create a synthetic pcap in memory and parse it back.
    """
    print("=" * 60)
    print("DEMO 2: PCAP FILE FORMAT PARSER")
    print("=" * 60)

    # --- Build a synthetic pcap file in memory ---
    PCAP_MAGIC = 0xa1b2c3d4
    PCAP_VERSION_MAJOR = 2
    PCAP_VERSION_MINOR = 4
    PCAP_THISZONE = 0
    PCAP_SIGFIGS = 0
    PCAP_SNAPLEN = 65535
    PCAP_LINKTYPE = 1  # Ethernet

    # Global header: 24 bytes
    global_header = struct.pack('<IHHiIII',
        PCAP_MAGIC,
        PCAP_VERSION_MAJOR,
        PCAP_VERSION_MINOR,
        PCAP_THISZONE,
        PCAP_SIGFIGS,
        PCAP_SNAPLEN,
        PCAP_LINKTYPE,
    )

    # Create two fake packets
    packets = [
        b'\x00' * 14 + b'\x45\x00\x00\x28' + b'\x00' * 16 + b'Hello',
        b'\x00' * 14 + b'\x45\x00\x00\x2c' + b'\x00' * 16 + b'World!!!',
    ]

    pcap_data = bytearray(global_header)
    base_ts = int(time.time())

    for i, pkt in enumerate(packets):
        ts_sec = base_ts + i
        ts_usec = (i + 1) * 100000  # staggered microseconds
        caplen = len(pkt)
        origlen = len(pkt)
        record_header = struct.pack('<IIII', ts_sec, ts_usec, caplen, origlen)
        pcap_data.extend(record_header)
        pcap_data.extend(pkt)

    pcap_bytes = bytes(pcap_data)

    # --- Parse it back ---
    print(f"\nPcap data size: {len(pcap_bytes)} bytes\n")

    # Parse global header
    ghdr = struct.unpack_from('<IHHiIII', pcap_bytes, 0)
    magic, vmaj, vmin, tz, sigfigs, snaplen, linktype = ghdr

    endian = '<'  # little-endian
    if magic == 0xa1b2c3d4:
        byte_order = "Little-endian (native)"
    elif magic == 0xd4c3b2a1:
        byte_order = "Big-endian (swapped)"
        endian = '>'
    else:
        byte_order = f"Unknown magic: 0x{magic:08x}"

    print("Global Header:")
    print(f"  Magic number:  0x{magic:08x} ({byte_order})")
    print(f"  Version:       {vmaj}.{vmin}")
    print(f"  Snap length:   {snaplen}")
    print(f"  Link type:     {linktype} ({'Ethernet' if linktype == 1 else 'other'})")

    # Parse packet records
    offset = 24  # after global header
    pkt_num = 0
    print(f"\nPacket Records:")
    while offset + 16 <= len(pcap_bytes):
        ts_sec, ts_usec, caplen, origlen = struct.unpack_from(
            f'{endian}IIII', pcap_bytes, offset
        )
        offset += 16

        if offset + caplen > len(pcap_bytes):
            print(f"  [truncated file at packet {pkt_num + 1}]")
            break

        pkt_data = pcap_bytes[offset:offset + caplen]
        offset += caplen
        pkt_num += 1

        truncated = " [TRUNCATED]" if caplen < origlen else ""
        print(f"  Packet {pkt_num}: ts={ts_sec}.{ts_usec:06d}, "
              f"caplen={caplen}, origlen={origlen}{truncated}")
        print(f"    First 20 bytes (hex): {pkt_data[:20].hex()}")

    print(f"\nTotal packets parsed: {pkt_num}")
    print()


# =============================================================================
# DEMO 3: BPF-like Filter Engine
# =============================================================================

def demo_bpf_filter():
    """
    Demonstrates building and applying BPF-like filters on packet data.
    We implement a simple filter language that compiles to predicate
    functions, mimicking how tcpdump filters work conceptually.
    """
    print("=" * 60)
    print("DEMO 3: BPF-LIKE PACKET FILTER ENGINE")
    print("=" * 60)

    # Simulated parsed packet structure (what BPF operates on after
    # accessing raw bytes at fixed offsets)
    Packet = collections.namedtuple('Packet', [
        'src_ip', 'dst_ip', 'protocol', 'src_port', 'dst_port',
        'tcp_flags', 'length', 'timestamp'
    ])

    # Generate test traffic
    test_packets = [
        Packet('10.0.1.5',   '10.0.1.1',   'TCP', 50001, 80,   0x02, 60,  0.000),
        Packet('10.0.1.1',   '10.0.1.5',   'TCP', 80,    50001,0x12, 60,  0.001),
        Packet('10.0.1.5',   '10.0.1.1',   'TCP', 50001, 80,   0x10, 52,  0.002),
        Packet('10.0.1.5',   '10.0.1.1',   'TCP', 50001, 80,   0x18, 150, 0.003),
        Packet('10.0.1.5',   '10.0.1.1',   'UDP', 12345, 53,   0x00, 70,  0.004),
        Packet('10.0.1.1',   '10.0.1.5',   'UDP', 53,    12345,0x00, 200, 0.005),
        Packet('10.0.2.100', '10.0.1.5',   'TCP', 443,   60001,0x18, 1500,0.006),
        Packet('10.0.1.5',   '10.0.2.100', 'TCP', 60001, 443,  0x10, 52,  0.007),
        Packet('10.0.1.5',   '10.0.1.1',   'TCP', 50002, 8080, 0x02, 60,  0.008),
        Packet('10.0.1.1',   '10.0.1.5',   'TCP', 8080,  50002,0x14, 52,  0.009),
    ]

    def compile_filter(filter_expr):
        """
        Compile a simple BPF-like filter string into a predicate function.
        Supports:
            tcp, udp               -- protocol match
            port <n>               -- src or dst port match
            src port <n>           -- source port match
            dst port <n>           -- dest port match
            host <ip>              -- src or dst IP match
            src host <ip>          -- source IP match
            dst host <ip>          -- dest IP match
            and, or                -- logical operators
            tcp[tcpflags] & <val>  -- TCP flags check (simplified)
        """
        tokens = filter_expr.lower().split()

        def parse(tokens, pos=0):
            predicate, pos = parse_atom(tokens, pos)

            while pos < len(tokens):
                if tokens[pos] == 'and':
                    right, pos = parse_atom(tokens, pos + 1)
                    left_pred = predicate
                    right_pred = right
                    predicate = lambda p, l=left_pred, r=right_pred: l(p) and r(p)
                elif tokens[pos] == 'or':
                    right, pos = parse_atom(tokens, pos + 1)
                    left_pred = predicate
                    right_pred = right
                    predicate = lambda p, l=left_pred, r=right_pred: l(p) or r(p)
                else:
                    break
            return predicate, pos

        def parse_atom(tokens, pos):
            if tokens[pos] == 'tcp':
                return (lambda p: p.protocol == 'TCP'), pos + 1
            elif tokens[pos] == 'udp':
                return (lambda p: p.protocol == 'UDP'), pos + 1
            elif tokens[pos] == 'port':
                port_val = int(tokens[pos + 1])
                return (lambda p, pv=port_val: p.src_port == pv or p.dst_port == pv), pos + 2
            elif tokens[pos] == 'src' and tokens[pos + 1] == 'port':
                port_val = int(tokens[pos + 2])
                return (lambda p, pv=port_val: p.src_port == pv), pos + 3
            elif tokens[pos] == 'dst' and tokens[pos + 1] == 'port':
                port_val = int(tokens[pos + 2])
                return (lambda p, pv=port_val: p.dst_port == pv), pos + 3
            elif tokens[pos] == 'host':
                host_val = tokens[pos + 1]
                return (lambda p, hv=host_val: p.src_ip == hv or p.dst_ip == hv), pos + 2
            elif tokens[pos] == 'src' and tokens[pos + 1] == 'host':
                host_val = tokens[pos + 2]
                return (lambda p, hv=host_val: p.src_ip == hv), pos + 3
            elif tokens[pos] == 'dst' and tokens[pos + 1] == 'host':
                host_val = tokens[pos + 2]
                return (lambda p, hv=host_val: p.dst_ip == hv), pos + 3
            else:
                raise ValueError(f"Unknown filter token at position {pos}: {tokens[pos]}")

        predicate, _ = parse(tokens)
        return predicate

    # Apply various filters
    filters = [
        ("tcp",                              "TCP packets only"),
        ("udp",                              "UDP packets only"),
        ("tcp and port 80",                  "TCP traffic on port 80"),
        ("dst host 10.0.2.100",              "Traffic to 10.0.2.100"),
        ("tcp and src port 80 or src port 8080",
                                             "TCP from port 80 or 8080"),
    ]

    for filter_expr, description in filters:
        predicate = compile_filter(filter_expr)
        matches = [p for p in test_packets if predicate(p)]
        print(f"\n  Filter: '{filter_expr}'")
        print(f"  Desc:   {description}")
        print(f"  Matches: {len(matches)}/{len(test_packets)} packets")
        for m in matches:
            flags_str = ""
            if m.protocol == 'TCP':
                fl = []
                if m.tcp_flags & 0x02: fl.append("SYN")
                if m.tcp_flags & 0x10: fl.append("ACK")
                if m.tcp_flags & 0x04: fl.append("RST")
                if m.tcp_flags & 0x08: fl.append("PSH")
                if m.tcp_flags & 0x01: fl.append("FIN")
                flags_str = f" [{'+'.join(fl)}]"
            print(f"    {m.src_ip}:{m.src_port} -> {m.dst_ip}:{m.dst_port} "
                  f"{m.protocol}{flags_str} len={m.length}")
    print()


# =============================================================================
# DEMO 4: TCP Stream Reassembly
# =============================================================================

def demo_tcp_stream_reassembly():
    """
    Demonstrates reconstructing a TCP byte stream from individual segments
    that arrive out of order, with duplicates and retransmissions.
    """
    print("=" * 60)
    print("DEMO 4: TCP STREAM REASSEMBLY")
    print("=" * 60)

    TCPSegment = collections.namedtuple('TCPSegment', [
        'seq', 'data', 'flags', 'arrival_time'
    ])

    class TCPStreamReassembler:
        """
        Reassembles a TCP byte stream from segments.
        Handles out-of-order delivery, duplicates, and overlaps.
        """
        def __init__(self, initial_seq):
            self.initial_seq = initial_seq
            self.next_expected = initial_seq  # left edge of reassembly window
            self.buffer = {}  # seq -> data (for out-of-order segments)
            self.stream = bytearray()  # reassembled contiguous data
            self.duplicates = 0
            self.out_of_order = 0
            self.segments_processed = 0

        def add_segment(self, segment):
            """
            Add a segment to the reassembly buffer.
            Returns the number of new bytes delivered to the stream.
            """
            self.segments_processed += 1
            seq = segment.seq
            data = segment.data

            if not data:  # pure ACK or control segment
                return 0

            end_seq = seq + len(data)

            # Check for duplicate (already fully received)
            if end_seq <= self.next_expected:
                self.duplicates += 1
                return 0

            # Check if this is out of order
            if seq > self.next_expected:
                self.out_of_order += 1

            # Handle partial overlap with already-delivered data
            if seq < self.next_expected:
                overlap = self.next_expected - seq
                data = data[overlap:]
                seq = self.next_expected

            # Store in reassembly buffer
            self.buffer[seq] = data

            # Try to advance the contiguous stream
            delivered = 0
            while self.next_expected in self.buffer:
                chunk = self.buffer.pop(self.next_expected)
                self.stream.extend(chunk)
                delivered += len(chunk)
                self.next_expected += len(chunk)

            return delivered

        def get_stream(self):
            return bytes(self.stream)

        def get_gaps(self):
            """Return list of gaps in the reassembly buffer."""
            if not self.buffer:
                return []
            gaps = []
            sorted_seqs = sorted(self.buffer.keys())
            if self.next_expected < sorted_seqs[0]:
                gaps.append((self.next_expected, sorted_seqs[0]))
            for i in range(len(sorted_seqs) - 1):
                end_of_current = sorted_seqs[i] + len(self.buffer[sorted_seqs[i]])
                if end_of_current < sorted_seqs[i + 1]:
                    gaps.append((end_of_current, sorted_seqs[i + 1]))
            return gaps

    # Simulate a TCP conversation with realistic issues
    initial_seq = 1000

    # HTTP request fragmented into segments, arriving out of order
    full_request = (
        b"GET /api/v1/market/quotes HTTP/1.1\r\n"
        b"Host: feed.exchange.com\r\n"
        b"Connection: keep-alive\r\n"
        b"Accept: application/json\r\n"
        b"\r\n"
    )

    # Split into chunks and create segments with various arrival scenarios
    chunks = [
        full_request[0:35],    # "GET /api/v1/market/quotes HTTP/1.1\r\n"
        full_request[35:60],   # "Host: feed.exchange.com\r\n"
        full_request[60:85],   # "Connection: keep-alive\r\n"
        full_request[85:111],  # "Accept: application/json\r\n"
        full_request[111:],    # "\r\n"
    ]

    # Segments arrive in this order (simulating network effects):
    segments = [
        # Segment 1 arrives first (in order)
        TCPSegment(seq=1000, data=chunks[0], flags=0x18, arrival_time=0.000100),
        # Segment 3 arrives before segment 2 (out of order!)
        TCPSegment(seq=1060, data=chunks[2], flags=0x18, arrival_time=0.000250),
        # Segment 2 arrives (fills the gap)
        TCPSegment(seq=1035, data=chunks[1], flags=0x18, arrival_time=0.000400),
        # Segment 1 retransmitted (duplicate!)
        TCPSegment(seq=1000, data=chunks[0], flags=0x18, arrival_time=0.000500),
        # Segment 5 arrives (out of order, gap at segment 4)
        TCPSegment(seq=1111, data=chunks[4], flags=0x18, arrival_time=0.000600),
        # Segment 4 arrives (fills last gap)
        TCPSegment(seq=1085, data=chunks[3], flags=0x18, arrival_time=0.000800),
    ]

    reassembler = TCPStreamReassembler(initial_seq)

    print(f"\nInitial sequence number: {initial_seq}")
    print(f"Expected full stream: {len(full_request)} bytes\n")

    for i, seg in enumerate(segments):
        delivered = reassembler.add_segment(seg)
        flags = []
        if seg.flags & 0x08: flags.append("PSH")
        if seg.flags & 0x10: flags.append("ACK")
        gaps = reassembler.get_gaps()
        gap_str = f", gaps: {gaps}" if gaps else ", no gaps"

        status = ""
        if delivered > 0:
            status = f"-> delivered {delivered} bytes"
        elif seg.seq + len(seg.data) <= reassembler.next_expected and seg.data:
            status = "-> DUPLICATE (discarded)"
        elif seg.seq > reassembler.next_expected:
            status = "-> buffered (out-of-order)"

        print(f"  [{i+1}] t={seg.arrival_time:.6f} seq={seg.seq} len={len(seg.data):3d} "
              f"{status}{gap_str}")

    print(f"\nReassembly statistics:")
    print(f"  Segments processed:  {reassembler.segments_processed}")
    print(f"  Duplicates detected: {reassembler.duplicates}")
    print(f"  Out-of-order:        {reassembler.out_of_order}")
    print(f"  Stream bytes:        {len(reassembler.get_stream())}")
    print(f"  Complete:            {reassembler.get_stream() == full_request}")

    print(f"\nReassembled stream:")
    print("-" * 40)
    print(reassembler.get_stream().decode('ascii'))
    print("-" * 40)
    print()


# =============================================================================
# DEMO 5: Packet Timing Analysis and Anomaly Detection
# =============================================================================

def demo_timing_analysis():
    """
    Demonstrates analyzing packet timing to detect retransmissions,
    out-of-order delivery, and latency anomalies -- critical for HFT
    network debugging.
    """
    print("=" * 60)
    print("DEMO 5: PACKET TIMING AND ANOMALY DETECTION")
    print("=" * 60)

    PacketEvent = collections.namedtuple('PacketEvent', [
        'timestamp', 'src', 'dst', 'seq', 'ack', 'flags', 'length', 'payload_len'
    ])

    # Simulate a TCP connection with various anomalies
    # This represents what you'd extract from a pcap of a market data feed
    events = [
        # Normal 3-way handshake
        PacketEvent(0.000000, 'client', 'server', 1000, 0,    'SYN',     60,  0),
        PacketEvent(0.000150, 'server', 'client', 5000, 1001, 'SYN+ACK', 60,  0),
        PacketEvent(0.000200, 'client', 'server', 1001, 5001, 'ACK',     52,  0),
        # Normal data exchange
        PacketEvent(0.001000, 'server', 'client', 5001, 1001, 'PSH+ACK', 1514, 1460),
        PacketEvent(0.001010, 'client', 'server', 1001, 6461, 'ACK',     52,   0),
        PacketEvent(0.002000, 'server', 'client', 6461, 1001, 'PSH+ACK', 1514, 1460),
        PacketEvent(0.002005, 'client', 'server', 1001, 7921, 'ACK',     52,   0),
        # -- ANOMALY: Retransmission (same seq as previous data packet) --
        PacketEvent(0.202000, 'server', 'client', 7921, 1001, 'PSH+ACK', 1514, 1460),
        PacketEvent(0.502000, 'server', 'client', 7921, 1001, 'PSH+ACK', 1514, 1460),
        # Original arrives (was delayed, not lost)
        PacketEvent(0.002100, 'client', 'server', 1001, 9381, 'ACK',     52,   0),
        # -- ANOMALY: Out-of-order delivery --
        PacketEvent(0.003000, 'server', 'client', 10841,1001, 'PSH+ACK', 514,  460),
        PacketEvent(0.003050, 'server', 'client', 9381, 1001, 'PSH+ACK', 1514, 1460),
        # -- ANOMALY: Latency spike --
        PacketEvent(0.003060, 'client', 'server', 1001, 11301,'ACK',     52,   0),
        PacketEvent(0.053060, 'server', 'client', 11301,1001, 'PSH+ACK', 214,  160),
        # Normal close
        PacketEvent(0.053100, 'client', 'server', 1001, 11461,'ACK',     52,   0),
        PacketEvent(0.053200, 'server', 'client', 11461,1001, 'FIN+ACK', 52,   0),
        PacketEvent(0.053250, 'client', 'server', 1001, 11462,'FIN+ACK', 52,   0),
        PacketEvent(0.053300, 'server', 'client', 11462,1002, 'ACK',     52,   0),
    ]

    print(f"\nAnalyzing {len(events)} packets...\n")

    # --- Analysis 1: Detect retransmissions ---
    print("  [1] Retransmission Detection:")
    seen_seqs = {}  # (src, dst, seq) -> first_seen_timestamp
    retransmissions = []
    for evt in events:
        if evt.payload_len == 0:
            continue  # skip pure ACKs
        key = (evt.src, evt.dst, evt.seq)
        if key in seen_seqs:
            delta = evt.timestamp - seen_seqs[key]
            retransmissions.append((evt, delta))
        else:
            seen_seqs[key] = evt.timestamp

    if retransmissions:
        for evt, delta in retransmissions:
            print(f"      RETRANSMIT: {evt.src}->{evt.dst} seq={evt.seq} "
                  f"delta={delta*1000:.3f}ms (original at t={seen_seqs[(evt.src,evt.dst,evt.seq)]:.6f})")
    else:
        print("      None detected")

    # --- Analysis 2: Detect out-of-order ---
    print("\n  [2] Out-of-Order Detection:")
    highest_seq = {}  # (src, dst) -> highest seq seen
    ooo_events = []
    for evt in events:
        if evt.payload_len == 0:
            continue
        key = (evt.src, evt.dst)
        if key in highest_seq:
            if evt.seq < highest_seq[key]:
                ooo_events.append((evt, highest_seq[key]))
            else:
                highest_seq[key] = evt.seq + evt.payload_len
        else:
            highest_seq[key] = evt.seq + evt.payload_len

    if ooo_events:
        for evt, expected in ooo_events:
            print(f"      OUT-OF-ORDER: {evt.src}->{evt.dst} seq={evt.seq} "
                  f"(expected >= {expected}) at t={evt.timestamp:.6f}")
    else:
        print("      None detected")

    # --- Analysis 3: Inter-packet timing analysis ---
    print("\n  [3] Inter-Packet Timing (data packets only, server->client):")
    data_packets = [e for e in events if e.payload_len > 0 and e.src == 'server']
    latencies = []
    for i in range(1, len(data_packets)):
        delta = data_packets[i].timestamp - data_packets[i-1].timestamp
        latencies.append((delta, data_packets[i-1], data_packets[i]))

    # Calculate statistics
    if latencies:
        deltas = [l[0] for l in latencies]
        mean_delta = sum(deltas) / len(deltas)
        sorted_deltas = sorted(deltas)
        median_delta = sorted_deltas[len(sorted_deltas) // 2]
        min_delta = min(deltas)
        max_delta = max(deltas)

        print(f"      Packets:    {len(data_packets)}")
        print(f"      Min delta:  {min_delta*1e6:>10.1f} us")
        print(f"      Max delta:  {max_delta*1e6:>10.1f} us")
        print(f"      Mean delta: {mean_delta*1e6:>10.1f} us")
        print(f"      Median:     {median_delta*1e6:>10.1f} us")

    # --- Analysis 4: Detect latency spikes ---
    print("\n  [4] Latency Spike Detection (threshold: 10x median):")
    if latencies and median_delta > 0:
        spike_threshold = median_delta * 10
        for delta, prev, curr in latencies:
            if delta > spike_threshold:
                print(f"      SPIKE: {delta*1e6:.1f} us between "
                      f"seq={prev.seq} (t={prev.timestamp:.6f}) and "
                      f"seq={curr.seq} (t={curr.timestamp:.6f}) "
                      f"-- {delta/median_delta:.0f}x median")

    # --- Analysis 5: RTT estimation from SYN/SYN-ACK ---
    print("\n  [5] RTT Estimation (from handshake):")
    syn_time = None
    synack_time = None
    for evt in events:
        if evt.flags == 'SYN' and syn_time is None:
            syn_time = evt.timestamp
        elif evt.flags == 'SYN+ACK' and synack_time is None:
            synack_time = evt.timestamp
    if syn_time is not None and synack_time is not None:
        rtt = (synack_time - syn_time) * 2  # approximate full RTT
        print(f"      SYN at:      {syn_time:.6f}")
        print(f"      SYN+ACK at:  {synack_time:.6f}")
        print(f"      Half-RTT:    {(synack_time-syn_time)*1e6:.1f} us")
        print(f"      Est. RTT:    {rtt*1e6:.1f} us")

    # --- Summary ---
    print(f"\n  Summary:")
    print(f"    Total packets:      {len(events)}")
    print(f"    Data packets:       {len([e for e in events if e.payload_len > 0])}")
    print(f"    Retransmissions:    {len(retransmissions)}")
    print(f"    Out-of-order:       {len(ooo_events)}")
    total_bytes = sum(e.payload_len for e in events)
    duration = events[-1].timestamp - events[0].timestamp
    print(f"    Total payload:      {total_bytes} bytes")
    print(f"    Duration:           {duration*1000:.3f} ms")
    if duration > 0:
        throughput_mbps = (total_bytes * 8) / (duration * 1e6)
        print(f"    Avg throughput:     {throughput_mbps:.2f} Mbps")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 7: PACKET ANALYSIS")
    print("  Capture Concepts, Hex Dumps, TCP Streams")
    print("=" * 60 + "\n")

    demo_hex_dump()
    demo_pcap_parser()
    demo_bpf_filter()
    demo_tcp_stream_reassembly()
    demo_timing_analysis()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. BPF filters run in-kernel and discard packets permanently. Use capture
     filters to manage volume; use display filters for post-hoc analysis.
     In HFT, prefer capturing everything and filtering during analysis.

  2. Hex dumps are the ground truth. When protocol dissectors disagree or
     packets look malformed, read the hex. Know the byte offsets for
     Ethernet (14B header), IP (byte 9 = protocol, bytes 12-19 = addresses),
     and TCP (bytes 0-1 src port, 2-3 dst port, 4-7 seq, 13 flags).

  3. TCP stream reassembly must handle out-of-order segments, duplicates,
     and overlaps. The reassembly buffer is indexed by sequence number.
     Gaps block delivery until filled. SACK helps the sender retransmit
     efficiently.

  4. Retransmissions are identified by seeing the same (connection, seq, len)
     tuple more than once. They indicate packet loss, which in HFT means
     switch congestion, NIC buffer overflow, or kernel ring buffer drops.

  5. Packet timing analysis reveals network health: inter-packet jitter
     shows queuing variation, latency spikes indicate congestion events,
     and RTT measurements from handshakes establish baseline latency.

  6. The pcap file format is simple: a 24-byte global header followed by
     (16-byte record header + packet data) pairs. The magic number
     0xa1b2c3d4 identifies the format and reveals byte order.

  7. In HFT production, software capture (libpcap) is supplemented by
     hardware timestamping (NIC-level) and dedicated capture appliances
     (Endace) for nanosecond-accurate forensics.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - tcpdump.org — pcap-filter(7): the BPF capture-filter syntax used to
#   select packets at capture time —
#   https://www.tcpdump.org/manpages/pcap-filter.7.html
# - Wireshark User's Guide §6.4 — Building Display Filter Expressions: the
#   post-capture display-filter language —
#   https://www.wireshark.org/docs/wsug_html_chunked/ChWorkBuildDisplayFilterSection.html
# - tcpdump.org — pcap-savefile(5): the pcap file format, global header plus
#   per-packet records — https://www.tcpdump.org/manpages/pcap-savefile.5.html
# =============================================================================
