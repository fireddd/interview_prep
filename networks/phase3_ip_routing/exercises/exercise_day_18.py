"""
Exercise -- Day 18: ICMP (Internet Control Message Protocol)

Build parsers and generators for ICMP messages, simulate ping RTT
statistics, implement traceroute logic, and classify ICMP type/code
pairs into human-readable descriptions.

Concepts covered:
    - ICMP message structure (type, code, checksum, payload)
    - Echo request/reply construction and parsing
    - RTT statistics (min/avg/max/stddev) as used by ping
    - Traceroute simulation via TTL increment and Time Exceeded messages
    - ICMP type and code classification for network diagnostics

All implementations use only the Python standard library.
"""

import struct
import math

# ---- Quiz ----------------------------------------------------------------
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


QUIZ = [
    {"question": "1. What protocol number identifies ICMP in the IP header?",
     "options": {"A": "6 (same as TCP)",
                 "B": "17 (same as UDP)",
                 "C": "1",
                 "D": "58"},
     "answer": "C",
     "explanation": "ICMP is IP protocol number 1. Protocol 58 is ICMPv6. "
                    "TCP is 6 and UDP is 17."},
    {"question": "2. Which ICMP type/code indicates 'Host Unreachable'?",
     "options": {"A": "Type 0, Code 0",
                 "B": "Type 3, Code 1",
                 "C": "Type 8, Code 0",
                 "D": "Type 11, Code 0"},
     "answer": "B",
     "explanation": "Type 3 is Destination Unreachable. Code 1 within Type 3 "
                    "means Host Unreachable. Type 0 is Echo Reply, Type 8 is "
                    "Echo Request, Type 11 is Time Exceeded."},
    {"question": "3. What happens when a router decrements an IP packet's TTL to 0?",
     "options": {"A": "The router silently drops the packet",
                 "B": "The router forwards the packet anyway",
                 "C": "The router sends an ICMP Time Exceeded (Type 11, Code 0) "
                      "back to the source",
                 "D": "The router sends an ICMP Redirect (Type 5) to the source"},
     "answer": "C",
     "explanation": "When TTL expires in transit, the router drops the packet and "
                    "sends ICMP Type 11 Code 0 (TTL Exceeded in Transit) to the "
                    "source. This is the mechanism that makes traceroute work."},
    {"question": "4. How does an HFT firm use ICMP for latency measurement?",
     "options": {"A": "ICMP is never used in HFT environments",
                 "B": "ICMP Echo (ping) measures round-trip time to exchanges and "
                      "between network hops for path optimization",
                 "C": "ICMP is used to send trade orders with low overhead",
                 "D": "ICMP replaces TCP for reliable order delivery"},
     "answer": "B",
     "explanation": "HFT firms use ICMP echo to measure baseline RTT to exchanges, "
                    "detect asymmetric paths, and monitor network health. Traceroute "
                    "(ICMP TTL exceeded) reveals hop counts and per-hop latency, "
                    "critical for path optimization."},
    {"question": "5. What is the minimum size of an ICMP message?",
     "options": {"A": "4 bytes (type + code + checksum only)",
                 "B": "8 bytes (type + code + checksum + rest-of-header)",
                 "C": "20 bytes (same as IP header)",
                 "D": "64 bytes (minimum Ethernet payload)"},
     "answer": "B",
     "explanation": "Every ICMP message has a minimum 8-byte header: 1 byte type, "
                    "1 byte code, 2 bytes checksum, and 4 bytes that vary by type "
                    "(e.g., identifier + sequence number for echo). Additional "
                    "payload data may follow."},
]

# ---- Helper: Internet checksum (RFC 1071) --------------------------------

def _internet_checksum(data: bytes) -> int:
    """Compute the Internet checksum per RFC 1071.

    This is used by ICMP (and IP, TCP, UDP) to verify header integrity.
    The algorithm sums all 16-bit words, folds carries, and takes the
    ones-complement of the result.
    """
    if len(data) % 2:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        total += word
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


# ---- Exercise 1: Parse ICMP message --------------------------------------

