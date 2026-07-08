"""
Day 52: TCP Deep Dive
=====================

Topics Covered:
    - TCP state machine (all 11 states)
    - 3-way handshake and 4-way teardown
    - Nagle's algorithm and TCP_NODELAY
    - TCP_CORK and write coalescing
    - Congestion control algorithms (Cubic, BBR)
    - Window scaling, MSS negotiation
    - TIME_WAIT and its implications
    - HFT-specific TCP tuning

=============================================================================
SECTION 1: TCP STATE MACHINE
=============================================================================

TCP connections pass through 11 states. Understanding every state is
critical for debugging connection issues in production trading systems.

    COMPLETE TCP STATE MACHINE
    ==========================

                              (app: socket/bind/listen)
                                        |
                                        v
                    +------------------------------------------+
                    |                 CLOSED                    |
                    +------------------------------------------+
                      |                                    ^
        (app: connect)| SYN                    (timeout)   |
                      v                                    |
            +-----------------+                   +-----------------+
            |   SYN_SENT      |                   |   TIME_WAIT     |
            +-----------------+                   | (2*MSL = 60s)   |
               |                                  +-----------------+
    (recv SYN+ACK)|                                       ^
    (send ACK)    |                                       |
               v                                          |
            +-----------------+                           |
            |  ESTABLISHED    |                           |
            +-----------------+                           |
               |          |                               |
    (app:close)|          |(recv FIN,send ACK)            |
    (send FIN) |          |                               |
               v          v                               |
     +-----------+    +-----------+                       |
     | FIN_WAIT_1|    | CLOSE_WAIT|                       |
     +-----------+    +-----------+                       |
       |    |              |                              |
       |    | (recv FIN    |(app: close,                  |
       |    |  send ACK)   | send FIN)                    |
       |    v              v                              |
       | +----------+  +----------+                      |
       | | CLOSING  |  | LAST_ACK |                      |
       | +----------+  +----------+                      |
       |    |              |                              |
       |    |(recv ACK)    |(recv ACK)                    |
       |    v              v                              |
       |  TIME_WAIT      CLOSED                           |
       |                                                  |
       |(recv ACK)                                        |
       v                                                  |
     +-----------+                                        |
     | FIN_WAIT_2| -----(recv FIN, send ACK)------------>-+
     +-----------+


    PASSIVE OPEN (SERVER SIDE):
    +-----------+                    +-----------------+
    |  CLOSED   | -- listen() -->   |     LISTEN      |
    +-----------+                    +-----------------+
                                         |
                              (recv SYN, send SYN+ACK)
                                         v
                                    +-----------------+
                                    |  SYN_RECEIVED   |
                                    +-----------------+
                                         |
                                    (recv ACK)
                                         v
                                    +-----------------+
                                    |  ESTABLISHED    |
                                    +-----------------+


=============================================================================
SECTION 2: 3-WAY HANDSHAKE AND 4-WAY TEARDOWN
=============================================================================

    3-WAY HANDSHAKE (Connection Establishment)
    ===========================================

    Client                                Server
      |                                      |
      |  ---- SYN (seq=x) ----------------> |   Client: SYN_SENT
      |                                      |   Server: SYN_RECEIVED
      |  <--- SYN+ACK (seq=y, ack=x+1) ---- |
      |                                      |
      |  ---- ACK (ack=y+1) --------------> |   Both: ESTABLISHED
      |                                      |

    Total time: 1 RTT (round-trip time) before data can flow
    HFT implication: pre-establish connections; never handshake in hot path


    4-WAY TEARDOWN (Connection Close)
    ==================================

    Initiator                              Responder
      |                                      |
      |  ---- FIN (seq=m) ----------------> |   Init: FIN_WAIT_1
      |                                      |   Resp: CLOSE_WAIT
      |  <--- ACK (ack=m+1) --------------- |
      |                                      |   Init: FIN_WAIT_2
      |                                      |   (Responder may still send data)
      |  <--- FIN (seq=n) ----------------- |   Resp: LAST_ACK
      |                                      |
      |  ---- ACK (ack=n+1) --------------> |   Init: TIME_WAIT
      |                                      |   Resp: CLOSED
      |                                      |
      | (wait 2*MSL = 60 seconds)            |
      |  ---------- CLOSED                   |


=============================================================================
SECTION 3: NAGLE'S ALGORITHM AND TCP_NODELAY
=============================================================================

Nagle's algorithm (RFC 896) coalesces small writes:
  - If there is unacknowledged data in flight, buffer small writes
  - Only send when: (a) buffer >= MSS, or (b) all prior data is ACK'd

    WITHOUT TCP_NODELAY (Nagle ON -- default):

    App writes:  [8B] [8B] [8B] [8B]    (four 8-byte writes)
    Wire sends:  [8B]   ...wait for ACK...   [24B]
                  ^                            ^
                  sent immediately          buffered, sent when ACK arrives
                  (no unacked data)         (up to 200ms delay!)

    WITH TCP_NODELAY (Nagle OFF):

    App writes:  [8B] [8B] [8B] [8B]
    Wire sends:  [8B] [8B] [8B] [8B]    (each sent immediately)
                  ^    ^    ^    ^
                  No coalescing -- each write = one TCP segment

    HFT RULE: ALWAYS set TCP_NODELAY = 1
    Every order, every quote update must go out IMMEDIATELY.
    Nagle can add up to 200ms (!) of delay -- absolutely fatal for HFT.

TCP_CORK (Linux only):
    The opposite of TCP_NODELAY. Explicitly buffers ALL output until uncorked.
    Useful for: sending HTTP responses (headers + body in one segment).
    Never used in HFT hot path.


=============================================================================
SECTION 4: CONGESTION CONTROL
=============================================================================

TCP congestion control manages send rate to avoid network collapse.

    CUBIC (Linux default):
    - Window grows as a cubic function of time since last loss event
    - Aggressive ramp-up after loss recovery
    - Optimized for high-bandwidth, high-latency (long fat pipes)

    BBR (Bottleneck Bandwidth and RTT):
    - Google's algorithm, models the network path
    - Estimates bottleneck bandwidth and minimum RTT
    - Does NOT react to packet loss as primary signal
    - Better for networks with shallow buffers

    RENO (classic):
    - Additive increase, multiplicative decrease (AIMD)
    - Slow start: exponential growth until ssthresh
    - Congestion avoidance: linear growth after ssthresh

    Congestion Window (cwnd) Growth:

    cwnd
     ^
     |         Slow Start        Congestion Avoidance
     |        (exponential)          (linear)
     |                          ....----''''''''x (loss!)
     |                    ...'''                |
     |               ..'''                      |
     |           ..''                            v
     |       ..'           ssthresh --------> cwnd/2
     |     .'                                   .'''
     |   .'                                  .''
     |  .                                  .'
     | .                                 .'
     |.________________________________.____________> time

    HFT note: congestion control rarely matters because HFT traffic is
    bursty-small (not bulk transfer). The concern is individual packet
    latency, not throughput. However, if your feed handler is receiving
    bursts of market data, TCP window management matters.


=============================================================================
SECTION 5: TIME_WAIT STATE
=============================================================================

TIME_WAIT is the state entered by the side that initiates the close.
Duration: 2 * MSL (Maximum Segment Lifetime) = typically 60 seconds.

    Why TIME_WAIT exists:
    1. Ensure the final ACK reaches the peer (retransmit if lost)
    2. Prevent old duplicate segments from being accepted by a new
       connection on the same 4-tuple (src_ip, src_port, dst_ip, dst_port)

    Problem for HFT:
    - If a trading app restarts, old connections stay in TIME_WAIT
    - Cannot bind() to the same port until TIME_WAIT expires
    - Solution: SO_REUSEADDR allows bind() to a port in TIME_WAIT
    - Linux also has: net.ipv4.tcp_tw_reuse = 1 (reuse for outgoing)

    Port Exhaustion:
    - High-frequency connect/close cycles can exhaust ephemeral ports
    - Each closed connection holds a port for 60 seconds in TIME_WAIT
    - With 28K ephemeral ports, max ~467 connections/second before exhaustion
    - Solutions: SO_REUSEADDR, connection pooling, persistent connections


INTERVIEW QUESTIONS & ANSWERS
=============================

Q1: Why must TCP_NODELAY ALWAYS be enabled in HFT applications?
A1: Nagle's algorithm buffers small writes until either the buffer reaches MSS
    (typically 1460 bytes) or all outstanding data is acknowledged. For HFT,
    messages are typically small (order: ~100 bytes) and latency-critical.
    Nagle can delay sending by up to 200ms (the delayed ACK timer on the receiver),
    which is catastrophic -- 200ms is an eternity in a market where microseconds
    matter. TCP_NODELAY disables Nagle, ensuring every write() results in an
    immediate TCP segment. The overhead of more small packets is irrelevant
    compared to the latency cost of buffering.

Q2: Explain the TIME_WAIT state and its impact on HFT system restarts.
A2: TIME_WAIT is entered by the initiator of a TCP close and lasts 2*MSL (60s).
    It exists to (1) retransmit the final ACK if lost, and (2) prevent stale
    segments from an old connection being accepted by a new connection on the
    same 4-tuple. For HFT, when a trading application restarts, its previous
    connections are in TIME_WAIT, and without SO_REUSEADDR, bind() to the same
    port fails for 60 seconds -- unacceptable downtime. Solutions: always set
    SO_REUSEADDR, use SO_REUSEPORT for load balancing, set tcp_tw_reuse=1 on
    Linux, and design for persistent connections to minimize close/reopen cycles.

Q3: What is the interaction between Nagle's algorithm and delayed ACKs?
A3: This is a notorious latency trap. Nagle buffers small writes until the
    previous data is ACKed. Delayed ACKs (RFC 1122) buffer ACKs for up to 200ms
    hoping to piggyback them on response data. Combined: (1) sender writes small
    data, sends first segment, (2) sender writes more data but Nagle buffers it
    (waiting for ACK), (3) receiver delays ACK for 200ms, (4) after 200ms, ACK
    finally arrives, (5) sender flushes buffered data. Result: 200ms added
    latency. Fix: set TCP_NODELAY on BOTH sides. In HFT, also set TCP_QUICKACK
    (Linux) to disable delayed ACKs on the receiver side.

Q4: How does the TCP congestion window interact with HFT traffic patterns?
A4: HFT traffic is typically small, bursty messages -- not bulk data transfer.
    The congestion window (cwnd) starts small (10 MSS after RFC 6928) and grows
    over time. For a newly-established connection, the first burst of market data
    may exceed the initial cwnd, causing the kernel to pace packets across
    multiple RTTs. Solutions: (1) pre-warm connections by sending dummy data,
    (2) tune initial cwnd (Linux: ip route change ... initcwnd 50), (3) use
    persistent connections so cwnd has grown, (4) for market data feeds, prefer
    UDP multicast which has no congestion window.

Q5: Compare TCP_CORK and TCP_NODELAY. When would you use each?
A5: TCP_NODELAY disables Nagle -- every write() goes out immediately as its own
    segment. TCP_CORK (Linux only) does the opposite: it prevents ANY sending
    until explicitly uncorked, then sends everything in as few segments as possible.
    Use TCP_NODELAY for latency-critical individual messages (HFT orders).
    Use TCP_CORK when you want to manually batch: cork, write header, write body,
    uncork -- sends one segment instead of two. They are mutually exclusive in
    intent. In HFT, TCP_NODELAY is the default; TCP_CORK is occasionally used
    for FIX session logon messages where you want header+body in one segment.


KEY TAKEAWAYS FOR HFT
=====================
- TCP_NODELAY is non-negotiable: set it on every socket, both sides
- Delayed ACKs interact with Nagle to create 200ms latency spikes
- TIME_WAIT blocks port reuse for 60s; always use SO_REUSEADDR
- Pre-establish connections: the 3-way handshake costs 1 RTT
- Congestion window starts small; pre-warm or tune initcwnd
- For ultra-low-latency: bypass TCP entirely (UDP, kernel bypass, RDMA)
"""

