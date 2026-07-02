"""
Exercise Day 23: TCP Segment Format
====================================

The TCP segment is the fundamental protocol data unit of the Transmission
Control Protocol. In HFT systems, understanding the exact byte layout of
TCP headers -- fields, flags, options, and checksum -- is critical for
building custom protocol stacks, kernel-bypass networking (DPDK, Solarflare
OpenOnload), and diagnosing latency at the packet level.

A TCP header is at minimum 20 bytes, with up to 40 bytes of options.
The data offset field (4 bits) indicates the header length in 32-bit words.

Quiz Questions:

    1. What is the minimum size of a TCP header in bytes?
       (a) 8   (b) 16   (c) 20   (d) 24

    2. Which TCP flag is set in the very first packet of a three-way
       handshake (the initiating segment)?
       (a) ACK only   (b) SYN only   (c) SYN+ACK   (d) FIN

    3. What does the TCP checksum cover?
       (a) TCP header only
       (b) TCP header + payload
       (c) IP pseudo-header + TCP header + payload
       (d) Entire IP packet including IP header

    4. The TCP Data Offset field is 4 bits wide and measured in 32-bit
       words. What is the maximum TCP header length it can represent?
       (a) 40 bytes   (b) 60 bytes   (c) 64 bytes   (d) 128 bytes

    5. Which TCP option kind number represents Maximum Segment Size (MSS)?
       (a) 0   (b) 1   (c) 2   (d) 3

    Answers: 1-c, 2-b, 3-c, 4-b, 5-c
"""

import struct
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# QUIZ QUESTIONS
# ============================================================================

QUIZ_QUESTIONS = [
    {
        "question": (
            "What is the minimum size of a TCP header in bytes?"
        ),
        "options": {
            "a": "8 bytes",
            "b": "16 bytes",
            "c": "20 bytes",
            "d": "24 bytes",
        },
        "answer": "c",
        "explanation": (
            "The fixed TCP header is 20 bytes (5 x 32-bit words). The data "
            "offset field minimum value is 5, representing 20 bytes."
        ),
    },
    {
        "question": (
            "Which TCP flag is set in the very first packet of a three-way "
            "handshake (the initiating segment)?"
        ),
        "options": {
            "a": "ACK only",
            "b": "SYN only",
            "c": "SYN+ACK",
            "d": "FIN",
        },
        "answer": "b",
        "explanation": (
            "The client sends a SYN segment to initiate the handshake. The "
            "server responds with SYN+ACK, and the client completes with ACK."
        ),
    },
    {
        "question": (
            "What does the TCP checksum cover?"
        ),
        "options": {
            "a": "TCP header only",
            "b": "TCP header + payload",
            "c": "IP pseudo-header + TCP header + payload",
            "d": "Entire IP packet including IP header",
        },
        "answer": "c",
        "explanation": (
            "The TCP checksum is computed over a pseudo-header (src IP, dst IP, "
            "zero byte, protocol number, TCP length) plus the entire TCP segment "
            "(header + payload). This catches misdelivered packets."
        ),
    },
    {
        "question": (
            "The TCP Data Offset field is 4 bits wide and measured in 32-bit "
            "words. What is the maximum TCP header length it can represent?"
        ),
        "options": {
            "a": "40 bytes",
            "b": "60 bytes",
            "c": "64 bytes",
            "d": "128 bytes",
        },
        "answer": "b",
        "explanation": (
            "4 bits can encode values 0-15. The maximum value 15 represents "
            "15 x 4 = 60 bytes. The minimum valid value is 5 (20 bytes), "
            "leaving up to 40 bytes for options."
        ),
    },
    {
        "question": (
            "Which TCP option kind number represents Maximum Segment Size (MSS)?"
        ),
        "options": {
            "a": "0 (End of Option List)",
            "b": "1 (No-Operation / NOP)",
            "c": "2 (Maximum Segment Size)",
            "d": "3 (Window Scale)",
        },
        "answer": "c",
        "explanation": (
            "TCP option kind 2 is MSS. Kind 0 is End of Option List, kind 1 is "
            "NOP (padding), and kind 3 is Window Scale."
        ),
    },
]


# ============================================================================
# Exercise 1: Parse TCP Header Bytes
# ============================================================================

