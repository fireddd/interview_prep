"""
==============================================================================
DAY 60: NETWORK TUNING FOR LOW LATENCY
==============================================================================
Operating Systems Learning Path - Phase 7: Network Stack
Target: HFT Firm Interviews (HRT, Jane Street, Jump Trading, Citadel)

Every microsecond between market data arriving at the NIC and an order leaving
the wire is a competitive disadvantage. Network tuning removes unnecessary
work from the kernel's packet path -- disabling batching, pinning interrupts,
expanding buffers, and bypassing the scheduler wherever possible.

==============================================================================
SECTION 1: SOCKET BUFFER SIZES -- SO_RCVBUF / SO_SNDBUF
==============================================================================

Every socket has kernel-managed receive and send buffers. Overflow means
dropped packets (UDP) or sender throttling (TCP).

    send() -> [ Socket Send Buffer (SO_SNDBUF) ] -> TCP/IP -> NIC TX -> WIRE
    WIRE -> NIC RX -> TCP/IP -> [ Socket Receive Buffer (SO_RCVBUF) ] -> recv()

Key sysctls:
    net.core.rmem_default = 212992      # Default RX buffer (208 KB)
    net.core.rmem_max     = 16777216    # Max RX buffer (16 MB)
    net.core.wmem_default = 212992      # Default TX buffer (208 KB)
    net.core.wmem_max     = 16777216    # Max TX buffer (16 MB)
    net.ipv4.tcp_rmem = 4096 131072 6291456   # min default max (auto-tuning)
    net.ipv4.tcp_wmem = 4096 16384  4194304   # min default max (auto-tuning)

IMPORTANT: setsockopt(SO_RCVBUF, N) -> kernel stores 2*N (sk_buff overhead).
Use SO_RCVBUFFORCE (CAP_NET_ADMIN) to bypass doubling and rmem_max cap.

HFT: Market data UDP -> 4-16 MB RX buffers. Disable tcp_moderate_rcvbuf=0.

==============================================================================
SECTION 2: TCP TUNING -- NAGLE, QUICKACK, REUSE, FIN_TIMEOUT
==============================================================================

TCP_NODELAY (Disable Nagle's Algorithm):
    Nagle batches small writes, waiting for ACK or MSS. Adds up to 40 ms!

    Nagle ON:   send("BUY") -> WAIT for ACK -> send("100") -> [merged] ->wire
    Nagle OFF:  send("BUY") -> wire immediately. send("100") -> wire immediately.

    HFT RULE: ALWAYS set TCP_NODELAY on every trading socket. Period.

TCP_QUICKACK:
    Delayed ACKs wait up to 40 ms to piggyback. TCP_QUICKACK forces immediate
    ACK. Note: not sticky -- re-set after each recv() in hot loops.

tcp_tw_reuse / tcp_fin_timeout:
    net.ipv4.tcp_tw_reuse  = 1    # Reuse TIME_WAIT sockets (saves 60s wait)
    net.ipv4.tcp_fin_timeout = 5  # Reduce FIN_WAIT2 timeout (default 60s)

==============================================================================
SECTION 3: INTERRUPT COALESCING
==============================================================================

Interrupt coalescing batches packet arrivals into a single IRQ, trading
latency for throughput:

    rx-usecs=0:   Pkt1->IRQ  Pkt2->IRQ  Pkt3->IRQ  (1 us latency, 3 IRQs)
    rx-usecs=50:  Pkt1-+ Pkt2-+ Pkt3-+->IRQ         (50 us latency, 1 IRQ)

    ethtool -C eth0 rx-usecs 0 tx-usecs 0 adaptive-rx off   # HFT setting

    rx-usecs | Avg Latency | IRQ Reduction | HFT Use?
    ---------|-------------|---------------|----------
    0        | ~1 us       | 0%            | YES
    50       | ~25 us      | ~80%          | NO
    100      | ~50 us      | ~90%          | NO

==============================================================================
SECTION 4: RSS (RECEIVE SIDE SCALING) AND RPS
==============================================================================

RSS distributes packets across NIC RX queues via hardware hash of 5-tuple:

    Flows A,B,C,D -> [ NIC Toeplitz Hash ] -> RX Q0(CPU0) Q1(CPU1) Q2(CPU2)...

    ethtool -L eth0 combined 8             # Set 8 RX/TX queues
    ethtool -X eth0 equal 4                # Equal distribution across 4 queues
    echo 1 > /proc/irq/XX/smp_affinity     # Pin queue 0 IRQ to CPU 0

RPS: Software RSS for NICs without HW support. RFS: Steers to app's CPU.
HFT: Always prefer HW RSS. Pin trading flow queue to trading app's CPU.

==============================================================================
SECTION 5: KEY SYSCTL PARAMETERS
==============================================================================

    net.core.somaxconn = 65535              # Max listen backlog
    net.core.netdev_budget = 600            # NAPI poll budget (default 300)
    net.ipv4.tcp_timestamps = 0             # DISABLE: saves 12 bytes/segment
    net.ipv4.tcp_window_scaling = 1         # Keep enabled
    net.ipv4.tcp_sack = 1                   # Keep enabled
    net.ipv4.tcp_congestion_control = cubic # Or 'bbr' for WAN

==============================================================================
SECTION 6: RING BUFFER SIZES AND NIC OFFLOAD FEATURES
==============================================================================

    NIC RX FIFO --DMA--> [ RX Ring (sk_buffs) ]   ethtool -G eth0 rx 4096
    NIC TX FIFO <--DMA-- [ TX Ring (sk_buffs) ]   ethtool -G eth0 tx 4096

    HFT: moderate rings (2048-4096). Too large = packets wait in ring.

NIC Offload -- HFT disables all batching offloads:
    TSO (TCP Segmentation Offload): DISABLE -- small msgs, adds code paths
    GRO (Generic Receive Offload):  DISABLE -- merging delays delivery
    LRO (Large Receive Offload):    DISABLE -- same as GRO
    Checksum offload:               KEEP ON -- saves CPU, no latency cost

    ethtool -K eth0 tso off gro off lro off   # Disable batching
    ethtool -K eth0 rx on tx on               # Keep checksums

==============================================================================
SECTION 7: BUSY POLLING
==============================================================================

Traditional:  NIC -> IRQ -> softirq -> scheduler -> context switch -> recv()
Busy poll:    NIC <- poll <- App (spin in recv(), poll NAPI directly)

    net.core.busy_poll = 50       # Busy-poll timeout (us) for epoll/poll
    net.core.busy_read = 50       # Busy-poll timeout (us) for blocking recv
    setsockopt(SO_BUSY_POLL, 50)  # Per-socket setting

    Saves 3-8 us per packet. Burns CPU. Use with isolcpus + nohz_full.

==============================================================================
SECTION 8: THE HFT SYSCTL CHECKLIST
==============================================================================

    # Socket Buffers
    net.core.rmem_max=16777216  net.core.wmem_max=16777216
    # TCP
    net.ipv4.tcp_timestamps=0  net.ipv4.tcp_tw_reuse=1
    net.ipv4.tcp_fin_timeout=5 net.ipv4.tcp_slow_start_after_idle=0
    # Polling
    net.core.busy_poll=50  net.core.busy_read=50  net.core.somaxconn=65535
    # Kernel
    vm.swappiness=0  kernel.numa_balancing=0
    # NIC: ethtool -C rx-usecs 0; -K tso off gro off lro off; -G rx 4096
    # CPU: isolcpus=2-7 nohz_full=2-7 rcu_nocbs=2-7

==============================================================================
SECTION 9: PACKET PATH THROUGH THE KERNEL
==============================================================================

    WIRE -> NIC (DMA to RX ring, raise IRQ)
         -> IRQ handler (ack IRQ, schedule NAPI softirq)
         -> NAPI poll (drain RX ring, alloc sk_buffs, run GRO)
         -> IP layer (validate, route, netfilter)
         -> TCP/UDP (demux by 4-tuple, enqueue to socket buffer, wake process)
         -> Application (recv() copies from kernel buffer)

    Latency breakdown:           Typical      Busy Poll    Kernel Bypass
    DMA + IRQ:                   1-2 us       --           --
    NAPI + IP/TCP:               2-5 us       1-2 us       --
    Copy + context switch:       1-3 us       0.5 us       --
    Total:                       5-10 us      1-3 us       0.5-1 us

==============================================================================
INTERVIEW Q&A
==============================================================================

Q1: Why should TCP_NODELAY always be enabled for HFT trading connections?

A1: Nagle's algorithm batches small writes, waiting up to 40 ms for an ACK or
    MSS. HFT order messages are small (50-200 bytes) and must send immediately.
    40 ms = 40,000 us -- competitors trade ahead of you. TCP_NODELAY disables
    Nagle so every send() pushes a segment to the wire immediately. Pair with
    TCP_QUICKACK to also eliminate delayed ACKs (another 40 ms potential).

Q2: Explain the tradeoff in interrupt coalescing and why HFT disables it.

A2: Coalescing (ethtool -C rx-usecs) groups packet arrivals into a single IRQ.
    Higher values = fewer IRQs but higher per-packet latency (early packets wait
    for the timer). HFT disables it (rx-usecs=0) because every packet is
    latency-critical, and dedicated cores absorb the IRQ cost.

Q3: What is RSS and how do you configure it for optimal latency?

A3: RSS uses a hardware Toeplitz hash of the 5-tuple to distribute packets
    across NIC RX queues, each generating IRQs on a different CPU. Configure:
    (1) ethtool -L for queue count, (2) /proc/irq/N/smp_affinity for pinning,
    (3) ethtool -X for indirection table. For HFT, pin the trading flow's queue
    to the same CPU as the app. Use ethtool -N for flow director rules.

Q4: What happens when the socket receive buffer overflows?

A4: UDP: packets silently dropped (RcvbufErrors in /proc/net/snmp). TCP: zero
    window advertised, sender throttled. Size UDP buffers for peak burst: e.g.,
    200K msgs/sec * 500 bytes * 100ms burst = 10 MB. Set SO_RCVBUF to 5 MB
    (kernel doubles it). Raise rmem_max accordingly. Monitor via ss -u.

Q5: Explain busy polling and when it beats interrupt-driven I/O.

A5: Busy polling (SO_BUSY_POLL) makes recv()/epoll_wait() spin-poll the NAPI
    driver directly, skipping IRQ -> softirq -> scheduler. Saves 3-8 us but
    burns CPU. Preferable when latency > CPU cost, with dedicated/isolated
    cores. Standard in HFT; inappropriate for general web servers.

Q6: Why disable TCP timestamps in HFT?

A6: TCP timestamps add 12 bytes per segment (RTTM + PAWS). On LAN with
    sub-ms RTT, RTTM granularity is unnecessary. PAWS only matters for
    connections transferring >4GB. Disabling saves bandwidth and parsing.

Q7: What is the difference between GRO, LRO, and TSO, and why disable them?

A7: TSO: kernel sends 64KB segments, NIC splits into MSS. GRO: kernel merges
    small segments into large sk_buffs. LRO: hardware GRO on the NIC. All batch
    packets for throughput. HFT disables them because batching delays individual
    packet delivery -- a merged market data update inherits the second packet's
    arrival time as its processing time.

==============================================================================
"""

