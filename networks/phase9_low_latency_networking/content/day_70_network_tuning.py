"""
Day 70: Network Tuning for Low Latency
=======================================

Topics Covered:
    1. Socket Buffer Tuning (SO_RCVBUF, SO_SNDBUF, tcp_rmem, tcp_wmem)
    2. Interrupt Coalescing (rx-usecs, tx-usecs, adaptive coalescing)
    3. RSS / RPS / RFS (Receive Side Scaling, Packet Steering, Flow Steering)
    4. Busy Polling (SO_BUSY_POLL, net.core.busy_poll)
    5. Key Sysctl Parameters for Network Performance
    6. Holistic Tuning Strategy for Lowest Latency

This file covers the OS and NIC-level tuning knobs that HFT firms use to
squeeze every microsecond out of the kernel network stack. While kernel
bypass (DPDK, OpenOnload) eliminates the kernel entirely, many production
systems still rely on tuned kernel networking, and interview questions
frequently test understanding of these parameters.


=============================================================================
SECTION 1: SOCKET BUFFER TUNING
=============================================================================

Every socket has two kernel buffers -- one for sending (SO_SNDBUF) and one
for receiving (SO_RCVBUF). These buffers sit between the application and
the NIC, absorbing bursts and decoupling application speed from wire speed.

    Application write()         Application read()
         |                           ^
         v                           |
    +-------------+            +-------------+
    |  SO_SNDBUF  |            |  SO_RCVBUF  |
    | (send buf)  |            | (recv buf)  |
    +-------------+            +-------------+
         |                           ^
         v                           |
    +----------+  TX Ring  +----------+  RX Ring
    |   NIC    |---------->|   NIC    |<---------- Wire
    +----------+           +----------+

Flow from NIC to Application (receive path):

    Wire --> NIC RX Ring --> Driver --> sk_buff --> SO_RCVBUF --> read()
              (DMA)         (IRQ)    (alloc+copy)  (socket)    (syscall)

    +-------+    DMA     +----------+   IRQ    +----------+
    | Wire  | ---------> | NIC Ring | -------> | Driver   |
    +-------+            | (hw buf) |          | (softirq)|
                         +----------+          +----------+
                                                    |
                                               sk_buff alloc
                                                    |
                                                    v
                         +----------+          +----------+
                         | App buf  | <------- | SO_RCVBUF|
                         | (user)   |  read()  | (kernel) |
                         +----------+          +----------+

Linux sysctl controls for TCP buffer sizes:

    net.ipv4.tcp_rmem = "4096  87380  6291456"
                         min   default  max
    net.ipv4.tcp_wmem = "4096  16384  4194304"
                         min   default  max

    net.core.rmem_max = 16777216    # Hard ceiling for SO_RCVBUF
    net.core.wmem_max = 16777216    # Hard ceiling for SO_SNDBUF
    net.core.rmem_default = 212992  # Default for all protocols
    net.core.wmem_default = 212992  # Default for all protocols

Key points for HFT:
    - SO_RCVBUF too small: packets dropped under burst (kernel drops sk_buffs)
    - SO_RCVBUF too large: increased memory, higher tail latency (data sits
      in buffer longer before application reads it)
    - For HFT, moderate buffers + fast application drain is optimal
    - The kernel doubles the value you set via setsockopt() to account for
      internal bookkeeping (struct sk_buff overhead)
    - tcp_rmem/tcp_wmem "max" limits autotuning; SO_RCVBUF/SO_SNDBUF
      override autotuning and are capped by rmem_max/wmem_max


=============================================================================
SECTION 2: INTERRUPT COALESCING
=============================================================================

When a packet arrives at the NIC, the NIC raises a hardware interrupt (IRQ)
to notify the CPU. Each interrupt has overhead: context switch into the
kernel ISR, cache pollution, pipeline flush. Interrupt coalescing delays
the IRQ to batch multiple packets into a single interrupt.

    Without coalescing (interrupt per packet):

    Packets:  |P1|     |P2|     |P3|     |P4|     |P5|
    IRQs:      ^        ^        ^        ^        ^
    Timeline: -|--------|--------|--------|--------|-------->
    CPU work:  [ISR]    [ISR]    [ISR]    [ISR]    [ISR]
    Latency:   LOW      LOW      LOW      LOW      LOW
    CPU cost:  HIGH (5 interrupts for 5 packets)

    With coalescing (rx-usecs = 50us):

    Packets:  |P1| |P2| |P3|          |P4| |P5|
    Timer:    [====50us====]          [====50us====]
    IRQs:                  ^                        ^
    Timeline: -|---|---|---|-----------|---|---------|---->
    CPU work:              [ISR-batch]              [ISR-batch]
    Latency:   +50us max added        +50us max added
    CPU cost:  LOW (2 interrupts for 5 packets)

    ethtool parameters:
        ethtool -C eth0 rx-usecs 0      # No coalescing (lowest latency)
        ethtool -C eth0 rx-usecs 50     # Coalesce for 50 microseconds
        ethtool -C eth0 adaptive-rx on  # Let NIC auto-adjust
        ethtool -C eth0 rx-frames 1     # Interrupt after every 1 frame

    HFT setting: rx-usecs 0, rx-frames 1 (interrupt immediately on arrival)
    Throughput setting: rx-usecs 100-250, adaptive-rx on

    Trade-off:
        coalescing OFF --> lowest latency, highest CPU usage
        coalescing ON  --> higher latency, lower CPU usage, better throughput


=============================================================================
SECTION 3: RSS / RPS / RFS
=============================================================================

RSS (Receive Side Scaling) -- Hardware-based packet distribution:

    The NIC hashes packet headers (src/dst IP + src/dst port + protocol)
    and uses the hash to assign packets to different RX queues. Each queue
    has its own IRQ, typically pinned to a different CPU core.

                        Incoming Packets
                              |
                    +---------+---------+
                    |   NIC RSS Engine  |
                    | hash(5-tuple) % N |
                    +---------+---------+
                     /    |    |    \
                    v     v    v     v
               +------+------+------+------+
               | RX Q0| RX Q1| RX Q2| RX Q3|   (Hardware queues)
               +------+------+------+------+
                  |       |      |       |
                  v       v      v       v
               +------+------+------+------+
               |CPU 0 |CPU 1 |CPU 2 |CPU 3 |   (IRQ affinity)
               +------+------+------+------+

    Configuration:
        ethtool -L eth0 combined 4           # Set 4 RX+TX queues
        ethtool -N eth0 rx-flow-hash tcp4 sdfn  # Hash on src/dst IP+port
        /proc/interrupts                     # Verify IRQ distribution
        echo 1 > /proc/irq/<N>/smp_affinity  # Pin IRQ to CPU 0
        echo 2 > /proc/irq/<N>/smp_affinity  # Pin IRQ to CPU 1

RPS (Receive Packet Steering) -- Software-based RSS:

    For NICs without RSS support, the kernel can perform the same hashing
    in software. Configured per-queue via:
        /sys/class/net/eth0/queues/rx-0/rps_cpus

    Less efficient than RSS (uses a softirq on the receiving CPU, then
    IPI to the target CPU), but works on any NIC.

RFS (Receive Flow Steering) -- Application-aware steering:

    RFS extends RPS by steering packets to the CPU where the application
    thread that owns the socket is currently running. This improves cache
    locality -- the packet data is already in the L1/L2 cache of the CPU
    that will process it.

        /proc/sys/net/core/rps_sock_flow_entries = 32768
        /sys/class/net/eth0/queues/rx-0/rps_flow_cnt = 4096

    HFT preference:
        RSS (hardware) > RFS > RPS > single-queue
        Pin trading thread to a specific CPU core, pin the RSS queue for
        that flow to the same core --> eliminate cross-core cache bouncing.


=============================================================================
SECTION 4: BUSY POLLING
=============================================================================

Standard interrupt-driven model:

    1. Packet arrives at NIC
    2. NIC raises hardware interrupt
    3. CPU switches to ISR (interrupt service routine)
    4. Driver moves packet to socket receive buffer
    5. Application wakes up (was sleeping in poll/epoll/select)
    6. Application calls read() to get data

    App:    [sleep.............wake]--[read]--[process]
    Kernel: ............[ISR][softirq]
    NIC:    [pkt arrives]
    Timeline: ------|----|-------|------|-------->
                    pkt  IRQ   wake   read
                  arrive       app

    Total latency = IRQ delivery + softirq + context switch + wake + read

Busy polling model:

    1. Application calls poll() with SO_BUSY_POLL set
    2. Instead of sleeping, the kernel spins, directly polling the NIC
       driver's NAPI poll function
    3. When a packet arrives, it is immediately processed -- no interrupt,
       no context switch, no wake-up delay

    App:    [poll-spin-spin-spin-GOT IT]--[process]
    Kernel: [napi_poll][napi_poll][napi_poll+deliver]
    NIC:    ................[pkt arrives]
    Timeline: ------|-------|------|-------->
                  poll     pkt    data
                 start   arrive  ready

    Total latency = NIC DMA time only (no IRQ, no context switch)

    Socket-level:
        int val = 50;  // busy poll for up to 50 microseconds
        setsockopt(fd, SOL_SOCKET, SO_BUSY_POLL, &val, sizeof(val));

    System-wide:
        sysctl net.core.busy_poll = 50      # Default busy poll timeout (us)
        sysctl net.core.busy_read = 50      # Busy read timeout (us)

    Trade-offs:
        + Eliminates interrupt latency (typically 5-10 us savings)
        + Eliminates context switch overhead
        + More deterministic latency (no interrupt scheduling jitter)
        - Burns CPU cycles spinning (100% utilization on that core)
        - Only benefits the polling thread; other threads get no CPU
        - Requires dedicated cores (which HFT firms already do)


=============================================================================
SECTION 5: KEY SYSCTL PARAMETERS
=============================================================================

    +-----------------------------------+------------------+------------------+
    | Parameter                         | Default          | HFT Setting      |
    +-----------------------------------+------------------+------------------+
    | net.core.netdev_max_backlog       | 1000             | 30000-65536      |
    | net.core.somaxconn                | 4096             | 65535            |
    | net.ipv4.tcp_timestamps           | 1 (enabled)      | 0 (disabled)     |
    | net.ipv4.tcp_sack                 | 1 (enabled)      | 0 (disabled)     |
    | net.ipv4.tcp_dsack                | 1 (enabled)      | 0 (disabled)     |
    | net.ipv4.tcp_low_latency          | 0 (disabled)     | 1 (enabled)      |
    | net.ipv4.tcp_no_metrics_save      | 0                | 1                |
    | net.ipv4.tcp_window_scaling       | 1 (enabled)      | 1 (keep)         |
    | net.ipv4.tcp_slow_start_after_idle| 1 (enabled)      | 0 (disabled)     |
    | net.ipv4.tcp_fin_timeout          | 60               | 5-10             |
    | net.ipv4.tcp_tw_reuse             | 0                | 1                |
    | net.core.busy_poll                | 0                | 50               |
    | net.core.busy_read                | 0                | 50               |
    | net.ipv4.tcp_fastopen             | 1                | 3                |
    +-----------------------------------+------------------+------------------+

    Why disable tcp_timestamps in HFT?
        - Adds 12 bytes to every TCP header (10 bytes option + 2 bytes padding)
        - Extra processing at both sender and receiver
        - PAWS (Protection Against Wrapped Sequence numbers) is unnecessary
          on modern 10G/25G/100G links within a data center where RTT < 1ms

    Why disable tcp_sack in HFT?
        - SACK adds complexity to the retransmission engine
        - In a well-tuned DC network, packet loss is near zero
        - On the rare loss event, fast retransmit is sufficient
        - SACK option in the header adds bytes and processing

    net.core.netdev_max_backlog:
        - Size of the per-CPU backlog queue for incoming packets
        - When the CPU cannot process packets fast enough, they queue here
        - If this queue overflows, packets are silently dropped
        - Increase to absorb traffic bursts

    net.core.somaxconn:
        - Maximum length of the listen() backlog queue
        - Affects TCP SYN and accept queues
        - Must also increase application listen() backlog argument


=============================================================================
SECTION 6: HOLISTIC LOW-LATENCY TUNING CHECKLIST
=============================================================================

    NIC Level:
        [ ] Disable interrupt coalescing: ethtool -C eth0 rx-usecs 0
        [ ] Enable RSS: ethtool -L eth0 combined <num_cores>
        [ ] Pin IRQs: set smp_affinity for each queue
        [ ] Disable flow control: ethtool -A eth0 rx off tx off
        [ ] Disable GRO/GSO/TSO for latency: ethtool -K eth0 gro off gso off tso off
        [ ] Set ring buffer sizes: ethtool -G eth0 rx 4096 tx 4096

    Kernel Level:
        [ ] Set busy polling: net.core.busy_poll = 50
        [ ] Increase backlog: net.core.netdev_max_backlog = 65536
        [ ] Disable tcp_timestamps: net.ipv4.tcp_timestamps = 0
        [ ] Disable tcp_sack: net.ipv4.tcp_sack = 0
        [ ] Disable Nagle: TCP_NODELAY on every socket
        [ ] Disable delayed ACK: TCP_QUICKACK on every socket
        [ ] Tune socket buffers to match expected burst size

    CPU Level:
        [ ] Isolate CPUs: isolcpus=2,3,4,5 in kernel boot params
        [ ] Pin application threads: taskset -c 2 ./trading_app
        [ ] Pin IRQs to specific cores (separate from app cores)
        [ ] Disable CPU frequency scaling: cpupower frequency-set -g performance
        [ ] Disable C-states: processor.max_cstate=0 intel_idle.max_cstate=0

    Memory Level:
        [ ] Enable huge pages: echo 1024 > /proc/sys/vm/nr_hugepages
        [ ] Lock application memory: mlockall(MCL_CURRENT | MCL_FUTURE)
        [ ] NUMA-aware allocation: numactl --cpunodebind=0 --membind=0


=============================================================================
SECTION 7: HFT INTERVIEW Q&A
=============================================================================

Q1: Why do HFT firms disable tcp_timestamps?
A1: TCP timestamps add 12 bytes to every TCP segment (10 bytes for the
    timestamps option plus 2 bytes NOP padding for alignment). This
    increases per-packet overhead and processing time at both ends. The
    primary use of timestamps is PAWS (Protection Against Wrapped Sequence
    Numbers) and RTT estimation for congestion control. In a data center
    with RTTs under 1ms and controlled network conditions, sequence number
    wrapping is not a concern, and RTT estimation adds no value since
    congestion control itself is often irrelevant on a lossless fabric.
    The savings are small per packet but compound across millions of
    packets per second.

Q2: What is the trade-off of interrupt coalescing for latency?
A2: Interrupt coalescing batches multiple packet arrivals into a single
    hardware interrupt, reducing CPU overhead from context switches and
    ISR invocations. However, the first packet in a batch experiences
    additional latency equal to the coalescing timer (e.g., 50-100us).
    For HFT, this added latency is unacceptable -- a 50us delay could
    mean the difference between filling an order and missing it. HFT
    systems set rx-usecs=0 and rx-frames=1 so the NIC interrupts
    immediately when any packet arrives, trading CPU efficiency for
    minimal latency.

Q3: How does busy polling reduce latency compared to interrupt-driven I/O?
A3: In interrupt-driven I/O, a packet must traverse: NIC DMA -> hardware
    interrupt -> ISR -> softirq -> socket buffer -> wake application.
    This path involves a context switch and scheduling delay. With busy
    polling (SO_BUSY_POLL), the application thread directly calls into
    the NIC driver's NAPI poll function in a tight loop. When a packet
    arrives via DMA, the polling thread picks it up immediately -- no
    interrupt, no context switch, no scheduling. This typically saves
    5-10 microseconds. The cost is that the polling thread consumes
    100% of its CPU core even when idle, which is acceptable in HFT
    where dedicated cores are already allocated for trading threads.

Q4: What is the optimal socket buffer sizing strategy for HFT?
A4: The goal is to size buffers large enough to absorb traffic bursts
    without dropping packets, but small enough to avoid data sitting
    in the buffer and adding queuing latency. The formula depends on
    the wire rate and application drain rate:
        buffer_size >= wire_rate * max_processing_delay
    For example, at 10 Gbps with a 100us worst-case processing stall:
        buffer = 10e9/8 * 100e-6 = 125,000 bytes ~ 128 KB
    In practice, HFT applications drain the socket buffer in a tight
    loop, so moderate buffers (256 KB - 1 MB) suffice. The kernel
    doubles the setsockopt value to account for sk_buff metadata, so
    request half of your target size. Also set rmem_max/wmem_max high
    enough to permit your desired value.

Q5: Explain RSS and why it matters for HFT systems.
A5: RSS (Receive Side Scaling) uses the NIC hardware to hash incoming
    packet headers (typically a 5-tuple: src IP, dst IP, src port, dst
    port, protocol) and distribute packets across multiple RX queues.
    Each queue has a dedicated IRQ pinned to a specific CPU core. This
    enables parallel packet processing across cores. For HFT, the key
    is deterministic flow-to-core mapping: configure RSS so that the
    market data feed or order gateway flow always lands on the same core
    where the trading thread runs. This eliminates cross-core cache
    bouncing and IPI overhead. Use ethtool -N to configure the hash
    function and /proc/irq/*/smp_affinity to pin IRQs.

Q6: What happens when net.core.netdev_max_backlog is too small?
A6: The netdev_max_backlog is the per-CPU queue where the NIC driver
    places incoming packets (as sk_buffs) after the interrupt handler
    runs but before the network stack processes them. If packets arrive
    faster than the CPU can process them (a burst), this queue fills up.
    When full, new packets are silently dropped -- no ICMP error, no
    RST, no log message by default. In HFT, this means missed market
    data ticks with no indication of loss. Monitor /proc/net/softnet_stat
    for drops (second column). Increase to 30000-65536 for HFT workloads.

Q7: Why disable GRO/GSO/TSO for latency-sensitive applications?
A7: GRO (Generic Receive Offload) aggregates multiple small packets into
    a single large one before delivering to the stack, adding delay while
    waiting for packets to aggregate. GSO (Generic Segmentation Offload)
    and TSO (TCP Segmentation Offload) batch outgoing data into large
    segments, which adds latency to the first bytes. For throughput
    workloads, these offloads improve efficiency. For HFT, each packet
    should be delivered and sent individually with minimal delay. Disable
    with: ethtool -K eth0 gro off gso off tso off.

Q8: How do you monitor whether network tuning is effective?
A8: Key monitoring points:
    - /proc/net/softnet_stat: columns show processed, dropped, time_squeeze
      per CPU. Non-zero drops indicate backlog overflow.
    - ethtool -S eth0: NIC-level statistics including rx_missed, rx_dropped,
      tx_errors, and ring buffer overflows.
    - /proc/interrupts: verify IRQ distribution across cores matches
      your smp_affinity configuration.
    - SO_TIMESTAMPING: hardware timestamps on the NIC for precise
      per-packet latency measurement.
    - cyclictest: measure kernel scheduling latency to verify isolation.
"""

