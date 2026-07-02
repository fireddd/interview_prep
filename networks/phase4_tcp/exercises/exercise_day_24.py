"""
Exercise Day 24: Three-Way Handshake
=====================================

Computer Networks for HFT -- Phase 4 TCP

Quiz Questions:

    1. During the TCP three-way handshake, what flags are set in the
       second packet (server's response to the client's SYN)?
       (a) SYN only
       (b) ACK only
       (c) SYN + ACK
       (d) FIN + ACK

    2. Why do modern TCP implementations use randomized Initial Sequence
       Numbers (ISNs) instead of predictable ones?
       (a) To improve throughput by reducing collisions
       (b) To prevent TCP sequence prediction attacks and session hijacking
       (c) To allow more simultaneous connections
       (d) To reduce the size of the TCP header

    3. What happens when two hosts simultaneously send SYN packets to
       each other (simultaneous open)?
       (a) Both connections are dropped and must be retried
       (b) Only one connection is established (the one with the lower ISN)
       (c) A single connection is established after both sides exchange
           SYN-ACK packets (four packets total instead of three)
       (d) The connection enters a CLOSED state

    4. What is the primary purpose of SYN cookies?
       (a) To encrypt the handshake for security
       (b) To allow the server to avoid allocating state for half-open
           connections, defending against SYN flood attacks
       (c) To speed up the handshake by reducing it to two packets
       (d) To authenticate the client's identity

    5. In a SYN flood attack, what resource on the server is being
       exhausted?
       (a) CPU cycles for computing checksums
       (b) Bandwidth on the network interface
       (c) Entries in the SYN backlog queue (half-open connection table)
       (d) Disk space for logging connections

    Answers: 1-c, 2-b, 3-c, 4-b, 5-c
"""

import hashlib
import struct
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# QUIZ QUESTIONS (structured data)
# =============================================================================

QUIZ_QUESTIONS = [
    {
        "question": (
            "During the TCP three-way handshake, what flags are set in the "
            "second packet (server's response to the client's SYN)?"
        ),
        "options": {
            "a": "SYN only",
            "b": "ACK only",
            "c": "SYN + ACK",
            "d": "FIN + ACK",
        },
        "answer": "c",
        "explanation": (
            "The server responds with both SYN and ACK flags set. The SYN "
            "indicates the server's own sequence number, while the ACK "
            "acknowledges the client's SYN by setting ack = client_ISN + 1."
        ),
    },
    {
        "question": (
            "Why do modern TCP implementations use randomized Initial "
            "Sequence Numbers (ISNs) instead of predictable ones?"
        ),
        "options": {
            "a": "To improve throughput by reducing collisions",
            "b": "To prevent TCP sequence prediction attacks and session hijacking",
            "c": "To allow more simultaneous connections",
            "d": "To reduce the size of the TCP header",
        },
        "answer": "b",
        "explanation": (
            "Predictable ISNs allow an attacker to forge TCP segments that "
            "appear to belong to a legitimate connection (RFC 6528). "
            "Randomized ISNs make blind injection attacks infeasible."
        ),
    },
    {
        "question": (
            "What happens when two hosts simultaneously send SYN packets to "
            "each other (simultaneous open)?"
        ),
        "options": {
            "a": "Both connections are dropped and must be retried",
            "b": "Only one connection is established (the one with the lower ISN)",
            "c": (
                "A single connection is established after both sides exchange "
                "SYN-ACK packets (four packets total instead of three)"
            ),
            "d": "The connection enters a CLOSED state",
        },
        "answer": "c",
        "explanation": (
            "TCP supports simultaneous open (RFC 793). Each side transitions "
            "from SYN-SENT to SYN-RECEIVED upon receiving the other's SYN, "
            "then both send SYN-ACK. The result is one connection using four "
            "segments instead of the usual three."
        ),
    },
    {
        "question": "What is the primary purpose of SYN cookies?",
        "options": {
            "a": "To encrypt the handshake for security",
            "b": (
                "To allow the server to avoid allocating state for half-open "
                "connections, defending against SYN flood attacks"
            ),
            "c": "To speed up the handshake by reducing it to two packets",
            "d": "To authenticate the client's identity",
        },
        "answer": "b",
        "explanation": (
            "SYN cookies encode connection parameters (MSS, timestamp) into "
            "the server's ISN. The server can then discard half-open state "
            "and reconstruct it from the ACK that arrives in the third "
            "handshake packet, preventing SYN backlog exhaustion."
        ),
    },
    {
        "question": (
            "In a SYN flood attack, what resource on the server is being "
            "exhausted?"
        ),
        "options": {
            "a": "CPU cycles for computing checksums",
            "b": "Bandwidth on the network interface",
            "c": "Entries in the SYN backlog queue (half-open connection table)",
            "d": "Disk space for logging connections",
        },
        "answer": "c",
        "explanation": (
            "Each received SYN causes the server to allocate a Transmission "
            "Control Block (TCB) in its backlog. Attackers send SYNs with "
            "spoofed source addresses so the SYN-ACKs go nowhere, and the "
            "half-open entries consume the finite backlog until legitimate "
            "connections are refused."
        ),
    },
]


