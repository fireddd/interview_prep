"""
Day 39: UDP Performance

This exercise covers critical UDP performance techniques used in
high-frequency trading (HFT) and ultra-low-latency networking:

- SO_RCVBUF sizing to prevent kernel buffer overflows
- Packet drop detection and burst loss analysis
- Kernel timestamp parsing (SO_TIMESTAMP) for latency measurement
- Batch receive (recvmmsg) for throughput optimization
- System tuning (sysctl / socket options) for production deployments

Work through each exercise function by replacing the TODO with your
implementation. Then compare against the solutions at the bottom.

Run this file directly to execute all solutions:
    python exercise_day_39.py
"""

import math
import time
import random
import statistics
import struct
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ===========================================================================
# QUIZ
# ===========================================================================

QUIZ = """
Q1: What happens when the kernel receive buffer (SO_RCVBUF) is full and
    a new UDP packet arrives?

    A) The kernel blocks the sender until space is available
    B) The packet is silently dropped with no notification to the receiver
    C) The kernel sends an ICMP "port unreachable" back to the sender
    D) The packet is placed in a secondary overflow buffer

Q2: When analyzing packet drops in a multicast feed, which pattern most
    strongly indicates kernel buffer overflow rather than network loss?

    A) Single isolated drops scattered randomly over time
    B) Consecutive sequence number gaps (burst losses) correlating with
       processing spikes
    C) Drops only at market open affecting all receivers equally
    D) Drops that follow a fixed periodic interval

Q3: The SO_TIMESTAMP socket option provides timestamps captured at which
    point in the packet processing pipeline?

    A) When the NIC hardware receives the packet
    B) When the kernel network stack processes the packet (softirq)
    C) When the packet is copied to userspace via recvmsg
    D) When the application calls recv() on the socket

Q4: How does recvmmsg improve UDP receive performance compared to
    individual recvmsg calls?

    A) It uses DMA to bypass the kernel entirely
    B) It batches multiple datagrams in a single system call, reducing
       syscall overhead
    C) It enables zero-copy receive by mapping kernel buffers to userspace
    D) It automatically enables hardware timestamping on the NIC

Q5: In a busy-polling configuration (SO_BUSY_POLL), what tradeoff is the
    application making?

    A) Higher memory usage for lower latency
    B) Higher CPU usage (spinning) for lower receive latency by avoiding
       interrupt-driven wakeups
    C) Larger packet buffers for fewer system calls
    D) Reduced throughput for more deterministic jitter
"""

QUIZ_ANSWERS = """
Q1: B
    When the SO_RCVBUF is full, the kernel silently drops incoming UDP
    packets. Unlike TCP, there is no backpressure or flow control. The
    sender receives no indication of loss. This is why correct buffer
    sizing is critical in HFT market data feeds.

Q2: B
    Burst losses (consecutive sequence gaps) that correlate with
    application processing spikes are the hallmark of kernel buffer
    overflow. Network-level loss tends to be more random or affects
    all receivers simultaneously. Buffer overflow is local to the
    receiver and temporally correlated with processing delays.

Q3: B
    SO_TIMESTAMP captures the time when the kernel network stack
    processes the packet during softirq handling. This is after the
    NIC receives the packet but before the application reads it.
    For hardware timestamps, SO_TIMESTAMPING with
    SOF_TIMESTAMPING_RAW_HARDWARE is needed.

Q4: B
    recvmmsg batches multiple datagrams into a single system call,
    amortizing the cost of the user-kernel context switch across many
    packets. In high-rate feeds (e.g., 1M+ packets/sec), reducing
    syscall count by 10-100x can be the difference between keeping up
    and dropping packets.

Q5: B
    Busy polling trades CPU cycles for latency. Instead of sleeping and
    waiting for an interrupt to signal packet arrival, the thread
    continuously polls the NIC driver's receive queue. This eliminates
    interrupt latency (typically 5-20 microseconds) at the cost of
    dedicating a CPU core to spinning.
"""


# ===========================================================================
# EXERCISES
# ===========================================================================


