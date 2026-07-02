"""
Exercise: Day 15 - IPv4 Header Deep Dive

Parse, validate, and construct IPv4 headers at the byte level.
Skills critical for HFT network programming where every byte matters.
"""

import struct
import socket
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS
# ============================================================

QUIZ = [
    {
        "question": "What is the minimum size of an IPv4 header (no options)?",
        "options": {"A": "10 bytes", "B": "20 bytes", "C": "32 bytes", "D": "64 bytes"},
        "answer": "B",
        "explanation": (
            "IHL minimum is 5, meaning 5 x 4 = 20 bytes. In HFT, options are"
            " never used to keep overhead minimal."
        ),
    },
    {
        "question": (
            "Which field is decremented by each router and causes discard at zero?"
        ),
        "options": {
            "A": "Identification", "B": "Fragment Offset",
            "C": "Time to Live (TTL)", "D": "Header Checksum",
        },
        "answer": "C",
        "explanation": (
            "TTL decrements at each hop. In HFT co-lo networks, TTL is often"
            " set low (2-3) to prevent misrouted packets escaping the segment."
        ),
    },
    {
        "question": "The IPv4 header checksum covers which portion of the packet?",
        "options": {
            "A": "Entire packet", "B": "Only the header",
            "C": "Only the payload", "D": "Header + first 8 bytes of payload",
        },
        "answer": "B",
        "explanation": (
            "Header-only checksum lets routers verify integrity without reading"
            " the full payload, reducing forwarding latency."
        ),
    },
    {
        "question": "What value does the Protocol field hold for UDP traffic?",
        "options": {"A": "1", "B": "6", "C": "17", "D": "47"},
        "answer": "C",
        "explanation": (
            "Protocol 17 = UDP (dominant for HFT market data multicast feeds)."
            " 6 = TCP (order entry), 1 = ICMP, 47 = GRE."
        ),
    },
    {
        "question": "If IHL = 7, how large is the header and how many bytes of options?",
        "options": {
            "A": "28 total, 8 options", "B": "28 total, 12 options",
            "C": "32 total, 12 options", "D": "24 total, 4 options",
        },
        "answer": "A",
        "explanation": (
            "IHL=7 -> 7x4=28 bytes total. 28-20 = 8 bytes of options. Options"
            " add overhead and are avoided in latency-sensitive HFT paths."
        ),
    },
]

# ============================================================
# EXERCISES
# ============================================================

def exercise_1_parse_ipv4_header(raw_bytes):
    """Parse raw IPv4 header bytes (>= 20 bytes) and return a dict with keys:
    version (int), ihl (int), total_len (int), ttl (int), protocol (int),
    src_ip (str, dotted-decimal), dst_ip (str, dotted-decimal).
    Hint: version/IHL share byte 0; total_len at 2:4; TTL byte 8; protocol
    byte 9; src 12:16; dst 16:20. Use struct.unpack('!H', ...) for shorts."""
    pass  # YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def exercise_1_parse_ipv4_header_solution(raw_bytes):
    """Solution for Exercise 1."""
    ver_ihl = raw_bytes[0]
    return {
        "version": (ver_ihl >> 4) & 0x0F,
        "ihl": ver_ihl & 0x0F,
        "total_len": struct.unpack("!H", raw_bytes[2:4])[0],
        "ttl": raw_bytes[8],
        "protocol": raw_bytes[9],
        "src_ip": socket.inet_ntoa(raw_bytes[12:16]),
        "dst_ip": socket.inet_ntoa(raw_bytes[16:20]),
    }


def exercise_2_compute_checksum(header_bytes):
    """Compute IPv4 header checksum (RFC 791 one's complement algorithm).
    1. Zero the checksum field (bytes 10-11).
    2. Sum all 16-bit big-endian words.
    3. Fold carries: while sum > 0xFFFF, add upper 16 bits to lower 16.
    4. Return one's complement (~sum & 0xFFFF)."""
    pass  # YOUR CODE HERE