def exercise_1_parse_icmp(raw_bytes: bytes) -> dict:
    """
    Parse raw ICMP bytes and extract the header fields.

    ICMP header layout (first 8 bytes):
        Byte 0:    Type     (1 byte)
        Byte 1:    Code     (1 byte)
        Bytes 2-3: Checksum (2 bytes, big-endian)
        Bytes 4-7: Rest of header (4 bytes, interpretation varies by type)

    For Echo Request (type 8) and Echo Reply (type 0), bytes 4-7 are:
        Bytes 4-5: Identifier     (2 bytes, big-endian)
        Bytes 6-7: Sequence Number (2 bytes, big-endian)

    Anything after byte 7 is the payload/data.

    Args:
        raw_bytes: Raw ICMP message bytes (at least 8 bytes).

    Returns:
        A dict with keys:
            "type":       int -- ICMP type
            "code":       int -- ICMP code
            "checksum":   int -- checksum value from the header
            "valid":      bool -- True if the checksum verifies correctly
            "identifier": int or None -- set for type 0 and type 8
            "sequence":   int or None -- set for type 0 and type 8
            "payload":    bytes -- everything after the 8-byte header
    """
    raise NotImplementedError("Complete exercise_1_parse_icmp")


# ---- Exercise 2: Build ICMP echo request ---------------------------------

def exercise_2_build_echo_request(identifier: int, sequence: int,
                                   data: bytes = b"abcdefghijklmnop") -> bytes:
    """
    Construct a valid ICMP Echo Request message.

    Echo Request format:
        Type:            8  (1 byte)
        Code:            0  (1 byte)
        Checksum:        computed (2 bytes, big-endian)
        Identifier:      identifier (2 bytes, big-endian)
        Sequence Number: sequence (2 bytes, big-endian)
        Data:            data (variable length)

    Steps:
        1. Pack the header with checksum = 0.
        2. Append the data payload.
        3. Compute the Internet checksum over the entire message.
        4. Re-pack the header with the correct checksum.

    Args:
        identifier: 16-bit identifier (usually PID of the pinger).
        sequence:   16-bit sequence number.
        data:       payload bytes to include after the header.

    Returns:
        Complete ICMP Echo Request as bytes, with valid checksum.
    """
    raise NotImplementedError("Complete exercise_2_build_echo_request")


# ---- Exercise 3: Simulate ping RTT calculation ---------------------------

def exercise_3_ping_rtt(timestamps: list) -> dict:
    """
    Given a list of (send_time, recv_time) tuples in seconds, compute
    ping-style RTT statistics.

    Each tuple represents one echo request/reply pair:
        send_time: time.time() when the request was sent
        recv_time: time.time() when the reply was received

    Compute:
        - rtt for each pair: (recv_time - send_time) * 1000  (in milliseconds)
        - min RTT
        - avg RTT (arithmetic mean)
        - max RTT
        - stddev RTT (population standard deviation)
        - packet_loss: 0.0 (all packets received in this simplified model)

    Args:
        timestamps: list of (send_time, recv_time) floats.

    Returns:
        A dict with keys:
            "rtts_ms":     list of float -- individual RTTs in ms
            "min_ms":      float -- minimum RTT
            "avg_ms":      float -- average RTT
            "max_ms":      float -- maximum RTT
            "stddev_ms":   float -- population standard deviation
            "packet_loss": float -- 0.0 in this exercise
            "count":       int   -- number of samples
    """
    raise NotImplementedError("Complete exercise_3_ping_rtt")


# ---- Exercise 4: Simulate traceroute logic --------------------------------

def exercise_4_traceroute(network_hops: list, max_ttl: int = 30) -> list:
    """
    Simulate traceroute by incrementing TTL and collecting ICMP responses.

    In real traceroute:
        - Send a packet with TTL=1. The first router decrements to 0 and
          sends back ICMP Time Exceeded (Type 11, Code 0).
        - Send with TTL=2. The second router responds similarly.
        - Continue until the destination replies with ICMP Echo Reply
          (Type 0, Code 0) or max_ttl is reached.

    Simulation:
        network_hops is a list of dicts representing each hop:
            {"ip": "10.0.0.1", "rtt_ms": 1.2}
        The last entry represents the destination.

        For TTL = i (1-indexed), the i-th hop responds:
            - If i < len(network_hops): ICMP Time Exceeded
            - If i == len(network_hops): ICMP Echo Reply (destination reached)
            - If i > len(network_hops): should not occur (stop at destination)

        Stop when destination is reached or TTL exceeds max_ttl.

    Args:
        network_hops: list of {"ip": str, "rtt_ms": float} dicts.
        max_ttl: maximum TTL to try.

    Returns:
        A list of dicts, one per TTL probe:
            {"ttl": int, "ip": str, "rtt_ms": float,
             "icmp_type": int, "icmp_code": int, "status": str}

        status is "time_exceeded" for intermediate hops and
        "echo_reply" for the destination.
    """
    raise NotImplementedError("Complete exercise_4_traceroute")


