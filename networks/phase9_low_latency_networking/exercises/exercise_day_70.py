"""
Exercise -- Day 70: Network Tuning
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_70.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What happens when a socket receive buffer (SO_RCVBUF) is too small
    for incoming data?
    A) The kernel automatically doubles the buffer size
    B) Excess packets are dropped at the socket level
    C) The sender is notified via ICMP to slow down
    D) Data is spilled to disk-backed swap buffers

Q2: Interrupt coalescing reduces CPU overhead by:
    A) Disabling interrupts entirely and using polling
    B) Batching multiple packet arrivals into fewer interrupts
    C) Routing all interrupts to a single CPU core
    D) Converting hardware interrupts to software interrupts

Q3: In RSS (Receive Side Scaling), how are packets distributed across
    CPU cores?
    A) Round-robin across all available cores
    B) Based on a hash of packet header fields (src/dst IP+port)
    C) By the application process CPU affinity
    D) Randomly assigned by the NIC firmware

Q4: What is the primary advantage of SO_BUSY_POLL over traditional
    interrupt-driven packet reception?
    A) It uses less CPU overall
    B) It reduces tail latency by avoiding interrupt scheduling delay
    C) It allows more connections per socket
    D) It enables zero-copy receive

Q5: Which sysctl parameter controls the maximum socket receive buffer
    size that can be set by an application?
    A) net.core.rmem_default
    B) net.core.rmem_max
    C) net.core.netdev_max_backlog
    D) net.ipv4.tcp_rmem

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  When SO_RCVBUF is exhausted, the kernel drops incoming packets
        at the socket layer. For TCP this triggers retransmissions; for
        UDP the data is permanently lost.

Q2 = B  Interrupt coalescing aggregates multiple packet events into a
        single interrupt, reducing context-switch overhead at the cost
        of slightly higher per-packet latency.

Q3 = B  RSS uses a Toeplitz or XOR hash on the 4-tuple (src IP, dst IP,
        src port, dst port) to assign each flow to a specific RX queue
        bound to a CPU core.

Q4 = B  Busy polling spins in the kernel polling the NIC directly,
        eliminating the delay between packet arrival and interrupt
        delivery. This reduces tail latency but consumes more CPU.

Q5 = B  net.core.rmem_max sets the hard ceiling for SO_RCVBUF.
        rmem_default sets the default value; tcp_rmem controls TCP
        autotuning range (min, default, max).
"""

import struct
import math
import time
import random
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Socket Buffer Calculator
# ============================================================================
# Build a calculator that determines optimal socket buffer sizes based on
# bandwidth, RTT, and target throughput. The Bandwidth-Delay Product (BDP)
# determines the minimum buffer needed to keep a link fully utilized.

def calculate_socket_buffers(bandwidth_mbps, rtt_ms, target_utilization=0.95,
                             overhead_factor=1.2):
    """
    Calculate optimal socket buffer sizes.

    Args:
        bandwidth_mbps: Link bandwidth in megabits per second
        rtt_ms: Round-trip time in milliseconds
        target_utilization: Desired link utilization (0.0 to 1.0)
        overhead_factor: Multiplier for protocol overhead (headers, etc.)

    Returns:
        dict with:
            'bdp_bytes': Raw bandwidth-delay product in bytes
            'recommended_rcvbuf': Recommended SO_RCVBUF in bytes
            'recommended_sndbuf': Recommended SO_SNDBUF in bytes
            'rmem_max': Suggested net.core.rmem_max (2x recommended)
            'wmem_max': Suggested net.core.wmem_max (2x recommended)
    """
    # TODO: Implement socket buffer calculator
    # 1. BDP = bandwidth * RTT (convert units: Mbps->bytes/sec, ms->sec)
    # 2. recommended_rcvbuf = BDP * target_utilization * overhead_factor
    # 3. recommended_sndbuf = same as rcvbuf
    # 4. rmem_max / wmem_max = 2 * recommended values
    # 5. Round all values up to nearest page size (4096 bytes)
    pass


# ============================================================================
# Exercise 2: Interrupt Coalescing Simulator
# ============================================================================
# Simulate interrupt coalescing to show the tradeoff between CPU load
# (interrupt count) and added latency.