import os
import sys
import time
import socket
import struct
import platform
import hashlib
import random
import threading
import statistics


# =============================================================================
# DEMO 1: Socket Buffer Size Inspection and Tuning
# =============================================================================

def demo_1():
    """Inspect and tune SO_RCVBUF / SO_SNDBUF on TCP and UDP sockets."""

    print("  Part A: Default socket buffer sizes")
    print("  " + "-" * 54)

    for sock_type_name, sock_type in [("TCP", socket.SOCK_STREAM),
                                       ("UDP", socket.SOCK_DGRAM)]:
        sock = socket.socket(socket.AF_INET, sock_type, 0)
        rcv = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        snd = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        print(f"    {sock_type_name} socket: SO_RCVBUF={rcv:>10,}  SO_SNDBUF={snd:>10,}")
        sock.close()

    print()
    print("  Part B: Setting custom buffer sizes")
    print("  " + "-" * 54)
    desired_sizes = [65536, 262144, 1048576, 4194304]  # 64K, 256K, 1M, 4M
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, 0)

    print(f"    {'Requested':>12s}  {'Actual RCV':>12s}  {'Actual SND':>12s}  {'Ratio':>6s}")
    for desired in desired_sizes:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, desired)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, desired)
        except OSError as e:
            print(f"    {desired:>12,}  Error: {e}")
            continue
        actual_rcv = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        actual_snd = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        ratio = actual_rcv / desired if desired > 0 else 0
        print(f"    {desired:>12,}  {actual_rcv:>12,}  {actual_snd:>12,}  {ratio:>5.1f}x")
    sock.close()

    print()
    print("  Note: Linux doubles the value (ratio ~2.0x) for sk_buff overhead.")

    print()
    print("  Part C: Buffer size limits from the OS")
    print("  " + "-" * 54)
    if platform.system() == "Linux":
        for param in ["net.core.rmem_max", "net.core.wmem_max",
                       "net.core.rmem_default", "net.core.wmem_default"]:
            try:
                path = "/proc/sys/" + param.replace(".", "/")
                with open(path) as f:
                    val = f.read().strip()
                print(f"    {param:<30s} = {int(val):>12,}")
            except (FileNotFoundError, PermissionError):
                print(f"    {param:<30s} = (not readable)")
    elif platform.system() == "Darwin":
        import subprocess
        for param in ["kern.ipc.maxsockbuf", "net.inet.tcp.sendspace",
                       "net.inet.tcp.recvspace", "net.inet.udp.recvspace"]:
            try:
                result = subprocess.run(["sysctl", "-n", param],
                                        capture_output=True, text=True, timeout=5)
                val = result.stdout.strip()
                print(f"    {param:<35s} = {val}")
            except Exception:
                print(f"    {param:<35s} = (not available)")
    else:
        print("    (Buffer limit inspection not implemented for this OS)")


