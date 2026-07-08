"""
Day 23: TCP Segment Format
============================

Topics Covered:
    1. TCP Header Layout (20-byte minimum, 60-byte maximum)
    2. TCP Flags (SYN, ACK, FIN, RST, PSH, URG, CWR, ECE)
    3. TCP Options (MSS, Window Scale, SACK, Timestamps, NOP)
    4. TCP Pseudo-Header and Checksum Calculation
    5. Analyzing Different TCP Segment Types

=============================================================================
SECTION 1: TCP HEADER LAYOUT
=============================================================================

The TCP header is a minimum of 20 bytes (5 x 32-bit words). The Data Offset
field indicates the actual header length, which can be up to 60 bytes when
options are present.

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |          Source Port          |       Destination Port        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                        Sequence Number                       |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Acknowledgment Number                     |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |  Data |       |C|E|U|A|P|R|S|F|                              |
    | Offset| Rsvd  |W|C|R|C|S|S|Y|I|         Window Size          |
    |  (4)  | (3)   |R|E|G|K|H|T|N|N|                              |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |           Checksum            |         Urgent Pointer        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Options (variable, 0-40 bytes)             |
    |                             ...                              |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                           Payload                            |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

Field-by-field breakdown:

    +--------------------+--------+---------------------------------------------+
    | Field              | Bits   | Description                                 |
    +--------------------+--------+---------------------------------------------+
    | Source Port        | 16     | Sender's port number (0-65535)               |
    | Destination Port   | 16     | Receiver's port number (0-65535)             |
    | Sequence Number    | 32     | Byte offset of first data byte in segment   |
    | Acknowledgment Num | 32     | Next byte the sender expects to receive     |
    | Data Offset        |  4     | Header length in 32-bit words (min 5)       |
    | Reserved           |  3     | Must be zero                                |
    | Flags (CWR..FIN)   |  9     | Control bits (see Section 2)                |
    | Window Size        | 16     | Receive window in bytes (max 65535 raw)     |
    | Checksum           | 16     | Covers pseudo-header + TCP header + data    |
    | Urgent Pointer     | 16     | Offset from seq num to last urgent byte     |
    | Options            | 0-320  | Variable-length, padded to 32-bit boundary  |
    +--------------------+--------+---------------------------------------------+

    [HFT Note] The sequence number is 32 bits, wrapping at ~4.3 GB. On a
    10 Gbps link this wraps in ~3.4 seconds. PAWS (Protection Against
    Wrapped Sequence Numbers) uses TCP timestamps to disambiguate. This
    is critical for HFT feeds where data rates are extreme.


=============================================================================
SECTION 2: TCP FLAGS
=============================================================================

The 9-bit flags field (originally 6 bits, extended by RFC 3168):

    +------+-----+----------------------------------------------------+
    | Flag | Bit | Purpose                                            |
    +------+-----+----------------------------------------------------+
    | CWR  | 128 | Congestion Window Reduced (ECN response)           |
    | ECE  | 64  | ECN-Echo (congestion notification)                 |
    | URG  | 32  | Urgent pointer field is significant                |
    | ACK  | 16  | Acknowledgment number is significant               |
    | PSH  | 8   | Push buffered data to application immediately      |
    | RST  | 4   | Reset the connection (abort)                       |
    | SYN  | 2   | Synchronize sequence numbers (connection start)    |
    | FIN  | 1   | No more data from sender (connection close)        |
    +------+-----+----------------------------------------------------+

Common flag combinations in practice:

    SYN         (0x002)  -- Connection initiation
    SYN+ACK     (0x012)  -- Connection acceptance
    ACK         (0x010)  -- Data acknowledgment / third step of handshake
    PSH+ACK     (0x018)  -- Data transfer with push (most common for data)
    FIN+ACK     (0x011)  -- Connection teardown
    RST         (0x004)  -- Abrupt connection reset
    RST+ACK     (0x014)  -- Reset in response to invalid segment

    [HFT Note] PSH flag is important in low-latency systems. Without PSH,
    the receiving TCP stack may buffer data before delivering it to the
    application. Market data feed handlers typically see PSH on every
    data segment. RST is used to quickly abort stale connections rather
    than waiting for the 4-way FIN handshake.


=============================================================================
SECTION 3: TCP OPTIONS
=============================================================================

TCP options appear after the fixed 20-byte header when Data Offset > 5.
Options use TLV (Type-Length-Value) encoding (except single-byte options).

    +------+-----+-------+------------------------------------------------+
    | Kind | Len | Name  | Description                                    |
    +------+-----+-------+------------------------------------------------+
    |  0   |  1  | EOL   | End of option list                             |
    |  1   |  1  | NOP   | Padding (no-operation), used for alignment     |
    |  2   |  4  | MSS   | Maximum Segment Size (only in SYN segments)    |
    |  3   |  3  | WSCALE| Window Scale factor (shifts window by 0-14)    |
    |  4   |  2  | SACK  | SACK Permitted (only in SYN segments)          |
    |  5   | var | SACK  | SACK blocks (selective acknowledgment data)    |
    |  8   | 10  | TS    | Timestamps (TSval + TSecr)                     |
    +------+-----+-------+------------------------------------------------+

    MSS (Maximum Segment Size):
        Announced during SYN to tell the peer the largest segment size
        this side can receive. Typical values: 1460 (Ethernet MTU 1500
        minus 20 IP and 20 TCP), 8960 (jumbo frames MTU 9000).

    Window Scale (RFC 7323):
        Multiplies the 16-bit window field by 2^scale. A scale of 7
        gives a maximum window of 65535 * 128 = 8,388,480 bytes. Essential
        for high-bandwidth-delay-product networks (e.g., cross-datacenter
        links used in HFT for disaster recovery replication).

    SACK (Selective Acknowledgment):
        Allows the receiver to acknowledge non-contiguous blocks of data,
        enabling faster recovery from packet loss without retransmitting
        already-received segments.

    Timestamps:
        Used for RTTM (Round-Trip Time Measurement) and PAWS. The sender
        puts its clock in TSval; the receiver echoes it back in TSecr.
        HFT systems monitor TCP timestamp deltas to detect jitter.

    [HFT Note] MSS negotiation directly affects throughput. Jumbo frames
    (MSS ~8960) reduce per-byte overhead but increase serialization delay.
    Most HFT systems use standard MSS (1460) for latency-sensitive paths
    and jumbo frames only for bulk data transfers.


=============================================================================
SECTION 4: TCP PSEUDO-HEADER AND CHECKSUM
=============================================================================

The TCP checksum covers three parts:
    1. A 12-byte pseudo-header (derived from the IP header)
    2. The TCP header (including options)
    3. The TCP payload (data)

    Pseudo-Header (IPv4):

    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                       Source IP Address                       |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Destination IP Address                     |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |  Zero  |  Protocol (6) |          TCP Length                  |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    TCP Length = TCP header length + payload length (NOT the IP total length).
    The checksum is a 16-bit one's complement of the one's complement sum.

    [HFT Note] With kernel bypass, your application must compute TCP
    checksums in software (or offload to NIC hardware via checksum offload).
    Getting this wrong causes silent packet drops. Many HFT NIC drivers
    support TX/RX checksum offload for exactly this reason.


=============================================================================
SECTION 5: HFT INTERVIEW Q&A
=============================================================================

Q1: What is the minimum and maximum TCP header size?
A1: Minimum is 20 bytes (Data Offset = 5, meaning 5 x 32-bit words).
    Maximum is 60 bytes (Data Offset = 15, meaning 15 x 32-bit words),
    leaving 40 bytes for options. In practice, a typical Linux SYN carries
    MSS (4) + SACK-Permitted (2) + Timestamps (10) + NOP (1) + Window
    Scale (3) = 20 option bytes, giving a 40-byte header (20 base + 20
    options, Data Offset = 10). Those options cannot fit in 32 bytes -- the
    "40-byte SYN" is the common real-world case.

Q2: How does the TCP sequence number work, and why does it matter for HFT?
A2: The sequence number counts bytes, not segments. Each byte of data
    transmitted gets a sequence number. The initial sequence number (ISN)
    is chosen randomly during the three-way handshake for security. On
    high-bandwidth links (10+ Gbps), the 32-bit sequence space wraps
    in seconds. TCP timestamps (PAWS) prevent old segments from being
    accepted as current data. In HFT, sequence number tracking is essential
    when building custom TCP stacks for kernel bypass.

Q3: What is the difference between PSH and URG flags?
A3: PSH (Push) tells the receiving TCP stack to deliver buffered data to
    the application immediately rather than waiting for a full buffer.
    URG (Urgent) indicates that the Urgent Pointer field points to urgent
    data that should be delivered out-of-band. PSH is extremely common
    (set on most data segments). URG is rarely used in practice and some
    TCP implementations handle it inconsistently. In HFT, PSH matters
    because delayed delivery adds latency to market data processing.

Q4: Why does the TCP checksum include a pseudo-header from the IP layer?
A4: The pseudo-header binds the TCP segment to its IP context. Without it,
    a segment could be misdelivered to the wrong host and still pass the
    checksum. Including source/destination IP addresses in the checksum
    ensures that if an IP header is corrupted and the segment is misrouted,
    the TCP checksum will catch the error. This is a deliberate layering
    violation for reliability. With kernel bypass, your code must construct
    this pseudo-header correctly or packets will be dropped.

Q5: What TCP options are negotiated during the three-way handshake, and
    which ones affect HFT performance?
A5: MSS, Window Scale, SACK Permitted, and Timestamps are all negotiated
    during SYN/SYN-ACK. MSS determines maximum payload per segment --
    misconfigured MSS causes fragmentation and retransmissions. Window
    Scale determines maximum receive window -- too small and the sender
    stalls waiting for ACKs on high-BDP paths. SACK enables efficient
    loss recovery without head-of-line retransmission. Timestamps enable
    precise RTT measurement and PAWS. All four directly affect HFT
    throughput and latency for TCP-based order entry connections.

Q6: How would you detect a TCP RST in a raw packet capture, and what
    does it signify in a trading system?
A6: Parse the TCP flags field: if bit 2 (0x04) is set, it is a RST.
    In a trading system, RSTs indicate: (a) connection rejected by the
    exchange, (b) application crash on the remote side, (c) firewall
    intervention, or (d) keepalive timeout. Unexpected RSTs on order
    entry connections can mean lost orders and must be handled with
    immediate reconnection logic.
"""

