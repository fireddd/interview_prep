"""
Exercise -- Day 72: Network Monitoring & Debugging
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_72.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: When diagnosing packet drops in a high-frequency trading system, which
    counter in /proc/net/softnet_stat indicates that the CPU could not
    process incoming packets fast enough?
    A) The first column (total packets processed)
    B) The second column (packets dropped due to backlog overflow)
    C) The third column (time_squeeze -- NAPI poll exited with work remaining)
    D) The fourth column (CPU collision count)

Q2: A socket monitored with 'ss -tnpi' shows Recv-Q steadily growing while
    Send-Q remains zero. What does this indicate?
    A) The remote peer is sending data faster than the network can carry
    B) The local application is not reading from the socket fast enough,
       causing the kernel receive buffer to fill
    C) The TCP window is fully open and the connection is healthy
    D) The NIC ring buffer is full and needs to be increased

Q3: ethtool -S shows rx_missed_errors incrementing on a 10GbE NIC. What
    is the most likely root cause?
    A) The Ethernet cable has CRC errors
    B) The NIC hardware ring buffer is too small and overflows before the
       kernel can drain it via NAPI polling
    C) The application has a bug causing socket buffer overflow
    D) The switch port is configured for half-duplex

Q4: In the packet processing pipeline, what is the correct order of
    potential drop points from wire to application?
    A) NIC ring buffer -> softirq/NAPI -> socket buffer -> application read
    B) Application read -> socket buffer -> softirq/NAPI -> NIC ring buffer
    C) Socket buffer -> NIC ring buffer -> application read -> softirq/NAPI
    D) softirq/NAPI -> NIC ring buffer -> socket buffer -> application read

Q5: When using tcpdump to capture packets on a latency-sensitive trading
    interface, which practice minimizes the observer effect?
    A) Run tcpdump with -w to write to a file and -s 96 to capture only
       headers, reducing per-packet overhead
    B) Run tcpdump with -v -v -v for maximum verbosity to catch all issues
    C) Run tcpdump in promiscuous mode on a mirror/SPAN port instead of
       the production interface
    D) Both A and C are valid approaches, but C is preferred because it
       moves capture overhead off the critical path entirely

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  time_squeeze (third column) means the NAPI poll budget was
        exhausted but packets remained. The CPU ran out of its polling
        timeslice. Column 2 is backlog overflow drops. Both are bad, but
        time_squeeze is the classic "CPU can't keep up" signal.

Q2 = B  Recv-Q is the bytes sitting in the kernel receive buffer waiting
        for the application to read(). Growing Recv-Q means the app is
        slow. If it hits the buffer limit (SO_RCVBUF), new packets are
        dropped silently for UDP or flow-controlled for TCP.

Q3 = B  rx_missed_errors means the NIC had a frame to DMA but no
        descriptor was available in the ring buffer. Fix: increase ring
        size with 'ethtool -G', tune NAPI parameters, or pin interrupts
        to dedicated cores with proper affinity.

Q4 = A  Packets traverse: wire -> NIC ring buffer (DMA) -> softirq/NAPI
        processing -> protocol stack -> socket receive buffer -> userspace
        application read(). Drops can occur at each handoff point.

Q5 = D  Capturing on the production NIC adds syscall and memory overhead
        that can perturb latency measurements. Using a mirror/SPAN port
        or optical tap with a dedicated capture NIC eliminates this. If
        capture must happen on the production host, minimizing snap length
        and writing to a ramdisk reduces overhead.
"""

import collections
import math
import re
import time
import json
import statistics
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Packet Drop Diagnostic Analyzer
# ============================================================================
# Parse ethtool NIC statistics and softnet counters to identify where in
# the packet processing pipeline drops are occurring.

def analyze_packet_drops(ethtool_stats, softnet_stats, duration_secs=1.0):
    """
    Analyze packet drop counters from ethtool and /proc/net/softnet_stat
    to diagnose where packets are being lost in the pipeline.

    The packet processing pipeline has these drop points:
        1. NIC level: ring buffer overflow (rx_missed_errors, rx_no_buffer_count)
        2. Driver/NAPI level: softnet backlog drops, time_squeeze
        3. Protocol/socket level: UDP receive buffer overflow, TCP pruning

    Args:
        ethtool_stats: dict simulating 'ethtool -S <iface>' output.
            Keys may include:
                'rx_packets', 'tx_packets',
                'rx_bytes', 'tx_bytes',
                'rx_missed_errors',    -- NIC ring buffer overflow
                'rx_no_buffer_count',  -- NIC had no DMA descriptor
                'rx_crc_errors',       -- physical layer CRC failures
                'rx_length_errors',    -- malformed frames
                'rx_over_errors',      -- NIC FIFO overflow
                'rx_frame_errors',     -- frame alignment errors
                'collisions',
                'rx_ring_full',        -- vendor-specific ring full counter

        softnet_stats: list of dicts, one per CPU core, each with:
                'processed': total packets processed by this CPU
                'dropped':   packets dropped due to backlog overflow
                'time_squeeze': NAPI poll exited with work remaining
                'cpu_id': CPU core number

        duration_secs: time window over which these counters were collected,
                       for computing rates

    Returns:
        dict with:
            'drop_points': list of dicts, each with:
                'location': string ('nic_ring_buffer', 'nic_physical',
                            'softnet_backlog', 'softnet_squeeze',
                            'nic_fifo')
                'counter_name': which counter flagged this
                'value': the counter value
                'rate_per_sec': drops per second
                'severity': 'critical', 'warning', or 'info'
            'total_rx_packets': total packets received by NIC
            'total_drops': sum of all drop counters
            'drop_rate_pct': overall drop percentage
            'pipeline_summary': dict mapping each pipeline stage to its
                                drop count
            'top_offending_cpu': CPU id with the most drops (or None)
            'recommendations': list of actionable recommendation strings
    """
    # TODO: Implement packet drop analysis
    # 1. Extract NIC-level drop counters from ethtool_stats
    # 2. Aggregate softnet_stats across all CPUs
    # 3. Classify each non-zero drop counter by pipeline location
    # 4. Compute per-second rates using duration_secs
    # 5. Assign severity: critical if rate > 1000/s, warning if > 10/s
    # 6. Find the CPU with the most drops
    # 7. Generate recommendations based on which counters are elevated
    pass