# ---- Exercise 5: Classify ICMP types -------------------------------------

def exercise_5_classify_icmp(icmp_type: int, icmp_code: int) -> str:
    """
    Given an ICMP type and code, return a human-readable description.

    Must handle at least these combinations:

        Type 0,  Code 0  -> "Echo Reply"
        Type 3,  Code 0  -> "Network Unreachable"
        Type 3,  Code 1  -> "Host Unreachable"
        Type 3,  Code 2  -> "Protocol Unreachable"
        Type 3,  Code 3  -> "Port Unreachable"
        Type 3,  Code 4  -> "Fragmentation Needed"
        Type 3,  Code 13 -> "Communication Administratively Prohibited"
        Type 5,  Code 0  -> "Redirect for Network"
        Type 5,  Code 1  -> "Redirect for Host"
        Type 8,  Code 0  -> "Echo Request"
        Type 9,  Code 0  -> "Router Advertisement"
        Type 10, Code 0  -> "Router Solicitation"
        Type 11, Code 0  -> "TTL Exceeded in Transit"
        Type 11, Code 1  -> "Fragment Reassembly Time Exceeded"

    For unrecognized combinations, return "Unknown (type=X, code=Y)".

    Args:
        icmp_type: ICMP type number.
        icmp_code: ICMP code number.

    Returns:
        Human-readable string describing the ICMP message.
    """
    raise NotImplementedError("Complete exercise_5_classify_icmp")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_parse_icmp(raw_bytes: bytes) -> dict:
    """Parse raw ICMP bytes and extract header fields."""
    if len(raw_bytes) < 8:
        raise ValueError(f"ICMP message too short: {len(raw_bytes)} bytes (need >= 8)")

    icmp_type, code, checksum = struct.unpack("!BBH", raw_bytes[:4])

    # Verify checksum: compute over the entire message; valid if result is 0
    valid = _internet_checksum(raw_bytes) == 0

    identifier = None
    sequence = None
    if icmp_type in (0, 8):
        identifier, sequence = struct.unpack("!HH", raw_bytes[4:8])

    payload = raw_bytes[8:]

    return {
        "type": icmp_type,
        "code": code,
        "checksum": checksum,
        "valid": valid,
        "identifier": identifier,
        "sequence": sequence,
        "payload": payload,
    }


def solution_2_build_echo_request(identifier: int, sequence: int,
                                   data: bytes = b"abcdefghijklmnop") -> bytes:
    """Construct a valid ICMP Echo Request message."""
    icmp_type = 8
    code = 0
    checksum_placeholder = 0

    # Pack header with zero checksum + data
    header = struct.pack("!BBHHH", icmp_type, code, checksum_placeholder,
                         identifier, sequence)
    message = header + data

    # Compute checksum over the full message
    checksum = _internet_checksum(message)

    # Re-pack with correct checksum
    header = struct.pack("!BBHHH", icmp_type, code, checksum,
                         identifier, sequence)
    return header + data


def solution_3_ping_rtt(timestamps: list) -> dict:
    """Compute ping-style RTT statistics from send/receive timestamps."""
    rtts_ms = [(recv - send) * 1000.0 for send, recv in timestamps]
    count = len(rtts_ms)

    min_rtt = min(rtts_ms)
    max_rtt = max(rtts_ms)
    avg_rtt = sum(rtts_ms) / count

    # Population standard deviation
    variance = sum((r - avg_rtt) ** 2 for r in rtts_ms) / count
    stddev = math.sqrt(variance)

    return {
        "rtts_ms": [round(r, 3) for r in rtts_ms],
        "min_ms": round(min_rtt, 3),
        "avg_ms": round(avg_rtt, 3),
        "max_ms": round(max_rtt, 3),
        "stddev_ms": round(stddev, 3),
        "packet_loss": 0.0,
        "count": count,
    }


def solution_4_traceroute(network_hops: list, max_ttl: int = 30) -> list:
    """Simulate traceroute by incrementing TTL and collecting ICMP responses."""
    results = []
    num_hops = len(network_hops)

    for ttl in range(1, max_ttl + 1):
        if ttl > num_hops:
            break

        hop = network_hops[ttl - 1]

        if ttl < num_hops:
            # Intermediate hop: Time Exceeded
            results.append({
                "ttl": ttl,
                "ip": hop["ip"],
                "rtt_ms": hop["rtt_ms"],
                "icmp_type": 11,
                "icmp_code": 0,
                "status": "time_exceeded",
            })
        else:
            # Destination reached: Echo Reply
            results.append({
                "ttl": ttl,
                "ip": hop["ip"],
                "rtt_ms": hop["rtt_ms"],
                "icmp_type": 0,
                "icmp_code": 0,
                "status": "echo_reply",
            })
            break

    return results


