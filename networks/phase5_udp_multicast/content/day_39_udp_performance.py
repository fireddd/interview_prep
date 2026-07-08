"""
Day 39: UDP Performance Tuning for High-Frequency Trading
==========================================================

Topics Covered:
    1. SO_RCVBUF sizing (why the default is too small for market data)
    2. Detecting packet drops (socket stats, /proc/net/udp)
    3. Kernel timestamps (SO_TIMESTAMP, SO_TIMESTAMPNS, hardware timestamps)
    4. Busy polling (SO_BUSY_POLL) and interrupt coalescing
    5. Batch receives (recvmmsg) vs individual recv
    6. RSS (Receive Side Scaling) for multicast
    7. CPU affinity for receive threads
    8. PACKET_RX_RING and kernel bypass

=============================================================================
SECTION 1: SO_RCVBUF SIZING
=============================================================================

The kernel allocates a receive buffer for each UDP socket. When packets
arrive faster than the application can read them, the buffer fills up
and the kernel SILENTLY DROPS packets -- no error, no notification
to the sender.

    Default SO_RCVBUF on Linux: 212992 bytes (208 KB)
    Maximum without privileges:  212992 bytes (net.core.rmem_max)

For a market data feed sending 1000 packets/sec at 1400 bytes each:

    Incoming rate:  1,400,000 bytes/sec = 1.4 MB/sec
    Buffer holds:   212,992 / 1400 = ~152 packets = ~152 ms of data

If your application stalls for 200ms (GC pause, page fault, context
switch), you WILL lose packets.

    +---------------------------------------------------------------+
    |  NIC                                                          |
    |  Incoming UDP packets                                         |
    +-------+-------+-------+-------+-------+-------+-------+------+
            |       |       |       |       |       |       |
            v       v       v       v       v       v       v
    +---------------------------------------------------------------+
    |  Kernel Socket Receive Buffer (SO_RCVBUF)                     |
    |  [pkt1][pkt2][pkt3][pkt4][pkt5][pkt6].....[pktN]             |
    |                                                               |
    |  When full --> NEW PACKETS SILENTLY DROPPED                   |
    +---------------------------------------------------------------+
            |
            v  (application calls recv/recvfrom)
    +---------------------------------------------------------------+
    |  Userspace Application                                        |
    +---------------------------------------------------------------+

HFT buffer sizing rule of thumb:
    - 10 Gbps feed, 1400-byte packets: ~890,000 pkt/sec
    - Want 100ms buffer: 890,000 * 0.1 * 1400 = ~125 MB
    - Set SO_RCVBUF to 128 MB (requires root or sysctl tuning)
    - Also set net.core.rmem_max=134217728 in sysctl

INTERVIEW: Q: Why not just set SO_RCVBUF to 1 GB?
INTERVIEW: A: Two reasons. (1) Memory: each socket buffer consumes real
    kernel memory. With 50 multicast feeds, that is 50 GB of kernel
    memory. (2) Latency: a large buffer means stale data sits longer
    before being read. In HFT, you want a buffer large enough to
    survive brief stalls (GC, scheduling) but not so large that you
    are processing data that is seconds old. The goal is NEVER to need
    the buffer -- process packets faster than they arrive -- but have
    enough headroom for worst-case jitter.


=============================================================================
SECTION 2: DETECTING PACKET DROPS
=============================================================================

Linux provides several ways to detect UDP packet loss:

1. /proc/net/udp -- per-socket drop counter
    $ cat /proc/net/udp
    sl  local_address rem_address   ... drops
    0:  00000000:1F90 00000000:0000 ... 847

2. /proc/net/snmp -- system-wide UDP stats
    $ cat /proc/net/snmp | grep Udp:
    Udp: InDatagrams NoPorts InErrors OutDatagrams RcvbufErrors SndbufErrors
    Udp: 123456789   0       847      98765432     847          0

    RcvbufErrors = packets dropped because SO_RCVBUF was full
    InErrors     = includes RcvbufErrors plus checksum errors

3. SO_RXQ_OVFL socket option (Linux-specific)
    setsockopt(fd, SOL_SOCKET, SO_RXQ_OVFL, 1)
    Then recvmsg() returns the drop counter in the control message.
    This gives you per-recv drop detection.

    +--------------------+     +---------------------+
    | Application calls  |     | Kernel returns      |
    | recvmsg() with     | --> | data + ancillary    |
    | SO_RXQ_OVFL set    |     | msg with drop count |
    +--------------------+     +---------------------+

4. ethtool -S <interface> -- NIC-level drop stats
    rx_missed_errors, rx_fifo_errors, rx_no_buffer_count

INTERVIEW: Q: Your multicast feed receiver is missing sequence numbers.
    How do you determine WHERE the drops are happening?
INTERVIEW: A: Work from the bottom up. (1) Check NIC stats with
    ethtool -S for ring buffer overflows. (2) Check /proc/net/snmp
    for kernel-level RcvbufErrors. (3) Check /proc/net/udp for
    per-socket drops. (4) Check application-level sequence number gaps.
    If ethtool shows drops, the NIC ring buffer is too small or
    interrupts are not being serviced fast enough. If /proc/net/snmp
    shows RcvbufErrors, increase SO_RCVBUF. If only the application
    sees gaps, the sender or network is dropping.


=============================================================================
SECTION 3: KERNEL TIMESTAMPS
=============================================================================

Measuring when a packet ACTUALLY arrived at the NIC vs when your
application read it reveals queuing latency in the kernel.

Timestamp options (increasing precision):
    SO_TIMESTAMP      -- microsecond resolution, software timestamp
    SO_TIMESTAMPNS    -- nanosecond resolution, software timestamp
    SO_TIMESTAMPING   -- hardware timestamps (NIC-generated)

    +-------------------------------------------------------------------+
    | Timestamp Source   | Resolution  | Latency Included               |
    +--------------------+-------------+--------------------------------+
    | Application clock  | varies      | NIC + driver + kernel + sched  |
    | SO_TIMESTAMP       | ~1 us       | NIC + driver (partial)         |
    | SO_TIMESTAMPNS     | ~1 ns       | NIC + driver (partial)         |
    | HW timestamp (NIC) | ~1 ns       | NONE (stamped at NIC)          |
    +--------------------+-------------+--------------------------------+

    Timeline of a packet arriving:

    NIC receives frame    Kernel processes      App calls recv()
    |                     |                     |
    v                     v                     v
    [---NIC delay---][--kernel stack--][--scheduling--]
    ^                ^                              ^
    HW timestamp     SW timestamp                   App timestamp
    (SO_TIMESTAMPING) (SO_TIMESTAMPNS)              (time.time())

Hardware timestamps require NIC support (Intel X710, Mellanox ConnectX,
Solarflare). Use ethtool -T <iface> to check capabilities.

INTERVIEW: Q: How do you measure the latency between market data
    arriving at your NIC and your application processing it?
INTERVIEW: A: Enable SO_TIMESTAMPING with hardware receive timestamps.
    Compare the NIC hardware timestamp to the application timestamp
    taken immediately after recvmsg() returns. The difference is your
    kernel-to-userspace latency (kernel stack + scheduling + syscall).
    This typically ranges from 1-50 microseconds on a tuned system
    to milliseconds on an untuned one. Kernel bypass eliminates this
    entirely, achieving sub-microsecond NIC-to-application latency.


=============================================================================
SECTION 4: BUSY POLLING AND INTERRUPT COALESCING
=============================================================================

Normal packet receive path:
    1. Packet arrives at NIC
    2. NIC raises hardware interrupt
    3. Kernel interrupt handler schedules NAPI softirq
    4. Softirq runs, moves packets from NIC ring to socket buffer
    5. Application is woken up (if blocked in recv)

This path has two sources of latency:
    - Interrupt coalescing: NIC waits to batch interrupts (saves CPU)
    - Scheduling: kernel must context-switch to the application

    Normal path (interrupt-driven):
    +-----+     +-------+     +---------+     +-----+
    | NIC | --> | IRQ   | --> | softirq | --> | App |
    +-----+     +-------+     +---------+     +-----+
    |<-- coalesce -->|<-- schedule -->|<-- wake -->|

    Busy polling path (SO_BUSY_POLL):
    +-----+                          +-----+
    | NIC | <--- poll directly ----> | App |
    +-----+                          +-----+
    Application spins, checking NIC directly. No IRQ, no scheduling.

SO_BUSY_POLL:
    setsockopt(fd, SOL_SOCKET, SO_BUSY_POLL, 50)  # poll for 50 usec
    When recv() is called, the kernel polls the NIC driver directly
    for up to 50 microseconds before falling back to blocking.
    Reduces latency by 5-20 microseconds but burns CPU.

Interrupt coalescing (ethtool -C):
    ethtool -C eth0 rx-usecs 0 rx-frames 1
    Disables coalescing: interrupt on every single packet.
    Lowest latency but highest CPU usage.

    +------------------------------------------------------------------+
    | Setting              | Latency    | CPU Usage  | HFT Use         |
    +------------------------------------------------------+-----------+
    | Default coalescing   | 50-200 us  | Low        | Never           |
    | rx-usecs 0           | 5-20 us    | Medium     | Common          |
    | SO_BUSY_POLL         | 2-10 us    | High       | Common          |
    | Kernel bypass        | <1 us      | Dedicated  | Best practice   |
    +------------------------------------------------------+-----------+

INTERVIEW: Q: What is the tradeoff between SO_BUSY_POLL and interrupt
    coalescing?
INTERVIEW: A: They are opposite ends of the same spectrum. Interrupt
    coalescing batches interrupts to save CPU at the cost of latency.
    SO_BUSY_POLL eliminates interrupt overhead by having the application
    spin-poll the NIC, burning CPU to reduce latency. In HFT, you
    typically disable coalescing AND enable busy polling, dedicating
    entire CPU cores to network receive. The ultimate extension is
    kernel bypass, where the application polls the NIC directly in
    userspace with zero kernel involvement.


=============================================================================
SECTION 5: BATCH RECEIVES (recvmmsg)
=============================================================================

recvmmsg() is a Linux syscall that receives multiple messages in a
single system call, amortizing syscall overhead.

    Individual recv (N syscalls for N packets):
    +------+     +------+     +------+     +------+
    | recv | --> | recv | --> | recv | --> | recv | ...
    +------+     +------+     +------+     +------+
    Each call: ~200ns syscall overhead

    Batch recvmmsg (1 syscall for N packets):
    +----------------------------------------------+
    |           recvmmsg (N messages)               |
    +----------------------------------------------+
    One call: ~200ns overhead total, not per-packet

    Throughput improvement: 20-40% for high packet rates
    Latency tradeoff: must wait for batch to fill OR use timeout

INTERVIEW: Q: When would you NOT want to use recvmmsg()?
INTERVIEW: A: When latency matters more than throughput (which is
    almost always in HFT). recvmmsg() can add latency if you wait for
    a full batch. Use it only when you are processing high-rate feeds
    where the batch fills in microseconds, or when you are limited by
    syscall overhead. With kernel bypass, recvmmsg() is irrelevant
    because you poll packets directly from a ring buffer with no
    syscall at all.


=============================================================================
SECTION 6: RSS, CPU AFFINITY, AND PACKET_RX_RING
=============================================================================

RSS (Receive Side Scaling):
    NICs hash incoming packets to distribute across multiple RX queues.
    Each queue is serviced by a different CPU core.

    +--------+     +---------+     +-------+
    | NIC    | --> | Queue 0 | --> | CPU 0 |
    | hashes |     +---------+     +-------+
    | packets|     +---------+     +-------+
    |        | --> | Queue 1 | --> | CPU 1 |
    |        |     +---------+     +-------+
    |        |     +---------+     +-------+
    |        | --> | Queue 2 | --> | CPU 2 |
    +--------+     +---------+     +-------+

    Problem for multicast: all subscribers get the SAME packets,
    and the hash might send all multicast traffic to ONE queue/CPU.
    Solution: ethtool -N / ntuple filters to steer specific multicast
    groups to specific queues.

CPU affinity:
    Pin the receive thread to the same CPU core that services the
    NIC RX queue. This keeps data in L1/L2 cache.

    taskset -c 3 ./market_data_receiver    # pin to core 3
    ethtool -N eth0 flow-type udp4 dst-port 12345 action 3  # queue 3
    echo 3 > /proc/irq/<NIC_IRQ>/smp_affinity_list  # IRQ to core 3

    Misaligned affinity causes cache thrashing: data enters cache on
    the core handling the IRQ, then must be transferred to the core
    running the application. This adds 5-20 microseconds.

PACKET_RX_RING (AF_PACKET):
    Memory-mapped ring buffer shared between kernel and userspace.
    Packets are placed directly into the ring; application reads them
    without a copy. Predecessor to full kernel bypass.

    +----+----+----+----+----+----+----+----+
    | P1 | P2 | P3 |    |    |    |    |    |  <-- mmap'd ring buffer
    +----+----+----+----+----+----+----+----+
      ^                   ^
      |                   |
    consumer            producer (kernel)
    (userspace)

INTERVIEW: Q: You have 10 multicast feeds on different groups. How do
    you architect the receiver for minimum latency?
INTERVIEW: A: (1) Use ethtool ntuple filters to steer each multicast
    group to a dedicated NIC RX queue. (2) Pin each RX queue's IRQ to
    a dedicated CPU core using /proc/irq/.../smp_affinity. (3) Run one
    receiver thread per feed, pinned to the same core as its RX queue
    using taskset/sched_setaffinity. (4) Isolate those cores from the
    kernel scheduler using isolcpus boot parameter. (5) Disable
    interrupt coalescing. (6) Set SO_RCVBUF large enough for worst-case
    stalls. (7) Consider kernel bypass (ef_vi, DPDK) for the most
    latency-critical feeds.

INTERVIEW: Q: What is the difference between PACKET_RX_RING and DPDK?
INTERVIEW: A: PACKET_RX_RING uses AF_PACKET sockets with mmap to
    reduce copies but still goes through the kernel network stack for
    protocol processing. The kernel writes packets into a shared ring
    buffer. DPDK bypasses the kernel entirely: the NIC's RX queue is
    mapped directly into userspace via UIO/VFIO, and the application
    polls the hardware ring buffer with no kernel involvement at all.
    DPDK achieves sub-microsecond latency; PACKET_RX_RING typically
    adds 5-10 microseconds of kernel overhead.
"""