def exercise_1() -> None:
    """
    Exercise 1: Buffer Size Calculator

    TODO: Implement calculate_rcvbuf_size() that computes the optimal
    SO_RCVBUF size given:
      - message_rate: messages per second (e.g., 500_000)
      - message_size: bytes per message including UDP/IP overhead (e.g., 200)
      - max_latency_ms: maximum processing stall in milliseconds (e.g., 50)
      - safety_factor: multiplier for headroom (default 2.0)

    The buffer must hold all packets that arrive during the worst-case
    processing stall. Formula:
      bytes_per_second = message_rate * message_size
      stall_bytes = bytes_per_second * (max_latency_ms / 1000)
      required = stall_bytes * safety_factor

    Also implement check_system_limits() that returns a dict with:
      - 'required_bytes': the calculated size
      - 'required_mb': size in megabytes (rounded up)
      - 'rmem_max_recommended': next power-of-2 >= required_bytes
      - 'warning': string if required > 256MB, else None

    Test with typical market data profiles:
      - Equities L1: 500K msg/s, 100 bytes, 10ms stall
      - Options full: 2M msg/s, 250 bytes, 50ms stall
    """
    pass


def exercise_2() -> None:
    """
    Exercise 2: Drop Rate Analyzer

    TODO: Implement DropAnalyzer class that processes a stream of
    (timestamp_ns, sequence_number) tuples and computes:

    Methods:
      - feed(timestamp_ns: int, seq: int) -> None
          Record a received packet. Detect gaps in sequence numbers.

      - get_drop_stats() -> dict with keys:
          'total_expected': total packets expected (max_seq - min_seq + 1)
          'total_received': count of packets actually received
          'total_dropped': total_expected - total_received
          'drop_rate_pct': percentage of packets dropped
          'burst_losses': list of (gap_start_seq, gap_length) for consecutive drops
          'max_burst': length of the longest burst loss
          'mean_burst': average burst loss length

      - get_drop_timeline(bucket_ms: int) -> List[Tuple[int, int]]
          Bucket drops by time interval. Returns list of
          (bucket_start_ms, drop_count) for non-zero buckets.
          Useful for correlating drops with processing spikes.

    Test with synthetic data that includes both random and burst losses.
    """
    pass


def exercise_3() -> None:
    """
    Exercise 3: Timestamp Parser

    TODO: Implement functions to work with kernel timestamps:

    1. parse_so_timestamp(cmsg_data: bytes) -> float
       Parse a SO_TIMESTAMP ancillary message (struct timeval: tv_sec + tv_usec)
       into a float representing seconds since epoch.
       struct timeval is two longs: (seconds, microseconds)

    2. measure_kernel_to_user_latency(
           kernel_ts: float, user_ts: float
       ) -> dict
       Given a kernel timestamp and userspace timestamp (both as float seconds),
       return:
         - 'latency_us': latency in microseconds
         - 'latency_ms': latency in milliseconds
         - 'rating': 'excellent' (<10us), 'good' (<50us),
                     'acceptable' (<200us), 'degraded' (<1000us), 'critical' (>=1000us)

    3. analyze_latency_series(latencies_us: List[float]) -> dict
       Given a list of kernel-to-user latencies in microseconds, return:
         - 'count', 'mean', 'median', 'std_dev'
         - 'p50', 'p90', 'p95', 'p99', 'p999' (percentiles)
         - 'min', 'max'
         - 'jitter': p99 - p50

    Test with simulated latency distributions.
    """
    pass


