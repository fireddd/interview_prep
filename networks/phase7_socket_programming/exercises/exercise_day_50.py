"""
Exercise -- Day 50: UDP Client-Server
=======================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_50.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why do many financial exchanges (e.g., CME, NASDAQ) use UDP multicast
    for market data feeds instead of TCP?
    A) UDP has built-in encryption which is required by regulators
    B) UDP multicast delivers the same data to thousands of subscribers
       simultaneously without per-connection state, minimizing latency
       and server load
    C) TCP is not supported on exchange network hardware
    D) UDP guarantees delivery so retransmissions are never needed

Q2: What is the key difference between recvfrom() and recv() on a UDP
    socket?
    A) recv() is faster because it skips checksum validation
    B) recvfrom() returns both the data and the sender's (address, port)
       tuple, while recv() returns only the data
    C) recvfrom() can receive from multiple sockets at once
    D) recv() works only on TCP sockets and cannot be used with UDP

Q3: When you call connect() on a UDP socket, what happens?
    A) A three-way handshake is performed with the remote host
    B) The kernel associates a default destination so you can use send()
       instead of sendto(), and the socket will only receive datagrams
       from that address
    C) The socket is converted to TCP mode internally
    D) The OS reserves bandwidth on the network path to the destination

Q4: A UDP sender calls sendto() three times, sending 100, 200, and 150
    bytes respectively. The receiver calls recvfrom() with a 4096-byte
    buffer each time. What does the receiver get?
    A) A single recvfrom() returns all 450 bytes concatenated together
    B) Three separate recvfrom() calls return exactly 100, 200, and 150
       bytes respectively -- UDP preserves message boundaries
    C) The data arrives in arbitrary-sized chunks like TCP
    D) Only the last message (150 bytes) arrives; earlier ones are dropped

Q5: What is the maximum payload size of a UDP datagram that can be sent
    without IP fragmentation on a standard Ethernet network (MTU 1500)?
    A) 1500 bytes
    B) 1472 bytes (1500 - 20 byte IP header - 8 byte UDP header)
    C) 65507 bytes (theoretical UDP max)
    D) 576 bytes (minimum reassembly buffer)

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  UDP multicast lets an exchange publish a single stream that is
        replicated by network switches to all subscribers. There is no
        per-subscriber TCP connection state, no per-subscriber send
        buffer, and no head-of-line blocking from slow consumers.
        In HFT, this keeps the exchange's outbound latency constant
        regardless of subscriber count.

Q2 = B  recvfrom() returns a tuple (data, address) where address is the
        (host, port) of the sender. This is essential for unconnected UDP
        sockets since datagrams can arrive from any source. recv() returns
        only the bytes and is typically used on connected sockets.

Q3 = B  connect() on a UDP socket does NOT initiate a handshake. It sets
        a default remote address in the kernel so send()/write() can be
        used instead of sendto(). The kernel will also filter incoming
        datagrams, delivering only those from the connected address.
        It also allows the socket to receive ICMP errors (e.g.,
        port unreachable).

Q4 = B  UDP preserves message boundaries. Each sendto() produces exactly
        one datagram, and each recvfrom() returns exactly one datagram.
        This is a fundamental difference from TCP's byte-stream model
        and is why UDP is often used for message-oriented protocols.

Q5 = B  Standard Ethernet MTU is 1500 bytes. An IP header is 20 bytes
        (without options) and a UDP header is 8 bytes, leaving 1472
        bytes for the UDP payload. Exceeding this triggers IP
        fragmentation, which adds latency and fragility -- something
        HFT systems avoid.
"""

import socket
import threading
import time
import struct
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: UDP Echo Server and Client
# =============================================================================
# Build a UDP echo server that receives datagrams and echoes them back to the
# sender. Then build a client that sends a message and receives the echo.
# Use sendto() and recvfrom() throughout.
#
# The server should run in a background thread. The client sends a list of
# messages and collects the echoed responses.