import socket
import struct
import os
import sys
import time
import random
import platform


# =============================================================================
# DEMO 1: Socket Buffer Tuning -- Set and Read SO_RCVBUF / SO_SNDBUF
# =============================================================================

def demo_socket_buffer_tuning():
    """Demonstrate getting/setting socket buffer sizes and kernel doubling."""
    print("=" * 70)
    print("DEMO 1: Socket Buffer Tuning (SO_RCVBUF / SO_SNDBUF)")
    print("=" * 70)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Read default buffer sizes
    default_rcvbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    default_sndbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    print(f"\n  Default SO_RCVBUF: {default_rcvbuf:>10} bytes ({default_rcvbuf / 1024:.1f} KB)")
    print(f"  Default SO_SNDBUF: {default_sndbuf:>10} bytes ({default_sndbuf / 1024:.1f} KB)")

    # Set custom buffer sizes
    target_sizes = [65536, 262144, 1048576, 4194304]

    print(f"\n  {'Requested':>12}  {'SO_RCVBUF actual':>18}  {'SO_SNDBUF actual':>18}  {'Kernel multiplier'}")
    print(f"  {'-'*12}  {'-'*18}  {'-'*18}  {'-'*18}")

    for target in target_sizes:
        test_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            test_sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, target)
            test_sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, target)
        except OSError as e:
            print(f"  {target:>12}  Error: {e}")
            test_sock.close()
            continue

        actual_rcv = test_sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        actual_snd = test_sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        multiplier_rcv = actual_rcv / target if target > 0 else 0

        print(f"  {target:>12}  {actual_rcv:>18}  {actual_snd:>18}  {multiplier_rcv:.2f}x")
        test_sock.close()

    # Show TCP_NODELAY (always set in HFT)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    nodelay = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
    print(f"\n  TCP_NODELAY: {'ENABLED' if nodelay else 'DISABLED'}")
    print("  [HFT] Always enable TCP_NODELAY to disable Nagle's algorithm.")

    # Buffer sizing calculation for HFT
    wire_rate_gbps = 10
    wire_rate_bytes_per_us = wire_rate_gbps * 1e9 / 8 / 1e6  # bytes per microsecond
    max_processing_stall_us = 100  # worst-case stall
    recommended_buffer = int(wire_rate_bytes_per_us * max_processing_stall_us)

    print(f"\n  --- HFT Buffer Sizing Example ---")
    print(f"  Wire rate:              {wire_rate_gbps} Gbps")
    print(f"  Bytes per microsecond:  {wire_rate_bytes_per_us:,.0f}")
    print(f"  Max processing stall:   {max_processing_stall_us} us")
    print(f"  Recommended buffer:     {recommended_buffer:,} bytes ({recommended_buffer / 1024:.0f} KB)")
    print(f"  Set via setsockopt:     {recommended_buffer // 2:,} bytes (kernel doubles it)")

    sock.close()
    print()


