"""
Exercise -- Day 53: UDP and Multicast
======================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_53.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why do HFT market data feeds predominantly use UDP multicast?
    A) UDP provides guaranteed delivery which is critical for trading
    B) TCP multicast is not supported by any operating system
    C) One-to-many delivery with no per-receiver state, no head-of-line
       blocking, and all participants receive data simultaneously for fairness
    D) UDP is encrypted by default, making it more secure for financial data

Q2: What is the maximum UDP payload size that avoids IP fragmentation
    on a standard Ethernet network (MTU 1500)?
    A) 1500 bytes
    B) 1492 bytes
    C) 1472 bytes
    D) 65507 bytes

Q3: What does the IP_MULTICAST_LOOP socket option control?
    A) Whether the multicast group membership is renewed automatically
    B) Whether multicast packets sent by this socket are looped back
       to the sending host
    C) Whether the socket retries failed multicast transmissions
    D) Whether multicast routing tables are updated in a loop

Q4: How should a market data feed handle dropped UDP packets?
    A) Switch to TCP for retransmission
    B) Ignore drops since UDP guarantees delivery on local networks
    C) Use application-level sequence numbers to detect gaps, then
       request retransmission via a recovery channel
    D) Increase the socket buffer size until no packets are ever dropped

Q5: How does the UDP header size compare to the TCP header size?
    A) UDP header is 20 bytes, TCP header is 20 bytes
    B) UDP header is 8 bytes, TCP header is 20 bytes minimum
    C) UDP header is 12 bytes, TCP header is 24 bytes minimum
    D) UDP header is 8 bytes, TCP header is 8 bytes

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  UDP multicast delivers data one-to-many without maintaining
        per-connection state. There is no head-of-line blocking (a slow
        receiver cannot stall others), and all subscribers receive the
        same packet at effectively the same time -- critical for fairness
        in regulated markets. TCP would require N connections for N clients.

Q2 = C  Ethernet MTU is 1500 bytes. The IP header is 20 bytes and the UDP
        header is 8 bytes, leaving 1500 - 20 - 8 = 1472 bytes for the
        UDP payload without triggering IP fragmentation.

Q3 = B  IP_MULTICAST_LOOP controls whether multicast packets sent by a
        socket are delivered back to the local host if it has joined the
        same multicast group. This is useful during development but
        typically disabled in production to avoid processing own messages.

Q4 = C  Since UDP provides no delivery guarantee, the application layer
        must embed monotonically increasing sequence numbers. Receivers
        detect gaps and request retransmission via a separate (often TCP)
        recovery channel. This is the standard pattern in OPRA, ITCH, etc.

Q5 = B  The UDP header is exactly 8 bytes (src port, dst port, length,
        checksum -- 2 bytes each). The TCP header is 20 bytes minimum
        (up to 60 bytes with options). This 12-byte difference matters
        at millions of packets per second.
"""

import socket
import struct
import sys
import threading
import time
import statistics
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: UDP Echo Server/Client with Latency Measurement
# =============================================================================
def exercise_1():
    """TODO: Build a UDP echo server and client that measures round-trip latency.

    Requirements:
    - Server: bind to localhost on a free port, receive datagrams, echo them back
    - Client: send N datagrams (e.g., 1000), embed a send timestamp in each
    - Measure round-trip time for each datagram
    - Report min, max, mean, median, p99 latency in microseconds
    - Use a threading.Event to coordinate server readiness
    - Clean shutdown after all messages processed
    """
    pass


# =============================================================================
# EXERCISE 2: Multicast Group Join and Message Exchange
# =============================================================================
def exercise_2():
    """TODO: Implement multicast sender and receiver using threads.

    Requirements:
    - Use multicast group 224.1.1.1 on a free port
    - Receiver: join the multicast group via IP_ADD_MEMBERSHIP, receive messages
    - Sender: set IP_MULTICAST_TTL=1 and IP_MULTICAST_LOOP=1, send N messages
    - Both run as threads coordinated by events
    - Report how many messages the receiver got out of how many sent
    - Handle platform differences (macOS vs Linux) for multicast binding
    """
    pass