def exercise_1_server(host, port, stop_event):
    """
    UDP echo server. Receives datagrams and sends them back to the sender.
    Runs until stop_event is set.

    Args:
        host: address to bind to
        port: port to bind to
        stop_event: threading.Event -- server exits when set
    """
    # TODO: Create a UDP socket (socket.SOCK_DGRAM)
    # TODO: Set SO_REUSEADDR and a receive timeout (0.5s) so we can check stop_event
    # TODO: Bind to (host, port)
    # TODO: Loop until stop_event is set:
    #       - recvfrom() up to 4096 bytes
    #       - sendto() the same data back to the sender address
    # TODO: Close the socket
    pass


def exercise_1_client(host, port, messages):
    """
    UDP echo client. Sends each message and collects the echoed response.

    Args:
        host: server address
        port: server port
        messages: list of bytes to send

    Returns:
        list of bytes received back from the server
    """
    # TODO: Create a UDP socket
    # TODO: Set a receive timeout (2 seconds)
    # TODO: For each message, sendto() to (host, port), then recvfrom() the reply
    # TODO: Collect and return all replies
    # TODO: Close the socket
    pass


# =============================================================================
# EXERCISE 2: Connected vs Unconnected UDP
# =============================================================================
# Demonstrate the difference between connected and unconnected UDP sockets.
# A connected UDP socket uses connect() + send()/recv().
# An unconnected UDP socket uses sendto()/recvfrom().
#
# Show that a connected UDP socket rejects datagrams from addresses other
# than the connected peer, and that send()/recv() work after connect().

def exercise_2(server_host, server_port):
    """
    Compare connected vs unconnected UDP behavior.

    1. Start an echo server on (server_host, server_port).
    2. Create an unconnected UDP socket, sendto() a message, recvfrom() reply.
    3. Create a connected UDP socket (connect to the echo server),
       send() a message, recv() the reply.
    4. Return a dict with results.

    Returns:
        dict: {
            "unconnected_reply": bytes,  # reply via sendto/recvfrom
            "connected_reply": bytes,    # reply via send/recv after connect()
            "connected_peer": tuple,     # getpeername() on connected socket
        }
    """
    # TODO: Start exercise_1_server (or solution_1_server) in a background thread
    # TODO: Test unconnected: sendto() + recvfrom()
    # TODO: Test connected: connect() + send() + recv()
    # TODO: Call getpeername() on the connected socket
    # TODO: Stop the server and return results
    pass


# =============================================================================
# EXERCISE 3: UDP Message Boundaries
# =============================================================================
# Demonstrate that UDP preserves message boundaries while TCP does not.
# Send N small messages rapidly over both UDP and TCP, then receive and count
# how many recv/recvfrom calls are needed and what sizes are returned.

def exercise_3_udp(host, port, messages):
    """
    Send messages over UDP and receive them, showing each arrives as a
    separate datagram.

    Args:
        host: address to use
        port: port to use
        messages: list of bytes objects to send

    Returns:
        list of int: sizes of each received datagram
    """
    # TODO: Create a UDP server socket bound to (host, port)
    # TODO: Create a UDP client socket
    # TODO: Send all messages from the client via sendto()
    # TODO: Receive each message individually with recvfrom(), collecting sizes
    # TODO: Close sockets and return the list of received sizes
    pass


def exercise_3_tcp(host, port, messages):
    """
    Send messages over TCP and receive them, showing TCP merges bytes
    into a stream (recv may return concatenated data).

    Args:
        host: address to use
        port: port to use
        messages: list of bytes objects to send

    Returns:
        list of int: sizes of each recv() call's returned data
    """
    # TODO: Create a TCP server socket, bind, listen
    # TODO: Create a TCP client socket, connect
    # TODO: Accept on the server side
    # TODO: Send all messages from the client with small delays
    # TODO: Shutdown writing on client (so server sees EOF)
    # TODO: Receive on the server side in a loop (recv 4096) until empty
    # TODO: Close sockets and return the list of received sizes
    pass