def exercise_4() -> None:
    """
    Exercise 4: Batch Receive Simulator

    TODO: Implement a simulation comparing single recv vs batch recvmmsg:

    1. SingleReceiver class:
       - __init__(self, syscall_cost_us: float = 1.0, copy_cost_per_byte_us: float = 0.001)
       - receive(packets: List[bytes]) -> dict
         Process packets one at a time. For each packet, incur:
           syscall_cost_us + copy_cost_per_byte_us * len(packet)
         Return: {'total_time_us', 'packets_processed', 'syscalls', 'throughput_pps'}

    2. BatchReceiver class:
       - __init__(self, batch_size: int = 64, syscall_cost_us: float = 1.5,
                  copy_cost_per_byte_us: float = 0.001)
       - receive(packets: List[bytes]) -> dict
         Process packets in batches of batch_size. Each batch incurs:
           one syscall_cost_us + sum(copy_cost_per_byte_us * len(pkt) for pkt in batch)
         Return same dict as SingleReceiver.

    3. compare_receivers(packet_count: int, packet_size: int) -> dict
       Create packet_count packets of packet_size bytes, run both receivers,
       return: {'single': {...}, 'batch': {...}, 'speedup': float,
                'syscall_reduction_pct': float}

    Test with 100K packets of 200 bytes each.
    """
    pass