def simulate_interrupt_coalescing(packet_arrivals_us, coalesce_timeout_us,
                                  max_coalesce_count):
    """
    Simulate NIC interrupt coalescing behavior.

    Args:
        packet_arrivals_us: List of packet arrival times in microseconds
        coalesce_timeout_us: Max time to wait before firing interrupt (us)
        max_coalesce_count: Max packets to coalesce into one interrupt

    Returns:
        dict with:
            'total_packets': Number of packets processed
            'total_interrupts': Number of interrupts generated
            'interrupt_times_us': List of times when interrupts fired
            'avg_added_latency_us': Average extra latency added by coalescing
            'max_added_latency_us': Maximum extra latency from coalescing
            'coalescing_ratio': packets / interrupts
    """
    # TODO: Implement interrupt coalescing simulation
    # For each packet arrival:
    #   - If no coalescing window is open, start one (record first packet time)
    #   - Add packet to current batch
    #   - Fire interrupt if: batch reaches max_coalesce_count OR
    #     time since first packet in batch >= coalesce_timeout_us
    # Track the added latency for each packet (interrupt_time - arrival_time)
    pass


# ============================================================================
# Exercise 3: RSS CPU Assignment
# ============================================================================
# Implement the RSS (Receive Side Scaling) hash-based queue assignment
# that NICs use to distribute flows across CPU cores.

def rss_hash_assignment(flows, num_queues, hash_key=None):
    """
    Assign network flows to RX queues using RSS-style hashing.

    Args:
        flows: List of tuples (src_ip, dst_ip, src_port, dst_port)
                IPs as strings like "10.0.0.1", ports as ints
        num_queues: Number of RX queues (typically matches CPU count)
        hash_key: Optional 40-byte key for Toeplitz hash; if None, use
                  a simple hash

    Returns:
        dict with:
            'assignments': dict mapping queue_id -> list of flow tuples
            'flow_to_queue': dict mapping flow tuple -> queue_id
            'distribution': dict mapping queue_id -> count of flows
            'imbalance_ratio': max_count / avg_count across queues
    """
    # TODO: Implement RSS flow-to-queue assignment
    # 1. For each flow, compute a hash of the 4-tuple
    #    Simple hash: use Python's hash() on the packed 4-tuple bytes,
    #    or struct.pack the IPs (4 bytes each) and ports (2 bytes each)
    #    then sum the bytes as a basic hash
    # 2. Assign to queue: queue_id = hash_value % num_queues
    # 3. Build the result dictionaries
    # 4. Calculate imbalance_ratio = max(distribution) / mean(distribution)
    pass


# ============================================================================
# Exercise 4: Busy Polling vs Interrupt Overhead Model
# ============================================================================
# Model the CPU cost and latency of busy polling vs. interrupt-driven
# packet processing for different traffic patterns.

def model_busy_poll_vs_interrupt(packet_rate_pps, busy_poll_duration_us=50,
                                 interrupt_latency_us=10,
                                 context_switch_us=5,
                                 poll_cycle_ns=100,
                                 observation_window_ms=100):
    """
    Compare busy polling vs interrupt-driven processing.

    Args:
        packet_rate_pps: Packets per second arriving at the NIC
        busy_poll_duration_us: Duration of each busy poll window (us)
        interrupt_latency_us: Hardware interrupt delivery latency (us)
        context_switch_us: Context switch cost per interrupt (us)
        poll_cycle_ns: Time per poll iteration in nanoseconds
        observation_window_ms: Observation window in milliseconds

    Returns:
        dict with:
            'interrupt_mode': {
                'avg_latency_us': average packet processing latency,
                'cpu_overhead_pct': CPU time spent on interrupt handling,
                'total_interrupts': interrupts in the observation window
            },
            'busy_poll_mode': {
                'avg_latency_us': average packet processing latency,
                'cpu_overhead_pct': CPU time spent polling,
                'total_poll_cycles': poll iterations in the window
            },
            'recommendation': 'busy_poll' or 'interrupt' based on which
                              mode is better for this packet rate
    """
    # TODO: Model both modes
    #
    # Interrupt mode:
    #   - Each packet triggers one interrupt (simplified)
    #   - avg_latency = interrupt_latency_us + context_switch_us
    #   - cpu_overhead = total_interrupts * (interrupt_latency_us +
    #     context_switch_us) / observation_window (as percentage)
    #
    # Busy poll mode:
    #   - avg_latency = poll_cycle_ns / 1000 / 2 (avg wait = half a cycle)
    #   - The CPU polls continuously during busy_poll_duration_us windows
    #   - cpu_overhead = fraction of time spent polling
    #   - total_poll_cycles = observation_window / poll_cycle_ns
    #
    # Recommendation: busy_poll if packet_rate > threshold where
    #   interrupt overhead exceeds polling overhead
    pass


# ============================================================================
# Exercise 5: Sysctl Tuning Profile Generator
# ============================================================================
# Generate a set of sysctl recommendations based on system and workload
# parameters.

