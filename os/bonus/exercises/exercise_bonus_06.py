"""
Exercise -- Bonus 06: TCP Offloads (TSO, GRO, GSO, LRO, Checksum)
==================================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_06.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why is GRO the worst NIC offload for HFT latency?
    A) GRO increases CPU utilization by performing extra checksums
    B) GRO batches incoming packets in the driver for 10-50us before
       delivering them to the stack, adding variable jitter -- a single
       market data packet trapped in a batch arrives tens of us late
    C) GRO forces the NIC to operate in promiscuous mode
    D) GRO only works with jumbo frames, which are not used in HFT

Q2: What is the fundamental tradeoff of TSO?
    A) TSO reduces memory usage but increases the number of interrupts
    B) TSO eliminates the need for TCP checksums entirely
    C) TSO saves CPU work (one template header instead of N segments),
       but the NIC's segmentation engine introduces variable processing
       time that makes send latency non-deterministic -- fine for
       throughput servers, problematic for HFT first-packet latency
    D) TSO increases throughput by using larger MTU sizes

Q3: Why is Rx checksum offload acceptable even in HFT?
    A) Because checksum offload does not actually change any packet data
    B) The NIC computes the checksum in fixed time per packet as bytes
       flow through the MAC -- no batching, no jitter, negligible fixed
       latency, unlike GRO/TSO which alter packet boundaries and timing
    C) Because checksum offload is required by modern TCP standards
    D) Because checksum offload reduces the number of packets

Q4: What is the key difference between GSO and TSO?
    A) GSO works on UDP packets while TSO works on TCP packets
    B) GSO is the software fallback for TSO -- it defers segmentation
       until just before the NIC driver, keeping single-buffer efficiency
       through most of the stack but splitting in software. TSO pushes
       segmentation entirely into NIC firmware/ASIC
    C) GSO is faster than TSO because software is always faster
    D) GSO and TSO are identical, just different vendor names

Q5: Which ethtool command disables TSO and GRO while keeping Rx checksum?
    A) ethtool --offload eth0 tso off gro off rx on
    B) ethtool -K eth0 tso off gro off rx-checksumming on
    C) ethtool -k eth0 tso off gro off rx on
    D) ethtool --features eth0 disable-tso disable-gro enable-rx

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  GRO coalesces packets in the NAPI layer, holding 10-50us to batch
        before delivering a super-packet up the stack. This adds unpredictable
        jitter. Does not touch checksums (A), no promiscuous mode (C), works
        with any frame size (D).
Q2 = C  CPU hands NIC a large buffer + template header. NIC segments into
        MSS-sized packets with incremented seq/checksums. Saves CPU but NIC
        pipeline introduces variable latency. Great for throughput, bad for
        HFT determinism.
Q3 = B  Rx checksum is least controversial: fixed-time HW ones-complement
        sum as bytes flow through receive DMA. No batching, no coalescing.
        Result flagged in descriptor ring. HFT firms leave this enabled.
Q4 = B  GSO builds one large skb, defers segmentation to dev_hard_start_xmit
        or qdisc. If NIC has TSO, skb passes unsegmented. If not (virtio,
        tunnels), GSO splits in software. Keeps single-buffer efficiency
        through socket/TCP/IP layers.
Q5 = B  ethtool -K (capital K) sets features. -k (lowercase) only displays.
        Feature names: "tso", "gro", "rx-checksumming". A/D use non-existent
        syntax.
"""

import struct
import time
import random
import statistics
from typing import Dict, List, Optional
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


MSS = 1460       # Maximum Segment Size (bytes)
IP_HEADER = 20   # IPv4 header size (bytes)
TCP_HEADER = 20  # TCP header size (bytes, no options)


# =============================================================================
# EXERCISE 1: TSO Simulation
# =============================================================================
def exercise_1(buffer_size: int = 65536, mss: int = MSS) -> dict:
    """Compare CPU segmentation vs TSO for a large TCP send.

    CPU path: split buffer into ceil(buffer_size/mss) segments, build
    TCP+IP headers and compute checksums for EACH segment. Time the loop.

    TSO path: build ONE template TCP+IP header, compute partial checksum
    over pseudo-header only (NIC does the rest). Time only this CPU work.

    Use _ones_complement_sum() for checksums.

    Return {"segment_count": int, "cpu_seg_time_us": float,
            "tso_time_us": float, "speedup": float}

    TODO: Implement the TSO simulation.
    """
    pass