# =============================================================================
# DEMO 2: TCP_NODELAY Effect Measurement
# =============================================================================

def demo_2():
    """Measure the effect of TCP_NODELAY (Nagle's algorithm) on small sends."""

    results = {}

    for nodelay in [False, True]:
        label = "TCP_NODELAY ON" if nodelay else "TCP_NODELAY OFF (Nagle)"

        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        port = server.getsockname()[1]
        server.listen(1)

        latencies = []
        num_messages = 50
        msg_size = 16  # Small message (typical HFT order size)
        server_ready = threading.Event()
        server_done = threading.Event()

        def server_thread(nd=nodelay):
            server_ready.set()
            conn, _ = server.accept()
            if nd:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            for _ in range(num_messages + 5):  # +5 for warmup
                data = conn.recv(msg_size)
                if data:
                    conn.sendall(data)
            conn.close()
            server_done.set()

        t = threading.Thread(target=server_thread, daemon=True)
        t.start()
        server_ready.wait()

        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if nodelay:
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client.connect(("127.0.0.1", port))
        msg = b"X" * msg_size

        # Warm up
        for _ in range(5):
            client.sendall(msg)
            client.recv(msg_size)

        # Measure
        for _ in range(num_messages):
            start = time.perf_counter_ns()
            client.sendall(msg)
            client.recv(msg_size)
            end = time.perf_counter_ns()
            latencies.append(end - start)

        client.close()
        server_done.wait(timeout=5)
        server.close()
        results[label] = latencies

    print("  TCP_NODELAY latency comparison (loopback, 16-byte messages)")
    print("  " + "-" * 58)
    print(f"  {'Setting':<30s}  {'Median':>10s}  {'p99':>10s}  {'Min':>10s}")
    print("  " + "-" * 58)

    for label, latencies in results.items():
        latencies.sort()
        median = statistics.median(latencies)
        p99 = latencies[min(int(len(latencies) * 0.99), len(latencies) - 1)]
        print(f"  {label:<30s}  {median:>10,.0f}  {p99:>10,.0f}  {min(latencies):>10,.0f}")

    print()
    print("  Note: On loopback, Nagle's effect is minimal (ACKs arrive instantly).")
    print("  On real networks with ~100 us RTT, Nagle adds up to 40 ms delay.")

    # Show socket option values
    print()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    print(f"  Default TCP_NODELAY = {sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)}")
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    print(f"  After set TCP_NODELAY = {sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)}")
    if hasattr(socket, "TCP_QUICKACK"):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
        print(f"  TCP_QUICKACK available: Yes (set to {sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK)})")
    else:
        print(f"  TCP_QUICKACK available: No (Linux-only)")
    sock.close()