def generate_tuning_profile(num_cores, ram_gb, nic_speed_gbps,
                            workload_type="latency_sensitive",
                            max_connections=10000):
    """
    Generate network sysctl tuning recommendations.

    Args:
        num_cores: Number of CPU cores
        ram_gb: Total system RAM in GB
        nic_speed_gbps: NIC speed in Gbps (1, 10, 25, 40, 100)
        workload_type: "latency_sensitive", "throughput", or "balanced"
        max_connections: Expected maximum concurrent connections

    Returns:
        dict of sysctl_param -> recommended_value, including:
            'net.core.rmem_max', 'net.core.wmem_max',
            'net.core.rmem_default', 'net.core.wmem_default',
            'net.core.netdev_max_backlog',
            'net.core.somaxconn',
            'net.core.busy_read', 'net.core.busy_poll',
            'net.ipv4.tcp_rmem', 'net.ipv4.tcp_wmem',
            'net.ipv4.tcp_max_syn_backlog'
    """
    # TODO: Implement tuning profile generator
    # Base buffer sizes on NIC speed:
    #   rmem_max / wmem_max: scale with nic_speed (e.g., 16MB for 10G)
    # For latency_sensitive workloads:
    #   - Enable busy polling (busy_read=50, busy_poll=50)
    #   - Smaller buffers, lower backlog
    # For throughput workloads:
    #   - Disable busy polling (busy_read=0, busy_poll=0)
    #   - Larger buffers, higher backlog
    # Scale backlog with num_cores and max_connections
    # tcp_rmem / tcp_wmem: "min default max" string format
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ============================================================================
# Solutions
# ============================================================================

def _solution_calculate_socket_buffers(bandwidth_mbps, rtt_ms,
                                       target_utilization=0.95,
                                       overhead_factor=1.2):
    PAGE_SIZE = 4096
    bandwidth_bytes_per_sec = bandwidth_mbps * 1_000_000 / 8
    rtt_sec = rtt_ms / 1000.0
    bdp_bytes = bandwidth_bytes_per_sec * rtt_sec
    recommended = bdp_bytes * target_utilization * overhead_factor
    recommended = math.ceil(recommended / PAGE_SIZE) * PAGE_SIZE
    rmem_max = math.ceil((recommended * 2) / PAGE_SIZE) * PAGE_SIZE
    return {
        'bdp_bytes': int(bdp_bytes),
        'recommended_rcvbuf': int(recommended),
        'recommended_sndbuf': int(recommended),
        'rmem_max': int(rmem_max),
        'wmem_max': int(rmem_max),
    }


def _solution_simulate_interrupt_coalescing(packet_arrivals_us,
                                            coalesce_timeout_us,
                                            max_coalesce_count):
    arrivals = sorted(packet_arrivals_us)
    interrupts = []
    added_latencies = []
    batch_start = None
    batch_packets = []

    for arrival in arrivals:
        if batch_start is not None and (
            arrival - batch_start >= coalesce_timeout_us
        ):
            int_time = batch_start + coalesce_timeout_us
            interrupts.append(int_time)
            for pkt in batch_packets:
                added_latencies.append(int_time - pkt)
            batch_start = None
            batch_packets = []

        if batch_start is None:
            batch_start = arrival
            batch_packets = [arrival]
        else:
            batch_packets.append(arrival)

        if len(batch_packets) >= max_coalesce_count:
            int_time = arrival
            interrupts.append(int_time)
            for pkt in batch_packets:
                added_latencies.append(int_time - pkt)
            batch_start = None
            batch_packets = []

    if batch_packets:
        int_time = batch_start + coalesce_timeout_us
        interrupts.append(int_time)
        for pkt in batch_packets:
            added_latencies.append(int_time - pkt)

    total_pkts = len(arrivals)
    total_ints = len(interrupts)
    return {
        'total_packets': total_pkts,
        'total_interrupts': total_ints,
        'interrupt_times_us': interrupts,
        'avg_added_latency_us': (sum(added_latencies) / len(added_latencies)
                                 if added_latencies else 0.0),
        'max_added_latency_us': max(added_latencies) if added_latencies else 0.0,
        'coalescing_ratio': total_pkts / total_ints if total_ints > 0 else 0.0,
    }


