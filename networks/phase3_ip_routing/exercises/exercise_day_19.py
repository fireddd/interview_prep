"""
Exercise Day 19: IP Fragmentation
==================================

Computer Networks for HFT -- Phase 3 IP Routing

Quiz Questions:

    1. What does the MF (More Fragments) flag in the IP header indicate?
       (a) The packet has been modified in transit
       (b) More fragments follow this one; the last fragment has MF=0
       (c) The packet must be fragmented by the next router
       (d) The packet is a multicast frame

    2. What happens when a router receives a packet with DF set and the
       packet exceeds the link MTU?
       (a) The router silently drops the packet
       (b) The router fragments the packet anyway
       (c) The router drops it and sends ICMP Type 3 Code 4 back
       (d) The router buffers until a larger MTU path is found

    3. Why does the fragment offset field use 8-byte units?
       (a) To reduce computation overhead in routers
       (b) The 13-bit field can then address up to 65,528 bytes
       (c) Because Ethernet requires 8-byte alignment
       (d) To ensure compatibility with IPv6

    4. Which mechanism discovers the smallest MTU along a path?
       (a) ARP probing
       (b) ICMP Echo Request / Reply
       (c) Path MTU Discovery (PMTUD) using DF flag and ICMP responses
       (d) TCP window scaling

    5. Why are jumbo frames (MTU 9000) preferred on HFT data-center links?
       (a) They increase packets per second a NIC can send
       (b) They reduce per-packet overhead, avoiding fragmentation and
           lowering latency and CPU interrupt load
       (c) They are required by the FIX protocol
       (d) They eliminate the need for TCP segmentation

    Answers: 1-b, 2-c, 3-b, 4-c, 5-b
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


QUIZ = [
    {
        "question": "What does the MF flag in the IP header indicate?",
        "options": {
            "a": "The packet has been modified in transit",
            "b": "More fragments follow; the last fragment has MF=0",
            "c": "The packet must be fragmented by the next router",
            "d": "The packet is a multicast frame",
        },
        "answer": "b",
        "explanation": (
            "MF=1 on every fragment except the last. MF=0 on the final "
            "fragment signals that reassembly can complete."
        ),
    },
    {
        "question": "What happens when DF is set and the packet exceeds MTU?",
        "options": {
            "a": "Router silently drops the packet",
            "b": "Router fragments anyway",
            "c": "Router drops it and sends ICMP Type 3 Code 4",
            "d": "Router buffers until larger MTU path found",
        },
        "answer": "c",
        "explanation": (
            "The router discards the packet and returns ICMP Destination "
            "Unreachable / Fragmentation Needed. This is the basis of PMTUD."
        ),
    },
    {
        "question": "Why does the fragment offset field use 8-byte units?",
        "options": {
            "a": "To reduce computation overhead in routers",
            "b": "The 13-bit field can then address up to 65,528 bytes",
            "c": "Because Ethernet requires 8-byte alignment",
            "d": "To ensure compatibility with IPv6",
        },
        "answer": "b",
        "explanation": (
            "13 bits hold 0-8191. Multiplied by 8 this covers 65,528 bytes, "
            "sufficient for the 65,535-byte max IP datagram."
        ),
    },
    {
        "question": "Which mechanism discovers the smallest MTU along a path?",
        "options": {
            "a": "ARP probing",
            "b": "ICMP Echo Request / Reply",
            "c": "Path MTU Discovery using DF flag and ICMP responses",
            "d": "TCP window scaling",
        },
        "answer": "c",
        "explanation": (
            "PMTUD sends packets with DF=1. Routers that cannot forward them "
            "return ICMP Fragmentation Needed with the next-hop MTU."
        ),
    },
    {
        "question": "Why are jumbo frames preferred on HFT data-center links?",
        "options": {
            "a": "They increase packets per second a NIC can send",
            "b": "They reduce per-packet overhead, lowering latency and interrupts",
            "c": "They are required by the FIX protocol",
            "d": "They eliminate the need for TCP segmentation",
        },
        "answer": "b",
        "explanation": (
            "Fewer packets means fewer interrupts and less header overhead, "
            "yielding more deterministic latency and less jitter."
        ),
    },
]


# =============================================================================
# Exercise 1: Fragment a Packet Given MTU
# =============================================================================

def exercise_1_fragment_packet(payload_size: int, mtu: int) -> list:
    """
    Fragment an IP payload given the link MTU.

    - IP header is 20 bytes; max data per fragment = mtu - 20.
    - Each non-last fragment's data must be a multiple of 8 bytes.
    - Return list of dicts: {"offset": int, "length": int, "mf": int}.
    """
    pass


# =============================================================================
# Exercise 2: Reassemble Fragments
# =============================================================================

def exercise_2_reassemble(fragments: list) -> bytes:
    """
    Reassemble original payload from unordered fragments.

    Each fragment: {"offset": int, "data": bytes, "mf": int}.
    Sort by offset, concatenate data. Raise ValueError if no mf=0 fragment.
    """
    pass


# =============================================================================
# Exercise 3: Calculate Fragment Offsets (in 8-byte units)
# =============================================================================

def exercise_3_calculate_offsets(payload_size: int, mtu: int) -> list:
    """
    Compute fragment offset field values (in 8-byte units) for each fragment.

    Return list of dicts:
        {"fragment_number": int, "byte_offset": int,
         "offset_field_value": int, "length": int, "mf": int}
    """
    pass


# =============================================================================
# Exercise 4: Detect Missing Fragments
# =============================================================================

def exercise_4_detect_missing(fragments: list) -> dict:
    """
    Determine if reassembly is possible from a list of fragments.

    Each fragment: {"offset": int, "length": int, "mf": int}.
    Check for gaps between consecutive fragments (sorted by offset).

    Return: {"complete": bool, "total_payload": int (-1 if incomplete),
             "missing_ranges": [(start, end), ...], "has_final": bool}
    """
    pass


# =============================================================================
# Exercise 5: Path MTU Discovery Simulation
# =============================================================================

def exercise_5_pmtud(packet_size: int, link_mtus: list) -> dict:
    """
    Simulate PMTUD. Send a packet with DF=1 across links.

    If packet_size > link_mtu at any link, an ICMP response is returned
    with that MTU. The sender reduces packet size and retries from link 0.

    Return: {"path_mtu": int, "attempts": int,
             "icmp_responses": [{"attempt": int, "link_index": int,
                                  "link_mtu": int}, ...],
             "final_packet_size": int}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_fragment_packet(payload_size: int, mtu: int) -> list:
    """Solution for Exercise 1."""
    max_data = mtu - 20
    max_data_aligned = (max_data // 8) * 8
    fragments = []
    offset = 0
    while offset < payload_size:
        remaining = payload_size - offset
        if remaining <= max_data:
            fragments.append({"offset": offset, "length": remaining, "mf": 0})
            break
        fragments.append({"offset": offset, "length": max_data_aligned, "mf": 1})
        offset += max_data_aligned
    return fragments


def solution_2_reassemble(fragments: list) -> bytes:
    """Solution for Exercise 2."""
    if not any(f["mf"] == 0 for f in fragments):
        raise ValueError("No final fragment (mf=0) found")
    return b"".join(f["data"] for f in sorted(fragments, key=lambda f: f["offset"]))


def solution_3_calculate_offsets(payload_size: int, mtu: int) -> list:
    """Solution for Exercise 3."""
    max_data = mtu - 20
    max_data_aligned = (max_data // 8) * 8
    result = []
    offset = 0
    frag_num = 0
    while offset < payload_size:
        remaining = payload_size - offset
        length = remaining if remaining <= max_data else max_data_aligned
        mf = 0 if remaining <= max_data else 1
        result.append({
            "fragment_number": frag_num,
            "byte_offset": offset,
            "offset_field_value": offset // 8,
            "length": length,
            "mf": mf,
        })
        offset += length
        frag_num += 1
    return result


def solution_4_detect_missing(fragments: list) -> dict:
    """Solution for Exercise 4."""
    if not fragments:
        return {"complete": False, "total_payload": -1,
                "missing_ranges": [], "has_final": False}
    sorted_frags = sorted(fragments, key=lambda f: f["offset"])
    has_final = any(f["mf"] == 0 for f in sorted_frags)
    missing_ranges = []
    expected = 0
    for frag in sorted_frags:
        if frag["offset"] > expected:
            missing_ranges.append((expected, frag["offset"]))
        frag_end = frag["offset"] + frag["length"]
        if frag_end > expected:
            expected = frag_end
    complete = len(missing_ranges) == 0 and has_final
    return {
        "complete": complete,
        "total_payload": expected if complete else -1,
        "missing_ranges": missing_ranges,
        "has_final": has_final,
    }


def solution_5_pmtud(packet_size: int, link_mtus: list) -> dict:
    """Solution for Exercise 5."""
    current_size = packet_size
    attempts = 0
    icmp_responses = []
    while True:
        attempts += 1
        passed = True
        for i, mtu in enumerate(link_mtus):
            if current_size > mtu:
                icmp_responses.append(
                    {"attempt": attempts, "link_index": i, "link_mtu": mtu})
                current_size = mtu
                passed = False
                break
        if passed:
            break
    return {"path_mtu": current_size, "attempts": attempts,
            "icmp_responses": icmp_responses, "final_packet_size": current_size}


# =============================================================================
# Main -- Run and verify all solutions
# =============================================================================

if __name__ == "__main__":
    import random

    print("=" * 60)
    print("Day 19 Solutions: IP Fragmentation")
    print("=" * 60)

    # Quiz
    print("\n--- Quiz Answers ---")
    for i, q in enumerate(QUIZ, 1):
        print(f"  Q{i}: ({q['answer']}) {q['options'][q['answer']]}")

    # Solution 1
    print("\n--- Solution 1: Fragment a Packet Given MTU ---")
    frags = solution_1_fragment_packet(4000, 1500)
    for i, f in enumerate(frags):
        print(f"    Frag {i}: offset={f['offset']:>5}, "
              f"len={f['length']:>5}, MF={f['mf']}")
    total = sum(f["length"] for f in frags)
    assert total == 4000 and frags[-1]["mf"] == 0
    print(f"  Verified: {len(frags)} fragments, total={total} bytes")

    # Solution 2
    print("\n--- Solution 2: Reassemble Fragments ---")
    original = b"A" * 1480 + b"B" * 1480 + b"C" * 1040
    sim_frags = [{"offset": f["offset"], "mf": f["mf"],
                  "data": original[f["offset"]:f["offset"] + f["length"]]}
                 for f in solution_1_fragment_packet(len(original), 1500)]
    random.seed(42)
    random.shuffle(sim_frags)
    assert solution_2_reassemble(sim_frags) == original
    print(f"  Reassembled {len(original)} bytes from {len(sim_frags)} "
          f"shuffled fragments -- OK")

    # Solution 3
    print("\n--- Solution 3: Fragment Offset Field Values ---")
    offsets = solution_3_calculate_offsets(4000, 1500)
    for e in offsets:
        print(f"    Frag {e['fragment_number']}: byte_off={e['byte_offset']:>5}, "
              f"field={e['offset_field_value']:>4}, len={e['length']:>5}, MF={e['mf']}")
        assert e["offset_field_value"] == e["byte_offset"] // 8
    print("  All offset field values verified")

    # Solution 4
    print("\n--- Solution 4: Detect Missing Fragments ---")
    r1 = solution_4_detect_missing([
        {"offset": 0, "length": 1480, "mf": 1},
        {"offset": 1480, "length": 1480, "mf": 1},
        {"offset": 2960, "length": 1040, "mf": 0},
    ])
    assert r1["complete"] and r1["total_payload"] == 4000
    print(f"  Complete set: complete={r1['complete']}, total={r1['total_payload']}")
    r2 = solution_4_detect_missing([
        {"offset": 0, "length": 1480, "mf": 1},
        {"offset": 2960, "length": 1040, "mf": 0},
    ])
    assert not r2["complete"] and r2["missing_ranges"] == [(1480, 2960)]
    print(f"  Incomplete: gaps={r2['missing_ranges']}")

    # Solution 5
    print("\n--- Solution 5: Path MTU Discovery ---")
    p = solution_5_pmtud(9000, [9000, 4000, 1500, 1500])
    print(f"  Path MTU={p['path_mtu']}, attempts={p['attempts']}")
    for r in p["icmp_responses"]:
        print(f"    Attempt {r['attempt']}: link[{r['link_index']}] MTU={r['link_mtu']}")
    assert p["path_mtu"] == 1500 and p["attempts"] == 3

    print("\nAll solutions executed and verified successfully.")
