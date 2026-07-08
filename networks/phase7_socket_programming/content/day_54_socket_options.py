"""
================================================================================
DAY 54 - SOCKET OPTIONS: setsockopt/getsockopt FOR HIGH-PERFORMANCE NETWORKING
================================================================================

Phase 7: Socket Programming | Socket Options Deep Dive

OVERVIEW
========
Socket options control low-level behavior of network sockets -- buffer sizes,
timing, protocol features, and kernel-level optimizations. In HFT, the
difference between default and tuned socket options can be tens of microseconds,
which translates directly to P&L.

Every socket option lives at a specific "level" (SOL_SOCKET for generic,
IPPROTO_TCP for TCP-specific, IPPROTO_IP for IP-layer) and is manipulated via
two syscalls:

    getsockopt(sockfd, level, optname) -> value
    setsockopt(sockfd, level, optname, value)

In Python:
    sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

=============================================================================
1. SO_REUSEADDR -- RECLAIM SOCKETS IN TIME_WAIT
=============================================================================

When a TCP connection closes, the side that sends the final FIN enters
TIME_WAIT state for 2*MSL (typically 60 seconds on Linux). During this window,
the kernel refuses to bind another socket to the same (address, port) pair.

    Server crash/restart:
    ---------------------
    [Server closes]  -->  TIME_WAIT (60s)  -->  [Port freed]
                          ^
                          "Address already in use" if you restart here

    With SO_REUSEADDR:
    ------------------
    [Server closes]  -->  TIME_WAIT (60s)
                          ^
                          New bind() succeeds immediately

INTERVIEW: Why does TIME_WAIT exist?
    To handle delayed duplicate packets from the old connection. Without it,
    a new connection on the same 4-tuple could receive stale data.

INTERVIEW: Is SO_REUSEADDR a security risk?
    On Linux, no -- it only allows binding when the existing socket is in
    TIME_WAIT. On some BSDs, it can allow port hijacking, which is why
    SO_EXCLUSIVEADDRUSE exists on Windows.

HFT RELEVANCE:
    Trading gateways restart frequently during development and after crashes.
    Without SO_REUSEADDR, you wait 60 seconds. In production, this means
    60 seconds of missed market data or inability to route orders.

=============================================================================
2. SO_REUSEPORT -- KERNEL-LEVEL LOAD BALANCING
=============================================================================

SO_REUSEPORT (Linux 3.9+) allows multiple sockets to bind to the same
(address, port). The kernel distributes incoming connections/datagrams
across all sockets using a hash of the source IP and port.

    Without SO_REUSEPORT:
    +------------------+
    | Single Process   |<--- All connections
    | (bottleneck)     |
    +------------------+

    With SO_REUSEPORT:
    +------------------+
    | Process 1        |<--- ~33% connections
    +------------------+
    +------------------+
    | Process 2        |<--- ~33% connections
    +------------------+
    +------------------+
    | Process 3        |<--- ~33% connections
    +------------------+
    Kernel distributes via hash(src_ip, src_port)

INTERVIEW: How does SO_REUSEPORT differ from SO_REUSEADDR?
    SO_REUSEADDR: allows re-binding to a port in TIME_WAIT state.
    SO_REUSEPORT: allows MULTIPLE active sockets on the SAME port
    simultaneously, with kernel-level load balancing.

HFT RELEVANCE:
    - Failover: standby process already bound to the port, instant takeover
    - Multicast receivers: multiple processes share the same group port
    - Market data fanout across CPU cores with zero user-space routing

=============================================================================
3. TCP_NODELAY -- DISABLE NAGLE'S ALGORITHM
=============================================================================

Nagle's algorithm (RFC 896) buffers small writes and coalesces them into
larger segments to reduce the number of packets on the wire:

    Without TCP_NODELAY (Nagle ON, default):
    -----------------------------------------
    write(10 bytes) --> [buffer, wait for ACK or more data]
    write(10 bytes) --> [coalesce with previous]
    ACK arrives     --> [send 20 bytes as one segment]
    Latency: up to 200ms (delayed ACK timer)

    With TCP_NODELAY (Nagle OFF):
    ------------------------------
    write(10 bytes) --> [send immediately as 10-byte segment]
    write(10 bytes) --> [send immediately as 10-byte segment]
    Latency: sub-microsecond kernel processing only

    The deadly interaction -- Nagle + Delayed ACK:

    Sender (Nagle ON)           Receiver (Delayed ACK)
    |                           |
    |--- 10 bytes ------------->|  (receiver waits to piggyback ACK)
    |                           |
    |   [waiting for ACK        |  [waiting 40ms to send ACK
    |    before sending         |   or piggyback on response]
    |    next data]             |
    |                           |
    |<---- ACK (after 40ms) ----|
    |                           |
    |--- next 10 bytes -------->|
    |                           |
    Total added latency: 40ms per round trip!

INTERVIEW: When would you NOT disable Nagle?
    Bulk data transfer (file transfer, backups) where throughput matters
    more than per-message latency. Nagle reduces header overhead by
    coalescing small writes into full MSS segments.

INTERVIEW: What is TCP_QUICKACK and how does it relate?
    TCP_QUICKACK disables delayed ACKs on the RECEIVER side. Combined
    with TCP_NODELAY on the sender, you eliminate both halves of the
    Nagle/delayed-ACK deadlock. Note: TCP_QUICKACK is Linux-only and
    must be re-set after each recv() as it is not a persistent option.

HFT RELEVANCE:
    TCP_NODELAY is NON-NEGOTIABLE for trading. Order messages are small
    (50-200 bytes) and latency-critical. A 40ms Nagle delay on an order
    could mean the difference between getting filled and missing a trade.
    Every HFT firm sets TCP_NODELAY on every trading socket.

=============================================================================
4. SO_RCVBUF / SO_SNDBUF -- BUFFER SIZE TUNING
=============================================================================

The kernel maintains send and receive buffers for each socket. These
buffers determine:
    - Maximum amount of in-flight data (throughput = buffer / RTT)
    - How much data can be received before the application reads it
    - TCP window size advertised to the peer

    Default vs Tuned buffers:

    Default (small buffer, e.g., 64KB):
    +--------+                              +--------+
    | Sender |====[  64KB window  ]========>|Receiver|
    +--------+                              +--------+
    Throughput = 64KB / 10ms RTT = 6.4 MB/s

    Tuned (large buffer, e.g., 4MB):
    +--------+                              +--------+
    | Sender |====[     4MB window      ]==>|Receiver|
    +--------+                              +--------+
    Throughput = 4MB / 10ms RTT = 400 MB/s

IMPORTANT: Linux doubles the value you set. If you setsockopt(SO_RCVBUF, 65536),
the kernel allocates 131072 bytes (2x) because half is for kernel bookkeeping.

    Bandwidth-Delay Product (BDP):
    Optimal buffer = Bandwidth * RTT
    Example: 10 Gbps link, 0.5 ms RTT
    BDP = 10e9/8 * 0.0005 = 625,000 bytes = ~610 KB

INTERVIEW: What happens if SO_RCVBUF is too small?
    TCP advertises a small receive window. The sender must pause after
    filling the window, causing throughput collapse. In extreme cases,
    TCP zero-window probes add seconds of delay.

HFT RELEVANCE:
    Market data bursts can be enormous (opening auction, economic releases).
    An undersized receive buffer causes packet drops and retransmits,
    adding milliseconds of latency precisely when speed matters most.

=============================================================================
5. SO_KEEPALIVE -- DEAD CONNECTION DETECTION
=============================================================================

TCP keepalive sends periodic probes on idle connections to detect dead peers:

    Keepalive timeline (Linux defaults):
    [Last data] ---(7200s wait)--- [Probe 1] ---(75s)--- [Probe 2] ...
                                   ^                      ^
                               TCP_KEEPIDLE            TCP_KEEPINTVL
                               (2 hours!)              (75 seconds)
    After TCP_KEEPCNT (9) failed probes --> connection reset

    Tuned for HFT:
    [Last data] ---(5s)--- [Probe 1] ---(1s)--- [Probe 2] ---(1s)--- [Reset]
                        TCP_KEEPIDLE=5    TCP_KEEPINTVL=1    TCP_KEEPCNT=3
    Dead peer detected in 5 + 3*1 = 8 seconds

INTERVIEW: Why not rely solely on application-level heartbeats?
    Application heartbeats detect dead peers faster and work across proxies
    that strip TCP keepalives. But TCP keepalive catches cases where the
    application is hung (deadlocked) but the kernel is still alive.
    Belt and suspenders: use BOTH.

HFT RELEVANCE:
    Exchange connections that silently die must be detected in seconds,
    not the default 2+ hours. A hung connection to an exchange means
    orders are being silently dropped -- catastrophic for a trading desk.

=============================================================================
6. SO_LINGER -- CONTROL CONNECTION TEARDOWN
=============================================================================

SO_LINGER controls what happens when close() is called on a socket that
still has data in its send buffer:

    Default (linger OFF):
    close() returns immediately. Kernel tries to send remaining data
    in the background. If it fails, data is silently lost.

    Linger ON, timeout > 0:
    close() BLOCKS for up to <timeout> seconds waiting for data to be
    sent and ACKed. If timeout expires, connection is RST'd.

    Linger ON, timeout = 0:
    close() sends RST immediately. No FIN, no TIME_WAIT, no graceful
    shutdown. Pending data is DISCARDED.

    struct linger {
        int l_onoff;    // 0 = off (default), 1 = on
        int l_linger;   // timeout in seconds
    };

INTERVIEW: When would you use linger with timeout=0?
    To avoid TIME_WAIT accumulation on a server handling many short-lived
    connections. But it is DANGEROUS: the peer receives RST and any
    unread data is lost. Only use when you are certain all data has been
    consumed by the peer.

=============================================================================
7. SO_TIMESTAMP -- KERNEL-LEVEL TIMESTAMPING
=============================================================================

SO_TIMESTAMP delivers a kernel timestamp as ancillary data (cmsg) with
each received packet:

    Normal recv():
    [NIC] --> [Kernel] --> [User space recv()]
                           ^ timestamp here (late, includes scheduling jitter)

    SO_TIMESTAMP:
    [NIC] --> [Kernel timestamp] --> [User space recvmsg()]
               ^                     ^
               timestamp here        delivered as cmsg ancillary data
               (much more accurate)

    Hardware timestamping (SO_TIMESTAMPING, requires NIC support):
    [NIC timestamp] --> [Kernel] --> [User space recvmsg()]
    ^
    timestamp here (nanosecond accuracy, no kernel jitter)

INTERVIEW: Why is SO_TIMESTAMP insufficient for HFT?
    SO_TIMESTAMP is set by the kernel when the packet is processed in
    the network stack, adding microseconds of jitter. Hardware timestamps
    (SO_TIMESTAMPING with SOF_TIMESTAMPING_RX_HARDWARE) are set by the
    NIC itself, providing nanosecond accuracy independent of CPU load.

HFT RELEVANCE:
    Latency measurement requires timestamps at the point closest to the
    wire. Firms use Solarflare/Mellanox NICs with hardware timestamping
    to measure one-way latency to exchanges with nanosecond precision.

=============================================================================
8. IP_TOS / DSCP -- QUALITY OF SERVICE MARKING
=============================================================================

IP_TOS sets the Type of Service byte in the IP header, used by routers
for QoS (traffic prioritization via DiffServ):

    IP Header TOS byte:
    +---+---+---+---+---+---+---+---+
    | DSCP (6 bits)     | ECN (2)   |
    +---+---+---+---+---+---+---+---+

    Common DSCP values:
    EF (Expedited Forwarding) = 0x2E = 46  --> lowest latency
    AF41 (Assured Forwarding)  = 0x22 = 34  --> high priority
    CS0 (Best Effort)          = 0x00 = 0   --> default

HFT RELEVANCE:
    Trading traffic marked as EF gets priority queuing in switches and
    routers. Some colocation providers honor DSCP markings for cross-
    connect traffic, shaving microseconds in congested conditions.

=============================================================================
KEY SOCKET OPTION SUMMARY TABLE
=============================================================================

    Level          Option          Default     HFT Setting    Purpose
    -----------    ------------    --------    -----------    ----------------
    SOL_SOCKET     SO_REUSEADDR   0 (off)     1 (on)         Fast restart
    SOL_SOCKET     SO_REUSEPORT   0 (off)     1 (on)         Load balance
    SOL_SOCKET     SO_RCVBUF      ~64KB       1-4 MB         Burst absorb
    SOL_SOCKET     SO_SNDBUF      ~64KB       256KB-1MB      Write batching
    SOL_SOCKET     SO_KEEPALIVE   0 (off)     1 (on)         Dead detect
    SOL_SOCKET     SO_LINGER      off         varies         Teardown ctrl
    SOL_SOCKET     SO_TIMESTAMP   0 (off)     1 (on)         Kernel tstamp
    IPPROTO_TCP    TCP_NODELAY    0 (off)     1 (on)         Disable Nagle
    IPPROTO_TCP    TCP_QUICKACK   0 (off)     1 (on)         Disable DelACK
    IPPROTO_IP     IP_TOS         0           0x2E (EF)      QoS marking

=============================================================================
KEY TAKEAWAYS
=============================================================================

1. TCP_NODELAY is the single most important socket option for HFT. Never
   run a trading socket without it.

2. SO_REUSEADDR should be set on every server socket. The "Address already
   in use" error during restart is unacceptable in production.

3. Buffer sizes (SO_RCVBUF/SO_SNDBUF) must be tuned to the bandwidth-delay
   product of your link. Too small = throughput collapse during bursts.

4. SO_KEEPALIVE with aggressive timers detects dead exchange connections
   in seconds rather than the default 2+ hours.

5. Hardware timestamps (SO_TIMESTAMPING) are the gold standard for latency
   measurement in HFT. Software timestamps add microseconds of jitter.

6. Always audit socket options at startup. Log the actual values returned
   by getsockopt -- the kernel may cap or double your requested values.

================================================================================
"""