# =============================================================================
# EXERCISE 4: UDP Broadcast
# =============================================================================
# Implement a UDP broadcast sender and receiver. The sender broadcasts a
# message to all hosts on the local subnet. The receiver picks it up.
# You must set SO_BROADCAST on the sending socket.
#
# Use the loopback broadcast address "127.255.255.255" for safe testing.

def exercise_4_sender(port, message, count=3, interval=0.1):
    """
    Broadcast a UDP message multiple times.

    Args:
        port: destination port
        message: bytes to broadcast
        count: number of times to send
        interval: seconds between sends
    """
    # TODO: Create a UDP socket
    # TODO: Enable SO_BROADCAST via setsockopt
    # TODO: Send the message to ("<broadcast>", port) `count` times
    #       with `interval` seconds between sends
    # TODO: Close the socket
    pass


def exercise_4_receiver(port, timeout=3.0):
    """
    Receive UDP broadcast messages.

    Args:
        port: port to listen on
        timeout: how long to wait for messages

    Returns:
        list of bytes: all messages received before timeout
    """
    # TODO: Create a UDP socket
    # TODO: Set SO_REUSEADDR (and SO_REUSEPORT on macOS/BSD)
    # TODO: Bind to ("", port) to receive broadcasts
    # TODO: Set a receive timeout
    # TODO: Receive messages in a loop until timeout, collecting them
    # TODO: Close the socket and return collected messages
    pass


# =============================================================================
# EXERCISE 5: UDP Request/Response with Sequence Numbers and Retry
# =============================================================================
# Build a reliable request/response protocol on top of UDP.
# Each request has a 4-byte big-endian sequence number header followed by
# the payload. The server echoes the sequence number + payload back.
# The client retries up to max_retries times if no response arrives within
# the timeout.
#
# Wire format: [seq_no: 4 bytes big-endian][payload: variable]

def exercise_5_server(host, port, stop_event, drop_rate=0.0, seed=42):
    """
    UDP server that echoes requests with sequence numbers.
    Optionally drops packets at the given rate to simulate loss.

    Args:
        host: address to bind
        port: port to bind
        stop_event: threading.Event to signal shutdown
        drop_rate: fraction of packets to silently drop (0.0 to 1.0)
        seed: random seed for reproducible drops
    """
    # TODO: Create and bind a UDP socket with a short recv timeout
    # TODO: Seed a random.Random instance for drop decisions
    # TODO: Loop until stop_event is set:
    #       - recvfrom() a datagram
    #       - With probability drop_rate, silently skip (simulate loss)
    #       - Otherwise, sendto() the same datagram back
    # TODO: Close the socket
    pass


def exercise_5_client(host, port, payloads, timeout=0.5, max_retries=3):
    """
    UDP client that sends requests with sequence numbers and retries
    on timeout.

    Args:
        host: server address
        port: server port
        payloads: list of bytes payloads to send (one per request)
        timeout: seconds to wait for each response
        max_retries: maximum retransmissions per request

    Returns:
        list of dict: one per payload, each with:
            "seq": int (sequence number, starting at 0),
            "payload": bytes (echoed payload or None if all retries failed),
            "attempts": int (number of send attempts made),
            "success": bool
    """
    # TODO: Create a UDP socket with recv timeout
    # TODO: For each payload:
    #       - Assign a sequence number (0, 1, 2, ...)
    #       - Build the wire message: struct.pack("!I", seq) + payload
    #       - Send and wait for response; retry up to max_retries times
    #       - On response, unpack and verify the sequence number matches
    #       - Record results
    # TODO: Close the socket and return results
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_server(host, port, stop_event):
    """UDP echo server."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.settimeout(0.5)
    sock.bind((host, port))
    try:
        while not stop_event.is_set():
            try:
                data, addr = sock.recvfrom(4096)
                sock.sendto(data, addr)
            except socket.timeout:
                continue
    finally:
        sock.close()


def solution_1_client(host, port, messages):
    """UDP echo client."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(2.0)
    replies = []
    try:
        for msg in messages:
            sock.sendto(msg, (host, port))
            data, _ = sock.recvfrom(4096)
            replies.append(data)
    finally:
        sock.close()
    return replies