def exercise_2_compute_checksum_solution(header_bytes):
    """Solution for Exercise 2."""
    data = bytearray(header_bytes)
    data[10] = 0
    data[11] = 0
    if len(data) % 2 != 0:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) | data[i + 1]
    while total > 0xFFFF:
        total = (total >> 16) + (total & 0xFFFF)
    return ~total & 0xFFFF


def exercise_3_identify_address_class(ip_string):
    """Return the classful address class ('A'-'E') for a dotted-decimal IP.
    Class A: 0-127, B: 128-191, C: 192-223, D: 224-239, E: 240-255."""
    pass  # YOUR CODE HERE


def exercise_3_identify_address_class_solution(ip_string):
    """Solution for Exercise 3."""
    first = int(ip_string.split(".")[0])
    if first <= 127:
        return "A"
    if first <= 191:
        return "B"
    if first <= 223:
        return "C"
    if first <= 239:
        return "D"
    return "E"


def exercise_4_ttl_and_protocol(raw_bytes):
    """Extract TTL (byte 8) and protocol (byte 9) from raw header bytes.
    Map protocol number to name: {1:ICMP, 2:IGMP, 6:TCP, 17:UDP, 47:GRE,
    50:ESP}. Unknown -> 'UNKNOWN(<num>)'.
    Return dict with keys: ttl, protocol_num, protocol_name."""
    pass  # YOUR CODE HERE


def exercise_4_ttl_and_protocol_solution(raw_bytes):
    """Solution for Exercise 4."""
    names = {1: "ICMP", 2: "IGMP", 6: "TCP", 17: "UDP", 47: "GRE", 50: "ESP"}
    proto = raw_bytes[9]
    return {
        "ttl": raw_bytes[8],
        "protocol_num": proto,
        "protocol_name": names.get(proto, "UNKNOWN({})".format(proto)),
    }


def exercise_5_build_ipv4_header(src_ip, dst_ip, ttl=64, protocol=17,
                                  identification=0, flags=0x2, payload_size=0):
    """Build a valid 20-byte IPv4 header (no options) with correct checksum.
    Steps: version=4/IHL=5 -> byte 0x45, TOS=0, total_length=20+payload_size,
    flags_frag=(flags<<13), pack with '!BBHHHBBH4s4s' and checksum=0,
    compute checksum, re-pack with correct checksum. Return 20 bytes."""
    pass  # YOUR CODE HERE


def exercise_5_build_ipv4_header_solution(src_ip, dst_ip, ttl=64, protocol=17,
                                           identification=0, flags=0x2,
                                           payload_size=0):
    """Solution for Exercise 5."""
    total_length = 20 + payload_size
    flags_frag = (flags << 13) & 0xFFFF
    src = socket.inet_aton(src_ip)
    dst = socket.inet_aton(dst_ip)
    fmt = "!BBHHHBBH4s4s"
    args = (0x45, 0, total_length, identification, flags_frag,
            ttl, protocol, 0, src, dst)
    header = struct.pack(fmt, *args)
    cksum = exercise_2_compute_checksum_solution(header)
    return struct.pack(fmt, 0x45, 0, total_length, identification,
                       flags_frag, ttl, protocol, cksum, src, dst)

# ============================================================
# SELF-TEST
# ============================================================

def _verify_ones_complement(data):
    """Sum all 16-bit words; if checksum is valid, complement folds to 0."""
    s = 0
    for i in range(0, len(data), 2):
        s += (data[i] << 8) | data[i + 1]
    while s > 0xFFFF:
        s = (s >> 16) + (s & 0xFFFF)
    return ~s & 0xFFFF


def _check(label, got, expected, counters):
    ok = got == expected
    counters[0 if ok else 1] += 1
    print("  {}: {} = {} (expected {})".format("PASS" if ok else "FAIL",
                                                label, got, expected))