# =============================================================================
# DEMO 3: System Network Parameter Checker
# =============================================================================

def demo_3():
    """Read key sysctl network tuning parameters (Linux), graceful on macOS."""

    system = platform.system()

    if system == "Linux":
        hft_params = {
            "net.core.rmem_max":              "16777216",
            "net.core.wmem_max":              "16777216",
            "net.core.somaxconn":             "65535",
            "net.core.netdev_budget":         "600",
            "net.core.busy_poll":             "50",
            "net.core.busy_read":             "50",
            "net.ipv4.tcp_timestamps":        "0",
            "net.ipv4.tcp_tw_reuse":          "1",
            "net.ipv4.tcp_fin_timeout":       "5",
            "net.ipv4.tcp_slow_start_after_idle": "0",
        }

        print("  Linux sysctl audit (HFT recommended values)")
        print("  " + "-" * 66)
        print(f"  {'Parameter':<42s}  {'Current':>10s}  {'HFT':>10s}  {'OK?':>4s}")
        print("  " + "-" * 66)

        for param, recommended in hft_params.items():
            try:
                path = "/proc/sys/" + param.replace(".", "/")
                with open(path) as f:
                    current = f.read().strip().split()[0]
                status = "OK" if current == recommended else "TUNE"
                print(f"  {param:<42s}  {current:>10s}  {recommended:>10s}  {status:>4s}")
            except (FileNotFoundError, PermissionError):
                print(f"  {param:<42s}  {'N/A':>10s}  {recommended:>10s}  {'?':>4s}")

    elif system == "Darwin":
        import subprocess
        params = {
            "kern.ipc.maxsockbuf":      "Max socket buffer",
            "net.inet.tcp.sendspace":   "TCP send buffer",
            "net.inet.tcp.recvspace":   "TCP receive buffer",
            "net.inet.tcp.delayed_ack": "Delayed ACK",
            "kern.ipc.somaxconn":       "Max listen backlog",
            "net.inet.udp.recvspace":   "UDP receive buffer",
        }

        print("  macOS network parameters (sysctl)")
        print("  " + "-" * 58)
        print(f"  {'Parameter':<35s}  {'Value':>10s}  {'Description'}")
        print("  " + "-" * 58)

        for param, desc in params.items():
            try:
                result = subprocess.run(["sysctl", "-n", param],
                                        capture_output=True, text=True, timeout=5)
                val = result.stdout.strip() or "N/A"
                print(f"  {param:<35s}  {val:>10s}  {desc}")
            except Exception:
                print(f"  {param:<35s}  {'error':>10s}  {desc}")

        print()
        print("  Note: macOS has limited tuning. Production HFT runs Linux.")
    else:
        print(f"  Platform '{system}' not supported for sysctl inspection.")


