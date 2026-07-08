"""
Day 53: UDP & Multicast
=======================

UDP (User Datagram Protocol) is a connectionless, unreliable transport protocol
that trades delivery guarantees for minimal overhead and low latency. In HFT,
UDP multicast is the backbone of market data distribution.

=============================================================================
UDP vs TCP HEADER COMPARISON
=============================================================================

TCP Header (20+ bytes):
    0                   1                   2                   3
    0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |          Source Port          |       Destination Port        |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                        Sequence Number                       |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                    Acknowledgment Number                     |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |  Data |           |U|A|P|R|S|F|                               |
   | Offset| Reserved  |R|C|S|S|Y|I|            Window             |
   |       |           |G|K|H|T|N|N|                               |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |           Checksum            |         Urgent Pointer        |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                    Options (variable)                   |Pad  |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

UDP Header (8 bytes only!):
    0                   1                   2                   3
    0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |          Source Port          |       Destination Port        |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |            Length             |           Checksum            |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

Key difference: UDP has NO sequence numbers, NO ack numbers, NO flags,
NO window size. Just source port, dest port, length, and checksum.

=============================================================================
MULTICAST OVERVIEW
=============================================================================

Multicast allows one sender to reach multiple receivers simultaneously.

    Address Ranges:
    224.0.0.0   - 224.0.0.255   : Link-local (not forwarded by routers)
    224.0.1.0   - 224.0.1.255   : Internetwork control
    239.0.0.0   - 239.255.255.255 : Administratively scoped (private use)

    Multicast Packet Flow:

    +----------+
    |  Sender  |---(UDP to 239.1.1.1:5000)--+
    +----------+                              |
                                              v
                                      +------------+
                                      |   Switch/  |
                                      |   Router   |
                                      +-----+------+
                                      /     |      \\
                                     v      v       v
                              +------+ +------+ +------+
                              |Recv 1| |Recv 2| |Recv 3|
                              |Group | |Group | |Not in|
                              |Member| |Member| |Group |
                              +------+ +------+ +------+
                                 YES      YES      NO
                             (receives) (receives) (filtered)

    IGMP (Internet Group Management Protocol):
    - Hosts use IGMP to join/leave multicast groups
    - Routers use IGMP to discover which groups have members
    - Socket option: IP_ADD_MEMBERSHIP to join a group

=============================================================================
UDP KEY PROPERTIES
=============================================================================

1. Connectionless   - No handshake, no teardown
2. Unreliable       - No retransmissions, no acks
3. Unordered        - Datagrams may arrive in any order
4. Message-oriented - Preserves message boundaries (unlike TCP's byte stream)
5. Low overhead     - 8-byte header vs TCP's 20+ bytes
6. No flow control  - Sender can overwhelm receiver
7. No congestion    - Sender doesn't slow down for network congestion

=============================================================================
INTERVIEW QUESTIONS & ANSWERS
=============================================================================

Q1: Why do HFT market data feeds use UDP multicast instead of TCP?
A1: Three reasons: (1) One-to-many efficiency -- a single multicast packet
    reaches all subscribers without per-connection overhead. An exchange with
    1000 subscribers sends 1 packet, not 1000. (2) Latency -- no TCP
    handshake, no head-of-line blocking, no retransmission delays. A slow
    consumer doesn't slow down the feed for everyone. (3) Fairness -- all
    subscribers at the same switch receive the packet at essentially the
    same time (within nanoseconds), preventing unfair advantages from
    connection ordering.

Q2: How do you handle dropped or out-of-order UDP packets in a market
    data feed?
A2: Each message includes a sequence number. The receiver tracks the last
    seen sequence number. If a gap is detected (e.g., got seq 100, then
    seq 102 -- missed 101), the receiver can: (1) Request a retransmit
    from a separate TCP recovery channel, (2) Request a snapshot of current
    state, or (3) Simply log the gap if the next message supersedes it
    (e.g., full book updates replace incremental ones). In HFT, stale
    retransmitted data is often worthless -- it's faster to recover from
    a snapshot.

Q3: What is the thundering herd problem with multicast?
A3: When a multicast sender restarts or a new sender joins, all receivers
    may simultaneously try to request recovery/snapshots via TCP, creating
    a burst. Solutions include: staggered recovery requests with random
    jitter, dedicated recovery servers, and rate-limiting recovery requests.

Q4: What is the maximum UDP datagram size and why does it matter?
A4: Theoretical max is 65,535 bytes (16-bit length field minus 8-byte
    header = 65,527 bytes payload). Practical max without fragmentation
    is MTU - IP header - UDP header = 1500 - 20 - 8 = 1472 bytes on
    Ethernet. Exceeding MTU causes IP fragmentation, which increases
    packet loss probability and latency. HFT feeds typically keep messages
    well under MTU to avoid fragmentation.

Q5: What is IP_MULTICAST_LOOP and when would you disable it?
A5: IP_MULTICAST_LOOP controls whether multicast packets sent on a
    socket are looped back to the sending host. Default is ON. In
    production HFT systems, you disable it to avoid processing your
    own outbound messages, reducing CPU overhead and preventing
    feedback loops.

KEY TAKEAWAYS FOR HFT
=====================
- UDP multicast is the standard for exchange market data distribution
- 8-byte header vs TCP's 20+ means lower per-packet overhead
- Sequence numbers are essential -- the application must handle ordering
- Keep datagrams under MTU (1472 bytes) to avoid fragmentation
- Multicast TTL, loopback, and interface binding are critical socket options
- Recovery from gaps uses separate TCP channels or snapshot mechanisms
"""