import socket
import struct
import sys
import time
import threading
import os


# =============================================================================
# DEMO 1: SO_REUSEADDR -- Solving "Address already in use"
# =============================================================================

def demo_so_reuseaddr():
    """
    Demonstrate how SO_REUSEADDR prevents the dreaded "Address already in use"
    error when restarting a server quickly.

    Without SO_REUSEADDR, a socket in TIME_WAIT blocks rebinding for ~60 seconds.
    With it, the new socket can bind immediately.
    """
    print("=" * 70)
    print("DEMO 1: SO_REUSEADDR -- Solving 'Address already in use'")
    print("=" * 70)

    port = 19876

    # --- Without SO_REUSEADDR ---
    print("\n[1] Creating server socket WITHOUT SO_REUSEADDR...")
    sock1 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock1.bind(('127.0.0.1', port))
    sock1.listen(1)
    print(f"    Bound to 127.0.0.1:{port}")

    # Simulate a quick connect/disconnect to put socket in TIME_WAIT
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(('127.0.0.1', port))
    accepted, _ = sock1.accept()
    client.close()
    accepted.close()
    sock1.close()
    print("    Closed server socket (port may be in TIME_WAIT)")

    # Try to rebind WITHOUT SO_REUSEADDR
    sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock2.bind(('127.0.0.1', port))
        print("    Rebind succeeded (port was not in TIME_WAIT)")
    except OSError as e:
        print(f"    Rebind FAILED: {e}")
        print("    This is the 'Address already in use' problem!")
    finally:
        sock2.close()

    # --- With SO_REUSEADDR ---
    print("\n[2] Creating server socket WITH SO_REUSEADDR...")
    sock3 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock3.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    reuseaddr_val = sock3.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR)
    print(f"    SO_REUSEADDR = {reuseaddr_val}")

    try:
        sock3.bind(('127.0.0.1', port))
        sock3.listen(1)
        print(f"    Rebind SUCCEEDED on 127.0.0.1:{port}")
        print("    SO_REUSEADDR bypasses TIME_WAIT restriction")
    except OSError as e:
        print(f"    Unexpected error: {e}")
    finally:
        sock3.close()

    print("\n    TAKEAWAY: Always set SO_REUSEADDR on server sockets.")
    print("    In HFT, a 60-second wait on restart is unacceptable.")