# =============================================================================
# DEMO 4: Interrupt Coalescing Simulation
# =============================================================================

def demo_4():
    """Simulate interrupt coalescing to show latency vs throughput tradeoff."""

    print("  Simulating interrupt coalescing with different rx-usecs settings")
    print("  " + "-" * 62)

    random.seed(42)

    # Simulate packets arriving at random intervals (Poisson-like)
    num_packets = 1000
    mean_interval_us = 10  # 100K pps average

    arrivals = []
    t = 0.0
    for _ in range(num_packets):
        t += random.expovariate(1.0 / mean_interval_us)
        arrivals.append(t)

    coalescing_settings = [0, 5, 10, 25, 50, 100]

    print(f"  {num_packets} packets, mean inter-arrival: {mean_interval_us} us\n")
    print(f"  {'rx-usecs':>10s}  {'Avg Lat':>10s}  {'p99 Lat':>10s}"
          f"  {'IRQs':>8s}  {'IRQ Reduction':>14s}")
    print("  " + "-" * 58)

    baseline_irqs = None

    for coal_us in coalescing_settings:
        latencies = []
        num_irqs = 0

        if coal_us == 0:
            # No coalescing: immediate processing
            latencies = [0.5] * num_packets  # ~0.5 us processing overhead
            num_irqs = num_packets
        else:
            # Group packets within coalescing windows
            batch_start = arrivals[0]
            batch = []
            for arr in arrivals:
                if arr - batch_start >= coal_us:
                    num_irqs += 1
                    irq_time = batch_start + coal_us
                    for pkt_time in batch:
                        latencies.append(irq_time - pkt_time + 0.5)
                    batch = [arr]
                    batch_start = arr
                else:
                    batch.append(arr)
            if batch:  # Remaining
                num_irqs += 1
                irq_time = batch_start + coal_us
                for pkt_time in batch:
                    latencies.append(irq_time - pkt_time + 0.5)

        if baseline_irqs is None:
            baseline_irqs = num_irqs

        avg_lat = statistics.mean(latencies)
        latencies.sort()
        p99_lat = latencies[min(int(len(latencies) * 0.99), len(latencies) - 1)]
        irq_pct = (1.0 - num_irqs / baseline_irqs) * 100

        print(f"  {coal_us:>10d}  {avg_lat:>9.2f}u  {p99_lat:>9.2f}u"
              f"  {num_irqs:>8,}  {irq_pct:>13.1f}%")

    print()
    print("  HFT chooses rx-usecs=0: minimum latency, accept higher IRQ cost.")


# =============================================================================
# DEMO 5: RSS/RPS Flow Distribution Simulation
# =============================================================================