def _solution_rss_hash_assignment(flows, num_queues, hash_key=None):
    assignments = {q: [] for q in range(num_queues)}
    flow_to_queue = {}

    for flow in flows:
        src_ip, dst_ip, src_port, dst_port = flow
        src_parts = [int(x) for x in src_ip.split('.')]
        dst_parts = [int(x) for x in dst_ip.split('.')]
        packed = struct.pack('!4B4BHH',
                             *src_parts, *dst_parts, src_port, dst_port)
        h = 0
        for b in packed:
            h = (h * 31 + b) & 0xFFFFFFFF
        queue_id = h % num_queues
        assignments[queue_id].append(flow)
        flow_to_queue[flow] = queue_id

    distribution = {q: len(flist) for q, flist in assignments.items()}
    counts = [c for c in distribution.values() if c > 0]
    avg_count = len(flows) / num_queues if num_queues > 0 else 1
    max_count = max(distribution.values()) if distribution else 0
    imbalance = max_count / avg_count if avg_count > 0 else 1.0
    return {
        'assignments': assignments,
        'flow_to_queue': flow_to_queue,
        'distribution': distribution,
        'imbalance_ratio': round(imbalance, 2),
    }


def _solution_model_busy_poll_vs_interrupt(packet_rate_pps,
                                           busy_poll_duration_us=50,
                                           interrupt_latency_us=10,
                                           context_switch_us=5,
                                           poll_cycle_ns=100,
                                           observation_window_ms=100):
    window_us = observation_window_ms * 1000
    window_sec = observation_window_ms / 1000.0
    total_packets = int(packet_rate_pps * window_sec)

    # Interrupt mode
    int_avg_latency = interrupt_latency_us + context_switch_us
    int_total_interrupts = total_packets
    int_cpu_time_us = int_total_interrupts * (interrupt_latency_us +
                                              context_switch_us)
    int_cpu_pct = (int_cpu_time_us / window_us) * 100.0

    # Busy poll mode
    poll_cycle_us = poll_cycle_ns / 1000.0
    bp_avg_latency = poll_cycle_us / 2.0
    total_poll_cycles = int(window_us / poll_cycle_us)
    bp_cpu_pct = min(100.0, (busy_poll_duration_us / busy_poll_duration_us)
                     * 100.0) if busy_poll_duration_us > 0 else 0.0
    # In busy poll mode the CPU is dedicated to polling
    bp_cpu_pct = 100.0  # CPU is fully consumed while busy polling

    recommendation = ('busy_poll' if int_cpu_pct > 30.0 or
                      packet_rate_pps > 100000 else 'interrupt')

    return {
        'interrupt_mode': {
            'avg_latency_us': round(int_avg_latency, 2),
            'cpu_overhead_pct': round(min(int_cpu_pct, 100.0), 2),
            'total_interrupts': int_total_interrupts,
        },
        'busy_poll_mode': {
            'avg_latency_us': round(bp_avg_latency, 4),
            'cpu_overhead_pct': round(bp_cpu_pct, 2),
            'total_poll_cycles': total_poll_cycles,
        },
        'recommendation': recommendation,
    }