# =============================================================================
# EXERCISE 3: UDP Flood Test -- Detect Drops via Sequence Numbers
# =============================================================================
def exercise_3():
    """TODO: Send rapid UDP datagrams and detect packet loss with sequence numbers.

    Requirements:
    - Sender: blast N datagrams as fast as possible, each tagged with a 4-byte
      big-endian sequence number (0, 1, 2, ...)
    - Receiver: collect received datagrams, extract sequence numbers, detect gaps
    - Report: total sent, total received, total dropped, drop rate percentage
    - Report which specific sequence numbers were lost (first 20 if many)
    - Try different socket buffer sizes (SO_RCVBUF) and compare drop rates
    """
    pass


# =============================================================================
# EXERCISE 4: Market Data Simulator with Gap Detection
# =============================================================================
def exercise_4():
    """TODO: Build a structured binary market data feed with gap detection.

    Requirements:
    - Define a message format: sequence_number (Q, 8 bytes), timestamp (d, 8
      bytes), symbol (8s, 8 bytes), price (d, 8 bytes), volume (I, 4 bytes)
    - Use struct.pack/unpack for binary encoding (like real market feeds)
    - Sender: emit messages for multiple symbols with increasing sequence nums
    - Intentionally skip some sequence numbers to simulate drops
    - Receiver: detect gaps, report which sequences are missing
    - Show a simple gap-fill request/response mechanism
    """
    pass