def exercise_5() -> None:
    """
    Exercise 5: Tuning Config Generator

    TODO: Implement generate_tuning_config() that takes a network profile
    and produces sysctl and socket option recommendations.

    Input: NetworkProfile dataclass with:
      - name: str (e.g., "equities_l1")
      - message_rate: int (messages/sec)
      - message_size: int (bytes)
      - max_latency_us: int (target max latency in microseconds)
      - num_groups: int (number of multicast groups)
      - is_critical: bool (production vs. test)

    Output: TuningConfig dataclass with:
      - sysctl: dict of sysctl key -> value recommendations
          e.g., 'net.core.rmem_max', 'net.core.rmem_default',
                'net.core.netdev_max_backlog', 'net.core.netdev_budget'
      - socket_opts: dict of socket option -> value
          e.g., 'SO_RCVBUF', 'SO_BUSY_POLL', 'SO_RCVLOWAT'
      - cpu_affinity: list of recommended CPU settings
      - warnings: list of strings for any concerning parameters
      - script: str - a shell script that applies the sysctl settings

    Test with three profiles: low-rate reference data, medium-rate equities,
    high-rate options feed.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝


def solution_1() -> None:
    """Solution: Buffer Size Calculator"""

    def calculate_rcvbuf_size(
        message_rate: int,
        message_size: int,
        max_latency_ms: float,
        safety_factor: float = 2.0,
    ) -> int:
        bytes_per_second = message_rate * message_size
        stall_bytes = bytes_per_second * (max_latency_ms / 1000.0)
        required = int(math.ceil(stall_bytes * safety_factor))
        return required

    def next_power_of_2(n: int) -> int:
        if n <= 0:
            return 1
        p = 1
        while p < n:
            p <<= 1
        return p

    def check_system_limits(
        message_rate: int,
        message_size: int,
        max_latency_ms: float,
        safety_factor: float = 2.0,
    ) -> dict:
        required = calculate_rcvbuf_size(
            message_rate, message_size, max_latency_ms, safety_factor
        )
        required_mb = math.ceil(required / (1024 * 1024))
        rmem_max = next_power_of_2(required)
        warning = None
        if required > 256 * 1024 * 1024:
            warning = (
                f"Required buffer {required_mb}MB exceeds 256MB. "
                "Consider application-level flow control or faster processing."
            )
        return {
            "required_bytes": required,
            "required_mb": required_mb,
            "rmem_max_recommended": rmem_max,
            "warning": warning,
        }

    print("=== Exercise 1: Buffer Size Calculator ===\n")

    profiles = [
        ("Equities L1", 500_000, 100, 10),
        ("Options Full", 2_000_000, 250, 50),
        ("Futures Depth", 100_000, 500, 5),
    ]

    for name, rate, size, latency in profiles:
        buf_size = calculate_rcvbuf_size(rate, size, latency)
        limits = check_system_limits(rate, size, latency)

        print(f"Profile: {name}")
        print(f"  Rate: {rate:,} msg/s, Size: {size} bytes, Max stall: {latency}ms")
        print(f"  Required SO_RCVBUF: {buf_size:,} bytes ({limits['required_mb']} MB)")
        print(f"  Recommended rmem_max: {limits['rmem_max_recommended']:,} bytes")
        if limits["warning"]:
            print(f"  WARNING: {limits['warning']}")
        print()


def solution_2() -> None:
    """Solution: Drop Rate Analyzer"""

    class DropAnalyzer:
        def __init__(self) -> None:
            self._received: Dict[int, int] = {}  # seq -> timestamp_ns
            self._min_seq: Optional[int] = None
            self._max_seq: Optional[int] = None
            self._timestamps: List[Tuple[int, int]] = []  # (ts_ns, seq)

        def feed(self, timestamp_ns: int, seq: int) -> None:
            self._received[seq] = timestamp_ns
            self._timestamps.append((timestamp_ns, seq))
            if self._min_seq is None or seq < self._min_seq:
                self._min_seq = seq
            if self._max_seq is None or seq > self._max_seq:
                self._max_seq = seq

        def get_drop_stats(self) -> dict:
            if self._min_seq is None or self._max_seq is None:
                return {
                    "total_expected": 0,
                    "total_received": 0,
                    "total_dropped": 0,
                    "drop_rate_pct": 0.0,
                    "burst_losses": [],
                    "max_burst": 0,
                    "mean_burst": 0.0,
                }

            total_expected = self._max_seq - self._min_seq + 1
            total_received = len(self._received)
            total_dropped = total_expected - total_received

            burst_losses: List[Tuple[int, int]] = []
            gap_start: Optional[int] = None
            gap_length = 0

            for seq in range(self._min_seq, self._max_seq + 1):
                if seq not in self._received:
                    if gap_start is None:
                        gap_start = seq
                        gap_length = 1
                    else:
                        gap_length += 1
                else:
                    if gap_start is not None:
                        burst_losses.append((gap_start, gap_length))
                        gap_start = None
                        gap_length = 0

            if gap_start is not None:
                burst_losses.append((gap_start, gap_length))

            max_burst = max((bl for _, bl in burst_losses), default=0)
            mean_burst = (
                statistics.mean(bl for _, bl in burst_losses) if burst_losses else 0.0
            )

            drop_rate_pct = (
                (total_dropped / total_expected * 100.0) if total_expected > 0 else 0.0
            )

            return {
                "total_expected": total_expected,
                "total_received": total_received,
                "total_dropped": total_dropped,
                "drop_rate_pct": round(drop_rate_pct, 4),
                "burst_losses": burst_losses,
                "max_burst": max_burst,
                "mean_burst": round(mean_burst, 2),
            }

        def get_drop_timeline(self, bucket_ms: int = 100) -> List[Tuple[int, int]]:
            if not self._timestamps:
                return []

            self._timestamps.sort()
            min_ts = self._timestamps[0][0]

            received_by_bucket: Dict[int, List[int]] = {}
            for ts_ns, seq in self._timestamps:
                bucket_key = (ts_ns - min_ts) // (bucket_ms * 1_000_000)
                received_by_bucket.setdefault(bucket_key, []).append(seq)

            drop_timeline: List[Tuple[int, int]] = []

            for bucket_key, seqs in sorted(received_by_bucket.items()):
                local_min = min(seqs)
                local_max = max(seqs)
                expected_in_range = local_max - local_min + 1
                received_in_range = len(set(seqs))
                drops = expected_in_range - received_in_range
                if drops > 0:
                    bucket_start_ms = int(bucket_key * bucket_ms)
                    drop_timeline.append((bucket_start_ms, drops))

            return drop_timeline

    print("=== Exercise 2: Drop Rate Analyzer ===\n")

    analyzer = DropAnalyzer()
    random.seed(42)

    base_ts = 1_000_000_000_000  # 1 second in nanoseconds
    interval_ns = 2_000  # 2 microseconds between packets
    total_packets = 10_000

    dropped_seqs = set()
    # Random drops
    for _ in range(50):
        dropped_seqs.add(random.randint(1, total_packets))
    # Burst drops (simulating buffer overflow)
    burst_start = 3000
    for i in range(burst_start, burst_start + 45):
        dropped_seqs.add(i)
    burst_start2 = 7500
    for i in range(burst_start2, burst_start2 + 20):
        dropped_seqs.add(i)

    for seq in range(1, total_packets + 1):
        if seq not in dropped_seqs:
            ts = base_ts + seq * interval_ns
            analyzer.feed(ts, seq)

    stats = analyzer.get_drop_stats()
    print(f"Total expected:  {stats['total_expected']:,}")
    print(f"Total received:  {stats['total_received']:,}")
    print(f"Total dropped:   {stats['total_dropped']:,}")
    print(f"Drop rate:       {stats['drop_rate_pct']}%")
    print(f"Burst events:    {len(stats['burst_losses'])}")
    print(f"Max burst:       {stats['max_burst']} packets")
    print(f"Mean burst:      {stats['mean_burst']} packets")

    timeline = analyzer.get_drop_timeline(bucket_ms=1)
    print(f"\nDrop timeline ({len(timeline)} active buckets):")
    for bucket_ms, count in timeline[:10]:
        print(f"  t+{bucket_ms}ms: {count} drops")
    if len(timeline) > 10:
        print(f"  ... and {len(timeline) - 10} more buckets")
    print()


def solution_3() -> None:
    """Solution: Timestamp Parser"""

    def parse_so_timestamp(cmsg_data: bytes) -> float:
        # struct timeval: two platform-dependent longs
        # On 64-bit Linux, each long is 8 bytes
        if len(cmsg_data) == 16:
            tv_sec, tv_usec = struct.unpack("ll", cmsg_data)
        elif len(cmsg_data) == 8:
            # 32-bit platform: each long is 4 bytes
            tv_sec, tv_usec = struct.unpack("ii", cmsg_data)
        else:
            raise ValueError(f"Unexpected cmsg_data length: {len(cmsg_data)}")
        return tv_sec + tv_usec / 1_000_000.0

    def measure_kernel_to_user_latency(kernel_ts: float, user_ts: float) -> dict:
        latency_s = user_ts - kernel_ts
        latency_us = latency_s * 1_000_000
        latency_ms = latency_s * 1_000

        if latency_us < 10:
            rating = "excellent"
        elif latency_us < 50:
            rating = "good"
        elif latency_us < 200:
            rating = "acceptable"
        elif latency_us < 1000:
            rating = "degraded"
        else:
            rating = "critical"

        return {
            "latency_us": round(latency_us, 3),
            "latency_ms": round(latency_ms, 6),
            "rating": rating,
        }

    def analyze_latency_series(latencies_us: List[float]) -> dict:
        if not latencies_us:
            return {}

        sorted_lat = sorted(latencies_us)
        n = len(sorted_lat)

        def percentile(data: List[float], pct: float) -> float:
            idx = (pct / 100.0) * (len(data) - 1)
            lower = int(math.floor(idx))
            upper = int(math.ceil(idx))
            if lower == upper:
                return data[lower]
            frac = idx - lower
            return data[lower] * (1 - frac) + data[upper] * frac

        p50 = percentile(sorted_lat, 50)
        p90 = percentile(sorted_lat, 90)
        p95 = percentile(sorted_lat, 95)
        p99 = percentile(sorted_lat, 99)
        p999 = percentile(sorted_lat, 99.9)

        std_dev = statistics.stdev(latencies_us) if n > 1 else 0.0

        return {
            "count": n,
            "mean": round(statistics.mean(latencies_us), 3),
            "median": round(statistics.median(latencies_us), 3),
            "std_dev": round(std_dev, 3),
            "p50": round(p50, 3),
            "p90": round(p90, 3),
            "p95": round(p95, 3),
            "p99": round(p99, 3),
            "p999": round(p999, 3),
            "min": round(min(latencies_us), 3),
            "max": round(max(latencies_us), 3),
            "jitter": round(p99 - p50, 3),
        }

    print("=== Exercise 3: Timestamp Parser ===\n")

    # Test SO_TIMESTAMP parsing (simulate 64-bit struct timeval)
    test_sec = 1700000000
    test_usec = 123456
    cmsg_data = struct.pack("ll", test_sec, test_usec)
    parsed = parse_so_timestamp(cmsg_data)
    print(f"Parsed SO_TIMESTAMP: {parsed:.6f}")
    print(f"  Seconds: {test_sec}, Microseconds: {test_usec}")
    print(f"  Reconstructed: {parsed} == {test_sec + test_usec / 1e6}")

    # Test kernel-to-user latency measurement
    kernel_ts = 1700000000.000100
    user_ts = 1700000000.000135
    result = measure_kernel_to_user_latency(kernel_ts, user_ts)
    print(f"\nKernel-to-user latency: {result['latency_us']} us ({result['rating']})")

    # Test latency series analysis with realistic distribution
    random.seed(42)
    latencies: List[float] = []
    for _ in range(10000):
        # Base latency around 15us with occasional spikes
        base = random.gauss(15.0, 3.0)
        if random.random() < 0.01:  # 1% chance of spike
            base += random.uniform(50, 500)
        latencies.append(max(1.0, base))

    analysis = analyze_latency_series(latencies)
    print(f"\nLatency analysis ({analysis['count']} samples):")
    print(f"  Mean:    {analysis['mean']} us")
    print(f"  Median:  {analysis['median']} us")
    print(f"  Std dev: {analysis['std_dev']} us")
    print(f"  P50:     {analysis['p50']} us")
    print(f"  P90:     {analysis['p90']} us")
    print(f"  P95:     {analysis['p95']} us")
    print(f"  P99:     {analysis['p99']} us")
    print(f"  P99.9:   {analysis['p999']} us")
    print(f"  Min:     {analysis['min']} us")
    print(f"  Max:     {analysis['max']} us")
    print(f"  Jitter:  {analysis['jitter']} us (P99-P50)")
    print()


def solution_4() -> None:
    """Solution: Batch Receive Simulator"""

    class SingleReceiver:
        def __init__(
            self,
            syscall_cost_us: float = 1.0,
            copy_cost_per_byte_us: float = 0.001,
        ) -> None:
            self.syscall_cost_us = syscall_cost_us
            self.copy_cost_per_byte_us = copy_cost_per_byte_us

        def receive(self, packets: List[bytes]) -> dict:
            total_time_us = 0.0
            syscalls = 0
            for pkt in packets:
                total_time_us += self.syscall_cost_us
                total_time_us += self.copy_cost_per_byte_us * len(pkt)
                syscalls += 1

            packets_processed = len(packets)
            throughput_pps = (
                (packets_processed / (total_time_us / 1_000_000))
                if total_time_us > 0
                else 0
            )

            return {
                "total_time_us": round(total_time_us, 3),
                "packets_processed": packets_processed,
                "syscalls": syscalls,
                "throughput_pps": int(throughput_pps),
            }

    class BatchReceiver:
        def __init__(
            self,
            batch_size: int = 64,
            syscall_cost_us: float = 1.5,
            copy_cost_per_byte_us: float = 0.001,
        ) -> None:
            self.batch_size = batch_size
            self.syscall_cost_us = syscall_cost_us
            self.copy_cost_per_byte_us = copy_cost_per_byte_us

        def receive(self, packets: List[bytes]) -> dict:
            total_time_us = 0.0
            syscalls = 0

            for i in range(0, len(packets), self.batch_size):
                batch = packets[i : i + self.batch_size]
                total_time_us += self.syscall_cost_us
                for pkt in batch:
                    total_time_us += self.copy_cost_per_byte_us * len(pkt)
                syscalls += 1

            packets_processed = len(packets)
            throughput_pps = (
                (packets_processed / (total_time_us / 1_000_000))
                if total_time_us > 0
                else 0
            )

            return {
                "total_time_us": round(total_time_us, 3),
                "packets_processed": packets_processed,
                "syscalls": syscalls,
                "throughput_pps": int(throughput_pps),
            }

    def compare_receivers(packet_count: int, packet_size: int) -> dict:
        packets = [b"\x00" * packet_size for _ in range(packet_count)]

        single = SingleReceiver()
        batch = BatchReceiver(batch_size=64)

        single_result = single.receive(packets)
        batch_result = batch.receive(packets)

        speedup = (
            single_result["total_time_us"] / batch_result["total_time_us"]
            if batch_result["total_time_us"] > 0
            else 0
        )
        syscall_reduction = (
            (1 - batch_result["syscalls"] / single_result["syscalls"]) * 100
            if single_result["syscalls"] > 0
            else 0
        )

        return {
            "single": single_result,
            "batch": batch_result,
            "speedup": round(speedup, 2),
            "syscall_reduction_pct": round(syscall_reduction, 2),
        }

    print("=== Exercise 4: Batch Receive Simulator ===\n")

    scenarios = [
        (100_000, 200, "Standard market data"),
        (1_000_000, 100, "High-rate tick data"),
        (50_000, 1400, "Full-frame depth updates"),
    ]

    for pkt_count, pkt_size, label in scenarios:
        result = compare_receivers(pkt_count, pkt_size)
        s = result["single"]
        b = result["batch"]

        print(f"Scenario: {label} ({pkt_count:,} pkts x {pkt_size} bytes)")
        print(f"  Single recv:  {s['total_time_us']:>12,.1f} us "
              f"| {s['syscalls']:>8,} syscalls "
              f"| {s['throughput_pps']:>12,} pps")
        print(f"  Batch recvmmsg: {b['total_time_us']:>10,.1f} us "
              f"| {b['syscalls']:>8,} syscalls "
              f"| {b['throughput_pps']:>12,} pps")
        print(f"  Speedup: {result['speedup']}x | "
              f"Syscall reduction: {result['syscall_reduction_pct']}%")
        print()


def solution_5() -> None:
    """Solution: Tuning Config Generator"""

    @dataclass
    class NetworkProfile:
        name: str
        message_rate: int
        message_size: int
        max_latency_us: int
        num_groups: int
        is_critical: bool

    @dataclass
    class TuningConfig:
        sysctl: Dict[str, int]
        socket_opts: Dict[str, int]
        cpu_affinity: List[str]
        warnings: List[str]
        script: str

    def generate_tuning_config(profile: NetworkProfile) -> TuningConfig:
        warnings: List[str] = []

        # Calculate required buffer size
        bytes_per_sec = profile.message_rate * profile.message_size
        stall_sec = profile.max_latency_us / 1_000_000.0
        # Buffer for 10x the max latency as headroom
        required_buf = int(bytes_per_sec * stall_sec * 10)
        # Per-socket buffer scaled by group count
        per_socket_buf = int(required_buf / max(profile.num_groups, 1))
        # Round up to next power of 2
        rmem_max = 1
        while rmem_max < required_buf:
            rmem_max <<= 1

        if rmem_max > 512 * 1024 * 1024:
            warnings.append(
                f"rmem_max ({rmem_max // (1024*1024)}MB) is very large. "
                "Ensure sufficient physical memory."
            )

        # netdev_max_backlog: scale with message rate
        if profile.message_rate > 1_000_000:
            netdev_max_backlog = 100_000
        elif profile.message_rate > 100_000:
            netdev_max_backlog = 50_000
        else:
            netdev_max_backlog = 10_000

        # netdev_budget: packets processed per softirq cycle
        if profile.message_rate > 1_000_000:
            netdev_budget = 1200
        elif profile.message_rate > 100_000:
            netdev_budget = 600
        else:
            netdev_budget = 300

        sysctl = {
            "net.core.rmem_max": rmem_max,
            "net.core.rmem_default": min(rmem_max, 16 * 1024 * 1024),
            "net.core.netdev_max_backlog": netdev_max_backlog,
            "net.core.netdev_budget": netdev_budget,
            "net.core.optmem_max": 65536,
            "net.ipv4.udp_mem": rmem_max * 3,  # pages (simplified)
        }

        # Socket options
        busy_poll_us = 0
        if profile.max_latency_us < 100 and profile.is_critical:
            busy_poll_us = 50  # Enable busy polling for ultra-low latency
            warnings.append(
                "SO_BUSY_POLL enabled: will consume 100% CPU on receive thread."
            )

        socket_opts = {
            "SO_RCVBUF": per_socket_buf,
            "SO_BUSY_POLL": busy_poll_us,
            "SO_RCVLOWAT": 1,
            "SO_TIMESTAMP": 1,
        }

        # CPU affinity recommendations
        cpu_affinity = [
            "Isolate receive threads on dedicated cores (isolcpus=)",
            f"Pin each of {profile.num_groups} multicast handler(s) to separate cores",
            "Disable hyperthreading on receive cores for determinism",
        ]
        if profile.is_critical:
            cpu_affinity.append(
                "Set SCHED_FIFO with RT priority for receive threads"
            )
            cpu_affinity.append(
                "Use irqbalance --banirq to keep NIC IRQs off receive cores"
            )

        if profile.message_rate > 2_000_000:
            warnings.append(
                f"Rate {profile.message_rate:,} msg/s may require kernel bypass "
                "(DPDK/ef_vi) for reliable capture."
            )

        if profile.num_groups > 32:
            warnings.append(
                f"{profile.num_groups} multicast groups: consider IGMP snooping "
                "and switch port isolation."
            )

        # Generate shell script
        script_lines = [
            "#!/bin/bash",
            f"# Tuning script for profile: {profile.name}",
            f"# Message rate: {profile.message_rate:,} msg/s",
            f"# Message size: {profile.message_size} bytes",
            f"# Target latency: {profile.max_latency_us} us",
            "",
            "set -euo pipefail",
            "",
        ]
        for key, value in sysctl.items():
            script_lines.append(f"sysctl -w {key}={value}")
        script_lines.append("")
        script_lines.append("echo 'Tuning applied successfully.'")

        script = "\n".join(script_lines)

        return TuningConfig(
            sysctl=sysctl,
            socket_opts=socket_opts,
            cpu_affinity=cpu_affinity,
            warnings=warnings,
            script=script,
        )

    print("=== Exercise 5: Tuning Config Generator ===\n")

    profiles = [
        NetworkProfile(
            name="reference_data",
            message_rate=10_000,
            message_size=500,
            max_latency_us=1000,
            num_groups=4,
            is_critical=False,
        ),
        NetworkProfile(
            name="equities_l1",
            message_rate=500_000,
            message_size=120,
            max_latency_us=50,
            num_groups=16,
            is_critical=True,
        ),
        NetworkProfile(
            name="options_full_feed",
            message_rate=3_000_000,
            message_size=250,
            max_latency_us=20,
            num_groups=64,
            is_critical=True,
        ),
    ]

    for profile in profiles:
        config = generate_tuning_config(profile)

        print(f"--- Profile: {profile.name} ---")
        print(f"  Rate: {profile.message_rate:,} msg/s | "
              f"Size: {profile.message_size}B | "
              f"Target: {profile.max_latency_us}us | "
              f"Groups: {profile.num_groups}")
        print()

        print("  Sysctl settings:")
        for key, val in config.sysctl.items():
            if val >= 1024 * 1024:
                human = f" ({val // (1024*1024)}MB)"
            elif val >= 1024:
                human = f" ({val // 1024}KB)"
            else:
                human = ""
            print(f"    {key} = {val:,}{human}")

        print("\n  Socket options:")
        for key, val in config.socket_opts.items():
            if val >= 1024 * 1024:
                human = f" ({val // (1024*1024)}MB)"
            elif val >= 1024:
                human = f" ({val // 1024}KB)"
            else:
                human = ""
            print(f"    {key} = {val:,}{human}")

        print("\n  CPU affinity recommendations:")
        for rec in config.cpu_affinity:
            print(f"    - {rec}")

        if config.warnings:
            print("\n  Warnings:")
            for w in config.warnings:
                print(f"    * {w}")

        print()


# ===========================================================================
# MAIN
# ===========================================================================

if __name__ == "__main__":
    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()