def solution_2(server_host, server_port):
    """Compare connected vs unconnected UDP."""
    stop_event = threading.Event()
    server_thread = threading.Thread(
        target=solution_1_server,
        args=(server_host, server_port, stop_event),
        daemon=True,
    )
    server_thread.start()
    time.sleep(0.1)

    results = {}
    try:
        # Unconnected
        sock_u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock_u.settimeout(2.0)
        sock_u.sendto(b"unconnected hello", (server_host, server_port))
        data, _ = sock_u.recvfrom(4096)
        results["unconnected_reply"] = data
        sock_u.close()

        # Connected
        sock_c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock_c.settimeout(2.0)
        sock_c.connect((server_host, server_port))
        sock_c.send(b"connected hello")
        data = sock_c.recv(4096)
        results["connected_reply"] = data
        results["connected_peer"] = sock_c.getpeername()
        sock_c.close()
    finally:
        stop_event.set()
        server_thread.join(timeout=2)

    return results


def solution_3_udp(host, port, messages):
    """Show UDP preserves message boundaries."""
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.settimeout(2.0)
    server.bind((host, port))

    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for msg in messages:
            client.sendto(msg, (host, port))

        time.sleep(0.05)

        sizes = []
        for _ in range(len(messages)):
            data, _ = server.recvfrom(4096)
            sizes.append(len(data))
    finally:
        client.close()
        server.close()

    return sizes


def solution_3_tcp(host, port, messages):
    """Show TCP merges bytes into a stream."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.settimeout(2.0)
    server.bind((host, port))
    server.listen(1)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect((host, port))
    conn, _ = server.accept()
    conn.settimeout(2.0)

    try:
        for msg in messages:
            client.sendall(msg)
            time.sleep(0.001)

        client.shutdown(socket.SHUT_WR)

        sizes = []
        while True:
            data = conn.recv(4096)
            if not data:
                break
            sizes.append(len(data))
    finally:
        client.close()
        conn.close()
        server.close()

    return sizes


def solution_4_sender(port, message, count=3, interval=0.1):
    """Broadcast UDP messages."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        for _ in range(count):
            sock.sendto(message, ("<broadcast>", port))
            time.sleep(interval)
    finally:
        sock.close()


def solution_4_receiver(port, timeout=3.0):
    """Receive UDP broadcast messages."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    sock.bind(("", port))
    sock.settimeout(timeout)

    received = []
    try:
        while True:
            try:
                data, _ = sock.recvfrom(4096)
                received.append(data)
            except socket.timeout:
                break
    finally:
        sock.close()

    return received


import random as _random


def solution_5_server(host, port, stop_event, drop_rate=0.0, seed=42):
    """UDP echo server with simulated packet loss."""
    rng = _random.Random(seed)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.settimeout(0.5)
    sock.bind((host, port))
    try:
        while not stop_event.is_set():
            try:
                data, addr = sock.recvfrom(4096)
                if rng.random() < drop_rate:
                    continue  # simulate loss
                sock.sendto(data, addr)
            except socket.timeout:
                continue
    finally:
        sock.close()


def solution_5_client(host, port, payloads, timeout=0.5, max_retries=3):
    """UDP client with sequence numbers and retry."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)

    results = []
    try:
        for seq, payload in enumerate(payloads):
            wire_msg = struct.pack("!I", seq) + payload
            success = False
            attempts = 0
            echoed_payload = None

            for attempt in range(1, max_retries + 1):
                attempts = attempt
                sock.sendto(wire_msg, (host, port))
                try:
                    data, _ = sock.recvfrom(4096)
                    resp_seq = struct.unpack("!I", data[:4])[0]
                    if resp_seq == seq:
                        echoed_payload = data[4:]
                        success = True
                        break
                except socket.timeout:
                    continue

            results.append({
                "seq": seq,
                "payload": echoed_payload,
                "attempts": attempts,
                "success": success,
            })
    finally:
        sock.close()

    return results