# =============================================================================
# DEMO 2: TCP_NODELAY -- Effect on Small Message Latency
# =============================================================================

def demo_tcp_nodelay():
    """
    Measure the effect of TCP_NODELAY on small message latency.

    With Nagle enabled (default), small writes may be delayed up to 40ms
    waiting for an ACK. With TCP_NODELAY, each write is sent immediately.
    """
    print("\n" + "=" * 70)
    print("DEMO 2: TCP_NODELAY -- Small Message Latency")
    print("=" * 70)

    port = 19877
    message_count = 20
    message_size = 64  # Typical order message size in bytes

    results = {}

    def run_server(ready_event, nodelay):
        """Echo server that reflects messages back to the client."""
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(('127.0.0.1', port))
        srv.listen(1)
        ready_event.set()
        conn, _ = srv.accept()
        if nodelay:
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                conn.sendall(data)
        except Exception:
            pass
        finally:
            conn.close()
            srv.close()

    for nodelay in [False, True]:
        label = "TCP_NODELAY=1" if nodelay else "Nagle ON (default)"
        print(f"\n[{'2' if nodelay else '1'}] Testing with {label}...")

        ready = threading.Event()
        server_thread = threading.Thread(
            target=run_server, args=(ready, nodelay), daemon=True
        )
        server_thread.start()
        ready.wait()

        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if nodelay:
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client.connect(('127.0.0.1', port))

        payload = b'X' * message_size
        latencies = []

        # Warmup
        for _ in range(5):
            client.sendall(payload)
            client.recv(message_size)

        # Measure
        for i in range(message_count):
            start = time.perf_counter_ns()
            client.sendall(payload)
            response = client.recv(message_size)
            end = time.perf_counter_ns()
            latency_us = (end - start) / 1000.0
            latencies.append(latency_us)

        client.close()

        avg = sum(latencies) / len(latencies)
        min_lat = min(latencies)
        max_lat = max(latencies)
        results[label] = avg

        print(f"    Messages: {message_count} x {message_size} bytes")
        print(f"    Avg RTT:  {avg:.1f} us")
        print(f"    Min RTT:  {min_lat:.1f} us")
        print(f"    Max RTT:  {max_lat:.1f} us")

    print(f"\n    Nagle adds latency on small messages -- always disable")
    print(f"    for latency-sensitive trading applications.")
    print(f"    Set TCP_NODELAY on BOTH sides of the connection.")