def demo_5():
    """Simulate RSS hashing to distribute flows across NIC RX queues."""

    print("  Simulating RSS (Receive Side Scaling) flow distribution")
    print("  " + "-" * 58)

    num_flows = 10000
    random.seed(42)

    # Generate random 5-tuple flows
    flows = []
    for _ in range(num_flows):
        src_ip = f"10.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"
        dst_ip = f"10.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"
        src_port = random.randint(1024, 65535)
        dst_port = random.randint(1, 65535)
        proto = random.choice([6, 17])  # TCP or UDP
        flows.append((src_ip, dst_ip, src_port, dst_port, proto))

    def rss_hash(flow, num_queues):
        """Simplified RSS: hash 5-tuple with SHA-256 (real NICs use Toeplitz)."""
        key = f"{flow[0]}:{flow[1]}:{flow[2]}:{flow[3]}:{flow[4]}"
        h = int(hashlib.sha256(key.encode()).hexdigest(), 16)
        return h % num_queues

    for num_queues in [2, 4, 8]:
        queue_counts = [0] * num_queues
        for flow in flows:
            queue_counts[rss_hash(flow, num_queues)] += 1

        print(f"\n  {num_queues} RX queues, {num_flows:,} flows:")
        max_count = max(queue_counts)
        bar_width = 35
        for i, count in enumerate(queue_counts):
            bar = "#" * int(count / max_count * bar_width)
            pct = count / num_flows * 100
            print(f"    Q{i}: {bar:<{bar_width}s} {count:>5,} ({pct:>5.1f}%)")

        ideal = num_flows / num_queues
        imbalance = max(queue_counts) / ideal - 1.0
        print(f"    Imbalance: {imbalance*100:.1f}%  StdDev: {statistics.stdev(queue_counts):.1f}")

    # Flow consistency check
    print(f"\n  Flow consistency (same flow -> same queue):")
    test_flow = ("10.1.2.3", "10.4.5.6", 12345, 80, 6)
    print(f"    {test_flow[0]}:{test_flow[2]} -> {test_flow[1]}:{test_flow[3]} (TCP)")
    for nq in [2, 4, 8]:
        print(f"      {nq} queues -> Queue {rss_hash(test_flow, nq)}")

    print(f"\n  HFT: Pin trading flow's queue IRQ to same CPU as the app.")
    print(f"  Use ethtool -N for flow director rules to steer specific flows.")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("     DAY 60: NETWORK TUNING FOR LOW LATENCY")
    print("=" * 70)

    print("\n[Demo 1: Socket Buffer Size Inspection and Tuning]")
    demo_1()

    print("\n" + "-" * 70)
    print("\n[Demo 2: TCP_NODELAY Effect Measurement]")
    demo_2()

    print("\n" + "-" * 70)
    print("\n[Demo 3: System Network Parameter Checker]")
    demo_3()

    print("\n" + "-" * 70)
    print("\n[Demo 4: Interrupt Coalescing Simulation]")
    demo_4()

    print("\n" + "-" * 70)
    print("\n[Demo 5: RSS/RPS Flow Distribution Simulation]")
    demo_5()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - TCP_NODELAY: always enable on trading sockets (Nagle adds up to 40 ms)")
    print("  - Socket buffers: size for peak burst, monitor with ss/netstat for drops")
    print("  - Interrupt coalescing OFF (rx-usecs=0): immediate packet delivery")
    print("  - RSS + IRQ pinning: steer flows to the CPU running the trading app")
    print("  - Busy polling: skip IRQ/scheduler, save 3-8 us per packet")
    print("  - Disable GRO/LRO/TSO: prevent batching that hides latency")
    print("  - tcp_timestamps=0: save 12 bytes per segment on LAN connections")
    print("  - Know the HFT sysctl checklist by heart for infrastructure interviews")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "Scaling in the Linux Networking Stack" — RSS, RPS, RFS,
#   XPS and steering flows onto the core running your trading thread.
#   https://docs.kernel.org/networking/scaling.html
# - Erik Rigtorp, "Tips for Using the Sockets API" — TCP_NODELAY,
#   SO_BUSY_POLL, busy-polling, and buffer sizing for low latency.
#   https://rigtorp.se/sockets/
# - Marek Majkowski (Cloudflare), "How to Achieve Low Latency with 10Gbps
#   Ethernet" — interrupt coalescing, IRQ affinity, and NIC-level tuning.
#   https://blog.cloudflare.com/how-to-achieve-low-latency/
# =============================================================================