import os
import sys
import time
import socket
import struct
import ctypes
import select


# =============================================================================
# DEMO 1: SO_RCVBUF Sizing
# =============================================================================

def demo_1_rcvbuf_sizing():
    """Demonstrate SO_RCVBUF get/set and calculate packet capacity."""
    print("=" * 70)
    print("DEMO 1: SO_RCVBUF Sizing -- How Many Packets Fit?")
    print("=" * 70)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    # Get default buffer size
    default_rcvbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    print(f"\n  Default SO_RCVBUF:    {default_rcvbuf:>12,} bytes "
          f"({default_rcvbuf / 1024:.0f} KB)")

    # Note: Linux doubles the value you set (for bookkeeping overhead)
    # macOS does not double it
    platform_note = "macOS" if sys.platform == "darwin" else "Linux"
    print(f"  Platform:             {platform_note}")

    # Calculate how many typical market data packets fit
    packet_sizes = [64, 256, 512, 1024, 1400]
    print(f"\n  Packets that fit in default buffer ({default_rcvbuf:,} bytes):")
    print(f"  {'Packet Size':>14}  {'Packets Fit':>12}  {'Buffer Duration @ 1K pkt/s':>28}")
    print(f"  {'-'*14}  {'-'*12}  {'-'*28}")

    for pkt_size in packet_sizes:
        # Kernel adds ~256 bytes overhead per packet (sk_buff metadata)
        effective_size = pkt_size + 256
        packets_fit = default_rcvbuf // effective_size
        duration_ms = packets_fit  # at 1000 pkt/sec, each packet = 1ms
        print(f"  {pkt_size:>10} B    {packets_fit:>10,}    "
              f"{duration_ms:>10,} ms ({duration_ms / 1000:.2f} sec)")

    # Try setting a larger buffer
    target_sizes = [
        (1 * 1024 * 1024, "1 MB"),
        (8 * 1024 * 1024, "8 MB"),
        (64 * 1024 * 1024, "64 MB"),
        (128 * 1024 * 1024, "128 MB"),
    ]

    print(f"\n  Attempting to set larger buffer sizes:")
    print(f"  {'Requested':>12}  {'Actual':>12}  {'Status'}")
    print(f"  {'-'*12}  {'-'*12}  {'-'*20}")

    for size, label in target_sizes:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, size)
            actual = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
            status = "OK" if actual >= size else f"capped (rmem_max?)"
            print(f"  {label:>12}  {actual:>10,} B  {status}")
        except OSError as e:
            print(f"  {label:>12}  {'FAILED':>12}  {e}")

    # HFT sizing calculation
    print(f"\n  --- HFT Buffer Sizing Calculator ---")
    feeds = [
        ("Nasdaq ITCH",  500000, 100),   # 500K pkt/sec, 100 byte avg
        ("CME MDP 3.0",  200000, 800),   # 200K pkt/sec, 800 byte avg
        ("NYSE Arca",    150000, 400),    # 150K pkt/sec, 400 byte avg
        ("Options OPRA", 1000000, 200),   # 1M pkt/sec, 200 byte avg
    ]

    print(f"\n  {'Feed':<16} {'Rate (pkt/s)':<14} {'Avg Size':<10} "
          f"{'MB/sec':<10} {'Buffer for 100ms'}")
    print(f"  {'-'*16} {'-'*14} {'-'*10} {'-'*10} {'-'*16}")

    for name, rate, avg_size in feeds:
        mbps = (rate * avg_size) / (1024 * 1024)
        buffer_100ms = int(rate * 0.1 * (avg_size + 256))
        print(f"  {name:<16} {rate:>12,}  {avg_size:>6} B   {mbps:>7.1f}   "
              f"{buffer_100ms / (1024*1024):>10.1f} MB")

    sock.close()
    print()