# ============================================================================
# Exercise 2: Socket Buffer Monitor
# ============================================================================
# Parse ss-style socket output and detect sockets at risk of overflow.

def monitor_socket_buffers(socket_entries, warn_threshold_pct=50.0,
                           critical_threshold_pct=80.0):
    """
    Analyze socket buffer utilization from ss-style output and flag
    sockets that are at risk of buffer overflow.

    In HFT systems, a growing Recv-Q is an early warning that the
    application cannot keep up with incoming data. For UDP sockets,
    once the buffer is full packets are silently dropped.

    Args:
        socket_entries: list of dicts, each representing a socket:
            'protocol': 'tcp' or 'udp'
            'state': e.g. 'ESTAB', 'UNCONN', 'LISTEN'
            'recv_q': current bytes in receive queue
            'send_q': current bytes in send queue
            'local_addr': "ip:port" string
            'remote_addr': "ip:port" string
            'recv_buf_limit': SO_RCVBUF value in bytes
            'send_buf_limit': SO_SNDBUF value in bytes
            'pid': process id (int)
            'process_name': string

        warn_threshold_pct: Recv-Q usage above this triggers warning
        critical_threshold_pct: Recv-Q usage above this triggers critical

    Returns:
        dict with:
            'total_sockets': count of sockets analyzed
            'healthy': count of sockets below warn threshold
            'warning': count of sockets in warning state
            'critical': count of sockets in critical state
            'flagged_sockets': list of dicts for warn/critical sockets:
                'local_addr': address string
                'remote_addr': address string
                'protocol': protocol string
                'recv_q': current recv queue bytes
                'recv_buf_limit': buffer limit
                'recv_q_pct': percentage of buffer used
                'send_q': current send queue bytes
                'send_q_pct': percentage of send buffer used
                'severity': 'warning' or 'critical'
                'risk': description of what will happen if not addressed
                'pid': process id
                'process_name': process name
            'udp_drop_risk': list of UDP sockets above 50% that will
                             silently drop packets
            'per_process_summary': dict mapping process_name to {
                'socket_count': int,
                'max_recv_q_pct': float,
                'total_recv_q_bytes': int
            }
    """
    # TODO: Implement socket buffer monitoring
    # 1. Iterate through each socket entry
    # 2. Calculate recv_q and send_q as percentage of their limits
    # 3. Classify each socket as healthy / warning / critical
    # 4. For UDP sockets above 50%, flag as drop risk
    # 5. Aggregate per-process statistics
    # 6. Sort flagged_sockets by recv_q_pct descending
    pass


# ============================================================================
# Exercise 3: Latency Histogram Builder
# ============================================================================
# Compute detailed latency percentile statistics with jitter analysis
# from per-packet timestamp data.

def build_latency_histogram(timestamps_us, bucket_width_us=10,
                            percentiles=None):
    """
    Build a latency histogram from per-packet timestamps and compute
    detailed statistics including percentiles and jitter analysis.

    In HFT, the shape of the latency distribution matters as much as
    the median. A system with low p50 but terrible p99.9 has a fat tail
    that can cause order-of-magnitude slowdowns on critical trades.

    Args:
        timestamps_us: list of latency measurements in microseconds
                       (e.g., wire-to-app timestamps for each packet)

        bucket_width_us: width of each histogram bucket in microseconds

        percentiles: list of percentile values to compute
                     defaults to [50, 90, 95, 99, 99.9, 99.99]

    Returns:
        dict with:
            'count': total number of samples
            'min_us': minimum latency
            'max_us': maximum latency
            'mean_us': arithmetic mean
            'median_us': 50th percentile
            'stdev_us': standard deviation
            'percentiles': dict mapping percentile label (str) to value,
                           e.g. {'p50': 12.5, 'p99': 45.2, ...}
            'histogram': list of (bucket_start, bucket_end, count) tuples,
                         only including non-empty buckets
            'jitter': dict with:
                'mean_jitter_us': mean absolute difference between
                                  consecutive samples
                'max_jitter_us': maximum consecutive difference
                'jitter_stdev_us': stdev of consecutive differences
            'tail_analysis': dict with:
                'tail_ratio': p99 / p50 ratio (how fat the tail is)
                'beyond_p99_count': number of samples above p99
                'beyond_p99_mean_us': mean latency of samples above p99
                'outlier_timestamps_us': list of samples > p99.9
            'distribution_shape': 'tight' if p99/p50 < 2,
                                  'moderate' if p99/p50 < 5,
                                  'fat_tail' if p99/p50 < 10,
                                  'extreme_tail' otherwise
    """
    # TODO: Implement latency histogram builder
    # 1. Sort timestamps and compute basic stats (min, max, mean, stdev)
    # 2. Compute requested percentiles
    # 3. Build histogram buckets
    # 4. Compute jitter (consecutive sample differences)
    # 5. Analyze tail behavior
    # 6. Classify distribution shape
    pass


# ============================================================================
# Exercise 4: Network Health Dashboard
# ============================================================================
# Aggregate NIC stats, socket stats, and drop counters into an overall
# health score with recommendations.

