"""
Exercise Day 12: Jumbo Frames -- MTU 9000, PMTUD, MSS Calculation
=================================================================

In HFT networks, jumbo frames (MTU 9000) reduce per-packet overhead and
increase throughput for bulk data transfers. Understanding MTU, MSS, Path
MTU Discovery (PMTUD), and IP fragmentation is essential for diagnosing
performance issues and designing low-latency interconnects.

Quiz Questions:

    1. What is the Maximum Segment Size (MSS) for a standard Ethernet frame
       with MTU 1500 and no IP/TCP options?
       (a) 1500  (b) 1460  (c) 1480  (d) 1448

    2. During Path MTU Discovery, what ICMP message type indicates that a
       packet is too large and was dropped?
       (a) ICMP Echo Reply
       (b) ICMP Destination Unreachable -- Fragmentation Needed
       (c) ICMP Time Exceeded
       (d) ICMP Redirect

    3. If the Don't Fragment (DF) bit is set and a packet exceeds the link
       MTU, what does a standards-compliant router do?
       (a) Fragment the packet anyway
       (b) Silently drop the packet
       (c) Drop the packet and send ICMP Type 3, Code 4
       (d) Forward the packet unchanged

    4. What is the minimum IP fragment offset granularity?
       (a) 1 byte  (b) 4 bytes  (c) 8 bytes  (d) 16 bytes

    5. Compared to standard 1500-byte MTU, jumbo frames (MTU 9000) reduce
       per-byte header overhead by approximately what factor for TCP traffic?
       (a) 2x  (b) 3x  (c) 6x  (d) 9x

    Answers: 1-b, 2-b, 3-c, 4-c, 5-c
"""

import struct
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Calculate MSS from MTU
# ============================================================================

def exercise_1_mss_from_mtu(mtu, ip_options_len=0, tcp_options_len=0):
    """
    Calculate the TCP Maximum Segment Size (MSS) given an MTU.

    MSS = MTU - IP_header - TCP_header - IP_options - TCP_options

    Standard IP header:  20 bytes
    Standard TCP header: 20 bytes

    Args:
        mtu: Maximum Transmission Unit in bytes.
        ip_options_len: Length of IP options in bytes (must be multiple of 4).
        tcp_options_len: Length of TCP options in bytes (must be multiple of 4).

    Returns:
        Integer MSS value. Return -1 if the resulting MSS would be <= 0.
    """
    # TODO: Implement MSS calculation
    pass


# ============================================================================
# Exercise 2: Simulate Path MTU Discovery
# ============================================================================

def exercise_2_pmtud(path_mtus, packet_size):
    """
    Simulate Path MTU Discovery (PMTUD) along a network path.

    Given a list of link MTUs along a path and an initial packet size,
    simulate the PMTUD process:
      1. Send a packet with the DF (Don't Fragment) bit set.
      2. At each hop, if packet_size > link_mtu, the router sends back an
         ICMP "Fragmentation Needed" message containing the next-hop MTU.
      3. The sender reduces its packet size to the reported MTU and retries
         from the beginning.
      4. Repeat until the packet traverses the entire path.

    Args:
        path_mtus: List of integers representing link MTUs along the path.
                   e.g., [9000, 1500, 9000] means three links.
        packet_size: Initial packet size in bytes.

    Returns:
        A dict with:
            "pmtu": The discovered Path MTU (int).
            "icmp_messages": List of dicts, each with:
                "hop": int (0-indexed hop where fragmentation was needed),
                "reported_mtu": int (the MTU reported in the ICMP message),
                "original_size": int (the packet size that was too large).
            "attempts": int (total number of path traversal attempts).
    """
    # TODO: Implement PMTUD simulation
    pass


# ============================================================================
# Exercise 3: Throughput Improvement of Jumbo Frames
# ============================================================================

def exercise_3_throughput_comparison(
    data_bytes,
    standard_mtu=1500,
    jumbo_mtu=9000,
    link_speed_gbps=10.0,
    ipg_bytes=12,
    preamble_bytes=8,
):
    """
    Compare throughput efficiency of standard vs jumbo frames.

    For each MTU, calculate:
      - Number of frames needed to send `data_bytes` of TCP payload.
      - Total bytes on the wire per frame:
            Ethernet_header(14) + IP_header(20) + TCP_header(20)
            + payload + FCS(4) + IPG(12) + Preamble(8)
      - Effective throughput = data_bytes / total_wire_time
      - Wire time = total_wire_bytes / link_speed

    Args:
        data_bytes: Total application data to transfer.
        standard_mtu: Standard MTU (default 1500).
        jumbo_mtu: Jumbo frame MTU (default 9000).
        link_speed_gbps: Link speed in Gbps (default 10.0).
        ipg_bytes: Inter-packet gap in bytes (default 12).
        preamble_bytes: Preamble + SFD in bytes (default 8).

    Returns:
        A dict with:
            "standard": {
                "num_frames": int,
                "total_wire_bytes": int,
                "throughput_gbps": float,
                "efficiency_pct": float  (payload / wire bytes * 100)
            },
            "jumbo": { ... same fields ... },
            "improvement_pct": float  (jumbo efficiency - standard efficiency)
    """
    # TODO: Implement throughput comparison
    pass