if __name__ == "__main__":
    # -- Quiz --
    print("=" * 60)
    print("QUIZ - IPv4 Header")
    print("=" * 60)
    for i, q in enumerate(QUIZ, 1):
        print("\nQ{}: {}".format(i, q["question"]))
        for k, v in sorted(q["options"].items()):
            print("  {}) {}".format(k, v))
        print("  --> Answer: {}  |  {}".format(q["answer"], q["explanation"]))

    # -- Exercises --
    print("\n" + "=" * 60)
    print("EXERCISE VERIFICATION")
    print("=" * 60)
    c = [0, 0]  # [passed, failed]

    # Sample header: TCP, 192.168.1.100 -> 10.0.0.1, TTL 64, payload 100
    sample = exercise_5_build_ipv4_header_solution(
        "192.168.1.100", "10.0.0.1", ttl=64, protocol=6,
        identification=0x1234, payload_size=100)

    # Ex1: parse
    print("\n--- Exercise 1: Parse IPv4 Header ---")
    r = exercise_1_parse_ipv4_header_solution(sample)
    for k, exp in [("version", 4), ("ihl", 5), ("total_len", 120),
                   ("ttl", 64), ("protocol", 6),
                   ("src_ip", "192.168.1.100"), ("dst_ip", "10.0.0.1")]:
        _check(k, r[k], exp, c)

    # Ex2: checksum
    print("\n--- Exercise 2: Compute Checksum ---")
    _check("valid_header_verification", _verify_ones_complement(sample), 0, c)
    zeroed = bytearray(sample)
    zeroed[10] = zeroed[11] = 0
    orig_cksum = struct.unpack("!H", sample[10:12])[0]
    _check("recomputed_checksum",
           exercise_2_compute_checksum_solution(bytes(zeroed)), orig_cksum, c)

    # Ex3: address class
    print("\n--- Exercise 3: Identify Address Class ---")
    for ip, cls in [("10.0.0.1", "A"), ("127.0.0.1", "A"),
                    ("172.16.0.1", "B"), ("192.168.1.1", "C"),
                    ("224.0.0.5", "D"), ("240.0.0.1", "E")]:
        _check(ip, exercise_3_identify_address_class_solution(ip), cls, c)

    # Ex4: TTL + protocol
    print("\n--- Exercise 4: TTL and Protocol ---")
    r = exercise_4_ttl_and_protocol_solution(sample)
    _check("ttl", r["ttl"], 64, c)
    _check("protocol_num", r["protocol_num"], 6, c)
    _check("protocol_name", r["protocol_name"], "TCP", c)
    udp = exercise_5_build_ipv4_header_solution("10.1.1.1", "10.1.1.2",
                                                 ttl=128, protocol=17)
    _check("udp_name", exercise_4_ttl_and_protocol_solution(udp)["protocol_name"],
           "UDP", c)
    unk = exercise_5_build_ipv4_header_solution("10.1.1.1", "10.1.1.2",
                                                 protocol=99)
    _check("unknown_proto",
           exercise_4_ttl_and_protocol_solution(unk)["protocol_name"],
           "UNKNOWN(99)", c)

    # Ex5: build header
    print("\n--- Exercise 5: Build IPv4 Header ---")
    built = exercise_5_build_ipv4_header_solution(
        "172.16.0.10", "172.16.0.20", ttl=32, protocol=17,
        identification=0xABCD, payload_size=50)
    _check("length", len(built), 20, c)
    _check("ver_ihl", built[0], 0x45, c)
    _check("total_length", struct.unpack("!H", built[2:4])[0], 70, c)
    _check("checksum_valid", _verify_ones_complement(built), 0, c)
    p = exercise_1_parse_ipv4_header_solution(built)
    for k, exp in [("src_ip", "172.16.0.10"), ("dst_ip", "172.16.0.20"),
                   ("ttl", 32), ("protocol", 17)]:
        _check("roundtrip_" + k, p[k], exp, c)

    # Summary
    total = c[0] + c[1]
    print("\n" + "=" * 60)
    print("RESULTS: {} / {} checks passed".format(c[0], total))
    print("All checks passed." if c[1] == 0
          else "{} check(s) FAILED.".format(c[1]))
    print("=" * 60)