# =============================================================================
# DEMO 2: Packet Drop Detection
# =============================================================================

def demo_2_packet_drop_detection():
    """Simulate buffer overflow and demonstrate drop detection methods."""
    print("=" * 70)
    print("DEMO 2: Packet Drop Detection -- Simulating Overflows")
    print("=" * 70)

    # Create a UDP socket with a tiny buffer to force drops
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    # Set a very small receive buffer to make drops likely
    min_buf = 4096
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, min_buf)
    actual_buf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    print(f"\n  Receive buffer set to: {actual_buf:,} bytes")

    # Bind to a random port
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    print(f"  Bound to 127.0.0.1:{port}")

    # Create sender socket
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    # Blast packets to overflow the buffer
    packet_data = b"X" * 1024  # 1KB packets
    num_sent = 0
    target_send = 200

    print(f"\n  Sending {target_send} packets of {len(packet_data)} bytes each...")
    print(f"  Buffer can hold approximately {actual_buf // (len(packet_data) + 256)} packets")

    for i in range(target_send):
        seq_bytes = struct.pack("!I", i) + packet_data
        try:
            sender.sendto(seq_bytes, ("127.0.0.1", port))
            num_sent += 1
        except OSError:
            break

    # Brief pause to let kernel process
    time.sleep(0.05)

    # Now read what we can
    sock.setblocking(False)
    received_seqs = []
    while True:
        try:
            data, addr = sock.recvfrom(65535)
            seq = struct.unpack("!I", data[:4])[0]
            received_seqs.append(seq)
        except BlockingIOError:
            break

    num_received = len(received_seqs)
    num_dropped = num_sent - num_received

    print(f"\n  --- Results ---")
    print(f"  Packets sent:     {num_sent:>6}")
    print(f"  Packets received: {num_received:>6}")
    print(f"  Packets dropped:  {num_dropped:>6} "
          f"({num_dropped / num_sent * 100:.1f}% loss)" if num_sent > 0 else "")

    # Check for sequence gaps
    if received_seqs:
        expected = set(range(num_sent))
        received_set = set(received_seqs)
        missing = sorted(expected - received_set)
        if missing:
            # Show first and last few missing
            if len(missing) > 10:
                shown = missing[:5] + ["..."] + missing[-5:]
            else:
                shown = missing
            print(f"  Missing sequences: {shown}")
            print(f"  First received:    {received_seqs[0]}")
            print(f"  Last received:     {received_seqs[-1]}")
        else:
            print(f"  No sequence gaps detected (buffer was large enough)")

    # Show how to check /proc/net/udp on Linux
    print(f"\n  --- Drop Detection Methods (Linux) ---")
    print(f"  1. /proc/net/udp:")
    print(f"     $ cat /proc/net/udp | grep {port:04X}")
    print(f"     Last column shows cumulative drop count per socket")
    print(f"")
    print(f"  2. /proc/net/snmp:")
    print(f"     $ grep Udp /proc/net/snmp")
    print(f"     Look at RcvbufErrors (buffer full) and InErrors (total)")
    print(f"")
    print(f"  3. SO_RXQ_OVFL (per-recvmsg drop counter):")
    print(f"     setsockopt(fd, SOL_SOCKET, SO_RXQ_OVFL, 1)")
    print(f"     recvmsg() returns drop count in ancillary data")
    print(f"")
    print(f"  4. NIC-level stats:")
    print(f"     $ ethtool -S eth0 | grep -i drop")
    print(f"     $ ethtool -S eth0 | grep -i miss")

    # Try reading /proc/net/udp if available (Linux only)
    proc_udp = "/proc/net/udp"
    if os.path.exists(proc_udp):
        print(f"\n  --- Live /proc/net/udp (first 5 lines) ---")
        try:
            with open(proc_udp, "r") as f:
                for i, line in enumerate(f):
                    if i < 5:
                        print(f"    {line.rstrip()}")
        except PermissionError:
            print(f"    (permission denied)")
    else:
        print(f"\n  [Note: /proc/net/udp not available on {sys.platform}]")
        print(f"  On Linux, this file shows per-socket drop counts in the last column.")

    sender.close()
    sock.close()
    print()