def exercise_1_parse_tcp_header(header_bytes):
    """
    Parse a 20-byte TCP header and extract all fixed fields.

    TCP header layout (20 bytes minimum):
        Bytes  0-1:  Source Port (16 bits)
        Bytes  2-3:  Destination Port (16 bits)
        Bytes  4-7:  Sequence Number (32 bits)
        Bytes  8-11: Acknowledgment Number (32 bits)
        Byte  12:    Data Offset (upper 4 bits, in 32-bit words) + Reserved (lower 4 bits)
        Byte  13:    Flags (8 bits: CWR, ECE, URG, ACK, PSH, RST, SYN, FIN)
        Bytes 14-15: Window Size (16 bits)
        Bytes 16-17: Checksum (16 bits)
        Bytes 18-19: Urgent Pointer (16 bits)

    Args:
        header_bytes: bytes object of exactly 20 bytes.

    Returns:
        A dict with keys:
            "src_port":     int
            "dst_port":     int
            "seq_num":      int
            "ack_num":      int
            "data_offset":  int (header length in bytes, e.g. 20, 24, 32...)
            "flags":        int (the raw 8-bit flags byte)
            "window_size":  int
            "checksum":     int
            "urgent_ptr":   int
        Returns None if header_bytes is not exactly 20 bytes.
    """
    # TODO: Implement TCP header parsing
    pass


# ============================================================================
# Exercise 2: Encode/Decode TCP Flags
# ============================================================================

# Flag bit positions within the 8-bit flags byte (byte 13 of TCP header)
TCP_FLAG_BITS = {
    "FIN": 0,
    "SYN": 1,
    "RST": 2,
    "PSH": 3,
    "ACK": 4,
    "URG": 5,
    "ECE": 6,
    "CWR": 7,
}


def exercise_2a_encode_flags(flag_names):
    """
    Encode a list of TCP flag names into a single 8-bit integer bitmask.

    Flag bit positions (from LSB):
        bit 0: FIN    bit 4: ACK
        bit 1: SYN    bit 5: URG
        bit 2: RST    bit 6: ECE
        bit 3: PSH    bit 7: CWR

    Args:
        flag_names: List of uppercase flag name strings,
                    e.g. ["SYN", "ACK"].

    Returns:
        Integer bitmask (0-255). Returns 0 for an empty list.
        Ignores unrecognized flag names.
    """
    # TODO: Implement flag encoding
    pass


def exercise_2b_decode_flags(flags_byte):
    """
    Decode an 8-bit TCP flags integer into a list of active flag names.

    Args:
        flags_byte: Integer 0-255 representing the TCP flags byte.

    Returns:
        A sorted list of uppercase flag name strings that are set,
        e.g. ["ACK", "SYN"]. Sorted alphabetically.
    """
    # TODO: Implement flag decoding
    pass


# ============================================================================
# Exercise 3: Build a TCP Segment with Options
# ============================================================================

def exercise_3_build_tcp_options(mss=None, window_scale=None, timestamps=None):
    """
    Build a TCP options byte sequence with proper NOP padding.

    Supported options:
        - MSS (kind=2, length=4): 2-byte MSS value
          Format: [0x02, 0x04, MSS_high, MSS_low]

        - Window Scale (kind=3, length=3): 1-byte shift count
          Format: [0x03, 0x03, shift_count]

        - Timestamps (kind=8, length=10): two 4-byte timestamps
          Format: [0x08, 0x0A, TSval(4 bytes), TSecr(4 bytes)]

    Padding rules:
        - Options must be padded with NOP (kind=1, 0x01) bytes so the
          total options length is a multiple of 4 bytes.
        - Insert a single NOP before Window Scale to align it to an
          even boundary (standard practice).
        - End with padding NOPs or End-of-Options (kind=0) as needed
          to reach a 4-byte boundary.

    Args:
        mss:          Integer MSS value (e.g. 1460), or None to omit.
        window_scale: Integer shift count (0-14), or None to omit.
        timestamps:   Tuple of (tsval, tsecr) as integers, or None to omit.

    Returns:
        bytes object containing the encoded options, padded to a
        multiple of 4 bytes. Returns b'' if no options are specified.
    """
    # TODO: Implement TCP option building
    pass


# ============================================================================
# Exercise 4: Calculate TCP Checksum with Pseudo-Header
# ============================================================================