# =============================================================================
# DEMO 3: Buffer Size Tuning (SO_RCVBUF / SO_SNDBUF)
# =============================================================================

def demo_buffer_tuning():
    """
    Read and modify SO_RCVBUF and SO_SNDBUF, demonstrating how the kernel
    may adjust (typically double) the requested values.
    """
    print("\n" + "=" * 70)
    print("DEMO 3: Buffer Size Tuning (SO_RCVBUF / SO_SNDBUF)")
    print("=" * 70)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Read defaults
    default_rcvbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    default_sndbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    print(f"\n[1] Default buffer sizes:")
    print(f"    SO_RCVBUF = {default_rcvbuf:>10,} bytes ({default_rcvbuf/1024:.0f} KB)")
    print(f"    SO_SNDBUF = {default_sndbuf:>10,} bytes ({default_sndbuf/1024:.0f} KB)")

    # Set custom sizes
    requested_sizes = [65536, 262144, 1048576, 4194304]  # 64KB, 256KB, 1MB, 4MB
    print(f"\n[2] Setting custom buffer sizes (kernel may adjust):")
    print(f"    {'Requested':>12}  {'Actual RCVBUF':>14}  {'Actual SNDBUF':>14}  {'Multiplier':>10}")
    print(f"    {'-'*12}  {'-'*14}  {'-'*14}  {'-'*10}")

    for size in requested_sizes:
        test_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            test_sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, size)
            test_sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, size)
            actual_rcv = test_sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
            actual_snd = test_sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
            rcv_mult = actual_rcv / size if size > 0 else 0
            print(f"    {size:>10,}B  {actual_rcv:>12,}B  {actual_snd:>12,}B  {rcv_mult:>8.1f}x")
        finally:
            test_sock.close()

    # BDP calculation
    print(f"\n[3] Bandwidth-Delay Product (BDP) Calculator:")
    scenarios = [
        ("Colo (same rack)", 10e9, 0.00005),    # 10Gbps, 50us RTT
        ("Same datacenter",  10e9, 0.0005),      # 10Gbps, 500us RTT
        ("Cross-region",     1e9,  0.020),        # 1Gbps, 20ms RTT
        ("Transatlantic",    1e9,  0.070),        # 1Gbps, 70ms RTT
    ]
    print(f"    {'Scenario':<22} {'Bandwidth':>10} {'RTT':>10} {'Optimal Buffer':>15}")
    print(f"    {'-'*22} {'-'*10} {'-'*10} {'-'*15}")
    for name, bw, rtt in scenarios:
        bdp = (bw / 8) * rtt
        bw_str = f"{bw/1e9:.0f} Gbps"
        rtt_str = f"{rtt*1000:.1f} ms" if rtt >= 0.001 else f"{rtt*1e6:.0f} us"
        print(f"    {name:<22} {bw_str:>10} {rtt_str:>10} {bdp:>13,.0f} B")

    sock.close()
    print(f"\n    TAKEAWAY: Set buffers to at least the BDP of your link.")
    print(f"    On Linux, the kernel doubles your value (half for bookkeeping).")
    print(f"    Check /proc/sys/net/core/rmem_max for the system-wide cap.")


