"""
Exercise -- Day 60: Network Tuning
====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_60.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What does SO_BUSY_POLL do on a socket?
    A) It makes the kernel send packets faster by bypassing the
       network queue
    B) It causes the kernel to spin-poll the NIC driver in the
       calling process's context, avoiding the latency of waiting
       for a hardware interrupt and softirq processing
    C) It enables polling mode on the NIC, disabling all interrupts
    D) It busy-waits in userspace until data arrives

Q2: Why does IRQ affinity matter for HFT network processing?
    A) It reduces the number of interrupts the NIC generates
    B) It increases the bandwidth of the NIC
    C) Pinning NIC interrupts to the same core as the application
       thread avoids cross-core cache migration of packet data
       and socket structures, eliminating L3 cache misses
    D) It allows multiple applications to share the same NIC queue

Q3: What does interrupt coalescing (ethtool -C) trade off?
    A) Bandwidth for reliability
    B) Latency for throughput and CPU efficiency -- the NIC delays
       interrupts to batch-notify multiple packets, increasing
       per-packet latency but reducing interrupt overhead
    C) Memory usage for packet loss rate
    D) Security for performance

Q4: Why does NUMA topology matter for network buffer allocation?
    A) NUMA nodes have different clock speeds
    B) NUMA provides hardware encryption for network buffers
    C) Accessing memory on a remote NUMA node adds ~70-100ns per
       access compared to local NUMA, so socket buffers should be
       allocated on the same node as the NIC and processing core
    D) NUMA is only relevant for systems with more than 64 cores

Q5: Which sysctl parameter must be increased to allow applications
    to set large socket receive buffers (e.g., 16MB)?
    A) net.core.somaxconn
    B) net.core.rmem_max
    C) net.ipv4.tcp_rmem
    D) vm.overcommit_memory

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  SO_BUSY_POLL sets a timeout in microseconds during which the
        kernel will spin-poll the NAPI driver context instead of
        sleeping and waiting for an interrupt. This eliminates interrupt
        latency (~5-10us) but burns CPU cycles. For HFT, the CPU cost
        is acceptable because latency reduction is paramount.

Q2 = C  When a NIC interrupt arrives on CPU core 2 but the application
        runs on core 5, the packet data cached on core 2 must migrate
        through L3 to core 5. By pinning the NIC's IRQ to the same core
        as the application (or a hyperthread sibling), packet data stays
        L1/L2 hot. This can save 30-100ns per packet.

Q3 = B  Interrupt coalescing (rx-usecs, rx-frames) tells the NIC to
        wait before raising an interrupt. For example, rx-usecs=50 means
        the NIC waits up to 50us to batch multiple packets into one
        interrupt. This reduces CPU overhead but adds up to 50us of
        latency. HFT systems typically set rx-usecs=0, rx-frames=1
        for immediate notification.

Q4 = C  On a two-socket server, memory attached to CPU0's memory
        controller is "local" to CPU0 and "remote" to CPU1. Each
        remote access traverses the interconnect (QPI/UPI), adding
        ~70-100ns. For a NIC on PCIe bus attached to NUMA node 0,
        the application thread and socket buffers should all live on
        node 0 to avoid this penalty.

Q5 = B  net.core.rmem_max defines the maximum receive buffer size
        (in bytes) that setsockopt(SO_RCVBUF) can set. The default
        is often 212992 (~208KB). For HFT market data with bursts,
        increasing this to 16MB+ prevents packet drops during spikes.
        Similarly, net.core.wmem_max controls the send buffer maximum.
"""

import os
import sys
import time
import socket
import struct
import threading
import statistics
from collections import OrderedDict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: TCP Socket Optimization Checklist
# =============================================================================
def exercise_1():
    """TODO: Create a TCP socket with all HFT-optimal settings.

    Requirements:
    - Create a TCP socket and apply these optimizations:
        * TCP_NODELAY = 1 (disable Nagle's algorithm)
        * TCP_QUICKACK = 1 (disable delayed ACKs) [Linux only]
        * SO_RCVBUF = large value (e.g., 4MB)
        * SO_SNDBUF = large value (e.g., 4MB)
        * SO_REUSEADDR = 1
        * SO_KEEPALIVE = 0 (disable for ultra-low-latency)
        * SO_BUSY_POLL = 50 (microseconds) [Linux only]
        * IP_TOS = 0x10 (IPTOS_LOWDELAY) for QoS marking
    - Read back each setting to verify it was applied
    - Report which settings succeeded and which failed (platform-dependent)
    - Explain why each setting matters for HFT
    """
    pass