import socket
import struct
import time
import sys
import os
import threading
import subprocess


# =============================================================================
# Demo 1: Observe TCP States Using Client-Server Pair
# =============================================================================
def demo_1_tcp_states():
    """Create a client-server pair and observe TCP state transitions."""
    print("Observing TCP state transitions...\n")

    def get_tcp_states():
        """Get current TCP connection states from the system."""
        states = {}
        if sys.platform == "linux":
            try:
                with open("/proc/net/tcp") as f:
                    for line in f.readlines()[1:]:
                        parts = line.split()
                        state_code = int(parts[3], 16)
                        state_map = {
                            1: "ESTABLISHED", 2: "SYN_SENT", 3: "SYN_RECV",
                            4: "FIN_WAIT1", 5: "FIN_WAIT2", 6: "TIME_WAIT",
                            7: "CLOSE", 8: "CLOSE_WAIT", 9: "LAST_ACK",
                            10: "LISTEN", 11: "CLOSING"
                        }
                        name = state_map.get(state_code, f"UNKNOWN({state_code})")
                        states[name] = states.get(name, 0) + 1
            except FileNotFoundError:
                pass
        else:
            try:
                result = subprocess.run(
                    ["netstat", "-an", "-p", "tcp"],
                    capture_output=True, text=True, timeout=5
                )
                for line in result.stdout.split('\n'):
                    for state in ["ESTABLISHED", "LISTEN", "TIME_WAIT",
                                  "CLOSE_WAIT", "SYN_SENT", "FIN_WAIT_1",
                                  "FIN_WAIT_2", "CLOSING", "LAST_ACK"]:
                        if state in line:
                            states[state] = states.get(state, 0) + 1
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass
        return states

    # Show states before our test
    before = get_tcp_states()
    print("  System TCP states before test:")
    for state, count in sorted(before.items()):
        print(f"    {state:15s}: {count}")

    # Create server
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.listen(1)
    print(f"\n  Server listening on port {port}")

    # State transitions we observe
    transitions = []

    # Connect client
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    transitions.append("Client: CLOSED -> SYN_SENT -> ESTABLISHED")
    client.connect(("127.0.0.1", port))
    conn, addr = server.accept()
    transitions.append("Server: LISTEN -> SYN_RECEIVED -> ESTABLISHED")

    # Exchange data
    client.sendall(b"Hello from client")
    data = conn.recv(1024)
    transitions.append("Both: ESTABLISHED (data exchange)")

    # Close client side (initiator)
    client.close()
    transitions.append("Client: ESTABLISHED -> FIN_WAIT_1 -> FIN_WAIT_2 -> TIME_WAIT")
    transitions.append("Server: ESTABLISHED -> CLOSE_WAIT")

    time.sleep(0.1)  # Let states settle

    # Close server side
    conn.close()
    transitions.append("Server: CLOSE_WAIT -> LAST_ACK -> CLOSED")

    print("\n  Expected TCP state transitions:")
    for t in transitions:
        print(f"    {t}")

    # Show states after
    time.sleep(0.2)
    after = get_tcp_states()
    print("\n  System TCP states after test:")
    for state, count in sorted(after.items()):
        print(f"    {state:15s}: {count}")

    # Check for our TIME_WAIT
    tw_before = before.get("TIME_WAIT", 0)
    tw_after = after.get("TIME_WAIT", 0)
    if tw_after > tw_before:
        print(f"\n  TIME_WAIT count increased by {tw_after - tw_before}")
        print("  (Our closed connection entered TIME_WAIT for ~60 seconds)")

    server.close()