# =============================================================================
# DEMO 2: Sysctl Parameter Reader -- Key Network Tuning Parameters
# =============================================================================

def demo_sysctl_reader():
    """Read and display key network sysctl parameters relevant to HFT tuning."""
    print("=" * 70)
    print("DEMO 2: Sysctl Parameter Reader (Network Tuning Values)")
    print("=" * 70)

    is_linux = platform.system() == "Linux"

    # Parameters to check with HFT recommendations
    params = [
        ("net.core.rmem_max",              "Max SO_RCVBUF",      "16777216+"),
        ("net.core.wmem_max",              "Max SO_SNDBUF",      "16777216+"),
        ("net.core.rmem_default",          "Default SO_RCVBUF",  "262144"),
        ("net.core.wmem_default",          "Default SO_SNDBUF",  "262144"),
        ("net.core.netdev_max_backlog",    "Per-CPU backlog",    "30000-65536"),
        ("net.core.somaxconn",             "Listen backlog max",  "65535"),
        ("net.core.busy_poll",             "Busy poll timeout",   "50"),
        ("net.core.busy_read",             "Busy read timeout",   "50"),
        ("net.ipv4.tcp_timestamps",        "TCP timestamps",      "0 (disable)"),
        ("net.ipv4.tcp_sack",              "TCP SACK",            "0 (disable)"),
        ("net.ipv4.tcp_rmem",              "TCP recv buf range",  "4096 87380 16777216"),
        ("net.ipv4.tcp_wmem",              "TCP send buf range",  "4096 65536 16777216"),
        ("net.ipv4.tcp_fin_timeout",       "FIN-WAIT-2 timeout",  "5-10"),
        ("net.ipv4.tcp_tw_reuse",          "TIME_WAIT reuse",     "1 (enable)"),
        ("net.ipv4.tcp_slow_start_after_idle", "Slow start on idle", "0 (disable)"),
        ("net.ipv4.tcp_fastopen",          "TCP Fast Open",       "3"),
    ]

    print(f"\n  {'Parameter':<42} {'Current Value':<22} {'HFT Recommendation'}")
    print(f"  {'-'*42} {'-'*22} {'-'*20}")

    for param, description, hft_rec in params:
        value = _read_sysctl(param, is_linux)
        flag = ""
        if value != "N/A":
            # Simple check if current matches recommendation
            if hft_rec.startswith("0 ") and value.strip() != "0":
                flag = " <-- consider changing"
            elif hft_rec == "50" and value.strip() == "0":
                flag = " <-- consider changing"
        print(f"  {param:<42} {value:<22} {hft_rec}{flag}")

    # Show softnet_stat if available
    if is_linux:
        print(f"\n  --- /proc/net/softnet_stat (packet processing stats) ---")
        try:
            with open("/proc/net/softnet_stat", "r") as f:
                lines = f.readlines()
            print(f"  {'CPU':<6} {'Processed':<14} {'Dropped':<14} {'Time Squeezed'}")
            print(f"  {'-'*6} {'-'*14} {'-'*14} {'-'*14}")
            for i, line in enumerate(lines[:8]):  # First 8 CPUs
                fields = line.strip().split()
                if len(fields) >= 3:
                    processed = int(fields[0], 16)
                    dropped = int(fields[1], 16)
                    squeezed = int(fields[2], 16)
                    drop_flag = " *** DROPS" if dropped > 0 else ""
                    print(f"  CPU{i:<3} {processed:<14} {dropped:<14} {squeezed}{drop_flag}")
        except (FileNotFoundError, PermissionError):
            print("  (Cannot read /proc/net/softnet_stat)")
    else:
        print(f"\n  [Note] Running on {platform.system()}; /proc/net/softnet_stat")
        print(f"  is Linux-specific. On macOS, use 'netstat -s' or 'sysctl' for")
        print(f"  network statistics. The parameter names above are Linux sysctl names.")

    print()