class NetworkHealthDashboard:
    """
    Aggregate multiple monitoring data sources into a unified health
    score (0-100) with prioritized recommendations.

    Scoring breakdown:
        - NIC health:    0-25 points (drops, errors, ring buffer usage)
        - CPU/softnet:   0-25 points (drops, time_squeeze, load balance)
        - Socket health: 0-25 points (buffer usage, drop risk)
        - Latency:       0-25 points (p99, jitter, tail ratio)
    """

    def __init__(self):
        """Initialize the dashboard with empty state."""
        # TODO: Initialize internal state to accumulate data
        pass

    def ingest_nic_stats(self, ethtool_stats, ring_buffer_current,
                         ring_buffer_max):
        """
        Ingest NIC-level statistics.

        Args:
            ethtool_stats: dict of counter_name -> value (same format as
                           exercise 1)
            ring_buffer_current: current ring buffer size
            ring_buffer_max: maximum supported ring buffer size
        """
        # TODO: Store NIC stats and compute NIC health sub-score
        pass

    def ingest_softnet_stats(self, softnet_stats):
        """
        Ingest per-CPU softnet statistics.

        Args:
            softnet_stats: list of dicts per CPU (same format as exercise 1)
        """
        # TODO: Store softnet stats and compute CPU health sub-score
        pass

    def ingest_socket_stats(self, socket_entries):
        """
        Ingest socket statistics.

        Args:
            socket_entries: list of socket dicts (same format as exercise 2)
        """
        # TODO: Store socket stats and compute socket health sub-score
        pass

    def ingest_latency_samples(self, timestamps_us):
        """
        Ingest latency measurement samples.

        Args:
            timestamps_us: list of latency values in microseconds
        """
        # TODO: Store latency data and compute latency health sub-score
        pass

    def get_health_report(self):
        """
        Generate a comprehensive health report.

        Returns:
            dict with:
                'overall_score': 0-100 integer
                'grade': 'A' (90+), 'B' (75+), 'C' (60+), 'D' (40+), 'F' (<40)
                'component_scores': dict with:
                    'nic': 0-25 score and breakdown
                    'cpu': 0-25 score and breakdown
                    'socket': 0-25 score and breakdown
                    'latency': 0-25 score and breakdown
                'recommendations': list of dicts with:
                    'priority': 'critical', 'high', 'medium', 'low'
                    'component': which subsystem
                    'issue': what is wrong
                    'action': what to do about it
                'status': 'healthy', 'degraded', or 'critical'
        """
        # TODO: Compute overall score from components and generate report
        pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ============================================================================
# Solutions
# ============================================================================

def _solution_analyze_packet_drops(ethtool_stats, softnet_stats,
                                   duration_secs=1.0):
    total_rx = ethtool_stats.get('rx_packets', 0)

    nic_ring_counters = {
        'rx_missed_errors': 'nic_ring_buffer',
        'rx_no_buffer_count': 'nic_ring_buffer',
        'rx_ring_full': 'nic_ring_buffer',
    }
    nic_physical_counters = {
        'rx_crc_errors': 'nic_physical',
        'rx_length_errors': 'nic_physical',
        'rx_frame_errors': 'nic_physical',
    }
    nic_fifo_counters = {
        'rx_over_errors': 'nic_fifo',
    }

    counter_map = {}
    counter_map.update(nic_ring_counters)
    counter_map.update(nic_physical_counters)
    counter_map.update(nic_fifo_counters)

    drop_points = []
    pipeline_summary = collections.defaultdict(int)
    total_drops = 0

    for counter_name, location in counter_map.items():
        value = ethtool_stats.get(counter_name, 0)
        if value > 0:
            rate = value / duration_secs
            if rate > 1000:
                severity = 'critical'
            elif rate > 10:
                severity = 'warning'
            else:
                severity = 'info'
            drop_points.append({
                'location': location,
                'counter_name': counter_name,
                'value': value,
                'rate_per_sec': round(rate, 2),
                'severity': severity,
            })
            pipeline_summary[location] += value
            total_drops += value

    total_softnet_drops = 0
    total_squeeze = 0
    per_cpu_drops = {}

    for cpu_entry in softnet_stats:
        cpu_id = cpu_entry['cpu_id']
        drops = cpu_entry.get('dropped', 0)
        squeeze = cpu_entry.get('time_squeeze', 0)
        total_softnet_drops += drops
        total_squeeze += squeeze
        per_cpu_drops[cpu_id] = drops + squeeze

    if total_softnet_drops > 0:
        rate = total_softnet_drops / duration_secs
        severity = 'critical' if rate > 1000 else ('warning' if rate > 10 else 'info')
        drop_points.append({
            'location': 'softnet_backlog',
            'counter_name': 'softnet_dropped',
            'value': total_softnet_drops,
            'rate_per_sec': round(rate, 2),
            'severity': severity,
        })
        pipeline_summary['softnet_backlog'] += total_softnet_drops
        total_drops += total_softnet_drops

    if total_squeeze > 0:
        rate = total_squeeze / duration_secs
        severity = 'critical' if rate > 1000 else ('warning' if rate > 10 else 'info')
        drop_points.append({
            'location': 'softnet_squeeze',
            'counter_name': 'softnet_time_squeeze',
            'value': total_squeeze,
            'rate_per_sec': round(rate, 2),
            'severity': severity,
        })
        pipeline_summary['softnet_squeeze'] += total_squeeze

    top_cpu = None
    if per_cpu_drops:
        top_cpu = max(per_cpu_drops, key=per_cpu_drops.get)
        if per_cpu_drops[top_cpu] == 0:
            top_cpu = None

    drop_rate_pct = round((total_drops / total_rx * 100), 4) if total_rx > 0 else 0.0

    recommendations = []
    if pipeline_summary.get('nic_ring_buffer', 0) > 0:
        recommendations.append(
            "Increase NIC ring buffer size with 'ethtool -G <iface> rx <size>'"
        )
        recommendations.append(
            "Consider pinning NIC interrupts to dedicated cores with "
            "irqbalance or manual smp_affinity"
        )
    if pipeline_summary.get('nic_physical', 0) > 0:
        recommendations.append(
            "Check cable integrity, SFP module, and switch port for physical "
            "layer errors"
        )
    if pipeline_summary.get('nic_fifo', 0) > 0:
        recommendations.append(
            "NIC internal FIFO overflow -- consider NIC firmware update or "
            "hardware replacement"
        )
    if pipeline_summary.get('softnet_backlog', 0) > 0:
        recommendations.append(
            "Increase net.core.netdev_budget and netdev_budget_usecs to "
            "allow more NAPI processing per cycle"
        )
        recommendations.append(
            "Increase net.core.netdev_max_backlog to enlarge the per-CPU "
            "input queue"
        )
    if pipeline_summary.get('softnet_squeeze', 0) > 0:
        recommendations.append(
            "CPU cannot finish NAPI poll in time -- increase "
            "net.core.netdev_budget or reduce interrupt coalescing"
        )
    if top_cpu is not None:
        recommendations.append(
            f"CPU {top_cpu} is the most overloaded -- rebalance IRQ "
            f"affinity across cores"
        )

    drop_points.sort(key=lambda d: d['value'], reverse=True)

    return {
        'drop_points': drop_points,
        'total_rx_packets': total_rx,
        'total_drops': total_drops,
        'drop_rate_pct': drop_rate_pct,
        'pipeline_summary': dict(pipeline_summary),
        'top_offending_cpu': top_cpu,
        'recommendations': recommendations,
    }