# =============================================================================
# Exercise 1: Simulate Handshake Sequence Numbers
# =============================================================================

def exercise_1_handshake_sequence_numbers(client_isn: int,
                                          server_isn: int) -> list:
    """
    Given the client's Initial Sequence Number and the server's ISN, return
    the three packets of the TCP three-way handshake as a list of dicts.

    Each dict should have keys:
        "packet":  int   -- packet number (1, 2, or 3)
        "sender":  str   -- "client" or "server"
        "flags":   str   -- "SYN", "SYN-ACK", or "ACK"
        "seq":     int   -- sequence number
        "ack":     int   -- acknowledgement number (0 if not applicable)

    Packet details:
        1. Client -> Server: SYN, seq=client_isn, ack=0
        2. Server -> Client: SYN-ACK, seq=server_isn, ack=client_isn+1
        3. Client -> Server: ACK, seq=client_isn+1, ack=server_isn+1
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Validate Handshake Packet Ordering
# =============================================================================

def exercise_2_validate_handshake(packets: list) -> dict:
    """
    Given a list of three tuples representing handshake packets, determine
    if they form a valid TCP three-way handshake.

    Each tuple is: (flags: str, seq: int, ack: int)
        flags is one of: "SYN", "SYN-ACK", "ACK"

    A valid handshake satisfies:
        1. First packet has flags "SYN", ack == 0
        2. Second packet has flags "SYN-ACK", ack == first_seq + 1
        3. Third packet has flags "ACK", seq == first_seq + 1,
           ack == second_seq + 1

    Return a dict with:
        "valid":   bool  -- True if the handshake is valid
        "reason":  str   -- "valid" if valid, otherwise a description of the
                            first error encountered (e.g., "wrong flag order",
                            "invalid ack in SYN-ACK", "invalid seq in ACK",
                            "invalid ack in ACK", "expected 3 packets")
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: Calculate Connection Setup Time
# =============================================================================