# =============================================================================
# DEMO 3: Kernel Timestamp Retrieval
# =============================================================================

def demo_3_kernel_timestamps():
    """Demonstrate kernel timestamp retrieval via socket options."""
    print("=" * 70)
    print("DEMO 3: Kernel Timestamps -- Measuring Receive Latency")
    print("=" * 70)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]

    # Try to enable SO_TIMESTAMP
    SO_TIMESTAMP = getattr(socket, "SO_TIMESTAMP", 29)  # Linux value
    timestamp_enabled = False
    try:
        sock.setsockopt(socket.SOL_SOCKET, SO_TIMESTAMP, 1)
        timestamp_enabled = True
        print(f"\n  SO_TIMESTAMP enabled on socket (port {port})")
    except OSError as e:
        print(f"\n  SO_TIMESTAMP not available: {e}")
        print(f"  Falling back to application-level timestamps")

    # Send some test packets
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    num_packets = 10

    app_timestamps = []
    kernel_timestamps = []

    print(f"\n  Sending {num_packets} packets and measuring timestamps...\n")
    print(f"  {'Seq':>4}  {'App Timestamp (us)':>22}  "
          f"{'Kernel TS (us)':>16}  {'Delta (us)':>12}")
    print(f"  {'-'*4}  {'-'*22}  {'-'*16}  {'-'*12}")

    for i in range(num_packets):
        send_time = time.monotonic()
        sender.sendto(struct.pack("!Id", i, send_time), ("127.0.0.1", port))

        if timestamp_enabled:
            try:
                # Use recvmsg to get ancillary data with timestamp
                data, ancdata, flags, addr = sock.recvmsg(4096, 1024)
                app_recv_time = time.monotonic()

                kernel_ts = None
                for cmsg_level, cmsg_type, cmsg_data in ancdata:
                    if cmsg_level == socket.SOL_SOCKET:
                        # Parse timeval struct (seconds, microseconds)
                        if len(cmsg_data) >= 16:
                            tv_sec, tv_usec = struct.unpack("ll", cmsg_data[:16])
                            kernel_ts = tv_sec + tv_usec / 1_000_000
                        elif len(cmsg_data) >= 8:
                            tv_sec, tv_usec = struct.unpack("ii", cmsg_data[:8])
                            kernel_ts = tv_sec + tv_usec / 1_000_000

                seq = struct.unpack("!I", data[:4])[0]
                app_us = app_recv_time * 1_000_000
                k_us = kernel_ts * 1_000_000 if kernel_ts else 0
                delta = (app_recv_time - send_time) * 1_000_000

                app_timestamps.append(app_recv_time)
                if kernel_ts:
                    kernel_timestamps.append(kernel_ts)

                k_display = f"{k_us:>16.1f}" if kernel_ts else f"{'N/A':>16}"
                print(f"  {seq:>4}  {app_us:>22.1f}  {k_display}  {delta:>12.1f}")

            except Exception as e:
                # Fallback: just recv
                data, addr = sock.recvfrom(4096)
                app_recv_time = time.monotonic()
                seq = struct.unpack("!I", data[:4])[0]
                delta = (app_recv_time - send_time) * 1_000_000
                print(f"  {seq:>4}  {app_recv_time*1e6:>22.1f}  {'(err)':>16}  {delta:>12.1f}")
        else:
            # No kernel timestamps, just measure application-level
            data, addr = sock.recvfrom(4096)
            app_recv_time = time.monotonic()
            seq = struct.unpack("!I", data[:4])[0]
            delta = (app_recv_time - send_time) * 1_000_000
            app_timestamps.append(app_recv_time)
            print(f"  {seq:>4}  {app_recv_time*1e6:>22.1f}  {'N/A':>16}  {delta:>12.1f}")

    # Summary
    if app_timestamps and len(app_timestamps) > 1:
        intervals = [app_timestamps[i+1] - app_timestamps[i]
                      for i in range(len(app_timestamps)-1)]
        avg_interval_us = sum(intervals) / len(intervals) * 1_000_000
        max_interval_us = max(intervals) * 1_000_000
        min_interval_us = min(intervals) * 1_000_000
        print(f"\n  --- Application Timestamp Jitter ---")
        print(f"  Avg inter-packet interval: {avg_interval_us:>10.1f} us")
        print(f"  Min inter-packet interval: {min_interval_us:>10.1f} us")
        print(f"  Max inter-packet interval: {max_interval_us:>10.1f} us")
        print(f"  Jitter (max-min):          {max_interval_us - min_interval_us:>10.1f} us")

    # Explain the timestamp hierarchy
    print(f"\n  --- Timestamp Hierarchy (best to worst for HFT) ---")
    print(f"  1. Hardware NIC timestamp  -- stamped in NIC ASIC, <10ns jitter")
    print(f"     Requires: Solarflare, Mellanox, Intel X710+ NICs")
    print(f"     Socket option: SO_TIMESTAMPING with SOF_TIMESTAMPING_RAW_HARDWARE")
    print(f"")
    print(f"  2. Kernel software timestamp (SO_TIMESTAMPNS) -- ~1us jitter")
    print(f"     Stamped when kernel processes the packet in softirq")
    print(f"     Does NOT include scheduling delay to wake application")
    print(f"")
    print(f"  3. Application timestamp (time.monotonic()) -- ~10-100us jitter")
    print(f"     Includes all kernel + scheduling + context switch delays")
    print(f"     Cheapest but least accurate; still used as sanity check")

    sender.close()
    sock.close()
    print()