def _solution_monitor_socket_buffers(socket_entries, warn_threshold_pct=50.0,
                                     critical_threshold_pct=80.0):
    healthy = 0
    warning_count = 0
    critical_count = 0
    flagged = []
    udp_drop_risk = []
    per_process = collections.defaultdict(lambda: {
        'socket_count': 0,
        'max_recv_q_pct': 0.0,
        'total_recv_q_bytes': 0,
    })

    for sock in socket_entries:
        recv_q = sock['recv_q']
        recv_limit = sock['recv_buf_limit']
        send_q = sock['send_q']
        send_limit = sock['send_buf_limit']

        recv_pct = (recv_q / recv_limit * 100) if recv_limit > 0 else 0.0
        send_pct = (send_q / send_limit * 100) if send_limit > 0 else 0.0

        pname = sock.get('process_name', 'unknown')
        ps = per_process[pname]
        ps['socket_count'] += 1
        ps['total_recv_q_bytes'] += recv_q
        ps['max_recv_q_pct'] = max(ps['max_recv_q_pct'], round(recv_pct, 2))

        if recv_pct >= critical_threshold_pct:
            severity = 'critical'
            critical_count += 1
        elif recv_pct >= warn_threshold_pct:
            severity = 'warning'
            warning_count += 1
        else:
            healthy += 1
            severity = None

        if severity is not None:
            protocol = sock['protocol']
            if protocol == 'udp':
                risk = ("UDP socket will silently drop packets once "
                        "recv buffer is full -- no flow control")
            else:
                risk = ("TCP socket will shrink receive window, causing "
                        "sender to back off -- increased latency")

            entry = {
                'local_addr': sock['local_addr'],
                'remote_addr': sock['remote_addr'],
                'protocol': protocol,
                'recv_q': recv_q,
                'recv_buf_limit': recv_limit,
                'recv_q_pct': round(recv_pct, 2),
                'send_q': send_q,
                'send_q_pct': round(send_pct, 2),
                'severity': severity,
                'risk': risk,
                'pid': sock.get('pid', 0),
                'process_name': pname,
            }
            flagged.append(entry)

            if protocol == 'udp' and recv_pct >= 50.0:
                udp_drop_risk.append(entry)

    flagged.sort(key=lambda e: e['recv_q_pct'], reverse=True)
    udp_drop_risk.sort(key=lambda e: e['recv_q_pct'], reverse=True)

    return {
        'total_sockets': len(socket_entries),
        'healthy': healthy,
        'warning': warning_count,
        'critical': critical_count,
        'flagged_sockets': flagged,
        'udp_drop_risk': udp_drop_risk,
        'per_process_summary': {k: dict(v) for k, v in per_process.items()},
    }