# =============================================================================
# DEMO 4: SO_KEEPALIVE Configuration
# =============================================================================

def demo_keepalive():
    """
    Configure TCP keepalive parameters to detect dead connections quickly.

    Default keepalive timers are far too slow for HFT (2 hours idle before
    first probe). We tune them to detect dead peers in seconds.
    """
    print("\n" + "=" * 70)
    print("DEMO 4: SO_KEEPALIVE Configuration")
    print("=" * 70)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Check default keepalive state
    keepalive = sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)
    print(f"\n[1] Default SO_KEEPALIVE = {keepalive} ({'enabled' if keepalive else 'disabled'})")

    # Enable keepalive
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    keepalive = sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)
    print(f"    After enabling:  SO_KEEPALIVE = {keepalive}")

    # Platform-specific keepalive tuning
    print(f"\n[2] Platform-specific keepalive parameters:")

    # TCP_KEEPIDLE / TCP_KEEPALIVE (macOS uses different name)
    if hasattr(socket, 'TCP_KEEPIDLE'):
        # Linux
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 5)
            idle = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE)
            print(f"    TCP_KEEPIDLE  = {idle}s (time before first probe)")
        except OSError as e:
            print(f"    TCP_KEEPIDLE  = not settable: {e}")
    elif sys.platform == 'darwin':
        # macOS uses TCP_KEEPALIVE for the idle time
        TCP_KEEPALIVE_MACOS = 0x10  # Value on macOS
        try:
            sock.setsockopt(socket.IPPROTO_TCP, TCP_KEEPALIVE_MACOS, 5)
            idle = sock.getsockopt(socket.IPPROTO_TCP, TCP_KEEPALIVE_MACOS)
            print(f"    TCP_KEEPALIVE (macOS idle) = {idle}s")
        except OSError as e:
            print(f"    TCP_KEEPALIVE (macOS) = not settable: {e}")

    if hasattr(socket, 'TCP_KEEPINTVL'):
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 1)
            intvl = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL)
            print(f"    TCP_KEEPINTVL = {intvl}s (interval between probes)")
        except OSError as e:
            print(f"    TCP_KEEPINTVL = not settable: {e}")

    if hasattr(socket, 'TCP_KEEPCNT'):
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
            cnt = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT)
            print(f"    TCP_KEEPCNT   = {cnt} (probes before giving up)")
        except OSError as e:
            print(f"    TCP_KEEPCNT   = not settable: {e}")

    # Calculate detection time
    idle_time = 5
    interval = 1
    count = 3
    detection_time = idle_time + (interval * count)
    print(f"\n[3] Dead peer detection time:")
    print(f"    Default: ~7200 + 75*9 = 7875 seconds (>2 hours)")
    print(f"    Tuned:   {idle_time} + {interval}*{count} = {detection_time} seconds")
    print(f"    Improvement: {7875/detection_time:.0f}x faster detection")

    # Comparison table
    print(f"\n[4] Keepalive configuration comparison:")
    print(f"    {'Parameter':<18} {'Default':>12} {'HFT Tuned':>12} {'Aggressive':>12}")
    print(f"    {'-'*18} {'-'*12} {'-'*12} {'-'*12}")
    print(f"    {'KEEPIDLE':<18} {'7200s':>12} {'5s':>12} {'1s':>12}")
    print(f"    {'KEEPINTVL':<18} {'75s':>12} {'1s':>12} {'1s':>12}")
    print(f"    {'KEEPCNT':<18} {'9':>12} {'3':>12} {'2':>12}")
    print(f"    {'Detection':<18} {'~131 min':>12} {'8s':>12} {'3s':>12}")

    sock.close()
    print(f"\n    TAKEAWAY: Always tune keepalive for trading connections.")
    print(f"    Use BOTH TCP keepalive and application-level heartbeats.")