# =============================================================================
# TEST RUNNER
# =============================================================================

def _pick_port():
    """Pick an available ephemeral port."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


if __name__ == "__main__":
    print("=" * 70)
    print("Day 50: UDP Client-Server")
    print("=" * 70)

    HOST = "127.0.0.1"

    # -- Test Exercise 1 --
    print("\n--- Exercise 1: UDP Echo Server/Client ---")
    port1 = _pick_port()
    stop1 = threading.Event()
    try:
        # Start server (use solution if exercise not implemented)
        server_func = exercise_1_server
        t1 = threading.Thread(target=server_func, args=(HOST, port1, stop1), daemon=True)
        t1.start()
        time.sleep(0.1)

        test_msgs = [b"hello", b"world", b"udp echo test"]
        result = exercise_1_client(HOST, port1, test_msgs)
        if result is not None:
            ok = result == test_msgs
            print(f"  Sent {len(test_msgs)} messages, got {len(result)} replies. Match: {ok}")
        else:
            print("  [NOT IMPLEMENTED] Running solution...")
            stop1.set()
            t1.join(timeout=2)
            stop1 = threading.Event()
            port1 = _pick_port()
            t1 = threading.Thread(target=solution_1_server, args=(HOST, port1, stop1), daemon=True)
            t1.start()
            time.sleep(0.1)
            result = solution_1_client(HOST, port1, test_msgs)
            print(f"  Solution: sent {len(test_msgs)}, echoed {len(result)}, match={result == test_msgs}")
    finally:
        stop1.set()
        t1.join(timeout=2)

    # -- Test Exercise 2 --
    print("\n--- Exercise 2: Connected vs Unconnected UDP ---")
    port2 = _pick_port()
    try:
        result = exercise_2(HOST, port2)
        if result is not None:
            print(f"  Unconnected reply: {result['unconnected_reply']}")
            print(f"  Connected reply:   {result['connected_reply']}")
            print(f"  Connected peer:    {result['connected_peer']}")
        else:
            print("  [NOT IMPLEMENTED] Running solution...")
            port2b = _pick_port()
            result = solution_2(HOST, port2b)
            print(f"  Unconnected reply: {result['unconnected_reply']}")
            print(f"  Connected reply:   {result['connected_reply']}")
            print(f"  Connected peer:    {result['connected_peer']}")
    except Exception as e:
        print(f"  Error: {e}")

    # -- Test Exercise 3 --
    print("\n--- Exercise 3: UDP Message Boundaries vs TCP Stream ---")
    port3u = _pick_port()
    port3t = _pick_port()
    test_msgs_3 = [b"aaaa", b"bbbbbbbb", b"cc", b"ddddd", b"eee"]
    try:
        udp_sizes = exercise_3_udp(HOST, port3u, test_msgs_3)
        tcp_sizes = exercise_3_tcp(HOST, port3t, test_msgs_3)
        if udp_sizes is not None and tcp_sizes is not None:
            expected_sizes = [len(m) for m in test_msgs_3]
            print(f"  Sent sizes:        {expected_sizes}")
            print(f"  UDP recv sizes:    {udp_sizes}  (should match sent sizes)")
            print(f"  TCP recv sizes:    {tcp_sizes}  (may differ -- stream!)")
            print(f"  UDP preserves boundaries: {udp_sizes == expected_sizes}")
        else:
            print("  [NOT IMPLEMENTED] Running solution...")
            port3u2 = _pick_port()
            port3t2 = _pick_port()
            udp_sizes = solution_3_udp(HOST, port3u2, test_msgs_3)
            tcp_sizes = solution_3_tcp(HOST, port3t2, test_msgs_3)
            expected_sizes = [len(m) for m in test_msgs_3]
            print(f"  Sent sizes:        {expected_sizes}")
            print(f"  UDP recv sizes:    {udp_sizes}  (matches sent sizes)")
            print(f"  TCP recv sizes:    {tcp_sizes}  (may differ -- stream!)")
    except Exception as e:
        print(f"  Error: {e}")

    # -- Test Exercise 4 --
    print("\n--- Exercise 4: UDP Broadcast ---")
    port4 = _pick_port()
    broadcast_msg = b"market data update"
    try:
        # Start receiver in background
        recv_result = [None]

        def _recv_wrapper():
            recv_result[0] = exercise_4_receiver(port4, timeout=2.0)

        recv_thread = threading.Thread(target=_recv_wrapper, daemon=True)
        recv_thread.start()
        time.sleep(0.2)

        exercise_4_sender(port4, broadcast_msg, count=3, interval=0.1)
        recv_thread.join(timeout=3)

        if recv_result[0] is not None:
            print(f"  Broadcast sent 3 times, received {len(recv_result[0])} messages")
            print(f"  All match: {all(m == broadcast_msg for m in recv_result[0])}")
        else:
            print("  [NOT IMPLEMENTED] Running solution...")
            port4b = _pick_port()

            def _recv_sol():
                recv_result[0] = solution_4_receiver(port4b, timeout=2.0)

            rt = threading.Thread(target=_recv_sol, daemon=True)
            rt.start()
            time.sleep(0.2)
            solution_4_sender(port4b, broadcast_msg, count=3, interval=0.1)
            rt.join(timeout=3)
            if recv_result[0] is not None:
                print(f"  Solution: sent 3, received {len(recv_result[0])}")
            else:
                print("  Solution: receiver timed out (broadcast may not work on this OS)")
    except Exception as e:
        print(f"  Error: {e}")

    # -- Test Exercise 5 --
    print("\n--- Exercise 5: UDP Request/Response with Retry ---")
    port5 = _pick_port()
    stop5 = threading.Event()
    payloads = [b"price AAPL", b"price GOOG", b"price MSFT"]
    try:
        # Server with 50% drop rate to exercise retry logic
        t5 = threading.Thread(
            target=solution_5_server,
            args=(HOST, port5, stop5, 0.5, 42),
            daemon=True,
        )
        t5.start()
        time.sleep(0.1)

        result = exercise_5_client(HOST, port5, payloads, timeout=0.5, max_retries=5)
        if result is not None:
            for r in result:
                status = "OK" if r["success"] else "FAILED"
                print(f"  seq={r['seq']} attempts={r['attempts']} {status} payload={r['payload']}")
        else:
            print("  [NOT IMPLEMENTED] Running solution...")
            stop5.set()
            t5.join(timeout=2)
            port5b = _pick_port()
            stop5 = threading.Event()
            t5 = threading.Thread(
                target=solution_5_server,
                args=(HOST, port5b, stop5, 0.5, 42),
                daemon=True,
            )
            t5.start()
            time.sleep(0.1)
            result = solution_5_client(HOST, port5b, payloads, timeout=0.5, max_retries=5)
            for r in result:
                status = "OK" if r["success"] else "FAILED"
                print(f"  seq={r['seq']} attempts={r['attempts']} {status} payload={r['payload']}")
    finally:
        stop5.set()
        t5.join(timeout=2)

    print("\n" + "=" * 70)
    print("Done! Compare your results with the solutions above.")
    print("=" * 70)