def solution_5_classify_icmp(icmp_type: int, icmp_code: int) -> str:
    """Classify an ICMP type/code pair into a human-readable description."""
    table = {
        (0, 0): "Echo Reply",
        (3, 0): "Network Unreachable",
        (3, 1): "Host Unreachable",
        (3, 2): "Protocol Unreachable",
        (3, 3): "Port Unreachable",
        (3, 4): "Fragmentation Needed",
        (3, 13): "Communication Administratively Prohibited",
        (5, 0): "Redirect for Network",
        (5, 1): "Redirect for Host",
        (8, 0): "Echo Request",
        (9, 0): "Router Advertisement",
        (10, 0): "Router Solicitation",
        (11, 0): "TTL Exceeded in Transit",
        (11, 1): "Fragment Reassembly Time Exceeded",
    }
    return table.get((icmp_type, icmp_code),
                     f"Unknown (type={icmp_type}, code={icmp_code})")


# ===========================================================================
# Main -- self-test runner
# ===========================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("  EXERCISE -- DAY 18: ICMP")
    print("=" * 60)

    # ---- Quiz ------------------------------------------------------------
    print("\n" + "=" * 60)
    print("QUIZ")
    print("=" * 60)
    for q in QUIZ:
        print(f"\n{q['question']}")
        for k, v in q["options"].items():
            print(f"  {k}. {v}")
        print(f"  --> {q['answer']}: {q['explanation']}")

    # ---- Exercise 1: Parse ICMP ------------------------------------------
    print("\n" + "=" * 60)
    print("Exercise 1 -- Parse ICMP Message")
    print("=" * 60)

    # Build a known echo request, then parse it
    test_echo = solution_2_build_echo_request(0x1234, 1, b"PING_TEST")
    parsed = solution_1_parse_icmp(test_echo)
    assert parsed["type"] == 8, f"Expected type 8, got {parsed['type']}"
    assert parsed["code"] == 0, f"Expected code 0, got {parsed['code']}"
    assert parsed["valid"] is True, "Checksum should be valid"
    assert parsed["identifier"] == 0x1234, f"Expected id 0x1234, got {parsed['identifier']}"
    assert parsed["sequence"] == 1, f"Expected seq 1, got {parsed['sequence']}"
    assert parsed["payload"] == b"PING_TEST", f"Payload mismatch: {parsed['payload']}"
    print(f"  Type: {parsed['type']} (Echo Request)")
    print(f"  Code: {parsed['code']}")
    print(f"  Checksum: 0x{parsed['checksum']:04x} (valid={parsed['valid']})")
    print(f"  Identifier: 0x{parsed['identifier']:04x}")
    print(f"  Sequence: {parsed['sequence']}")
    print(f"  Payload: {parsed['payload']}")

    # Test with corrupted checksum
    corrupted = bytearray(test_echo)
    corrupted[2] ^= 0xFF  # flip checksum byte
    corrupted = bytes(corrupted)
    parsed_bad = solution_1_parse_icmp(corrupted)
    assert parsed_bad["valid"] is False, "Corrupted checksum should be invalid"
    print(f"  Corrupted checksum detected: valid={parsed_bad['valid']} -- OK")

    # ---- Exercise 2: Build Echo Request -----------------------------------
    print("\n" + "=" * 60)
    print("Exercise 2 -- Build ICMP Echo Request")
    print("=" * 60)

    echo_req = solution_2_build_echo_request(0xBEEF, 42, b"HFT_PING")
    assert len(echo_req) == 8 + len(b"HFT_PING"), f"Wrong length: {len(echo_req)}"
    assert echo_req[0] == 8, "First byte must be type 8"
    assert echo_req[1] == 0, "Second byte must be code 0"
    assert _internet_checksum(echo_req) == 0, "Checksum must verify to 0"
    ident, seq = struct.unpack("!HH", echo_req[4:8])
    assert ident == 0xBEEF, f"Identifier mismatch: 0x{ident:04x}"
    assert seq == 42, f"Sequence mismatch: {seq}"
    print(f"  Built echo request: {len(echo_req)} bytes")
    print(f"  Type: {echo_req[0]}, Code: {echo_req[1]}")
    print(f"  Checksum: 0x{struct.unpack('!H', echo_req[2:4])[0]:04x} (verifies to 0)")
    print(f"  Identifier: 0x{ident:04x}, Sequence: {seq}")
    print(f"  Payload: {echo_req[8:]}")

    # ---- Exercise 3: Ping RTT Calculation ---------------------------------
    print("\n" + "=" * 60)
    print("Exercise 3 -- Ping RTT Statistics")
    print("=" * 60)

    test_timestamps = [
        (1000.000, 1000.0012),   # 1.2 ms
        (1001.000, 1001.0008),   # 0.8 ms
        (1002.000, 1002.0015),   # 1.5 ms
        (1003.000, 1003.0010),   # 1.0 ms
        (1004.000, 1004.0011),   # 1.1 ms
        (1005.000, 1005.0025),   # 2.5 ms
        (1006.000, 1006.0009),   # 0.9 ms
        (1007.000, 1007.0013),   # 1.3 ms
    ]
    stats = solution_3_ping_rtt(test_timestamps)
    assert stats["count"] == 8, f"Expected 8 samples, got {stats['count']}"
    assert abs(stats["min_ms"] - 0.8) < 0.01, f"Min RTT mismatch: {stats['min_ms']}"
    assert abs(stats["max_ms"] - 2.5) < 0.01, f"Max RTT mismatch: {stats['max_ms']}"
    expected_avg = (1.2 + 0.8 + 1.5 + 1.0 + 1.1 + 2.5 + 0.9 + 1.3) / 8
    assert abs(stats["avg_ms"] - expected_avg) < 0.01, f"Avg RTT mismatch: {stats['avg_ms']}"
    print(f"  {stats['count']} packets transmitted, {stats['count']} received, "
          f"{stats['packet_loss']}% packet loss")
    print(f"  rtt min/avg/max/stddev = {stats['min_ms']}/{stats['avg_ms']}/"
          f"{stats['max_ms']}/{stats['stddev_ms']} ms")

    # ---- Exercise 4: Traceroute Simulation --------------------------------
    print("\n" + "=" * 60)
    print("Exercise 4 -- Traceroute Simulation")
    print("=" * 60)

    hops = [
        {"ip": "192.168.1.1",    "rtt_ms": 0.5},
        {"ip": "10.0.0.1",       "rtt_ms": 1.2},
        {"ip": "172.16.0.1",     "rtt_ms": 3.8},
        {"ip": "203.0.113.1",    "rtt_ms": 8.1},
        {"ip": "198.51.100.50",  "rtt_ms": 12.4},
    ]
    trace = solution_4_traceroute(hops)
    assert len(trace) == 5, f"Expected 5 hops, got {len(trace)}"
    for i, hop in enumerate(trace[:-1]):
        assert hop["icmp_type"] == 11, f"Hop {i+1} should be Time Exceeded"
        assert hop["status"] == "time_exceeded"
    assert trace[-1]["icmp_type"] == 0, "Last hop should be Echo Reply"
    assert trace[-1]["status"] == "echo_reply"
    print(f"  traceroute to {hops[-1]['ip']}, {len(hops)} hops max\n")
    for hop in trace:
        icmp_desc = solution_5_classify_icmp(hop["icmp_type"], hop["icmp_code"])
        print(f"  {hop['ttl']:>2}  {hop['ip']:<18} {hop['rtt_ms']:>8.3f} ms  "
              f"[{icmp_desc}]")

    # ---- Exercise 5: Classify ICMP Types ----------------------------------
    print("\n" + "=" * 60)
    print("Exercise 5 -- Classify ICMP Types")
    print("=" * 60)

    test_cases = [
        (0, 0, "Echo Reply"),
        (3, 0, "Network Unreachable"),
        (3, 1, "Host Unreachable"),
        (3, 3, "Port Unreachable"),
        (3, 4, "Fragmentation Needed"),
        (3, 13, "Communication Administratively Prohibited"),
        (5, 0, "Redirect for Network"),
        (8, 0, "Echo Request"),
        (11, 0, "TTL Exceeded in Transit"),
        (11, 1, "Fragment Reassembly Time Exceeded"),
        (99, 99, "Unknown (type=99, code=99)"),
    ]
    all_pass = True
    for icmp_type, icmp_code, expected in test_cases:
        result = solution_5_classify_icmp(icmp_type, icmp_code)
        status = "OK" if result == expected else "FAIL"
        if result != expected:
            all_pass = False
        print(f"  Type {icmp_type:>2}, Code {icmp_code:>2} -> {result:<45} [{status}]")

    assert all_pass, "Some classifications failed"

    print("\n" + "=" * 60)
    print("  All exercises verified successfully.")
    print("=" * 60)