import struct
import socket
import binascii


# =============================================================================
# DEMO 1: Construct TCP Header with struct.pack and Parse It Back
# =============================================================================

def demo_tcp_header_construct_and_parse():
    """Build a TCP header from scratch using struct.pack, then parse it."""
    print("=" * 70)
    print("DEMO 1: Construct TCP Header and Parse It Back")
    print("=" * 70)

    # -- Construct a TCP header (20 bytes, no options) --
    src_port = 49152          # Ephemeral client port
    dst_port = 4001           # Typical exchange feed port
    seq_num = 0xA3B2C1D0      # Arbitrary initial sequence number
    ack_num = 0x00000000      # No acknowledgment yet (SYN segment)
    data_offset = 5           # 5 x 4 = 20 bytes (no options)
    reserved = 0
    flags = 0x002             # SYN flag set
    # Combine data_offset (4 bits), reserved (3 bits), and flags (9 bits)
    # into a 16-bit field: [data_offset:4][reserved:3][flags:9]
    offset_flags = (data_offset << 12) | (reserved << 9) | flags
    window_size = 65535       # Maximum unscaled window
    checksum = 0x0000         # Placeholder (computed later)
    urgent_ptr = 0x0000       # Not used when URG flag is not set

    # struct format: ! = network byte order (big-endian)
    # H = unsigned short (2 bytes), I = unsigned int (4 bytes)
    tcp_header = struct.pack("!HHIIHHHH",
                             src_port,      # H: 2 bytes
                             dst_port,      # H: 2 bytes
                             seq_num,       # I: 4 bytes
                             ack_num,       # I: 4 bytes
                             offset_flags,  # H: 2 bytes (offset + reserved + flags)
                             window_size,   # H: 2 bytes
                             checksum,      # H: 2 bytes
                             urgent_ptr)    # H: 2 bytes  => Total: 20 bytes

    print(f"\n--- Constructed TCP Header ({len(tcp_header)} bytes) ---")
    print(f"  Hex: {binascii.hexlify(tcp_header).decode()}")
    print(f"  Breakdown:")
    print(f"    Src Port:     {src_port}")
    print(f"    Dst Port:     {dst_port}")
    print(f"    Seq Num:      0x{seq_num:08X} ({seq_num})")
    print(f"    Ack Num:      0x{ack_num:08X}")
    print(f"    Data Offset:  {data_offset} ({data_offset * 4} bytes)")
    print(f"    Flags:        0x{flags:03X} (SYN)")
    print(f"    Window Size:  {window_size}")
    print(f"    Checksum:     0x{checksum:04X} (placeholder)")
    print(f"    Urgent Ptr:   {urgent_ptr}")

    # -- Parse the header back --
    print(f"\n--- Parsing TCP Header Back ---")
    (p_src, p_dst, p_seq, p_ack,
     p_off_flags, p_win, p_cksum, p_urg) = struct.unpack("!HHIIHHHH", tcp_header)

    p_data_offset = (p_off_flags >> 12) & 0xF
    p_reserved = (p_off_flags >> 9) & 0x7
    p_flags = p_off_flags & 0x1FF  # 9 bits for flags (including CWR, ECE)

    print(f"    Src Port:     {p_src}")
    print(f"    Dst Port:     {p_dst}")
    print(f"    Seq Num:      0x{p_seq:08X} ({p_seq})")
    print(f"    Ack Num:      0x{p_ack:08X} ({p_ack})")
    print(f"    Data Offset:  {p_data_offset} ({p_data_offset * 4} bytes)")
    print(f"    Reserved:     {p_reserved}")
    print(f"    Flags:        0x{p_flags:03X}")
    print(f"    Window:       {p_win}")
    print(f"    Checksum:     0x{p_cksum:04X}")
    print(f"    Urgent Ptr:   {p_urg}")

    # Verify round-trip
    assert p_src == src_port and p_dst == dst_port
    assert p_seq == seq_num and p_ack == ack_num
    assert p_data_offset == data_offset
    print(f"\n  [OK] Round-trip pack/unpack verified successfully")
    # [HFT Note] In kernel bypass stacks, you parse headers like this
    # directly from NIC ring buffer memory -- zero-copy for minimum latency.
    print()