import socket
import struct
import threading
import time
import sys
import os
import errno

# =============================================================================
# DEMO 1: UDP Echo Server/Client - Connectionless Communication
# =============================================================================

def demo_1_udp_echo():
    """Demonstrate basic UDP echo server and client -- no connection setup."""

    server_addr = ("127.0.0.1", 0)  # OS picks port
    stop_event = threading.Event()

    def udp_server(ready_event):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(server_addr)
        actual_port = sock.getsockname()[1]
        ready_event.port = actual_port
        sock.settimeout(1.0)
        ready_event.set()

        msgs_received = 0
        while not stop_event.is_set():
            try:
                data, client_addr = sock.recvfrom(4096)
                msgs_received += 1
                # Echo back with server annotation
                response = f"ECHO({msgs_received}): {data.decode()}"
                sock.sendto(response.encode(), client_addr)
            except socket.timeout:
                continue
        sock.close()

    ready = threading.Event()
    ready.port = 0
    t = threading.Thread(target=udp_server, args=(ready,), daemon=True)
    t.start()
    ready.wait()
    port = ready.port

    print(f"  UDP echo server listening on 127.0.0.1:{port}")

    # Client -- note: no connect() required (but we can use it for convenience)
    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.settimeout(2.0)

    messages = ["Hello UDP", "No handshake needed", "Fire and forget", "Low latency"]
    for msg in messages:
        client.sendto(msg.encode(), ("127.0.0.1", port))
        try:
            data, addr = client.recvfrom(4096)
            print(f"  Sent: {msg:25s} -> Received: {data.decode()}")
        except socket.timeout:
            print(f"  Sent: {msg:25s} -> No response (timeout)")

    client.close()
    stop_event.set()
    t.join(timeout=2)
    print("  Key point: No connection setup or teardown -- just send/receive")


# =============================================================================
# DEMO 2: Multicast Sender and Receiver
# =============================================================================