# =============================================================================
# EXERCISE 2: GRO Coalescing Delay Simulation
# =============================================================================
def exercise_2(num_packets: int = 100, inter_packet_gap_us: float = 5.0,
               gro_batch_size: int = 8, gro_timeout_us: float = 40.0) -> dict:
    """Model latency impact of GRO packet coalescing.

    Simulate N packets at regular intervals. Compare immediate delivery
    (no GRO, latency=0) vs batched delivery (GRO flushes when batch_size
    reached OR timeout expires since first packet in batch).

    For each mode compute: avg_latency_us, max_latency_us, p99_latency_us,
    jitter_us (stdev).

    Return {"no_gro": {stats}, "gro": {stats},
            "overhead_avg_us": float, "overhead_max_us": float}

    TODO: Implement the GRO delay model.
    """
    pass


# =============================================================================
# EXERCISE 3: Internet Checksum Implementation and Benchmarking
# =============================================================================
def exercise_3() -> dict:
    """Implement RFC 1071 internet checksum and benchmark it.

    Checksum: sum 16-bit big-endian words with ones-complement arithmetic,
    fold carries, take bitwise NOT. Pad odd-length data with zero byte.

    Benchmark across sizes [64, 200, 1460, 9000] bytes with random payload
    (seed=42), 10,000 iterations each.

    Return {size: {"checksum": int, "avg_ns": float, "calls": int}}

    TODO: Implement the checksum and benchmark.
    """
    pass


# =============================================================================
# EXERCISE 4: Offload Configuration Advisor
# =============================================================================
def exercise_4(offload_settings: Optional[Dict[str, bool]] = None) -> list:
    """Analyze NIC offload settings for HFT and recommend changes.

    Input: dict of {feature: enabled} for tso, gso, gro, lro,
    rx_checksum, tx_checksum. Default: all enabled.

    Rules (if enabled): tso=PROBLEM/critical, gso=PROBLEM/warning,
    gro=PROBLEM/critical, lro=PROBLEM/critical, rx_checksum=OK/info,
    tx_checksum=OK/info. If problematic feature is disabled, verdict=OK.

    Return list of {"feature", "enabled", "verdict", "severity",
    "reason", "fix_command"} sorted by severity (critical first).

    TODO: Implement the advisor.
    """
    pass