# =============================================================================
# EXERCISE 5: Compare UDP vs TCP Round-Trip Latency
# =============================================================================
def exercise_5():
    """TODO: Benchmark UDP and TCP echo latency on loopback.

    Requirements:
    - Implement a TCP echo server/client and a UDP echo server/client
    - Send the same payload (e.g., 64 bytes) N times (e.g., 5000) over each
    - Measure per-message round-trip latency for both protocols
    - Report min, max, mean, p50, p99 for each protocol
    - Explain the latency difference based on protocol overhead
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================

def solution_1():
    """UDP echo server/client with round-trip latency measurement."""
    NUM_MESSAGES = 1000
    PAYLOAD_SIZE = 64
    ready_event = threading.Event()
    server_port_holder = [0]
    latencies = []

    def echo_server():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        server_port_holder[0] = sock.getsockname()[1]
        sock.settimeout(3.0)
        ready_event.set()

        received = 0
        try:
            while received < NUM_MESSAGES:
                data, addr = sock.recvfrom(4096)
                sock.sendto(data, addr)
                received += 1
        except socket.timeout:
            pass
        finally:
            sock.close()

    server_thread = threading.Thread(target=echo_server, daemon=True)
    server_thread.start()
    ready_event.wait()

    # Client
    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.settimeout(2.0)
    target = ("127.0.0.1", server_port_holder[0])
    payload_padding = b"\x00" * (PAYLOAD_SIZE - 8)

    sent = 0
    received = 0
    for i in range(NUM_MESSAGES):
        send_time = time.perf_counter()
        ts_bytes = struct.pack("!d", send_time)
        client.sendto(ts_bytes + payload_padding, target)
        sent += 1
        try:
            data, _ = client.recvfrom(4096)
            recv_time = time.perf_counter()
            original_ts = struct.unpack("!d", data[:8])[0]
            rtt_us = (recv_time - original_ts) * 1_000_000
            latencies.append(rtt_us)
            received += 1
        except socket.timeout:
            pass

    client.close()
    server_thread.join(timeout=2)

    if latencies:
        latencies.sort()
        p99_idx = int(len(latencies) * 0.99)
        print(f"  Sent: {sent}, Received: {received}, "
              f"Lost: {sent - received}")
        print(f"  Latency (us) -- min: {latencies[0]:.1f}, "
              f"max: {latencies[-1]:.1f}, "
              f"mean: {statistics.mean(latencies):.1f}, "
              f"median: {statistics.median(latencies):.1f}, "
              f"p99: {latencies[p99_idx]:.1f}")
    else:
        print("  No responses received.")


def solution_2():
    """Multicast group join and message exchange."""
    MCAST_GROUP = "224.1.1.1"
    MCAST_PORT = 0  # We will pick a free port
    NUM_MESSAGES = 50
    received_messages = []
    ready_event = threading.Event()
    port_holder = [0]

    # Find a free port first
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.bind(("", 0))
    MCAST_PORT = probe.getsockname()[1]
    port_holder[0] = MCAST_PORT
    probe.close()

    LOOPBACK = "127.0.0.1"

    def receiver():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)

        # On macOS, bind to the multicast group; on Linux, bind to INADDR_ANY
        if sys.platform == "darwin":
            sock.bind((MCAST_GROUP, port_holder[0]))
        else:
            sock.bind(("", port_holder[0]))

        # Join the multicast group on the loopback interface
        mreq = struct.pack("4s4s",
                           socket.inet_aton(MCAST_GROUP),
                           socket.inet_aton(LOOPBACK))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        sock.settimeout(3.0)
        ready_event.set()

        try:
            while len(received_messages) < NUM_MESSAGES:
                data, addr = sock.recvfrom(4096)
                received_messages.append(data)
        except socket.timeout:
            pass
        finally:
            sock.close()

    def sender():
        ready_event.wait()
        time.sleep(0.1)  # Let receiver settle
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
        # Bind multicast output to loopback so it works without a route
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                        socket.inet_aton(LOOPBACK))

        for i in range(NUM_MESSAGES):
            msg = struct.pack("!I", i) + f"mcast_msg_{i}".encode()
            sock.sendto(msg, (MCAST_GROUP, port_holder[0]))
            time.sleep(0.005)  # Slight pacing to avoid drops

        sock.close()

    recv_thread = threading.Thread(target=receiver, daemon=True)
    send_thread = threading.Thread(target=sender, daemon=True)
    recv_thread.start()
    send_thread.start()

    send_thread.join(timeout=5)
    recv_thread.join(timeout=5)

    print(f"  Multicast group: {MCAST_GROUP}, port: {port_holder[0]}")
    print(f"  Sent: {NUM_MESSAGES}, Received: {len(received_messages)}")
    if received_messages:
        seq_nums = [struct.unpack("!I", m[:4])[0] for m in received_messages]
        print(f"  Sequence numbers received: {seq_nums[:10]}... "
              f"(showing first 10)")
        all_expected = set(range(NUM_MESSAGES))
        got = set(seq_nums)
        missing = all_expected - got
        if missing:
            print(f"  Missing: {sorted(missing)[:20]}")
        else:
            print(f"  All {NUM_MESSAGES} messages received successfully!")


def solution_3():
    """UDP flood test -- detect drops via sequence numbers."""
    NUM_DATAGRAMS = 10000
    ready_event = threading.Event()
    port_holder = [0]
    received_seqs = []
    lock = threading.Lock()

    def receiver(buf_size):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, buf_size)
        sock.bind(("127.0.0.1", 0))
        port_holder[0] = sock.getsockname()[1]
        sock.settimeout(2.0)
        ready_event.set()

        try:
            while True:
                data, _ = sock.recvfrom(64)
                seq = struct.unpack("!I", data[:4])[0]
                with lock:
                    received_seqs.append(seq)
        except socket.timeout:
            pass
        finally:
            sock.close()

    def sender():
        ready_event.wait()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        target = ("127.0.0.1", port_holder[0])
        padding = b"\x00" * 28  # 32 byte datagram total

        for i in range(NUM_DATAGRAMS):
            pkt = struct.pack("!I", i) + padding
            sock.sendto(pkt, target)

        sock.close()

    results = {}
    for buf_label, buf_size in [("64KB", 65536), ("256KB", 262144),
                                ("1MB", 1048576)]:
        received_seqs.clear()
        ready_event.clear()

        recv_t = threading.Thread(target=receiver, args=(buf_size,), daemon=True)
        send_t = threading.Thread(target=sender, daemon=True)
        recv_t.start()
        send_t.start()
        send_t.join(timeout=5)
        recv_t.join(timeout=5)

        with lock:
            got = set(received_seqs)
        expected = set(range(NUM_DATAGRAMS))
        dropped = expected - got
        drop_rate = len(dropped) / NUM_DATAGRAMS * 100

        results[buf_label] = (len(got), len(dropped), drop_rate)

        if dropped and len(dropped) <= 20:
            gap_str = str(sorted(dropped))
        elif dropped:
            gap_str = str(sorted(dropped)[:20]) + "..."
        else:
            gap_str = "none"

        print(f"  Buffer {buf_label}: recv={len(got)}, "
              f"dropped={len(dropped)}, rate={drop_rate:.2f}%, "
              f"gaps={gap_str}")

    print(f"\n  Summary: Larger SO_RCVBUF generally reduces drops under "
          f"burst load.")


def solution_4():
    """Market data simulator with gap detection."""
    # Message format: seq(Q) + timestamp(d) + symbol(8s) + price(d) + volume(I)
    MSG_FORMAT = "!Qd8sdI"
    MSG_SIZE = struct.calcsize(MSG_FORMAT)
    NUM_MESSAGES = 200
    SKIP_SEQS = {15, 42, 43, 44, 100, 150}  # Simulate dropped messages
    SYMBOLS = [b"AAPL    ", b"GOOG    ", b"MSFT    ", b"TSLA    "]

    ready_event = threading.Event()
    port_holder = [0]
    received_data = []
    lock = threading.Lock()

    def feed_sender():
        ready_event.wait()
        time.sleep(0.05)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        target = ("127.0.0.1", port_holder[0])
        import random
        random.seed(42)

        for seq in range(NUM_MESSAGES):
            if seq in SKIP_SEQS:
                continue  # Simulate packet loss
            symbol = SYMBOLS[seq % len(SYMBOLS)]
            price = 100.0 + random.random() * 50
            volume = random.randint(100, 10000)
            ts = time.time()
            msg = struct.pack(MSG_FORMAT, seq, ts, symbol, price, volume)
            sock.sendto(msg, target)
            time.sleep(0.001)

        sock.close()

    def feed_receiver():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        port_holder[0] = sock.getsockname()[1]
        sock.settimeout(2.0)
        ready_event.set()

        try:
            while True:
                data, _ = sock.recvfrom(MSG_SIZE + 64)
                seq, ts, symbol, price, volume = struct.unpack(MSG_FORMAT, data)
                with lock:
                    received_data.append({
                        "seq": seq,
                        "timestamp": ts,
                        "symbol": symbol.strip().decode(),
                        "price": price,
                        "volume": volume,
                    })
        except socket.timeout:
            pass
        finally:
            sock.close()

    recv_t = threading.Thread(target=feed_receiver, daemon=True)
    send_t = threading.Thread(target=feed_sender, daemon=True)
    recv_t.start()
    send_t.start()
    send_t.join(timeout=5)
    recv_t.join(timeout=5)

    # Gap detection
    with lock:
        received_seqs = sorted(r["seq"] for r in received_data)

    if not received_seqs:
        print("  No data received.")
        return

    expected_range = set(range(received_seqs[0], received_seqs[-1] + 1))
    got = set(received_seqs)
    gaps = sorted(expected_range - got)

    print(f"  Message size: {MSG_SIZE} bytes (binary struct)")
    print(f"  Total sent (including skips): {NUM_MESSAGES}")
    print(f"  Intentionally skipped: {sorted(SKIP_SEQS)}")
    print(f"  Received: {len(received_seqs)}")
    print(f"  Detected gaps: {gaps}")

    # Show gap-fill request simulation
    if gaps:
        print(f"\n  -- Gap-Fill Recovery --")
        print(f"  Recovery request for sequences: {gaps}")
        # Simulate gap-fill response
        import random
        random.seed(42)
        for seq in gaps[:5]:
            symbol = SYMBOLS[seq % len(SYMBOLS)].strip().decode()
            price = 100.0 + random.random() * 50
            print(f"  Recovered seq={seq}: {symbol} "
                  f"price={price:.2f} (from recovery channel)")

    # Show sample of received data
    print(f"\n  Sample messages (first 5):")
    for msg in received_data[:5]:
        print(f"    seq={msg['seq']:4d}  {msg['symbol']:6s}  "
              f"price={msg['price']:8.2f}  vol={msg['volume']}")


def solution_5():
    """Compare UDP vs TCP round-trip latency on loopback."""
    NUM_MESSAGES = 5000
    PAYLOAD = b"\xAA" * 64

    # --- UDP benchmark ---
    udp_ready = threading.Event()
    udp_port_holder = [0]
    udp_latencies = []

    def udp_server():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        udp_port_holder[0] = sock.getsockname()[1]
        sock.settimeout(5.0)
        udp_ready.set()
        count = 0
        try:
            while count < NUM_MESSAGES:
                data, addr = sock.recvfrom(4096)
                sock.sendto(data, addr)
                count += 1
        except socket.timeout:
            pass
        sock.close()

    srv = threading.Thread(target=udp_server, daemon=True)
    srv.start()
    udp_ready.wait()

    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.settimeout(2.0)
    target = ("127.0.0.1", udp_port_holder[0])

    for _ in range(NUM_MESSAGES):
        t0 = time.perf_counter()
        client.sendto(PAYLOAD, target)
        try:
            client.recvfrom(4096)
            t1 = time.perf_counter()
            udp_latencies.append((t1 - t0) * 1_000_000)
        except socket.timeout:
            pass

    client.close()
    srv.join(timeout=3)

    # --- TCP benchmark ---
    tcp_ready = threading.Event()
    tcp_port_holder = [0]
    tcp_latencies = []

    def tcp_server():
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        tcp_port_holder[0] = sock.getsockname()[1]
        sock.listen(1)
        sock.settimeout(5.0)
        tcp_ready.set()
        try:
            conn, _ = sock.accept()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            count = 0
            while count < NUM_MESSAGES:
                data = conn.recv(len(PAYLOAD))
                if not data:
                    break
                conn.sendall(data)
                count += 1
            conn.close()
        except socket.timeout:
            pass
        sock.close()

    srv = threading.Thread(target=tcp_server, daemon=True)
    srv.start()
    tcp_ready.wait()

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    client.connect(("127.0.0.1", tcp_port_holder[0]))

    for _ in range(NUM_MESSAGES):
        t0 = time.perf_counter()
        client.sendall(PAYLOAD)
        data = b""
        while len(data) < len(PAYLOAD):
            chunk = client.recv(len(PAYLOAD) - len(data))
            if not chunk:
                break
            data += chunk
        t1 = time.perf_counter()
        tcp_latencies.append((t1 - t0) * 1_000_000)

    client.close()
    srv.join(timeout=3)

    # --- Report ---
    def report(name, lats):
        if not lats:
            print(f"  {name}: no data")
            return
        lats.sort()
        p50 = lats[len(lats) // 2]
        p99 = lats[int(len(lats) * 0.99)]
        print(f"  {name} (us) -- min: {lats[0]:.1f}, max: {lats[-1]:.1f}, "
              f"mean: {statistics.mean(lats):.1f}, "
              f"p50: {p50:.1f}, p99: {p99:.1f}")

    report("UDP", udp_latencies)
    report("TCP", tcp_latencies)

    if udp_latencies and tcp_latencies:
        udp_mean = statistics.mean(udp_latencies)
        tcp_mean = statistics.mean(tcp_latencies)
        diff_pct = ((tcp_mean - udp_mean) / udp_mean) * 100
        print(f"\n  UDP mean: {udp_mean:.1f} us, TCP mean: {tcp_mean:.1f} us")
        if diff_pct > 0:
            print(f"  TCP is ~{diff_pct:.1f}% slower due to connection state, "
                  f"ACK handling, and Nagle (even with TCP_NODELAY, kernel "
                  f"still maintains sequence/ACK state).")
        else:
            print(f"  On loopback, both protocols perform similarly since "
                  f"kernel shortcuts bypass most network stack overhead.")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 53: UDP AND MULTICAST")
    print("=" * 60)

    print("\n--- Solution 1: UDP Echo with Latency ---")
    solution_1()

    print("\n--- Solution 2: Multicast Group Exchange ---")
    solution_2()

    print("\n--- Solution 3: UDP Flood / Drop Detection ---")
    solution_3()

    print("\n--- Solution 4: Market Data Feed with Gaps ---")
    solution_4()

    print("\n--- Solution 5: UDP vs TCP Latency ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