# =============================================================================
# DEMO 2: TCP Flags Encoder/Decoder
# =============================================================================

def demo_tcp_flags():
    """Encode and decode TCP flags, showing all common combinations."""
    print("=" * 70)
    print("DEMO 2: TCP Flags Encoder/Decoder")
    print("=" * 70)

    # Flag definitions: (name, bit_position, bit_mask)
    FLAG_DEFS = [
        ("FIN", 0, 0x001),
        ("SYN", 1, 0x002),
        ("RST", 2, 0x004),
        ("PSH", 3, 0x008),
        ("ACK", 4, 0x010),
        ("URG", 5, 0x020),
        ("ECE", 6, 0x040),
        ("CWR", 7, 0x080),
    ]

    def encode_flags(*flag_names):
        """Encode flag names into a 9-bit integer."""
        value = 0
        for name, _, mask in FLAG_DEFS:
            if name in flag_names:
                value |= mask
        return value

    def decode_flags(value):
        """Decode a flag integer into a list of flag names."""
        names = []
        for name, _, mask in FLAG_DEFS:
            if value & mask:
                names.append(name)
        return names

    def flags_to_binary(value):
        """Show flags as a binary string with labels."""
        bits = f"{value:09b}"
        return bits

    # Demonstrate encoding
    print("\n--- Encoding Flag Combinations ---")
    test_cases = [
        ("SYN",),
        ("SYN", "ACK"),
        ("ACK",),
        ("PSH", "ACK"),
        ("FIN", "ACK"),
        ("RST",),
        ("RST", "ACK"),
        ("SYN", "ECE", "CWR"),  # ECN-capable SYN
    ]

    print(f"  {'Flags':<22} {'Hex':<8} {'Binary (CWR..FIN)':<14} {'Decoded'}")
    print(f"  {'-'*22} {'-'*8} {'-'*14} {'-'*20}")

    for flags in test_cases:
        value = encode_flags(*flags)
        decoded = decode_flags(value)
        binary = flags_to_binary(value)
        print(f"  {'+'.join(flags):<22} 0x{value:03X}    {binary:<14} "
              f"{', '.join(decoded)}")

    # Decode unknown flags from a raw header
    print("\n--- Decoding Flags from Raw Header Bytes ---")
    # Simulate extracting the offset+flags field from a raw TCP header
    raw_samples = [
        ("SYN segment",     0x5002),  # data_offset=5, SYN
        ("SYN-ACK segment", 0x5012),  # data_offset=5, SYN+ACK
        ("Data segment",    0x5018),  # data_offset=5, PSH+ACK
        ("FIN segment",     0x5011),  # data_offset=5, FIN+ACK
        ("RST segment",     0x5004),  # data_offset=5, RST
        ("With options",    0x8010),  # data_offset=8, ACK (32-byte header)
    ]

    print(f"\n  {'Segment Type':<20} {'Raw Field':<12} {'Offset':<8} "
          f"{'Hdr Bytes':<10} {'Flags'}")
    print(f"  {'-'*20} {'-'*12} {'-'*8} {'-'*10} {'-'*20}")

    for desc, raw in raw_samples:
        d_offset = (raw >> 12) & 0xF
        d_flags = raw & 0x1FF
        flag_names = decode_flags(d_flags)
        print(f"  {desc:<20} 0x{raw:04X}      {d_offset:<8} {d_offset * 4:<10} "
              f"{', '.join(flag_names)}")

    # [HFT Note] Fast flag checking in hot path: use bitmask directly,
    # avoid string operations. E.g., `if (flags & 0x002)` for SYN check
    # is much faster than decoding to strings.
    print("\n  [HFT Note] In hot-path code, check flags with bitmasks (e.g.,")
    print("  `flags & 0x004` for RST) rather than decoding to strings.")
    print()