# =============================================================================
# Demo 2: Nagle's Algorithm Effect on Small Writes
# =============================================================================
def demo_2_nagle_effect():
    """Measure how Nagle's algorithm affects latency of small writes."""
    print("Measuring Nagle's algorithm effect on small writes...\n")

    NUM_MESSAGES = 50
    MSG_SIZE = 8  # Small messages (like a price update)

    def run_test(use_nodelay):
        """Run a client-server test with or without TCP_NODELAY."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        port = server.getsockname()[1]
        server.listen(1)

        latencies = []
        server_ready = threading.Event()
        all_received = threading.Event()

        def server_thread():
            server_ready.set()
            conn, _ = server.accept()
            if use_nodelay:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            total = 0
            while total < NUM_MESSAGES * MSG_SIZE:
                data = conn.recv(4096)
                if not data:
                    break
                total += len(data)
            all_received.set()
            conn.close()

        t = threading.Thread(target=server_thread)
        t.daemon = True
        t.start()
        server_ready.wait()

        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if use_nodelay:
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client.connect(("127.0.0.1", port))

        # Send small messages and measure time for each
        msg = b"P" * MSG_SIZE
        start_total = time.perf_counter()
        for i in range(NUM_MESSAGES):
            t0 = time.perf_counter()
            client.sendall(msg)
            t1 = time.perf_counter()
            latencies.append((t1 - t0) * 1e6)  # microseconds
        total_time = time.perf_counter() - start_total

        all_received.wait(timeout=5)
        client.close()
        server.close()

        return latencies, total_time

    # Test with Nagle ON (default)
    latencies_nagle, time_nagle = run_test(use_nodelay=False)

    # Test with Nagle OFF (TCP_NODELAY)
    latencies_nodelay, time_nodelay = run_test(use_nodelay=True)

    # Report
    def stats(lats):
        s = sorted(lats)
        return {
            "min": s[0],
            "median": s[len(s)//2],
            "p99": s[int(len(s)*0.99)],
            "max": s[-1],
            "mean": sum(s)/len(s)
        }

    nagle_stats = stats(latencies_nagle)
    nodelay_stats = stats(latencies_nodelay)

    print(f"  Sending {NUM_MESSAGES} x {MSG_SIZE}-byte messages:\n")
    print(f"  {'Metric':12s}  {'Nagle ON (us)':>14s}  {'NODELAY (us)':>14s}  {'Ratio':>8s}")
    print(f"  {'-'*12}  {'-'*14}  {'-'*14}  {'-'*8}")
    for metric in ["min", "median", "mean", "p99", "max"]:
        n = nagle_stats[metric]
        d = nodelay_stats[metric]
        ratio = n / d if d > 0 else float('inf')
        print(f"  {metric:12s}  {n:14.1f}  {d:14.1f}  {ratio:7.1f}x")

    print(f"\n  Total time:  Nagle ON: {time_nagle*1000:.2f}ms  "
          f"NODELAY: {time_nodelay*1000:.2f}ms")

    print("\n  Note: On localhost, the difference may be small because")
    print("  ACKs return almost instantly. Over a real network with")
    print("  delayed ACKs (200ms timer), Nagle adds CATASTROPHIC latency.")
    print("  HFT RULE: ALWAYS set TCP_NODELAY = 1")


# =============================================================================
# Demo 3: TCP_NODELAY Performance Comparison -- Many Small Messages
# =============================================================================
def demo_3_nodelay_throughput():
    """Compare throughput of many small messages with/without TCP_NODELAY."""
    print("TCP_NODELAY throughput comparison (many small messages)...\n")

    NUM_MESSAGES = 2000
    MSG_SIZE = 64  # Typical order message size

    def throughput_test(nodelay):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        port = server.getsockname()[1]
        server.listen(1)
        ready = threading.Event()
        received_bytes = [0]

        def receiver():
            ready.set()
            conn, _ = server.accept()
            if nodelay:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            while True:
                data = conn.recv(65536)
                if not data:
                    break
                received_bytes[0] += len(data)
            conn.close()

        t = threading.Thread(target=receiver)
        t.daemon = True
        t.start()
        ready.wait()

        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if nodelay:
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client.connect(("127.0.0.1", port))

        msg = b"O" * MSG_SIZE
        start = time.perf_counter()
        for _ in range(NUM_MESSAGES):
            client.sendall(msg)
        elapsed = time.perf_counter() - start

        client.close()
        t.join(timeout=5)
        server.close()

        total_bytes = NUM_MESSAGES * MSG_SIZE
        return elapsed, total_bytes

    elapsed_nagle, total = throughput_test(nodelay=False)
    elapsed_nodelay, _ = throughput_test(nodelay=True)

    print(f"  {NUM_MESSAGES} messages x {MSG_SIZE} bytes = {total:,} bytes total\n")
    print(f"  {'Mode':20s}  {'Time (ms)':>12s}  {'Msgs/sec':>12s}  {'MB/sec':>10s}")
    print(f"  {'-'*20}  {'-'*12}  {'-'*12}  {'-'*10}")

    for name, elapsed in [("Nagle ON", elapsed_nagle), ("TCP_NODELAY", elapsed_nodelay)]:
        msgs_sec = NUM_MESSAGES / elapsed
        mb_sec = total / elapsed / 1e6
        print(f"  {name:20s}  {elapsed*1000:12.2f}  {msgs_sec:12,.0f}  {mb_sec:10.2f}")

    ratio = elapsed_nagle / elapsed_nodelay if elapsed_nodelay > 0 else 0
    print(f"\n  Nagle/NODELAY time ratio: {ratio:.2f}x")
    print("  (On localhost difference is muted; over WAN with delayed ACKs, Nagle is much worse)")


# =============================================================================
# Demo 4: TCP Connection Parameters
# =============================================================================
def demo_4_tcp_parameters():
    """Explore TCP connection parameters: window size, MSS, etc."""
    print("TCP connection parameters...\n")

    # Create a connected pair to inspect parameters
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.listen(1)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    conn, _ = server.accept()

    # Get TCP info if available (Linux)
    if sys.platform == "linux" and hasattr(socket, "TCP_INFO"):
        try:
            # struct tcp_info is ~232 bytes on modern Linux
            info = client.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 256)
            # Parse key fields (see linux/tcp.h)
            # struct tcp_info layout (first few fields):
            # u8 state, u8 ca_state, u8 retransmits, u8 probes
            # u8 backoff, u8 options, u8 wscale(packed), ...
            # u32 rto, u32 ato, u32 snd_mss, u32 rcv_mss, ...
            state = info[0]
            state_names = {
                1: "ESTABLISHED", 2: "SYN_SENT", 3: "SYN_RECV",
                4: "FIN_WAIT1", 5: "FIN_WAIT2", 6: "TIME_WAIT",
                7: "CLOSE", 8: "CLOSE_WAIT", 9: "LAST_ACK",
                10: "LISTEN", 11: "CLOSING"
            }
            rto, ato, snd_mss, rcv_mss = struct.unpack_from("IIII", info, 8)

            print("  TCP_INFO (from getsockopt):")
            print(f"    State:          {state_names.get(state, state)}")
            print(f"    RTO:            {rto} us (retransmission timeout)")
            print(f"    ATO:            {ato} us (ACK timeout / delayed ACK)")
            print(f"    Send MSS:       {snd_mss} bytes")
            print(f"    Receive MSS:    {rcv_mss} bytes")

            # More fields at different offsets
            if len(info) >= 104:
                snd_cwnd, = struct.unpack_from("I", info, 100)
                print(f"    Send cwnd:      {snd_cwnd} segments")
            if len(info) >= 32:
                rtt, rttvar = struct.unpack_from("II", info, 24)
                print(f"    Smoothed RTT:   {rtt} us")
                print(f"    RTT variance:   {rttvar} us")
        except OSError as e:
            print(f"  TCP_INFO not available: {e}")
    else:
        print("  TCP_INFO not available on this platform")
        print("  (Linux-specific getsockopt feature)")

    # Show what we can get on all platforms
    print("\n  TCP socket options (all platforms):")
    tcp_opts = [
        ("TCP_NODELAY", socket.TCP_NODELAY),
    ]
    if hasattr(socket, "TCP_MAXSEG"):
        tcp_opts.append(("TCP_MAXSEG", socket.TCP_MAXSEG))
    if hasattr(socket, "TCP_KEEPIDLE"):
        tcp_opts.append(("TCP_KEEPIDLE", socket.TCP_KEEPIDLE))
    if hasattr(socket, "TCP_KEEPINTVL"):
        tcp_opts.append(("TCP_KEEPINTVL", socket.TCP_KEEPINTVL))
    if hasattr(socket, "TCP_KEEPCNT"):
        tcp_opts.append(("TCP_KEEPCNT", socket.TCP_KEEPCNT))

    for name, opt in tcp_opts:
        try:
            val = client.getsockopt(socket.IPPROTO_TCP, opt)
            print(f"    {name:20s}: {val}")
        except OSError:
            print(f"    {name:20s}: N/A")

    # Show socket buffer sizes for the connected socket
    print("\n  Connected socket buffer sizes:")
    rcv = client.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    snd = client.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    print(f"    SO_RCVBUF: {rcv:,} bytes ({rcv/1024:.0f} KB)")
    print(f"    SO_SNDBUF: {snd:,} bytes ({snd/1024:.0f} KB)")

    # Show congestion control algorithm (Linux)
    if sys.platform == "linux":
        try:
            cc = client.getsockopt(socket.IPPROTO_TCP, socket.TCP_CONGESTION, 16)
            cc_name = cc.split(b'\x00')[0].decode()
            print(f"\n  Congestion control algorithm: {cc_name}")
        except (OSError, AttributeError):
            pass

        # Available algorithms
        try:
            with open("/proc/sys/net/ipv4/tcp_available_congestion_control") as f:
                available = f.read().strip()
                print(f"  Available algorithms: {available}")
        except FileNotFoundError:
            pass

    client.close()
    conn.close()
    server.close()


# =============================================================================
# Demo 5: TIME_WAIT Demonstration and SO_REUSEADDR
# =============================================================================
def demo_5_time_wait():
    """Demonstrate TIME_WAIT state and how SO_REUSEADDR helps."""
    print("TIME_WAIT demonstration and SO_REUSEADDR...\n")

    PORT = 0  # Let OS assign

    # Step 1: Create a connection, close it, show TIME_WAIT
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", PORT))
    actual_port = server.getsockname()[1]
    server.listen(1)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", actual_port))
    conn, _ = server.accept()

    print(f"  1. Connection established on port {actual_port}")

    # Client initiates close -> client enters TIME_WAIT
    client.close()
    time.sleep(0.1)
    conn.close()
    server.close()

    print(f"  2. Client closed first -> enters TIME_WAIT on port {actual_port}")

    # Step 2: Try to bind WITHOUT SO_REUSEADDR
    print("\n  3. Attempting to bind to same port WITHOUT SO_REUSEADDR...")
    s_no_reuse = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s_no_reuse.bind(("127.0.0.1", actual_port))
        print(f"     Bind succeeded (port may have been recycled quickly)")
    except OSError as e:
        print(f"     Bind FAILED: {e}")
        print(f"     (Port is in TIME_WAIT, blocked for ~60 seconds)")
    s_no_reuse.close()

    # Step 3: Try to bind WITH SO_REUSEADDR
    print("\n  4. Attempting to bind to same port WITH SO_REUSEADDR...")
    s_reuse = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s_reuse.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s_reuse.bind(("127.0.0.1", actual_port))
        print(f"     Bind SUCCEEDED with SO_REUSEADDR!")
        print(f"     (Essential for fast restart of trading systems)")
    except OSError as e:
        print(f"     Bind failed: {e}")
    s_reuse.close()

    # Step 4: Show how many TIME_WAIT connections exist system-wide
    print("\n  5. System-wide TIME_WAIT count:")
    if sys.platform == "linux":
        try:
            with open("/proc/net/tcp") as f:
                tw_count = sum(1 for line in f.readlines()[1:]
                              if int(line.split()[3], 16) == 6)
            print(f"     TIME_WAIT connections: {tw_count}")
        except FileNotFoundError:
            print("     /proc/net/tcp not available")
    else:
        try:
            result = subprocess.run(
                ["netstat", "-an", "-p", "tcp"],
                capture_output=True, text=True, timeout=5
            )
            tw_count = result.stdout.count("TIME_WAIT")
            print(f"     TIME_WAIT connections: {tw_count}")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print("     Could not determine TIME_WAIT count")

    # Step 5: Demonstrate rapid connect/close cycle
    print("\n  6. Rapid connect/close cycle (50 connections):")
    ports_used = set()
    for i in range(50):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        p = srv.getsockname()[1]
        srv.listen(1)
        cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cli.connect(("127.0.0.1", p))
        c, _ = srv.accept()
        ep = cli.getsockname()[1]
        ports_used.add(ep)
        cli.close()
        c.close()
        srv.close()

    print(f"     Ephemeral ports used: {len(ports_used)}")
    print(f"     Port range: {min(ports_used)}-{max(ports_used)}")
    print(f"     All these ports are now in TIME_WAIT for ~60 seconds")
    print(f"\n  HFT note: use persistent connections to avoid TIME_WAIT buildup")
    print(f"  Always set SO_REUSEADDR for server sockets")


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("=" * 70)
    print("  Day 52: TCP Deep Dive")
    print("=" * 70)

    print("\n[Demo 1: TCP State Transitions]")
    demo_1_tcp_states()

    print("\n" + "-" * 70)
    print("\n[Demo 2: Nagle's Algorithm Effect]")
    demo_2_nagle_effect()

    print("\n" + "-" * 70)
    print("\n[Demo 3: TCP_NODELAY Throughput]")
    demo_3_nodelay_throughput()

    print("\n" + "-" * 70)
    print("\n[Demo 4: TCP Connection Parameters]")
    demo_4_tcp_parameters()

    print("\n" + "-" * 70)
    print("\n[Demo 5: TIME_WAIT and SO_REUSEADDR]")
    demo_5_time_wait()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - TCP has 11 states; know them all for debugging connections")
    print("  - TCP_NODELAY = 1 ALWAYS in HFT (Nagle + delayed ACK = 200ms)")
    print("  - TIME_WAIT lasts 60s; use SO_REUSEADDR for fast restarts")
    print("  - Pre-establish connections to avoid handshake latency")
    print("  - Congestion window starts small; pre-warm or tune initcwnd")
    print("  - For lowest latency: bypass TCP entirely (UDP/kernel bypass)")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 9293, "Transmission Control Protocol (TCP)" (2022) — the current
#   consolidated TCP spec (states, handshake, windows).
#   https://www.rfc-editor.org/rfc/rfc9293
# - RFC 896, "Congestion Control in IP/TCP Internetworks" (Nagle, 1984) —
#   Nagle's algorithm and why TCP_NODELAY exists.
#   https://www.rfc-editor.org/rfc/rfc896
# - Cardwell, Cheng, Gunn, Yeganeh & Jacobson, "BBR: Congestion-Based
#   Congestion Control" (2016, ACM Queue 14(5)) — model-based congestion
#   control. https://queue.acm.org/detail.cfm?id=3022184
# - Vincent Bernat, "Coping with the TCP TIME-WAIT State on Busy Linux
#   Servers" (2014) — what TIME_WAIT actually costs and why tcp_tw_reuse
#   (not tcp_tw_recycle) is the fix.
#   https://vincent.bernat.ch/en/blog/2014-tcp-time-wait-state-linux
# =============================================================================