# =============================================================================
# Helper
# =============================================================================
def _ones_complement_sum(data: bytes) -> int:
    """Ones-complement sum over data as 16-bit big-endian words."""
    if len(data) % 2 == 1:
        data = data + b'\x00'
    total = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) | data[i + 1]
        total += word
        while total > 0xFFFF:
            total = (total & 0xFFFF) + (total >> 16)
    return total


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(buffer_size: int = 65536, mss: int = MSS) -> dict:
    import math
    segment_count = math.ceil(buffer_size / mss)
    src_ip, dst_ip = b'\xC0\xA8\x01\x01', b'\xC0\xA8\x01\x02'

    def build_ip(total_len, ident):
        return struct.pack('!BBHHHBBH4s4s', 0x45, 0, total_len,
                           ident, 0x4000, 64, 6, 0, src_ip, dst_ip)

    def build_tcp(seq, plen):
        return struct.pack('!HHIIBBHHH', 12345, 80, seq, 0,
                           5 << 4, 0x10, 65535, 0, 0)

    def ip_csum(hdr):
        return (~_ones_complement_sum(hdr)) & 0xFFFF

    def tcp_csum(tcp_hdr, payload):
        tcp_len = len(tcp_hdr) + len(payload)
        pseudo = struct.pack('!4s4sBBH', src_ip, dst_ip, 0, 6, tcp_len)
        return (~_ones_complement_sum(pseudo + tcp_hdr + payload)) & 0xFFFF

    payload_data = (bytes(range(256)) * (buffer_size // 256 + 1))[:buffer_size]

    # CPU segmentation path
    t0 = time.perf_counter_ns()
    seq = 0
    for i in range(segment_count):
        seg = payload_data[i * mss:min((i + 1) * mss, buffer_size)]
        ip_csum(build_ip(IP_HEADER + TCP_HEADER + len(seg), i & 0xFFFF))
        tcp_csum(build_tcp(seq, len(seg)), seg)
        seq += len(seg)
    cpu_ns = time.perf_counter_ns() - t0

    # TSO path: one template header + partial checksum
    t0 = time.perf_counter_ns()
    ip_csum(build_ip(IP_HEADER + TCP_HEADER + mss, 0))
    tcp_hdr = build_tcp(0, mss)
    pseudo = struct.pack('!4s4sBBH', src_ip, dst_ip, 0, 6, TCP_HEADER + mss)
    _ones_complement_sum(pseudo + tcp_hdr)
    tso_ns = time.perf_counter_ns() - t0

    cpu_us = cpu_ns / 1000.0
    tso_us = max(tso_ns / 1000.0, 0.001)
    return {"segment_count": segment_count, "cpu_seg_time_us": round(cpu_us, 2),
            "tso_time_us": round(tso_us, 2), "speedup": round(cpu_us / tso_us, 2)}


def solution_2(num_packets: int = 100, inter_packet_gap_us: float = 5.0,
               gro_batch_size: int = 8, gro_timeout_us: float = 40.0) -> dict:
    arrivals = [i * inter_packet_gap_us for i in range(num_packets)]
    no_gro_lat = [0.0] * num_packets
    gro_lat = []
    idx = 0
    while idx < num_packets:
        batch_start_time = arrivals[idx]
        end = idx
        while end < num_packets:
            if end - idx + 1 >= gro_batch_size:
                break
            if end + 1 < num_packets:
                if arrivals[end + 1] - batch_start_time >= gro_timeout_us:
                    break
            end += 1
        end = min(end, num_packets - 1)
        flush = arrivals[end]
        if end - idx + 1 < gro_batch_size:
            flush = min(flush, batch_start_time + gro_timeout_us)
        for j in range(idx, end + 1):
            gro_lat.append(max(flush - arrivals[j], 0.0))
        idx = end + 1

    def stats(lats):
        if not lats:
            return {k: 0 for k in ["avg_latency_us", "max_latency_us",
                                    "p99_latency_us", "jitter_us"]}
        s = sorted(lats)
        return {"avg_latency_us": round(statistics.mean(lats), 2),
                "max_latency_us": round(max(lats), 2),
                "p99_latency_us": round(s[min(int(0.99 * len(s)), len(s) - 1)], 2),
                "jitter_us": round(statistics.stdev(lats) if len(lats) > 1 else 0, 2)}

    ng, g = stats(no_gro_lat), stats(gro_lat)
    return {"no_gro": ng, "gro": g,
            "overhead_avg_us": round(g["avg_latency_us"] - ng["avg_latency_us"], 2),
            "overhead_max_us": round(g["max_latency_us"] - ng["max_latency_us"], 2)}


def solution_3() -> dict:
    def checksum(data: bytes) -> int:
        if len(data) % 2 == 1:
            data = data + b'\x00'
        total = 0
        for i in range(0, len(data), 2):
            total += (data[i] << 8) | data[i + 1]
            while total > 0xFFFF:
                total = (total & 0xFFFF) + (total >> 16)
        return (~total) & 0xFFFF

    rng = random.Random(42)
    results = {}
    for size in [64, 200, 1460, 9000]:
        payload = bytes(rng.getrandbits(8) for _ in range(size))
        csum = checksum(payload)
        t0 = time.perf_counter_ns()
        for _ in range(10_000):
            checksum(payload)
        avg_ns = (time.perf_counter_ns() - t0) / 10_000
        results[size] = {"checksum": csum, "avg_ns": round(avg_ns, 1), "calls": 10_000}
    return results


def solution_4(offload_settings: Optional[Dict[str, bool]] = None) -> list:
    if offload_settings is None:
        offload_settings = {"tso": True, "gso": True, "gro": True,
                            "lro": True, "rx_checksum": True, "tx_checksum": True}
    RULES = {
        "tso": (True, "critical", "tso",
                "Variable NIC segmentation latency; non-deterministic first-packet send time"),
        "gso": (True, "warning", "gso",
                "Software segmentation adds CPU jitter proportional to buffer size"),
        "gro": (True, "critical", "gro",
                "Batches packets 10-50us in driver before delivery; worst jitter source"),
        "lro": (True, "critical", "lro",
                "Firmware packet merging; worse than GRO, breaks TCP timestamps"),
        "rx_checksum": (False, "info", "rx-checksumming",
                        "Fixed-time HW checksum per packet; no batching or jitter"),
        "tx_checksum": (False, "info", "tx-checksumming",
                        "Fixed-time HW checksum at wire time; no batching delay"),
    }
    SEV = {"critical": 0, "warning": 1, "info": 2}
    recs = []
    for feat, enabled in offload_settings.items():
        if feat not in RULES:
            continue
        bad, sev, etname, reason = RULES[feat]
        if bad and enabled:
            recs.append({"feature": feat, "enabled": True, "verdict": "PROBLEM",
                         "severity": sev, "reason": reason,
                         "fix_command": f"ethtool -K eth0 {etname} off"})
        elif bad and not enabled:
            recs.append({"feature": feat, "enabled": False, "verdict": "OK",
                         "severity": "info", "reason": f"Correctly disabled -- {reason.lower()}",
                         "fix_command": "N/A"})
        else:
            recs.append({"feature": feat, "enabled": enabled, "verdict": "OK",
                         "severity": sev, "reason": reason, "fix_command": "N/A"})
    recs.sort(key=lambda r: SEV.get(r["severity"], 99))
    return recs


# =====================================================================
# MAIN
# =====================================================================
if __name__ == "__main__":
    print("\n" + "=" * 65)
    print("  EXERCISE -- BONUS 06: TCP OFFLOADS (TSO, GRO, GSO, LRO)")
    print("=" * 65)

    print("\n--- Exercise 1: TSO Simulation ---")
    r = solution_1()
    print(f"  Buffer: 64KB, MSS: {MSS}B -> {r['segment_count']} segments")
    print(f"  CPU segmentation: {r['cpu_seg_time_us']:.2f} us")
    print(f"  TSO template:     {r['tso_time_us']:.2f} us  ({r['speedup']:.1f}x speedup)")

    print("\n--- Exercise 2: GRO Coalescing Delay ---")
    r = solution_2()
    ng, g = r["no_gro"], r["gro"]
    print(f"  100 packets, 5us gap, batch=8, timeout=40us")
    print(f"  {'':22} {'No GRO':>10} {'GRO':>10}")
    print(f"  {'Avg latency (us)':<22} {ng['avg_latency_us']:>10.2f} {g['avg_latency_us']:>10.2f}")
    print(f"  {'Max latency (us)':<22} {ng['max_latency_us']:>10.2f} {g['max_latency_us']:>10.2f}")
    print(f"  {'Jitter (us)':<22} {ng['jitter_us']:>10.2f} {g['jitter_us']:>10.2f}")
    print(f"  Overhead: avg={r['overhead_avg_us']:+.2f}us  max={r['overhead_max_us']:+.2f}us")

    print("\n--- Exercise 3: Internet Checksum Benchmark ---")
    r = solution_3()
    print(f"  {'Size':<8} {'Checksum':>10} {'Avg ns':>10}")
    for sz in sorted(r):
        print(f"  {sz:<8} 0x{r[sz]['checksum']:04X}     {r[sz]['avg_ns']:>8.1f}")

    print("\n--- Exercise 4: Offload Configuration Advisor ---")
    recs = solution_4()
    for rec in recs:
        st = "ON" if rec["enabled"] else "off"
        print(f"  [{rec['verdict']:>7}] {rec['feature']:<14} ({st}) "
              f"[{rec['severity']}] {rec['reason'][:60]}")
        if rec["fix_command"] != "N/A":
            print(f"           Fix: {rec['fix_command']}")

    print("\n  --- Properly tuned HFT config ---")
    good = solution_4({"tso": False, "gso": False, "gro": False,
                        "lro": False, "rx_checksum": True, "tx_checksum": True})
    probs = sum(1 for r in good if r["verdict"] == "PROBLEM")
    print(f"  Problems: {probs}")
    for rec in good:
        st = "ON" if rec["enabled"] else "off"
        print(f"    [{rec['verdict']:>7}] {rec['feature']:<14} ({st})")

    print("\n" + "=" * 65)
    print("  ALL DEMOS COMPLETE")
    print("=" * 65 + "\n")