# =============================================================================
# DEMO 3: TCP Options Parser/Builder
# =============================================================================

def demo_tcp_options():
    """Build and parse TCP options: MSS, Window Scale, SACK, Timestamps."""
    print("=" * 70)
    print("DEMO 3: TCP Options Parser/Builder")
    print("=" * 70)

    # --- Build options for a typical SYN segment ---
    print("\n--- Building TCP Options (typical SYN) ---")
    options = bytearray()

    # Option 2: MSS (Kind=2, Length=4, Value=1460)
    mss_value = 1460
    options += struct.pack("!BBH", 2, 4, mss_value)
    print(f"  MSS:            Kind=2, Len=4, Value={mss_value}")

    # Option 1: NOP (padding for alignment)
    options += struct.pack("!B", 1)
    print(f"  NOP:            Kind=1 (padding)")

    # Option 3: Window Scale (Kind=3, Length=3, Shift=7)
    wscale = 7
    options += struct.pack("!BBB", 3, 3, wscale)
    print(f"  Window Scale:   Kind=3, Len=3, Shift={wscale} "
          f"(multiplier={2**wscale})")

    # Option 4: SACK Permitted (Kind=4, Length=2)
    options += struct.pack("!BB", 4, 2)
    print(f"  SACK Permitted: Kind=4, Len=2")

    # Option 1: NOP (padding)
    options += struct.pack("!B", 1)
    # Option 1: NOP (padding)
    options += struct.pack("!B", 1)

    # Option 8: Timestamps (Kind=8, Length=10, TSval, TSecr)
    tsval = 123456789
    tsecr = 0  # Zero in SYN (no echo yet)
    options += struct.pack("!BBII", 8, 10, tsval, tsecr)
    print(f"  Timestamps:     Kind=8, Len=10, TSval={tsval}, TSecr={tsecr}")

    # Pad to 32-bit boundary
    while len(options) % 4 != 0:
        options += struct.pack("!B", 0)  # End of Options List (Kind=0)

    data_offset = 5 + (len(options) // 4)
    print(f"\n  Total options length: {len(options)} bytes")
    print(f"  Data Offset: {data_offset} ({data_offset * 4} bytes total header)")
    print(f"  Options hex: {binascii.hexlify(bytes(options)).decode()}")

    # --- Parse options back ---
    print(f"\n--- Parsing TCP Options ---")
    pos = 0
    opt_bytes = bytes(options)
    parsed_options = []

    while pos < len(opt_bytes):
        kind = opt_bytes[pos]

        if kind == 0:  # End of Options List
            parsed_options.append(("EOL", None))
            break
        elif kind == 1:  # NOP
            parsed_options.append(("NOP", None))
            pos += 1
            continue

        # TLV option: read length
        if pos + 1 >= len(opt_bytes):
            break
        length = opt_bytes[pos + 1]
        if length < 2 or pos + length > len(opt_bytes):
            break

        if kind == 2 and length == 4:  # MSS
            mss = struct.unpack("!H", opt_bytes[pos+2:pos+4])[0]
            parsed_options.append(("MSS", mss))
        elif kind == 3 and length == 3:  # Window Scale
            shift = opt_bytes[pos + 2]
            parsed_options.append(("Window Scale", shift))
        elif kind == 4 and length == 2:  # SACK Permitted
            parsed_options.append(("SACK Permitted", True))
        elif kind == 5:  # SACK blocks
            num_blocks = (length - 2) // 8
            blocks = []
            for i in range(num_blocks):
                left = struct.unpack("!I", opt_bytes[pos+2+i*8:pos+6+i*8])[0]
                right = struct.unpack("!I", opt_bytes[pos+6+i*8:pos+10+i*8])[0]
                blocks.append((left, right))
            parsed_options.append(("SACK Blocks", blocks))
        elif kind == 8 and length == 10:  # Timestamps
            ts_val = struct.unpack("!I", opt_bytes[pos+2:pos+6])[0]
            ts_ecr = struct.unpack("!I", opt_bytes[pos+6:pos+10])[0]
            parsed_options.append(("Timestamps", (ts_val, ts_ecr)))
        else:
            parsed_options.append((f"Unknown(kind={kind})",
                                   opt_bytes[pos+2:pos+length]))

        pos += length

    print(f"  Parsed {len(parsed_options)} options:")
    for name, value in parsed_options:
        if name == "MSS":
            print(f"    MSS = {value} bytes")
        elif name == "Window Scale":
            print(f"    Window Scale = {value} (effective window up to "
                  f"{65535 * (2 ** value)} bytes)")
        elif name == "SACK Permitted":
            print(f"    SACK Permitted = Yes")
        elif name == "Timestamps":
            print(f"    Timestamps: TSval={value[0]}, TSecr={value[1]}")
        elif name == "NOP":
            print(f"    NOP (padding)")
        elif name == "EOL":
            print(f"    End of Options List")
        else:
            print(f"    {name}: {value}")

    # [HFT Note] When building a custom TCP stack for kernel bypass, you must
    # parse and generate these options correctly during connection setup.
    # Incorrect MSS negotiation leads to fragmentation; missing window scale
    # caps throughput at 65535 bytes in flight.
    print()


# =============================================================================
# DEMO 4: TCP Pseudo-Header and Checksum Calculation
# =============================================================================

def demo_tcp_checksum():
    """Compute TCP checksum using the pseudo-header method."""
    print("=" * 70)
    print("DEMO 4: TCP Pseudo-Header and Checksum Calculation")
    print("=" * 70)

    def compute_checksum(data):
        """Compute the Internet checksum (RFC 1071) over the given bytes."""
        if len(data) % 2 == 1:
            data += b'\x00'  # Pad to even length
        total = 0
        for i in range(0, len(data), 2):
            word = (data[i] << 8) + data[i + 1]
            total += word
        # Fold 32-bit sum into 16 bits
        while total >> 16:
            total = (total & 0xFFFF) + (total >> 16)
        return ~total & 0xFFFF

    # Build a TCP segment with a small payload
    src_ip = "10.0.1.50"
    dst_ip = "10.0.2.100"
    src_port = 55000
    dst_port = 9200      # Typical exchange gateway port
    seq_num = 1000
    ack_num = 2000
    data_offset = 5      # No options
    flags = 0x018        # PSH + ACK
    window = 32768
    urgent_ptr = 0
    payload = b"ORDER:BUY,AAPL,100,150.25"

    # Step 1: Build TCP header with checksum = 0
    offset_flags = (data_offset << 12) | flags
    tcp_header = struct.pack("!HHIIHHHH",
                             src_port, dst_port,
                             seq_num, ack_num,
                             offset_flags,
                             window,
                             0,           # Checksum placeholder
                             urgent_ptr)

    print(f"\n--- Step 1: Build TCP Header (checksum=0) ---")
    print(f"  {src_ip}:{src_port} -> {dst_ip}:{dst_port}")
    print(f"  Seq={seq_num}, Ack={ack_num}, Flags=PSH+ACK")
    print(f"  Payload: {payload.decode()} ({len(payload)} bytes)")

    # Step 2: Build the pseudo-header
    tcp_length = len(tcp_header) + len(payload)
    pseudo_header = struct.pack("!4s4sBBH",
                                socket.inet_aton(src_ip),
                                socket.inet_aton(dst_ip),
                                0,            # Reserved byte
                                6,            # Protocol = TCP
                                tcp_length)   # TCP length

    print(f"\n--- Step 2: Build Pseudo-Header (12 bytes) ---")
    print(f"  Src IP:     {src_ip}")
    print(f"  Dst IP:     {dst_ip}")
    print(f"  Reserved:   0")
    print(f"  Protocol:   6 (TCP)")
    print(f"  TCP Length:  {tcp_length} (header {len(tcp_header)} + "
          f"payload {len(payload)})")
    print(f"  Pseudo-header hex: {binascii.hexlify(pseudo_header).decode()}")

    # Step 3: Compute checksum over pseudo_header + tcp_header + payload
    checksum_data = pseudo_header + tcp_header + payload
    checksum = compute_checksum(checksum_data)

    print(f"\n--- Step 3: Compute Checksum ---")
    print(f"  Checksum input: {len(checksum_data)} bytes")
    print(f"  Computed checksum: 0x{checksum:04X}")

    # Step 4: Insert checksum into the header
    tcp_header_final = struct.pack("!HHIIHHHH",
                                   src_port, dst_port,
                                   seq_num, ack_num,
                                   offset_flags,
                                   window,
                                   checksum,
                                   urgent_ptr)

    print(f"\n--- Step 4: Final TCP Header with Checksum ---")
    print(f"  Header hex: {binascii.hexlify(tcp_header_final).decode()}")

    # Step 5: Verify -- checksum over pseudo + final_header + payload should be 0
    verify_data = pseudo_header + tcp_header_final + payload
    verify_result = compute_checksum(verify_data)
    print(f"\n--- Step 5: Verify (should be 0x0000) ---")
    print(f"  Verification checksum: 0x{verify_result:04X}")
    print(f"  Valid: {'Yes' if verify_result == 0 else 'No -- ERROR'}")
    assert verify_result == 0, "Checksum verification failed"

    # [HFT Note] NIC checksum offload handles this in hardware for most
    # production setups. But when using raw sockets or kernel bypass with
    # software TX, you must compute this yourself. Getting it wrong means
    # the receiver silently drops your segments.
    print()


# =============================================================================
# DEMO 5: Analyze Different TCP Segment Types
# =============================================================================

def demo_segment_types():
    """Build and analyze SYN, SYN-ACK, data, and FIN segments."""
    print("=" * 70)
    print("DEMO 5: Analyze Different TCP Segment Types")
    print("=" * 70)

    def build_tcp_segment(src_port, dst_port, seq, ack, flags,
                          window=65535, payload=b"", options=b""):
        """Build a complete TCP segment with optional options and payload."""
        opt_len = len(options)
        # Pad options to 32-bit boundary
        pad = (4 - opt_len % 4) % 4
        options_padded = options + b'\x00' * pad
        data_offset = 5 + len(options_padded) // 4
        offset_flags = (data_offset << 12) | flags
        header = struct.pack("!HHIIHHHH",
                             src_port, dst_port, seq, ack,
                             offset_flags, window, 0, 0)
        return header + options_padded + payload

    def analyze_segment(name, segment):
        """Parse and display a TCP segment."""
        (src, dst, seq, ack, off_flags, win, cksum, urg) = \
            struct.unpack("!HHIIHHHH", segment[:20])
        d_off = (off_flags >> 12) & 0xF
        flg = off_flags & 0x1FF
        hdr_len = d_off * 4
        payload = segment[hdr_len:]
        opt_bytes = segment[20:hdr_len]

        flag_list = []
        for fname, _, mask in [("FIN",0,1),("SYN",1,2),("RST",2,4),
                                ("PSH",3,8),("ACK",4,16),("URG",5,32),
                                ("ECE",6,64),("CWR",7,128)]:
            if flg & mask:
                flag_list.append(fname)

        print(f"\n  [{name}]")
        print(f"    {src} -> {dst}  Seq={seq}  Ack={ack}")
        print(f"    Flags: {', '.join(flag_list) if flag_list else 'None'} "
              f"(0x{flg:03X})")
        print(f"    Header: {hdr_len} bytes  Options: {len(opt_bytes)} bytes  "
              f"Payload: {len(payload)} bytes  Window: {win}")
        if payload:
            print(f"    Data: {payload.decode('utf-8', errors='replace')}")
        if opt_bytes:
            print(f"    Options hex: {binascii.hexlify(opt_bytes).decode()}")

    # -- Simulate a TCP connection lifecycle --
    print("\n--- TCP Connection Lifecycle ---")

    # 1. SYN (client -> server): connection initiation
    syn_options = struct.pack("!BBH", 2, 4, 1460)    # MSS=1460
    syn_options += struct.pack("!B", 1)               # NOP
    syn_options += struct.pack("!BBB", 3, 3, 7)       # WScale=7
    syn_options += struct.pack("!BB", 4, 2)            # SACK permitted
    syn = build_tcp_segment(49200, 4001, 1000, 0, 0x002,
                            window=65535, options=syn_options)
    analyze_segment("1. SYN (Client -> Server)", syn)

    # 2. SYN-ACK (server -> client): connection acceptance
    synack_options = struct.pack("!BBH", 2, 4, 1460)  # MSS=1460
    synack_options += struct.pack("!B", 1)             # NOP
    synack_options += struct.pack("!BBB", 3, 3, 7)     # WScale=7
    synack_options += struct.pack("!BB", 4, 2)          # SACK permitted
    synack = build_tcp_segment(4001, 49200, 5000, 1001, 0x012,
                               window=65535, options=synack_options)
    analyze_segment("2. SYN-ACK (Server -> Client)", synack)

    # 3. ACK (client -> server): handshake completion
    ack_seg = build_tcp_segment(49200, 4001, 1001, 5001, 0x010,
                                window=65535)
    analyze_segment("3. ACK (Client -> Server) -- Handshake Complete", ack_seg)

    # 4. PSH+ACK (client -> server): data transfer
    order_data = b"NEW_ORDER:AAPL,BUY,100,150.25"
    data_seg = build_tcp_segment(49200, 4001, 1001, 5001, 0x018,
                                 window=65535, payload=order_data)
    analyze_segment("4. PSH+ACK (Client -> Server) -- Order Submission", data_seg)

    # 5. ACK (server -> client): data acknowledged
    ack_data = build_tcp_segment(4001, 49200, 5001, 1001 + len(order_data),
                                 0x010, window=65535)
    analyze_segment("5. ACK (Server -> Client) -- Data Acknowledged", ack_data)

    # 6. PSH+ACK (server -> client): execution report
    exec_data = b"EXEC:AAPL,BUY,100,150.25,FILLED"
    exec_seg = build_tcp_segment(4001, 49200, 5001,
                                 1001 + len(order_data), 0x018,
                                 window=65535, payload=exec_data)
    analyze_segment("6. PSH+ACK (Server -> Client) -- Execution Report", exec_seg)

    # 7. FIN+ACK (client -> server): connection close initiation
    fin_seg = build_tcp_segment(49200, 4001,
                                1001 + len(order_data),
                                5001 + len(exec_data), 0x011,
                                window=65535)
    analyze_segment("7. FIN+ACK (Client -> Server) -- Close Initiated", fin_seg)

    # 8. FIN+ACK (server -> client): close acknowledgment
    fin_ack = build_tcp_segment(4001, 49200,
                                5001 + len(exec_data),
                                1001 + len(order_data) + 1, 0x011,
                                window=65535)
    analyze_segment("8. FIN+ACK (Server -> Client) -- Close Completed", fin_ack)

    # Summary table
    print(f"\n--- Segment Summary ---")
    print(f"  {'Step':<6} {'Direction':<15} {'Flags':<12} {'Seq':<12} "
          f"{'Ack':<12} {'Payload'}")
    print(f"  {'-'*6} {'-'*15} {'-'*12} {'-'*12} {'-'*12} {'-'*10}")
    steps = [
        ("1", "C->S", "SYN",     1000,  0,     0),
        ("2", "S->C", "SYN+ACK", 5000,  1001,  0),
        ("3", "C->S", "ACK",     1001,  5001,  0),
        ("4", "C->S", "PSH+ACK", 1001,  5001,  len(order_data)),
        ("5", "S->C", "ACK",     5001,  1001 + len(order_data), 0),
        ("6", "S->C", "PSH+ACK", 5001,  1001 + len(order_data), len(exec_data)),
        ("7", "C->S", "FIN+ACK", 1001 + len(order_data),
         5001 + len(exec_data), 0),
        ("8", "S->C", "FIN+ACK", 5001 + len(exec_data),
         1001 + len(order_data) + 1, 0),
    ]
    for step, direction, flags, seq, ack, plen in steps:
        print(f"  {step:<6} {direction:<15} {flags:<12} {seq:<12} "
              f"{ack:<12} {plen}")

    # [HFT Note] In production, the three-way handshake adds 1.5 RTT of
    # latency before any data can flow. HFT systems maintain persistent
    # connections and use TCP Fast Open (TFO) where supported to send data
    # in the SYN segment itself.
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 23: TCP SEGMENT FORMAT")
    print("=" * 70 + "\n")

    demo_tcp_header_construct_and_parse()
    demo_tcp_flags()
    demo_tcp_options()
    demo_tcp_checksum()
    demo_segment_types()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. The TCP header is 20 bytes minimum (Data Offset = 5) and 60 bytes
       maximum (Data Offset = 15). Every field has a specific purpose that
       matters when debugging network issues in low-latency systems.

    2. TCP flags control connection state: SYN/SYN-ACK/ACK for setup,
       PSH+ACK for data transfer, FIN+ACK for teardown, RST for abort.
       In HFT, unexpected RSTs on order connections must trigger immediate
       reconnection.

    3. TCP options negotiated during the handshake (MSS, Window Scale,
       SACK, Timestamps) directly affect throughput and loss recovery.
       Misconfigured MSS causes fragmentation; missing Window Scale caps
       your receive window at 65535 bytes.

    4. The TCP checksum covers a pseudo-header (source/destination IP,
       protocol, TCP length) plus the entire TCP segment. With kernel
       bypass, you compute this in software or offload to NIC hardware.

    5. Sequence numbers count bytes, not segments. On 10 Gbps links the
       32-bit sequence space wraps in ~3.4 seconds. TCP timestamps (PAWS)
       prevent old segments from being accepted as new data.

    6. In HFT, understanding TCP segment format at the byte level is
       essential for: building kernel bypass stacks, parsing raw feed
       captures, debugging latency at the protocol level, and tuning
       connection parameters for minimum latency.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 9293 — Transmission Control Protocol — the current TCP spec:
#   header layout, flag semantics, and the checksum pseudo-header —
#   https://www.rfc-editor.org/rfc/rfc9293
# - High Performance Browser Networking — "Building Blocks of TCP" —
#   Ilya Grigorik's practical tour of the header and options in context —
#   https://hpbn.co/building-blocks-of-tcp/
# =============================================================================