def _read_sysctl(param, is_linux):
    """Read a sysctl parameter value, handling cross-platform differences."""
    if is_linux:
        proc_path = "/proc/sys/" + param.replace(".", "/")
        try:
            with open(proc_path, "r") as f:
                return f.read().strip()
        except (FileNotFoundError, PermissionError):
            return "N/A"
    else:
        # macOS: try direct sysctl command
        try:
            import subprocess
            result = subprocess.run(
                ["sysctl", "-n", param],
                capture_output=True, text=True, timeout=2
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()

            # Try macOS-style parameter names for some common ones
            macos_map = {
                "net.core.rmem_max": "kern.ipc.maxsockbuf",
                "net.core.somaxconn": "kern.ipc.somaxconn",
                "net.ipv4.tcp_timestamps": "net.inet.tcp.rfc1323",
                "net.ipv4.tcp_sack": "net.inet.tcp.sack",
                "net.ipv4.tcp_fastopen": "net.inet.tcp.fastopen",
            }
            alt_param = macos_map.get(param)
            if alt_param:
                result = subprocess.run(
                    ["sysctl", "-n", alt_param],
                    capture_output=True, text=True, timeout=2
                )
                if result.returncode == 0 and result.stdout.strip():
                    return result.stdout.strip() + f" ({alt_param})"
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            pass
        return "N/A"


# =============================================================================
# DEMO 3: Interrupt Coalescing Impact Simulator
# =============================================================================

def demo_interrupt_coalescing_simulator():
    """Simulate the impact of interrupt coalescing on latency and CPU usage."""
    print("=" * 70)
    print("DEMO 3: Interrupt Coalescing Impact Simulator")
    print("=" * 70)

    random.seed(42)

    # Simulate packet arrivals over 1 millisecond (1000 us)
    # Using exponential inter-arrival times (Poisson process)
    simulation_duration_us = 1000  # 1 ms
    avg_packet_rate = 100000  # 100K packets/sec = 1 packet per 10 us on average
    avg_interarrival_us = 1e6 / avg_packet_rate

    # Generate packet arrival times
    arrivals = []
    t = 0.0
    while t < simulation_duration_us:
        t += random.expovariate(1.0 / avg_interarrival_us)
        if t < simulation_duration_us:
            arrivals.append(t)

    num_packets = len(arrivals)
    print(f"\n  Simulation: {simulation_duration_us} us window, "
          f"{num_packets} packets arrived")
    print(f"  Average inter-arrival time: {avg_interarrival_us:.1f} us")

    # Cost model
    irq_overhead_us = 1.5  # Time to handle one interrupt (ISR + context switch)

    coalescing_settings = [
        ("No coalescing (rx-usecs=0)", 0),
        ("Light coalescing (rx-usecs=10)", 10),
        ("Medium coalescing (rx-usecs=50)", 50),
        ("Heavy coalescing (rx-usecs=100)", 100),
        ("Very heavy (rx-usecs=250)", 250),
    ]

    print(f"\n  {'Setting':<36} {'IRQs':>6} {'Avg Latency':>14} "
          f"{'P99 Latency':>14} {'CPU (IRQ)':>10}")
    print(f"  {'-'*36} {'-'*6} {'-'*14} {'-'*14} {'-'*10}")

    for name, coal_us in coalescing_settings:
        if coal_us == 0:
            # No coalescing: one IRQ per packet
            num_irqs = num_packets
            latencies = [irq_overhead_us] * num_packets  # Just IRQ processing
        else:
            # Coalescing: group packets into timer windows
            num_irqs = 0
            latencies = []
            window_start = 0.0

            i = 0
            while i < num_packets:
                # Start a new coalescing window at the first packet
                window_start = arrivals[i]
                window_end = window_start + coal_us
                batch = []

                while i < num_packets and arrivals[i] <= window_end:
                    wait_time = window_end - arrivals[i]
                    batch.append(wait_time + irq_overhead_us)
                    i += 1

                num_irqs += 1
                latencies.extend(batch)

        if latencies:
            avg_lat = sum(latencies) / len(latencies)
            sorted_lat = sorted(latencies)
            p99_idx = min(int(len(sorted_lat) * 0.99), len(sorted_lat) - 1)
            p99_lat = sorted_lat[p99_idx]
        else:
            avg_lat = 0
            p99_lat = 0

        cpu_pct = (num_irqs * irq_overhead_us / simulation_duration_us) * 100

        print(f"  {name:<36} {num_irqs:>6} {avg_lat:>11.1f} us "
              f"{p99_lat:>11.1f} us {cpu_pct:>8.1f}%")

    print(f"\n  [HFT Takeaway] rx-usecs=0 gives lowest latency but highest CPU.")
    print(f"  With dedicated cores, the CPU cost is irrelevant -- latency wins.")
    print(f"  A 50us coalescing timer can add 25us average latency (half the window).")
    print()


# =============================================================================
# DEMO 4: RSS Queue Distribution Simulator
# =============================================================================

def demo_rss_distribution():
    """Simulate how RSS distributes flows across NIC queues using Toeplitz hash."""
    print("=" * 70)
    print("DEMO 4: RSS Queue Distribution Simulator")
    print("=" * 70)

    num_queues = 4
    num_flows = 20

    # Simulate network flows (5-tuple: src_ip, dst_ip, src_port, dst_port, proto)
    flows = []
    random.seed(123)

    # Mix of flow types
    flow_types = [
        ("Market Data (multicast)", "239.1.1.1", "10.0.0.{}"),
        ("Order Gateway",          "10.0.0.{}", "172.16.1.1"),
        ("Risk Check",             "10.0.0.{}", "10.0.1.1"),
        ("Drop Copy",              "10.0.0.{}", "10.0.2.1"),
    ]

    for i in range(num_flows):
        ftype_name, src_template, dst_template = flow_types[i % len(flow_types)]
        src_ip = src_template.format(random.randint(1, 254))
        dst_ip = dst_template.format(random.randint(1, 254))
        src_port = random.randint(1024, 65535)
        dst_port = random.choice([9000, 9001, 9002, 4001, 4002, 8080])
        proto = 6 if "Order" in ftype_name or "Risk" in ftype_name else 17
        flows.append((ftype_name, src_ip, dst_ip, src_port, dst_port, proto))

    # Simple hash function simulating RSS Toeplitz hash
    def rss_hash(src_ip, dst_ip, src_port, dst_port, proto):
        """Simplified RSS hash (real hardware uses Toeplitz with a secret key)."""
        key = f"{src_ip}:{dst_ip}:{src_port}:{dst_port}:{proto}"
        h = 0
        for c in key.encode():
            h = (h * 31 + c) & 0xFFFFFFFF
        return h

    # Distribute flows
    queue_assignments = {}  # queue -> list of flows
    for q in range(num_queues):
        queue_assignments[q] = []

    print(f"\n  RSS Configuration: {num_queues} queues, {num_flows} flows")
    print(f"  Hash: simplified Toeplitz (real NICs use hardware Toeplitz with 40B key)\n")

    print(f"  {'Flow':<6} {'Type':<26} {'Src IP':<16} {'Dst IP':<16} "
          f"{'Ports':<14} {'Hash':>10} {'Queue'}")
    print(f"  {'-'*6} {'-'*26} {'-'*16} {'-'*16} {'-'*14} {'-'*10} {'-'*5}")

    for i, (ftype, sip, dip, sp, dp, proto) in enumerate(flows):
        h = rss_hash(sip, dip, sp, dp, proto)
        queue = h % num_queues
        queue_assignments[queue].append(i)
        proto_name = "TCP" if proto == 6 else "UDP"
        print(f"  F{i:<5} {ftype:<26} {sip:<16} {dip:<16} "
              f"{sp:>5}->{dp:<5}  0x{h:08x}  Q{queue}")

    # Show distribution summary
    print(f"\n  --- Queue Distribution Summary ---")
    print(f"  {'Queue':<8} {'CPU Core':<10} {'Flows':<8} {'Flow IDs'}")
    print(f"  {'-'*8} {'-'*10} {'-'*8} {'-'*30}")

    for q in range(num_queues):
        flow_ids = queue_assignments[q]
        balance = len(flow_ids)
        ids_str = ", ".join(f"F{fid}" for fid in flow_ids)
        print(f"  Q{q:<7} CPU{q:<7} {balance:<8} {ids_str}")

    # Check balance
    counts = [len(queue_assignments[q]) for q in range(num_queues)]
    max_load = max(counts)
    min_load = min(counts)
    imbalance = max_load - min_load

    print(f"\n  Load balance: min={min_load}, max={max_load}, "
          f"imbalance={imbalance} flows")
    if imbalance > num_flows // num_queues:
        print(f"  [WARNING] Significant imbalance detected. Consider:")
        print(f"    - Using ethtool -N to adjust hash inputs")
        print(f"    - Trying a different RSS hash key")
    else:
        print(f"  [OK] Reasonable distribution across queues.")

    # HFT optimization note
    print(f"\n  --- HFT Optimization ---")
    print(f"  For a single critical flow (e.g., exchange market data feed):")
    print(f"    1. Identify which queue the flow maps to: ethtool -n eth0 rx-flow-hash")
    print(f"    2. Pin that queue's IRQ to the same core as the trading thread")
    print(f"    3. Use ethtool -N eth0 flow-type tcp4 src-ip <exchange_ip> action <queue>")
    print(f"       to force the flow to a specific queue (ntuple filtering)")
    print(f"    4. This eliminates cross-core data transfer and cache misses")
    print()


# =============================================================================
# DEMO 5: Busy Polling Configuration Demo
# =============================================================================

def demo_busy_polling():
    """Demonstrate busy polling socket option and measure polling overhead."""
    print("=" * 70)
    print("DEMO 5: Busy Polling Configuration and Latency Model")
    print("=" * 70)

    # Check if SO_BUSY_POLL is available
    has_busy_poll = hasattr(socket, "SO_BUSY_POLL")

    print(f"\n  SO_BUSY_POLL available: {'Yes' if has_busy_poll else 'No (Linux 3.11+)'}")
    print(f"  Platform: {platform.system()} {platform.release()}")

    # Create a socket and try to set busy poll
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # SO_BUSY_POLL = 46 on Linux
    SO_BUSY_POLL_NUM = 46

    print(f"\n  --- Socket Options for Low Latency ---")

    # TCP_NODELAY
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    print(f"  TCP_NODELAY:    ENABLED (disable Nagle's algorithm)")

    # TCP_QUICKACK (Linux-specific, value = 12)
    TCP_QUICKACK = 12
    try:
        sock.setsockopt(socket.IPPROTO_TCP, TCP_QUICKACK, 1)
        print(f"  TCP_QUICKACK:   ENABLED (disable delayed ACK)")
    except (OSError, AttributeError):
        print(f"  TCP_QUICKACK:   N/A on this platform (Linux-specific)")

    # SO_BUSY_POLL
    try:
        busy_poll_us = 50
        sock.setsockopt(socket.SOL_SOCKET, SO_BUSY_POLL_NUM, busy_poll_us)
        actual = sock.getsockopt(socket.SOL_SOCKET, SO_BUSY_POLL_NUM)
        print(f"  SO_BUSY_POLL:   {actual} us (kernel will busy-poll for this long)")
    except OSError:
        print(f"  SO_BUSY_POLL:   N/A on this platform (Linux 3.11+)")

    # Latency comparison model
    print(f"\n  --- Latency Component Breakdown ---")
    print(f"  {'Component':<30} {'Interrupt-driven':>18} {'Busy polling':>18}")
    print(f"  {'-'*30} {'-'*18} {'-'*18}")

    components = [
        ("NIC DMA transfer",          0.5,   0.5),
        ("Hardware interrupt",         1.0,   0.0),
        ("ISR execution",              0.5,   0.0),
        ("softirq scheduling",         1.0,   0.0),
        ("softirq processing",         1.5,   0.0),
        ("Socket buffer queuing",      0.5,   0.0),
        ("Context switch (wake app)",  2.0,   0.0),
        ("poll() NAPI direct",         0.0,   0.3),
        ("Application read()",         0.2,   0.2),
    ]

    total_irq = 0.0
    total_busy = 0.0

    for name, irq_us, busy_us in components:
        total_irq += irq_us
        total_busy += busy_us
        irq_str = f"{irq_us:.1f} us" if irq_us > 0 else "--"
        busy_str = f"{busy_us:.1f} us" if busy_us > 0 else "--"
        print(f"  {name:<30} {irq_str:>18} {busy_str:>18}")

    print(f"  {'-'*30} {'-'*18} {'-'*18}")
    print(f"  {'TOTAL':.<30} {total_irq:>15.1f} us {total_busy:>15.1f} us")
    savings = total_irq - total_busy
    print(f"\n  Latency savings with busy polling: {savings:.1f} us ({savings/total_irq*100:.0f}%)")

    # CPU cost analysis
    print(f"\n  --- CPU Cost Analysis ---")
    print(f"  Interrupt-driven:")
    print(f"    CPU usage: ~{total_irq / 10 * 100:.0f}% of core per 100K pkt/s "
          f"(idle between packets)")
    print(f"    Core is shared with other tasks when idle")
    print(f"  Busy polling:")
    print(f"    CPU usage: 100% of core (spinning continuously)")
    print(f"    Core is dedicated; cannot run other tasks")
    print(f"    Acceptable in HFT with isolated, dedicated cores")

    # Simulation: measure tight-loop poll overhead
    print(f"\n  --- Tight-Loop Polling Cost Measurement ---")
    iterations = 1000000
    start = time.perf_counter_ns()
    dummy = 0
    for _ in range(iterations):
        dummy += 1  # Simulate minimal poll check
    elapsed_ns = time.perf_counter_ns() - start
    ns_per_iteration = elapsed_ns / iterations

    print(f"  {iterations:,} poll iterations in {elapsed_ns / 1e6:.2f} ms")
    print(f"  Cost per poll check: ~{ns_per_iteration:.0f} ns")
    print(f"  This is the minimum overhead for userspace busy polling.")
    print(f"  Real NAPI poll() calls into the driver are ~100-300 ns.")

    sock.close()
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 70: NETWORK TUNING FOR LOW LATENCY")
    print("=" * 70 + "\n")

    demo_socket_buffer_tuning()
    demo_sysctl_reader()
    demo_interrupt_coalescing_simulator()
    demo_rss_distribution()
    demo_busy_polling()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. Socket buffers (SO_RCVBUF/SO_SNDBUF) should be sized to absorb
       bursts without adding queuing latency. The kernel doubles the
       value you set via setsockopt(). Size based on wire_rate * max_stall.

    2. Interrupt coalescing trades latency for CPU efficiency. HFT systems
       disable coalescing (rx-usecs=0, rx-frames=1) and dedicate CPU cores
       to absorb the interrupt load.

    3. RSS distributes packets across CPU cores via hardware hashing. Pin
       the critical flow's queue to the same core as the trading thread
       to eliminate cross-core cache misses. Use ntuple filters for
       deterministic flow-to-queue mapping.

    4. Busy polling (SO_BUSY_POLL) eliminates interrupt and context switch
       latency by having the application spin-poll the NIC driver directly.
       Saves 5-10 us per packet at the cost of 100% CPU on the polling core.

    5. Key sysctl settings for HFT: disable tcp_timestamps and tcp_sack to
       remove per-packet overhead; increase netdev_max_backlog to prevent
       silent drops; disable tcp_slow_start_after_idle to maintain cwnd.

    6. Tuning is holistic: NIC settings, kernel parameters, CPU isolation,
       memory pinning, and NUMA awareness must all be configured together.
       A single misconfiguration (e.g., IRQ on wrong NUMA node) can negate
       all other optimizations.

    7. Always monitor /proc/net/softnet_stat for drops, ethtool -S for NIC
       errors, and /proc/interrupts for IRQ distribution. Tuning without
       measurement is guesswork.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel "Scaling in the Linux Networking Stack" — RSS, RPS,
#   RFS, and XPS packet-steering to CPU cores —
#   https://docs.kernel.org/networking/scaling.html
# - Linux kernel NAPI doc — busy polling (SO_BUSY_POLL) and softirq
#   packet processing — https://docs.kernel.org/networking/napi.html
# - RFC 7323 — TCP Extensions for High Performance (window scaling
#   for high BDP; obsoletes RFC 1323) —
#   https://www.rfc-editor.org/rfc/rfc7323
# - ethtool(8) — NIC ring/offload/coalescing tuning —
#   https://man7.org/linux/man-pages/man8/ethtool.8.html
# =============================================================================