def exercise_4_tcp_checksum(src_ip, dst_ip, tcp_segment):
    """
    Calculate the TCP checksum over the pseudo-header + TCP segment.

    The IPv4 pseudo-header consists of:
        - Source IP address (4 bytes)
        - Destination IP address (4 bytes)
        - Zero byte (1 byte, reserved)
        - Protocol number (1 byte, TCP = 6)
        - TCP length (2 bytes, length of TCP header + payload)

    Checksum algorithm (RFC 793):
        1. Concatenate pseudo-header + TCP segment.
        2. If the total length is odd, pad with a zero byte.
        3. Sum all 16-bit words (big-endian) using ones-complement addition.
        4. Take the ones-complement of the final sum.
        5. Return as a 16-bit unsigned integer.

    Ones-complement addition: after adding two 16-bit values, if there
    is a carry (sum > 0xFFFF), add the carry back into the lower 16 bits.

    Args:
        src_ip:      Source IP as a dotted-quad string, e.g. "192.168.1.1".
        dst_ip:      Destination IP as a dotted-quad string.
        tcp_segment: bytes object containing the full TCP segment
                     (header + payload). The checksum field in the segment
                     should be zeroed before calling this function.

    Returns:
        Integer checksum value (16-bit, 0x0000 to 0xFFFF).
    """
    # TODO: Implement TCP checksum calculation
    pass


# ============================================================================
# Exercise 5: Identify Segment Type from Flags
# ============================================================================

def exercise_5_identify_segment(flags_byte, payload_len=0, seq_num=0, ack_num=0):
    """
    Identify the type of a TCP segment based on its flags and metadata.

    Classification rules (check in this order):
        1. RST flag set                     -> "RST" (connection reset)
        2. SYN + ACK flags set (no FIN)     -> "SYN-ACK" (handshake step 2)
        3. SYN flag set (no ACK, no FIN)    -> "SYN" (handshake step 1)
        4. FIN + ACK flags set              -> "FIN-ACK" (graceful close)
        5. FIN flag set (no ACK)            -> "FIN" (close initiation)
        6. ACK flag set + payload_len > 0   -> "DATA" (data segment)
        7. ACK flag set + payload_len == 0  -> "ACK" (pure acknowledgment)
        8. No recognized pattern            -> "UNKNOWN"

    Note: A keepalive is technically a zero-payload ACK with
    seq_num = expected_seq - 1, but that requires connection state
    tracking, so we classify it as "ACK" here.

    Args:
        flags_byte:  Integer flags byte (0-255).
        payload_len: Integer length of the TCP payload (default 0).
        seq_num:     Sequence number (not used in basic classification).
        ack_num:     Acknowledgment number (not used in basic classification).

    Returns:
        A string identifying the segment type.
    """
    # TODO: Implement segment type identification
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_parse_tcp_header(header_bytes):
    """Solution for Exercise 1."""
    if len(header_bytes) != 20:
        return None

    src_port, dst_port = struct.unpack("!HH", header_bytes[0:4])
    seq_num = struct.unpack("!I", header_bytes[4:8])[0]
    ack_num = struct.unpack("!I", header_bytes[8:12])[0]
    data_offset_byte = header_bytes[12]
    data_offset = ((data_offset_byte >> 4) & 0x0F) * 4
    flags = header_bytes[13]
    window_size = struct.unpack("!H", header_bytes[14:16])[0]
    checksum = struct.unpack("!H", header_bytes[16:18])[0]
    urgent_ptr = struct.unpack("!H", header_bytes[18:20])[0]

    return {
        "src_port": src_port,
        "dst_port": dst_port,
        "seq_num": seq_num,
        "ack_num": ack_num,
        "data_offset": data_offset,
        "flags": flags,
        "window_size": window_size,
        "checksum": checksum,
        "urgent_ptr": urgent_ptr,
    }


def solution_2a_encode_flags(flag_names):
    """Solution for Exercise 2a."""
    bitmask = 0
    for name in flag_names:
        if name in TCP_FLAG_BITS:
            bitmask |= (1 << TCP_FLAG_BITS[name])
    return bitmask


def solution_2b_decode_flags(flags_byte):
    """Solution for Exercise 2b."""
    active = []
    for name, bit in TCP_FLAG_BITS.items():
        if flags_byte & (1 << bit):
            active.append(name)
    return sorted(active)


def solution_3_build_tcp_options(mss=None, window_scale=None, timestamps=None):
    """Solution for Exercise 3."""
    opts = bytearray()

    if mss is not None:
        opts.append(2)       # kind
        opts.append(4)       # length
        opts.extend(struct.pack("!H", mss))

    if window_scale is not None:
        opts.append(1)       # NOP for alignment
        opts.append(3)       # kind
        opts.append(3)       # length
        opts.append(window_scale & 0xFF)

    if timestamps is not None:
        tsval, tsecr = timestamps
        opts.append(1)       # NOP
        opts.append(1)       # NOP
        opts.append(8)       # kind
        opts.append(10)      # length
        opts.extend(struct.pack("!II", tsval, tsecr))

    # Pad to 4-byte boundary
    while len(opts) % 4 != 0:
        opts.append(0)       # End of Option List (kind=0) as padding

    return bytes(opts)