# =============================================================================
# DEMO 4: Batch Receive Simulation (recvmmsg-style)
# =============================================================================

def demo_4_batch_receive():
    """Compare individual recv() vs batch receive performance."""
    print("=" * 70)
    print("DEMO 4: Batch Receive -- recvmmsg vs Individual recv()")
    print("=" * 70)

    # Simulate batch vs individual receive using regular recv calls
    # (actual recvmmsg requires C extension or ctypes on Linux)

    num_packets = 5000
    packet_data = struct.pack("!Q", 0) + b"M" * 100  # 108-byte packets

    # --- Setup: Create and fill a socket ---
    recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 * 1024 * 1024)
    recv_sock.bind(("127.0.0.1", 0))
    port = recv_sock.getsockname()[1]

    send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    print(f"\n  Sending {num_packets} packets of {len(packet_data)} bytes...")

    # Pre-send all packets
    for i in range(num_packets):
        pkt = struct.pack("!Q", i) + b"M" * 100
        send_sock.sendto(pkt, ("127.0.0.1", port))

    time.sleep(0.05)  # Let kernel buffer them

    # --- Test 1: Individual recv() ---
    recv_sock.setblocking(False)
    individual_packets = []
    t1_start = time.monotonic()

    while True:
        try:
            data, addr = recv_sock.recvfrom(65535)
            individual_packets.append(data)
        except BlockingIOError:
            break

    t1_end = time.monotonic()
    t1_duration = t1_end - t1_start
    t1_count = len(individual_packets)

    print(f"\n  --- Individual recv() ---")
    print(f"  Packets received:     {t1_count:>8,}")
    print(f"  Total time:           {t1_duration*1e6:>8.0f} us")
    if t1_count > 0:
        print(f"  Time per packet:      {t1_duration/t1_count*1e6:>8.2f} us")
        print(f"  Throughput:           {t1_count/t1_duration:>8,.0f} pkt/sec")
        print(f"  Syscalls:             {t1_count:>8,} (one per packet)")

    recv_sock.close()

    # --- Test 2: Batched recv() (simulating recvmmsg) ---
    recv_sock2 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    recv_sock2.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    recv_sock2.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 * 1024 * 1024)
    recv_sock2.bind(("127.0.0.1", 0))
    port2 = recv_sock2.getsockname()[1]

    for i in range(num_packets):
        pkt = struct.pack("!Q", i) + b"M" * 100
        send_sock.sendto(pkt, ("127.0.0.1", port2))

    time.sleep(0.05)

    recv_sock2.setblocking(False)
    batch_size = 64
    batch_packets = []
    batch_count = 0
    t2_start = time.monotonic()

    while True:
        batch = []
        for _ in range(batch_size):
            try:
                data, addr = recv_sock2.recvfrom(65535)
                batch.append(data)
            except BlockingIOError:
                break
        if not batch:
            break
        batch_count += 1
        batch_packets.extend(batch)

    t2_end = time.monotonic()
    t2_duration = t2_end - t2_start
    t2_count = len(batch_packets)

    print(f"\n  --- Batched recv() (batch_size={batch_size}) ---")
    print(f"  Packets received:     {t2_count:>8,}")
    print(f"  Total time:           {t2_duration*1e6:>8.0f} us")
    if t2_count > 0:
        print(f"  Time per packet:      {t2_duration/t2_count*1e6:>8.2f} us")
        print(f"  Throughput:           {t2_count/t2_duration:>8,.0f} pkt/sec")
        print(f"  Batch iterations:     {batch_count:>8,}")

    # Explanation of real recvmmsg
    print(f"\n  --- Real recvmmsg() on Linux ---")
    print(f"  recvmmsg(fd, msgvec, vlen=64, flags=0, timeout=NULL)")
    print(f"  - Single syscall receives up to 64 messages")
    print(f"  - Each message has its own iovec, address, control data")
    print(f"  - Returns number of messages actually received")
    print(f"  - Typical improvement: 20-40% throughput gain at high packet rates")
    print(f"")
    print(f"  C prototype:")
    print(f"    int recvmmsg(int sockfd, struct mmsghdr *msgvec,")
    print(f"                 unsigned int vlen, int flags,")
    print(f"                 struct timespec *timeout);")
    print(f"")
    print(f"  HFT consideration: recvmmsg reduces syscall overhead but")
    print(f"  adds latency if you wait for the batch to fill. Use a zero")
    print(f"  timeout or MSG_DONTWAIT flag. With kernel bypass (DPDK/ef_vi),")
    print(f"  batching is implicit -- you poll a ring buffer directly.")

    recv_sock2.close()
    send_sock.close()
    print()