# =============================================================================
# DEMO 5: Reading and Setting Multiple Socket Options
# =============================================================================

def demo_all_options():
    """
    Comprehensive audit of socket options -- read all available options and
    display their current values. This is what a trading system should log
    at startup to verify socket configuration.
    """
    print("\n" + "=" * 70)
    print("DEMO 5: Socket Option Audit (Read/Set Multiple Options)")
    print("=" * 70)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # SOL_SOCKET level options
    sol_options = [
        ("SO_REUSEADDR",  socket.SO_REUSEADDR,  None),
        ("SO_KEEPALIVE",  socket.SO_KEEPALIVE,   None),
        ("SO_RCVBUF",     socket.SO_RCVBUF,      None),
        ("SO_SNDBUF",     socket.SO_SNDBUF,      None),
        ("SO_ERROR",      socket.SO_ERROR,        None),
        ("SO_TYPE",       socket.SO_TYPE,         None),
    ]

    if hasattr(socket, 'SO_REUSEPORT'):
        sol_options.append(("SO_REUSEPORT", socket.SO_REUSEPORT, None))

    print(f"\n[1] SOL_SOCKET level options:")
    print(f"    {'Option':<20} {'Value':>12} {'Description'}")
    print(f"    {'-'*20} {'-'*12} {'-'*30}")
    for name, opt, _ in sol_options:
        try:
            val = sock.getsockopt(socket.SOL_SOCKET, opt)
            desc = ""
            if "BUF" in name:
                desc = f"({val/1024:.0f} KB)"
            elif "TYPE" in name:
                type_map = {1: "STREAM", 2: "DGRAM", 3: "RAW"}
                desc = type_map.get(val, f"type={val}")
            elif val in (0, 1):
                desc = "enabled" if val else "disabled"
            print(f"    {name:<20} {val:>12} {desc}")
        except OSError:
            print(f"    {name:<20} {'N/A':>12} (not available)")

    # TCP level options
    tcp_options = [
        ("TCP_NODELAY", socket.TCP_NODELAY),
    ]
    if hasattr(socket, 'TCP_KEEPIDLE'):
        tcp_options.append(("TCP_KEEPIDLE", socket.TCP_KEEPIDLE))
    if hasattr(socket, 'TCP_KEEPINTVL'):
        tcp_options.append(("TCP_KEEPINTVL", socket.TCP_KEEPINTVL))
    if hasattr(socket, 'TCP_KEEPCNT'):
        tcp_options.append(("TCP_KEEPCNT", socket.TCP_KEEPCNT))

    # TCP_MAXSEG
    tcp_options.append(("TCP_MAXSEG", socket.TCP_MAXSEG))

    print(f"\n[2] IPPROTO_TCP level options:")
    print(f"    {'Option':<20} {'Value':>12} {'Description'}")
    print(f"    {'-'*20} {'-'*12} {'-'*30}")
    for name, opt in tcp_options:
        try:
            val = sock.getsockopt(socket.IPPROTO_TCP, opt)
            desc = ""
            if "NODELAY" in name:
                desc = "Nagle disabled" if val else "Nagle enabled"
            elif "IDLE" in name:
                desc = f"({val}s before first probe)"
            elif "INTVL" in name:
                desc = f"({val}s between probes)"
            elif "CNT" in name:
                desc = f"({val} probes before reset)"
            elif "MAXSEG" in name:
                desc = f"(MSS = {val} bytes)"
            print(f"    {name:<20} {val:>12} {desc}")
        except OSError:
            print(f"    {name:<20} {'N/A':>12} (not available)")

    # --- Configure for HFT ---
    print(f"\n[3] Applying HFT socket configuration...")
    hft_config = [
        (socket.SOL_SOCKET,   socket.SO_REUSEADDR,  1,       "SO_REUSEADDR"),
        (socket.SOL_SOCKET,   socket.SO_KEEPALIVE,   1,       "SO_KEEPALIVE"),
        (socket.SOL_SOCKET,   socket.SO_RCVBUF,      1048576, "SO_RCVBUF"),
        (socket.SOL_SOCKET,   socket.SO_SNDBUF,      262144,  "SO_SNDBUF"),
        (socket.IPPROTO_TCP,  socket.TCP_NODELAY,    1,       "TCP_NODELAY"),
    ]

    for level, opt, val, name in hft_config:
        try:
            sock.setsockopt(level, opt, val)
            actual = sock.getsockopt(level, opt)
            status = "OK" if actual > 0 else "WARN"
            extra = ""
            if "BUF" in name:
                extra = f" (requested {val/1024:.0f}KB, got {actual/1024:.0f}KB)"
            print(f"    [{status}] {name:<16} = {actual}{extra}")
        except OSError as e:
            print(f"    [FAIL] {name:<16}: {e}")

    # IP_TOS / DSCP
    print(f"\n[4] IP_TOS / DSCP configuration:")
    dscp_values = {
        "Best Effort (CS0)":         0x00,
        "Assured Fwd (AF41)":        0x88,  # AF41 = DSCP 34 << 2
        "Expedited Fwd (EF)":        0xB8,  # EF = DSCP 46 << 2
    }
    for name, tos_val in dscp_values.items():
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, tos_val)
            actual = sock.getsockopt(socket.IPPROTO_IP, socket.IP_TOS)
            print(f"    {name:<28} TOS=0x{tos_val:02X} -> actual=0x{actual:02X}")
        except OSError as e:
            print(f"    {name:<28} not settable: {e}")

    sock.close()
    print(f"\n    TAKEAWAY: Log all socket options at startup.")
    print(f"    Verify actual values -- the kernel may silently cap them.")


# =============================================================================
# MAIN
# =============================================================================

def main():
    """Run all socket option demonstrations."""
    print("Socket Options for High-Performance Networking")
    print("=" * 70)
    print(f"Platform: {sys.platform}")
    print(f"Python:   {sys.version.split()[0]}")
    print()

    demo_so_reuseaddr()
    demo_tcp_nodelay()
    demo_buffer_tuning()
    demo_keepalive()
    demo_all_options()

    print("\n" + "=" * 70)
    print("ALL DEMOS COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - setsockopt(2) — Linux man page: the syscall, option levels, and
#   optname/optval conventions —
#   https://man7.org/linux/man-pages/man2/setsockopt.2.html
# - socket(7) — Linux man page: SOL_SOCKET options (SO_REUSEADDR,
#   SO_RCVBUF, SO_LINGER, ...) —
#   https://man7.org/linux/man-pages/man7/socket.7.html
# - tcp(7) — Linux man page: TCP_NODELAY, TCP_CORK, and keepalive
#   options — https://man7.org/linux/man-pages/man7/tcp.7.html
# - RFC 896 — Nagle's algorithm (TCP_NODELAY rationale) —
#   https://www.rfc-editor.org/rfc/rfc896
# =============================================================================