# =============================================================================
# EXERCISE 2: Benchmark SO_RCVBUF Impact on Throughput
# =============================================================================
def exercise_2():
    """TODO: Test how receive buffer size affects UDP throughput.

    Requirements:
    - Create a UDP sender/receiver pair on localhost
    - Test with buffer sizes: 8KB, 64KB, 256KB, 1MB, 4MB
    - For each size, send a burst of N packets as fast as possible
    - Measure: packets received, packets dropped, receive throughput
    - The receiver should be slower than the sender to force drops
    - Report a table: buffer_size -> recv_count, drop_count, throughput
    - Demonstrate that larger buffers absorb more bursts
    """
    pass


# =============================================================================
# EXERCISE 3: System Network Tuning Audit
# =============================================================================
def exercise_3():
    """TODO: Read and display all relevant network tuning parameters.

    Requirements:
    - Read and display these categories of parameters:
      1. Socket buffer limits: rmem_max, wmem_max, rmem_default, wmem_default
      2. TCP tuning: tcp_rmem, tcp_wmem, tcp_timestamps, tcp_sack,
         tcp_window_scaling, tcp_fastopen
      3. Network core: netdev_max_backlog, somaxconn, busy_poll, busy_read
      4. Congestion control: available algorithms, current algorithm
    - For each parameter, show: current value, recommended HFT value, status
    - On non-Linux platforms, show platform-appropriate equivalents using
      sysctl or socket queries
    - Mark parameters as OK/WARN/CRITICAL based on HFT best practices
    """
    pass


# =============================================================================
# EXERCISE 4: Simulate Interrupt Coalescing Tradeoff
# =============================================================================
def exercise_4():
    """TODO: Simulate the latency vs throughput tradeoff of interrupt coalescing.

    Requirements:
    - Simulate packet arrivals at a given rate (e.g., 100K packets/sec)
    - Model two strategies:
        a) No coalescing: process each packet immediately (1 interrupt per packet)
        b) Coalescing: batch packets for N microseconds, then process all at once
    - For each strategy, measure:
        * Per-packet processing latency (time from arrival to processing)
        * Total interrupts generated
        * CPU efficiency (useful work / total cycles including interrupt overhead)
    - Test coalescing windows: 0us, 10us, 50us, 100us, 500us
    - Report the tradeoff table showing latency vs interrupt count
    """
    pass