def _solution_generate_tuning_profile(num_cores, ram_gb, nic_speed_gbps,
                                      workload_type="latency_sensitive",
                                      max_connections=10000):
    speed_to_buf = {1: 4, 10: 16, 25: 32, 40: 64, 100: 128}
    buf_mb = speed_to_buf.get(nic_speed_gbps, 16)
    buf_bytes = buf_mb * 1024 * 1024

    if workload_type == "latency_sensitive":
        busy_read = 50
        busy_poll = 50
        backlog = max(1000, num_cores * 256)
        default_buf = min(buf_bytes // 4, 4 * 1024 * 1024)
        tcp_min = 4096
        tcp_default = 87380
        tcp_max = buf_bytes // 2
    elif workload_type == "throughput":
        busy_read = 0
        busy_poll = 0
        backlog = max(5000, num_cores * 1024)
        default_buf = buf_bytes // 2
        tcp_min = 4096
        tcp_default = 87380
        tcp_max = buf_bytes
    else:  # balanced
        busy_read = 0
        busy_poll = 0
        backlog = max(2000, num_cores * 512)
        default_buf = buf_bytes // 4
        tcp_min = 4096
        tcp_default = 87380
        tcp_max = buf_bytes // 2

    somaxconn = min(max_connections, 65535)
    syn_backlog = min(max_connections * 2, 65535)

    return {
        'net.core.rmem_max': buf_bytes,
        'net.core.wmem_max': buf_bytes,
        'net.core.rmem_default': default_buf,
        'net.core.wmem_default': default_buf,
        'net.core.netdev_max_backlog': backlog,
        'net.core.somaxconn': somaxconn,
        'net.core.busy_read': busy_read,
        'net.core.busy_poll': busy_poll,
        'net.ipv4.tcp_rmem': f"{tcp_min} {tcp_default} {tcp_max}",
        'net.ipv4.tcp_wmem': f"{tcp_min} {tcp_default} {tcp_max}",
        'net.ipv4.tcp_max_syn_backlog': syn_backlog,
    }


# ============================================================================
# Test Harness
# ============================================================================

def run_tests():
    print("=" * 60)
    print("Day 70: Network Tuning -- Tests")
    print("=" * 60)

    # Test Exercise 1
    print("\n[Exercise 1] Socket Buffer Calculator")
    fn1 = calculate_socket_buffers or _solution_calculate_socket_buffers
    result = fn1(10000, 1.0)  # 10 Gbps, 1ms RTT
    print(f"  10Gbps, 1ms RTT:")
    print(f"    BDP = {result['bdp_bytes']} bytes")
    print(f"    Recommended RCVBUF = {result['recommended_rcvbuf']} bytes")
    print(f"    rmem_max = {result['rmem_max']} bytes")
    assert result['bdp_bytes'] > 0, "BDP should be positive"
    print("  PASSED")

    # Test Exercise 2
    print("\n[Exercise 2] Interrupt Coalescing Simulator")
    fn2 = (simulate_interrupt_coalescing or
           _solution_simulate_interrupt_coalescing)
    arrivals = [i * 10 for i in range(100)]  # packet every 10us
    result = fn2(arrivals, coalesce_timeout_us=50, max_coalesce_count=8)
    print(f"  100 packets, 10us apart, timeout=50us, max_batch=8:")
    print(f"    Interrupts: {result['total_interrupts']}")
    print(f"    Coalescing ratio: {result['coalescing_ratio']:.1f}x")
    print(f"    Avg added latency: {result['avg_added_latency_us']:.1f} us")
    assert result['total_interrupts'] < result['total_packets'], \
        "Coalescing should reduce interrupts"
    print("  PASSED")

    # Test Exercise 3
    print("\n[Exercise 3] RSS CPU Assignment")
    fn3 = rss_hash_assignment or _solution_rss_hash_assignment
    flows = [
        ("10.0.0.1", "192.168.1.1", 12345, 80),
        ("10.0.0.2", "192.168.1.1", 12346, 80),
        ("10.0.0.3", "192.168.1.2", 54321, 443),
        ("10.0.0.1", "192.168.1.1", 12347, 80),
        ("10.0.0.4", "192.168.1.3", 33333, 8080),
        ("10.0.0.5", "192.168.1.4", 44444, 443),
        ("10.0.0.6", "192.168.1.5", 55555, 80),
        ("10.0.0.7", "192.168.1.6", 22222, 443),
    ]
    result = fn3(flows, num_queues=4)
    print(f"  8 flows across 4 queues:")
    print(f"    Distribution: {result['distribution']}")
    print(f"    Imbalance ratio: {result['imbalance_ratio']}")
    assert sum(result['distribution'].values()) == len(flows), \
        "All flows must be assigned"
    print("  PASSED")

    # Test Exercise 4
    print("\n[Exercise 4] Busy Poll vs Interrupt Model")
    fn4 = (model_busy_poll_vs_interrupt or
           _solution_model_busy_poll_vs_interrupt)
    result = fn4(packet_rate_pps=1_000_000)  # 1M pps
    print(f"  1M packets/sec:")
    print(f"    Interrupt avg latency: "
          f"{result['interrupt_mode']['avg_latency_us']} us")
    print(f"    Busy poll avg latency: "
          f"{result['busy_poll_mode']['avg_latency_us']} us")
    print(f"    Interrupt CPU: "
          f"{result['interrupt_mode']['cpu_overhead_pct']}%")
    print(f"    Recommendation: {result['recommendation']}")
    assert result['recommendation'] in ('busy_poll', 'interrupt')
    print("  PASSED")

    # Test Exercise 5
    print("\n[Exercise 5] Sysctl Tuning Profile")
    fn5 = generate_tuning_profile or _solution_generate_tuning_profile
    result = fn5(num_cores=16, ram_gb=64, nic_speed_gbps=10,
                 workload_type="latency_sensitive")
    print(f"  16 cores, 64GB RAM, 10G NIC, latency_sensitive:")
    print(f"    rmem_max = {result['net.core.rmem_max']}")
    print(f"    busy_poll = {result['net.core.busy_poll']}")
    print(f"    tcp_rmem = {result['net.ipv4.tcp_rmem']}")
    assert result['net.core.busy_poll'] > 0, \
        "Busy poll should be enabled for latency-sensitive"
    print("  PASSED")

    print("\n" + "=" * 60)
    print("All tests passed!")
    print("=" * 60)


if __name__ == "__main__":
    run_tests()