# ============================================================================
# Exercise 4: IP Fragmentation Logic
# ============================================================================

def exercise_4_fragment_packet(packet_size, mtu, dont_fragment=False):
    """
    Implement IP fragmentation for an oversized packet.

    Given an IP packet of `packet_size` bytes (including the 20-byte IP header)
    and a link MTU, produce the list of fragments.

    Rules:
      - If dont_fragment is True and packet_size > mtu, return an error dict.
      - Each fragment has a 20-byte IP header.
      - Fragment payload must be a multiple of 8 bytes (except the last).
      - The maximum payload per fragment = mtu - 20, rounded down to
        nearest multiple of 8.

    Args:
        packet_size: Total IP packet size in bytes (header + payload).
        mtu: Link MTU in bytes.
        dont_fragment: If True, do not fragment; return error instead.

    Returns:
        If dont_fragment and packet_size > mtu:
            {"error": "fragmentation_needed", "mtu": mtu}
        If packet_size <= mtu:
            [{"offset": 0, "size": packet_size, "mf": False, "payload": packet_size - 20}]
        Otherwise, a list of fragment dicts:
            [
                {"offset": 0, "size": int, "mf": True, "payload": int},
                {"offset": int, "size": int, "mf": True, "payload": int},
                ...
                {"offset": int, "size": int, "mf": False, "payload": int},
            ]
        where offset is in 8-byte units, size is total fragment size,
        mf is the More Fragments flag, and payload is data bytes in fragment.
    """
    # TODO: Implement IP fragmentation
    pass


# ============================================================================
# Exercise 5: Header Overhead Ratio
# ============================================================================

def exercise_5_overhead_analysis(mtu_values=None):
    """
    Calculate header overhead ratios for different MTU sizes.

    For each MTU, compute the overhead for a fully loaded TCP segment:
      - L2 overhead: Ethernet header (14) + FCS (4) + Preamble (8) + IPG (12) = 38 bytes
      - L3 overhead: IP header (20 bytes)
      - L4 overhead: TCP header (20 bytes)
      - Total overhead per frame = 78 bytes (38 + 20 + 20)
      - TCP payload = MTU - 40 (IP + TCP headers)
      - Overhead ratio = total_overhead / (total_overhead + tcp_payload)

    Args:
        mtu_values: List of MTU sizes to analyze.
                    Default: [576, 1500, 4000, 9000, 9216]

    Returns:
        List of dicts, one per MTU:
            {
                "mtu": int,
                "tcp_payload": int,
                "total_overhead": int,
                "overhead_ratio": float,      (0.0 to 1.0)
                "bytes_overhead_per_mb": int,  (overhead bytes per 1 MB of payload)
            }
    """
    # TODO: Implement overhead analysis
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_mss_from_mtu(mtu, ip_options_len=0, tcp_options_len=0):
    """Solution for Exercise 1."""
    ip_header = 20
    tcp_header = 20
    mss = mtu - ip_header - tcp_header - ip_options_len - tcp_options_len
    if mss <= 0:
        return -1
    return mss


def solution_2_pmtud(path_mtus, packet_size):
    """Solution for Exercise 2."""
    icmp_messages = []
    attempts = 0
    current_size = packet_size

    while True:
        attempts += 1
        blocked = False
        for hop, link_mtu in enumerate(path_mtus):
            if current_size > link_mtu:
                icmp_messages.append({
                    "hop": hop,
                    "reported_mtu": link_mtu,
                    "original_size": current_size,
                })
                current_size = link_mtu
                blocked = True
                break
        if not blocked:
            break

    return {
        "pmtu": current_size,
        "icmp_messages": icmp_messages,
        "attempts": attempts,
    }


def solution_3_throughput_comparison(
    data_bytes,
    standard_mtu=1500,
    jumbo_mtu=9000,
    link_speed_gbps=10.0,
    ipg_bytes=12,
    preamble_bytes=8,
):
    """Solution for Exercise 3."""
    def calc_stats(mtu):
        ip_header = 20
        tcp_header = 20
        eth_header = 14
        fcs = 4
        mss = mtu - ip_header - tcp_header
        num_frames = math.ceil(data_bytes / mss)
        frame_on_wire = eth_header + mtu + fcs + ipg_bytes + preamble_bytes
        total_wire_bytes = num_frames * frame_on_wire
        link_speed_bytes = link_speed_gbps * 1e9 / 8
        wire_time = total_wire_bytes / link_speed_bytes
        throughput_gbps = (data_bytes * 8) / (wire_time * 1e9)
        efficiency = (data_bytes / total_wire_bytes) * 100
        return {
            "num_frames": num_frames,
            "total_wire_bytes": total_wire_bytes,
            "throughput_gbps": round(throughput_gbps, 6),
            "efficiency_pct": round(efficiency, 4),
        }

    std = calc_stats(standard_mtu)
    jmb = calc_stats(jumbo_mtu)
    return {
        "standard": std,
        "jumbo": jmb,
        "improvement_pct": round(jmb["efficiency_pct"] - std["efficiency_pct"], 4),
    }