# =============================================================================
# EXERCISE 5: Network Performance Profiler
# =============================================================================
def exercise_5():
    """TODO: Build a network performance profiler.

    Requirements:
    - Measure and report:
        1. Socket creation latency (TCP and UDP)
        2. Socket option setting overhead
        3. localhost UDP send/recv round-trip latency
        4. localhost TCP connect/send/recv latency
        5. Effective buffer utilization under burst load
    - Run each measurement multiple times for statistical significance
    - Report: min, median, p95, p99, max for each metric
    - Compare TCP vs UDP performance characteristics
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================

def solution_1():
    """TCP socket optimization checklist for HFT."""

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Define all optimizations with explanations
    optimizations = [
        {
            "name": "TCP_NODELAY",
            "level": socket.IPPROTO_TCP,
            "option": socket.TCP_NODELAY,
            "value": 1,
            "why": "Disables Nagle algorithm -- sends packets immediately "
                   "instead of buffering small writes. Critical for HFT where "
                   "every microsecond counts.",
        },
        {
            "name": "SO_REUSEADDR",
            "level": socket.SOL_SOCKET,
            "option": socket.SO_REUSEADDR,
            "value": 1,
            "why": "Allows immediate rebind after process restart. Avoids "
                   "TIME_WAIT blocking during failover.",
        },
        {
            "name": "SO_RCVBUF (4MB)",
            "level": socket.SOL_SOCKET,
            "option": socket.SO_RCVBUF,
            "value": 4 * 1024 * 1024,
            "why": "Large receive buffer absorbs market data bursts without "
                   "drops. Kernel may cap at rmem_max.",
        },
        {
            "name": "SO_SNDBUF (4MB)",
            "level": socket.SOL_SOCKET,
            "option": socket.SO_SNDBUF,
            "value": 4 * 1024 * 1024,
            "why": "Large send buffer prevents blocking on write() during "
                   "order submission bursts.",
        },
        {
            "name": "SO_KEEPALIVE (off)",
            "level": socket.SOL_SOCKET,
            "option": socket.SO_KEEPALIVE,
            "value": 0,
            "why": "Disable keepalive probes to eliminate unnecessary packets. "
                   "HFT apps have their own heartbeat mechanisms.",
        },
    ]

    # Platform-specific options
    if hasattr(socket, "TCP_QUICKACK"):
        optimizations.append({
            "name": "TCP_QUICKACK",
            "level": socket.IPPROTO_TCP,
            "option": socket.TCP_QUICKACK,
            "value": 1,
            "why": "Disables delayed ACKs (40ms Nagle-like delay on ACKs). "
                   "Must be re-set after each recv() on Linux.",
        })

    SO_BUSY_POLL = getattr(socket, "SO_BUSY_POLL", None)
    if SO_BUSY_POLL is None and sys.platform.startswith("linux"):
        SO_BUSY_POLL = 46
    if SO_BUSY_POLL is not None:
        optimizations.append({
            "name": "SO_BUSY_POLL (50us)",
            "level": socket.SOL_SOCKET,
            "option": SO_BUSY_POLL,
            "value": 50,
            "why": "Kernel spin-polls NIC for 50us before sleeping. Eliminates "
                   "interrupt wakeup latency (~5-10us) at the cost of CPU.",
        })

    # IP_TOS for QoS
    optimizations.append({
        "name": "IP_TOS (LOWDELAY)",
        "level": socket.IPPROTO_IP,
        "option": socket.IP_TOS,
        "value": 0x10,  # IPTOS_LOWDELAY
        "why": "Marks packets with low-delay DSCP so switches/routers "
               "prioritize them in QoS-enabled networks.",
    })

    # Apply and verify each optimization
    print(f"  {'Setting':<25} {'Requested':>10} {'Actual':>10} {'Status':<8} Why")
    print(f"  {'-'*25} {'-'*10} {'-'*10} {'-'*8} {'-'*40}")

    results = {"OK": 0, "WARN": 0, "FAIL": 0}

    for opt in optimizations:
        try:
            sock.setsockopt(opt["level"], opt["option"], opt["value"])
            actual = sock.getsockopt(opt["level"], opt["option"])

            # For buffer sizes, kernel may double or cap the value
            if "BUF" in opt["name"]:
                ratio = actual / opt["value"] if opt["value"] else 0
                if ratio >= 0.5:
                    status = "OK"
                else:
                    status = "WARN"
            elif opt["value"] in (0, 1):
                # Boolean options: getsockopt may return 4 on macOS
                status = "OK" if bool(actual) == bool(opt["value"]) else "WARN"
            elif actual == opt["value"]:
                status = "OK"
            else:
                status = "WARN"

            actual_display = actual
            if "BUF" in opt["name"]:
                actual_display = f"{actual // 1024}KB"
                requested_display = f"{opt['value'] // 1024}KB"
            else:
                requested_display = str(opt["value"])
                actual_display = str(actual)

            results[status] += 1
            print(f"  {opt['name']:<25} {requested_display:>10} {actual_display:>10} "
                  f"{status:<8} {opt['why'][:50]}")

        except (OSError, AttributeError) as e:
            results["FAIL"] += 1
            err_short = str(e)[:30]
            print(f"  {opt['name']:<25} {opt['value']:>10} {'N/A':>10} "
                  f"{'FAIL':<8} {err_short}")

    sock.close()

    print(f"\n  Summary: {results['OK']} OK, {results['WARN']} WARN, "
          f"{results['FAIL']} FAIL")
    print(f"\n  [Note] Buffer sizes are often doubled by the kernel (overhead")
    print(f"  accounting). On Linux, increase net.core.rmem_max and wmem_max")
    print(f"  via sysctl before requesting large buffers.")


def solution_2():
    """Benchmark SO_RCVBUF impact on UDP burst absorption."""
    HOST = "127.0.0.1"
    PACKET_SIZE = 512
    BURST_COUNT = 5000
    BUFFER_SIZES = [8192, 65536, 262144, 1048576, 4194304]

    print(f"  UDP burst test: {BURST_COUNT} packets x {PACKET_SIZE} bytes\n")
    print(f"  {'RcvBuf':>12} {'Requested':>12} {'Actual':>12} {'Received':>10} "
          f"{'Dropped':>10} {'Drop%':>8}")
    print(f"  {'-'*12} {'-'*12} {'-'*12} {'-'*10} {'-'*10} {'-'*8}")

    for buf_size in BUFFER_SIZES:
        # Create receiver
        recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        # Set buffer size before bind
        try:
            recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, buf_size)
        except OSError:
            pass
        actual_buf = recv_sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)

        recv_sock.bind((HOST, 0))
        port = recv_sock.getsockname()[1]
        recv_sock.setblocking(False)

        # Create sender
        send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        payload = b"X" * PACKET_SIZE

        # Blast all packets as fast as possible
        sent = 0
        for _ in range(BURST_COUNT):
            try:
                send_sock.sendto(payload, (HOST, port))
                sent += 1
            except OSError:
                break

        # Small delay to let kernel finish queuing
        time.sleep(0.05)

        # Drain receiver
        received = 0
        while True:
            try:
                data, addr = recv_sock.recvfrom(PACKET_SIZE + 64)
                received += 1
            except BlockingIOError:
                break

        dropped = sent - received
        drop_pct = (dropped / sent * 100) if sent > 0 else 0

        buf_label = f"{buf_size // 1024}KB"
        actual_label = f"{actual_buf // 1024}KB"

        print(f"  {buf_label:>12} {buf_label:>12} {actual_label:>12} "
              f"{received:>10} {dropped:>10} {drop_pct:>7.1f}%")

        send_sock.close()
        recv_sock.close()

    print(f"\n  [HFT note] Market data feeds can burst at millions of packets/sec.")
    print(f"  Large receive buffers (16MB+) absorb microsecond-level bursts.")
    print(f"  Set net.core.rmem_max >= desired SO_RCVBUF via sysctl.")


def solution_3():
    """System network tuning audit."""

    # Define parameters with recommended HFT values
    params = OrderedDict()

    if sys.platform.startswith("linux"):
        params["net.core.rmem_max"] = {
            "path": "/proc/sys/net/core/rmem_max",
            "recommended": 16777216,
            "unit": "bytes",
            "critical": True,
        }
        params["net.core.wmem_max"] = {
            "path": "/proc/sys/net/core/wmem_max",
            "recommended": 16777216,
            "unit": "bytes",
            "critical": True,
        }
        params["net.core.rmem_default"] = {
            "path": "/proc/sys/net/core/rmem_default",
            "recommended": 262144,
            "unit": "bytes",
            "critical": False,
        }
        params["net.core.wmem_default"] = {
            "path": "/proc/sys/net/core/wmem_default",
            "recommended": 262144,
            "unit": "bytes",
            "critical": False,
        }
        params["net.core.netdev_max_backlog"] = {
            "path": "/proc/sys/net/core/netdev_max_backlog",
            "recommended": 50000,
            "unit": "packets",
            "critical": True,
        }
        params["net.core.somaxconn"] = {
            "path": "/proc/sys/net/core/somaxconn",
            "recommended": 4096,
            "unit": "connections",
            "critical": False,
        }
        params["net.core.busy_poll"] = {
            "path": "/proc/sys/net/core/busy_poll",
            "recommended": 50,
            "unit": "usec",
            "critical": True,
        }
        params["net.core.busy_read"] = {
            "path": "/proc/sys/net/core/busy_read",
            "recommended": 50,
            "unit": "usec",
            "critical": True,
        }
        params["net.ipv4.tcp_timestamps"] = {
            "path": "/proc/sys/net/ipv4/tcp_timestamps",
            "recommended": 0,
            "unit": "bool",
            "critical": False,
        }
        params["net.ipv4.tcp_sack"] = {
            "path": "/proc/sys/net/ipv4/tcp_sack",
            "recommended": 1,
            "unit": "bool",
            "critical": False,
        }
        params["net.ipv4.tcp_window_scaling"] = {
            "path": "/proc/sys/net/ipv4/tcp_window_scaling",
            "recommended": 1,
            "unit": "bool",
            "critical": False,
        }

    # Attempt to read parameters
    print(f"  Network Tuning Audit ({sys.platform})\n")

    if sys.platform.startswith("linux"):
        print(f"  {'Parameter':<40} {'Current':>12} {'Recommended':>12} {'Status':<8}")
        print(f"  {'-'*40} {'-'*12} {'-'*12} {'-'*8}")

        for name, info in params.items():
            try:
                with open(info["path"], "r") as f:
                    raw = f.read().strip()
                    # For multi-value params like tcp_rmem, show first/last
                    if "\t" in raw:
                        current = raw.replace("\t", " / ")
                    else:
                        current = int(raw)
            except (FileNotFoundError, PermissionError, ValueError):
                current = "N/A"

            if isinstance(current, int):
                rec = info["recommended"]
                if info["unit"] == "bool":
                    status = "OK" if current == rec else "WARN"
                elif rec > 0 and current >= rec:
                    status = "OK"
                elif rec > 0 and current >= rec * 0.5:
                    status = "WARN"
                else:
                    status = "CRIT" if info["critical"] else "WARN"

                if isinstance(current, int) and current > 9999:
                    curr_display = f"{current:,}"
                else:
                    curr_display = str(current)
                rec_display = f"{rec:,}" if rec > 9999 else str(rec)
            else:
                status = "N/A"
                curr_display = str(current)[:12]
                rec_display = str(info["recommended"])

            print(f"  {name:<40} {curr_display:>12} {rec_display:>12} {status:<8}")

    else:
        # macOS / other platforms: query via socket API
        print(f"  (Non-Linux platform -- querying via socket API)\n")

        # Query default socket buffer sizes
        test_tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        test_udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        socket_params = [
            ("TCP SO_RCVBUF default", test_tcp, socket.SO_RCVBUF, 4194304),
            ("TCP SO_SNDBUF default", test_tcp, socket.SO_SNDBUF, 4194304),
            ("UDP SO_RCVBUF default", test_udp, socket.SO_RCVBUF, 4194304),
            ("UDP SO_SNDBUF default", test_udp, socket.SO_SNDBUF, 4194304),
        ]

        print(f"  {'Parameter':<30} {'Default':>12} {'Recommended':>12} {'Status':<8}")
        print(f"  {'-'*30} {'-'*12} {'-'*12} {'-'*8}")

        for name, s, opt, rec in socket_params:
            try:
                val = s.getsockopt(socket.SOL_SOCKET, opt)
                status = "OK" if val >= rec else "WARN"
                val_disp = f"{val:,}"
                rec_disp = f"{rec:,}"
                print(f"  {name:<30} {val_disp:>12} {rec_disp:>12} {status:<8}")
            except OSError:
                print(f"  {name:<30} {'N/A':>12} {rec:>12} {'FAIL':<8}")

        # Check TCP_NODELAY default
        try:
            nodelay = test_tcp.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
            print(f"  {'TCP_NODELAY default':<30} {nodelay:>12} {1:>12} "
                  f"{'OK' if nodelay == 1 else 'WARN':<8}")
        except OSError:
            pass

        # Try to get max buffer sizes via sysctl on macOS
        try:
            import subprocess
            sysctl_params = [
                ("kern.ipc.maxsockbuf", 16777216),
                ("net.inet.tcp.sendspace", 1048576),
                ("net.inet.tcp.recvspace", 1048576),
                ("net.inet.udp.maxdgram", 65535),
                ("net.inet.tcp.delayed_ack", 0),
            ]
            print(f"\n  {'sysctl parameter':<35} {'Current':>12} {'Recommended':>12} {'Status':<8}")
            print(f"  {'-'*35} {'-'*12} {'-'*12} {'-'*8}")

            for param, rec in sysctl_params:
                try:
                    result = subprocess.run(
                        ["sysctl", "-n", param],
                        capture_output=True, text=True, timeout=2
                    )
                    if result.returncode == 0:
                        val = int(result.stdout.strip())
                        status = "OK" if val >= rec else "WARN"
                        print(f"  {param:<35} {val:>12,} {rec:>12,} {status:<8}")
                except (subprocess.TimeoutExpired, ValueError, FileNotFoundError):
                    pass
        except ImportError:
            pass

        test_tcp.close()
        test_udp.close()

    print(f"\n  [HFT checklist]")
    print(f"  - net.core.rmem_max >= 16MB for market data burst absorption")
    print(f"  - net.core.busy_poll = 50 for spin-polling (trades CPU for latency)")
    print(f"  - tcp_timestamps = 0 saves ~12 bytes per TCP segment")
    print(f"  - netdev_max_backlog >= 50000 to handle packet bursts")
    print(f"  - Disable interrupt coalescing: ethtool -C eth0 rx-usecs 0")


def solution_4():
    """Simulate interrupt coalescing tradeoff."""
    import random

    PACKET_RATE = 100_000  # packets per second
    DURATION_US = 10_000   # simulate 10ms of traffic
    INTERRUPT_COST_NS = 2000  # context switch cost per interrupt
    PROCESS_COST_NS = 100    # per-packet processing cost

    # Generate packet arrival times (Poisson-like)
    random.seed(42)
    inter_arrival_us = 1_000_000.0 / PACKET_RATE  # 10us at 100K pps
    arrivals = []
    t = 0.0
    while t < DURATION_US:
        t += random.expovariate(1.0 / inter_arrival_us)
        if t < DURATION_US:
            arrivals.append(t)

    total_packets = len(arrivals)
    print(f"  Simulated {total_packets} packets over {DURATION_US}us "
          f"({PACKET_RATE/1000:.0f}K pps)\n")

    coalescing_windows = [0, 10, 50, 100, 500]

    print(f"  {'Window':>8} {'Interrupts':>12} {'Avg Lat':>10} {'P99 Lat':>10} "
          f"{'CPU Util':>10} {'Intr/ms':>10}")
    print(f"  {'-'*8} {'-'*12} {'-'*10} {'-'*10} {'-'*10} {'-'*10}")

    for window_us in coalescing_windows:
        interrupts = 0
        latencies = []
        total_interrupt_cost_ns = 0

        if window_us == 0:
            # No coalescing: one interrupt per packet
            for arrival in arrivals:
                interrupts += 1
                # Latency = interrupt overhead + processing
                lat = INTERRUPT_COST_NS + PROCESS_COST_NS
                latencies.append(lat)
                total_interrupt_cost_ns += INTERRUPT_COST_NS
        else:
            # Coalescing: batch packets within the window
            i = 0
            while i < total_packets:
                # This interrupt fires at arrival[i] + window
                window_end = arrivals[i] + window_us
                batch_start = i

                # Collect all packets that arrive within this window
                while i < total_packets and arrivals[i] < window_end:
                    i += 1

                batch_size = i - batch_start
                interrupts += 1
                total_interrupt_cost_ns += INTERRUPT_COST_NS

                # Each packet in the batch has latency =
                # (time waiting in window) + interrupt + processing
                for j in range(batch_start, batch_start + batch_size):
                    wait_ns = (window_end - arrivals[j]) * 1000  # us to ns
                    lat = wait_ns + INTERRUPT_COST_NS + PROCESS_COST_NS
                    latencies.append(lat)

        avg_lat = statistics.mean(latencies)
        p99_idx = int(len(latencies) * 0.99)
        p99_lat = sorted(latencies)[p99_idx] if latencies else 0

        # CPU utilization: interrupt cost + processing cost / total time
        total_process_ns = total_packets * PROCESS_COST_NS
        total_time_ns = DURATION_US * 1000
        cpu_util = (total_interrupt_cost_ns + total_process_ns) / total_time_ns * 100

        intr_per_ms = interrupts / (DURATION_US / 1000)

        window_label = f"{window_us}us" if window_us > 0 else "OFF"
        print(f"  {window_label:>8} {interrupts:>12,} {avg_lat:>9.0f}ns "
              f"{p99_lat:>9.0f}ns {cpu_util:>9.1f}% {intr_per_ms:>9.0f}")

    print(f"\n  [HFT configuration]")
    print(f"  Interrupt coalescing OFF (rx-usecs=0, rx-frames=1):")
    print(f"    ethtool -C eth0 rx-usecs 0 rx-frames 1 tx-usecs 0 tx-frames 1")
    print(f"  This minimizes per-packet latency at the cost of higher CPU and")
    print(f"  more interrupts. Combined with IRQ affinity and busy polling,")
    print(f"  this achieves the lowest possible NIC-to-application latency.")


def solution_5():
    """Network performance profiler."""
    import select

    ITERATIONS = 200
    HOST = "127.0.0.1"

    all_results = OrderedDict()

    # --- 1. Socket creation latency ---
    tcp_create_ns = []
    udp_create_ns = []
    for _ in range(ITERATIONS):
        t0 = time.perf_counter_ns()
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        t1 = time.perf_counter_ns()
        tcp_create_ns.append(t1 - t0)
        s.close()

        t0 = time.perf_counter_ns()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        t1 = time.perf_counter_ns()
        udp_create_ns.append(t1 - t0)
        s.close()

    all_results["TCP socket create"] = tcp_create_ns
    all_results["UDP socket create"] = udp_create_ns

    # --- 2. Socket option overhead ---
    setsockopt_ns = []
    for _ in range(ITERATIONS):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        t0 = time.perf_counter_ns()
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1048576)
        t1 = time.perf_counter_ns()
        setsockopt_ns.append(t1 - t0)
        s.close()

    all_results["3x setsockopt calls"] = setsockopt_ns

    # --- 3. UDP localhost round-trip ---
    udp_rtt_ns = []
    recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    recv_sock.bind((HOST, 0))
    udp_port = recv_sock.getsockname()[1]
    recv_sock.settimeout(1.0)
    send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    # Echo thread for UDP
    udp_running = True

    def udp_echo():
        while udp_running:
            try:
                data, addr = recv_sock.recvfrom(256)
                recv_sock.sendto(data, addr)
            except socket.timeout:
                continue
            except OSError:
                break

    echo_thread = threading.Thread(target=udp_echo, daemon=True)
    echo_thread.start()

    client_udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client_udp.settimeout(1.0)

    for _ in range(ITERATIONS):
        msg = b"ping"
        t0 = time.perf_counter_ns()
        client_udp.sendto(msg, (HOST, udp_port))
        try:
            data, addr = client_udp.recvfrom(256)
            t1 = time.perf_counter_ns()
            udp_rtt_ns.append(t1 - t0)
        except socket.timeout:
            pass

    udp_running = False
    client_udp.close()
    send_sock.close()
    # Wake up the echo thread so it can exit
    try:
        wake = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        wake.sendto(b"", (HOST, udp_port))
        wake.close()
    except OSError:
        pass
    echo_thread.join(timeout=1)
    recv_sock.close()

    if udp_rtt_ns:
        all_results["UDP localhost RTT"] = udp_rtt_ns

    # --- 4. TCP localhost connect + send/recv ---
    tcp_rtt_ns = []

    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((HOST, 0))
    tcp_port = server_sock.getsockname()[1]
    server_sock.listen(16)
    server_sock.settimeout(2.0)

    tcp_running = True

    def tcp_echo():
        while tcp_running:
            try:
                conn, addr = server_sock.accept()
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                data = conn.recv(256)
                if data:
                    conn.sendall(data)
                conn.close()
            except socket.timeout:
                continue
            except OSError:
                break

    tcp_thread = threading.Thread(target=tcp_echo, daemon=True)
    tcp_thread.start()

    tcp_connect_ns = []
    for _ in range(min(ITERATIONS, 100)):  # fewer iterations for TCP (has connect overhead)
        t0 = time.perf_counter_ns()
        client_tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client_tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            client_tcp.connect((HOST, tcp_port))
            t_connect = time.perf_counter_ns()
            tcp_connect_ns.append(t_connect - t0)

            client_tcp.sendall(b"ping")
            client_tcp.settimeout(1.0)
            data = client_tcp.recv(256)
            t1 = time.perf_counter_ns()
            if data:
                tcp_rtt_ns.append(t1 - t0)
        except (socket.timeout, ConnectionRefusedError, OSError):
            pass
        finally:
            client_tcp.close()

    tcp_running = False
    # Wake server to unblock accept()
    try:
        wake = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        wake.settimeout(0.5)
        wake.connect((HOST, tcp_port))
        wake.close()
    except OSError:
        pass
    tcp_thread.join(timeout=2)
    server_sock.close()

    if tcp_connect_ns:
        all_results["TCP connect (localhost)"] = tcp_connect_ns
    if tcp_rtt_ns:
        all_results["TCP connect+send+recv"] = tcp_rtt_ns

    # --- Report ---
    def fmt_ns(val):
        if val >= 1_000_000:
            return f"{val/1_000_000:.2f}ms"
        elif val >= 1_000:
            return f"{val/1_000:.1f}us"
        else:
            return f"{val:.0f}ns"

    print(f"  Network Performance Profile ({sys.platform})\n")
    print(f"  {'Metric':<28} {'Min':>10} {'Median':>10} {'P95':>10} "
          f"{'P99':>10} {'Max':>10} {'N':>5}")
    print(f"  {'-'*28} {'-'*10} {'-'*10} {'-'*10} {'-'*10} {'-'*10} {'-'*5}")

    for name, data in all_results.items():
        if not data:
            continue
        s = sorted(data)
        n = len(s)
        mn = s[0]
        med = s[n // 2]
        p95 = s[int(n * 0.95)]
        p99 = s[int(n * 0.99)]
        mx = s[-1]
        print(f"  {name:<28} {fmt_ns(mn):>10} {fmt_ns(med):>10} "
              f"{fmt_ns(p95):>10} {fmt_ns(p99):>10} {fmt_ns(mx):>10} {n:>5}")

    # Summary comparison
    if udp_rtt_ns and tcp_rtt_ns:
        udp_med = sorted(udp_rtt_ns)[len(udp_rtt_ns) // 2]
        tcp_med = sorted(tcp_rtt_ns)[len(tcp_rtt_ns) // 2]
        ratio = tcp_med / udp_med if udp_med > 0 else 0
        print(f"\n  TCP/UDP median RTT ratio: {ratio:.1f}x (TCP is slower due to")
        print(f"  three-way handshake + Nagle/delayed-ACK interactions)")

    print(f"\n  [HFT note] Kernel bypass (DPDK, AF_XDP) eliminates ~10-50us of")
    print(f"  syscall and kernel stack overhead visible in these measurements.")
    print(f"  For sub-microsecond latency, userspace networking is mandatory.")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 60: NETWORK TUNING")
    print("=" * 60)

    print("\n--- Solution 1: TCP Socket Optimization Checklist ---")
    solution_1()

    print("\n--- Solution 2: SO_RCVBUF Impact on UDP Throughput ---")
    solution_2()

    print("\n--- Solution 3: System Network Tuning Audit ---")
    solution_3()

    print("\n--- Solution 4: Interrupt Coalescing Tradeoff ---")
    solution_4()

    print("\n--- Solution 5: Network Performance Profiler ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