def demo_2_multicast():
    """Demonstrate multicast group join and message exchange."""

    MCAST_GROUP = "239.1.1.1"
    MCAST_PORT = 5007
    NUM_MESSAGES = 5

    messages_received = []
    receiver_ready = threading.Event()
    stop_event = threading.Event()

    def multicast_receiver():
        """Join multicast group and receive messages."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        # On macOS, bind to the multicast group; on Linux, bind to INADDR_ANY
        if sys.platform == "darwin":
            sock.bind((MCAST_GROUP, MCAST_PORT))
        else:
            sock.bind(("", MCAST_PORT))

        # Join multicast group using IP_ADD_MEMBERSHIP
        # struct ip_mreq { in_addr multiaddr; in_addr interface; }
        mreq = struct.pack(
            "4s4s",
            socket.inet_aton(MCAST_GROUP),
            socket.inet_aton("0.0.0.0")  # INADDR_ANY -- use default interface
        )
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        sock.settimeout(1.0)
        receiver_ready.set()

        while not stop_event.is_set():
            try:
                data, addr = sock.recvfrom(4096)
                messages_received.append((data.decode(), addr))
            except socket.timeout:
                continue

        # Leave group
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_DROP_MEMBERSHIP, mreq)
        sock.close()

    # Start receiver
    recv_thread = threading.Thread(target=multicast_receiver, daemon=True)
    recv_thread.start()
    receiver_ready.wait()
    print(f"  Receiver joined multicast group {MCAST_GROUP}:{MCAST_PORT}")

    # Sender
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    # Set TTL for multicast (1 = link-local only)
    sender.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
    # Enable loopback so we can receive our own messages on same host
    sender.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)

    print(f"  Sending {NUM_MESSAGES} multicast messages...")
    for i in range(NUM_MESSAGES):
        msg = f"MarketData|seq={i}|price={100.50 + i * 0.25:.2f}"
        sender.sendto(msg.encode(), (MCAST_GROUP, MCAST_PORT))
        time.sleep(0.05)

    # Wait for messages to arrive
    time.sleep(0.3)
    stop_event.set()
    recv_thread.join(timeout=2)
    sender.close()

    print(f"  Received {len(messages_received)} of {NUM_MESSAGES} messages:")
    for msg, addr in messages_received[:5]:
        print(f"    From {addr[0]}:{addr[1]} -> {msg}")


# =============================================================================
# DEMO 3: UDP vs TCP Latency Comparison
# =============================================================================

def demo_3_udp_vs_tcp_latency():
    """Measure round-trip latency for UDP vs TCP on loopback."""

    NUM_ROUNDS = 500
    MSG_SIZE = 64
    payload = b"X" * MSG_SIZE

    # --- UDP latency ---
    udp_server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_server.bind(("127.0.0.1", 0))
    udp_port = udp_server.getsockname()[1]
    udp_server.settimeout(2.0)

    udp_ready = threading.Event()

    def udp_echo_loop():
        udp_ready.set()
        for _ in range(NUM_ROUNDS):
            try:
                data, addr = udp_server.recvfrom(4096)
                udp_server.sendto(data, addr)
            except socket.timeout:
                break
        udp_server.close()

    t = threading.Thread(target=udp_echo_loop, daemon=True)
    t.start()
    udp_ready.wait()

    udp_client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_client.settimeout(2.0)

    udp_latencies = []
    for _ in range(NUM_ROUNDS):
        start = time.perf_counter_ns()
        udp_client.sendto(payload, ("127.0.0.1", udp_port))
        udp_client.recvfrom(4096)
        elapsed = time.perf_counter_ns() - start
        udp_latencies.append(elapsed)

    udp_client.close()
    t.join(timeout=2)

    # --- TCP latency ---
    tcp_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    tcp_server.bind(("127.0.0.1", 0))
    tcp_server.listen(1)
    tcp_port = tcp_server.getsockname()[1]

    tcp_ready = threading.Event()

    def tcp_echo_loop():
        tcp_ready.set()
        conn, _ = tcp_server.accept()
        try:
            for _ in range(NUM_ROUNDS):
                data = conn.recv(4096)
                if not data:
                    break
                conn.sendall(data)
        finally:
            conn.close()
            tcp_server.close()

    t2 = threading.Thread(target=tcp_echo_loop, daemon=True)
    t2.start()
    tcp_ready.wait()

    tcp_client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp_client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    tcp_client.connect(("127.0.0.1", tcp_port))

    tcp_latencies = []
    for _ in range(NUM_ROUNDS):
        start = time.perf_counter_ns()
        tcp_client.sendall(payload)
        tcp_client.recv(4096)
        elapsed = time.perf_counter_ns() - start
        tcp_latencies.append(elapsed)

    tcp_client.close()
    t2.join(timeout=2)

    # Results
    udp_latencies.sort()
    tcp_latencies.sort()

    def stats(latencies, label):
        avg = sum(latencies) / len(latencies)
        p50 = latencies[len(latencies) // 2]
        p99 = latencies[int(len(latencies) * 0.99)]
        mn = latencies[0]
        print(f"  {label:6s}: avg={avg/1000:.1f}us  p50={p50/1000:.1f}us  "
              f"p99={p99/1000:.1f}us  min={mn/1000:.1f}us")

    print(f"  Round-trip latency ({NUM_ROUNDS} rounds, {MSG_SIZE}-byte payload):")
    stats(udp_latencies, "UDP")
    stats(tcp_latencies, "TCP")
    print("  Note: On loopback, difference is small. On a real network,")
    print("        UDP wins due to no connection state and no Nagle/ACK delays.")


# =============================================================================
# DEMO 4: UDP Socket Buffer Behavior and Drop Detection
# =============================================================================

def demo_4_udp_buffer_drops():
    """Flood a UDP socket and observe kernel buffer behavior."""

    recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    recv_sock.bind(("127.0.0.1", 0))
    port = recv_sock.getsockname()[1]

    # Set a small receive buffer to provoke drops
    try:
        # Try setting a small buffer (OS may enforce a minimum)
        recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8192)
    except OSError:
        pass

    actual_rcvbuf = recv_sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    print(f"  Receive buffer size: {actual_rcvbuf} bytes")

    # Set to non-blocking for the receiver
    recv_sock.setblocking(False)

    # Send a flood of datagrams
    send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    send_sock.setblocking(False)

    TOTAL_SENT = 5000
    MSG_SIZE = 512
    payload = b"D" * MSG_SIZE

    sent = 0
    for i in range(TOTAL_SENT):
        # Embed sequence number in first 4 bytes
        msg = struct.pack("!I", i) + payload[:MSG_SIZE - 4]
        try:
            send_sock.sendto(msg, ("127.0.0.1", port))
            sent += 1
        except (BlockingIOError, OSError):
            pass

    # Small delay to let kernel process
    time.sleep(0.1)

    # Receive as many as we can
    received_seqs = []
    while True:
        try:
            data, _ = recv_sock.recvfrom(4096)
            seq = struct.unpack("!I", data[:4])[0]
            received_seqs.append(seq)
        except BlockingIOError:
            break

    send_sock.close()
    recv_sock.close()

    received = len(received_seqs)
    dropped = sent - received
    drop_pct = (dropped / sent * 100) if sent > 0 else 0

    print(f"  Sent: {sent}  Received: {received}  Dropped: {dropped} ({drop_pct:.1f}%)")

    # Detect out-of-order or gaps
    if received_seqs:
        gaps = 0
        for i in range(1, len(received_seqs)):
            if received_seqs[i] != received_seqs[i - 1] + 1:
                gaps += 1
        print(f"  Sequence gaps detected: {gaps}")
        print(f"  First seq received: {received_seqs[0]}  Last: {received_seqs[-1]}")

    print("  Key insight: UDP silently drops packets when the receive buffer overflows.")
    print("  HFT systems use large SO_RCVBUF and dedicate threads to drain sockets fast.")


# =============================================================================
# DEMO 5: Multicast TTL and Loopback Control
# =============================================================================

def demo_5_multicast_options():
    """Demonstrate multicast socket option configuration."""

    print("  Multicast Socket Options:")
    print("  " + "-" * 50)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)

    # IP_MULTICAST_TTL: Controls how many router hops multicast packets traverse
    # TTL=0: restricted to same host
    # TTL=1: restricted to same subnet (default)
    # TTL=32: restricted to same site
    # TTL=64: restricted to same region
    # TTL=128: restricted to same continent
    # TTL=255: unrestricted
    ttl_values = [0, 1, 32, 255]
    ttl_descriptions = [
        "same host only",
        "same subnet (link-local)",
        "same site/organization",
        "unrestricted (global)"
    ]

    print("\n  IP_MULTICAST_TTL settings:")
    for ttl, desc in zip(ttl_values, ttl_descriptions):
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, ttl)
        actual = sock.getsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL)
        print(f"    TTL={ttl:3d} -> {desc:30s} (verified: {actual})")

    # IP_MULTICAST_LOOP: Controls whether sender receives its own multicast
    print("\n  IP_MULTICAST_LOOP settings:")
    for loop_val in [0, 1]:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, loop_val)
        actual = sock.getsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP)
        status = "ON (sender receives own packets)" if loop_val else "OFF (no loopback)"
        print(f"    LOOP={loop_val} -> {status} (verified: {actual})")

    # IP_MULTICAST_IF: Bind multicast to a specific interface
    print("\n  IP_MULTICAST_IF: selects outgoing interface for multicast")
    print("    Default (0.0.0.0) = OS chooses based on routing table")
    sock.setsockopt(
        socket.IPPROTO_IP,
        socket.IP_MULTICAST_IF,
        socket.inet_aton("0.0.0.0")
    )
    print("    Set to 0.0.0.0 (default interface)")

    # Show socket buffer sizes
    print("\n  Socket buffer sizes (important for HFT):")
    sndbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    rcvbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    print(f"    SO_SNDBUF = {sndbuf:,} bytes")
    print(f"    SO_RCVBUF = {rcvbuf:,} bytes")

    # Try increasing buffer sizes
    try:
        target = 4 * 1024 * 1024  # 4 MB
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, target)
        actual = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        print(f"    After requesting 4MB RCVBUF: {actual:,} bytes")
    except OSError as e:
        print(f"    Could not increase RCVBUF: {e}")

    sock.close()

    print("\n  HFT best practices:")
    print("    - Set TTL=1 for local network market data")
    print("    - Disable loopback (LOOP=0) in production")
    print("    - Bind to specific NIC with IP_MULTICAST_IF")
    print("    - Maximize SO_RCVBUF (often 64MB+ in production)")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  Day 53: UDP & Multicast")
    print("=" * 70)

    print("\n[Demo 1: UDP Echo Server/Client]")
    demo_1_udp_echo()

    print("\n[Demo 2: Multicast Sender and Receiver]")
    try:
        demo_2_multicast()
    except OSError as e:
        print(f"  Multicast demo skipped (requires network): {e}")

    print("\n[Demo 3: UDP vs TCP Latency]")
    demo_3_udp_vs_tcp_latency()

    print("\n[Demo 4: UDP Buffer Overflow and Drop Detection]")
    demo_4_udp_buffer_drops()

    print("\n[Demo 5: Multicast TTL and Loopback Control]")
    try:
        demo_5_multicast_options()
    except OSError as e:
        print(f"  Multicast options demo error: {e}")

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - UDP: 8-byte header, connectionless, no guarantees, low latency")
    print("  - Multicast: one-to-many delivery via IGMP group management")
    print("  - HFT market data uses UDP multicast for fairness and speed")
    print("  - Application must handle ordering (sequence numbers) and gaps")
    print("  - Socket options: TTL, loopback, interface, buffer sizes are critical")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Marek Majkowski (Cloudflare), "How to Receive a Million Packets per
#   Second" — UDP RX bottlenecks, RSS, SO_REUSEPORT, and SO_BUSY_POLL.
#   https://blog.cloudflare.com/how-to-receive-a-million-packets/
# - RFC 1112, "Host Extensions for IP Multicasting" (Deering, 1989) — the
#   IGMP group model behind exchange market-data feeds.
#   https://www.rfc-editor.org/rfc/rfc1112
# - ip(7) — the multicast socket options in practice: IP_ADD_MEMBERSHIP,
#   IP_MULTICAST_IF, IP_MULTICAST_TTL, IP_MULTICAST_LOOP.
#   https://man7.org/linux/man-pages/man7/ip.7.html
# =============================================================================