def solution_4_fragment_packet(packet_size, mtu, dont_fragment=False):
    """Solution for Exercise 4."""
    if packet_size <= mtu:
        return [{"offset": 0, "size": packet_size, "mf": False, "payload": packet_size - 20}]

    if dont_fragment:
        return {"error": "fragmentation_needed", "mtu": mtu}

    ip_header = 20
    original_payload = packet_size - ip_header
    max_payload_per_frag = ((mtu - ip_header) // 8) * 8

    fragments = []
    offset_bytes = 0

    while offset_bytes < original_payload:
        remaining = original_payload - offset_bytes
        if remaining <= (mtu - ip_header):
            frag_payload = remaining
            mf = False
        else:
            frag_payload = max_payload_per_frag
            mf = True

        fragments.append({
            "offset": offset_bytes // 8,
            "size": ip_header + frag_payload,
            "mf": mf,
            "payload": frag_payload,
        })
        offset_bytes += frag_payload

    return fragments


def solution_5_overhead_analysis(mtu_values=None):
    """Solution for Exercise 5."""
    if mtu_values is None:
        mtu_values = [576, 1500, 4000, 9000, 9216]

    l2_overhead = 14 + 4 + 8 + 12  # eth + fcs + preamble + ipg = 38
    ip_header = 20
    tcp_header = 20
    total_overhead = l2_overhead + ip_header + tcp_header  # 78

    results = []
    for mtu in mtu_values:
        tcp_payload = mtu - ip_header - tcp_header
        overhead_ratio = total_overhead / (total_overhead + tcp_payload)
        frames_per_mb = math.ceil(1_000_000 / tcp_payload)
        bytes_overhead_per_mb = frames_per_mb * total_overhead
        results.append({
            "mtu": mtu,
            "tcp_payload": tcp_payload,
            "total_overhead": total_overhead,
            "overhead_ratio": round(overhead_ratio, 6),
            "bytes_overhead_per_mb": bytes_overhead_per_mb,
        })
    return results


# ============================================================================
# Main -- run all solutions with sample inputs
# ============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 12 Solutions: Jumbo Frames")
    print("=" * 70)

    # Solution 1
    print("\n--- Solution 1: MSS from MTU ---")
    for mtu, ipo, tcpo in [(1500, 0, 0), (9000, 0, 0), (1500, 0, 12), (9000, 40, 12)]:
        mss = solution_1_mss_from_mtu(mtu, ipo, tcpo)
        print(f"  MTU={mtu}, IP_opts={ipo}, TCP_opts={tcpo} -> MSS={mss}")

    # Solution 2
    print("\n--- Solution 2: Path MTU Discovery ---")
    result = solution_2_pmtud([9000, 1500, 9000, 4000], 9000)
    print(f"  Path MTUs: [9000, 1500, 9000, 4000]")
    print(f"  Discovered PMTU: {result['pmtu']}")
    print(f"  Attempts: {result['attempts']}")
    for msg in result["icmp_messages"]:
        print(f"    ICMP at hop {msg['hop']}: size {msg['original_size']} > MTU {msg['reported_mtu']}")

    # Solution 3
    print("\n--- Solution 3: Throughput Comparison ---")
    result = solution_3_throughput_comparison(1_000_000_000)
    for kind in ("standard", "jumbo"):
        s = result[kind]
        print(f"  {kind.upper()}: frames={s['num_frames']}, "
              f"throughput={s['throughput_gbps']:.4f} Gbps, "
              f"efficiency={s['efficiency_pct']:.2f}%")
    print(f"  Improvement: {result['improvement_pct']:.2f} percentage points")

    # Solution 4
    print("\n--- Solution 4: IP Fragmentation ---")
    frags = solution_4_fragment_packet(4500, 1500)
    print(f"  Fragmenting 4500-byte packet with MTU 1500:")
    for f in frags:
        print(f"    offset={f['offset']*8}, size={f['size']}, MF={f['mf']}, payload={f['payload']}")

    err = solution_4_fragment_packet(4500, 1500, dont_fragment=True)
    print(f"  With DF=True: {err}")

    # Solution 5
    print("\n--- Solution 5: Header Overhead Analysis ---")
    for entry in solution_5_overhead_analysis():
        print(f"  MTU={entry['mtu']:>5}: payload={entry['tcp_payload']:>5}, "
              f"overhead_ratio={entry['overhead_ratio']:.4f}, "
              f"overhead_per_MB={entry['bytes_overhead_per_mb']:>7} bytes")