def _solution_build_latency_histogram(timestamps_us, bucket_width_us=10,
                                      percentiles=None):
    if percentiles is None:
        percentiles = [50, 90, 95, 99, 99.9, 99.99]

    if not timestamps_us:
        return {
            'count': 0, 'min_us': 0, 'max_us': 0, 'mean_us': 0,
            'median_us': 0, 'stdev_us': 0, 'percentiles': {},
            'histogram': [], 'jitter': {}, 'tail_analysis': {},
            'distribution_shape': 'tight',
        }

    sorted_ts = sorted(timestamps_us)
    n = len(sorted_ts)
    min_val = sorted_ts[0]
    max_val = sorted_ts[-1]
    mean_val = sum(sorted_ts) / n

    if n > 1:
        variance = sum((x - mean_val) ** 2 for x in sorted_ts) / (n - 1)
        stdev_val = math.sqrt(variance)
    else:
        stdev_val = 0.0

    def percentile_value(data, p):
        """Compute the p-th percentile using linear interpolation."""
        if not data:
            return 0.0
        k = (p / 100.0) * (len(data) - 1)
        f = math.floor(k)
        c = math.ceil(k)
        if f == c:
            return data[int(k)]
        return data[f] * (c - k) + data[c] * (k - f)

    pct_results = {}
    for p in percentiles:
        label = f"p{p}" if p == int(p) else f"p{p}"
        pct_results[label] = round(percentile_value(sorted_ts, p), 3)

    median_val = percentile_value(sorted_ts, 50)

    # Build histogram
    bucket_start = (int(min_val) // bucket_width_us) * bucket_width_us
    bucket_end_limit = max_val + bucket_width_us
    bucket_counts = collections.defaultdict(int)
    for val in sorted_ts:
        b = (int(val) // bucket_width_us) * bucket_width_us
        bucket_counts[b] += 1

    histogram = []
    for b_start in sorted(bucket_counts.keys()):
        b_end = b_start + bucket_width_us
        histogram.append((b_start, b_end, bucket_counts[b_start]))

    # Jitter analysis
    diffs = []
    for i in range(1, n):
        diffs.append(abs(sorted_ts[i] - sorted_ts[i - 1]))

    if diffs:
        jitter_mean = sum(diffs) / len(diffs)
        jitter_max = max(diffs)
        if len(diffs) > 1:
            jitter_var = sum((d - jitter_mean) ** 2 for d in diffs) / (len(diffs) - 1)
            jitter_stdev = math.sqrt(jitter_var)
        else:
            jitter_stdev = 0.0
    else:
        jitter_mean = 0.0
        jitter_max = 0.0
        jitter_stdev = 0.0

    jitter = {
        'mean_jitter_us': round(jitter_mean, 3),
        'max_jitter_us': round(jitter_max, 3),
        'jitter_stdev_us': round(jitter_stdev, 3),
    }

    # Tail analysis
    p50_val = percentile_value(sorted_ts, 50)
    p99_val = percentile_value(sorted_ts, 99)
    p999_val = percentile_value(sorted_ts, 99.9)

    tail_ratio = round(p99_val / p50_val, 3) if p50_val > 0 else 0.0

    beyond_p99 = [v for v in sorted_ts if v > p99_val]
    beyond_p99_count = len(beyond_p99)
    beyond_p99_mean = round(sum(beyond_p99) / beyond_p99_count, 3) if beyond_p99 else 0.0

    outliers = [v for v in sorted_ts if v > p999_val]

    tail_analysis = {
        'tail_ratio': tail_ratio,
        'beyond_p99_count': beyond_p99_count,
        'beyond_p99_mean_us': beyond_p99_mean,
        'outlier_timestamps_us': outliers,
    }

    if tail_ratio < 2:
        shape = 'tight'
    elif tail_ratio < 5:
        shape = 'moderate'
    elif tail_ratio < 10:
        shape = 'fat_tail'
    else:
        shape = 'extreme_tail'

    return {
        'count': n,
        'min_us': round(min_val, 3),
        'max_us': round(max_val, 3),
        'mean_us': round(mean_val, 3),
        'median_us': round(median_val, 3),
        'stdev_us': round(stdev_val, 3),
        'percentiles': pct_results,
        'histogram': histogram,
        'jitter': jitter,
        'tail_analysis': tail_analysis,
        'distribution_shape': shape,
    }


class _SolutionNetworkHealthDashboard:
    def __init__(self):
        self.nic_stats = None
        self.ring_current = 0
        self.ring_max = 0
        self.softnet = None
        self.sockets = None
        self.latency = None

    def ingest_nic_stats(self, ethtool_stats, ring_buffer_current,
                         ring_buffer_max):
        self.nic_stats = ethtool_stats
        self.ring_current = ring_buffer_current
        self.ring_max = ring_buffer_max

    def ingest_softnet_stats(self, softnet_stats):
        self.softnet = softnet_stats

    def ingest_socket_stats(self, socket_entries):
        self.sockets = socket_entries

    def ingest_latency_samples(self, timestamps_us):
        self.latency = timestamps_us

    def _score_nic(self):
        """Score NIC health out of 25."""
        if self.nic_stats is None:
            return 25, {}, []

        score = 25.0
        details = {}
        recs = []

        rx_pkts = self.nic_stats.get('rx_packets', 1)
        drop_counters = [
            'rx_missed_errors', 'rx_no_buffer_count', 'rx_ring_full',
            'rx_crc_errors', 'rx_length_errors', 'rx_over_errors',
            'rx_frame_errors',
        ]
        total_errors = sum(self.nic_stats.get(c, 0) for c in drop_counters)
        error_rate = total_errors / rx_pkts if rx_pkts > 0 else 0

        if error_rate > 0.01:
            score -= 15
            recs.append({
                'priority': 'critical', 'component': 'nic',
                'issue': f'NIC error rate {error_rate*100:.3f}% exceeds 1%',
                'action': 'Check ethtool -S output and investigate top error counters',
            })
        elif error_rate > 0.001:
            score -= 8
            recs.append({
                'priority': 'high', 'component': 'nic',
                'issue': f'NIC error rate {error_rate*100:.4f}% elevated',
                'action': 'Monitor trend -- increase ring buffer if rx_missed_errors dominate',
            })
        elif error_rate > 0:
            score -= 3

        ring_usage = (self.ring_current / self.ring_max) if self.ring_max > 0 else 1.0
        if ring_usage < 0.5:
            score -= 5
            recs.append({
                'priority': 'medium', 'component': 'nic',
                'issue': f'Ring buffer only {ring_usage*100:.0f}% of max capacity',
                'action': f'Increase ring buffer from {self.ring_current} to {self.ring_max} with ethtool -G',
            })

        details['error_rate_pct'] = round(error_rate * 100, 4)
        details['ring_buffer_usage_pct'] = round(ring_usage * 100, 1)
        details['total_errors'] = total_errors

        return max(0, round(score)), details, recs

    def _score_cpu(self):
        """Score CPU/softnet health out of 25."""
        if self.softnet is None:
            return 25, {}, []

        score = 25.0
        details = {}
        recs = []

        total_processed = sum(c.get('processed', 0) for c in self.softnet)
        total_dropped = sum(c.get('dropped', 0) for c in self.softnet)
        total_squeeze = sum(c.get('time_squeeze', 0) for c in self.softnet)

        drop_rate = total_dropped / total_processed if total_processed > 0 else 0
        squeeze_rate = total_squeeze / total_processed if total_processed > 0 else 0

        if drop_rate > 0.001:
            score -= 15
            recs.append({
                'priority': 'critical', 'component': 'cpu',
                'issue': f'Softnet drop rate {drop_rate*100:.3f}%',
                'action': 'Increase net.core.netdev_max_backlog and rebalance IRQ affinity',
            })
        elif drop_rate > 0:
            score -= 5

        if squeeze_rate > 0.001:
            score -= 10
            recs.append({
                'priority': 'high', 'component': 'cpu',
                'issue': f'NAPI time_squeeze rate {squeeze_rate*100:.3f}%',
                'action': 'Increase net.core.netdev_budget and netdev_budget_usecs',
            })
        elif squeeze_rate > 0:
            score -= 3

        # Check for imbalanced CPU load
        per_cpu_processed = [c.get('processed', 0) for c in self.softnet]
        if per_cpu_processed and max(per_cpu_processed) > 0:
            avg_load = sum(per_cpu_processed) / len(per_cpu_processed)
            max_load = max(per_cpu_processed)
            imbalance = max_load / avg_load if avg_load > 0 else 1.0
            if imbalance > 3.0:
                score -= 5
                recs.append({
                    'priority': 'medium', 'component': 'cpu',
                    'issue': f'CPU load imbalance ratio {imbalance:.1f}x',
                    'action': 'Configure RSS or RPS to distribute packets across cores',
                })
            details['cpu_imbalance_ratio'] = round(imbalance, 2)

        details['total_processed'] = total_processed
        details['total_dropped'] = total_dropped
        details['total_squeeze'] = total_squeeze

        return max(0, round(score)), details, recs

    def _score_sockets(self):
        """Score socket health out of 25."""
        if self.sockets is None:
            return 25, {}, []

        score = 25.0
        details = {}
        recs = []

        critical_count = 0
        warning_count = 0
        udp_at_risk = 0

        for sock in self.sockets:
            recv_pct = (sock['recv_q'] / sock['recv_buf_limit'] * 100
                        if sock['recv_buf_limit'] > 0 else 0)
            if recv_pct >= 80:
                critical_count += 1
                if sock['protocol'] == 'udp':
                    udp_at_risk += 1
            elif recv_pct >= 50:
                warning_count += 1

        if critical_count > 0:
            score -= min(15, critical_count * 5)
            recs.append({
                'priority': 'critical', 'component': 'socket',
                'issue': f'{critical_count} socket(s) above 80% recv buffer usage',
                'action': 'Application is not reading fast enough -- profile application read path',
            })
        if warning_count > 0:
            score -= min(8, warning_count * 2)
            recs.append({
                'priority': 'high', 'component': 'socket',
                'issue': f'{warning_count} socket(s) above 50% recv buffer usage',
                'action': 'Consider increasing SO_RCVBUF or optimizing application processing',
            })
        if udp_at_risk > 0:
            recs.append({
                'priority': 'critical', 'component': 'socket',
                'issue': f'{udp_at_risk} UDP socket(s) at risk of silent packet loss',
                'action': 'UDP has no flow control -- packets will be dropped without notification',
            })

        details['critical_sockets'] = critical_count
        details['warning_sockets'] = warning_count
        details['udp_drop_risk'] = udp_at_risk

        return max(0, round(score)), details, recs

    def _score_latency(self):
        """Score latency health out of 25."""
        if self.latency is None or len(self.latency) == 0:
            return 25, {}, []

        score = 25.0
        details = {}
        recs = []

        hist = _solution_build_latency_histogram(self.latency)

        p50 = hist['percentiles'].get('p50', 0)
        p99 = hist['percentiles'].get('p99', 0)
        p999 = hist['percentiles'].get('p99.9', 0)
        tail_ratio = hist['tail_analysis']['tail_ratio']

        details['p50_us'] = p50
        details['p99_us'] = p99
        details['p99.9_us'] = p999
        details['tail_ratio'] = tail_ratio
        details['distribution_shape'] = hist['distribution_shape']

        if tail_ratio >= 10:
            score -= 15
            recs.append({
                'priority': 'critical', 'component': 'latency',
                'issue': f'Extreme tail ratio {tail_ratio}x (p99/p50)',
                'action': 'Investigate outliers -- check for GC pauses, context switches, or lock contention',
            })
        elif tail_ratio >= 5:
            score -= 8
            recs.append({
                'priority': 'high', 'component': 'latency',
                'issue': f'Fat tail ratio {tail_ratio}x (p99/p50)',
                'action': 'Profile application hot path and check for intermittent system interference',
            })
        elif tail_ratio >= 2:
            score -= 3

        jitter_stdev = hist['jitter']['jitter_stdev_us']
        if jitter_stdev > p50 * 0.5:
            score -= 5
            recs.append({
                'priority': 'medium', 'component': 'latency',
                'issue': f'High jitter stdev {jitter_stdev:.1f}us relative to p50 {p50:.1f}us',
                'action': 'Reduce jitter sources: disable C-states, set CPU governor to performance, isolate cores',
            })

        return max(0, round(score)), details, recs

    def get_health_report(self):
        nic_score, nic_details, nic_recs = self._score_nic()
        cpu_score, cpu_details, cpu_recs = self._score_cpu()
        sock_score, sock_details, sock_recs = self._score_sockets()
        lat_score, lat_details, lat_recs = self._score_latency()

        overall = nic_score + cpu_score + sock_score + lat_score

        if overall >= 90:
            grade = 'A'
        elif overall >= 75:
            grade = 'B'
        elif overall >= 60:
            grade = 'C'
        elif overall >= 40:
            grade = 'D'
        else:
            grade = 'F'

        all_recs = nic_recs + cpu_recs + sock_recs + lat_recs
        priority_order = {'critical': 0, 'high': 1, 'medium': 2, 'low': 3}
        all_recs.sort(key=lambda r: priority_order.get(r['priority'], 99))

        if overall >= 75:
            status = 'healthy'
        elif overall >= 40:
            status = 'degraded'
        else:
            status = 'critical'

        return {
            'overall_score': overall,
            'grade': grade,
            'component_scores': {
                'nic': {'score': nic_score, 'details': nic_details},
                'cpu': {'score': cpu_score, 'details': cpu_details},
                'socket': {'score': sock_score, 'details': sock_details},
                'latency': {'score': lat_score, 'details': lat_details},
            },
            'recommendations': all_recs,
            'status': status,
        }


# ============================================================================
# Test Harness
# ============================================================================

def run_tests():
    print("=" * 60)
    print("Day 72: Network Monitoring & Debugging -- Tests")
    print("=" * 60)

    # ------------------------------------------------------------------
    # Test Exercise 1: Packet Drop Diagnostic Analyzer
    # ------------------------------------------------------------------
    print("\n[Exercise 1] Packet Drop Diagnostic Analyzer")

    ethtool = {
        'rx_packets': 5_000_000,
        'tx_packets': 1_000_000,
        'rx_bytes': 4_000_000_000,
        'rx_missed_errors': 12500,
        'rx_no_buffer_count': 340,
        'rx_crc_errors': 7,
        'rx_length_errors': 0,
        'rx_over_errors': 0,
        'rx_frame_errors': 0,
        'rx_ring_full': 0,
        'collisions': 0,
    }
    softnet = [
        {'cpu_id': 0, 'processed': 2_000_000, 'dropped': 150, 'time_squeeze': 42},
        {'cpu_id': 1, 'processed': 1_500_000, 'dropped': 0, 'time_squeeze': 5},
        {'cpu_id': 2, 'processed': 1_000_000, 'dropped': 3200, 'time_squeeze': 980},
        {'cpu_id': 3, 'processed': 500_000, 'dropped': 0, 'time_squeeze': 0},
    ]

    result = analyze_packet_drops(ethtool, softnet, duration_secs=10.0)
    if result is None:
        result = _solution_analyze_packet_drops(ethtool, softnet, duration_secs=10.0)
    print(f"  Total RX packets: {result['total_rx_packets']:,}")
    print(f"  Total drops: {result['total_drops']:,}")
    print(f"  Drop rate: {result['drop_rate_pct']}%")
    print(f"  Drop points found: {len(result['drop_points'])}")
    for dp in result['drop_points'][:3]:
        print(f"    {dp['location']}: {dp['counter_name']}="
              f"{dp['value']} ({dp['rate_per_sec']}/s) [{dp['severity']}]")
    print(f"  Top offending CPU: {result['top_offending_cpu']}")
    print(f"  Recommendations: {len(result['recommendations'])}")
    for rec in result['recommendations'][:2]:
        print(f"    - {rec}")

    assert result['total_rx_packets'] == 5_000_000
    assert result['total_drops'] > 0
    assert len(result['drop_points']) > 0
    assert result['top_offending_cpu'] is not None
    assert len(result['recommendations']) > 0
    assert isinstance(result['pipeline_summary'], dict)
    print("  PASSED")

    # ------------------------------------------------------------------
    # Test Exercise 2: Socket Buffer Monitor
    # ------------------------------------------------------------------
    print("\n[Exercise 2] Socket Buffer Monitor")

    sockets = [
        {
            'protocol': 'udp', 'state': 'UNCONN',
            'recv_q': 180_000, 'send_q': 0,
            'local_addr': '10.0.1.5:14310', 'remote_addr': '*:*',
            'recv_buf_limit': 212_992, 'send_buf_limit': 212_992,
            'pid': 1001, 'process_name': 'md_handler',
        },
        {
            'protocol': 'tcp', 'state': 'ESTAB',
            'recv_q': 0, 'send_q': 4096,
            'local_addr': '10.0.1.5:39200', 'remote_addr': '10.0.2.1:9092',
            'recv_buf_limit': 131_072, 'send_buf_limit': 131_072,
            'pid': 1002, 'process_name': 'oms_gateway',
        },
        {
            'protocol': 'udp', 'state': 'UNCONN',
            'recv_q': 50_000, 'send_q': 0,
            'local_addr': '10.0.1.5:14311', 'remote_addr': '*:*',
            'recv_buf_limit': 212_992, 'send_buf_limit': 212_992,
            'pid': 1001, 'process_name': 'md_handler',
        },
        {
            'protocol': 'tcp', 'state': 'ESTAB',
            'recv_q': 120_000, 'send_q': 0,
            'local_addr': '10.0.1.5:42000', 'remote_addr': '10.0.3.1:8080',
            'recv_buf_limit': 131_072, 'send_buf_limit': 131_072,
            'pid': 1003, 'process_name': 'risk_engine',
        },
        {
            'protocol': 'tcp', 'state': 'ESTAB',
            'recv_q': 1024, 'send_q': 512,
            'local_addr': '10.0.1.5:42001', 'remote_addr': '10.0.3.2:8080',
            'recv_buf_limit': 131_072, 'send_buf_limit': 131_072,
            'pid': 1003, 'process_name': 'risk_engine',
        },
    ]

    result = monitor_socket_buffers(sockets)
    if result is None:
        result = _solution_monitor_socket_buffers(sockets)
    print(f"  Total sockets: {result['total_sockets']}")
    print(f"  Healthy: {result['healthy']}, Warning: {result['warning']}, "
          f"Critical: {result['critical']}")
    print(f"  UDP drop risk: {len(result['udp_drop_risk'])} socket(s)")
    for fs in result['flagged_sockets'][:3]:
        print(f"    {fs['protocol']} {fs['local_addr']} -> {fs['remote_addr']}: "
              f"Recv-Q {fs['recv_q_pct']}% [{fs['severity']}]")
    print(f"  Per-process summary:")
    for pname, pdata in result['per_process_summary'].items():
        print(f"    {pname}: {pdata['socket_count']} sockets, "
              f"max recv_q {pdata['max_recv_q_pct']}%")

    assert result['total_sockets'] == 5
    assert result['critical'] >= 1
    assert len(result['flagged_sockets']) >= 2
    assert len(result['udp_drop_risk']) >= 1
    assert 'md_handler' in result['per_process_summary']
    print("  PASSED")

    # ------------------------------------------------------------------
    # Test Exercise 3: Latency Histogram Builder
    # ------------------------------------------------------------------
    print("\n[Exercise 3] Latency Histogram Builder")

    import random
    random.seed(72)
    # Simulate a bimodal latency distribution: mostly fast, some slow
    samples = []
    for _ in range(9000):
        samples.append(random.gauss(15.0, 2.0))   # fast path: ~15us
    for _ in range(900):
        samples.append(random.gauss(45.0, 8.0))   # slow path: ~45us
    for _ in range(100):
        samples.append(random.gauss(200.0, 50.0))  # outliers: ~200us
    samples = [max(1.0, s) for s in samples]  # no negative latencies

    result = build_latency_histogram(samples, bucket_width_us=5)
    if result is None:
        result = _solution_build_latency_histogram(samples, bucket_width_us=5)
    print(f"  Samples: {result['count']}")
    print(f"  Min: {result['min_us']}us, Max: {result['max_us']}us")
    print(f"  Mean: {result['mean_us']}us, Median: {result['median_us']}us")
    print(f"  Stdev: {result['stdev_us']}us")
    print(f"  Percentiles:")
    for label, val in result['percentiles'].items():
        print(f"    {label}: {val}us")
    print(f"  Histogram buckets: {len(result['histogram'])}")
    print(f"  Jitter: mean={result['jitter']['mean_jitter_us']}us, "
          f"max={result['jitter']['max_jitter_us']}us")
    print(f"  Tail ratio (p99/p50): {result['tail_analysis']['tail_ratio']}")
    print(f"  Beyond p99: {result['tail_analysis']['beyond_p99_count']} samples")
    print(f"  Distribution shape: {result['distribution_shape']}")

    assert result['count'] == 10000
    assert result['min_us'] > 0
    assert result['percentiles']['p50'] < result['percentiles']['p99']
    assert result['tail_analysis']['tail_ratio'] > 1.0
    assert len(result['histogram']) > 0
    assert result['distribution_shape'] in ('tight', 'moderate', 'fat_tail', 'extreme_tail')
    print("  PASSED")

    # ------------------------------------------------------------------
    # Test Exercise 4: Network Health Dashboard
    # ------------------------------------------------------------------
    print("\n[Exercise 4] Network Health Dashboard")
    dash = _SolutionNetworkHealthDashboard()
    try:
        student_dash = NetworkHealthDashboard()
        student_dash.ingest_nic_stats(ethtool, ring_buffer_current=512,
                                      ring_buffer_max=4096)
        student_dash.ingest_softnet_stats(softnet)
        student_dash.ingest_socket_stats(sockets)
        student_dash.ingest_latency_samples(samples)
        test_report = student_dash.get_health_report()
        if test_report is not None:
            dash = student_dash
    except Exception:
        pass

    # Feed it the same data from earlier exercises
    if dash.__class__.__name__.startswith('_Solution'):
        dash.ingest_nic_stats(ethtool, ring_buffer_current=512,
                              ring_buffer_max=4096)
        dash.ingest_softnet_stats(softnet)
        dash.ingest_socket_stats(sockets)
        dash.ingest_latency_samples(samples)

    report = dash.get_health_report()
    print(f"  Overall score: {report['overall_score']}/100")
    print(f"  Grade: {report['grade']}")
    print(f"  Status: {report['status']}")
    print(f"  Component scores:")
    for comp, data in report['component_scores'].items():
        print(f"    {comp}: {data['score']}/25")
        if data.get('details'):
            for k, v in list(data['details'].items())[:3]:
                print(f"      {k}: {v}")
    print(f"  Recommendations ({len(report['recommendations'])}):")
    for rec in report['recommendations'][:4]:
        print(f"    [{rec['priority']}] {rec['component']}: {rec['issue']}")
        print(f"      -> {rec['action']}")

    assert 0 <= report['overall_score'] <= 100
    assert report['grade'] in ('A', 'B', 'C', 'D', 'F')
    assert report['status'] in ('healthy', 'degraded', 'critical')
    assert len(report['component_scores']) == 4
    assert len(report['recommendations']) > 0
    for rec in report['recommendations']:
        assert 'priority' in rec
        assert 'component' in rec
        assert 'issue' in rec
        assert 'action' in rec
    print("  PASSED")

    print("\n" + "=" * 60)
    print("All tests passed!")
    print("=" * 60)


if __name__ == "__main__":
    run_tests()