def solution_4_tcp_checksum(src_ip, dst_ip, tcp_segment):
    """Solution for Exercise 4."""
    def ip_to_bytes(ip_str):
        parts = ip_str.split(".")
        return bytes(int(p) for p in parts)

    src = ip_to_bytes(src_ip)
    dst = ip_to_bytes(dst_ip)
    tcp_len = len(tcp_segment)

    pseudo_header = struct.pack("!4s4sBBH", src, dst, 0, 6, tcp_len)

    data = pseudo_header + tcp_segment
    if len(data) % 2 != 0:
        data += b'\x00'

    checksum = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        checksum += word
        # Fold carry bits
        checksum = (checksum & 0xFFFF) + (checksum >> 16)

    # Final fold (in case the previous fold produced a carry)
    checksum = (checksum & 0xFFFF) + (checksum >> 16)
    checksum = ~checksum & 0xFFFF

    return checksum


def solution_5_identify_segment(flags_byte, payload_len=0, seq_num=0, ack_num=0):
    """Solution for Exercise 5."""
    fin = bool(flags_byte & (1 << TCP_FLAG_BITS["FIN"]))
    syn = bool(flags_byte & (1 << TCP_FLAG_BITS["SYN"]))
    rst = bool(flags_byte & (1 << TCP_FLAG_BITS["RST"]))
    ack = bool(flags_byte & (1 << TCP_FLAG_BITS["ACK"]))

    if rst:
        return "RST"
    if syn and ack and not fin:
        return "SYN-ACK"
    if syn and not ack and not fin:
        return "SYN"
    if fin and ack:
        return "FIN-ACK"
    if fin and not ack:
        return "FIN"
    if ack and payload_len > 0:
        return "DATA"
    if ack and payload_len == 0:
        return "ACK"
    return "UNKNOWN"