def exercise_3_connection_setup_time(rtt_ms: float,
                                     server_processing_ms: float = 0.0,
                                     client_processing_ms: float = 0.0) -> dict:
    """
    Calculate the total time from sending SYN to connection ESTABLISHED.

    Assume symmetric network delay: one-way delay = rtt_ms / 2.

    Timeline:
        t=0:                         Client sends SYN
        t=one_way:                   Server receives SYN
        t=one_way + server_proc:     Server sends SYN-ACK
        t=2*one_way + server_proc:   Client receives SYN-ACK
        t=2*one_way + server_proc + client_proc:  Client sends ACK
                                     (connection ESTABLISHED on client side)
        t=3*one_way + server_proc + client_proc:  Server receives ACK
                                     (connection ESTABLISHED on server side)

    Return a dict with (all values in milliseconds, rounded to 3 decimals):
        "one_way_delay":       float
        "client_established":  float  -- time until client considers
                                         connection established
        "server_established":  float  -- time until server considers
                                         connection established
        "total_setup_time":    float  -- same as server_established
                                         (both sides ready)

    HFT relevance: In co-located environments, RTT can be < 1 microsecond.
    Even the three-way handshake overhead matters for connection recovery
    latency.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: SYN Cookie Generation and Verification
# =============================================================================

def exercise_4_syn_cookie_generate(client_ip: str, client_port: int,
                                   server_port: int, timestamp: int,
                                   mss_index: int,
                                   secret: str = "server_secret") -> int:
    """
    Generate a SYN cookie value that encodes connection parameters without
    storing server-side state.

    The cookie is a 32-bit value constructed as follows:
        1. Compute an HMAC-like hash:
           hash_input = f"{client_ip}:{client_port}:{server_port}:{timestamp}:{secret}"
           hash_value = first 4 bytes of SHA-256(hash_input) as unsigned int
        2. Encode the MSS index (0-7, 3 bits) into the lowest 3 bits:
           cookie = (hash_value & 0xFFFFFFF8) | (mss_index & 0x07)
        3. Mask to 32 bits: cookie & 0xFFFFFFFF

    Args:
        client_ip:    client IP as string (e.g. "192.168.1.100")
        client_port:  client port number
        server_port:  server port number
        timestamp:    coarse timestamp (e.g., seconds // 64)
        mss_index:    MSS table index (0-7)
        secret:       server-side secret key

    Returns:
        int -- the 32-bit SYN cookie value
    """
    # TODO: Implement this function
    pass


def exercise_4_syn_cookie_verify(cookie: int, client_ip: str,
                                 client_port: int, server_port: int,
                                 timestamp: int,
                                 secret: str = "server_secret") -> dict:
    """
    Verify a SYN cookie and extract the encoded MSS index.

    Steps:
        1. Extract the MSS index from the lowest 3 bits of the cookie.
        2. Recompute the expected cookie using exercise_4_syn_cookie_generate
           with the extracted mss_index.
        3. The cookie is valid if the recomputed value equals the provided
           cookie.
        4. Also try timestamp - 1 (cookies may span a time boundary).

    Returns a dict with:
        "valid":      bool  -- True if the cookie is verified
        "mss_index":  int   -- the extracted MSS index (even if invalid)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Detect SYN Flood
# =============================================================================

def exercise_5_detect_syn_flood(events: list, rate_threshold: int = 100,
                                half_open_limit: int = 50,
                                window_seconds: float = 1.0) -> dict:
    """
    Analyze a stream of connection events and detect SYN flood conditions.

    Each event is a dict with:
        "type":      str   -- "SYN", "SYN-ACK", "ACK", or "RST"
        "timestamp": float -- event time in seconds
        "src_ip":    str   -- source IP address
        "src_port":  int   -- source port
        "dst_port":  int   -- destination port

    Detection criteria (any triggers an alert):
        1. SYN rate: more than rate_threshold SYN packets within any
           sliding window of window_seconds
        2. Half-open connections: at any point, more than half_open_limit
           connections that received a SYN but have not yet completed the
           handshake (no matching ACK) and have not been reset (RST)

    A connection is identified by (src_ip, src_port, dst_port).

    Return a dict with:
        "syn_flood_detected":    bool  -- True if either condition triggered
        "max_syn_rate":          int   -- highest SYN count in any window
        "max_half_open":         int   -- peak number of half-open connections
        "total_syns":            int   -- total SYN packets seen
        "total_completed":       int   -- total handshakes completed (ACK seen)
        "total_reset":           int   -- total connections reset
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_handshake_sequence_numbers(client_isn: int,
                                          server_isn: int) -> list:
    """Solution for Exercise 1."""
    return [
        {
            "packet": 1,
            "sender": "client",
            "flags": "SYN",
            "seq": client_isn,
            "ack": 0,
        },
        {
            "packet": 2,
            "sender": "server",
            "flags": "SYN-ACK",
            "seq": server_isn,
            "ack": client_isn + 1,
        },
        {
            "packet": 3,
            "sender": "client",
            "flags": "ACK",
            "seq": client_isn + 1,
            "ack": server_isn + 1,
        },
    ]


def solution_2_validate_handshake(packets: list) -> dict:
    """Solution for Exercise 2."""
    if len(packets) != 3:
        return {"valid": False, "reason": "expected 3 packets"}

    flags1, seq1, ack1 = packets[0]
    flags2, seq2, ack2 = packets[1]
    flags3, seq3, ack3 = packets[2]

    if flags1 != "SYN":
        return {"valid": False, "reason": "wrong flag order"}
    if ack1 != 0:
        return {"valid": False, "reason": "wrong flag order"}
    if flags2 != "SYN-ACK":
        return {"valid": False, "reason": "wrong flag order"}
    if ack2 != seq1 + 1:
        return {"valid": False, "reason": "invalid ack in SYN-ACK"}
    if flags3 != "ACK":
        return {"valid": False, "reason": "wrong flag order"}
    if seq3 != seq1 + 1:
        return {"valid": False, "reason": "invalid seq in ACK"}
    if ack3 != seq2 + 1:
        return {"valid": False, "reason": "invalid ack in ACK"}

    return {"valid": True, "reason": "valid"}


def solution_3_connection_setup_time(rtt_ms: float,
                                     server_processing_ms: float = 0.0,
                                     client_processing_ms: float = 0.0) -> dict:
    """Solution for Exercise 3."""
    one_way = rtt_ms / 2.0
    client_established = round(2 * one_way + server_processing_ms
                               + client_processing_ms, 3)
    server_established = round(3 * one_way + server_processing_ms
                               + client_processing_ms, 3)

    return {
        "one_way_delay": round(one_way, 3),
        "client_established": client_established,
        "server_established": server_established,
        "total_setup_time": server_established,
    }


def solution_4_syn_cookie_generate(client_ip: str, client_port: int,
                                   server_port: int, timestamp: int,
                                   mss_index: int,
                                   secret: str = "server_secret") -> int:
    """Solution for Exercise 4 (generate)."""
    hash_input = f"{client_ip}:{client_port}:{server_port}:{timestamp}:{secret}"
    digest = hashlib.sha256(hash_input.encode()).digest()
    hash_value = struct.unpack(">I", digest[:4])[0]
    cookie = (hash_value & 0xFFFFFFF8) | (mss_index & 0x07)
    return cookie & 0xFFFFFFFF


def solution_4_syn_cookie_verify(cookie: int, client_ip: str,
                                 client_port: int, server_port: int,
                                 timestamp: int,
                                 secret: str = "server_secret") -> dict:
    """Solution for Exercise 4 (verify)."""
    mss_index = cookie & 0x07

    expected = solution_4_syn_cookie_generate(
        client_ip, client_port, server_port, timestamp, mss_index, secret
    )
    if expected == cookie:
        return {"valid": True, "mss_index": mss_index}

    expected_prev = solution_4_syn_cookie_generate(
        client_ip, client_port, server_port, timestamp - 1, mss_index, secret
    )
    if expected_prev == cookie:
        return {"valid": True, "mss_index": mss_index}

    return {"valid": False, "mss_index": mss_index}


def solution_5_detect_syn_flood(events: list, rate_threshold: int = 100,
                                half_open_limit: int = 50,
                                window_seconds: float = 1.0) -> dict:
    """Solution for Exercise 5."""
    syn_times = []
    half_open = set()
    completed = set()
    reset_conns = set()

    max_syn_rate = 0
    max_half_open = 0
    total_syns = 0
    total_completed = 0
    total_reset = 0

    for event in events:
        etype = event["type"]
        ts = event["timestamp"]
        conn_id = (event["src_ip"], event["src_port"], event["dst_port"])

        if etype == "SYN":
            total_syns += 1
            syn_times.append(ts)
            half_open.add(conn_id)

            # Compute SYN rate in sliding window
            cutoff = ts - window_seconds
            syn_times = [t for t in syn_times if t > cutoff]
            if len(syn_times) > max_syn_rate:
                max_syn_rate = len(syn_times)

        elif etype == "ACK":
            if conn_id in half_open:
                half_open.discard(conn_id)
                completed.add(conn_id)
                total_completed += 1

        elif etype == "RST":
            if conn_id in half_open:
                half_open.discard(conn_id)
                reset_conns.add(conn_id)
                total_reset += 1

        if len(half_open) > max_half_open:
            max_half_open = len(half_open)

    flood_detected = (max_syn_rate > rate_threshold
                      or max_half_open > half_open_limit)

    return {
        "syn_flood_detected": flood_detected,
        "max_syn_rate": max_syn_rate,
        "max_half_open": max_half_open,
        "total_syns": total_syns,
        "total_completed": total_completed,
        "total_reset": total_reset,
    }


# =============================================================================
# SELF-TEST
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 24 Solutions: Three-Way Handshake")
    print("=" * 60)

    # --- Quiz ---
    print("\n--- Quiz Review ---")
    for i, q in enumerate(QUIZ_QUESTIONS, 1):
        print(f"  Q{i}: {q['question'][:70]}...")
        print(f"       Answer: ({q['answer']}) -- {q['explanation'][:60]}...")

    # --- Solution 1: Handshake Sequence Numbers ---
    print("\n--- Solution 1: Handshake Sequence Numbers ---")
    packets = solution_1_handshake_sequence_numbers(1000, 5000)
    for pkt in packets:
        print(f"  Packet {pkt['packet']}: {pkt['sender']:>6s} "
              f"[{pkt['flags']:<7s}] seq={pkt['seq']:<5d} ack={pkt['ack']}")
    assert packets[0] == {"packet": 1, "sender": "client", "flags": "SYN",
                           "seq": 1000, "ack": 0}
    assert packets[1] == {"packet": 2, "sender": "server", "flags": "SYN-ACK",
                           "seq": 5000, "ack": 1001}
    assert packets[2] == {"packet": 3, "sender": "client", "flags": "ACK",
                           "seq": 1001, "ack": 5001}
    print("  Assertions passed.")

    # --- Solution 2: Validate Handshake ---
    print("\n--- Solution 2: Validate Handshake ---")
    valid_hs = [("SYN", 1000, 0), ("SYN-ACK", 5000, 1001), ("ACK", 1001, 5001)]
    result = solution_2_validate_handshake(valid_hs)
    print(f"  Valid handshake: {result}")
    assert result == {"valid": True, "reason": "valid"}

    bad_ack = [("SYN", 1000, 0), ("SYN-ACK", 5000, 999), ("ACK", 1001, 5001)]
    result = solution_2_validate_handshake(bad_ack)
    print(f"  Bad SYN-ACK ack: {result}")
    assert result["valid"] is False
    assert result["reason"] == "invalid ack in SYN-ACK"

    bad_order = [("ACK", 1000, 0), ("SYN", 5000, 1001), ("SYN-ACK", 1001, 5001)]
    result = solution_2_validate_handshake(bad_order)
    print(f"  Wrong order:     {result}")
    assert result["valid"] is False

    too_few = [("SYN", 1000, 0)]
    result = solution_2_validate_handshake(too_few)
    print(f"  Too few packets: {result}")
    assert result == {"valid": False, "reason": "expected 3 packets"}

    bad_seq_ack = [("SYN", 1000, 0), ("SYN-ACK", 5000, 1001),
                   ("ACK", 1001, 9999)]
    result = solution_2_validate_handshake(bad_seq_ack)
    print(f"  Bad ACK ack:     {result}")
    assert result["reason"] == "invalid ack in ACK"

    bad_seq = [("SYN", 1000, 0), ("SYN-ACK", 5000, 1001),
               ("ACK", 9999, 5001)]
    result = solution_2_validate_handshake(bad_seq)
    print(f"  Bad ACK seq:     {result}")
    assert result["reason"] == "invalid seq in ACK"
    print("  Assertions passed.")

    # --- Solution 3: Connection Setup Time ---
    print("\n--- Solution 3: Connection Setup Time ---")
    timing = solution_3_connection_setup_time(10.0, 0.5, 0.1)
    print(f"  RTT=10ms, server_proc=0.5ms, client_proc=0.1ms")
    print(f"    One-way delay:       {timing['one_way_delay']} ms")
    print(f"    Client established:  {timing['client_established']} ms")
    print(f"    Server established:  {timing['server_established']} ms")
    assert timing["one_way_delay"] == 5.0
    assert timing["client_established"] == 10.6
    assert timing["server_established"] == 15.6
    assert timing["total_setup_time"] == timing["server_established"]

    # HFT: sub-microsecond RTT
    hft_timing = solution_3_connection_setup_time(0.001)
    print(f"  HFT co-located (RTT=1us):")
    print(f"    Total setup: {hft_timing['total_setup_time']} ms "
          f"({hft_timing['total_setup_time'] * 1000:.1f} us)")
    print("  Assertions passed.")

    # --- Solution 4: SYN Cookies ---
    print("\n--- Solution 4: SYN Cookie Generation/Verification ---")
    cookie = solution_4_syn_cookie_generate(
        "192.168.1.100", 54321, 80, 1000, 3
    )
    print(f"  Generated cookie: 0x{cookie:08X}")
    assert cookie & 0x07 == 3, "MSS index not encoded correctly"

    verify_result = solution_4_syn_cookie_verify(
        cookie, "192.168.1.100", 54321, 80, 1000
    )
    print(f"  Verify (same ts):   {verify_result}")
    assert verify_result["valid"] is True
    assert verify_result["mss_index"] == 3

    verify_prev = solution_4_syn_cookie_verify(
        cookie, "192.168.1.100", 54321, 80, 1001
    )
    print(f"  Verify (ts+1):      {verify_prev}")
    assert verify_prev["valid"] is True

    verify_bad = solution_4_syn_cookie_verify(
        cookie, "10.0.0.1", 54321, 80, 1000
    )
    print(f"  Verify (wrong IP):  {verify_bad}")
    assert verify_bad["valid"] is False

    verify_stale = solution_4_syn_cookie_verify(
        cookie, "192.168.1.100", 54321, 80, 1005
    )
    print(f"  Verify (stale ts):  {verify_stale}")
    assert verify_stale["valid"] is False
    print("  Assertions passed.")

    # --- Solution 5: Detect SYN Flood ---
    print("\n--- Solution 5: Detect SYN Flood ---")

    # Normal traffic
    normal_events = []
    for i in range(20):
        t = i * 0.1
        ip = f"10.0.0.{i + 1}"
        normal_events.append({"type": "SYN", "timestamp": t,
                               "src_ip": ip, "src_port": 40000 + i,
                               "dst_port": 80})
        normal_events.append({"type": "ACK", "timestamp": t + 0.05,
                               "src_ip": ip, "src_port": 40000 + i,
                               "dst_port": 80})
    result_normal = solution_5_detect_syn_flood(normal_events)
    print(f"  Normal traffic: {result_normal}")
    assert result_normal["syn_flood_detected"] is False
    assert result_normal["total_syns"] == 20
    assert result_normal["total_completed"] == 20

    # SYN flood: 200 SYNs in 1 second, no ACKs
    flood_events = []
    for i in range(200):
        flood_events.append({
            "type": "SYN",
            "timestamp": i * 0.005,
            "src_ip": f"192.168.{i // 256}.{i % 256}",
            "src_port": 10000 + i,
            "dst_port": 80,
        })
    result_flood = solution_5_detect_syn_flood(flood_events,
                                                rate_threshold=100,
                                                half_open_limit=50)
    print(f"  SYN flood:     detected={result_flood['syn_flood_detected']}, "
          f"max_rate={result_flood['max_syn_rate']}, "
          f"max_half_open={result_flood['max_half_open']}")
    assert result_flood["syn_flood_detected"] is True
    assert result_flood["max_half_open"] == 200
    assert result_flood["total_completed"] == 0

    # Mixed traffic with some resets
    mixed_events = [
        {"type": "SYN", "timestamp": 0.0, "src_ip": "10.0.0.1",
         "src_port": 5000, "dst_port": 80},
        {"type": "RST", "timestamp": 0.1, "src_ip": "10.0.0.1",
         "src_port": 5000, "dst_port": 80},
        {"type": "SYN", "timestamp": 0.2, "src_ip": "10.0.0.2",
         "src_port": 5001, "dst_port": 80},
        {"type": "ACK", "timestamp": 0.3, "src_ip": "10.0.0.2",
         "src_port": 5001, "dst_port": 80},
    ]
    result_mixed = solution_5_detect_syn_flood(mixed_events)
    print(f"  Mixed traffic: {result_mixed}")
    assert result_mixed["total_syns"] == 2
    assert result_mixed["total_completed"] == 1
    assert result_mixed["total_reset"] == 1
    assert result_mixed["max_half_open"] == 1
    print("  Assertions passed.")

    print("\n" + "=" * 60)
    print("All Day 24 solutions verified successfully.")
    print("=" * 60)