# =============================================================================
# DEMO 5: UDP Performance Tuning Checklist
# =============================================================================

def demo_5_performance_tuning_checklist():
    """Show all setsockopt options and system tuning for UDP performance."""
    print("=" * 70)
    print("DEMO 5: UDP Performance Tuning Checklist")
    print("=" * 70)

    # Socket-level options
    socket_opts = [
        ("SO_RCVBUF", "SOL_SOCKET", "Receive buffer size",
         "Set to 64-128 MB for market data feeds",
         "setsockopt(fd, SOL_SOCKET, SO_RCVBUF, 128*1024*1024)"),

        ("SO_REUSEADDR", "SOL_SOCKET", "Allow address reuse",
         "Required for multiple processes on same multicast group",
         "setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, 1)"),

        ("SO_REUSEPORT", "SOL_SOCKET", "Allow port reuse with load balancing",
         "Kernel distributes packets across sockets on same port",
         "setsockopt(fd, SOL_SOCKET, SO_REUSEPORT, 1)"),

        ("SO_TIMESTAMP", "SOL_SOCKET", "Microsecond receive timestamps",
         "Kernel stamps each packet in softirq context",
         "setsockopt(fd, SOL_SOCKET, SO_TIMESTAMP, 1)"),

        ("SO_TIMESTAMPNS", "SOL_SOCKET", "Nanosecond receive timestamps",
         "Higher resolution than SO_TIMESTAMP",
         "setsockopt(fd, SOL_SOCKET, SO_TIMESTAMPNS, 1)"),

        ("SO_BUSY_POLL", "SOL_SOCKET", "Busy-poll timeout in microseconds",
         "Application polls NIC directly for N microseconds",
         "setsockopt(fd, SOL_SOCKET, SO_BUSY_POLL, 50)"),

        ("SO_INCOMING_CPU", "SOL_SOCKET", "Pin socket to CPU",
         "Ensures packets processed on specific core",
         "setsockopt(fd, SOL_SOCKET, SO_INCOMING_CPU, cpu_id)"),

        ("SO_RXQ_OVFL", "SOL_SOCKET", "Report drop count in ancillary data",
         "Detect drops per-recvmsg call",
         "setsockopt(fd, SOL_SOCKET, SO_RXQ_OVFL, 1)"),
    ]

    print(f"\n  === Socket-Level Options (setsockopt) ===\n")
    for name, level, desc, hft_note, example in socket_opts:
        print(f"  {name}")
        print(f"    Level:    {level}")
        print(f"    Purpose:  {desc}")
        print(f"    HFT use:  {hft_note}")
        print(f"    Example:  {example}")
        print()

    # IP-level options for multicast
    ip_opts = [
        ("IP_ADD_MEMBERSHIP", "Join multicast group",
         "struct ip_mreq with group addr and interface"),
        ("IP_MULTICAST_IF", "Set outgoing multicast interface",
         "Bind multicast to specific NIC"),
        ("IP_MULTICAST_TTL", "Set multicast TTL",
         "Usually 1 for local network"),
        ("IP_MULTICAST_LOOP", "Disable multicast loopback",
         "Set to 0 to avoid receiving own packets"),
    ]

    print(f"  === IP-Level Multicast Options ===\n")
    for name, desc, note in ip_opts:
        print(f"  {name:<24} {desc}")
        print(f"  {'':24} -> {note}")
        print()

    # System-level tuning (sysctl)
    sysctl_params = [
        ("net.core.rmem_max",       "134217728", "128 MB max SO_RCVBUF"),
        ("net.core.rmem_default",   "8388608",   "8 MB default SO_RCVBUF"),
        ("net.core.netdev_max_backlog", "300000", "Max packets queued per CPU"),
        ("net.core.netdev_budget",  "600",        "Max packets per softirq cycle"),
        ("net.core.busy_poll",      "50",         "Default busy poll timeout (us)"),
        ("net.core.busy_read",      "50",         "Busy read timeout (us)"),
        ("net.ipv4.udp_mem",        "large",      "UDP memory limits (pages)"),
    ]

    print(f"  === System Tuning (sysctl) ===\n")
    print(f"  {'Parameter':<40} {'Value':<14} {'Purpose'}")
    print(f"  {'-'*40} {'-'*14} {'-'*30}")
    for param, val, purpose in sysctl_params:
        print(f"  {param:<40} {val:<14} {purpose}")

    # NIC-level tuning (ethtool)
    ethtool_cmds = [
        ("ethtool -G eth0 rx 4096",
         "Increase NIC ring buffer to 4096 descriptors"),
        ("ethtool -C eth0 rx-usecs 0 rx-frames 1",
         "Disable interrupt coalescing (IRQ per packet)"),
        ("ethtool -L eth0 combined 8",
         "Set 8 RX/TX queue pairs for RSS"),
        ("ethtool -N eth0 flow-type udp4 dst-port 12345 action 3",
         "Steer UDP port 12345 to queue 3"),
        ("ethtool -K eth0 gro off lro off",
         "Disable GRO/LRO (causes jitter for small packets)"),
        ("ethtool -T eth0",
         "Show hardware timestamping capabilities"),
    ]

    print(f"\n  === NIC Tuning (ethtool) ===\n")
    for cmd, desc in ethtool_cmds:
        print(f"  $ {cmd}")
        print(f"    {desc}")
        print()

    # CPU and OS tuning
    os_tuning = [
        ("isolcpus=2,3,4,5", "boot param",
         "Isolate cores from scheduler for receive threads"),
        ("taskset -c 3 ./receiver", "command",
         "Pin process to core 3"),
        ("irqbalance --banirq=NIC_IRQ", "service",
         "Prevent irqbalance from moving NIC interrupts"),
        ("echo 3 > /proc/irq/XX/smp_affinity_list", "proc",
         "Pin NIC interrupt to core 3"),
        ("echo never > /sys/.../transparent_hugepage/enabled", "proc",
         "Disable THP to avoid page fault latency spikes"),
        ("mlockall(MCL_CURRENT | MCL_FUTURE)", "syscall",
         "Lock memory to prevent page faults"),
    ]

    print(f"  === OS / CPU Tuning ===\n")
    for setting, stype, desc in os_tuning:
        print(f"  [{stype:>10}]  {setting}")
        print(f"  {'':>13}  {desc}")
        print()

    # Demonstrate reading current socket options
    print(f"  === Current System Socket Defaults ===\n")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    checks = [
        (socket.SOL_SOCKET, socket.SO_RCVBUF, "SO_RCVBUF"),
        (socket.SOL_SOCKET, socket.SO_SNDBUF, "SO_SNDBUF"),
    ]

    for level, opt, name in checks:
        try:
            val = sock.getsockopt(level, opt)
            print(f"  {name:<20} = {val:>12,} bytes ({val/1024:.0f} KB)")
        except OSError as e:
            print(f"  {name:<20} = ERROR: {e}")

    # Check platform-specific options
    for opt_name in ["SO_BUSY_POLL", "SO_REUSEPORT", "SO_INCOMING_CPU"]:
        if hasattr(socket, opt_name):
            try:
                val = sock.getsockopt(socket.SOL_SOCKET, getattr(socket, opt_name))
                print(f"  {opt_name:<20} = {val}")
            except OSError:
                print(f"  {opt_name:<20} = (available but not readable)")
        else:
            print(f"  {opt_name:<20} = (not available on {sys.platform})")

    sock.close()

    # The ultimate checklist
    print(f"\n  === HFT UDP Receive Checklist (Priority Order) ===\n")
    checklist = [
        "1.  Increase SO_RCVBUF to 64-128 MB (set rmem_max first)",
        "2.  Pin receive thread to dedicated isolated CPU core",
        "3.  Pin NIC RX queue IRQ to same core (or adjacent core)",
        "4.  Disable interrupt coalescing (ethtool -C rx-usecs 0)",
        "5.  Increase NIC ring buffer (ethtool -G rx 4096)",
        "6.  Enable SO_BUSY_POLL for lowest kernel-path latency",
        "7.  Disable GRO/LRO on the receive interface",
        "8.  Use ntuple filters to steer multicast to specific queues",
        "9.  Enable hardware timestamps (SO_TIMESTAMPING)",
        "10. Lock memory with mlockall to prevent page faults",
        "11. Disable transparent hugepages",
        "12. Monitor drops continuously (/proc/net/udp, ethtool -S)",
        "--- ULTIMATE: Use kernel bypass (DPDK, ef_vi, OpenOnload) ---",
    ]

    for item in checklist:
        print(f"  {item}")

    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 39: UDP PERFORMANCE TUNING FOR HIGH-FREQUENCY TRADING")
    print("=" * 70 + "\n")

    demo_1_rcvbuf_sizing()
    demo_2_packet_drop_detection()
    demo_3_kernel_timestamps()
    demo_4_batch_receive()
    demo_5_performance_tuning_checklist()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. SO_RCVBUF default (208 KB) holds only ~150ms of market data.
       Set it to 64-128 MB for HFT feeds. Always set net.core.rmem_max
       first, or the kernel silently caps your request.

    2. UDP drops are SILENT -- the sender never knows. Monitor drops
       at every layer: NIC (ethtool -S), kernel (/proc/net/snmp),
       per-socket (/proc/net/udp), and application (sequence gaps).
       A single missed packet can mean a missed trade or stale position.

    3. Kernel timestamps (SO_TIMESTAMP/SO_TIMESTAMPNS) reveal the
       latency between packet arrival and application processing.
       Hardware timestamps (SO_TIMESTAMPING) are the gold standard,
       showing exactly when the NIC received each frame with
       nanosecond precision.

    4. The interrupt-to-application path adds 5-50 microseconds of
       latency. SO_BUSY_POLL, disabled interrupt coalescing, and
       CPU affinity alignment can reduce this to 2-5 microseconds.
       Kernel bypass (DPDK, ef_vi) eliminates it entirely for
       sub-microsecond NIC-to-application delivery.

    5. CPU affinity alignment is critical: the receive thread, the
       NIC RX queue IRQ, and the application must all be on the
       same NUMA node (ideally the same core or adjacent cores)
       to avoid cross-NUMA memory access penalties of 40-100ns.

    6. The ultimate UDP performance stack in HFT is kernel bypass
       with dedicated cores, hardware timestamps, and zero-copy
       ring buffers. But even with kernel bypass, understanding
       the kernel path is essential -- it is your fallback, your
       monitoring layer, and what your competitors might be stuck on.
    """)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Cloudflare — How to receive a million packets per second: SO_RCVBUF,
#   RSS, recvmmsg, and CPU affinity applied to real UDP ingest —
#   https://blog.cloudflare.com/how-to-receive-a-million-packets/
# - Linux man page — recvmmsg(2): the batched-receive syscall that cuts
#   per-packet syscall overhead on a hot market-data socket —
#   https://man7.org/linux/man-pages/man2/recvmmsg.2.html
# - Linux kernel docs — Timestamping: SO_TIMESTAMP(NS) software stamps
#   and hardware (NIC) timestamps for latency measurement —
#   https://www.kernel.org/doc/html/latest/networking/timestamping.html
# =============================================================================