# ============================================================================
# SELF-TEST
# ============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 23: TCP Segment Format -- Self-Test")
    print("=" * 70)

    passed = 0
    failed = 0

    def check(test_name, got, expected):
        global passed, failed
        if got == expected:
            passed += 1
            print(f"  [PASS] {test_name}")
        else:
            failed += 1
            print(f"  [FAIL] {test_name}")
            print(f"         expected: {expected}")
            print(f"         got:      {got}")

    # ---- Quiz ----
    print("\n--- Quiz Questions ---")
    quiz_answers = ["c", "b", "c", "b", "c"]
    for i, q in enumerate(QUIZ_QUESTIONS):
        check(
            f"Q{i+1}: {q['question'][:50]}...",
            q["answer"],
            quiz_answers[i],
        )

    # ---- Exercise 1: Parse TCP Header ----
    print("\n--- Exercise 1: Parse TCP Header ---")
    # Build a known TCP header: src=8080, dst=443, seq=1000, ack=2000,
    # data_offset=5 (20 bytes), flags=SYN+ACK (0x12), window=65535,
    # checksum=0xABCD, urgent=0
    test_header = struct.pack(
        "!HHIIBBHHH",
        8080,    # src port
        443,     # dst port
        1000,    # seq num
        2000,    # ack num
        (5 << 4),  # data offset = 5 words, reserved = 0
        0x12,    # flags: SYN(0x02) + ACK(0x10) = 0x12
        65535,   # window size
        0xABCD,  # checksum
        0,       # urgent pointer
    )
    parsed = solution_1_parse_tcp_header(test_header)
    check("src_port", parsed["src_port"], 8080)
    check("dst_port", parsed["dst_port"], 443)
    check("seq_num", parsed["seq_num"], 1000)
    check("ack_num", parsed["ack_num"], 2000)
    check("data_offset", parsed["data_offset"], 20)
    check("flags", parsed["flags"], 0x12)
    check("window_size", parsed["window_size"], 65535)
    check("checksum", parsed["checksum"], 0xABCD)
    check("urgent_ptr", parsed["urgent_ptr"], 0)
    check("invalid length returns None", solution_1_parse_tcp_header(b'\x00' * 10), None)

    # ---- Exercise 2: Encode/Decode Flags ----
    print("\n--- Exercise 2: Encode/Decode TCP Flags ---")
    check("encode SYN", solution_2a_encode_flags(["SYN"]), 0x02)
    check("encode SYN+ACK", solution_2a_encode_flags(["SYN", "ACK"]), 0x12)
    check("encode FIN+ACK", solution_2a_encode_flags(["FIN", "ACK"]), 0x11)
    check("encode empty", solution_2a_encode_flags([]), 0x00)
    check("encode all 6 classic",
          solution_2a_encode_flags(["FIN", "SYN", "RST", "PSH", "ACK", "URG"]),
          0x3F)
    check("encode ignores invalid",
          solution_2a_encode_flags(["SYN", "BOGUS"]), 0x02)

    check("decode 0x02", solution_2b_decode_flags(0x02), ["SYN"])
    check("decode 0x12", solution_2b_decode_flags(0x12), ["ACK", "SYN"])
    check("decode 0x00", solution_2b_decode_flags(0x00), [])
    check("decode 0x3F",
          solution_2b_decode_flags(0x3F),
          ["ACK", "FIN", "PSH", "RST", "SYN", "URG"])

    # ---- Exercise 3: Build TCP Options ----
    print("\n--- Exercise 3: Build TCP Options ---")
    opts_mss = solution_3_build_tcp_options(mss=1460)
    check("MSS option length", len(opts_mss), 4)
    check("MSS option kind", opts_mss[0], 2)
    check("MSS option value", struct.unpack("!H", opts_mss[2:4])[0], 1460)

    opts_ws = solution_3_build_tcp_options(window_scale=7)
    check("WS option length mod 4", len(opts_ws) % 4, 0)
    check("WS option has NOP prefix", opts_ws[0], 1)
    check("WS option kind", opts_ws[1], 3)
    check("WS shift count", opts_ws[3], 7)

    opts_ts = solution_3_build_tcp_options(timestamps=(12345, 67890))
    check("TS option length mod 4", len(opts_ts) % 4, 0)
    check("TS option length", len(opts_ts), 12)

    opts_all = solution_3_build_tcp_options(mss=1460, window_scale=7, timestamps=(100, 200))
    check("all options length mod 4", len(opts_all) % 4, 0)

    opts_none = solution_3_build_tcp_options()
    check("no options returns empty", opts_none, b'')

    # ---- Exercise 4: TCP Checksum ----
    print("\n--- Exercise 4: TCP Checksum ---")
    # Build a simple SYN segment with zeroed checksum, then verify checksum
    syn_header = struct.pack(
        "!HHIIBBHHH",
        12345,   # src port
        80,      # dst port
        100,     # seq
        0,       # ack
        (5 << 4),  # data offset
        0x02,    # SYN
        8192,    # window
        0x0000,  # checksum = 0 for calculation
        0,       # urgent
    )
    cksum = solution_4_tcp_checksum("10.0.0.1", "10.0.0.2", syn_header)
    check("checksum is non-zero", cksum != 0, True)
    check("checksum fits 16 bits", 0 <= cksum <= 0xFFFF, True)

    # Verify: inserting the checksum and recalculating should yield 0
    seg_with_cksum = syn_header[:16] + struct.pack("!H", cksum) + syn_header[18:]
    verify = solution_4_tcp_checksum("10.0.0.1", "10.0.0.2", seg_with_cksum)
    check("verify checksum (should be 0 or 0xFFFF)",
          verify in (0x0000, 0xFFFF), True)

    # Test with payload
    payload = b"GET / HTTP/1.1\r\n"
    seg_with_payload = syn_header + payload
    cksum2 = solution_4_tcp_checksum("192.168.1.100", "93.184.216.34", seg_with_payload)
    check("checksum with payload is non-zero", cksum2 != 0, True)

    # ---- Exercise 5: Identify Segment Type ----
    print("\n--- Exercise 5: Identify Segment Type ---")
    check("SYN", solution_5_identify_segment(0x02), "SYN")
    check("SYN-ACK", solution_5_identify_segment(0x12), "SYN-ACK")
    check("ACK", solution_5_identify_segment(0x10, payload_len=0), "ACK")
    check("DATA", solution_5_identify_segment(0x18, payload_len=1400), "DATA")
    check("FIN-ACK", solution_5_identify_segment(0x11), "FIN-ACK")
    check("FIN (no ACK)", solution_5_identify_segment(0x01), "FIN")
    check("RST", solution_5_identify_segment(0x04), "RST")
    check("RST overrides SYN", solution_5_identify_segment(0x06), "RST")
    check("UNKNOWN (no flags)", solution_5_identify_segment(0x00), "UNKNOWN")

    # ---- Summary ----
    print("\n" + "=" * 70)
    total = passed + failed
    print(f"Results: {passed}/{total} passed, {failed} failed")
    if failed == 0:
        print("All tests passed.")
    else:
        print("Some tests failed -- review the output above.")
    print("=" * 70)
